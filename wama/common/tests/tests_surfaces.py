"""SURFACES (2026-10-10) — a page of edition COMPOSED of declared bricks, served by common views.

Held here without a browser : the registry (bricks consume only the EXISTING vocabularies, their
scripts exist and parse under V8) ; the anonymizer's `review` surface (read / save / rights /
availability) ; and the PARITY of the two writings of the correction rule — Python for the blur,
JS for the live page — run on the same cases.
"""
import json
import os
import shutil
import tempfile
from pathlib import Path

import cv2
import numpy as np
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from wama.common.utils import detections as dets

STATIC = Path(settings.BASE_DIR) / 'wama' / 'common' / 'static'
#: The LAYOUT of a page of bricks (2026-10-28) — out of the surface kernel, mounted by it.
LAYOUT_JS = 'common/js/wama-brick-layout.js'
#: The layout INTERFACE, common to every engine (`wama-layout.js`): vocabulary, kept format, edges.
INTERFACE_JS = 'common/js/wama-layout.js'


def _home() -> dict:
    """The compositions every page with the explorer starts from (2026-12-28 : « Mes fichiers ») : the page the surface
    is, not the tools another page adds to its right panel (2026-12-31)."""
    from wama.common.surfaces import surface
    from wama.common.utils.volet import declared_nests
    return declared_nests(surface('anonymizer', 'review'))


def _js(path):
    return (STATIC / path).read_text(encoding='utf-8')


def _remove_throwaway_media(test):
    """Removes the test's MEDIA_ROOT after it — the path read NOW, and only a throwaway one.

    ⚠ 2026-10-27 : `SurfaceLayoutTest` borrowed `ReviewSurfaceViewsTest.setUp` WITHOUT its
    `override_settings` ; the cleanup, `addCleanup(shutil.rmtree, settings.MEDIA_ROOT)`, then
    named the real `media/` — and run outside the test runner (a counter-proof script calling
    `django.setup()` on the real settings), it deleted every user's media. A MEDIA_ROOT outside
    the system temporary folder is refused LOUDLY : the test fails, nothing is removed."""
    root = Path(settings.MEDIA_ROOT).resolve()
    temp = Path(tempfile.gettempdir()).resolve()
    if temp not in root.parents:
        raise AssertionError(f'MEDIA_ROOT is not a throwaway folder ({root}) : '
                             f'decorate the test class with override_settings(MEDIA_ROOT=…)')
    test.addCleanup(shutil.rmtree, str(root), True)


class RegistryTest(SimpleTestCase):

    def test_every_brick_consumes_only_existing_vocabularies(self):
        from wama.common.app_registry import MEDIA_CATEGORIES
        from wama.common.catalog.data_types import known_types
        from wama.common.surfaces import BRICKS
        known = set(MEDIA_CATEGORIES) | known_types()
        for brick in BRICKS.values():
            with self.subTest(brick=brick.key):
                self.assertFalse(set(brick.consumes) - known,
                                 'a brick never invents a third vocabulary')

    def test_every_overlay_layer_a_brick_draws_is_declared_once_with_a_known_group(self):
        """2026-12-19 (`utils/overlay_layers.py`) — a brick names the overlay layers it draws by
        their key; the page serves them and the drawing READS them (`WamaOverlayLayers.forBrick`),
        so a key no layer declares would be a button that does nothing — and so would a layer the
        brick declares but its scripts never read (`'key'` or `.key`, in what it loads or in the
        script that handles its keys). A layer key means the same on every overlay: a second,
        different declaration is refused."""
        import re

        from django.contrib.staticfiles import finders

        from wama.common.surfaces import BRICKS, load_all
        from wama.common.utils.overlay_layers import (GROUPS, LAYERS, OverlayLayer, all_layers,
                                                      register_layers)
        load_all()
        known = all_layers()
        drawers = [b for b in BRICKS.values() if b.layers]
        self.assertTrue({'media_viewer', 'item_preview', 'image_boxes', 'cam_analyzer_player'}
                        <= {b.key for b in drawers})
        for brick in drawers:
            with self.subTest(brick=brick.key):
                self.assertFalse(set(brick.layers) - set(known), 'a layer the registry does not declare')
                self.assertEqual(len(brick.layers), len(set(brick.layers)))
                paths = {*brick.scripts(), *(s.handled_by for s in brick.shortcuts if s.handled_by)}
                source = '\n'.join(Path(finders.find(p)).read_text(encoding='utf-8') for p in sorted(paths))
                unread = [k for k in brick.layers
                          if not re.search(r"""['"]%s['"]|\.%s\b""" % (k, k), source)]
                self.assertEqual([], unread, 'a declared layer that no script of the brick reads')
        for layer in known.values():
            self.assertIn(layer.group, GROUPS)
        with self.assertRaises(ValueError):
            register_layers(OverlayLayer('labels', 'Autre chose', 'fa-tag'))
        self.assertEqual('Libellés', LAYERS['labels'].label, 'the first declaration stays')

    def test_every_declared_script_exists_and_parses_under_v8(self):
        from django.contrib.staticfiles import finders
        from py_mini_racer import MiniRacer
        from wama.common.surfaces import BRICKS
        paths = {p for b in BRICKS.values() for p in b.scripts()} | {'common/js/surfaces/wama-surface.js',
                                                                    'common/js/wama-brick-layout.js'}
        for path in sorted(paths):
            with self.subTest(script=path):
                # Resolved like the page resolves it : a vendored library lives under `wama/static`.
                found = finders.find(path)
                self.assertTrue(found, path)
                # Parse WITHOUT executing (the bricks touch the DOM) : a function wrapping it.
                MiniRacer().eval('(function(){' + Path(found).read_text(encoding='utf-8') + '})')

    def test_the_anonymizer_review_surface_is_declared_and_complete(self):
        from wama.common.surfaces import surface
        review = surface('anonymizer', 'review')
        self.assertIsNotNone(review)
        self.assertEqual(['image_boxes', 'object_list', 'card_history', 'card_versions',
                          'object_tracking', 'item_settings'],
                         [s.brick for s in review.slots])
        self.assertEqual(('detection_corrections', 'blur'), (review.edits, review.reruns))
        self.assertEqual('common/js/wama-detections.js', review.scripts()[0],
                         'a dependency loads before the bricks that need it')

    def test_a_surface_reserved_to_a_nature_is_offered_to_that_nature_only(self):
        """2026-11-15 (Fabien : « la page d'édition suit simplement la nature du fichier traité »,
        no tab) : an app declares one surface per nature, each RESERVED to its own
        (`Surface.only`, data) ; the card shows ONE edit button, the one of its element. Held on
        every declaration : the reserved field exists, its values are ones the field admits, two
        surfaces of an app never claim the same element, and the button of a surface that does
        not concern an element is not rendered (while a concerned one stays, greyed or not)."""
        from wama.common.surfaces import SURFACES, load_all
        from wama.common.templatetags.wama_actions import surface_button
        load_all()
        reserved = [s for s in SURFACES.values() if s.only]
        self.assertTrue(reserved, 'the contract is held on real declarations')
        claimed = {}
        for found in reserved:
            model = found.model_class()
            mine, other = {}, {}
            for name, wanted in found.only.items():
                field = model._meta.get_field(name)                 # an unknown field raises
                allowed = list(wanted) if isinstance(wanted, (list, tuple)) else [wanted]
                admitted = [value for value, _label in field.flatchoices]
                if admitted:
                    self.assertFalse(set(allowed) - set(admitted), f'{found.id}.{name}')
                mine[name] = allowed[0]
                other[name] = next((v for v in admitted if v not in allowed), '__another__')
                for value in allowed:
                    owner = claimed.setdefault((found.app, found.model, name, value), found.id)
                    self.assertEqual(found.id, owner, 'one element, one edit page')
            with self.subTest(surface=found.id):
                concerned, stranger = model(pk=1, **mine), model(pk=1, **other)
                self.assertTrue(found.concerns(concerned))
                self.assertTrue(surface_button(found.app, found.key, concerned)['shown'])
                self.assertFalse(found.concerns(stranger))
                self.assertFalse(found.can_open(stranger)[0])
                self.assertEqual({'shown': False}, surface_button(found.app, found.key, stranger))

    def test_a_surface_opens_with_what_another_brick_shows(self):
        """2026-11-17 (the live mix of the composer : a card with stems opens its editing page to
        mix them before it has a score) : `Surface.opens_with` names fields whose PRESENCE opens
        the page while what it edits is still empty — held on every declaration : the fields
        exist, one filled opens it, and without the declaration the common rule refuses (« rien à
        éditer »). A data field, rendered by the generator like the others."""
        import dataclasses
        from wama.common.manifests.codegen.surfaces_gen import _data_fields
        from unittest import mock
        from wama.common.services import added_parts
        from wama.common.surfaces import SURFACES, load_all
        load_all()
        declaring = [s for s in SURFACES.values() if s.opens_with]
        self.assertTrue(declaring, 'the contract is held on real declarations')
        self.assertIn('opens_with', _data_fields())
        for found in declaring:
            model = found.model_class()
            for name in found.opens_with:
                with self.subTest(surface=found.id, field=name), \
                        mock.patch.object(added_parts, 'parts_of', lambda item: item.__dict__.get('parts', [])):
                    bare = dataclasses.replace(found, available=None)
                    if name == added_parts.PORT:          # cards, not a field : what the page mixes (2026-12-31)
                        filled = model(pk=1)
                        filled.parts = [model(pk=2)]
                    else:
                        model._meta.get_field(name)                   # an unknown field raises
                        filled = model(pk=1, **{name: 'users/1/x/index.json'})
                    self.assertEqual((True, ''), bare.can_open(filled))
                    if bare.text_value:
                        self.assertFalse(dataclasses.replace(bare, opens_with=()).can_open(filled)[0],
                                         'counterproof : nothing to edit, the page stays closed')
                        self.assertFalse(bare.can_open(model(pk=1))[0], 'nothing there, nothing opens')

    def test_what_a_page_edits_first_is_one_of_its_other_edited_fields(self):
        """`Surface.edits_first` (2026-11-17) names fields the page opens BEFORE its main one :
        each must be one of its `also_edits` (a field the page may edit at all), and the declaration
        is data, rendered by the generator like the others."""
        from wama.common.manifests.codegen.surfaces_gen import _data_fields
        from wama.common.surfaces import SURFACES, load_all
        load_all()
        declaring = [s for s in SURFACES.values() if s.edits_first]
        self.assertTrue(declaring, 'the contract is held on real declarations')
        self.assertIn('edits_first', _data_fields())
        for found in declaring:
            with self.subTest(surface=found.id):
                self.assertFalse(set(found.edits_first) - set(found.also_edits))

    def test_the_video_review_page_is_the_image_one_on_the_shared_axis(self):
        """2026-11-15 : correcting the detections of a VIDEO is the same brick of zones, put on the
        shared axis (it attaches its video and follows the frame PRESENTED — the rule of the
        viewer, `WamaPreviewOverlay.follow`, written once), under the common transport posed
        without a medium. Same edited layer, same process replayed."""
        from wama.common.surfaces import BRICKS, surface
        image, video = surface('anonymizer', 'review'), surface('anonymizer', 'review_video')
        self.assertEqual((image.edits, image.reruns, image.validate),
                         (video.edits, video.reruns, video.validate))
        zones = next(s for s in video.slots if s.brick == 'image_boxes')
        self.assertEqual((True, 'video'), (zones.options.get('video'), zones.options.get('role')))
        self.assertIn(zones.options['role'], video.reads)
        self.assertIn('video', BRICKS['image_boxes'].consumes)
        transport = next(s for s in video.slots if s.brick == 'media_transport')
        self.assertIs(False, transport.options.get('media'), 'the brick of zones holds the video')
        brick = _js('common/js/surfaces/brick-image-boxes.js')
        self.assertIn('global.WamaPreviewOverlay.follow(', brick)
        self.assertIn('axis.attach(video', brick)
        self.assertNotIn('requestVideoFrameCallback', brick, 'the rule lives in the overlay module')
        self.assertIn("ctx.on('frame'", _js('common/js/surfaces/brick-object-list.js'))

    def test_the_frames_index_of_a_document_is_kept_out_of_its_json_form(self):
        """A video asks the objects of every frame shown : the index by frame is built ONCE per
        document and kept on it, hidden — the document still serialises as it was read."""
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        engine.eval('var window = this;' + _js('common/js/wama-detections.js'))
        out = json.loads(engine.eval("""(function () {
            var doc = {media: 'video', fps: 25, frames: [
                {i: 0, d: [{box: [0, 0, 10, 10], label: 'face'}]},
                {i: 7, d: [{box: [5, 5, 20, 20], label: 'plate'}, {box: [30, 30, 40, 40], label: 'face'}]}]};
            var before = JSON.stringify(doc), D = window.WamaDetections;
            var at7 = D.objects(doc, {removed: [{i: 7, box: [5, 5, 20, 20]}]}, 7);
            var at0 = D.objects(doc, {added: [{i: 0, box: [1, 1, 2, 2], label: 'face'}]}, 0);
            return JSON.stringify({same: JSON.stringify(doc) === before,
                at7: at7.map(function (o) { return [o.id, o.label, o.removed]; }),
                at0: at0.map(function (o) { return [o.id, o.origin]; }),
                none: D.objects(doc, {}, 3).length});
        })()"""))
        self.assertTrue(out['same'])
        self.assertEqual([['d0', 'plate', True], ['d1', 'face', False]], out['at7'])
        self.assertEqual([['d0', 'detected'], ['a0', 'manual']], out['at0'])
        self.assertEqual(0, out['none'])

    def test_a_gesture_on_a_whole_object_is_one_removal_per_frame(self):
        """2026-11-15 : removing or restoring an object over the whole sequence writes the SAME
        layer of corrections — one removal per frame of its chain (never twice), that the Python
        rule applies frame by frame ; restoring takes them all back and leaves the others."""
        from py_mini_racer import MiniRacer
        doc = dets.new_document(media='video', width=200, height=100, fps=25, frame_count=4)
        for i in range(4):
            dets.add(doc, i, [dets.detection(box=[10 + 5 * i, 10, 40 + 5 * i, 40], label='face'),
                              dets.detection(box=[120, 50, 160, 70], label='plate')])
        chain = dets.object_chain(doc, 2, [20, 10, 50, 40], max_gap=0)
        self.assertEqual([0, 1, 2, 3], [e['i'] for e in chain])
        engine = MiniRacer()
        engine.eval('var window = this;' + _js('common/js/wama-detections.js'))
        out = json.loads(engine.eval("""(function (chain) {
            var D = window.WamaDetections, kept = {removed: [{i: 0, box: [120, 50, 160, 70]}]};
            var gone = D.removeMany(kept, chain), twice = D.removeMany(gone, chain);
            return JSON.stringify({gone: gone, twice: twice.removed.length,
                                   back: D.restoreMany(gone, chain), untouched: kept.removed.length,
                                   added: D.addMany(kept, [{i: 3, box: [1.26, 2, 9, 9.04]}, {i: 4, box: [2, 2, 9, 9]}],
                                                    'plate').added});
        })(%s)""" % json.dumps(chain)))
        self.assertEqual(5, len(out['gone']['removed']))
        self.assertEqual(5, out['twice'], 'a frame already removed is not removed twice')
        self.assertEqual(1, out['untouched'], 'a gesture renders a NEW layer (the undo keeps the old)')
        fixed = dets.apply_corrections(doc, out['gone'])
        self.assertEqual({1: ['plate'], 2: ['plate'], 3: ['plate']},
                         {f['i']: [d['label'] for d in f['d']] for f in fixed['frames']})
        self.assertEqual([{'i': 0, 'box': [120, 50, 160, 70]}], out['back']['removed'],
                         'restoring the object leaves the other removal')
        self.assertEqual([{'i': 3, 'box': [1.3, 2, 9, 9], 'label': 'plate'},
                          {'i': 4, 'box': [2, 2, 9, 9], 'label': 'plate'}], out['added'],
                         'the zones a tracking proposes enter as additions, one per frame')

    def test_a_brick_of_the_panel_follows_its_content_height(self):
        """2026-10-31 (Fabien : « avoir un scroll dans une section d'un volet qui scrolle, ce n'est
        pas une bonne idée ») : dans la colonne du volet, une brique est à la hauteur de son contenu
        — selon la zone où elle EST (une brique se glisse d'une zone à l'autre), décidé une fois par
        la disposition commune pour les pages d'apps comme pour les surfaces. La mesure couvre TOUS
        les enfants du corps (gridstack ne lit que le premier), et un changement de zone recale."""
        layout = _js(LAYOUT_JS)
        # 2026-12-19 : la règle est celle de l'interface (`WamaLayout.follows`, la nature lue face au
        # contenant), à qui le moteur dit la zone et qui a choisi la hauteur.
        self.assertIn('var zone = zoneName(node.grid);', layout)
        self.assertIn('return Layout.follows(rec.slot, zone, chosenHeight(rec, zone));', layout)
        self.assertIn('if (!node || !node.grid || rec.section.hidden || !followsContent(rec)) return;',
                      layout)
        self.assertIn('Array.prototype.forEach.call(body.children', layout)
        self.assertNotIn('resizeToContent(rec.el)', layout, "gridstack ne mesure que le 1er enfant")
        # 2026-12-21 (rangées de 11,5 px) : la marge basse qui TRAVERSE le dernier enfant compte —
        # le corps la fait défiler, `marginBottom` ne la dit pas (16 px cachés dans les réglages de
        # l'anonymizer, que la rangée de 46 px couvrait).
        self.assertIn('bottom = Math.max(bottom, child.offsetTop + child.offsetHeight + marginBelow(child));',
                      layout)
        self.assertIn('for (var e = el; e; e = e.lastElementChild) {', layout)
        # (a tab group's panel follows its SHOWN brick, 2026-12-21)
        self.assertIn('if (n.id && frames[n.id]) refit(frames[shownOfPanel(n.id)]);', layout)
        from wama.common.surfaces import SURFACES
        self.assertFalse([s for found in SURFACES.values() for s in found.slots
                          if 'fit' in s.to_dict()], 'la règle ne se déclare pas par emplacement')
        # 2026-11-18 (Fabien : « seules les briques UI succinctes doivent s'auto-ajuster dans le volet
        # droit […] une brique qui contient énormément de texte se met en mode slide ») : bornée à
        # une part de la fenêtre, au-delà son corps défile ; une hauteur réglée À LA MAIN tient (le
        # recalage la défaisait au fil du geste : la brique clignotait) et se garde (`sized`).
        # 2026-12-19 : la borne suit la NATURE de hauteur de la brique, lue de l'interface
        # (`WamaLayout.fitLimit`) — le moteur n'a plus de part à lui (`PANEL_FIT_SHARE` bornait
        # TOUTE brique du volet : les réglages de l'assistant y défilaient).
        self.assertIn('if (sides[zone]) rows = Math.min(rows, panelFitRows(rec, zone, cell));', layout)
        self.assertIn("var limit = Layout.fitLimit(rec.slot, zone, global.innerHeight);", layout)
        for engine_js in (layout, _js('common/js/wama-dock-layout.js')):
            self.assertNotIn('PANEL_FIT_SHARE', engine_js, 'the bound lives in the interface')
            self.assertNotIn('* 0.5', engine_js, 'no share of the window of its own')
        self.assertIn('Layout.fitLimit(rec.slot, rec.slot.zone, global.innerHeight)',
                      _js('common/js/wama-dock-layout.js'))
        # Réglée à la main, dans le volet puis au centre (2026-12-19) — et seulement quand la HAUTEUR
        # a changé : élargir une brique ne fige pas la sienne.
        self.assertIn("if (handSized(panelOf(rec.slot.id))) return 'hand';", layout)
        self.assertIn('if (rec.resizing || !node || !node.grid) return false;', layout)
        self.assertIn("if (resetting || building || el.gridstackNode.h === rec.startH) return;", layout)
        self.assertIn('if (handSized(n.id)) out[n.id].sized = true;', layout)
        self.assertIn('sizedByHand = {};', layout, 'the declared layout gives every brick back its content height')

    def test_the_kept_version_setting_is_read_and_written_without_being_said_twice(self):
        """`Surface.sources_setting` (2026-10-22) is one of the settings the page reads and
        writes (`page_settings`), declared once at its place — the 2026-10-27 reverification:
        the surface repeated it in `settings`, and registration demanded it."""
        import dataclasses
        from wama.common.surfaces import surface
        found = surface('transcriber', 'correct')
        self.assertNotIn(found.sources_setting, found.settings, 'declared once')
        self.assertEqual(found.settings + (found.sources_setting,), found.page_settings())
        self.assertEqual(list(found.page_settings()), found.to_dict()['settings'])
        probe = dataclasses.replace(found, settings=('title', 'listened_sources'))
        self.assertEqual(('title', 'listened_sources'), probe.page_settings(), 'never twice')
        silent = dataclasses.replace(found, settings=(), sources_setting='')
        self.assertEqual((), silent.page_settings())

    def test_the_kept_version_is_one_the_page_still_offers(self):
        """`WamaSurface.keptSources`, run in V8 on the SERVED file : the version kept on the card
        is taken back while the server still offers it ; a version gone (process switched off,
        output released) leaves the original, and a surface that declares nothing keeps nothing."""
        from py_mini_racer import MiniRacer
        served = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js' / 'surfaces' / 'wama-surface.js'
        engine = MiniRacer()
        engine.eval('var window = {};' + served.read_text(encoding='utf-8'))
        sources = {'audio': [{'key': ''}, {'key': 'level'}, {'key': 'denoise'}]}
        kept = lambda values, setting: json.loads(engine.eval(
            'JSON.stringify(window.WamaSurface.keptSources(%s, %s, %s))'
            % (json.dumps(sources), json.dumps(values), json.dumps(setting))))
        self.assertEqual({'audio': 'level'}, kept({'heard': {'audio': 'level'}}, 'heard'))
        self.assertEqual({}, kept({'heard': {'audio': 'gone'}}, 'heard'), 'a vanished version')
        self.assertEqual({}, kept({'heard': {'audio': 'level'}}, ''), 'nothing declared')
        self.assertEqual({}, kept({'heard': None}, 'heard'), 'nothing kept yet')

    #: The least of a DOM a brick builds with, for the V8 runs below.
    _FAKE_DOM = """var console = {error: function () { window.errors.push([].slice.call(arguments).join(' ')); }};
        function el(tag) { return {tag: tag, children: [], dataset: {}, style: {}, textContent: '',
            className: '', classList: {add: function () {}, toggle: function () {}, remove: function () {}},
            appendChild: function (c) { this.children.push(c); return c; },
            insertBefore: function (c) { this.children.push(c); return c; },
            remove: function () {}, setAttribute: function () {}, addEventListener: function () {}}; }
        var document = {createElement: el};
        var window = {errors: [], WamaTransport: {mount: function (host, cfg) {
            window.transportKeys = cfg.keys; return {}; }}};
        var log = [];
        window.WamaAudioPlayer = {
            inject: function (url, id) { log.push('inject ' + url + ' ' + id); },
            destroy: function (id) { log.push('destroy ' + id); }, setPeaks: function () {},
            getAudio: function (id) { return {id: id}; },
            follow: function (id, axis, offset) { log.push('follow ' + id);
                return function () { log.push('drop ' + id); }; }};
        var axis = {t: 4.2, on: true, pauses: 0, seeks: [], time: function () { return this.t; },
            playing: function () { return this.on; }, pause: function () { this.pauses++; this.on = false; },
            seek: function (t) { this.seeks.push(t); }, setDuration: function () {}};"""

    def test_the_viewer_mounts_the_bricks_of_the_page_and_a_new_version_does_not_stop_the_play(self):
        """2026-11-16, Fabien : « on unifie, on universalise, on ne laisse pas deux fonctionnements
        parallèles ». The score face of the viewer had its own copy of what the transport does
        (versions, MIDI render, its own <audio>) : it now mounts the bricks of the editing page
        through the kernel (`WamaSurface.view`), on the SERVED files, in V8 — the read context of
        the page (versions, the chosen one, the axis), a brick that throws kept to its frame, and
        the transport changing the version heard WITHOUT pausing the axis (it paused it : in the
        page, going from the audio to the MIDI stopped the play)."""
        from py_mini_racer import MiniRacer
        served = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js' / 'surfaces'
        engine = MiniRacer()
        engine.eval(self._FAKE_DOM + (served / 'wama-surface.js').read_text(encoding='utf-8')
                    + (served / 'brick-media-transport.js').read_text(encoding='utf-8'))
        got = json.loads(engine.eval("""(function () {
            var S = window.WamaSurface, seen = {};
            S.registerBrick('broken', {mount: function () { throw new Error('boom'); }});
            S.registerBrick('probe', {mount: function (body, ctx) { seen.ctx = ctx;
                return {tools: el('span')}; }});
            var bodies = [el('div'), el('div'), el('div')], head = el('span'), said = [];
            var ctx = S.view({config: {pk: 7}, axis: axis, reads: {score: 'X:1'},
                sources: {audio: [{key: 'input', label: 'Entrée', url: '/in.wav'},
                                  {key: 'output', label: 'Sortie', url: '/out.wav'}]},
                chosen: {audio: 'input'}, status: function (t) { said.push(t); }, hostKeys: true,
                slots: [{brick: 'media_transport', body: bodies[0], head: head, options: {role: 'audio'}},
                        {brick: 'broken', body: bodies[1], head: head},
                        {brick: 'probe', body: bodies[2], head: head}]});
            var mounted = log.slice();
            ctx.setSource('audio', 'output');                  // the axis is playing
            var playing = {pauses: axis.pauses, seeks: axis.seeks.slice(), log: log.slice(mounted.length)};
            axis.on = false; log.length = 0;
            ctx.setSource('audio', 'input');                   // the axis is stopped
            var stopped = {seeks: axis.seeks.slice(), log: log.slice()};
            // 2026-12-05 : the time and the measures heard BEFORE the change, read once for every
            // listener — a first listener that moves the axis does not change what the next one reads.
            var kept = [];
            axis.measures = function () { return {from: 'x', times: [1, 2], bars: null}; };
            ctx.on('source', function () { axis.t = 99; });
            ctx.on('source', function (p) { kept.push([p.at, p.measures && p.measures.times]); });
            axis.t = 4.2; ctx.setSource('video', 'other');     // another role : 'audio' stays heard
            return JSON.stringify({mounted: mounted, playing: playing, stopped: stopped, kept: kept,
                    broken: bodies[1].textContent, errors: window.errors, heads: head.children.length,
                    probe: seen.ctx === ctx, read: ctx.reads().score, heard: ctx.source('audio').key,
                    scope: ctx.config.scope, canEdit: ctx.canEdit, keys: window.transportKeys});
        })()"""))
        self.assertEqual(['inject /in.wav view-7-audio', 'follow view-7-audio'], got['mounted'],
                         'the chosen version, on a player of its own (not the one of the page behind)')
        self.assertEqual(0, got['playing']['pauses'], 'a new version does not stop the play')
        self.assertEqual([], got['playing']['seeks'], 'nor moves the other medias of the axis')
        self.assertEqual(['drop view-7-audio', 'inject /out.wav view-7-audio', 'follow view-7-audio'],
                         got['playing']['log'])
        self.assertEqual([4.2], got['stopped']['seeks'], 'stopped : the new one is set at the time kept')
        self.assertEqual([[4.2, [1, 2]]], got['kept'], 'the place heard before the change, for every listener')
        self.assertIn('indisponible : boom', got['broken'])
        self.assertTrue(any('non montée' in e for e in got['errors']))
        self.assertTrue(got['probe'], 'the brick after the broken one is mounted')
        self.assertEqual(2, got['heads'], 'the tools of the transport and of the probe')
        self.assertEqual(('X:1', 'input', 'view', False),
                         (got['read'], got['heard'], got['scope'], got['canEdit']))
        self.assertIs(False, got['keys'], 'the viewer gives the keys of time : the transport adds none')

    def _saving(self, value, answers, play, *later):
        """The REAL page kernel, in V8 : a page opened on `value` whose saves get what `answers` (JS, `body` and `sent` at
        hand) returns ; what `play` (JS, on `ctx`) returns — or the last of `later`, each played once the promises of
        the one before have settled."""
        from py_mini_racer import MiniRacer
        served = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js' / 'surfaces' / 'wama-surface.js'
        engine = MiniRacer()
        engine.eval(self._FAKE_DOM + served.read_text(encoding='utf-8'))
        said = engine.eval("""(function () {
            var now = function (x) { return {then: function (ok) { try { var r = ok(x); } catch (e) { return broken(e); }
                return r && r.then ? r : now(r); }, catch: function () { return this; }}; };
            var broken = function (e) { return {then: function () { return this; }, catch: function (f) { return now(f(e)); }}; };
            var sent = [], root = el('div'), ctx, asked = 0, resets = 0;
            root.closest = function () { return null; };
            root.parentNode = el('div'); root.parentNode.querySelector = function () { return null; };
            document.querySelector = function () { return null; };
            clearTimeout = setTimeout = function () {};
            window.addEventListener = function () {};
            window.WamaHistory = {create: function () { return {reset: function () { resets++; }, push: function () {}}; }};
            window.WamaLayout = {explorerBricks: function () { return null; }};
            window.WamaBrickLayout = {create: function () { return {build: function () {}}; }};
            var answer = function (status, said) { return now({status: status, ok: status < 400, json: function () { return now(said); },
                text: function () { return now(JSON.stringify(said)); }, headers: {get: function () { return 'application/json'; }}}); };
            window.WamaApp = {csrfToken: function () { return ''; }, jsonOrExplain: function (r) { return r.json(); }, csrfFetch: function (url, token, opts) {
                var body = JSON.parse(opts.body); sent.push(body);
                if (sent.length > 6) throw new Error('sent for ever');
                ANSWERS
            }};
            window.WamaEditAuthors = {create: function () { return null; }, keepCaret: function (page, f) { f(); }, choose: function (box, by, conflicts, done) {
                asked++; done({c: 'both'}); }};
            var loaded;
            fetch = function () { var late = {then: function (f) { (late.run = late.run || []).push(f); return late; },
                catch: function () { return late; }}; loaded = loaded || late; return late; };
            ctx = window.WamaSurface.mount(root, {pk: 1, can_edit: true, data_url: '/d', save_url: '/s', surface: {app: 'x', slots: []}});
            loaded.run[1]({can_edit: true, value: VALUE, token: 't1'});
            resets = 0;
            var type = function (text) { ctx.edit(function () { return text; }); };
            PLAY
        })()""".replace('ANSWERS', answers).replace('VALUE', json.dumps(value)).replace('PLAY', play))
        for step in later:
            said = engine.eval(step)
        return json.loads(said)

    def test_a_save_that_crossed_another_one_says_once_where_it_started_from(self):
        """2026-12-31 (`WAMA_COLLABORATION §2.4`) : the refused save is sent again with the state the page started
        from — an EMPTY one included, which read as « not said yet » sent it for ever and never asked anything. Then
        the passages both wrote are shown, and the choice goes with the next save."""
        sent = self._saving('', """
            if (body.choices) return answer(200, {ok: true, value: 'theirs mine', merged: true, token: 't2'});
            return answer(409, 'base_value' in body ? {conflict: true, by: 'B', conflicts: [{id: 'c'}]} : {conflict: true});""", """
            type('mine'); resets = 0; ctx.save();
            return JSON.stringify({asked: asked, resets: resets, sent: sent.map(function (b) { return [b.base, b.base_value, b.choices || null]; })});""")
        self.assertEqual(1, sent['asked'])
        self.assertEqual(1, sent['resets'], 'an undo of the page would bring back a state without what the other wrote')
        self.assertEqual([['t1', None, None], ['t1', '', None], ['t1', '', {'c': 'both'}]],
                         sent['sent'])

    def test_a_save_written_whose_answer_was_lost_is_where_the_page_starts_again_from(self):
        """The write went through, its answer never came : sent again from the state before it, the page took its own
        writing for someone else's, and what it had added stayed twice."""
        sent = self._saving('one', """
            if (sent.length === 1) throw new Error('cut');
            if (body.unanswered) return answer(409, {conflict: true, written: body.unanswered[0], written_token: 't2'});
            if (body.base !== 't3' && !('base_value' in body)) return answer(409, {conflict: true});
            return answer(200, {ok: true, value: body.value, token: 't3'});""", """
            var answered = window.WamaApp.csrfFetch;
            window.WamaApp.csrfFetch = function () { var all = arguments; return new Promise(function (ok) { ok(answered.apply(null, all)); }); };
            window.WamaApp.toast = function () {};
            window.typed = function (text) { type(text); ctx.save(); };
            window.told = function () { return JSON.stringify(sent.map(function (b) {
                return [b.value, b.base, b.base_value, (b.unanswered || []).length, b.save !== sent[0].save]; })); };
            window.typed('one two'); return '0';""",
            "window.typed('one two three'); 0", "window.typed('four'); 0", 'window.told()')
        self.assertEqual([['one two', 't1', None, 0, False], ['one two three', 't1', None, 1, True],
                          ['one two three', 't2', 'one two', 0, True], ['four', 't3', None, 0, True]], sent)

    def test_what_is_typed_while_two_saves_are_joined_is_joined_too(self):
        sent = self._saving('one', """
            if (sent.length === 1) { type('mine more'); return answer(200, {ok: true, value: 'theirs mine', merged: true, token: 't2'}); }
            if (!('base_value' in body)) return answer(409, {conflict: true});
            return answer(200, {ok: true, value: 'theirs mine more', merged: true, token: 't3'});""", """
            type('mine'); ctx.save(); if (sent.length === 1) ctx.save();
            return JSON.stringify({sent: sent.map(function (b) { return [b.value, b.base, b.base_value]; }), value: ctx.value()});""")
        self.assertEqual([['mine', 't1', None], ['mine more', 't1', None], ['mine more', 't1', 'mine']], sent['sent'],
                         'from the former token and from what was sent : what the other wrote is never overwritten')
        self.assertEqual('theirs mine more', sent['value'])

    def test_what_a_brick_says_while_mounting_stays_in_the_status_of_the_page(self):
        """Written on 2026-11-24 (a lost original file, a reading copy being prepared : the message vanished at
        once). The page replaces its own « Chargement… » only — run in V8 on the SERVED file."""
        from py_mini_racer import MiniRacer
        served = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js' / 'surfaces' / 'wama-surface.js'
        engine = MiniRacer()
        engine.eval(self._FAKE_DOM + served.read_text(encoding='utf-8'))
        status_after = lambda said, can_edit: engine.eval("""(function (said, canEdit) {
            var bar = el('span'), root = el('div'), ctx;
            root.closest = function () { return null; };
            document.querySelector = function (s) { return s === '.wama-surface-status' ? bar : null; };
            window.addEventListener = function () {};
            window.WamaHistory = {create: function () { return {reset: function () {}}; }};
            window.WamaLayout = {explorerBricks: function () { return null; }};
            window.WamaBrickLayout = {create: function () { return {build: function () {
                if (said) ctx.status(said, 'busy'); }}; }};
            fetch = function () { var late = {then: function (f) { late.run = late.run || []; late.run.push(f);
                return late; }, catch: function (f) { late.failed = f; return late; }}; return (fetch.last = late); };
            ctx = window.WamaSurface.mount(root, {pk: 1, data_url: '/d', surface: {app: 'x', slots: []}});
            try { fetch.last.run[1]({can_edit: canEdit, value: {}}); } catch (e) { fetch.last.failed(e); }
            return bar.textContent;
        })(%s, %s)""" % (json.dumps(said), json.dumps(can_edit)))
        self.assertEqual('Copie en préparation', status_after('Copie en préparation', True))
        self.assertEqual('', status_after('', True), 'nothing said : « Chargement… » leaves')
        self.assertEqual('Lecture seule', status_after('', False))
        self.assertEqual('Copie perdue — lecture seule', status_after('Copie perdue', False))

    def test_a_setting_undone_comes_back_in_the_form_and_in_what_the_bricks_read(self):
        """2026-12-27 : a setting changed is a gesture of the card, so ↶ undoes it. The form of the editing page still
        showed the undone value, and the next setting touched there wrote it again. The REAL kernel and brick, in V8."""
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        base = _js('common/js/wama-app-base.js')
        line = base[base.index('  const PAGE = '):base.index('  // Lit une réponse JSON en DISANT')]
        engine.eval(self._FAKE_DOM + line + """var listeners = {}, element = el; el = function (tag) { var e = element(tag);
                e.querySelectorAll = function () { return []; }; e.querySelector = function () { return null; };
                e.addEventListener = function (type, f) { if (f.name === 'later') listeners[type] = f; };
                e.closest = function () { return null; }; e.classList.contains = function () { return false; };
                return e; };
            document.createElement = el; document.querySelector = function () { return null; };
            document.querySelectorAll = function () { return []; }; document.addEventListener = function () {};
            var setTimeout = function () { return 1; }, clearTimeout = function () {}, applied = [], heard = [], ctx;
            var leaves = [], pages = {};
            window.addEventListener = function (type, f) { if (type === 'pagehide') leaves.push(f); };
            window.WamaHistory = {create: function () { return {reset: function () {}, endBurst: function () {},
                syncButtons: function () {}}; }};
            window.WamaLayout = {explorerBricks: function () { return null; }};
            window.WamaBrickLayout = {create: function () { return {build: function () {}}; }};
            window.WamaParams = {render: function () {}, read: function () { return {}; },
                                 apply: function (form, values) { applied.push(values); }};
            var sent = [], answer = null, tempo = 120, due = null;
            setTimeout = function (f) { due = f; return 1; }; clearTimeout = function () { due = null; };
            window.WamaParams.read = function () { return {tempo: tempo, style: 'jazz'}; };
            var told = 0;
            window.WamaApp = {sendLine: sendLine, outlives: outlives, csrfToken: function () {},
              nothingUndone: function () { told++; return false; },
              jsonOrExplain: function (r) { return r.json(); },
              csrfFetch: function (url, token, o) { pages[o.headers['X-Wama-Order'].split('.')[0]] = 1;
                sent.push(Object.values(JSON.parse(o.body))[0] + (o.keepalive ? '' : ' LOST IF LEFT')
                  + (/^[a-z0-9]{8,40}[.]\\d+$/.test(o.headers['X-Wama-Order']) ? '' : ' NO RANK'));
                return new Promise(function (done) { answer = function (no) { done({json: function () { return Promise.resolve(no ? {error: 'no'} : {}); }}); }; }); },
              postSettings: function (url, body, onDone) { sent.push('undo'); return new Promise(function (done) {
                answer = function () { onDone({success: true, settings_changed: {tempo: 90}}); done(true); }; }); }};
            var page = {can_edit: true, value: {}, history: {},
                        settings: {schema: [{name: 'tempo'}, {name: 'style'}], values: {tempo: 120, style: 'jazz'}}};
            var fetch = function (url) { return Promise.resolve({ok: true, status: 200,
                headers: {get: function () { return 'application/json'; }},
                json: function () { return Promise.resolve(url === '/d' ? page : {targets: {settings: {undo: 0}}}); }}); };
            """ + _js('common/js/surfaces/wama-surface.js') + """
            window.WamaSurface.registerBrick = (function (register) { return function (name, brick) {
                window.held = brick; return register(name, brick); }; })(window.WamaSurface.registerBrick);
            """ + _js('common/js/surfaces/brick-item-settings.js') + """
            ctx = window.WamaSurface.mount(el('div'), {pk: 1, data_url: '/d', history_url: '/h', settings_url: '/s',
                                                       surface: {app: 'x', slots: []}}); 0""")
        engine.eval("""window.held.mount(el('div'), ctx, {});
            ctx.on('settings', function (values) { heard.push(Object.assign({}, values)); }); 0""")
        # Touched, then ↶ at once : the setting leaves first, the step waits for it, and what is touched meanwhile
        # does not leave before the form has taken the undone value back.
        turns = lambda: [engine.eval('0') for _ in range(8)]
        sent = lambda: json.loads(engine.eval('JSON.stringify(sent)'))
        engine.eval("tempo = 100; listeners.input(); ctx.historyStep({action: 'undo'}); 0")
        turns()
        self.assertEqual(['100'], sent())
        engine.eval('answer(); 0')
        turns()
        self.assertEqual(['100', 'undo'], sent())
        engine.eval('listeners.input(); due(); 0')
        self.assertEqual(['100', 'undo'], sent(), 'the form still shows the value before the step')
        engine.eval('heard = []; answer(); 0')
        turns()
        engine.eval('tempo = applied[0].tempo; due(); 0')
        self.assertEqual(['100', 'undo', '90'], sent())
        said = json.loads(engine.eval(
            "JSON.stringify({applied: applied, heard: heard, kept: ctx.settings().values, errors: window.errors})"))
        self.assertEqual([{'tempo': 90}], said['applied'], said)
        self.assertEqual({'tempo': 90, 'style': 'jazz'}, said['kept'])
        self.assertEqual({'tempo': 90, 'style': 'jazz'}, said['heard'][0])
        # Refused : the step would undo the gesture BEFORE it. The next one is not held by an old refusal.
        engine.eval("sent = []; ctx.historyStep({action: 'undo'}); answer(true); 0")
        turns()
        self.assertEqual(([], 1), (sent(), engine.eval('told')))
        engine.eval("ctx.historyStep({action: 'undo'}); 0")
        turns()
        self.assertEqual((['undo'], 1), (sent(), engine.eval('told')))
        engine.eval('answer(); 0')
        turns()
        engine.eval("ctx.saveSettings({tempo: 90}); 0")
        # Leaving behind a slow server : each brick sent ITS settings, none carries the others, none is lost.
        engine.eval("""sent = []; pages = {}; tempo = 70; ctx.saveSettings({title: 'A'}); ctx.saveSettings({title: 'B'});
            ctx.saveSettings({names: 'Ada'}); listeners.input(); leaves.forEach(function (f) { f(); }); 0""")
        self.assertEqual((['B', 'Ada', '70'], 3), (sent(), engine.eval('Object.keys(pages).length')),
                         'in the order they were asked, and an older one is set aside by ITS successor alone')

    def test_a_brick_that_holds_its_own_values_takes_back_an_undone_setting(self):
        """2026-12-27 : levels of the tracks and names of the speakers are settings of the card. Undone, the brick kept
        them, and its next gesture — which writes them all — brought them back."""
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        engine.eval(self._FAKE_DOM + """
            function deep() { var e = el('div'), found = {}, on = {}; e.on = on; e.dataset = {track: 'drums'};
                e.classList.contains = function () { return false; }; e.closest = function () { return e; };
                e.querySelector = function (s) { return found[s] = found[s] || deep(); }; e.querySelectorAll = function () { return []; };
                e.addEventListener = function (type, f) { on[type] = f; }; return e; }
            document.createElement = deep; window.addEventListener = function () {};
            var due = null, setTimeout = function (f) { due = f; return 1; }, clearTimeout = function () { due = null; };
            var bricks = {}, heard = {}, sent = [], stepping = false, gains = {}, drawn = [], stored = {names: {A: 'Ada'}};
            window.WamaSurface = {registerBrick: function (key, brick) { bricks[key] = brick; }};
            window.WamaStemMix = {create: function () { return {gains: function () { return gains; },
                setGain: function (k, g) { gains[k] = g; }, media: {}}; }};
            window.WamaSegments = {speakers: function () { return ['A']; }};
            window.WamaParams = {render: function (h, p, o) { drawn.push(o.values.names.A); }};
            var ctx = {canEdit: true, config: {}, value: function () { return []; },
                context: function () { return {tracks: {tracks: [{key: 'drums', label: 'D'}, {key: 'bass', label: 'B', gain: 0.5}]}}; },
                settings: function () { return {schema: [{name: 'names'}], values: stored}; }, addSource: function () {},
                source: function () { return {key: ''}; }, setSource: function () {}, stepping: function () { return stepping; },
                on: function (type, f) { (heard[type] = heard[type] || []).push(f); },
                saveSettings: function (v) { sent.push(v.levels); return Promise.resolve(true); }};
            function say(type, what) { (heard[type] || []).forEach(function (f) { f(what); }); }
            """ + _js('common/js/surfaces/brick-stem-mixer.js') + _js('common/js/surfaces/brick-speaker-names.js') + """
            var mixer = deep(); bricks.stem_mixer.mount(mixer, ctx, {levels: 'levels'});
            bricks.speaker_names.mount(deep(), ctx, {setting: 'names'});
            function move(percent) { var row = deep(); row.value = percent; mixer.querySelector('.wama-mixer-rows').on.input({target: row}); } 0""")
        engine.eval("move(30); say('flush'); stepping = true; move(40); due(); 0")
        read = lambda name: json.loads(engine.eval(f'JSON.stringify({name})'))
        self.assertEqual([{'drums': '0.3', 'bass': '0.5'}], read('sent'), 'touched just before the step, then during it')
        engine.eval("stepping = false; stored = {names: {A: 'Eve'}}; say('history', {settings: {levels: {bass: '0.8'}, names: stored.names}}); due(); 0")
        self.assertEqual(({'bass': '0.8'}, {'drums': 1, 'bass': 0.8}), (read('sent')[-1], read('gains')))
        engine.eval("say('history', {settings: {tempo: 90}}); 0")
        self.assertEqual((['Ada', 'Eve'], {'drums': 1, 'bass': 0.8}), (read('drawn'), read('gains')), 'another setting : nothing moves')

    def test_the_blur_watches_the_corrections_not_the_detection(self):
        from wama.anonymizer.function_specs import PIPELINE
        self.assertIn('detection_corrections', PIPELINE.watched_of(PIPELINE.spec('blur')))
        self.assertNotIn('detection_corrections', PIPELINE.watched_of(PIPELINE.spec('detect')))


class CorrectionsParityTest(SimpleTestCase):
    """The page shows what the blur will do only if the JS rule IS the Python rule."""

    CASES = [
        {'removed': [{'i': 0, 'box': [61, 61, 81, 81]}]},
        # IoU 0,444 with the first face : just UNDER the threshold — a drift of the JS threshold
        # would remove it on the page and not in the blur.
        {'removed': [{'i': 0, 'box': [10, 10, 30, 55]}]},
        {'added': [{'i': 0, 'box': [2.5, 3.5, 10.5, 12.5], 'label': 'plate'}]},
        {'added': [{'i': 2, 'box': [1, 1, 9, 9], 'label': 'face'}],
         'removed': [{'i': 0, 'box': [0, 0, 12, 12]}, {'i': 0, 'box': [10, 10, 30, 30]}]},
        {},
    ]

    def _doc(self):
        doc = dets.new_document(media='image', width=100, height=100)
        dets.add(doc, 0, [dets.detection(box=[10, 10, 30, 30], label='face', conf=0.9),
                          dets.detection(box=[60, 60, 80, 80], label='face', conf=0.4)])
        return {k: v for k, v in doc.items() if not k.startswith('_')}

    def test_python_and_js_apply_the_same_corrections(self):
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        engine.eval('var window = {};' + _js('common/js/wama-detections.js'))
        for case in self.CASES:
            with self.subTest(case=case):
                py = dets.apply_corrections(self._doc(), case)
                js = json.loads(engine.eval(
                    'JSON.stringify(window.WamaDetections.applyCorrections(%s, %s))'
                    % (json.dumps(self._doc()), json.dumps(case))))
                norm = lambda d: [(f['i'], [(x['label'], x['box'], bool(x.get('manual')))
                                            for x in f['d']]) for f in sorted(d['frames'], key=lambda f: f['i'])]
                self.assertEqual(norm(py), norm(js))
                self.assertEqual(py.get('corrected'), js.get('corrected'))

    def test_moving_a_detection_removes_it_and_adds_it_where_it_was_put(self):
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        engine.eval('var window = {};' + _js('common/js/wama-detections.js'))
        value = json.loads(engine.eval(
            'var D = window.WamaDetections, doc = %s;'
            'var o = D.objects(doc, {}, 0)[0];'
            'JSON.stringify(D.move({}, o, [12, 12, 32, 32], 0))' % json.dumps(self._doc())))
        self.assertEqual([{'i': 0, 'box': [10, 10, 30, 30]}], value['removed'])
        self.assertEqual([{'i': 0, 'box': [12, 12, 32, 32], 'label': 'face'}], value['added'])

    def test_the_offered_classes_come_from_the_server_then_the_corrections(self):
        """2026-11-24 (A.1) : the classes a zone can take are the surface's `context.classes`, read
        on the server under their common name (`License_Plate` and `license plate` were two
        offers) ; the document's own labels only when the surface gives none."""
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        engine.eval('var window = {};' + _js('common/js/wama-detections.js'))
        call = ('JSON.stringify(window.WamaDetections.labelChoices({context: function () { return %s; },'
                ' reads: function () { return {detections: %s}; },'
                ' value: function () { return {added: [{label: "logo"}, {label: "plate"}]}; }}))')
        doc = json.dumps({'frames': [{'i': 0, 'd': [{'label': 'License_Plate'}]}]})
        self.assertEqual(['license plate', 'face', 'logo', 'plate'],
                         json.loads(engine.eval(call % ('{classes: ["license plate", "face"]}', doc))))
        self.assertEqual(['License_Plate', 'logo', 'plate'],
                         json.loads(engine.eval(call % ('{}', doc))))


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class ReviewSurfaceViewsTest(TestCase):

    def setUp(self):
        from wama.anonymizer.models import Media
        from wama.common.utils.media_paths import app_media_dir, get_app_media_path
        _remove_throwaway_media(self)
        self.user = get_user_model().objects.create_user('surface_owner', password='x')
        self.other = get_user_model().objects.create_user('surface_other', password='x')
        folder = get_app_media_path('anonymizer', self.user.id, 'input')
        folder.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(folder / 'street.png'), np.zeros((40, 60, 3), np.uint8))
        doc = dets.new_document(media='image', width=60, height=40)
        dets.add(doc, 0, [dets.detection(box=[5, 5, 20, 20], label='face', conf=0.8)])
        out = get_app_media_path('anonymizer', self.user.id, 'output')
        out.mkdir(parents=True, exist_ok=True)
        dets.write(str(out / 'street_detections.json'), doc)
        self.media = Media.objects.create(
            user=self.user, file_ext='.png', media_type='image', classes2blur=['face'],
            file=f"{app_media_dir('anonymizer', self.user.id, 'input')}/street.png",
            detections_file=f"{app_media_dir('anonymizer', self.user.id, 'output')}/street_detections.json")
        self.base = f'/common/surface/anonymizer/review/{self.media.pk}/'

    def test_the_owner_opens_the_page_and_reads_the_data(self):
        self.client.force_login(self.user)
        page = self.client.get(self.base)
        self.assertEqual(200, page.status_code)
        self.assertContains(page, 'brick-image-boxes.js')
        self.assertContains(page, 'gridstack-13.3.0/gridstack-all.js')
        data = self.client.get(self.base + 'data/').json()
        self.assertTrue(data['reads']['image'].endswith('street.png'))
        self.assertEqual([5, 5, 20, 20], data['reads']['detections']['frames'][0]['d'][0]['box'])
        self.assertEqual({'classes': ['face']}, data['context'])
        self.assertTrue(data['can_edit'])

    def test_a_saved_correction_is_validated_and_kept_apart(self):
        self.client.force_login(self.user)
        value = {'added': [{'i': 0, 'box': [30, 5, 45, 18], 'label': 'face'}],
                 'removed': [{'i': 0, 'box': [5, 5, 20, 20]}]}
        res = self.client.post(self.base + 'save/', json.dumps({'value': value}),
                               content_type='application/json')
        self.assertEqual(200, res.status_code, res.content)
        self.media.refresh_from_db()
        self.assertEqual(value['removed'], self.media.detection_corrections['removed'])
        bad = self.client.post(self.base + 'save/', json.dumps({'value': {'added': [{'box': [9, 9, 1, 1]}]}}),
                               content_type='application/json')
        self.assertEqual(400, bad.status_code, 'an inverted box is refused')

    def test_a_saved_correction_is_a_gesture_that_undoes(self):
        """A hand correction of a DATA field is a GESTURE of the card's history (2026-12-13 : the old
        « Versions » window of the pages, one revision per save, joined the history) : undoing gives
        the state from before back — a correction saved before the history included ; a save that
        changes nothing records nothing ; no revision « corrigé à la main » is written any more."""
        from wama.common.models import CardGesture, ItemRevision
        from wama.common.services import card_history
        self.client.force_login(self.user)
        post = lambda value: self.client.post(self.base + 'save/', json.dumps({'value': value}),
                                              content_type='application/json')
        gestures = lambda: CardGesture.objects.filter(app='anonymizer', object_id=str(self.media.pk))
        old = {'removed': [{'i': 0, 'box': [5.0, 5.0, 20.0, 20.0]}]}
        type(self.media).objects.filter(pk=self.media.pk).update(detection_corrections=old)
        first = {'added': [{'i': 0, 'box': [30.0, 5.0, 45.0, 18.0], 'label': 'face'}], 'removed': []}
        self.assertEqual(200, post(first).status_code)
        self.assertEqual(200, post(first).status_code)
        self.assertEqual(1, gestures().count(), 'nothing changed : no second gesture')
        self.assertEqual('surface_owner', gestures().get().user.username)
        self.assertFalse(ItemRevision.objects.filter(app='anonymizer', object_id=self.media.pk).exists())
        self.assertEqual({'revisions': [], 'keeps': False}, self.client.get(self.base + 'revisions/').json(),
                         'no version kept, versions never switched on : the brick says nothing')
        self.media.refresh_from_db()
        card_history.step(self.media, target='edit:detection_corrections', user=self.user)
        self.media.refresh_from_db()
        self.assertEqual(old['removed'], self.media.detection_corrections['removed'],
                         'undoing gives the state from before back')
        self.assertEqual([], self.media.detection_corrections.get('added', []),
                         'in the canonical form the page writes (an empty `added`)')
        self.client.force_login(self.other)
        self.assertEqual(404, self.client.get(self.base + 'revisions/').status_code)

    def test_someone_else_neither_reads_nor_writes(self):
        self.client.force_login(self.other)
        self.assertEqual(404, self.client.get(self.base).status_code)
        res = self.client.post(self.base + 'save/', json.dumps({'value': {}}),
                               content_type='application/json')
        self.assertEqual(404, res.status_code)

    def test_a_video_opens_in_its_own_page_and_corrects_one_frame(self):
        """2026-11-15 : the edit page follows the nature of the medium. A video is refused by the
        page of the image (said, 409) and opens in `review_video` — the file read as a VIDEO, the
        same layer of corrections, each one carrying the index of ITS frame, that the blur
        applies on that frame alone."""
        type(self.media).objects.filter(pk=self.media.pk).update(media_type='video')
        self.client.force_login(self.user)
        page = self.client.get(self.base)
        self.assertContains(page, "pas celle de cet élément")
        self.assertEqual(409, self.client.get(self.base + 'data/').status_code)
        base = f'/common/surface/anonymizer/review_video/{self.media.pk}/'
        page = self.client.get(base)
        self.assertEqual(200, page.status_code)
        self.assertContains(page, 'brick-image-boxes.js')
        self.assertContains(page, 'brick-media-transport.js')
        data = self.client.get(base + 'data/').json()
        self.assertTrue(data['reads']['video'].endswith('street.png'), 'the file of the card')
        self.assertTrue(data['can_edit'])
        # A medium the browser cannot play is read through its PLAYBACK COPY when it has one, up
        # to date (2026-11-16, Fabien : « je vois les boîtes, mais pas la vidéo ») — the rule of
        # the preview, `video_compat.playback_copy_for` ; a copy older than the original is not.
        from wama.common.utils.video_compat import playback_copy_rel
        copy = Path(settings.MEDIA_ROOT) / playback_copy_rel(self.media.file.name)
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(b'playback')
        served = self.client.get(base + 'data/').json()['reads']['video']
        self.assertTrue(served.endswith('/.preview/anonymizer/input/street.png.mp4'), served)
        os.utime(copy, (1, 1))
        self.assertTrue(self.client.get(base + 'data/').json()['reads']['video'].endswith('street.png'),
                        'a stale copy is not served')
        copy.unlink()
        # What the page must SAY of the reading travels with the medium (`video_compat.playback_state`),
        # on opening only — the light re-read of the state does not probe the file again.
        preparing = {'playback': 'preparing', 'reason': 'conteneur avi'}
        from unittest import mock
        with mock.patch('wama.common.utils.video_compat.playback_state', return_value=preparing) as said:
            self.assertEqual(preparing, self.client.get(base + 'data/').json()['media']['video'])
            self.assertNotIn('video', self.client.get(base + 'data/?only=state').json()['media'])
        self.assertEqual(1, said.call_count)
        value = {'added': [{'i': 12, 'box': [30, 5, 45, 18], 'label': 'face'}],
                 'removed': [{'i': 0, 'box': [5, 5, 20, 20]}]}
        res = self.client.post(base + 'save/', json.dumps({'value': value}),
                               content_type='application/json')
        self.assertEqual(200, res.status_code, res.content)
        self.media.refresh_from_db()
        fixed = dets.apply_corrections(dets.read(self.media.detections_file.path),
                                       self.media.detection_corrections)
        self.assertEqual([12], [f['i'] for f in fixed['frames']],
                         'frame 0 lost its detection, frame 12 gained the added zone')
        # The object over the whole sequence, asked to the common route : the detector's document,
        # whatever the corrections ; the gap is the card's interpolation setting, given by the
        # surface in its context.
        self.assertIn('chain_gap', data['context'])
        chain = self.client.get(base + 'data/?only=chain&role=detections&i=0&box=5,5,20,20&gap=3').json()
        self.assertEqual([{'i': 0, 'box': [5, 5, 20, 20], 'label': 'face'}], chain['chain'])
        self.assertEqual([], self.client.get(
            base + 'data/?only=chain&role=detections&i=0&box=40,5,55,20').json()['chain'])
        self.assertEqual([], self.client.get(
            base + 'data/?only=chain&role=video&i=0&box=5,5,20,20').json()['chain'], 'not a document')
        self.assertEqual(400, self.client.get(
            base + 'data/?only=chain&role=detections&i=0&box=5,5').status_code)

    def test_a_save_prepared_on_a_stale_state_is_refused_not_written(self):
        self.client.force_login(self.user)
        token = self.client.get(self.base + 'data/').json()['token']
        first = {'removed': [{'i': 0, 'box': [5, 5, 20, 20]}]}
        res = self.client.post(self.base + 'save/', json.dumps({'value': first, 'base': token}),
                               content_type='application/json')
        self.assertEqual(200, res.status_code, res.content)
        # A second page opened on the SAME first state saves after the first one : refused.
        late = self.client.post(self.base + 'save/', json.dumps({'value': {}, 'base': token}),
                                content_type='application/json')
        self.assertEqual(409, late.status_code)
        self.media.refresh_from_db()
        self.assertEqual(first['removed'], self.media.detection_corrections['removed'])
        # The token the first save returned is the current state : accepted.
        ok = self.client.post(self.base + 'save/', json.dumps({'value': {}, 'base': res.json()['token']}),
                              content_type='application/json')
        self.assertEqual(200, ok.status_code, ok.content)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class SurfaceLayoutTest(TestCase):
    """The LAYOUT of each account (2026-10-21, Fabien : everyone arranges the panels, then FREEZES
    the result) — kept per user and per surface, never on the element ; frozen from the start for
    EVERY account while nothing was arranged (the same day : the original layout, locked). Two
    zones : the grid and the COLUMN of the right panel."""

    def setUp(self):
        ReviewSurfaceViewsTest.setUp(self)
        self.url = '/common/surface/anonymizer/review/layout/'

    def _config(self, user):
        self.client.force_login(user)
        return self.client.get(self.base).context['config']

    def _post(self, payload):
        return self.client.post(self.url, json.dumps(payload), content_type='application/json')

    def test_a_frozen_layout_is_kept_for_this_account_only(self):
        # Served with the layout, never kept with it (2026-12-24).
        levels = {'locked': 'resize', 'open': 'all'}
        from wama.common.surfaces import mother_names
        self.assertEqual({'slots': None, 'columns': 48, 'row_height': 11.5, 'frozen': True, 'docked': {}, 'nests': _home(),
                          'home': _home(), 'names': mother_names(), 'tabs': {}, 'removed': [],
                          'added': [], 'collapsed': {}, 'opacity': {}, 'sections': {}, 'side_panels': {}, 'stored': False, 'arranging': levels, 'mark': ''}, self._config(self.user)['layout'])
        place ={'image': {'x': 12, 'y': 0, 'w': 36, 'h': 12}, 'actions': {'x': 0, 'y': 0, 'w': 12, 'h': 5}}
        res = self._post({'slots': place, 'columns': 48, 'row_height': 11.5, 'frozen': True})
        self.assertEqual(200, res.status_code, res.content)
        kept = {k: dict(v, zone='grid') for k, v in place.items()}
        layout = self._config(self.user)['layout']
        self.assertTrue(layout.pop('mark'))
        # What it does not say of the explorer, the page says again (2026-12-28 : « Mes fichiers »).
        self.assertEqual({'slots': kept, 'columns': 48, 'row_height': 11.5, 'frozen': True, 'docked': {},
                          'nests': _home(), 'home': _home(), 'names': mother_names(), 'tabs': {}, 'removed': [],
                          'added': [], 'collapsed': {}, 'opacity': {}, 'sections': {}, 'side_panels': {}, 'stored': True, 'arranging': levels}, layout)
        from wama.common.models import UserAppSetting
        (row,) = UserAppSetting.objects.filter(user=self.user, app='anonymizer')
        self.assertEqual('surface_layout.review', row.name)
        # Another account (who cannot open this element) still has the declared layout.
        from wama.common.surface_views import _layout_of
        from wama.common.surfaces import surface
        self.assertEqual({'slots': None, 'columns': 48, 'row_height': 11.5, 'frozen': True, 'docked': {}, 'nests': _home(),
                          'tabs': {}, 'removed': [],
                          'added': [], 'collapsed': {}, 'opacity': {}, 'sections': {}, 'side_panels': {}, 'stored': False}, _layout_of(surface('anonymizer', 'review'), self.other))

    def test_a_place_that_does_not_say_its_unit_is_read_in_twelfths(self):
        """The grid went from 12 to 48 columns on 2026-12-20 (Fabien : « il nous faut de la
        finesse ») : a layout an account kept before, an arranged page validated before, or one sent
        by a page opened before, says no unit — it is read in TWELFTHS and lands at the SAME place
        (`surfaces.grid_factor`). Nothing is rewritten in the base. The panel column has no unit.
        The ROWS went from 46 to 11.5 px on 2026-12-21 (Fabien : « il faut affiner comme on a fait
        pour la largeur ») : the same, in both zones and for the weights of a stack
        (`surfaces.row_factor`) — a height said in rows of 46 px lands at the SAME height ; a row
        that is not a whole multiple of the day's is refused, never guessed."""
        from wama.common.models import UserAppSetting
        from wama.common.surface_views import _layout_of
        from wama.common.surfaces import grid_factor, row_factor, surface
        self.assertEqual((4, 4, 1), (grid_factor(None), grid_factor(12), grid_factor(48)))
        self.assertEqual((4, 4, 1), (row_factor(None), row_factor(46), row_factor(11.5)))
        for bad in (20, 5, 'x'):
            with self.assertRaises(ValueError):
                row_factor(bad)
        old = {'image': {'x': 3, 'y': 0, 'w': 9, 'h': 12}, 'actions': {'x': 0, 'y': 2, 'w': 1, 'h': 5, 'zone': 'panel'}}
        # Kept in the base before the change : read at the same place, in the unit of the day.
        UserAppSetting.objects.create(user=self.user, app='anonymizer', name='surface_layout.review',
                                      value={'slots': old, 'frozen': True})
        read = _layout_of(surface('anonymizer', 'review'), self.user)
        self.assertEqual({'image': {'x': 12, 'y': 0, 'w': 36, 'h': 48, 'zone': 'grid'},
                          'actions': {'x': 0, 'y': 8, 'w': 1, 'h': 20, 'zone': 'panel'}}, read['slots'])
        self.assertEqual((48, 11.5), (read['columns'], read['row_height']))
        # Sent by a page opened before : the same.
        self.client.force_login(self.user)
        res = self._post({'slots': old, 'frozen': True})
        self.assertEqual(200, res.status_code, res.content)
        self.assertEqual(read['slots'], res.json()['layout']['slots'])
        # Counter-proof : said in the unit of the day, nothing is multiplied.
        now = self._post({'slots': read['slots'], 'columns': 48, 'row_height': 11.5,
                          'frozen': True}).json()['layout']
        self.assertEqual(read['slots'], now['slots'])
        # The weights of an old stack too, read as a composed brick (2026-12-21) ; and a row the
        # day's does not divide is refused.
        piled = self._post({'slots': None, 'stacks': {'image': [{'id': 'image', 'h': 3}, {'id': 'actions', 'h': 1}]}})
        self.assertEqual([12, 4], [e['size'] for e in piled.json()['layout']['nests']['image']['rows']])
        self.assertEqual(400, self._post({'slots': old, 'columns': 12, 'row_height': 20}).status_code)

    def test_back_to_the_declared_layout_keeps_following_the_surface(self):
        self.client.force_login(self.user)
        levels = {'locked': 'resize', 'open': 'all'}
        self._post({'slots': {'image': {'x': 0, 'y': 0, 'w': 6, 'h': 6}}})
        self._post({'slots': None, 'frozen': False})
        layout = self._config(self.user)['layout']
        self.assertTrue(layout.pop('mark'), 'what the page read, sent back with its next gesture')
        layout.pop('names')
        self.assertEqual({'slots': None, 'columns': 48, 'row_height': 11.5, 'frozen': False, 'docked': {},
                          'nests': _home(), 'home': _home(), 'tabs': {}, 'removed': [],
                          'added': [], 'collapsed': {}, 'opacity': {}, 'sections': {}, 'side_panels': {}, 'stored': True, 'arranging': levels}, layout)

    def test_a_folded_brick_is_kept_where_it_differs_from_what_the_page_says(self):
        """FOLD a brick to its title, by choice (2026-12-23, `WAMA_VOLETS §3-ter`, first need of the
        composed card) : kept with the layout only where it differs from the slot's declaration
        (`BrickSlot.collapsed`), so a page that changes its mind reaches who said nothing. A folded
        panel keeps the height it has OPEN beside its place, in the unit of the day. A fold alone is
        a change worth keeping ; undone, nothing is left in the base."""
        from dataclasses import replace

        from wama.common.models import UserAppSetting
        from wama.common.surfaces import clean_layout, surface
        from wama.common.utils.volet import is_arranged, layout_changes
        self.client.force_login(self.user)
        kept = self._post({'slots': None, 'collapsed': {'image': True, 'actions': False, 'gone': True}})
        self.assertEqual(200, kept.status_code, kept.content)
        self.assertEqual({'image': True}, kept.json()['layout']['collapsed'], 'known, and different')
        self.assertEqual({'image': True}, self._config(self.user)['layout']['collapsed'])
        self.assertEqual(200, self._post({'slots': None, 'frozen': True, 'collapsed': {}}).status_code)
        self.assertFalse(UserAppSetting.objects.filter(user=self.user, name='surface_layout.review').exists(),
                         'unfolded again : nothing differs, nothing is kept')
        for bad in ('image', ['image'], {'image': 'yes'}, {'image': 1}):
            self.assertEqual(400, self._post({'slots': None, 'collapsed': bad}).status_code, bad)
        place = {'x': 0, 'y': 0, 'w': 48, 'h': 1}
        said = self._post({'slots': {'image': dict(place, open=6)}, 'columns': 48}).json()['layout']
        self.assertEqual((4, 24), (said['slots']['image']['h'], said['slots']['image']['open']))
        for bad in (0, -3, 'x', 100000):
            self.assertEqual(400, self._post({'slots': {'image': dict(place, open=bad)}, 'columns': 48,
                                              'row_height': 11.5}).status_code, bad)
        # What the PAGE declares : folded from the start, unfolding is what is kept — and said.
        found = surface('anonymizer', 'review')
        folded = replace(found, slots=tuple(replace(s, collapsed=True) if s.id == 'image' else s for s in found.slots))
        self.assertIs(True, next(s for s in folded.slots if s.id == 'image').to_dict()['collapsed'])
        self.assertNotIn('collapsed', found.slots[0].to_dict())
        self.assertEqual({}, clean_layout(folded, {'collapsed': {'image': True}})['collapsed'])
        opened = clean_layout(folded, {'frozen': True, 'collapsed': {'image': False}})
        self.assertEqual({'image': False}, opened['collapsed'])
        self.assertTrue(is_arranged(opened))
        changes = {entry['key']: entry for entry in layout_changes(folded, opened)}
        self.assertEqual(['expanded'], list(changes))
        # The height of a folded panel is its title's : never said as a resize.
        slots = {s.id: {'x': s.x, 'y': s.y, 'w': s.w, 'h': s.h, 'zone': s.zone} for s in found.slots}
        slots['image'].update(h=3, open=slots['image']['h'])
        closed = clean_layout(found, {'slots': slots, 'columns': 48, 'row_height': 11.5, 'frozen': True,
                                      'collapsed': {'image': True}})
        self.assertEqual(['collapsed'], [entry['key'] for entry in layout_changes(found, closed)])

    def test_the_side_panels_keep_the_size_and_the_edge_the_account_gave_them(self):
        """The panels of the page are narrow by default and adjustable at will (Fabien, 2026-12-23,
        `WAMA_VOLETS §3-ter`, step 4.3) : a width in px, kept with the layout of the page, served
        BEFORE the first paint, said among the changes ; alone, it asks no grid. Since 2026-12-24 the
        EDGE of the page where each one is, and its height once it lies along the top or the bottom :
        the right one lying down is a grid like the centre's. Since 2026-12-25 (Fabien : a side panel « doit
        avoir les comportements des briques UI ») the two stand SIDE BY SIDE at one edge — `inner` says which
        one is on the centre's side — or one is a TAB of the other ; two at one edge were refused before."""
        from wama.common.surfaces import (GRID_COLUMNS, SIDE_PANEL_HEIGHTS, SIDE_PANEL_WIDTHS, SIDE_PANELS,
                                          clean_layout, surface)
        from wama.common.utils.volet import is_arranged, layout_changes
        self.client.force_login(self.user)
        res = self._post({'slots': None, 'frozen': True,
                          'side_panels': {'right_panel': {'width': 480}, 'gone': {'width': 300}}})
        self.assertEqual({'right_panel': {'width': 480}}, res.json()['layout']['side_panels'])
        page = self.client.get(self.base)
        self.assertEqual({'right_panel': {'width': 480}}, page.context['config']['layout']['side_panels'])
        html = page.content.decode()
        self.assertLess(html.index('--wama-right-width: 480px;'), html.index('</head>'), 'before the first paint')
        self.assertNotIn('--wama-left-width', html)
        low, high = SIDE_PANEL_WIDTHS
        for bad in ('wide', ['right_panel'], {'right_panel': 480}, {'right_panel': {'width': low - 1}},
                    {'right_panel': {'width': high + 1}}, {'right_panel': {'width': '480'}},
                    {'right_panel': {'width': True}}, {'right_panel': {}}):
            self.assertEqual(400, self._post({'slots': None, 'side_panels': bad}).status_code, bad)
        found = surface('anonymizer', 'review')
        wide = clean_layout(found, {'frozen': True, 'side_panels': {'left_panel': {'width': 320}}})
        self.assertFalse(is_arranged(wide), 'no brick moved : the page needs no grid')
        self.assertEqual([('side_panels', [f"{SIDE_PANELS['left_panel']} : 320 px"])],
                         [(entry['key'], entry['names']) for entry in layout_changes(found, wide)])
        self.assertEqual([('side_panels', [f"{SIDE_PANELS['left_panel']} : celle de la page"])],
                         [(entry['key'], entry['names'])
                          for entry in layout_changes(found, clean_layout(found, {'frozen': True}), wide)])
        self._post({'slots': None, 'frozen': True, 'side_panels': {}})
        self.assertNotIn('--wama-right-width', self.client.get(self.base).content.decode())
        low, high = SIDE_PANEL_HEIGHTS
        for bad in ({'right_panel': {'height': low - 1}}, {'right_panel': {'height': high + 1}},
                    {'right_panel': {'edge': 'middle'}}, {'right_panel': {'edge': 'left', 'inner': 'yes'}}):
            self.assertEqual(400, self._post({'slots': None, 'side_panels': bad}).status_code, bad)
        kept = lambda **said: {k: v for k, v in clean_layout(found, {'frozen': True, **said}).items()   # noqa: E731
                               if k in ('side_panels', 'docked')}
        # One form : exactly one of the two says it is the inner one, none when they are apart.
        self.assertEqual({'right_panel': {'edge': 'left'}, 'left_panel': {'inner': True}},
                         kept(side_panels={'right_panel': {'edge': 'left'}})['side_panels'])
        self.assertEqual({'right_panel': {'edge': 'top', 'inner': True}, 'left_panel': {'edge': 'top'}},
                         kept(side_panels={'right_panel': {'edge': 'top', 'inner': True},
                                           'left_panel': {'edge': 'top'}})['side_panels'])
        self.assertEqual({'left_panel': {'width': 300}},
                         kept(side_panels={'left_panel': {'width': 300, 'inner': True}})['side_panels'])
        # A TAB of the other : no edge of its own, its own tabs follow it in the one row, and the host may
        # show it ; a loop is refused, itself or a real edge under its name is not an edge.
        tabbed = kept(docked={'right_panel': [['left_panel']], 'left_panel': [['image']]},
                      side_panels={'left_panel': {'edge': 'top', 'width': 300, 'inner': True},
                                   'right_panel': {'edge': 'bottom', 'front': 'left_panel'}})
        self.assertEqual({'docked': {'right_panel': [['left_panel', 'image']]},
                          'side_panels': {'left_panel': {'width': 300},
                                          'right_panel': {'edge': 'bottom', 'front': 'left_panel'}}}, tabbed)
        self.assertEqual({'docked': {}, 'side_panels': {}},
                         kept(docked={'right_panel': [['right_panel']], 'top': [['left_panel']]},
                              side_panels={'right_panel': {'front': 'left_panel'}}), 'not its tab : itself')
        self.assertEqual(400, self._post({'slots': None, 'docked': {'left_panel': [['right_panel']],
                                                                    'right_panel': [['left_panel']]}}).status_code)
        # …and the sections of a tab have the columns of the panel that carries it.
        self.assertEqual(200, self._post({'slots': {'image': {'x': 24, 'y': 0, 'w': 24, 'h': 8, 'zone': 'panel'}},
                                          'columns': GRID_COLUMNS, 'row_height': 11.5, 'frozen': True,
                                          'docked': {'left_panel': [['right_panel']]},
                                          'side_panels': {'left_panel': {'edge': 'top'}}}).status_code)
        at_home = self._post({'slots': None, 'frozen': True, 'side_panels': {'right_panel': {'edge': 'right'}}})
        self.assertEqual({}, at_home.json()['layout']['side_panels'], 'its own edge is not a choice')
        swapped = {'left_panel': {'edge': 'right'}, 'right_panel': {'edge': 'left'}}
        self.assertEqual(swapped, clean_layout(found, {'frozen': True, 'side_panels': swapped})['side_panels'])
        lying = {'right_panel': {'edge': 'bottom', 'height': 240}}
        place = {'x': 24, 'y': 0, 'w': 24, 'h': 8, 'zone': 'panel'}
        said = self._post({'slots': {'image': place}, 'columns': GRID_COLUMNS, 'row_height': 11.5, 'frozen': True,
                           'side_panels': lying}).json()['layout']
        self.assertEqual((lying, 24, 24), (said['side_panels'], said['slots']['image']['x'], said['slots']['image']['w']))
        self.assertEqual(400, self._post({'slots': {'image': place}, 'columns': GRID_COLUMNS, 'row_height': 11.5})
                         .status_code, 'a column has one column')
        html = self.client.get(self.base).content.decode()
        head = html[:html.index('</head>')]
        self.assertIn("right: 'bottom'", head, 'before the first paint')
        self.assertIn('--wama-right-height: 240px;', head)
        down = clean_layout(found, {'frozen': True, 'side_panels': lying})
        self.assertTrue(is_arranged(down), 'its sections go side by side : the grid does it')
        self.assertEqual([[f"{SIDE_PANELS['right_panel']} : en bas, 240 px de haut"]],
                         [entry['names'] for entry in layout_changes(found, down)])

    def test_undeclared_panels_are_dropped_and_a_place_outside_the_grid_is_refused(self):
        self.client.force_login(self.user)
        res = self._post({'slots': {'image': {'x': 0, 'y': 0, 'w': 48, 'h': 4},
                                    'gone': {'x': 0, 'y': 4, 'w': 8, 'h': 2}}, 'columns': 48, 'row_height': 11.5})
        self.assertEqual({'image': {'x': 0, 'y': 0, 'w': 48, 'h': 4, 'zone': 'grid'}},
                         res.json()['layout']['slots'])
        for bad in ({'x': 32, 'y': 0, 'w': 24, 'h': 4}, {'x': 0, 'y': -1, 'w': 8, 'h': 2},
                    {'x': 0, 'y': 0, 'w': 0, 'h': 2}, {'x': 'a', 'y': 0, 'w': 8, 'h': 2}, 'x'):
            self.assertEqual(400, self._post({'slots': {'image': bad}, 'columns': 48,
                                              'row_height': 11.5}).status_code, bad)
        # An UNIT the grid does not divide into is refused, never guessed (2026-12-20).
        self.assertEqual(400, self._post({'slots': {'image': {'x': 0, 'y': 0, 'w': 5, 'h': 4}},
                                          'columns': 5}).status_code)
        self.assertEqual(400, self._post(['frozen']).status_code)
        self.assertEqual(404, self.client.post('/common/surface/anonymizer/nothing/layout/', '{}',
                                               content_type='application/json').status_code)

    def test_every_account_opens_frozen_until_it_decides(self):
        self.assertTrue(self._config(self.user)['layout']['frozen'])
        self._post({'slots': None, 'frozen': False})
        self.assertFalse(self._config(self.user)['layout']['frozen'])

    def test_a_place_in_the_panel_column_is_kept_with_its_zone(self):
        self.client.force_login(self.user)
        place = {'x': 0, 'y': 3, 'w': 1, 'h': 5, 'zone': 'panel'}
        today = {'row_height': 11.5}
        res = self._post({'slots': {'actions': place}, **today})
        self.assertEqual({'actions': place}, res.json()['layout']['slots'])
        # A height set BY HAND is kept (2026-11-18 in the panel, 2026-12-19 in the centre too), and
        # only `True`.
        sized = {**place, 'sized': True}
        self.assertEqual({'actions': sized}, self._post({'slots': {'actions': sized}, **today}).json()['layout']['slots'])
        self.assertNotIn('sized', self._post({'slots': {'actions': {**place, 'sized': 'yes'}}, **today})
                         .json()['layout']['slots']['actions'])
        in_grid = {'x': 0, 'y': 3, 'w': 16, 'h': 5, 'zone': 'grid', 'sized': True}
        self.assertEqual({'actions': in_grid},
                         self._post({'slots': {'actions': in_grid}, 'columns': 48, **today}).json()['layout']['slots'])
        for bad in ({'x': 0, 'y': 0, 'w': 2, 'h': 2, 'zone': 'panel'},
                    {'x': 1, 'y': 0, 'w': 1, 'h': 2, 'zone': 'panel'},
                    {'x': 0, 'y': 0, 'w': 2, 'h': 2, 'zone': 'sidebar'}):
            self.assertEqual(400, self._post({'slots': {'actions': bad}}).status_code, bad)

    def test_a_docked_panel_is_kept_with_the_layout_of_the_account(self):
        """2026-10-26, Fabien : « locker le transport en bas ou en haut de page pour qu'il ne
        défile pas » — the edge a panel is pinned to, kept with the layout ; declared panels and
        known edges only."""
        self.client.force_login(self.user)
        res = self._post({'slots': None, 'docked': {'bottom': [['actions'], ['gone']]}})
        self.assertEqual(200, res.status_code, res.content)
        self.assertEqual({'bottom': [['actions']]}, res.json()['layout']['docked'])
        self.assertEqual({'bottom': [['actions']]}, self._config(self.user)['layout']['docked'])
        for bad in ({'middle': [['actions']]}, ['actions'], {'bottom': ['actions']},
                    {'bottom': [['actions']], 'top': [['actions']]}, {'actions': 'middle'}):
            self.assertEqual(400, self._post({'docked': bad}).status_code, bad)
        # The same day: left and right too — a fixed COLUMN while the centre scrolls.
        res = self._post({'docked': {'left': [['actions']], 'right': [['objects']]}})
        self.assertEqual({'left': [['actions']], 'right': [['objects']]}, res.json()['layout']['docked'])
        # 2026-10-27, Fabien: a small panel « se placerait à côté, collé au transport » — ROWS of
        # panels side by side, in the order kept (a list: jsonb does not keep the keys' order).
        res = self._post({'docked': {'bottom': [['image'], ['objects', 'actions']]}})
        self.assertEqual({'bottom': [['image'], ['objects', 'actions']]}, res.json()['layout']['docked'])
        self.assertEqual({'bottom': [['image'], ['objects', 'actions']]},
                         self._config(self.user)['layout']['docked'])
        # A layout kept before the rows (`{id: edge}`) is read in today's shape, by the page too.
        from wama.common.utils.user_settings import save_user_app_settings
        save_user_app_settings(self.user, 'anonymizer', {'surface_layout.review': {
            'slots': None, 'frozen': False, 'docked': {'actions': 'bottom', 'image': 'top'}}})
        self.assertEqual({'bottom': [['actions']], 'top': [['image']]},
                         self._config(self.user)['layout']['docked'])
        engine = _js(LAYOUT_JS)
        self.assertIn('docked: layout.docked || {}', engine, 'the pin travels with the layout')
        self.assertIn('rec.dockBtn = toolButton(', engine, 'every panel can be pinned')
        # Its pin is offered FROZEN too : declared in the registry (2026-12-24), not by its script.
        from wama.common.surfaces import brick_limits
        self.assertEqual({'dockable': True}, brick_limits('media_transport'))
        self.assertNotIn('dockable: true', _js('common/js/surfaces/brick-media-transport.js'))

    def test_the_kernel_reads_the_bounds_the_server_applies(self):
        """The row ceiling and the pin edges are served with the surface, never copied in the
        kernel: an edge the server would refuse is never offered."""
        from wama.common.surfaces import DOCK_EDGES, MAX_LAYOUT_ROWS
        self.client.force_login(self.user)
        surface = self._config(self.user)['surface']
        self.assertEqual(MAX_LAYOUT_ROWS, surface['max_rows'])
        self.assertEqual(list(DOCK_EDGES), surface['dock_edges'])
        kernel, engine = _js('common/js/surfaces/wama-surface.js'), _js(LAYOUT_JS)
        self.assertIn('maxRows: surface.max_rows, dockEdges: surface.dock_edges', kernel)
        self.assertIn('var MAX_ROWS = opts.maxRows || Infinity;', engine)
        # The edges are common to every engine (`WamaLayout.edges`, 2026-12-15): handed over as is.
        self.assertIn('layout: layout, dockEdges: opts.dockEdges,', engine)
        self.assertIn('host.dockEdges.indexOf(c[0])', _js(INTERFACE_JS))
        self.assertNotIn(f'MAX_ROWS = {MAX_LAYOUT_ROWS}', engine, 'the ceiling is read, not copied')
        self.assertNotIn(f'maxRows: {MAX_LAYOUT_ROWS}', kernel, 'the ceiling is read, not copied')

    def test_a_docked_panel_stops_at_the_header_and_the_footer(self):
        """Same day, Fabien: pinned to the top it went UNDER the fixed header, unusable. A pinned
        panel is set between the header and the footer, by the heights the side panels read."""
        from pathlib import Path
        css = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'css'
               / 'wama-surface.css').read_text(encoding='utf-8')
        frame = css.split('.wama-dock-frame {', 1)[1].split('}', 1)[0]
        for bound in ('top: calc(var(--fm-header-height', 'bottom: calc(var(--fm-footer-height',
                      'left: var(--wama-left-gutter', 'right: var(--wama-right-gutter',
                      'var(--wama-top-gutter', 'var(--wama-bottom-gutter'):
            self.assertIn(bound, frame)
        # 2026-10-27, Fabien: « une garde permanente pour ne jamais avoir d'élément masqué par le
        # header ou le pied de page ». The FRAME is the only fixed element of a surface: a pinned
        # panel is laid out inside it, never placed on its own over the page.
        rules = [b.split('{', 1)[0].strip() for b in css.split('}') if 'position: fixed' in b]
        # …and the bubble « who wrote this » (2026-12-31), a layer set where it was asked, between the same bounds.
        self.assertEqual(['.wama-dock-frame', '.wama-authors-panel'], [r.split('\n')[-1].strip() for r in rules])
        for bound in ("edge('--fm-header-height')", "edge('--fm-footer-height')"):
            self.assertIn(bound, _js('common/js/surfaces/wama-edit-authors.js'))
        # The edges are common to every engine since 2026-12-15 (`WamaLayout.edges`).
        engine, common = _js(LAYOUT_JS), _js(INTERFACE_JS)
        self.assertIn("row.appendChild(host.elementOf(key))", common, 'a pinned panel goes into its row')
        self.assertIn("region.appendChild(row)", common)
        # Its size is READ from its place (cells × the size of a cell, that the engine gives),
        # never measured on a panel just rebuilt (46 px).
        self.assertIn("return Math.round(place[s.field] * s.unit);", common)
        self.assertIn(": { field: 'h', unit: CELL_HEIGHT, max: MAX_ROWS };", engine)
        for code in (engine, common):
            self.assertNotIn("offsetHeight + 'px'", code)

    def test_pinned_rows_put_a_panel_beside_another(self):
        """`WamaLayout.docks` in V8, on the SERVED file (2026-10-27, Fabien: a small panel « se
        placerait à côté, collé au transport »): pinned to an edge = a new row at the OUTER side;
        beside a panel = right after it in its row; a new head keeps the place; an emptied row
        goes. And the tool that needs no full row DECLARES its width."""
        from py_mini_racer import MiniRacer
        from pathlib import Path
        engine = MiniRacer()
        engine.eval('var window = {};' + (Path(settings.BASE_DIR) / 'staticfiles' / INTERFACE_JS)
                    .read_text(encoding='utf-8'))
        got = json.loads(engine.eval("""(function () {
            var D = window.WamaLayout.docks, d = {};
            d = D.put(d, 'timeline', 'bottom');
            d = D.put(d, 'transport', 'bottom');
            var two = d;
            d = D.put(d, 'writing', 'bottom', 'transport');
            var beside = d;
            d = D.put(d, 'image', 'top');
            d = D.put(d, 'objects', 'top');
            var top = d.top;
            d = D.renamed(d, 'transport', 'audio');
            var renamed = d.bottom;
            d = D.without(D.without(d, 'audio'), 'writing');
            return JSON.stringify([two, beside, top, renamed, d.bottom, D.edgeOf(d, 'image'),
                                   D.together(beside, 'transport', 'writing'),
                                   D.together(beside, 'timeline', 'writing')]);
        })()"""))
        self.assertEqual([{'bottom': [['timeline'], ['transport']]},
                          {'bottom': [['timeline'], ['transport', 'writing']]},
                          [['objects'], ['image']],
                          [['timeline'], ['audio', 'writing']],
                          [['timeline']], 'top', True, False], got)
        self.assertEqual({'bottom': [['writing', 'transport']]}, json.loads(engine.eval(
            "JSON.stringify(window.WamaLayout.docks.put({bottom: [['transport']]}, 'writing', "
            "'bottom', 'transport', true))")), 'dropped on the left side: before it')
        # Under the name of a side panel (2026-12-25) : ONE row, its tabs ; what the page declares there
        # (`dock`) is there as long as the layout says nothing of it.
        self.assertEqual([[['a', 'b']], [['b', 'a']], [['p']], None, None], json.loads(engine.eval("""(function () {
            var L = window.WamaLayout, slots = [{id: 'a'}, {id: 'p', dock: 'left_panel'}], at = function (l) {
                return L.homeDocks(l, slots).left_panel || null; };
            return JSON.stringify([L.docks.put({left_panel: [['a']]}, 'b', 'left_panel').left_panel,
                L.docks.put({left_panel: [['a']]}, 'b', 'left_panel', 'a', true).left_panel,
                at({docked: {}}), at({docked: {top: [['p']]}}), at({docked: {}, slots: {p: {x: 0}}})]); })()""")))
        writing = _js('common/js/surfaces/brick-playback-writing.js')
        self.assertIn("rowWidth: '17rem'", writing, 'a menu does not need the whole row')

    def test_dragging_a_panel_goes_through_the_common_gestures(self):
        """2026-10-27, Fabien: « par simple drag&drop aux extrémités de la zone centrale, on
        visualise directement si l'élément va se fixer ». The pointer is followed by the common
        brick (`WamaGestures.track`: the page panel's drag is gridstack's, the pinned one's and a
        tab's are ours), never by listeners of the kernel's own; every cue is drawn INSIDE the
        frame; a drop goes through the very gestures of the menus.
        2026-12-21 (Fabien, ONE drop grammar, aligned on Adobe Premiere, `WAMA_VOLETS §3-ter`) : a
        title SUPERPOSES, a joined seam inserts, the side of a pinned panel puts beside. The same
        evening, Fabien: « il faut garder les zones et les afficher comme c'était déjà le cas » —
        the EDGE ZONES of the central zone (the frame) are back and PLACE a panel on that side
        (nesting by zone), and the centre of a pinned panel NESTS into it (« déposer à l'intérieur
        d'une brique UI hors des bords place la brique à l'intérieur »)."""
        engine, common = _js(LAYOUT_JS), _js(INTERFACE_JS)
        # the page panel's pointer, a tab's drag out of its group (2026-12-21) and a daughter
        # brick's drag out of its composition (2026-12-22), in the engine; the row grip
        # (2026-10-28) and the pinned panel's drag, common to every engine since 2026-12-15
        # (`WamaLayout.edges`)
        # … a tab, a part, since 2026-12-23 the border of two sisters of a composition, and since
        # 2026-12-24 a side panel, by its title
        self.assertEqual(5, engine.count('global.WamaGestures.track('))
        # … and a section of a brick, by its grip (2026-12-31)
        self.assertEqual(3, common.count('global.WamaGestures.track('))
        # (`toolButton` keeps its `mousedown` stopper: a press on a title button is not a drag.)
        for raw in ("addEventListener('pointermove'", "addEventListener('mousemove'",
                    "addEventListener('touchmove'", "addEventListener('touchstart'"):
            self.assertNotIn(raw, engine)
            self.assertNotIn(raw, common)
        for cue in ('frame.appendChild(dropHint)', 'frame.appendChild(dropChip)'):
            self.assertIn(cue, common, 'a cue never goes under the header, the footer or a panel')
        # `settleDrop` (2026-12-05): what a drop does, for a panel of the page and for a brick of the
        # palette alike.
        self.assertIn('settleDrop(d);', common.split('function endDrop()', 1)[1].split('\n        }\n', 1)[0])
        self.assertIn('settleDrop(d);', common.split('function dragIn(', 1)[1].split('\n        }\n', 1)[0])
        # …and for a whole panel led by its caller, the keyboard (2026-12-23)
        self.assertIn('settleDrop(d);', common.split('function dragPanel(', 1)[1].split('\n        }\n', 1)[0])
        drop = common.split('function settleDrop(d)', 1)[1].split('\n        }\n', 1)[0]
        for gesture in ('host.superpose(t.into || t.other, d.key, t.index, t.place)', 'host.moveTo(d.key, t)',
                        'host.insert(d.key, t.plan)', 'host.nest(t.other, d.key, t.place, t.target, t.side)',
                        'Docks.put(layout.docked, d.key, t.edge, t.other, t.before)',
                        'Docks.put(layout.docked, d.key, t.edge))', 'Docks.without(layout.docked, d.key)'):
            self.assertIn(gesture, drop)
        target = common.split('function dropTarget(x, y, key)', 1)[1].split('\n        }\n', 1)[0]
        self.assertIn("return { kind: 'edge', edge: edge,", common.split('function edgeTarget(edge)', 1)[1][:200])
        for kind in ("kind: 'nest'", 'EDGE_ZONE', 'EDGE_FIRST', 'Imbriquer dans',
                     # marche 4 : a brick of the page before the edge zone, which is one level of
                     # its border band there (2026-12-22) and keeps its whole width in the void ;
                     # a pinned panel's bricks offer the same grammar
                     'return sectionTarget(x, y, f, dist, null) || (near ? edgeTarget(near) : null);',
                     'var inner = sectionTarget(x, y, f, dist, other);'):
            self.assertIn(kind, target)
        inside = common.split('function sectionTarget(x, y, f, dist, pinned)', 1)[1].split('\n        }\n', 1)[0]
        for rule in ('var list = (dropping && dropping.sections) || [];',
                     # the band of a shared border, split by level (`levelAt`), the outermost first
                     'var at = levelAt(d[side], dim, levels.length);',
                     'if (lv && lv.frame) return edgeTarget(best.side);',
                     # side by side under the least width of a brick, the side is not offered
                     "if (side && !fitsBeside(s, lv, side, whole.width)) side = '';",
                     "return { kind: 'nest', other: s.key, target: target, side: side || 'bottom', page: !s.docked,"):
            self.assertIn(rule, inside)
        # What is not on screen (behind the other tab of a side panel, in another window) offers nothing.
        self.assertIn('dropping.sections = (host.sections ? host.sections(key) : []).filter(function (s) { return !s.el || inSight(s.el); });', common)
        self.assertIn('s.levels = s.el ? nestLevels(s.el, s.rect, dropping.sections) : {};', common)
        # the old word for a nest is gone ; the centre is no longer a no-op
        for gone in ("kind: 'stack'", 'Empiler', "kind: 'none'"):
            self.assertNotIn(gone, target)
        # the zones are drawn in the frame and lit while dragging (the one that would place, stronger)
        self.assertIn("zone.className = 'wama-dock-zone';", common)
        self.assertIn("dropZones[edge].classList.toggle('is-active', !!t && t.kind === 'edge' && t.edge === edge);",
                      common)
        # the engine nests through the common composed brick — into the open tab of a group too
        # (2026-12-22), what may enter being the interface's rule (`can`) — and says which sections a
        # panel may nest into : those SHOWN
        self.assertIn('nest: function (own, other, at, target, side) {\n'
                      '                nesting.nest(own, other, target == null ? null : target, side, at);', engine)
        self.assertIn('Layout.visibleIds(nesting.treeOf(shownOfPanel(other)), isShown).forEach(function (id) {\n'
                      '                    var section', engine)
        self.assertIn('            sections: pageSections, room: room,', engine)
        # the free room beside a panel, for the composed brick (side by side, each keeps its width)
        self.assertIn('maxRows: MAX_ROWS, room: room, widthIn: widthIn, rowsOf: rowsOf, renested: rearranged,', engine)
        # the engine leads its own drag and hands it to the edges; it says what a drop aims at
        # Through the list of gesture handlers (gridstack keeps one per event, 2026-12-19).
        self.assertIn("onGesture(g, 'dragstart', function (e, el) { pins.startDrop(el && el.dataset.panel, false); });", engine)
        self.assertIn("onGesture(g, 'dragstop', function () {\n                setTimeout(function () {\n"
                      "                    pins.endDrop();", engine)
        # A brick HELD in hand waits for the drop to follow its content : updating the node one drags
        # breaks the end of the gesture in gridstack (2026-12-23) ; played by `centre_layout`.
        self.assertIn("if (node._moving) { heldRefit = true; return; }", engine)
        self.assertIn('titles: pageTitles, cellAt: cellTarget, placeOf: placeOf, superpose: tabbing.superpose,',
                      engine)
        self.assertIn('            moveTo: moveTo,', engine)
        # the nest frame is common too (`WamaLayout.nests`): the engine puts a panel, alone or
        # composed, in a zone
        self.assertIn('layout: layout, placeOf: placeOf, isShown: isShown, take: take, solo: putSolo, nest: buildShell,', engine)
        self.assertIn('Layout.fillNest(content, tree, sectionOf, wireTabs);', engine)
        # (2026-12-22) the title of a DAUGHTER brick takes it out of its composition, by the common
        # drop ; the grid leaves it alone, the title of the first brick shown still moves the whole panel
        self.assertIn("draggable: { handle: '.wama-brick-head', cancel: MEMBER_HEAD },", engine)
        # (2026-12-28 : under the title of a MOTHER brick, every daughter is only herself)
        self.assertIn("rec.head.classList.toggle('is-member', !!tree && (tabbed || !lead || Layout.titled(tree)));", engine)
        self.assertIn('function () { nesting.detach(ids); return true; });',
                      engine.split('function pullPart(ids)', 1)[1].split('\n        }\n', 1)[0])
        self.assertIn('[root].concat(SIDES.map(function (zone) { return sideRoots[zone]; }), dockFrame,\n'
                      '                      Object.keys(pins.covers).map(function (id) { return pins.covers[id].region; })).filter(Boolean)'
                      '.forEach(function (zone) { dragMembers(zone); dragBorders(zone); });', engine)
        self.assertIn("if (head && head.classList.contains('is-member')) return false;", common)
        # …and so is the tab group (`WamaLayout.superposing`), whose order, open tab and head the
        # interface keeps ; the engine puts a group in a zone — one host for both (2026-12-22 : a tab
        # may carry a composition, a composition may become a tab).
        self.assertIn('var placer = { layout: layout, placeOf: placeOf, isShown: isShown, take: take, solo: putSolo, nest: buildShell,\n'
                      '                       tabs: buildTabs, quietly: quietly, wide: onFullGrid, front: shownTab };',
                      engine)
        self.assertIn('Layout.nests(Object.assign({}, placer, {', engine)
        self.assertIn('Layout.superposing(Object.assign({}, placer, {', engine)
        for gone in ('function superpose(', 'function insertTabs(', 'function cleanTabs(', "'wama-brick-tab'",
                     "setAttribute('role', 'tablist')"):
            self.assertNotIn(gone, engine, 'one home for a tab group, its bar included (2026-12-23)')
        for gone in ('function join(', 'function detach(', 'function moveInStack(', 'function entriesOf(',
                     'function nestPut(', 'function nestTidy('):
            self.assertNotIn(gone, engine, 'one home for a composed brick')
        # A brick of the palette goes ALONE where it is dropped, out of the panel it was removed from
        # (2026-12-22 : its whole panel went with it) ; the pinned panel dropped in the page goes to
        # the cell aimed at, a part let go where it was taken stays.
        self.assertIn('dragIn: dragFromPalette,', engine)
        self.assertIn('if (!(dropping.fromDock || dropping.led) || !dropping.size || !host.wide()) return null;', common)
        self.assertIn('dropping.target = t || cellUnder(x, y);', common)
        self.assertIn("return { kind: 'stay', said: dropping.label || host.labelOf(key) };", target)
        self.assertEqual(2, engine.count('            unpinned(key);\n            var el = containerEl(key)'),
                         'placed or inserted, a pinned panel first goes back to its zone')
        # What a frozen layout allows is asked of the LEVEL (2026-12-24), read in one place.
        self.assertIn("if (!may(layout, 'move') || !key) return;", common)
        self.assertEqual(1, common.count('layout.frozen'), 'levelOf')
        css = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'css'
               / 'wama-surface.css').read_text(encoding='utf-8')
        self.assertIn('.wama-dock-row.is-shared > .grid-stack-item.is-fit { flex: 0 0 var(--wama-fit-width); }',
                      css, 'alone on its row, it fills it')
        self.assertIn("row.classList.toggle('is-shared', count > 1)", common)
        # 2026-10-28, Fabien: a title dropped onto a title, IN THE PAGE (it stacked ; it SUPERPOSES
        # since 2026-12-21). The target is the TITLE (the grid pushes the hovered panel aside), found
        # where it is or where it WAS when the gesture began, and the group lands at that place —
        # as the pile of the menu does.
        self.assertIn('var title = titleUnder(x, y, key);', common)
        self.assertIn('var then = ((dropping && dropping.titles) || []).filter(mine);', common)
        self.assertIn('var where = at && at.grid === t.grid ? at : t.at;', common)
        self.assertIn('var where = at && at.grid === ta.grid ? at : ta.at;', common)

    def test_a_pinned_row_takes_its_first_panel_size_and_resizes_in_place(self):
        """2026-10-28, Fabien: the size of the TALLEST panel left an empty band under the
        transport; and a pinned panel could only be resized back in the page. A row takes its
        FIRST panel's size, read from its grid place; its grip resizes it in place, snapped to the
        grid and kept in that same place (what it finds again back in the page). Behaviour is
        played by `common.surface_stack` (« à côté », « retailler »)."""
        from pathlib import Path
        # Common to every engine since 2026-12-15 (`WamaLayout.edges`): the engine gives the size of
        # a cell and its bounds (`span`), the edges read and resize the place in cells.
        common = (Path(settings.BASE_DIR) / 'staticfiles' / INTERFACE_JS).read_text(encoding='utf-8')
        engine = _js(LAYOUT_JS)
        self.assertIn("row.style.setProperty('--wama-row-size', sizeOf(places[head], edge) + 'px')", common)
        self.assertNotIn('size = Math.max(size, sizeOf(', common, 'not the tallest panel any more')
        # The grip and the named gesture (`resize`, 2026-12-22) go through the same function, in
        # cells ; a strip keeps at least the height of a title.
        resize = common.split('function resizeRow(head, cells) {', 1)[1].split('\n        }\n', 1)[0]
        self.assertIn('place[s.field] = Math.max(least, Math.min(s.max, Math.round(cells)));', resize)
        self.assertIn('var least = side ? 1 : Math.ceil(LEGACY_ROW_HEIGHT / s.unit);', resize)
        self.assertIn('return !!row && resizeRow(row.dataset.head, cells);', common)
        self.assertIn('resizeRow(c.row.dataset.head, c.px / c.unit);', common)
        self.assertIn('host.keep();', resize)
        self.assertIn("keep: function () { if (onFullGrid()) layout.slots = layoutNow(); persistLayout(); },",
                      engine)
        self.assertIn(": { field: 'h', unit: CELL_HEIGHT, max: MAX_ROWS };", engine)
        css = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'css'
               / 'wama-surface.css').read_text(encoding='utf-8')
        # Frozen, a pinned row is still resized (2026-12-24, Fabien) : its border never leaves.
        self.assertNotIn('.is-frozen .wama-dock-resize', css)
        self.assertIn('.is-fixed .wama-nest-grip', css, 'a page that lets nothing be resized shows no border')

    def test_composed_panels_are_kept_as_one_panel(self):
        """2026-10-26, Fabien: « empiler/imbriquer des briques pour les compacter en une seule,
        uniquement en affichage » — and on 2026-12-21 (marche 4) : « la pile n'existe plus, elle est
        remplacée par l'imbrication ». A composed brick is a TREE — its parts one under the other
        (`rows`) or side by side (`columns`), each a brick with its weight or a composition, with no
        limit of levels ; its head (first brick) carries the place and the pin, a member is never
        pinned on its own. One unique form (a single part is that part, a part in its mother's
        direction melts into it). An old pile (`stacks`) is read as `rows`, its weights kept."""
        self.client.force_login(self.user)
        tree = {'rows': [{'columns': [{'brick': 'objects', 'size': 2}, {'brick': 'image', 'size': 1}], 'size': 3},
                         {'brick': 'actions', 'size': 1}, {'brick': 'gone', 'size': 1}]}
        res = self._post({'slots': None, 'nests': {'objects': tree},
                          'docked': {'bottom': [['objects']], 'top': [['actions']]}, 'row_height': 11.5})
        self.assertEqual(200, res.status_code, res.content)
        layout = res.json()['layout']
        kept = {'rows': [{'columns': [{'brick': 'objects', 'size': 2}, {'brick': 'image', 'size': 1}], 'size': 3},
                         {'brick': 'actions', 'size': 1}]}
        self.assertEqual({'objects': kept, **_home()}, layout['nests'], 'an undeclared brick is forgotten')
        self.assertEqual({'bottom': [['objects']]}, layout['docked'], 'the group is pinned, not a member')
        self.assertEqual({'objects': kept, **_home()}, self._config(self.user)['layout']['nests'])
        # One unique form : a composition of one part IS that part ; the same direction melts.
        lonely = self._post({'nests': {'objects': {'rows': [{'brick': 'objects'}]}}})
        self.assertEqual(_home(), lonely.json()['layout']['nests'], 'one brick is not a composition')
        melted = self._post({'nests': {'objects': {'rows': [
            {'rows': [{'brick': 'objects', 'size': 1}, {'brick': 'image', 'size': 3}], 'size': 2},
            {'columns': [{'brick': 'actions'}], 'size': 1}]}}}).json()['layout']['nests']
        self.assertEqual({'objects': {'rows': [{'brick': 'objects', 'size': 0.5}, {'brick': 'image', 'size': 1.5},
                                               {'brick': 'actions', 'size': 1}]}, **_home()}, melted)
        # The height a hand set on a part (4.2b, `h`, in rows) is kept, read in the unit of the day ;
        # the panel's own height lives in its place (`sized`), never on the tree.
        held = self._post({'row_height': 11.5, 'nests': {'objects': {'h': 9, 'rows': [
            {'brick': 'objects', 'size': 1, 'h': 12}, {'brick': 'actions', 'size': 1}]}}})
        self.assertEqual({'objects': {'rows': [{'brick': 'objects', 'size': 1, 'h': 12}, {'brick': 'actions', 'size': 1}]}, **_home()},
                         held.json()['layout']['nests'])
        for wrong in (0, -3, 2.5, True, 'high', 10 ** 6):
            self.assertEqual(400, self._post({'nests': {'objects': {'rows': [
                {'brick': 'objects', 'h': wrong}, {'brick': 'actions'}]}}}).status_code, wrong)
        # A tab group is a part like any other (2026-12-23, Fabien : « ce qu'on peut faire sur des briques
        # UI hors composition, on peut aussi le faire dans une composition ») : its tabs have neither
        # weight nor height, the open one is named by its head ; tabs in tabs melt, one tab IS the part.
        both = {'tabs': [{'brick': 'image', 'size': 5, 'h': 9}, {'tabs': [{'brick': 'actions'}, {'brick': 'gone'}]}],
                'active': 'actions', 'size': 2, 'h': 20}
        tabbed = self._post({'row_height': 11.5, 'nests': {'objects': {'rows': [{'brick': 'objects', 'size': 1}, both]}}})
        self.assertEqual({'objects': {'rows': [{'brick': 'objects', 'size': 1}, {
            'tabs': [{'brick': 'image', 'size': 1}, {'brick': 'actions', 'size': 1}], 'size': 2, 'h': 20,
            'active': 'actions'}]}, **_home()}, tabbed.json()['layout']['nests'])
        # An open tab whose named brick left the page stays open under its new head ; none said, the first.
        for active, opened in (('gone', 'actions'), ('unknown', 'image'), (None, 'image')):
            read = self._post({'nests': {'objects': {'rows': [{'brick': 'objects'}, dict(both, active=active)]}}})
            self.assertEqual(opened, read.json()['layout']['nests']['objects']['rows'][1]['active'], active)
        self.assertEqual(400, self._post({'nests': {'objects': {'rows': [{'brick': 'objects'},
                                                                         dict(both, active=3)]}}}).status_code)
        # An old pile is read as rows, its weights kept (in the unit of the day).
        old = self._post({'stacks': {'objects': [{'id': 'objects', 'h': 3}, {'id': 'actions', 'h': 2}]},
                          'row_height': 11.5}).json()['layout']
        self.assertEqual({'objects': {'rows': [{'brick': 'objects', 'size': 3}, {'brick': 'actions', 'size': 2}]}, **_home()},
                         old['nests'])
        self.assertNotIn('stacks', old, 'the server writes only the composed form')
        # A weight never rounds to zero (revérification du 2026-12-21) : a zero would make the next
        # save unreadable (400).
        tiny = self._post({'nests': {'objects': {'rows': [
            {'brick': 'objects', 'size': 1},
            {'rows': [{'brick': 'image', 'size': 1}, {'brick': 'actions', 'size': 10000}], 'size': 0.0001}]}}})
        self.assertEqual({'objects': {'rows': [{'brick': 'objects', 'size': 1}, {'brick': 'image', 'size': 0.0001},
                                               {'brick': 'actions', 'size': 0.0001}]}, **_home()},
                         tiny.json()['layout']['nests'])
        deep = {'brick': 'objects'}          # undeclared bricks only : without the guard, it would pass
        for i in range(80):
            deep = {'rows': [deep, {'brick': f'gone{i}'}]}
        for bad in ({'objects': {'rows': [{'brick': 'objects'}, {'brick': 'objects'}]}},
                    {'objects': tree, 'image': {'rows': [{'brick': 'image'}, {'brick': 'actions'}]}},
                    {'image': {'rows': [{'brick': 'objects'}, {'brick': 'actions'}]}},
                    {'objects': {'rows': [{'brick': 'objects', 'size': 0}, {'brick': 'actions'}]}},
                    {'objects': {'rows': [{'brick': 'objects', 'size': True}, {'brick': 'actions'}]}},
                    {'objects': {'rows': [{'brick': 'objects'}], 'columns': [{'brick': 'actions'}]}},
                    {'objects': {'stack': [{'brick': 'objects'}, {'brick': 'actions'}]}},
                    {'objects': {'rows': 'actions'}}, {'objects': deep}, ['objects']):
            self.assertEqual(400, self._post({'nests': bad}).status_code, bad)
        self.assertEqual(400, self._post({'stacks': {'objects': [{'id': 'objects', 'h': 0},
                                                                 {'id': 'actions', 'h': 1}]}}).status_code)

    def test_the_piles_kept_in_the_base_are_read_as_composed_bricks(self):
        """2026-12-21 : the base kept TWO piles (measured, read only : one account setting and one
        arranged page, both « timeline over transport », weights 3 and 2). Read by the common
        reading, each comes back as the SAME composed brick — its two bricks one under the other,
        its weights kept in their ratio — and an unknown brick of an old pile is forgotten, as before."""
        from wama.common.surfaces import _clean_nests, nest_ids
        stored = {'timeline': [{'h': 3, 'id': 'timeline'}, {'h': 2, 'id': 'transport'}]}
        read = _clean_nests(None, stored, {'timeline', 'transport'}, 4)
        self.assertEqual({'timeline': {'rows': [{'brick': 'timeline', 'size': 12}, {'brick': 'transport', 'size': 8}]}},
                         read)
        self.assertEqual(['timeline', 'transport'], nest_ids(read['timeline']))
        self.assertEqual({}, _clean_nests(None, stored, {'timeline'}, 1), 'one known brick is no composition')
        # The two forms together : a brick in both is refused, as in two panels.
        with self.assertRaises(ValueError):
            _clean_nests({'timeline': {'rows': [{'brick': 'timeline'}, {'brick': 'transport'}]}}, stored,
                         {'timeline', 'transport'}, 1)

    def test_superposed_panels_are_kept_with_their_open_tab(self):
        """2026-12-21, marche 3 (Fabien : superposer en onglets, à la place que montre le trait, la
        brique lâchée au premier plan) : the tabs of one panel in their order, its head first — the
        head carries the place and the pin, like a pile's — and the open tab, a READING preference
        kept with the layout. ⚠ Superposing is not nesting (Fabien, 2026-12-15) ; but a tab may CARRY
        a composition since 2026-12-22 (« une brique d'onglet doit pouvoir comporter des
        sous-briques ») : it is named by the composition's head, a brick under that head is no tab."""
        self.client.force_login(self.user)
        res = self._post({'slots': None, 'tabs': {'objects': {'ids': ['objects', 'actions', 'gone'],
                                                              'active': 'actions'}},
                          'docked': {'bottom': [['objects']], 'top': [['actions']]}})
        self.assertEqual(200, res.status_code, res.content)
        layout = res.json()['layout']
        self.assertEqual({'objects': {'ids': ['objects', 'actions'], 'active': 'actions'}}, layout['tabs'],
                         'an undeclared brick is forgotten, the open tab kept')
        self.assertEqual({'bottom': [['objects']]}, layout['docked'], 'the group is pinned, not a tab')
        self.assertEqual(_home(), layout['nests'])
        self.assertEqual(layout['tabs'], self._config(self.user)['layout']['tabs'])
        # An open tab the group does not hold goes back to the first ; one brick is not a group.
        self.assertEqual({'objects': {'ids': ['objects', 'actions'], 'active': 'objects'}}, self._post(
            {'tabs': {'objects': {'ids': ['objects', 'actions'], 'active': 'gone'}}}).json()['layout']['tabs'])
        self.assertEqual({}, self._post({'tabs': {'objects': {'ids': ['objects']}}}).json()['layout']['tabs'])
        # The page that keeps a group is arranged, and says it superposed them.
        from wama.common.utils.volet import is_arranged, layout_changes
        from wama.common.surfaces import declared_layout, surface
        grouped = dict(declared_layout(), tabs={'objects': {'ids': ['objects', 'actions'], 'active': 'objects'}})
        self.assertTrue(is_arranged(grouped))
        said = {c['key']: c['names'] for c in layout_changes(surface('anonymizer', 'review'), grouped)}
        self.assertEqual(1, len(said['superposed']))
        self.assertNotIn('nested', said)
        # A tab that carries a composition : both kept, pinned by the group's head only, said brick by
        # brick — and the group keeps its pin while any of its bricks shows.
        nest = {'rows': [{'brick': 'objects', 'size': 1}, {'brick': 'actions', 'size': 1}]}
        res = self._post({'nests': {'objects': nest}, 'tabs': {'image': {'ids': ['image', 'objects'], 'active': 'objects'}},
                          'docked': {'bottom': [['image']], 'top': [['objects'], ['actions']]},
                          'removed': ['image', 'objects']})
        self.assertEqual(200, res.status_code, res.content)
        layout = res.json()['layout']
        self.assertEqual({'image': {'ids': ['image', 'objects'], 'active': 'objects'}}, layout['tabs'])
        self.assertEqual(['objects', *_home()], list(layout['nests']))
        self.assertEqual({'bottom': [['image']]}, layout['docked'])
        said = {c['key']: c['names'] for c in layout_changes(surface('anonymizer', 'review'), layout)}
        self.assertEqual(1, len(said['superposed']))
        self.assertIn(' | ', said['superposed'][0])
        self.assertIn(' + ', said['superposed'][0])
        # A composition that is only a tab group (what it stood beside left the page) IS a group of the
        # panel : one form for one thing — in the group that carries it, its tabs are that group's.
        inner = {'tabs': [{'brick': 'objects'}, {'brick': 'image'}], 'active': 'image'}
        alone = self._post({'nests': {'gone': {'rows': [{'brick': 'gone'}, inner]}}}).json()['layout']
        self.assertEqual((_home(), {'objects': {'ids': ['objects', 'image'], 'active': 'image'}}),
                         (alone['nests'], alone['tabs']))
        melted = self._post({'nests': {'gone': {'rows': [{'brick': 'gone'}, inner]}},
                             'tabs': {'actions': {'ids': ['actions', 'gone'], 'active': 'gone'}}}).json()['layout']
        self.assertEqual((_home(), {'actions': {'ids': ['actions', 'objects', 'image'], 'active': 'image'}}),
                         (melted['nests'], melted['tabs']))
        # …and what a composition's tabs show is a reading state : opening one is no change of the page.
        shape = lambda active: [c['names'] for c in layout_changes(
            surface('anonymizer', 'review'), dict(declared_layout(), nests={'actions': {'rows': [
                {'brick': 'actions', 'size': 1}, dict(inner, active=active, size=1)]}}),
            dict(declared_layout(), nests={'actions': {'rows': [
                {'brick': 'actions', 'size': 1}, dict(inner, active='objects', size=1)]}}))]
        self.assertEqual([], shape('image'))
        said = {c['key']: c['names'] for c in layout_changes(surface('anonymizer', 'review'), dict(
            declared_layout(), nests={'actions': {'rows': [{'brick': 'actions', 'size': 1}, dict(inner, size=1)]}}))}
        self.assertRegex(said['nested'][0], r'^.+ \+ \(.+ \| .+\)$')
        # Refused : a brick in two groups, under the head of a composed brick (or an old pile) AND in
        # a group, an inconsistent head, illegible.
        pile = [{'id': 'objects', 'h': 3}, {'id': 'actions', 'h': 2}]
        composed = {'rows': [{'brick': 'objects'}, {'brick': 'actions'}]}
        for bad in ({'tabs': {'objects': {'ids': ['objects', 'actions']}, 'image': {'ids': ['image', 'actions']}}},
                    {'stacks': {'objects': pile}, 'tabs': {'image': {'ids': ['image', 'actions']}}},
                    {'nests': {'objects': composed}, 'tabs': {'image': {'ids': ['image', 'actions']}}},
                    {'tabs': {'image': {'ids': ['objects', 'actions']}}},
                    {'nests': {'objects': inner}, 'tabs': {'actions': {'ids': ['actions', 'image']}}},
                    {'tabs': {'objects': ['objects', 'actions']}},
                    {'tabs': {'objects': {'ids': ['objects', 'actions'], 'active': 3}}},
                    {'tabs': ['objects']}):
            self.assertEqual(400, self._post(bad).status_code, bad)

    def test_a_panel_whose_head_left_the_page_keeps_its_place_its_tab_and_its_pin(self):
        """Revérification du 2026-12-22 : a panel is kept under its HEAD. When the head is no longer of
        the page — an added brick removed, a slot the page stopped declaring —, the first brick left
        takes over the name, and with it the place, the tab, the open tab and the pin : they were
        lost on reload, the panel went back to where the page declares that brick."""
        from wama.common.surfaces import clean_layout, surface
        page = surface('anonymizer', 'review')
        place = {'x': 8, 'y': 40, 'w': 20, 'h': 16}
        nest = {'gone': {'rows': [{'brick': 'gone'}, {'brick': 'objects'}, {'brick': 'actions'}]}}
        kept = lambda **more: clean_layout(page, dict({'columns': 48, 'row_height': 11.5}, **more))
        composed = kept(slots={'gone': place}, nests=nest, docked={'left': [['gone']]})
        self.assertEqual(['objects', *_home()], list(composed['nests']))
        self.assertEqual({'objects': {**place, 'zone': 'grid'}}, composed['slots'])
        self.assertEqual({'left': [['objects']]}, composed['docked'])
        # A composition carried by a tab : the tab takes the new head's name, open tab included ; a
        # group whose first tab left is named by the next one.
        tabs = kept(slots={'image': place}, nests=nest,
                    tabs={'image': {'ids': ['image', 'gone'], 'active': 'gone'}}, docked={'top': [['image']]})
        self.assertEqual({'image': {'ids': ['image', 'objects'], 'active': 'objects'}}, tabs['tabs'])
        self.assertEqual({'top': [['image']]}, tabs['docked'])
        first = kept(slots={'gone': place}, tabs={'gone': {'ids': ['gone', 'image', 'actions'], 'active': 'image'}},
                     docked={'top': [['gone']]})
        self.assertEqual({'image': {'ids': ['image', 'actions'], 'active': 'image'}}, first['tabs'])
        self.assertEqual({'image': {**place, 'zone': 'grid'}}, first['slots'])
        self.assertEqual({'top': [['image']]}, first['docked'])
        # Both at once : the group AND its first composition lose the same head.
        both = kept(slots={'gone': place}, nests=nest, tabs={'gone': {'ids': ['gone', 'image']}},
                    docked={'top': [['gone']]})
        self.assertEqual({'objects': {'ids': ['objects', 'image'], 'active': 'objects'}}, both['tabs'])
        self.assertEqual(({'objects': {**place, 'zone': 'grid'}}, {'top': [['objects']]}),
                         (both['slots'], both['docked']))
        # One brick left : no panel of several any more, still at the panel's place.
        alone = kept(slots={'gone': place}, nests={'gone': {'rows': [{'brick': 'gone'}, {'brick': 'objects'}]}})
        self.assertEqual((_home(), {'objects': {**place, 'zone': 'grid'}}), (alone['nests'], alone['slots']))

    def test_a_mother_brick_keeps_its_name_while_two_of_its_daughters_are_together(self):
        """2026-12-28 (Fabien : « Mes fichiers », one brick holding four) : a composition may BE a mother brick of the
        registry — `name`, its key. It does not melt into the rows around it, stops being it once one daughter is
        left, and the title that stands for it is its own, not its first daughter's. The rule of the server and the
        one of the browser give the SAME tree ; a page that keeps nothing about its daughters starts from it."""
        from py_mini_racer import MiniRacer

        from wama.common.surfaces import _clean_nests, clean_layout, mother_names, named_nest, nest_ids, nest_label, surface
        from wama.common.utils.volet import is_arranged, served_layout
        engine = MiniRacer()
        engine.eval('var window = {};' + (Path(settings.BASE_DIR) / 'staticfiles' / INTERFACE_JS).read_text(encoding='utf-8'))
        self.assertTrue(mother_names())
        for key in mother_names():
            node = named_nest(key)
            a, b, *others = [{'brick': one, 'size': 1.0} for one in nest_ids(node)]
            lone, known = {'brick': 'lone', 'size': 1.0}, {*nest_ids(node), 'lone'}
            for case, tree in (('whole', node), ('two left', {'rows': [a, b], 'name': key}),
                               ('one left', {'rows': [lone, {'rows': [a], 'name': key, 'size': 1.0}]}),
                               ('under a brick', {'rows': [lone, {'rows': [a, b], 'name': key, 'size': 2.0}]}),
                               ('no name', {'rows': [lone, {'rows': [a, b], 'size': 2.0}]}),
                               ('split in two', {'columns': [{'rows': [a, b], 'name': key, 'size': 1.0}, lone]})):
                with self.subTest(brick=key, case=case):
                    (_head, server), = _clean_nests({nest_ids(tree)[0]: tree}, None, known, 1).items()
                    browser = json.loads(engine.eval(f'JSON.stringify(window.WamaLayout.nestRoot({json.dumps(tree)}))'))
                    self.assertEqual(browser, server)
                    self.assertEqual(case not in ('one left', 'no name'), f'"name": "{key}"' in json.dumps(server), server)
            self.assertEqual(mother_names()[key], nest_label(node, str))
            levels = json.loads(engine.eval(f"""JSON.stringify(['name', 'none'].map(function (field) {{
                var node = {json.dumps(node)}, out = {{rows: node.rows}};
                if (field === 'name') out.name = node.name;
                return window.WamaLayout.titleLevels(out, {json.dumps(nest_ids(node)[0])}, function () {{ return true; }});
            }}))"""))
            # With its name it has its own bar : its first daughter's title speaks for itself only (and for what nests in it).
            self.assertEqual([[nest_ids(node), *levels[0]], nest_ids(node)[:1]], [levels[1], levels[0][-1]])
        # A page starts from what it declares, and that alone is not an arrangement ; what places a daughter keeps its say.
        found, (head, home), = surface('anonymizer', 'review'), *_home().items()
        bare = clean_layout(found, {'frozen': True})
        self.assertEqual((_home(), False), (bare['nests'], is_arranged(bare)))
        placed = clean_layout(found, {'slots': {one: {'x': 0, 'y': 4 * i, 'w': 1, 'h': 4, 'zone': 'left'}
                                                for i, one in enumerate(nest_ids(home))}, 'columns': 48, 'row_height': 11.5})
        self.assertEqual(({}, True), (placed['nests'], is_arranged(placed)))
        shuffled = {**home, 'rows': list(reversed(home['rows']))}
        self.assertTrue(is_arranged({**bare, 'nests': {nest_ids(shuffled)[0]: shuffled}}))
        served = served_layout(found, bare)
        self.assertEqual((_home(), mother_names()), (served['home'], served['names']))

    def test_a_layout_kept_before_the_mother_brick_still_receives_it(self):
        """2026-12-29 (Fabien, WAMA relaunched : « je ne voyais pas la brique UI composée […] Mes fichiers ») : the first
        gesture on a page keeps the place of EVERY brick, so a page arranged before a composition existed named some of
        its bricks and never got it. One missing says the layout is older ; bricks moved by hand stay where they are."""
        from wama.common.surfaces import clean_layout, nest_ids, surface
        found, (head, home), = surface('anonymizer', 'review'), *_home().items()
        ids = nest_ids(home)

        def kept(order, **more):
            slots = {one: {'x': 0, 'y': 10 * i, 'w': 1, 'h': 10, 'zone': 'left', **more.get(one, {})}
                     for i, one in enumerate(order)}
            return clean_layout(found, {'slots': slots, 'columns': 48, 'row_height': 11.5})
        for gone in ids:
            with self.subTest(missing=gone):
                rest = [i for i in ids if i != gone]
                old = kept(['binders', *rest])
                self.assertEqual({head: home}, old['nests'])
                self.assertEqual({'binders', head}, set(old['slots']), 'one panel, in place of the first')
                self.assertEqual(10, old['slots'][head]['y'])
                self.assertEqual(old, clean_layout(found, old), 'read again, the same')
        tall = kept(ids[:-1], **{ids[1]: {'h': 30, 'sized': True}})
        self.assertEqual([None, 30, *[None] * (len(ids) - 2)], [part.get('h') for part in tall['nests'][head]['rows']])
        # What the account arranged itself stays : another order, another zone, a brick between them, all of them said.
        for case, layout in (('order', kept([ids[1], ids[0]])), ('zone', kept(ids[:-1], **{ids[0]: {'zone': 'grid'}})),
                             ('between', kept([ids[0], 'binders', ids[1]])), ('all', kept(ids))):
            with self.subTest(case=case):
                self.assertEqual({}, layout['nests'])

    def test_a_group_made_by_hand_has_a_title_of_its_own(self):
        """2026-12-29 (Fabien : his nest « juxtapose les briques […] mais n'a pas créé de brique mère portant un onglet de
        nom ») : the bricks of a registry mother put together by hand ARE that mother, whatever their order ; any other
        group takes the name the account gives it (`title`). The server and the browser give the SAME tree."""
        from py_mini_racer import MiniRacer

        from wama.common.surfaces import NEST_TITLE_MAX, _clean_nests, _name_nest, clean_layout, nest_groups, nest_ids, surface
        engine = MiniRacer()
        engine.eval('var window = {};' + (Path(settings.BASE_DIR) / 'staticfiles' / INTERFACE_JS).read_text(encoding='utf-8'))
        a, b, c = ({'brick': one, 'size': 1.0} for one in 'abc')
        for case, tree, said in (
                ('named', {'rows': [a, b], 'title': '  My   group '}, ['My group']),
                ('too long, not only letters', {'rows': [a, b], 'title': '\U0001f3b5' * (NEST_TITLE_MAX + 5)}, ['\U0001f3b5' * NEST_TITLE_MAX]),
                ('inside another', {'rows': [c, {'rows': [a, b], 'title': 'In', 'size': 2.0}]}, ['In']),
                ('side by side', {'rows': [{'columns': [a, b], 'size': 1.0}], 'title': 'Above'}, ['Above']),
                ('one left', {'rows': [c, {'rows': [a], 'title': 'In', 'size': 1.0}]}, []),
                ('empty', {'rows': [a, b], 'title': ' '}, []),
                ('on columns, which have no room for it', {'columns': [a, b], 'title': 'No'}, [])):
            with self.subTest(case=case):
                (_head, server), = _clean_nests({nest_ids(tree)[0]: tree}, None, set('abc'), 1).items()
                self.assertEqual(json.loads(engine.eval(f'JSON.stringify(window.WamaLayout.nestRoot({json.dumps(tree)}))')), server)
                self.assertEqual(said, [name for name, _ids in nest_groups(server)])
        with self.assertRaises(ValueError):
            _clean_nests({'a': {'rows': [a, b], 'title': ['x']}}, None, set('abc'), 1)
        (head, home), = _home().items()
        bare = {'rows': list(reversed(home['rows']))}
        other = {'rows': [{'brick': 'binders', 'size': 1.0}, *home['rows']]}
        for case, tree, name in (('another order', bare, home['name']), ('already called something', {**bare, 'title': 'Mine'}, None),
                                 ('beside a brick', {'columns': [{'brick': 'binders', 'size': 1.0}, {**bare, 'size': 1.0}]}, home['name']),
                                 ('one brick more', other, None), ('one less', {'rows': bare['rows'][1:]}, None)):
            with self.subTest(case=case):
                nests = {nest_ids(tree)[0]: tree}
                browser = json.loads(engine.eval(f'JSON.stringify(window.WamaLayout.nestNamed({json.dumps(tree)}, {json.dumps(_home())}))'))
                _name_nest(nests, home)
                self.assertEqual({nest_ids(tree)[0]: browser}, nests)
                self.assertEqual(name is not None, f'"name": "{home["name"]}"' in json.dumps(nests))
        kept = clean_layout(surface('anonymizer', 'review'), {'nests': {nest_ids(bare)[0]: bare}})
        self.assertEqual({nest_ids(bare)[0]: {**bare, 'name': home['name']}}, kept['nests'])

    def test_a_composed_brick_is_one_tree_whatever_the_gesture(self):
        """The composed brick in V8, on the SERVED file (marche 4, 2026-12-21) — the rule of the
        server (`surfaces._clean_nests`) and the gestures every engine shares (`WamaLayout.nests`) :
        nesting on a SIDE of a brick makes the two a composition placed on that side (beside it when
        its mother already runs that way, the target's share split) ; nothing nests twice ; moving
        a brick swaps it with a sister ; each brick gets its share of the height and the width ; an
        old pile is read as rows ; a composed brick reduces to a band per share."""
        from py_mini_racer import MiniRacer
        from pathlib import Path
        engine = MiniRacer()
        engine.eval('var window = {};' + (Path(settings.BASE_DIR) / 'staticfiles' / INTERFACE_JS)
                    .read_text(encoding='utf-8'))
        got = json.loads(engine.eval("""
            var L = window.WamaLayout, a = {rows: [{brick: "a", size: 1}, {brick: "b", size: 1}]};
            JSON.stringify({
                right: L.nestPut(a, "b", {brick: "c", size: 1}, "right"),
                below: L.nestPut(a, "a", {brick: "c", size: 1}, "bottom"),
                above: L.nestPut(a, "b", {brick: "c", size: 1}, "top", [3, 1]),
                whole: L.nestPut({brick: "a"}, null, {rows: [{brick: "c"}, {brick: "d"}]}, "bottom", [4, 2]),
                tidy: L.nestRoot({rows: [{rows: [{brick: "a", size: 1}, {brick: "b", size: 3}], size: 2},
                                         {columns: [{brick: "c"}], size: 1}]}),
                ids: L.nestIds({rows: [{columns: [{brick: "a"}, {brick: "b"}]}, {brick: "c"}]}),
                moved: L.nestMove(a, "b", -1),
                past: L.nestMove({rows: [{brick: "a"}, {brick: "gone"}, {brick: "b"}]}, "b", -1, function (id) { return id !== "gone"; }),
                first: [L.nestPlace({rows: [{brick: "gone"}, {brick: "a"}, {brick: "b"}]}, "a", function (id) { return id !== "gone"; }),
                        L.nestMove({rows: [{brick: "gone"}, {brick: "a"}]}, "a", -1, function (id) { return id !== "gone"; }).rows[1].brick],
                broken: L.elsewhere({slots: {x: {y: 0}}, nests: {n: {odd: 1}, m: {rows: 3}}, tabs: {t: null}}, {}),
                share: L.nestShare({rows: [{columns: [{brick: "a", size: 1}, {brick: "b", size: 3}], size: 1},
                                           {brick: "c", size: 1}]}, "b"),
                place: L.nestPlace({rows: [{columns: [{brick: "a"}, {brick: "b"}]}, {brick: "c"}]}, "b"),
                clean: L.cleanNests({a: {rows: [{brick: "a"}, {brick: "b"}, {brick: "gone"}]},
                                     c: {rows: [{brick: "c"}, {brick: "b"}]}, d: {rows: [{brick: "d"}]}},
                                    {a: 1, b: 1, c: 1, d: 1, e: 1}, {e: [{id: "e", h: 3}, {id: "a", h: 1}]}),
                legacy: L.cleanNests({}, {t: 1, u: 1}, {t: [{id: "t", h: 3}, {id: "u", h: 2}]}),
                group: [L.groupOf({a: {rows: [{brick: "a"}, {brick: "b"}]}}, "b"), L.groupOf({}, "b")],
                bands: L.bandsOf({rows: [{brick: "a", size: 3}, {brick: "b", size: 1}]}, 184),
                narrow: L.narrowsOf({columns: [{brick: "a", size: 3}, {brick: "b", size: 1}]}, 200),
                pile: L.bandsOf([{id: "a", h: 3}, {id: "b", h: 1}], 184),
                node: [L.normalize({nest: {rows: [{brick: "a"}]}}), L.bricksOf({nest: a}),
                       L.prune({nest: a}, function (id) { return id !== "b"; })],
                unreadable: L.cleanNests({a: {rows: "x"}, b: {rows: [{brick: "b"}, {brick: "c"}]}},
                                         {a: 1, b: 1, c: 1}),
                floor: L.nestRoot({rows: [{brick: "a", size: 1},
                                          {rows: [{brick: "b", size: 1}, {brick: "c", size: 10000}], size: 0.0001}]}),
                // 2026-12-22 : a mother brick aimed at by its path (its border shared with a daughter)
                mother: L.nestAt({rows: [{brick: "a", size: 1},
                                         {columns: [{brick: "b", size: 1}, {brick: "c", size: 1}], size: 2}]},
                                 [1], {brick: "d", size: 1}, "right"),
                motherAcross: L.nestAt({rows: [{brick: "a", size: 1},
                                               {columns: [{brick: "b", size: 1}, {brick: "c", size: 1}], size: 2}]},
                                       [1], {brick: "d", size: 1}, "bottom"),
                stale: L.nestAt({rows: [{brick: "a"}, {brick: "b"}]}, [5], {brick: "d"}, "right"),
                // a mother found again by her bricks, once a daughter has left before the drop
                found: [L.nestFind({rows: [{brick: "a"}, {columns: [{brick: "b"}, {brick: "c"}]}]}, ["c", "b"]),
                        L.nestFind({rows: [{brick: "a"}, {brick: "b"}]}, ["b", "a"]),
                        L.nestFind({rows: [{brick: "a"}, {brick: "b"}]}, ["b"]),
                        L.nestFind({rows: [{brick: "a"}, {brick: "b"}]}, ["x"])],
                // a sub-composition whose bricks are all reduced folds to their titles (2026-12-22);
                // never the root, never one that keeps an open brick
                collapsed: [L.collapsedOf({rows: [{brick: "a"}, {columns: [{brick: "b"}, {rows: [{brick: "c"}, {brick: "d"}]}]}]}, ["b", "c", "d"]),
                            L.collapsedOf({rows: [{brick: "a"}, {columns: [{brick: "b"}, {brick: "c"}]}]}, ["b"]),
                            L.collapsedOf({rows: [{brick: "a"}, {brick: "b"}]}, ["a", "b"])],
                // the band of a shared border, split by level, the outermost at the border
                levels: [L.levelAt(5, 400, 1), L.levelAt(99, 400, 1), L.levelAt(100, 400, 1),
                         L.levelAt(10, 400, 2), L.levelAt(60, 400, 2), L.levelAt(40, 400, 3),
                         L.levelAt(90, 400, 3), L.levelAt(30, 100, 3), L.levelAt(47, 100, 3),
                         L.levelAt(-1, 400, 2)],
            });"""))
        # 2026-12-24 : a sister that shows nothing is passed over, and an unreadable layout never stops the page.
        self.assertEqual(['b', 'a', 'gone'], [part['brick'] for part in got['past']['rows']])
        self.assertEqual([{'index': 0, 'count': 2, 'dir': 'rows'}, 'a'], got['first'])
        self.assertEqual({'slots': {'x': {'y': 0}}, 'nests': {}, 'tabs': {}}, got['broken'])
        self.assertEqual({'rows': [{'brick': 'a', 'size': 1},
                                   {'columns': [{'brick': 'b', 'size': 1}, {'brick': 'c', 'size': 1}], 'size': 1}]},
                         got['right'], 'across its mother : a new composition, placed on that side')
        self.assertEqual({'rows': [{'brick': 'a', 'size': 0.5}, {'brick': 'c', 'size': 0.5},
                                   {'brick': 'b', 'size': 1}]}, got['below'], 'along its mother : beside it')
        self.assertEqual({'rows': [{'brick': 'a', 'size': 1}, {'brick': 'c', 'size': 0.25},
                                   {'brick': 'b', 'size': 0.75}]}, got['above'], 'the share follows the weights')
        self.assertEqual({'rows': [{'brick': 'a', 'size': 4}, {'brick': 'c', 'size': 1}, {'brick': 'd', 'size': 1}]},
                         got['whole'], 'a composition dropped under a brick melts into its rows')
        self.assertEqual({'rows': [{'brick': 'a', 'size': 0.5}, {'brick': 'b', 'size': 1.5},
                                   {'brick': 'c', 'size': 1}]}, got['tidy'], 'the rule of the server')
        self.assertEqual(['a', 'b', 'c'], got['ids'])
        self.assertEqual({'rows': [{'brick': 'b', 'size': 1}, {'brick': 'a', 'size': 1}]}, got['moved'])
        self.assertEqual({'h': 0.5, 'w': 0.75}, got['share'])
        self.assertEqual({'index': 1, 'count': 2, 'dir': 'columns'}, got['place'])
        # a brick in one composition only (the old pile first), two at least, an unknown brick out
        self.assertEqual({'e': {'rows': [{'brick': 'e', 'size': 3}, {'brick': 'a', 'size': 1}]},
                          'c': {'rows': [{'brick': 'c', 'size': 1}, {'brick': 'b', 'size': 1}]}}, got['clean'])
        self.assertEqual({'t': {'rows': [{'brick': 't', 'size': 3}, {'brick': 'u', 'size': 2}]}}, got['legacy'])
        self.assertEqual(['a', None], got['group'])
        self.assertEqual(['b'], got['bands'], 'its share of 184 px is under the minimum')
        self.assertEqual(['b'], got['narrow'], 'its share of 200 px is under the minimum')
        self.assertEqual(['b'], got['pile'], 'an old pile reduces as its rows')
        self.assertEqual([{'brick': 'a'}, ['a', 'b'], {'brick': 'a'}], got['node'])
        # an unreadable shape (a kept layout the server could not read, served as is) is set aside,
        # it does not stop the page ; a weight never rounds to zero — the rule of the server
        self.assertEqual({'b': {'rows': [{'brick': 'b', 'size': 1}, {'brick': 'c', 'size': 1}]}}, got['unreadable'])
        self.assertEqual({'rows': [{'brick': 'a', 'size': 1}, {'brick': 'b', 'size': 0.0001},
                                   {'brick': 'c', 'size': 0.0001}]}, got['floor'])
        # (2026-12-22) the border of a MOTHER brick: along its own direction the new brick joins its
        # daughters at that end ; across it, the mother and the new brick become a composition there,
        # the mother keeping its place in hers ; a path that no longer names anything gives nothing
        self.assertEqual({'rows': [{'brick': 'a', 'size': 1},
                                   {'columns': [{'brick': 'b', 'size': 0.5}, {'brick': 'c', 'size': 0.5},
                                                {'brick': 'd', 'size': 1}], 'size': 2}]}, got['mother'])
        self.assertEqual({'rows': [{'brick': 'a', 'size': 1},
                                   {'columns': [{'brick': 'b', 'size': 1}, {'brick': 'c', 'size': 1}], 'size': 1},
                                   {'brick': 'd', 'size': 1}]}, got['motherAcross'])
        self.assertIsNone(got['stale'])
        self.assertEqual([{'path': [1]}, {'path': []}, {'brick': 'b'}, None], got['found'])
        self.assertEqual([['1', '1.1'], [], []], got['collapsed'])
        # one level: the quarter of the brick ; two: halves, the outermost at the border ; three
        # levels on a narrow brick: at least 16 px each, never more than half the brick
        self.assertEqual([0, 0, -1, 0, 1, 1, 2, 1, 2, -1], got['levels'])
        # the engines read the composition a brick is in, and its panel — in two steps since
        # 2026-12-22, its composition then its tab group — from the interface, never their own loop
        self.assertIn('function panelOf(id) { return Layout.panelOf(layout, id); }', _js(LAYOUT_JS))
        self.assertIn('function nestHead(id) { return Layout.groupOf(layout.nests, id); }', _js(LAYOUT_JS))
        self.assertIn('function stackOf(id) { return Layout.groupOf(state.nests, id); }',
                      _js('common/js/wama-dock-layout.js'))

    def test_a_slot_declared_outside_its_zone_is_refused(self):
        from wama.common.surfaces import BrickSlot, Surface, register_surface
        for slot in (BrickSlot('a', 'card_history', 0, 0, 2, 3, zone='panel'),
                     BrickSlot('a', 'card_history', 0, 0, 2, 3, zone='sidebar'),
                     BrickSlot('a', 'card_history', 32, 0, 24, 3)):
            with self.assertRaises(ValueError, msg=slot):
                register_surface(Surface(app='nothing', key='wrong', label='x', model='anonymizer.Media',
                                         slots=(slot,), reads={}, edits='x'))

    def test_every_declared_surface_is_written_in_the_grid_of_the_day(self):
        """The grid went from 12 to 48 columns on 2026-12-20 (Fabien : « il nous faut de la
        finesse ») and every declared place with it, x4 : a page laid out in the old twelfths would
        still register (12 <= 48) and show at a quarter of its width. A surface written in 48ths
        reaches past the twelfth column ; one left in twelfths never does. (Revérification du
        2026-12-20 : the first writing demanded the right edge itself, a convention every surface
        follows that day but not a rule — a page may legitimately stop short of it.) The rows went
        from 46 to 11.5 px on 2026-12-21 and every declared height with them, x4 : one left in rows
        of 46 px would show a quarter as high. A declared height in rows of the day is never under 4
        (46 px, a title's height — under it a brick shows nothing) ; one left in rows of 46 px is, for
        the smallest of them (the progress bar, the toolbar : 1). The surfaces, the side panel, the
        centre bricks of an app page and the size a brick takes when added."""
        from wama.common.surfaces import BRICKS, GRID_COLUMNS, LEGACY_GRID_COLUMNS, SURFACES, load_all
        from wama.common.utils.volet import CENTRE_BRICKS, PANEL_SLOTS
        load_all()
        heights = {f'{page}:{s.id}': s.h for page, found in SURFACES.items() for s in found.slots}
        heights.update({f'panel:{s.id}': s.h for s in PANEL_SLOTS})
        heights.update({f'centre:{kind}': h for kind, h in CENTRE_BRICKS})
        heights.update({f'brick:{key}': brick.size[1] for key, brick in BRICKS.items()})
        self.assertEqual({}, {where: h for where, h in heights.items() if h < 4})
        right = {page: max(s.x + s.w for s in found.slots if s.zone == 'grid')
                 for page, found in SURFACES.items() if any(s.zone == 'grid' for s in found.slots)}
        self.assertTrue(right)
        self.assertEqual({}, {page: edge for page, edge in right.items()
                              if not LEGACY_GRID_COLUMNS < edge <= GRID_COLUMNS})

    def test_the_panel_of_a_surface_is_its_column_under_the_assistant(self):
        self.client.force_login(self.user)
        page = self.client.get(self.base)
        # Sa colonne a SA disposition : celle du volet des pages ne s'y monte pas (2026-10-28).
        self.assertEqual({'tete': True, 'medias': False, 'parametres': False, 'actions': False,
                          'actif': True, 'arrangeable': False, 'hides': {}}, page.context['volet'])
        self.assertNotContains(page, 'wama-panel-layout')
        self.assertContains(page, 'class="grid-stack wama-surface-panel"')
        self.assertNotContains(page, 'id="media-section"')
        self.assertNotContains(page, 'Aucun paramètre disponible')

    def test_the_layout_freezes_both_zones_and_the_actions_offer_it(self):
        engine = _js(LAYOUT_JS)
        self.assertIn("var still = fixed || (sideWindows && sideWindows.has(Layout.SIDE_ZONES[sideZone(g)]));", engine)
        self.assertIn('g.setStatic(still);', engine)
        self.assertIn("if (!still) g.enableMove(may('move') && onFullGrid());", engine, 'frozen, or on one column, it does not move')
        self.assertIn("page.classList.toggle('is-frozen'", engine)
        self.assertIn("sideRoots[zone].classList.toggle('is-frozen', on)", engine)
        self.assertIn('if (resetting || building || !onFullGrid()) return;', engine)
        # A brick moved to the other zone keeps its element : it is never mounted twice.
        self.assertIn('from.removeWidget(m.el, false, false);', engine)
        kernel = _js('common/js/surfaces/wama-surface.js')
        self.assertIn('setFrozen: function (on) { layout.setFrozen(on); },', kernel)

    def test_the_layout_is_a_common_brick_the_kernel_mounts(self):
        """2026-10-28 (step ② of `WAMA_VOLETS §3-ter`): the layout left the surface kernel so app
        pages mount it WITHOUT the editing kernel. One home: the kernel keeps no grid code, the
        layout knows nothing of what a surface edits, and the page loads it first."""
        import re
        kernel, engine = _js('common/js/surfaces/wama-surface.js'), _js(LAYOUT_JS)
        engine = re.sub(r'/\*.*?\*/|//[^\n]*', '', engine, flags=re.S)       # the code, not its comments
        # The kernel picks its ENGINE (gridstack by default, dockview by `?layout=dock`, 2026-12-14)
        # and knows only their common contract.
        self.assertIn("|| global.WamaBrickLayout;", kernel)
        self.assertIn('var layout = engine.create({', kernel)
        for gone in ('GridStack.init(', 'function applyDocks(', 'function persistLayout(',
                     'var Docks', 'function scaleWeights(', 'CELL_HEIGHT'):
            self.assertNotIn(gone, kernel, 'one home for the layout')
        for unknown in ('ctx.', 'WamaSurface', 'BRICKS', 'config.', 'surface.'):
            self.assertNotIn(unknown, engine, 'the layout knows nothing of a surface')
        page = (Path(settings.BASE_DIR) / 'wama' / 'common' / 'templates' / 'common'
                / 'surface.html').read_text(encoding='utf-8')
        self.assertLess(page.index(LAYOUT_JS), page.index('common/js/surfaces/wama-surface.js'))

    def test_two_column_settings_follow_the_width_of_their_brick(self):
        # Fabien, 2026-10-21 : les réglages en 2 colonnes se gardent ; dans une brique, c'est SA
        # largeur qui fait passer à une colonne (mesuré sur la page servie : 327 px → 2, 240 → 1,
        # et 240 px hors brique → 2 : le conteneur est NOMMÉ, seules les briques décident).
        css = (Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / 'common' / 'css'
               / 'wama-surface.css').read_text(encoding='utf-8')
        self.assertIn('container: wama-brick / inline-size;', css)
        self.assertIn('@container wama-brick (max-width: 280px) { .wama-param-group-cols-2 '
                      '{ grid-template-columns: 1fr; } }', css)

    def test_no_function_of_the_kernel_is_declared_twice(self):
        # Lived on 2026-10-21 : a second `function changed()` (the layout) replaced the one of the
        # edited VALUE in the whole `mount` — every edit gesture stopped, seen by the parity run.
        import re
        from collections import Counter
        for path in ('common/js/surfaces/wama-surface.js', LAYOUT_JS):
            names = Counter(re.findall(r'\bfunction\s+([A-Za-z_$][\w$]*)\s*\(', _js(path)))
            self.assertEqual([], [n for n, c in names.items() if c > 1], path)
        # 2026-10-29 : la disposition se fige et se rétablit par l'EN-TÊTE (`wama-page-controls.js`),
        # où la surface la déclare ; la brique Actions n'en porte plus les boutons.
        actions = _js('common/js/surfaces/brick-card-history.js')
        self.assertNotIn('data-act="freeze"', actions)
        self.assertNotIn('ctx.setFrozen', actions)
        self.assertIn('controls.offerLayout({', _js('common/js/surfaces/wama-surface.js'))


class LayoutInterfaceTest(SimpleTestCase):
    """The INTERFACE between WAMA pages and the layout engines (2026-12-15, `WAMA_VOLETS §3-ter`,
    Fabien : « si on fait l'interface, on a les 2 librairies utilisables ») : one vocabulary — side
    by side, one under another, superposed, nested — into which each engine (gridstack, dockview)
    describes itself, so a guard reads WAMA and never the inside of a library."""

    INTERFACE = 'common/js/wama-layout.js'

    def _v8(self):
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        engine.eval('var window = {};' + (Path(settings.BASE_DIR) / 'staticfiles' / self.INTERFACE)
                    .read_text(encoding='utf-8'))
        return engine

    def _call(self, engine, expression):
        return json.loads(engine.eval('JSON.stringify(' + expression + ')'))

    def test_a_grid_and_a_dock_tree_that_arrange_alike_describe_the_same_layout(self):
        engine = self._v8()
        grid = ('[{id:"a",x:0,y:0,w:8,h:6},{id:"b",x:8,y:0,w:4,h:3},{id:"c",x:8,y:3,w:4,h:3},'
                '{id:"d",x:0,y:6,w:12,h:2}]')
        # The same arrangement as dockview keeps it : a vertical root, a row, a column in it.
        dock = ('{orientation:"VERTICAL",root:{type:"branch",data:[{type:"branch",data:['
                '{type:"leaf",data:{views:["a"],id:"1"}},{type:"branch",data:['
                '{type:"leaf",data:{views:["b"],id:"2"}},{type:"leaf",data:{views:["c"],id:"3"}}]}]},'
                '{type:"leaf",data:{views:["d"],id:"4"}}]}}')
        L = 'window.WamaLayout'
        self.assertEqual('rows(columns(a,rows(b,c)),d)', self._call(engine, f'{L}.show({L}.fromPlaces({grid}))'))
        self.assertEqual('rows(columns(a,rows(b,c)),d)', self._call(engine, f'{L}.show({L}.fromDock({dock}))'))
        self.assertTrue(self._call(engine, f'{L}.same({L}.fromPlaces({grid}), {L}.fromDock({dock}))'))
        # Counter-proof : c moved beside b is another layout.
        moved = grid.replace('{id:"c",x:8,y:3,w:4,h:3}', '{id:"c",x:10,y:0,w:2,h:3}').replace(
            '{id:"b",x:8,y:0,w:4,h:3}', '{id:"b",x:8,y:0,w:2,h:3}')
        self.assertFalse(self._call(engine, f'{L}.same({L}.fromPlaces({moved}), {L}.fromDock({dock}))'))

    def test_a_nest_is_made_by_the_interface_and_put_down_by_the_engine(self):
        """Fifth step (2026-12-15) : the composed brick is common to every engine (`WamaLayout.nests`)
        — a tree since 2026-12-21 (marche 4). The interface keeps the tree, its weights and the head
        the pinning follows ; the engine only takes a panel out of its zone and puts back a brick
        alone or a composition. Played here on a fake engine : no library at all."""
        engine = self._v8()
        engine.eval('''
            var places = {t: {x: 0, y: 0, w: 12, h: 3, grid: "g"}, u: {x: 0, y: 3, w: 12, h: 2, grid: "g"}};
            var said = [], kept = 0;
            var layout = {nests: {}, docked: {bottom: [["t"]]}, frozen: false};
            function put(id, at, grid) { places[id] = {x: at.x, y: at.y, w: at.w, h: at.h, grid: grid}; }
            var nests = window.WamaLayout.nests({
                layout: layout, maxRows: 40,
                placeOf: function (key) { return places[key] || null; },
                take: function (key) {
                    var p = places[key]; delete places[key];
                    return {at: {x: p.x, y: p.y, w: p.w, h: p.h}, grid: p.grid};
                },
                solo: function (id, at, grid) { said.push("solo " + id + " " + at.y + "+" + at.h); put(id, at, grid); },
                nest: function (tree, at, grid) {
                    said.push("nest " + JSON.stringify(tree) + " " + at.h);
                    put(window.WamaLayout.nestIds(tree)[0], at, grid);
                },
                quietly: function (fn) { fn(); },
                renested: function () { kept += 1; },
            });
            function state() {
                return JSON.parse(JSON.stringify({nests: layout.nests, docked: layout.docked, said: said, kept: kept}));
            }
            var steps = [];
            nests.join("t", "u"); steps.push(state());
            places.t.h = 10;                                  // the panel resized by hand
            nests.move("u", -1); steps.push(state());
            nests.detach("t"); steps.push(state());
            nests.nest("u", "t", "u", "right"); steps.push(state());
            layout.frozen = true; nests.detach("t"); nests.join("u", "x"); steps.push(state());
            // revérification du 2026-12-21 : the target IS the panel (a brick alone) — the whole
            // panel, both heights kept, as the centre of a pinned panel and the menu ; a target the
            // panel does not hold never loses the panel already taken out of the engine
            layout.frozen = false;
            places.v = {x: 0, y: 10, w: 12, h: 3, grid: "g"}; places.w = {x: 0, y: 13, w: 12, h: 2, grid: "g"};
            nests.nest("v", "w", "v", "bottom"); steps.push(state());
            places.z = {x: 0, y: 20, w: 12, h: 4, grid: "g"};
            nests.nest("v", "z", "gone", "bottom"); steps.push(state());
        ''')
        steps = self._call(engine, 'steps')
        joined, moved, detached, beside, frozen, centre, missing = steps
        self.assertEqual({'t': {'rows': [{'brick': 't', 'size': 3}, {'brick': 'u', 'size': 2}]}}, joined['nests'])
        self.assertEqual(['nest {"rows":[{"brick":"t","size":3},{"brick":"u","size":2}]} 5'], joined['said'],
                         'one under the other, the panel takes both heights')
        self.assertEqual({'bottom': [['t']]}, joined['docked'])
        # moved up, u becomes the head : the pinning follows it ; the weights are relative, kept
        self.assertEqual({'u': {'rows': [{'brick': 'u', 'size': 2}, {'brick': 't', 'size': 3}]}}, moved['nests'])
        self.assertEqual({'bottom': [['u']]}, moved['docked'])
        # detached, t takes its share back just under what is left
        self.assertEqual({}, detached['nests'])
        self.assertEqual(['solo u 0+4', 'solo t 4+6'], detached['said'][-2:])
        # nested on the RIGHT of u : side by side, the panel as tall as the taller
        self.assertEqual({'u': {'columns': [{'brick': 'u', 'size': 1}, {'brick': 't', 'size': 1}]}}, beside['nests'])
        self.assertEqual('nest {"columns":[{"brick":"u","size":1},{"brick":"t","size":1}]} 6', beside['said'][-1])
        self.assertEqual(4, beside['kept'])
        # a frozen layout does not move
        self.assertEqual((beside['said'], beside['nests'], 4), (frozen['said'], frozen['nests'], frozen['kept']))
        self.assertEqual({'rows': [{'brick': 'v', 'size': 3}, {'brick': 'w', 'size': 2}]}, centre['nests']['v'])
        self.assertEqual('nest {"rows":[{"brick":"v","size":3},{"brick":"w","size":2}]} 5', centre['said'][-1],
                         'dropped in a brick alone : the panel takes both heights, as join')
        self.assertEqual({'rows': [{'brick': 'v', 'size': 3}, {'brick': 'w', 'size': 2}, {'brick': 'z', 'size': 4}]},
                         missing['nests']['v'], 'an unknown target : under the whole panel, nothing lost')

    def test_the_keyboard_leads_the_same_drop_from_one_target_to_the_next(self):
        """Fabien accepted it on 2026-12-23 : a title's « Placer » button takes what the mouse would
        pull from it, the arrows go from a target to the next, Enter puts, Escape cancels. The rule of
        an arrow (`nextAim`, pure) : the nearest target on that side, being aside counting double ;
        the page's own edge before what lies beyond it ; nothing nearly ahead, the caller scrolls
        first (`straight`) ; up and down stay in the column, left and right leave it. And never a
        second grammar : a target is a point the common drop names."""
        got = json.loads(self._v8().eval('''JSON.stringify((function () {
            var N = window.WamaLayout.nextAim, at = {x: 100, y: 100};
            var near = {x: 100, y: 140, n: "near"}, far = {x: 100, y: 300, n: "far"}, aside = {x: 180, y: 130, n: "aside"};
            var left = {x: 20, y: 100, n: "left"}, volet = {x: 900, y: 100, n: "volet"}, askew = {x: 160, y: 700, n: "askew"};
            var edges = [{x: 700, y: 400, edge: "right", n: "e-right"}, {x: 350, y: 790, edge: "bottom", n: "e-bottom"}];
            function n(list, side, straight, from) { var a = N(list, from || at, side, straight); return a ? a.n : null; }
            return {
                down: n([far, near, aside, left], "bottom", true),
                thenFar: n([far, near, aside, left], "bottom", true, near),
                left: n([near, left], "left", true),
                edgeFirst: n([volet].concat(edges), "right", true),
                beyond: n([volet].concat(edges), "right", true, edges[0]),
                scrollFirst: [n(edges, "bottom", true), n(edges, "bottom")],
                crooked: [n([{x: 600, y: 140, n: "crooked"}], "bottom", true), n([{x: 600, y: 140, n: "crooked"}], "bottom")],
                askew: n([askew], "bottom", true),
                nothing: n([near], "top"),
                notBack: n(edges, "left"),
                column: [n([{x: 110, y: 120, column: 1, n: "panel"}, far], "bottom"), n([{x: 110, y: 120, column: 1, n: "panel"}], "right")],
            };
        })())'''))
        self.assertEqual({'down': 'near', 'thenFar': 'far', 'left': 'left', 'edgeFirst': 'e-right', 'beyond': 'volet',
                          'scrollFirst': [None, 'e-bottom'], 'crooked': [None, 'crooked'], 'askew': 'askew',
                          'nothing': None, 'notBack': None, 'column': ['far', 'panel']}, got)
        common, engine = _js(INTERFACE_JS), _js(LAYOUT_JS)
        body = lambda text, name: text.split(f'function {name}(', 1)[1].split('\n        }\n', 1)[0]
        self.assertIn('var t = dropTarget(x, y, key) || (empty ? cellUnder(x, y) : null);', body(common, 'aims'))
        self.assertIn('placing.drag.move(next.x, next.y);', body(common, 'aimOn'))
        # the mouse and the keyboard pull a part by the same two functions (a mother brick that IS a tab, by its title)
        self.assertEqual(1, engine.count('c.drag = c.drag || pullTab('))
        self.assertEqual(1, engine.count('c.drag = c.drag || (c.tab ? pullTab : pullPart)('))
        for part in ('pullTab', 'pullPart'):
            self.assertIn(f'return {part}(', body(engine, 'takeable'))
        self.assertIn('return pins.dragPanel(key);', body(engine, 'takeable'))

    def test_a_part_of_a_composed_brick_is_resized_and_pulled_out_as_a_panel_is(self):
        """Fabien, 2026-12-23 : « what one can do on UI bricks outside a composition, one can do inside
        one — universal, uniform, the same gestures everywhere ». RESIZING a part (`nests.resize`, a
        brick or, a list, a sub-composition) : one under the other it takes a height set by hand (`h`,
        in rows), which every later gesture carries, `'content'` giving it back ; when the panel has
        its own height the others keep at least a title ; side by side the two sisters share their
        width, the others still. And a SUB-COMPOSITION leaves its panel in one block (`detach` on a
        list), what it occupied — not what it asks — leaving the panel's height."""
        engine = self._v8()
        engine.eval('''
            var L = window.WamaLayout;
            function world(tree, spans, grows) {
                var places = {a: {x: 0, y: 0, w: 24, h: 40, grid: "g"}}, said = [];
                var layout = {nests: {a: tree}, tabs: {}, docked: {}, frozen: false};
                function put(id, at, grid) {
                    said.push(id + " " + at.y + "+" + at.h + (at.sized ? " by hand" : ""));
                    places[id] = {x: at.x, y: at.y, w: at.w, h: at.h, grid: grid};
                }
                var nests = L.nests({
                    layout: layout, maxRows: 100, placeOf: function (key) { return places[key] || null; },
                    take: function (key) {
                        var p = places[key]; delete places[key];
                        return {at: {x: p.x, y: p.y, w: p.w, h: p.h}, grid: p.grid};
                    },
                    solo: put, nest: function (t, at, grid) { put(L.nestIds(t)[0], at, grid); },
                    tabs: function (group, at, grid) { put(group.ids[0], at, grid); },
                    spanOf: function (ids) { return spans[ids.join("+")] || {w: 0, h: 0}; },
                    rowsOf: function (ids) { return (spans[ids.join("+")] || {}).alone || 0; },
                    grows: function () { return grows; }, reshared: function (head) { said.push("share " + head); },
                    quietly: function (fn) { fn(); }, renested: function () {},
                });
                return {nests: nests, layout: layout, said: said};
            }
            function copy(x) { return JSON.parse(JSON.stringify(x)); }
            var two = {rows: [{brick: "a", size: 1}, {brick: "b", size: 1}]};
            var spans = {a: {w: 24, h: 20}, b: {w: 24, h: 20}};
            var out = {};
            var g = world(copy(two), spans, true);
            out.set = [g.nests.resize("a", {h: 50}), copy(g.layout.nests)];
            out.again = g.nests.resize("a", {h: 50});
            g.nests.move("b", -1); out.carried = copy(g.layout.nests);
            out.released = [g.nests.resize("a", {h: "content"}), copy(g.layout.nests), g.nests.resize("a", {h: "content"})];
            var held = world(copy(two), spans, false);
            held.nests.resize("a", {h: 90}); out.bounded = copy(held.layout.nests);
            held.nests.resize("a", {h: 1}); out.least = copy(held.layout.nests);
            var across = {columns: [{brick: "a", size: 1}, {brick: "b", size: 1}, {brick: "c", size: 2}]};
            var wide = {a: {w: 6, h: 9}, b: {w: 6, h: 9}, c: {w: 12, h: 9}};
            var w = world(copy(across), wide, true);
            out.wider = [w.nests.resize("a", {w: 9}), copy(w.layout.nests)];
            var west = world(copy(across), wide, true);
            west.nests.resize("c", {w: 15}); out.last = copy(west.layout.nests);
            var tight = world(copy(across), wide, true);
            tight.nests.resize("a", {w: 40, edge: "e"}); out.oneColumn = copy(tight.layout.nests);
            out.refused = [w.nests.resize("a", {h: 9}), g.nests.resize("a", {w: 9}), g.nests.resize("zz", {h: 9}),
                           w.nests.resize(["a", "c"], {w: 9})];
            var deep = {rows: [{brick: "a", size: 1}, {columns: [{brick: "b", size: 1}, {brick: "c", size: 1}], size: 1}]};
            var sub = {a: {w: 24, h: 20}, "b+c": {w: 24, h: 6, alone: 18}};
            var s = world(copy(deep), sub, true);
            s.nests.resize(["b", "c"], {h: 12}); out.block = copy(s.layout.nests);
            s.said.length = 0; s.nests.detach(["b", "c"]); out.blockOut = [copy(s.layout.nests), copy(s.said)];
            var low = world(copy(deep), sub, true);
            low.nests.detach(["b", "c"]); out.lowOut = copy(low.said);
            var side = world(copy(deep), {c: {w: 12, h: 20}}, true);
            side.nests.detach("c"); out.sideOut = copy(side.said);
            var not = world(copy(deep), sub, true);
            not.nests.detach(["a", "b"]); out.noPart = [copy(not.layout.nests), copy(not.said)];
            out.blocks = [L.nestBlocks(deep), L.nestBlocks(two)];
        ''')
        out = self._call(engine, 'out')
        self.assertEqual([True, {'a': {'rows': [{'brick': 'a', 'size': 1, 'h': 50}, {'brick': 'b', 'size': 1}]}}], out['set'])
        self.assertFalse(out['again'], 'nothing changes : nothing to keep')
        self.assertEqual({'b': {'rows': [{'brick': 'b', 'size': 1}, {'brick': 'a', 'size': 1, 'h': 50}]}}, out['carried'])
        self.assertEqual([True, {'b': {'rows': [{'brick': 'b', 'size': 1}, {'brick': 'a', 'size': 1}]}}, False], out['released'])
        self.assertEqual(36, out['bounded']['a']['rows'][0]['h'], 'the other keeps a title : 4 rows of 11.5 px')
        self.assertEqual(4, out['least']['a']['rows'][0]['h'])
        self.assertEqual([True, [1.5, 0.5, 2]], [out['wider'][0], [p['size'] for p in out['wider'][1]['a']['columns']]])
        self.assertEqual([1, 0.5, 2.5], [p['size'] for p in out['last']['a']['columns']],
                         'the last one is resized by the border it shares with the one before')
        self.assertEqual([1.8333, 0.1667, 2], [p['size'] for p in out['oneColumn']['a']['columns']])
        self.assertEqual([False] * 4, out['refused'],
                         'a height side by side, a width one under the other, an unknown brick, no part')
        self.assertEqual({'columns': [{'brick': 'b', 'size': 1}, {'brick': 'c', 'size': 1}], 'size': 1, 'h': 12},
                         out['block']['a']['rows'][1])
        self.assertEqual([{'b': {'columns': [{'brick': 'b', 'size': 1}, {'brick': 'c', 'size': 1}]}},
                          ['a 0+34', 'b 34+12 by hand']], out['blockOut'])
        self.assertEqual(['a 0+34', 'b 34+18'], out['lowOut'],
                         'reduced to its titles it leaves with the height it asks, taking only what it occupied')
        self.assertEqual('a 0+40', out['sideOut'][0],
                         'the sister beside the one that leaves still holds the height : the panel keeps it')
        self.assertEqual([['a'], []], [list(out['noPart'][0]), out['noPart'][1]])
        self.assertEqual([[['b', 'c']], []], out['blocks'])

    def test_what_an_engine_says_of_its_page_is_heard_by_the_common_gestures(self):
        """Revérification du 2026-12-22 — three things only the engine knows, asked through the host :
        on ONE column (a phone) nothing is arranged, whatever the way in (the title tools acted where
        the named gestures refused) ; the tab SHOWN is not always the open one (its brick may be
        removed or empty), and that is what « nest in this tab » aims at ; a panel's width in the side
        panel is not a width of the grid (nested beside, it got one column). And superposing a GROUP
        keeps its own open tab in front."""
        engine = self._v8()
        engine.eval('''
            var L = window.WamaLayout;
            function world(more) {
                var places = {}, layout = {nests: {}, tabs: {}, docked: {}, frozen: false};
                function put(id, at, grid) { places[id] = {x: at.x, y: at.y, w: at.w, h: at.h, grid: grid}; }
                ["a", "b", "c", "d"].forEach(function (id, i) { put(id, {x: 0, y: 4 * i, w: 12, h: 4}, "grid"); });
                var host = Object.assign({
                    layout: layout, maxRows: 100, placeOf: function (key) { return places[key] || null; },
                    take: function (key) {
                        var p = places[key]; delete places[key];
                        return {at: {x: p.x, y: p.y, w: p.w, h: p.h}, grid: p.grid};
                    },
                    solo: put, nest: function (tree, at, grid) { put(L.nestIds(tree)[0], at, grid); },
                    tabs: function (group, at, grid) { put(group.ids[0], at, grid); },
                    shown: function () {}, quietly: function (fn) { fn(); },
                    retabbed: function () {}, renested: function () {},
                }, more);
                return {places: places, layout: layout, nests: L.nests(host), tabs: L.superposing(host)};
            }
            var narrow = world({wide: function () { return false; }});
            narrow.nests.nest("a", "b", "a", "right"); narrow.tabs.superpose("a", "c");
            var shown = world({front: function () { return "a"; }});
            shown.tabs.superpose("a", "b"); shown.nests.nest("a", "c", null, null);
            // (…and the room beside is read BEFORE a panel is taken out : an engine that packs would let the
            // one below rise into it.)
            var beside = world({room: function () { return beside.places.a && beside.places.d ? 40 : 0; },
                                widthIn: function (w, from, to) { return from === "panel" && to === "grid" ? 16 : w; }});
            beside.places.d.grid = "panel"; beside.places.d.w = 1;
            beside.nests.nest("a", "d", "a", "right");
            var group = world({});
            group.tabs.superpose("b", "c"); group.tabs.superpose("b", "d"); group.tabs.show("c");
            group.tabs.superpose("a", "b", 0);
            var out = {narrow: [narrow.layout, Object.keys(narrow.places).length], shown: shown.layout,
                       beside: [beside.layout.nests, beside.places.a.w], group: group.layout.tabs};
        ''')
        out = self._call(engine, 'out')
        self.assertEqual([{'nests': {}, 'tabs': {}, 'docked': {}, 'frozen': False}, 4], out['narrow'])
        self.assertEqual({'a': {'rows': [{'brick': 'a', 'size': 4}, {'brick': 'c', 'size': 4}]}}, out['shown']['nests'])
        self.assertEqual([{'a': {'columns': [{'brick': 'a', 'size': 12}, {'brick': 'd', 'size': 16}]}}, 28], out['beside'])
        self.assertEqual({'b': {'ids': ['b', 'c', 'd', 'a'], 'active': 'c'}}, out['group'])

    def test_superposed_and_nested_bricks_are_two_different_things(self):
        """Fabien, 2026-12-15 : superposer = des onglets, une seule visible ; imbriquer = une brique
        composée d'autres, toutes visibles. The old stack is a COMPOSED brick (a tree since 2026-12-21)."""
        engine = self._v8()
        L = 'window.WamaLayout'
        nested = self._call(engine, f'{L}.fromPlaces([{{id:"t",x:0,y:0,w:12,h:3}},{{id:"s",x:0,y:3,w:12,h:4}}],'
                                    ' function (id) { return id === "t" ? {nest: {rows: [{brick: "t"}, {brick: "u"}]}}'
                                    ' : {brick: id}; })')
        self.assertEqual({'rows': [{'nest': {'rows': [{'brick': 't', 'size': 1}, {'brick': 'u', 'size': 1}]}},
                                   {'brick': 's'}]}, nested)
        tabs = '{orientation:"HORIZONTAL",root:{type:"leaf",data:{views:["t","u"],activeView:"u",id:"1"}}}'
        self.assertEqual({'tabs': ['t', 'u'], 'active': 'u'}, self._call(engine, f'{L}.fromDock({tabs})'))
        self.assertFalse(self._call(engine, f'{L}.same({{nest:{{rows:[{{brick:"t"}},{{brick:"u"}}]}}}}, {L}.fromDock({tabs}))'))
        # Which tab is shown is a reading state, not a layout.
        self.assertTrue(self._call(engine, f'{L}.same({{tabs:["t","u"],active:"t"}}, {L}.fromDock({tabs}))'))

    def test_a_tab_group_is_made_by_the_interface_and_put_down_by_the_engine(self):
        """Marche 3 (2026-12-21, Fabien's drop grammar aligned on Adobe Premiere) : dropped on a
        title, a brick SUPERPOSES at the place the line shows and comes to the front ; a tab leaves
        its group, changes place in it, is shown — even frozen, it is a reading. The interface keeps
        the order, the open tab and the head the pinning follows (`WamaLayout.superposing`) ; the
        engine only puts a brick alone or a group down. Played on a fake engine : no library."""
        engine = self._v8()
        engine.eval('''
            var places = {t: {x: 0, y: 0, w: 12, h: 3, grid: "g"}, u: {x: 0, y: 3, w: 12, h: 2, grid: "g"},
                          v: {x: 12, y: 0, w: 6, h: 4, grid: "g"}};
            var said = [], kept = 0;
            var layout = {nests: {p: {rows: [{brick: "p"}, {brick: "q"}]}}, tabs: {}, docked: {bottom: [["t"]]},
                          frozen: false};
            function put(id, at, grid) { places[id] = {x: at.x, y: at.y, w: at.w, h: at.h, grid: grid}; }
            var tabs = window.WamaLayout.superposing({
                layout: layout,
                placeOf: function (key) { return places[key] || null; },
                take: function (key) {
                    var p = places[key]; delete places[key];
                    return {at: {x: p.x, y: p.y, w: p.w, h: p.h}, grid: p.grid};
                },
                solo: function (id, at, grid) { said.push("solo " + id + " " + at.y + "+" + at.h); put(id, at, grid); },
                tabs: function (group, at, grid) {
                    said.push("tabs " + group.ids.join(",") + " " + group.active + " " + at.y + "+" + at.h);
                    put(group.ids[0], at, grid);
                },
                shown: function (key) { said.push("shown " + layout.tabs[key].active); },
                quietly: function (fn) { fn(); },
                retabbed: function () { kept += 1; },
            });
            function state() {
                return JSON.parse(JSON.stringify({tabs: layout.tabs, docked: layout.docked, said: said, kept: kept}));
            }
            var steps = [];
            steps.push(tabs.superpose("t", "u", 0));            // u before t : u is the head now
            steps[0] = state();
            tabs.superpose("u", "v", 1); steps.push(state());   // v between u and t
            steps.push(tabs.can("u", "p"));                     // a composed brick too (2026-12-22)
            tabs.show("t"); steps.push(state());
            tabs.reorder("t", 0); steps.push(state());          // t back to the front
            tabs.leave("u"); steps.push(state());
            layout.frozen = true;
            tabs.leave("v"); tabs.show("v"); steps.push(state());
        ''')
        joined, inserted, composed, shown, reordered, left, frozen = self._call(engine, 'steps')
        self.assertEqual({'u': {'ids': ['u', 't'], 'active': 'u'}}, joined['tabs'], 'dropped first, in front')
        self.assertEqual({'bottom': [['u']]}, joined['docked'], 'the pinning follows the head')
        self.assertEqual(['tabs u,t u 0+3'], joined['said'], 'the group takes the target place')
        self.assertEqual({'u': {'ids': ['u', 'v', 't'], 'active': 'v'}}, inserted['tabs'])
        self.assertTrue(composed)
        self.assertEqual({'u': {'ids': ['u', 'v', 't'], 'active': 't'}}, shown['tabs'])
        self.assertEqual('shown t', shown['said'][-1])
        self.assertEqual(2, shown['kept'], 'showing a tab does not regroup')
        self.assertEqual({'t': {'ids': ['t', 'u', 'v'], 'active': 't'}}, reordered['tabs'])
        self.assertEqual({'bottom': [['t']]}, reordered['docked'])
        # u leaves : it takes a place of its own just under the group, at the group's height.
        self.assertEqual({'t': {'ids': ['t', 'v'], 'active': 't'}}, left['tabs'])
        self.assertEqual('solo u 3+3', left['said'][-1])
        self.assertEqual(4, left['kept'])
        # Frozen : nothing regroups, but the open tab is still chosen (a reading).
        self.assertEqual(left['tabs']['t']['ids'], frozen['tabs']['t']['ids'])
        self.assertEqual('v', frozen['tabs']['t']['active'])
        self.assertEqual(4, frozen['kept'])
        # The pure rules : the line's place is read in the group BEFORE, a brick already there
        # moves ; the kept groups are cleaned like the server's (`surfaces._clean_tabs`).
        L = 'window.WamaLayout'
        self.assertEqual(['a', 'c', 'b'], self._call(engine, f'{L}.insertTabs(["a","b","c"], ["c"], 1)'))
        self.assertEqual(['b', 'a', 'c'], self._call(engine, f'{L}.insertTabs(["a","b","c"], ["a"], 2)'))
        self.assertEqual({'a': {'ids': ['a', 'b'], 'active': 'a'}}, self._call(
            engine, f'{L}.cleanTabs({{a: {{ids: ["a","b","gone"], active: "gone"}}, c: {{ids: ["c","b"]}},'
                    f' d: {{ids: ["d","q"]}}}}, {{a:1, b:1, c:1, d:1, p:1, q:1}},'
                    f' {{p: {{rows: [{{brick: "p"}}, {{brick: "q"}}]}}}})'),
            'a brick under the head of its composition is no tab')
        self.assertEqual({'d': {'ids': ['d', 'p'], 'active': 'p'}}, self._call(
            engine, f'{L}.cleanTabs({{d: {{ids: ["d","p"], active: "p"}}}}, {{d:1, p:1, q:1}},'
                    f' {{p: {{rows: [{{brick: "p"}}, {{brick: "q"}}]}}}})'), 'its head names the tab')

    def test_a_tab_may_carry_a_composition_and_every_gesture_works_in_it(self):
        """2026-12-22, Fabien : « une brique d'onglet doit pouvoir comporter des sous-briques, sinon ça
        ne sert à rien ». The refusal this replaces dated from 2026-12-21 (a composition was no tab).
        A brick resolves in TWO steps — its composition, then the group that has it as a tab
        (`WamaLayout.panelOf`) — and nesting, moving, detaching, showing, leaving work the same in a
        tab as in a panel : the tab, the open tab, the group's head and its pinning follow the
        composition's head. Both common bricks on ONE fake engine : no library."""
        engine = self._v8()
        engine.eval('''
            var L = window.WamaLayout, places = {}, steps = [], layout = {
                nests: {p: {rows: [{brick: "p"}, {brick: "q"}]}}, tabs: {}, docked: {bottom: [["t"]]}, frozen: false};
            ["t", "u", "v", "p"].forEach(function (id, i) { places[id] = {x: 0, y: 4 * i, w: 12, h: 4, grid: "g"}; });
            function put(id, at, grid) { places[id] = {x: at.x, y: at.y, w: at.w, h: at.h, grid: grid}; }
            var host = {
                layout: layout, maxRows: 100, placeOf: function (key) { return places[key] || null; },
                take: function (key) {
                    var p = places[key]; delete places[key];
                    return {at: {x: p.x, y: p.y, w: p.w, h: p.h}, grid: p.grid};
                },
                solo: put, nest: function (tree, at, grid) { put(L.nestIds(tree)[0], at, grid); },
                tabs: function (group, at, grid) { put(group.ids[0], at, grid); },
                shown: function () {}, quietly: function (fn) { fn(); },
                retabbed: function () {}, renested: function () {},
            };
            var tabs = L.superposing(host), stack = L.nests(host);
            function step(name) {
                var panels = Object.keys(places).sort();
                steps.push({name: name, docked: L.docks.edgeOf(layout.docked, L.panelOf(layout, "u")),
                            panels: panels.map(function (k) { return L.show(L.leafOf(layout.nests, layout.tabs, k)); }),
                            open: Object.keys(layout.tabs).map(function (k) { return layout.tabs[k].active; }),
                            heights: panels.map(function (k) { return places[k].h; })});
            }
            tabs.superpose("t", "u"); step("tabs");
            stack.nest("t", "v", null, null); step("into the open tab");
            stack.nest("t", "p", "t", "left"); step("into the tab of the aimed brick");
            tabs.show("v"); step("shown by any of its bricks");
            stack.move("v", -1); step("a new head keeps the tab open");
            var can = [stack.can("t", "p"), stack.can("x", L.panelOf(layout, "v")), tabs.can("q", "v")];
            stack.detach("v"); step("a brick leaves its composition, not the group");
            tabs.leave("q"); step("the whole tab leaves");
            can.push(tabs.can("u", "q"));
            tabs.superpose("u", "q", 0); step("a composition becomes a tab");
            tabs.dissolveAll(); stack.dissolveAll(); step("dissolved");
        ''')
        steps = {row['name']: row for row in self._call(engine, 'steps')}
        said = {name: (row['panels'], row['open']) for name, row in steps.items()}
        composed = 'nest(columns(rows(p,q),t))'
        self.assertEqual({
            'tabs': (['nest(rows(p,q))', 'tabs(t,u)', 'v'], ['u']),
            'into the open tab': (['nest(rows(p,q))', 'tabs(t,nest(rows(u,v)))'], ['u']),
            # the composition's head is p now : the first tab, the group and its pinning are named by it
            'into the tab of the aimed brick': ([f'tabs({composed},nest(rows(u,v)))'], ['p']),
            'shown by any of its bricks': ([f'tabs({composed},nest(rows(u,v)))'], ['u']),
            'a new head keeps the tab open': ([f'tabs({composed},nest(rows(v,u)))'], ['v']),
            'a brick leaves its composition, not the group': ([f'tabs({composed},u)', 'v'], ['u']),
            'the whole tab leaves': ([composed, 'u', 'v'], []),
            'a composition becomes a tab': ([f'tabs({composed},u)', 'v'], ['p']),
            'dissolved': (['p', 'q', 't', 'u', 'v'], []),
        }, said)
        self.assertEqual({'bottom'}, {row['docked'] for row in list(steps.values())[:-1]},
                         'pinned from end to end : the pin follows the head of the group')
        # What nests below keeps its height — the panel grows by it —, and leaving gives it back.
        self.assertEqual([4, 8], steps['into the open tab']['heights'])
        self.assertEqual([4, 4], steps['a brick leaves its composition, not the group']['heights'])
        # A panel does not nest in itself ; a whole GROUP nests like any panel (2026-12-23, refused until
        # then), a composition becomes a tab.
        self.assertEqual([False, True, False, True], self._call(engine, 'can'))
        # Kept, read, kept again : nothing is lost, the tab a composition loses its head in stays open.
        self.assertEqual(['tabs(t,nest(rows(u,v)))', 'tabs(t,v)', 'v'], self._call(engine, '''(function () {
            var tree = {rows: [{brick: "u", size: 1}, {brick: "v", size: 1}]};
            var kept = {slots: null, nests: {u: tree}, tabs: {t: {ids: ["t", "u"], active: "u"}}};
            var slots = ["t", "u", "v"].map(function (id, i) { return {id: id, x: 0, y: i, w: 12, h: 1}; });
            var read = L.fromStored(kept, slots), back = L.toStored(read, slots, function () { return {w: 12, h: 3}; }, kept);
            if (JSON.stringify([back.layout.nests, back.layout.tabs]) !== JSON.stringify([kept.nests, kept.tabs])) return back;
            var less = L.fromStored(Object.assign({removed: ["u"]}, kept), slots);
            return [L.show(read.zones.centre), L.show(less.zones.centre), less.zones.centre.active];
        })()'''))

    def test_a_composition_may_carry_tabs_and_every_gesture_works_in_them(self):
        """2026-12-23, Fabien : « ce qu'on peut faire sur des briques UI hors composition, on peut aussi le
        faire dans une composition. ça doit être universel, uniforme, homogène partout, les mêmes
        gestes ». The other half of the test above : a tab group INSIDE a composition, made by the same
        gesture (superposing onto the title of one of its bricks), shown, put in order, resized, taken
        out. Every gesture reads and writes the panel as ONE tree ; the kept form stays the one of the
        day before for what existed before."""
        engine = self._v8()
        engine.eval('''
            var L = window.WamaLayout, places = {}, steps = [], heard = [], layout = {
                nests: {a: {rows: [{brick: "a"}, {brick: "b"}]}}, tabs: {}, docked: {top: [["a"]]}, frozen: false};
            ["a", "c", "d", "e"].forEach(function (id, i) { places[id] = {x: 0, y: 20 * i, w: 12, h: 20, grid: "g"}; });
            function put(id, at, grid) { places[id] = {x: at.x, y: at.y, w: at.w, h: at.h, grid: grid}; }
            var host = {
                layout: layout, maxRows: 200, placeOf: function (key) { return places[key] || null; },
                take: function (key) {
                    var p = places[key]; delete places[key];
                    return {at: {x: p.x, y: p.y, w: p.w, h: p.h}, grid: p.grid};
                },
                solo: put, nest: function (tree, at, grid) { put(L.nestIds(tree)[0], at, grid); },
                tabs: function (group, at, grid) { put(group.ids[0], at, grid); },
                spanOf: function (ids) { var s = L.nestShare(layout.nests.a, ids); return {w: 12 * s.w, h: 20 * s.h}; },
                shown: function (key) { heard.push(key); }, quietly: function (fn) { fn(); }, reshared: function () {},
                retabbed: function () {}, renested: function () {},
            };
            var tabs = L.superposing(host), nests = L.nests(host);
            var api = L.arranging({layout: layout, nesting: nests, tabbing: tabs,
                                   keyOf: function (id) { return "abcde".indexOf(id) < 0 ? null : L.panelOf(layout, id); },
                                   canArrange: function (k) { return !!k; }});
            function copy(x) { return JSON.parse(JSON.stringify(x)); }
            function step(name) {
                steps.push([name, Object.keys(places).sort().map(function (k) {
                    return L.show(L.leafOf(layout.nests, layout.tabs, k)); }), copy(layout.docked)]);
            }
            var done = [];
            done.push(api.superpose("b", "c")); step("onto a daughter");
            done.push(api.superpose(["b", "c"], "d", 0)); step("into the group, first");
            done.push(api.showTab("b"), api.showTab("b")); var open = copy(layout.nests);
            done.push(api.reorderTab("b", 0)); step("in order");
            done.push(api.nest("e", "c", "right")); step("a composition in the inner tab");
            done.push(tabs.together("c", "d"), tabs.together("a", "b"), tabs.together(["c", "e"], ["b"]));
            done.push(api.resizePart, nests.resize("d", {h: 9})); var held = copy(layout.nests);
            done.push(api.leaveTab("e")); step("the nearest tab leaves whole");
            done.push(api.unnest(["b", "d"])); step("the group leaves in one block");
            done.push(api.nest("b", "a", "right")); step("and nests back, beside");
            done.push(api.superpose("a", "c")); step("a head names its whole panel");
            done.push(api.superpose(["a"], "zz"), api.superpose(["a", "b"], "c"));
            tabs.dissolveAll(); nests.dissolveAll(); step("dissolved");
            var tree = {rows: [{brick: "a", size: 1}, {tabs: [{brick: "b", size: 1},
                               {columns: [{brick: "c", size: 1}, {brick: "d", size: 1}], size: 1}], size: 1, active: "c"}]};
            var all = function () { return true; }, view = {bar: 30, look: function (id) {
                return {height: "content", ask: {a: 100, b: 400, c: 80, d: 90}[id], head: 20}; }};
            var pure = {
                titles: ["a", "b", "c", "d"].map(function (id) { return L.titleLevels(tree, id, all, false); }),
                visible: [L.visibleIds(tree, all), L.visibleIds(tree, function (id) { return id !== "c" && id !== "d"; })],
                blocks: L.nestBlocks(tree), ask: L.nestAsk(tree, view), shares: L.sharesOf(tree, 221, view),
                bands: L.bandsOf(tree, 221, view), narrow: L.narrowsOf(tree, 100),
                place: [L.nestPlace(tree, "b"), L.nestPlace(tree, "d")],
                kept: L.keptOf(L.nestRoot({tabs: [{brick: "x"}, tree], active: "a"})),
            };
        ''')
        steps = {name: (panels, docked) for name, panels, docked in self._call(engine, 'steps')}
        pinned = {'top': [['a']]}
        self.assertEqual({
            'onto a daughter': (['nest(rows(a,tabs(b,c)))', 'd', 'e'], pinned),
            'into the group, first': (['nest(rows(a,tabs(d,b,c)))', 'e'], pinned),
            'in order': (['nest(rows(a,tabs(b,d,c)))', 'e'], pinned),
            'a composition in the inner tab': (['nest(rows(a,tabs(b,d,columns(c,e))))'], pinned),
            'the nearest tab leaves whole': (['nest(rows(a,tabs(b,d)))', 'nest(columns(c,e))'], pinned),
            'the group leaves in one block': (['a', 'tabs(b,d)', 'nest(columns(c,e))'], pinned),
            'and nests back, beside': (['nest(columns(a,tabs(b,d)))', 'nest(columns(c,e))'], pinned),
            'a head names its whole panel': (['tabs(nest(columns(a,tabs(b,d))),nest(columns(c,e)))'], pinned),
            'dissolved': (['a', 'b', 'c', 'd', 'e'], pinned),
        }, steps)
        self.assertEqual('b', self._call(engine, 'open')['a']['rows'][1]['active'], 'its open tab is kept')
        self.assertEqual(['a'], self._call(engine, 'heard'), 'the engine hears which PANEL shows another tab')
        self.assertEqual([True, True, True, False, True, True, True, False, True], self._call(engine, 'done.slice(0, 9)'))
        self.assertEqual([True] * 5, self._call(engine, 'done.slice(10, 15)'))
        self.assertEqual([False, False], self._call(engine, 'done.slice(15)'), 'no such panel, no such part')
        self.assertEqual(9, self._call(engine, 'held')['a']['rows'][1]['h'], 'resizing a tab resizes its group')
        pure = self._call(engine, 'pure')
        # The title of the first brick names the whole panel, then itself ; inside a tab, the tab bar names
        # the tab — its first brick names only itself.
        self.assertEqual([[['a', 'b', 'c', 'd'], ['a']], [], [['c']], [['d']]], pure['titles'])
        self.assertEqual([['a', 'c', 'd'], ['a', 'b']], pure['visible'], 'an empty open tab gives way')
        self.assertEqual([['b', 'c', 'd']], pure['blocks'], 'a tab is taken by its tab, the group by its bar')
        self.assertEqual(100 + 1 + 30 + 90, pure['ask'], 'the open tab under its bar, not the tallest')
        self.assertEqual({'': 221, '0': 100, '1': 120, '1.0': 0, '1.1': 90, '1.1.0': 90, '1.1.1': 90}, pure['shares'])
        self.assertEqual([], pure['bands'], 'a hidden tab is not a reduced brick')
        self.assertEqual(['c', 'd'], pure['narrow'], 'each tab has the whole width of its group')
        self.assertEqual([None, {'index': 1, 'count': 2, 'dir': 'columns'}], pure['place'])
        self.assertEqual({'x': {'ids': ['x', 'a'], 'active': 'a'}}, pure['kept']['tabs'])
        self.assertEqual(['a'], list(pure['kept']['nests']), 'the group of a panel keeps its form of 2026-12-22')
        # Kept, read, kept again ; and what is only a group any more is the panel's.
        self.assertEqual(['rows(nest(rows(a,tabs(b,columns(c,d)))),x)', 'tabs(b,nest(columns(c,d)))'], self._call(engine, '''(function () {
            var slots = ["a", "b", "c", "d", "x"].map(function (id, i) { return {id: id, x: 0, y: i, w: 12, h: 1}; });
            var kept = {slots: null, nests: {a: tree}, tabs: {}};
            var read = L.fromStored(kept, slots), back = L.toStored(read, slots, function () { return {w: 12, h: 3}; }, kept);
            if (JSON.stringify([back.layout.nests, back.layout.tabs]) !== JSON.stringify([kept.nests, kept.tabs])) return back;
            return [L.show(read.zones.centre), L.show(L.fromStored(kept, slots.slice(1, 4)).zones.centre)];
        })()'''))

    def test_a_zone_is_drawn_out_of_a_tree_and_the_shape_is_unique(self):
        engine = self._v8()
        L = 'window.WamaLayout'
        tree = '{columns:[{rows:[{brick:"a"},{brick:"b"}]},{rows:[{brick:"p"},{brick:"q"}]}]}'
        self.assertEqual('rows(p,q)', self._call(
            engine, f'{L}.show({L}.prune({tree}, function (id) {{ return id === "p" || id === "q"; }}))'))
        self.assertEqual('rows(a,b)', self._call(
            engine, f'{L}.show({L}.prune({tree}, function (id) {{ return id === "a" || id === "b"; }}))'))
        # Places no cut separates — an empty brick, hidden, keeps its place and the one below is
        # packed onto it (sweep of 2026-12-15 : the ten app pages read « side by side ») — read
        # one under another, by row then in the given order ; never side by side.
        self.assertEqual('rows(a,h,b)', self._call(
            engine, f'{L}.show({L}.fromPlaces([{{id:"h",x:0,y:2,w:12,h:3}},{{id:"b",x:0,y:2,w:12,h:1}},'
                    f'{{id:"a",x:0,y:0,w:12,h:2}}]))'))
        # Nested splits in the same direction melt ; a split of one is its child.
        self.assertEqual({'rows': [{'brick': 'a'}, {'brick': 'b'}, {'brick': 'c'}]}, self._call(
            engine, f'{L}.normalize({{rows:[{{rows:[{{brick:"a"}},{{brick:"b"}}]}},{{columns:[{{brick:"c"}}]}}]}})'))

    SLOTS = ('[{id:"a",x:0,y:0,w:8,h:6},{id:"b",x:8,y:0,w:4,h:6},{id:"t",x:0,y:6,w:12,h:2},'
             '{id:"u",x:0,y:8,w:12,h:2},{id:"p1",x:0,y:0,w:1,h:4,zone:"panel"},'
             '{id:"p2",x:0,y:4,w:1,h:4,zone:"panel"}]')

    def test_what_a_page_does_not_carry_stays_in_the_layout_it_shares(self):
        """2026-12-24 (`WAMA_VOLETS §3-ter`, step 5) : several pages keep ONE layout without showing the same
        bricks (an account page has no right panel). What it says of the absent ones goes back as it was —
        a gesture there emptied the other page's panel ; the bricks the page has are never doubled."""
        engine = self._v8()
        stored = ("{slots: {a: {x: 0, y: 0, w: 1, h: 4, zone: 'left'}, p: {x: 0, y: 9, w: 1, h: 2, zone: 'panel'}},"
                  " nests: {p: {rows: [{brick: 'p'}, {brick: 'q'}]}, a: {rows: [{brick: 'a'}, {brick: 'b'}, {brick: 'r'}]}}, tabs: {s: {ids: ['s', 't'], active: 't'}}}")
        away = self._call(engine, f"window.WamaLayout.elsewhere({stored}, {{a: true, b: true}})")
        self.assertEqual({'p': {'x': 0, 'y': 9, 'w': 1, 'h': 2, 'zone': 'panel'}}, away['slots'])
        self.assertEqual(['p'], list(away['nests']))
        self.assertEqual({'s': ['s', 't']}, {k: v['ids'] for k, v in away['tabs'].items()})
        whole = self._call(engine, f"window.WamaLayout.elsewhere({stored}, "
                                   "{a: 1, b: 1, p: 1, q: 1, r: 1, s: 1, t: 1})")
        self.assertEqual({'slots': {}, 'nests': {}, 'tabs': {}}, whole, 'a page that has them all sends nothing twice')

    def test_the_kept_layout_reads_into_the_vocabulary_and_back_without_loss(self):
        """The format an account KEEPS (`surfaces.clean_layout`) is WAMA's, not a library's
        (2026-12-15) : the interface reads it into the vocabulary (`fromStored`) and writes a
        description back into it (`toStored`) — a tree engine keeps the same layouts as the grid.
        Measured the same day on every layout kept in the base : 12 of 12 back unchanged, all
        accepted by `clean_layout`."""
        engine = self._v8()
        L, S = 'window.WamaLayout', self.SLOTS
        read = lambda stored: self._call(engine, f'(function (d) {{ return ["centre=" + {L}.show(d.zones.centre), '
                                                 f'"panel=" + {L}.show(d.zones.panel)].concat(Object.keys(d.edges)'
                                                 f'.map(function (e) {{ return e + "=" + {L}.show(d.edges[e]); }})); }})'
                                                 f'({L}.fromStored({stored}, {S}))')
        # The DECLARED layout (nothing kept) : places as the page declares them.
        self.assertEqual(['centre=rows(columns(a,b),t,u)', 'panel=rows(p1,p2)'], read('{slots:null}'))
        # A kept layout : b under a, t and u NESTED and pinned to the bottom, p2 removed, the two
        # panel places on the same row (the grid packs them : never side by side). Kept as an OLD
        # pile (`stacks`) : read as a composed brick, its rows (2026-12-21).
        kept = ('{slots:{a:{x:0,y:0,w:12,h:6},b:{x:0,y:6,w:12,h:3},t:{x:0,y:9,w:12,h:2},'
                'u:{x:0,y:11,w:12,h:2},p1:{x:0,y:0,w:1,h:4,zone:"panel"},p2:{x:0,y:0,w:1,h:4,zone:"panel"}},'
                'stacks:{t:[{id:"t",h:2},{id:"u",h:2}]},docked:{bottom:[["t"]]},removed:["p2"],frozen:true}')
        self.assertEqual(['centre=rows(a,b)', 'panel=p1', 'bottom=nest(rows(t,u))'], read(kept))
        # Back into the kept format, then read again : the same layout, nothing lost.
        back = self._call(engine, f'(function () {{ var d = {L}.fromStored({kept}, {S}); '
                                  f'return {L}.toStored(d, {S}, function (id) {{ return {{w: 12, h: 3}}; }}, {kept}); }})()')
        self.assertEqual(['p2'], back['layout']['removed'])
        self.assertEqual({'bottom': [['t']]}, back['layout']['docked'])
        self.assertEqual({'t': {'rows': [{'brick': 't', 'size': 2}, {'brick': 'u', 'size': 2}]}},
                         back['layout']['nests'], 'kept in the composed form, its weights with it')
        self.assertNotIn('stacks', back['layout'])
        self.assertTrue(back['layout']['frozen'])
        self.assertEqual([], back['flattened'])
        self.assertEqual(['centre=rows(a,b)', 'panel=p1', 'bottom=nest(rows(t,u))'], read(json.dumps(back['layout'])))
        # A composition side by side, nested in rows, makes the same round trip.
        tree = ('{slots:null,nests:{t:{rows:[{columns:[{brick:"t",size:1},{brick:"a",size:2}],size:3},'
                '{brick:"u",size:1}]}}}')
        self.assertEqual(['centre=rows(b,nest(rows(columns(t,a),u)))', 'panel=rows(p1,p2)'], read(tree))
        again = self._call(engine, f'(function () {{ var d = {L}.fromStored({tree}, {S}); '
                                   f'return {L}.toStored(d, {S}, function (id) {{ return {{w: 12, h: 3}}; }}, {tree}); }})()')
        self.assertEqual({'t': {'rows': [{'columns': [{'brick': 't', 'size': 1}, {'brick': 'a', 'size': 2}], 'size': 3},
                                         {'brick': 'u', 'size': 1}]}}, again['layout']['nests'])
        # Columns share the columns of the grid by their widths — the 48 of the grid since 2026-12-20,
        # whose count the kept layout says ; a grid of another count is passed.
        stored = self._call(engine, f'{L}.toStored({{zones:{{centre:{{columns:[{{brick:"a"}},{{brick:"b"}}]}}}},edges:{{}}}},'
                                    f' {S}, function (id) {{ return {{w: id === "a" ? 2 : 1, h: 4}}; }}).layout')
        cols = stored['slots']
        self.assertEqual((0, 32, 32, 16, 48), (cols['a']['x'], cols['a']['w'], cols['b']['x'], cols['b']['w'],
                                               stored['columns']))
        cols = self._call(engine, f'{L}.toStored({{zones:{{centre:{{columns:[{{brick:"a"}},{{brick:"b"}}]}}}},edges:{{}}}},'
                                  f' {S}, function (id) {{ return {{w: id === "a" ? 2 : 1, h: 4}}; }}, null, 12).layout.slots')
        self.assertEqual((0, 8, 8, 4), (cols['a']['x'], cols['a']['w'], cols['b']['x'], cols['b']['w']))
        # The interface's grid is the server's (`surfaces.GRID_COLUMNS`), and a place a browser kept
        # without its unit is read in twelfths, the panel column untouched (`inColumns`).
        from wama.common.surfaces import GRID_COLUMNS, LEGACY_GRID_COLUMNS
        self.assertEqual([GRID_COLUMNS, LEGACY_GRID_COLUMNS],
                         self._call(engine, f'[{L}.COLUMNS, {L}.LEGACY_COLUMNS]'))
        self.assertEqual({'a': {'x': 12, 'y': 1, 'w': 36, 'h': 2}, 'p': {'x': 0, 'y': 0, 'w': 1, 'h': 3, 'zone': 'panel'}},
                         self._call(engine, f'{L}.inColumns({{a:{{x:3,y:1,w:9,h:2}},p:{{x:0,y:0,w:1,h:3,zone:"panel"}}}})'))
        self.assertEqual({'a': {'x': 3, 'y': 1, 'w': 9, 'h': 2}},
                         self._call(engine, f'{L}.inColumns({{a:{{x:3,y:1,w:9,h:2}}}}, 48, 48)'))
        self.assertIsNone(self._call(engine, f'{L}.inColumns({{a:{{x:3,y:1,w:9,h:2}}}}, 5)'))
        # gridstack takes `columnMax` above its last breakpoint, 12 when it is not said : the grid
        # engine says it is its own count (measured on 2026-12-20 : every brick cut to 12, stacked).
        self.assertIn("layout: 'list',\n                          columnMax: COLUMNS }", _js(LAYOUT_JS))
        # The ROWS (2026-12-21, 46 -> 11.5 px) : the interface's row is the server's
        # (`surfaces.ROW_HEIGHT`) ; a place said in rows of 46 px — or saying none — lands at the
        # same height, in both zones ; a row the day's does not divide is not guessed (`inRows`).
        from wama.common.surfaces import LEGACY_ROW_HEIGHT, ROW_HEIGHT
        self.assertEqual([ROW_HEIGHT, LEGACY_ROW_HEIGHT],
                         self._call(engine, f'[{L}.ROW_HEIGHT, {L}.LEGACY_ROW_HEIGHT]'))
        # The side panels, their edges and the sizes they may take : the ones the server keeps.
        from wama.common.surfaces import SIDE_PANEL_EDGES, SIDE_PANEL_HEIGHTS, SIDE_PANEL_WIDTHS, SIDE_ZONES
        self.assertEqual(SIDE_ZONES, self._call(engine, f'{L}.SIDE_ZONES'))
        self.assertEqual([SIDE_PANEL_EDGES, list(SIDE_PANEL_WIDTHS), list(SIDE_PANEL_HEIGHTS)],
                         self._call(engine, f'[{L}.SIDE_PANELS, {L}.SIDE_PANEL_WIDTHS, {L}.SIDE_PANEL_HEIGHTS]'))
        self.assertEqual([[True, 480], [False, 480], [True, 200], [True, None], [False, None], [False, None]],
                         self._call(engine, "(function () { var layout = {}; return ["
                                    "['right_panel', {w: 480.2}], ['right_panel', {w: 480}], ['right_panel', {w: 20}],"
                                    " ['right_panel', {h: 'content', w: 300}], ['right_panel', {w: 0}], ['queue', {w: 300}]]"
                                    f".map(function (a) {{ return [{L}.sizeSidePanel(layout, a[0], a[1]),"
                                    " (layout.side_panels.right_panel || {}).width || null]; }); })()"))
        # PINNED to another edge (2026-12-24) : a height there, the width kept for the day it stands
        # again ; its own edge is not written. The other one already there (2026-12-25 — they swapped until
        # then) stays, the newcomer stands on the centre's side ; it goes, nothing is said of it any more.
        self.assertEqual(
            [[True, {'right_panel': {'width': 480, 'edge': 'bottom'}}],
             [True, {'right_panel': {'width': 480, 'height': 120, 'edge': 'bottom'}}],
             [False, {'right_panel': {'width': 480, 'height': 120, 'edge': 'bottom'}}],
             [True, {'right_panel': {'width': 480, 'height': 120, 'edge': 'bottom'},
                     'left_panel': {'edge': 'bottom', 'inner': True}}],
             [True, {'right_panel': {'width': 480, 'height': 120, 'edge': 'bottom'}}],
             [False, {'right_panel': {'width': 480, 'height': 120, 'edge': 'bottom'}}],
             [False, {'right_panel': {'width': 480, 'height': 120, 'edge': 'bottom'}}]],
            self._call(engine, "(function () { var layout = {side_panels: {right_panel: {width: 480}}}; return ["
                               "['pin', 'right_panel', 'bottom'], ['size', 'right_panel', {h: 60}],"
                               " ['pin', 'right_panel', 'bottom'], ['pin', 'left_panel', 'bottom'],"
                               " ['pin', 'left_panel', ''], ['pin', 'queue', 'top'], ['pin', 'right_panel', 'middle']]"
                               f".map(function (a) {{ var ok = {L}[a[0] + 'SidePanel'](layout, a[1], a[2]);"
                               " return [ok, JSON.parse(JSON.stringify(layout.side_panels))]; }); })()"))
        self.assertFalse(self._call(engine, f"{L}.pinSidePanel({{frozen: true}}, 'left_panel', 'top')"))
        # The places of the two, gesture after gesture : `[changed, inner, edges, tabs of each, fronts]`. What
        # the server keeps of each one is what the page wrote — the two ends say the same thing.
        from wama.common.surfaces import (SIDE_PANELS, clean_layout, inner_side_panel, panel_columns,
                                          side_panel_edge, side_panel_host, surface)
        places = self._call(engine, "(function () { var layout = {docked: {left_panel: [['image']]}, side_panels: {}};"
                                    " return [['right_panel', 'left'], ['right_panel', 'left'],"
                                    " ['right_panel', 'left', 'left_panel', true], ['right_panel', 'left', 'left_panel'],"
                                    " ['right_panel', 'top'], ['left_panel', 'top', 'right_panel', true],"
                                    " ['left_panel', 'right_panel'], ['right_panel', 'left_panel'], ['left_panel', 'left_panel'],"
                                    " ['left_panel', 'right_panel', 'image'], ['right_panel', 'bottom'], ['left_panel', 'bottom'],"
                                    " ['right_panel', 'left_panel', 'image', true], ['right_panel', '']]"
                                    f".map(function (a) {{ var ok = {L}.pinSidePanel(layout, a[0], a[1], a[2], a[3]);"
                                    f" return [ok, {L}.innerSidePanel(layout), JSON.parse(JSON.stringify(layout))]; }}); }})()")
        found, seen = surface('anonymizer', 'review'), []
        for ok, inner, layout in places:
            clean = clean_layout(found, {'frozen': True, **layout})
            self.assertEqual((layout['docked'], layout['side_panels']), (clean['docked'], clean['side_panels']))
            self.assertEqual(inner, inner_side_panel(clean['side_panels'], clean['docked']))
            for panel in SIDE_PANELS:
                self.assertEqual(self._call(engine, f"[{L}.sidePanelEdge({json.dumps(layout)}, '{panel}'),"
                                                    f" {L}.sideHost({json.dumps(layout)}, '{panel}')]"),
                                 [side_panel_edge(clean['side_panels'], panel, clean['docked']),
                                  side_panel_host(clean['docked'], panel)])
            for zone in SIDE_ZONES:
                self.assertEqual(self._call(engine, f"{L}.panelColumns({json.dumps(layout)}, 48, '{zone}')"),
                                 panel_columns(clean['side_panels'], zone, clean['docked']))
            seen.append((ok, inner[:-6], *(side_panel_edge(clean['side_panels'], p, clean['docked']) for p in SIDE_PANELS),
                         {k: v[0] for k, v in clean['docked'].items()},
                         {p: v['front'] for p, v in clean['side_panels'].items() if 'front' in v}))
        own, both = {'left_panel': ['image']}, {'right_panel': ['left_panel', 'image']}
        turned = {'right_panel': ['image', 'left_panel']}
        shown = {'right_panel': 'left_panel'}
        self.assertEqual([
            (True, 'right', 'left', 'left', own, {}),          # the newcomer, on the centre's side
            (False, 'right', 'left', 'left', own, {}),         # already there : stays
            (True, 'left', 'left', 'left', own, {}),           # just BEFORE the other on screen : the border
            (True, 'right', 'left', 'left', own, {}),          # just AFTER it : the centre's side
            (True, '', 'left', 'top', own, {}),                # alone at an edge : no inner one
            (True, 'right', 'top', 'top', own, {}),            # above the other
            (True, '', 'top', 'top', both, shown),             # a TAB of the other, its own tabs following
            (False, '', 'top', 'top', both, shown),            # …which does not become a tab of its tab
            (False, '', 'top', 'top', both, shown),
            (True, '', 'top', 'top', turned, shown),           # beside another tab
            (True, '', 'bottom', 'bottom', turned, shown),     # the panel that carries it moves with it
            (True, 'left', 'bottom', 'bottom', {'right_panel': ['image']}, {}),   # out of the tabs, beside it
            (True, '', 'bottom', 'bottom', {'left_panel': ['right_panel', 'image']}, {'left_panel': 'right_panel'}),
            (True, '', 'bottom', 'right', {'left_panel': ['image']}, {}),         # home
        ], seen)
        self.assertFalse(self._call(engine, f"{L}.sizeSidePanel({{docked: {{left_panel: [['right_panel']]}}}},"
                                            " 'right_panel', {w: 300})"), 'a tab has the size of its panel')
        # Lying down, the sections go side by side in their order, in equal shares ; standing again, one
        # under the other in reading order, their heights kept, nothing overlapping.
        self.assertEqual([1, 48], self._call(engine, f"[{L}.panelColumns({{}}), "
                                                     f"{L}.panelColumns({{side_panels: {{right_panel: {{edge: 'top'}}}}}})]"))
        column = '{b:{x:0,y:9,w:1,h:4,sized:true},a:{x:0,y:0,w:1,h:9},c:{x:0,y:13,w:1,h:2}}'
        self.assertEqual({'a': {'x': 0, 'y': 0, 'w': 16, 'h': 9}, 'b': {'x': 16, 'y': 0, 'w': 16, 'h': 4, 'sized': True},
                          'c': {'x': 32, 'y': 0, 'w': 16, 'h': 2}}, self._call(engine, f'{L}.turnPanel({column}, 48)'))
        self.assertEqual({'a': {'x': 0, 'y': 0, 'w': 1, 'h': 9}, 'b': {'x': 0, 'y': 9, 'w': 1, 'h': 4, 'sized': True},
                          'c': {'x': 0, 'y': 13, 'w': 1, 'h': 2}},
                         self._call(engine, f'{L}.turnPanel({L}.turnPanel({column}, 48), 1)'))
        # What the page HIDES (the preview, until something is chosen) takes no share of the row : it keeps
        # its rank and the share it will have ; it takes it when it shows, gives it back when it goes.
        turned = self._call(engine, f"{L}.turnPanel({column}, 48, ['a', 'b', 'c'], function (id) {{ return id === 'b'; }})")
        self.assertEqual([(0, 0, 24), (24, 9, 16), (24, 0, 24)],
                         [(turned[k]['x'], turned[k]['y'], turned[k]['w']) for k in 'abc'], 'waiting under the row')
        upright = self._call(engine, f'{L}.turnPanel({json.dumps(turned)}, 1)')       # …and back at its rank
        self.assertEqual(list('abc'), sorted(upright, key=lambda k: upright[k]['y']))
        self.assertEqual([0, 9, 13], [self._call(engine, f"{L}.holdHidden({{a:{{x:0,y:0,w:1,h:9}},c:{{x:0,y:9,w:1,h:2}}}},"
                                                          f" {{b:{{w:1,h:4}}}}, ['a', 'b', 'c'], 1)")[k]['y'] for k in 'abc'])
        # A section the kept layout does NOT know ranks by its DECLARED neighbours, never by its declared
        # row : right after the closest one before it that is kept, else right before the first one after.
        ranked = lambda kept, across='false': self._call(engine, (                              # noqa: E731
            f"(function () {{ var kept = {kept}, declared = ['a', 'b', 'c', 'd'];"
            f" return declared.slice().sort(function (p, q) {{ return {L}.beforeRank({L}.slotRank(p, kept, declared, {across}),"
            f" {L}.slotRank(q, kept, declared, {across})) ? -1 : 1; }}).join(''); }})()"))
        self.assertEqual('dabc', ranked('{d:{x:0,y:0},a:{x:0,y:90}}'), 'b and c follow a, however low it was kept')
        self.assertEqual('abcd', ranked('{c:{x:0,y:40},d:{x:0,y:60}}'), 'nothing before a and b is kept : before c')
        self.assertEqual('cabd', ranked('{c:{x:0,y:0},a:{x:16,y:0},d:{x:32,y:0}}', 'true'), 'lying down, by column')
        self.assertIsNone(self._call(engine, f"{L}.slotRank('a', {{}}, ['a', 'b'], false)"), 'nothing kept : as declared')
        row = '{a:{x:0,y:0,w:24},c:{x:24,y:0,w:24}}'
        self.assertEqual({'a': {'x': 0, 'w': 16}, 'b': {'x': 16, 'w': 16}, 'c': {'x': 32, 'w': 16}},
                         self._call(engine, f"{L}.joinRow({row}, 'b', 'c', 16, 48)"))
        self.assertEqual({'a': {'x': 0, 'w': 24}, 'c': {'x': 24, 'w': 24}},
                         self._call(engine, f"{L}.leaveRow({{a:{{x:0,y:0,w:16}},b:{{x:16,y:0,w:16}},c:{{x:32,y:0,w:16}}}}, 'b', 48)"))
        # …room left empty by hand serves first, and is not filled ; several rows are the grid's.
        self.assertEqual({'a': {'x': 0, 'w': 10}, 'c': {'x': 10, 'w': 8}, 'b': {'x': 18, 'w': 16}},
                         self._call(engine, f"{L}.joinRow({{a:{{x:0,y:0,w:10}},c:{{x:20,y:0,w:8}}}}, 'b', '', 16, 48)"))
        self.assertIsNone(self._call(engine, f"{L}.leaveRow({{a:{{x:0,y:0,w:10}},c:{{x:20,y:0,w:8}}}}, 'c', 48)"))
        self.assertIsNone(self._call(engine, f"{L}.joinRow({{a:{{x:0,y:0,w:10}},c:{{x:0,y:4,w:8}}}}, 'b', '', 16, 48)"))
        # There and back gives the row it was, not shares rounded twice (the imager's own widths, 2026-12-24) ;
        # a hand that sets a width meanwhile makes it forget.
        there = ("(function (touch) { var row = {a:{x:0,y:0,w:7},i:{x:7,y:0,w:17},s:{x:24,y:0,w:12},t:{x:36,y:0,w:12}},"
                 f" M = {L}.rowMemory(), lay = function (r) {{ Object.keys(r).forEach(function (k) {{ r[k].y = 0; }}); return r; }},"
                 " on = lay(M.turn(row, ['a', 'p', 'i', 's', 't'], function () { return %s.joinRow(row, 'p', 'i', 10, 48); }));"
                 " touch(on); return M.turn(on, ['a', 'i', 's', 't'], function () { return %s.leaveRow(on, 'p', 48); }); })" % (L, L))
        self.assertEqual({'a': {'x': 0, 'w': 7}, 'i': {'x': 7, 'w': 17}, 's': {'x': 24, 'w': 12}, 't': {'x': 36, 'w': 12}},
                         self._call(engine, f'{there}(function () {{}})'))
        self.assertNotEqual(7, self._call(engine, f'{there}(function (on) {{ on.a.w += 4; on.p.x += 4; on.p.w -= 4; }})')['a']['w'])
        self.assertEqual({'a': {'x': 3, 'y': 4, 'w': 9, 'h': 8}, 'p': {'x': 0, 'y': 8, 'w': 1, 'h': 12, 'zone': 'panel'}},
                         self._call(engine, f'{L}.inRows({{a:{{x:3,y:1,w:9,h:2}},p:{{x:0,y:2,w:1,h:3,zone:"panel"}}}})'))
        self.assertEqual({'a': {'x': 3, 'y': 1, 'w': 9, 'h': 2}},
                         self._call(engine, f'{L}.inRows({{a:{{x:3,y:1,w:9,h:2}}}}, 11.5, 11.5)'))
        self.assertIsNone(self._call(engine, f'{L}.inRows({{a:{{x:3,y:1,w:9,h:2}}}}, 20)'))
        # The grid engine takes the page's row, says it when it keeps (at the server, in this
        # browser), converts what it receives or finds kept here in another row.
        grid_engine = _js(LAYOUT_JS)
        for said in ("var CELL_HEIGHT = opts.rowHeight || Layout.ROW_HEIGHT;",
                     "var body = JSON.stringify({ mark: layout.mark, slots: withAway('slots'), columns: COLUMNS, row_height: CELL_HEIGHT,",
                     "{ columns: COLUMNS, row_height: CELL_HEIGHT, slots: places }",
                     "layout.slots = Layout.inRows(layout.slots, layout.row_height, CELL_HEIGHT);",
                     "here.row_height, CELL_HEIGHT) : null;"):
            self.assertIn(said, grid_engine)
        for page_js in ('common/js/surfaces/wama-surface.js', 'common/js/wama-panel-layout.js'):
            self.assertIn('rowHeight: ', _js(page_js), page_js)
        # A kept stack whose first brick the page no longer declares : its other bricks stay nested,
        # headed by the first one still there (the grid's own rule, `buildAll`) — none is lost.
        self.assertEqual(['centre=rows(columns(a,b),nest(rows(t,u)))', 'panel=rows(p1,p2)'],
                         read('{slots:null,stacks:{gone:[{id:"gone",h:2},{id:"t",h:2},{id:"u",h:2}]}}'))
        # A SUPERPOSITION is kept since the marche 3 (2026-12-21, `tabs`, the open tab included) :
        # out and back, the same tabs, pinned with their head ; nothing flattened.
        grouped = ('{slots:null,tabs:{t:{ids:["t","u"],active:"u"}},docked:{top:[["t"]]}}')
        self.assertEqual(['centre=columns(a,b)', 'panel=rows(p1,p2)', 'top=tabs(t,u)'], read(grouped))
        back = self._call(engine, f'(function () {{ var d = {L}.fromStored({grouped}, {S}); '
                                  f'return {L}.toStored(d, {S}, function (id) {{ return {{w: 12, h: 3}}; }}, {grouped}); }})()')
        self.assertEqual({'t': {'ids': ['t', 'u'], 'active': 'u'}}, back['layout']['tabs'])
        self.assertEqual({}, back['layout']['nests'], 'a superposition is never kept as a composition')
        self.assertEqual([], back['flattened'])
        # Counter-proof : what the single column of the panel cannot hold side by side is SAID.
        lossy = self._call(engine, f'{L}.toStored({{zones:{{panel:{{columns:[{{brick:"p1"}},{{brick:"p2"}}]}},'
                                   f'centre:{{tabs:["t","u"],active:"u"}}}},edges:{{}}}}, {S}, function () {{ return {{w:1,h:2}}; }})')
        self.assertEqual(['p1'], lossy['flattened'])
        self.assertEqual({'t': {'ids': ['t', 'u'], 'active': 'u'}}, lossy['layout']['tabs'])

    def test_both_engines_describe_themselves_and_give_themselves_to_the_interface(self):
        """Each engine READS itself (`describe`) and is the page's layout for the interface
        (`adopt`) ; pages load the interface BEFORE the engine."""
        grid, dock = _js(LAYOUT_JS), _js('common/js/wama-dock-layout.js')
        for name, engine in (('grid', grid), ('dock', dock)):
            self.assertIn('describe: describe,', engine, name)
            self.assertIn('WamaLayout.adopt(', engine.replace('Layout.adopt(', 'WamaLayout.adopt('), name)
        # The dock engine takes the tree of a grid from the interface : one home.
        self.assertNotIn('function treeOf(', dock)
        self.assertIn('var Layout = global.WamaLayout;', dock)
        from py_mini_racer import MiniRacer
        served = Path(settings.BASE_DIR) / 'staticfiles'
        for rel in (self.INTERFACE, 'common/js/wama-dock-layout.js'):
            MiniRacer().eval('(function(){' + (served / rel).read_text(encoding='utf-8') + '})')
        for template in (Path(settings.BASE_DIR) / 'wama' / 'common' / 'templates' / 'common' / 'surface.html',
                         Path(settings.BASE_DIR) / 'wama' / 'templates' / 'base.html'):
            page = template.read_text(encoding='utf-8')
            self.assertLess(page.index(self.INTERFACE), page.index(LAYOUT_JS), template.name)
        loader = _js('common/js/wama-panel-layout.js')
        self.assertLess(loader.index('me.dataset.interfaceJs'), loader.index('me.dataset.layoutJs'))

    def test_a_gesture_a_brick_does_not_allow_never_happens_whatever_the_engine(self):
        """Fabien, 2026-12-15 : two settings per brick, `removable` and `movable`, yes by default,
        that the INTERFACE enforces whatever the engine. Played on a fake engine : the named
        gestures go through `adopt`, which reads what each brick allows from the engine's list."""
        engine = self._v8()
        out = self._call(engine, '''(function () {
            var calls = [];
            function gesture(name) {
                return function () { calls.push(name + ' ' + [].slice.call(arguments).join(',')); return true; };
            }
            var fake = {bricks: function () {
                return [{id: 'f', removable: false, movable: false}, {id: 'k', removable: true, movable: true},
                        {id: 'r', movable: false}];
            }};
            Object.keys(window.WamaLayout.GATES).concat(['closeWindow']).forEach(function (n) {
                fake[n] = gesture(n);
            });
            var Lay = window.WamaLayout, L = Lay.adopt(fake);
            return {
                stopped: [L.remove('f'), L.move('f', {}), L.nest('f', 'k'), L.nest('k', 'f'), L.unnest('f'),
                          L.pin('f', 'top'), L.openWindow('f'), L.move('r', {})],
                done: [L.remove('k'), L.move('k', {}), L.nest('k', 'x'), L.remove('r'), L.closeWindow('f')],
                calls: calls.slice(), page: Lay.page() === L,
                // Resizing and pinning have their own setting (2026-12-24) : a brick that stays put is
                // resized ; one that keeps its size is moved ; one without a pin is moved, not pinned.
                axes: ['move', 'resize', 'resizePart', 'pin', 'openWindow'].map(function (n) {
                    return [{movable: false}, {resizable: false}, {dockable: false}].map(function (slot) { return Lay.allows(slot, n); });
                }),
                // Every gated gesture, on a brick that refuses it ; the brick that RECEIVES is asked too,
                // each brick of a mother aimed at by her list (2026-12-22).
                every: Object.keys(Lay.GATES).filter(function (n) { return L[n]('f') !== false; }),
                received: [L.superpose('k', 'f'), L.superpose('f', 'k'), L.nest('k', ['x', 'f']), L.nest('k', ['x', 'y'])],
                allows: [Lay.allows({}, 'remove'), Lay.allows({removable: false}, 'move'),
                         Lay.allows({movable: false}, 'move'), Lay.allows(null, 'remove'),
                         Lay.allows({movable: false}, 'putBack')]};
        })()''')
        self.assertEqual([False] * 8, out['stopped'])
        self.assertEqual([True] * 5, out['done'])
        self.assertEqual(['remove k', 'move k,[object Object]', 'nest k,x', 'remove r', 'closeWindow f'],
                         out['calls'], 'a gesture a brick does not allow never reaches the engine')
        self.assertTrue(out['page'])
        self.assertEqual(['resize', 'resizePart'], out['every'], 'gated, yet done on a brick that refuses it')
        self.assertEqual([[False, True, True], [True, False, True], [True, False, True], [False, True, False],
                          [False, True, False]], out['axes'])
        self.assertEqual([False, False, False, True], out['received'])
        self.assertEqual([True, True, False, True, True], out['allows'])
        # The grid engine reads the same rule for what it SHOWS : the cross, the pin, the drag and
        # the handles, the titles another panel superposes onto (2026-12-21 : a title drop
        # superposes) — and its list says each brick's flags.
        grid = _js(LAYOUT_JS)
        for shown in ("Layout.allows(frames[id] && frames[id].slot, gesture)",
                      "if (may('remove') && lets(id, 'remove')) box.appendChild(toolButton('fa-xmark'",
                      "if (rec && !lets(key, 'move')) at.noMove = true;", "if (rec && !lets(key, 'resize')) at.noResize = true;",
                      "|| !lets(other, 'superpose')) return;",
                      "if (wide && lets(id, 'leaveTab')) tabsOf(id).forEach(function (ids) {",
                      # …and nothing in the titles arranges a page laid out on one column (2026-12-22)
                      "var movable = wide && lets(id, 'nest');", "var wide = arranged = onFullGrid();",
                      # …the tools follow the GRID's change of columns, 100 ms after the window's
                      "if (grid) grid.on('change', queueBands);",
                      # the « Imbriquer » menu and the drop inside a section offer only panels that
                      # let themselves be nested, and a brick that cannot move has no tool to move
                      # among its sisters or leave its composition
                      "shownOf(k) && lets(k, 'nest') && nesting.can(key, k)",
                      "if (!key || !lets(key, 'nest')) return out;",
                      "|| !lets(other, 'nest')) return;",
                      "if (sib && movable && sib.index > 0)", "if (sib && movable && sib.index < sib.count - 1)",
                      "if (tree && wide && !isTab(id) && lets(id, 'unnest'))"):
            self.assertIn(shown, grid)
        # Every engine's list says the two settings by the interface's single writing.
        for name, engine_js in (('grid', grid), ('dock', _js('common/js/wama-dock-layout.js'))):
            self.assertIn('Layout.limitsOf(s)', engine_js, name)
            self.assertNotIn('s.removable !== false', engine_js, name)
        self.assertEqual({'removable': False, 'movable': True, 'resizable': True, 'dockable': True, 'height': 'content'},
                         self._call(engine, 'window.WamaLayout.limitsOf({removable: false})'))
        self.assertEqual('scroll', self._call(engine, 'window.WamaLayout.limitsOf({height: "scroll"})')['height'])

    def test_a_page_says_what_it_lets_be_arranged_frozen_and_open(self):
        """Fabien, 2026-12-24 : « différents niveaux de manipulation des briques UI » instead of all or
        nothing — nothing, resize, move, all. The page declares the level of its OPEN layout ; a frozen one
        allows resizing at most. One ladder, said by the server and read by every engine : the interface
        knows the same levels and the same default, and every gesture of the contract asks for one."""
        from unittest import mock

        from wama.common.surfaces import ARRANGE_LEVELS, arranging
        engine = self._v8()
        self.assertEqual([list(ARRANGE_LEVELS), arranging(object())],
                         self._call(engine, '[window.WamaLayout.LEVELS, window.WamaLayout.ARRANGING]'))
        self.assertEqual({'locked': 'resize', 'open': 'all'}, arranging(object()))
        self.assertEqual([('none', 'none'), ('resize', 'resize'), ('resize', 'move'), ('resize', 'all')],
                         [tuple(arranging(mock.Mock(arranging=level)).values()) for level in ARRANGE_LEVELS])
        with self.assertRaises(ValueError):
            arranging(mock.Mock(arranging='some'))
        said = self._call(engine, '''(function () {
            var L = window.WamaLayout, out = {};
            ['none', 'resize', 'move', 'all'].forEach(function (level) {
                out[level] = Object.keys(L.GATES).concat(['putBack', 'add', 'dragIn']).filter(function (gesture) {
                    return L.may({frozen: false, arranging: {locked: 'none', open: level}}, gesture);
                }).sort();
            });
            // said by nobody (a page served before the levels) : what WAMA lets everywhere
            out.locked = Object.keys(L.GATES).filter(function (g) { return L.may({frozen: true}, g); }).sort();
            out.unknown = Object.keys(L.NEEDS).filter(function (g) { return L.CONTRACT.indexOf(g) < 0; });
            return out;
        })()''')
        self.assertEqual([], said['none'])
        self.assertEqual(['resize', 'resizePart'], said['resize'])
        self.assertEqual(['resize', 'resizePart'], said['locked'], 'the padlock closed, WAMA still resizes')
        self.assertEqual({'add', 'dragIn', 'putBack', 'remove'}, set(said['all']) - set(said['move']),
                         'a brick enters or leaves the page at the last level only')
        self.assertIn('move', said['move'])
        self.assertEqual([], said['unknown'], 'a level asked for by a gesture the contract does not name')

    def test_a_brick_s_height_nature_bounds_it_in_the_panel_only_when_it_is_not_content(self):
        """B17 (`WAMA_VOLETS §3-ter`, rule confirmed by Fabien on 2026-12-19) : in the PANEL column,
        which scrolls as one, a `content` brick unrolls whole — no scroll inside a scroll (Fabien,
        2026-10-31) ; a `fill` or `scroll` brick stops at its USEFUL size, a share of the window,
        beyond which its body scrolls (2026-11-18). Outside the panel the interface sets no bound ;
        an unknown or missing nature reads as `content`. The bound of 2026-11-18 held for EVERY
        panel brick : the assistant's settings scrolled in their brick, and a frozen page gave its
        bricks their height back only once reloaded (seen on 2026-12-19)."""
        engine = self._v8()
        out = self._call(engine, '''(function () {
            var L = window.WamaLayout, unbound = function (v) { return v === Infinity; };
            return {
                natures: L.HEIGHTS, share: L.USEFUL_SHARE,
                of: [L.heightOf({height: 'fill'}), L.heightOf({height: 'scroll'}), L.heightOf({}),
                     L.heightOf(null), L.heightOf({height: 'giant'})],
                panel: [unbound(L.fitLimit({height: 'content'}, 'panel', 1000)),
                        L.fitLimit({height: 'fill'}, 'panel', 1000),
                        L.fitLimit({height: 'scroll'}, 'panel', 1000),
                        unbound(L.fitLimit({}, 'panel', 1000))],
                grid: [unbound(L.fitLimit({height: 'scroll'}, 'grid', 1000)),
                       unbound(L.fitLimit({height: 'fill'}, 'centre', 1000))],
            };
        })()''')
        self.assertEqual(['content', 'fill', 'scroll'], out['natures'])
        self.assertEqual(0.5, out['share'])
        self.assertEqual(['fill', 'scroll', 'content', 'content', 'content'], out['of'])
        self.assertEqual([True, 500, 500, True], out['panel'])
        self.assertEqual([True, True], out['grid'])

    def test_in_the_centre_a_scroll_brick_holds_the_height_someone_chose_and_follows_its_content_otherwise(self):
        """B17 in the CENTRE (Fabien, 2026-12-19, way 1 of the council's opinion) : the nature is
        read against the CONTAINER. The height the PAGE declares in the centre is a chosen height :
        a `scroll` brick holds it and scrolls inside (the score above the transport, the segment list
        above the timeline — measured : 15 of the 25 centre `scroll` slots have something below them).
        With no chosen height (added from the palette, come from the panel) a brick that is not
        `fill` follows its content and the page scrolls. What the page declares AT ITS CONTENT'S
        HEIGHT follows it (`fit` : an app page's card, progress and bar) ; a `fill` brick fills its
        place ; a height set by hand holds everywhere ; in the panel every other brick follows
        (`fitLimit` bounds it). The engine asks the interface and owns none of it. A first writing
        made every centre `content` brick follow : the Actions brick of a surface, 4 rows instead of
        its declared 5, then gave its height to a pinned row and squashed the pile beside it to
        48 px (`check_surface_nests`, measured) — not the way Fabien validated.

        2026-12-20 (Fabien : « ok pour le plancher du transport ») : the height the page declares to
        a `content` brick in the centre is a FLOOR, not a height that holds — measured, the transport
        of `anonymizer.review_video` hid 18 to 23 px of its controls, `composer.score`'s 24 to 29 px.
        It follows its content and never goes below the declared rows (`floorOf`) : the Actions
        brick keeps its 5 rows, the transport grows to its controls. A `scroll` brick still holds."""
        engine = self._v8()
        out = self._call(engine, '''(function () {
            var L = window.WamaLayout, who = ['page', '', 'hand'];
            var slots = {content: {height: 'content'}, fill: {height: 'fill'}, scroll: {height: 'scroll'},
                         fit: {height: 'content', fit: true}};
            var table = {};
            ['grid', 'panel'].forEach(function (zone) {
                Object.keys(slots).forEach(function (kind) {
                    table[zone + ':' + kind] = who.map(function (w) { return L.follows(slots[kind], zone, w); });
                });
            });
            return table;
        })()''')
        #                          page   nobody  hand
        self.assertEqual({'grid:content': [True, True, False],
                          'grid:fill': [False, False, False],
                          'grid:scroll': [False, True, False],
                          'grid:fit': [True, True, False],
                          'panel:content': [True, True, False],
                          'panel:fill': [True, True, False],
                          'panel:scroll': [True, True, False],
                          'panel:fit': [True, True, False]}, out)
        floors = self._call(engine, '''(function () {
            var L = window.WamaLayout;
            return [L.floorOf({height: 'content', h: 5}, 'grid', 'page'),
                    L.floorOf({h: 3}, 'grid', 'page'),
                    L.floorOf({height: 'content', h: 5}, 'grid', ''),
                    L.floorOf({height: 'content', h: 5}, 'grid', 'hand'),
                    L.floorOf({height: 'content', h: 5}, 'panel', 'page'),
                    L.floorOf({height: 'content', h: 5, fit: true}, 'grid', 'page'),
                    L.floorOf({height: 'scroll', h: 5}, 'grid', 'page'),
                    L.floorOf({height: 'content'}, 'grid', 'page'),
                    L.floorOf(null, 'grid', 'page')];
        })()''')
        self.assertEqual([5, 3, 0, 0, 0, 0, 0, 0, 0], floors,
                         'a floor only for what the page declares `content` in the centre')
        layout = _js(LAYOUT_JS)
        self.assertIn('rows = Math.min(Math.max(rows, Layout.floorOf(rec.slot, zone, chosenHeight(rec, zone))), MAX_ROWS);',
                      layout)
        self.assertIn("return declaredHere(rec, zone) ? 'page' : '';", layout)
        self.assertIn("return zone === 'grid' && !rec.slot.added && (rec.slot.zone || 'grid') === 'grid';", layout)

    def test_under_its_minimum_a_brick_shows_its_title_only_and_a_composition_judges_each_by_its_share(self):
        """REDUCE TO A BAND (B17, step 2 of the order of 2026-12-19 ; Fabien, 2026-12-13 : « a UI
        brick reduced too far becomes a kind of tab carrying just its title », height first). The
        minimum lies between a place of ONE row (room for its title alone) and one of TWO (its title
        and a row of body — the transport, measured : 46 px of body) ; a brick that follows its
        content is never reduced (its height IS its content : a queue's bar fits on one row). In a
        composed brick (a pile before 2026-12-21) each brick is judged on the share of the height its
        weight WOULD get, never on its current size, which the reduction changes : a pile beside a
        low pinned panel kept 16 px of unreadable body (48 px
        measured, `check_surface_nests`). Since 2026-12-23 (4.2b) that share follows the natures
        (`sharesOf`) : a brick that receives all it ASKS is never reduced, whatever its weight — the
        third argument became what the engine measures. The engine asks the interface, watches every panel's size,
        and hides the body by CSS — the title stays shown on a frozen page. The minimum is a size in
        PX (69, one and a half rows of 46 px) since the rows went to 11.5 px (2026-12-21) : a size to
        READ a brick, not a unit of the grid — written in rows, it would have been divided by four."""
        engine = self._v8()
        out = self._call(engine, '''(function () {
            var L = window.WamaLayout;
            return {
                below: L.MIN_SIZE,
                one: L.reduces(34, false), two: L.reduces(78, false),
                squeezed: L.reduces(48, false), follows: L.reduces(34, true),
                hidden: L.reduces(0, false),
                // a title wrapped on several lines raises the minimum by as much (2026-12-23) : at 74 px
                // a 73 px title left one pixel of body
                wrapped: [L.reduces(74, false, 73), L.reduces(96, false, 73), L.reduces(69, false, 32)],
                wrappedPile: L.bandsOf({rows: [{brick: 'image'}, {brick: 'objects'}]}, 149, {look: function (id) {
                    return {height: 'fill', ask: 300, head: id === 'image' ? 73 : 32};
                }}),
                pile: L.bandsOf({rows: [{brick: 'image', size: 3}, {brick: 'objects', size: 1}]}, 184),
                pileFollows: L.bandsOf({rows: [{brick: 'image', size: 3}, {brick: 'objects', size: 1}]}, 184,
                                       {look: function (id) {
                                           return id === 'objects' ? {height: 'content', ask: 40} : {height: 'fill', ask: 300};
                                       }}),
                roomy: L.bandsOf({rows: [{brick: 'image', size: 3}, {brick: 'objects', size: 1}]}, 368),
                // side by side, each gets the whole height : none is reduced
                across: L.bandsOf({columns: [{brick: 'image', size: 3}, {brick: 'objects', size: 1}]}, 184),
            };
        })()''')
        self.assertEqual(69, out['below'])
        self.assertEqual([True, False, True, False, False],
                         [out['one'], out['two'], out['squeezed'], out['follows'], out['hidden']])
        self.assertEqual([True, False, False], out['wrapped'])
        self.assertEqual(['image'], out['wrappedPile'])
        self.assertEqual(['objects'], out['pile'])
        self.assertEqual([], out['pileFollows'])
        self.assertEqual([], out['roomy'])
        self.assertEqual([], out['across'])
        layout = _js(LAYOUT_JS)
        for shown in ("(tree ? Layout.bandsOf(tree, height, view)",
                      # a tab group : only the shown content has a height, the panel's under its tab bar
                      # — a brick alone or a composition (2026-12-22)
                      "content.clientHeight - (bar ? bar.offsetHeight : 0)",
                      "var one = shownOfPanel(key), tree = layout.nests[one], view = tree ? nestView(one) : null;",
                      ": folds.has(one) || Layout.reduces(height, follows(one), openHead(frames[one])) ? [one] : [])",
                      "frames[id].section.classList.toggle('is-reduced', !!reduced[id]);",
                      "frames[slot.id] = rec;\n            watchBand(el);",
                      "shells[key] = el;\n            watchBand(el);",
                      "reduced: frames[s.id].section.classList.contains('is-reduced'),"):
            self.assertIn(shown, layout)
        css = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'css' / 'wama-surface.css').read_text(encoding='utf-8')
        self.assertIn('.wama-brick-section.is-reduced > .wama-brick-body { display: none; }', css)
        # … and the tools the brick itself put in its title, which act on that hidden body
        self.assertIn('.wama-brick-section.is-reduced > .wama-brick-head > :not(.wama-brick-title)'
                      ':not(.wama-brick-layout-tools):not(.wama-brick-dock):not(.wama-brick-fold) { display: none; }', css)
        self.assertIn('.wama-brick-shell .wama-brick-section.is-reduced { flex: 0 0 auto; }', css)
        # a sub-composition all reduced folds to its titles; side by side, a brick reduced in height
        # keeps its share of the WIDTH (decision of 2026-12-22)
        self.assertIn("Layout.collapsedOf(layout.nests[key], Object.keys(reduced))", layout)
        self.assertIn("n.classList.toggle('is-reduced', !!folded[n.dataset.nestPath]);", layout)
        self.assertIn('.wama-brick-nest.is-rows > .wama-brick-nest.is-reduced { flex: 0 0 auto; }', css)
        self.assertIn('.wama-brick-nest.is-columns > .wama-brick-nest.is-reduced { flex: var(--wama-nest-weight, 1) 1 0; }', css)

    def test_in_a_composed_brick_only_the_long_content_scrolls_and_the_short_one_stays_whole(self):
        """4.2b (`WAMA_VOLETS §3-ter`, accepted by Fabien on 2026-12-21, made precise on the 22nd) :
        « side by side, one content long, the other short : the long one scrolls in itself, the short
        one stays visible ». Every brick of a composition ASKS the height it would have alone
        (`askOf`) ; one under the other the asks add up, side by side the greatest wins, bounded by
        the window (`nestAsk`). When the place is short the smallest asks are served first and the
        long ones share the rest (`sharesOf`) — the mother never scrolls a daughter out of view. The
        composition GROWS with its bricks wherever the container scrolls as one, the centre and the
        panel alike — even with a brick that fills (`fill`), which asks its chosen height (2026-12-23,
        Fabien on the Composer's editing page : « the centre must scroll » ; before, the others then
        scrolled in themselves). A height set by hand (`h`, in rows) is an ask that holds.
        Before : each brick got the share of its weight, whatever it had to
        show, and the panel kept the sum of the heights it was made of."""
        engine = self._v8()
        out = self._call(engine, '''(function () {
            var L = window.WamaLayout;
            function view(of, limit) {
                return {look: function (id) { return of[id] || null; }, px: function (r) { return r * 10; }, limit: limit};
            }
            var short = {height: 'content', ask: 100}, long = {height: 'content', ask: 900},
                list = {height: 'scroll', ask: 400}, scene = {height: 'fill', ask: 300};
            var v = view({s: short, l: long, q: list, f: scene, g: scene, n: {height: 'fill', ask: null}}, 600);
            var rows = function () { return {rows: [].slice.call(arguments).map(part)}; };
            var columns = function () { return {columns: [].slice.call(arguments).map(part)}; };
            function part(p) { return typeof p === 'string' ? {brick: p} : p; }
            return {
                ask: [L.askOf({height: 'content'}, 'grid', 120, 200, 1000), L.askOf({height: 'content'}, 'grid', 300, 200, 1000),
                      L.askOf({height: 'scroll'}, 'grid', 900, 200, 1000), L.askOf({height: 'scroll'}, 'grid', 900, 0, 1000),
                      L.askOf({height: 'scroll'}, 'panel', 900, 0, 1000), L.askOf({height: 'content'}, 'panel', 900, 0, 1000),
                      L.askOf({height: 'fill'}, 'grid', 900, 300, 1000), L.askOf({height: 'fill'}, 'grid', 900, 0, 1000)],
                filled: [L.nestAsk(rows('l', 'f'), v), L.sharesOf(rows('l', 'f'), 1201, v)],
                sum: L.nestAsk(rows('s', 'l'), v), across: L.nestAsk(columns('s', 'l'), v),
                hand: L.nestAsk(rows('s', {brick: 'l', h: 20}), v),
                tall: L.nestAsk(columns('s', {brick: 'l', h: 80}), v),
                hidden: L.nestAsk(rows('s', 'gone'), v),
                // 501 px, a 1 px line between the two : the short one whole, the long one the rest
                squeezed: L.sharesOf(rows('s', 'l'), 501, v),
                // room to spare goes to what scrolls or fills, else to the last
                spare: L.sharesOf(rows('q', 's'), 701, v), last: L.sharesOf(rows('s', 's'), 401, v),
                // the ones that fill share what the others leave, by their weights
                fills: L.sharesOf(rows('s', {brick: 'f', size: 3}, {brick: 'g', size: 1}), 502, v),
                both: L.sharesOf(columns('s', 'l'), 600, v),
                deep: L.sharesOf(rows('s', columns('l', rows('s', 'q'))), 501, v),
                // a height chosen by hand is served FIRST, whatever the others ask, as long as each
                // keeps its title (46 px) : the border one drags follows the pointer (2026-12-23)
                chosen: L.sharesOf(rows({brick: 'l', h: 30}, 's'), 351, v),
                chosenTooTall: L.sharesOf(rows({brick: 'l', h: 90}, 's'), 401, v),
            };
        })()''')
        self.assertEqual([200, 300, 200, 900, 500, 900, 300, 500], out['ask'])
        self.assertEqual([1201, {'': 1201, '0': 900, '1': 300}], out['filled'], 'one that fills : the page scrolls')
        self.assertEqual([1001, 600, 301, 800, 100],
                         [out[k] for k in ('sum', 'across', 'hand', 'tall', 'hidden')])
        self.assertEqual({'': 501, '0': 100, '1': 400}, out['squeezed'])
        self.assertEqual({'': 701, '0': 600, '1': 100}, out['spare'])
        self.assertEqual({'': 401, '0': 100, '1': 300}, out['last'])
        self.assertEqual({'': 502, '0': 100, '1': 300, '2': 100}, out['fills'])
        self.assertEqual({'': 600, '0': 600, '1': 600}, out['both'])
        self.assertEqual({'': 351, '0': 300, '1': 50}, out['chosen'])
        self.assertEqual({'': 401, '0': 354, '1': 46}, out['chosenTooTall'])
        self.assertEqual({'': 501, '0': 100, '1': 400, '1.0': 400, '1.1': 400, '1.1.0': 100, '1.1.1': 299}, out['deep'])
        layout = _js(LAYOUT_JS)
        for shown in ('if (head) { refitNest(head); return; }',
                      'Layout.shareNest(nestEl(one), tree, Layout.sharesOf(tree, height, view));',
                      'ask = Layout.nestAsk(layout.nests[head], view);',
                      'Object.keys(layout.nests).forEach(refitNest);',
                      'return !handSized(panelOf(head));',
                      # one that fills asks the height it would have alone, added from the palette too
                      "var own = declaredHere(rec, zone) || (zone === 'grid' && Layout.heightOf(rec.slot) === 'fill');",
                      # judged on the width the grid gives, not on the one it is still animating
                      'width = Math.max(width, node.w * node.grid.cellWidth() - el.clientWidth + width);'):
            self.assertIn(shown, layout)

    def test_the_open_tabs_of_a_composition_are_said_and_taken_back(self):
        """2026-12-23 (`WamaLayout.composed`) : a declared composition keeps the head of each open tab, outermost
        first ; taken back, the outermost group has the last word, and a brick gone since is forgotten."""
        out = self._call(self._v8(), '''(function () {
            var L = window.WamaLayout;
            var tree = L.nestRoot({rows: [{brick: 'a'}, {tabs: [{brick: 'b'},
                {rows: [{brick: 'c'}, {tabs: [{brick: 'd'}, {brick: 'e'}]}]}]}]});
            var deep = L.reopenTabs(tree, ['e']), front = L.reopenTabs(tree, ['b', 'e']);
            return {home: L.openTabs(tree), deep: L.openTabs(deep), front: L.openTabs(front),
                    round: JSON.stringify(L.reopenTabs(tree, L.openTabs(front))) === JSON.stringify(front),
                    gone: L.openTabs(L.reopenTabs(tree, ['gone'])), alone: L.openTabs({brick: 'a'}), none: L.openTabs(null)};
        })()''')
        self.assertEqual({'home': ['b', 'd'], 'deep': ['c', 'e'], 'front': ['b', 'e'], 'round': True,
                          'gone': ['b', 'd'], 'alone': [], 'none': []}, out)

    def test_a_folded_brick_asks_its_title_only_and_its_sisters_take_the_room(self):
        """FOLDED BY CHOICE (2026-12-23, `WamaLayout.folds`) — in a composition too, by the same
        chevron : it asks its title, whatever its nature ; a height set by hand WAITS for it, and
        what is left goes to a sister that is open. The state is one form : what differs from the
        slot's declaration. Pulling a folded part taller opens it ; too low to show its body, it
        stays folded."""
        out = self._call(self._v8(), '''(function () {
            var L = window.WamaLayout, slots = {a: {}, b: {collapsed: true}, c: {collapsed: false}};
            var layout = {collapsed: {b: false}, nests: {a: {rows: [{brick: 'a', size: 1}, {brick: 'c', size: 1}]}}};
            var folds = L.folds(layout, function (id) { return slots[id]; });
            var said = [['a', 'b', 'c'].map(folds.has), ['a', 'b', 'c'].map(folds.declares)];
            said.push(folds.set(['a', 'b', 'gone'], true), JSON.stringify(layout.collapsed),
                      folds.set(['a', 'b'], true), folds.set(['a'], false), JSON.stringify(layout.collapsed));
            function view(closed) {
                return {limit: 600, px: function (r) { return r * 10; }, look: function (id) {
                    return closed.indexOf(id) >= 0 ? {height: 'content', ask: 34, head: 34, collapsed: true}
                                                   : {height: id === 'f' ? 'fill' : 'content', ask: id === 'f' ? 300 : 100, head: 34};
                }};
            }
            var held = {rows: [{brick: 'a', h: 30}, {brick: 'c'}]}, last = {rows: [{brick: 'a'}, {brick: 'c'}]},
                deep = {rows: [{columns: [{brick: 'a'}, {brick: 'f'}], h: 40}, {brick: 'c'}]};
            // the gestures, on an engine that only says what it is told
            var heard = [], frozen = false;
            var play = L.arranging({layout: layout, nesting: {groupOf: function () {}}, tabbing: {},
                keyOf: function (id) { return slots[id] ? id : null; }, canArrange: function () { return true; },
                folds: folds, refolded: function (ids) { heard.push(ids.join('+')); },
                mayFold: function (id) { return !frozen || folds.declares(id) || folds.has(id); }});
            var done = [play.collapse('a'), play.collapse('a'), play.expand('a'), play.expand('gone'), play.collapse(['a', 'c'])];
            play.expand(['a', 'c']); frozen = true;
            done.push(play.collapse('a'), play.collapse('c'));
            folds.clear();
            // a part of a composition pulled by its border
            var spans = {a: 3, c: 9}, grid = {a: {x: 0, y: 0, w: 12, h: 12, grid: 'g'}};
            var nests = L.nests({layout: {nests: layout.nests, docked: {}, frozen: false}, maxRows: 99, folds: folds,
                placeOf: function (k) { return grid[k]; }, spanOf: function (ids) { return {w: 12, h: spans[ids[0]]}; },
                grows: function () { return true; }, reshared: function () {}, renested: function () {}, quietly: function (fn) { fn(); }});
            folds.set(['a'], true);
            var pulled = [nests.resize('a', {h: 4}), folds.has('a'), nests.resize('a', {h: 20}), folds.has('a'), layout.nests.a.rows[0].h];
            return {
                said: said, done: done, heard: heard, pulled: pulled, after: JSON.stringify(layout.collapsed),
                ask: [L.nestAsk(held, view([])), L.nestAsk(held, view(['a'])), L.nestAsk(deep, view(['a', 'f']))],
                shares: L.sharesOf(held, 501, view(['a'])), toTheOpenOne: L.sharesOf(last, 501, view(['c'])),
                all: L.sharesOf(last, 69, view(['a', 'c'])),
                bands: [L.bandsOf(held, 501, view(['a'])), L.bandsOf(held, 501, view([]))],
            };
        })()''')
        self.assertEqual([[False, False, False], [False, True, True], True, '{"a":true}', False, True, '{}'], out['said'])
        self.assertEqual([True, False, True, False, True, False, True], out['done'])
        self.assertEqual(['a', 'a', 'a+c', 'a+c', 'c'], out['heard'], 'frozen : only what the page declares')
        self.assertEqual([False, True, True, False, 20], out['pulled'], 'too low it stays folded, taller it opens')
        self.assertEqual([401, 135, 135], out['ask'])
        self.assertEqual({'': 501, '0': 34, '1': 466}, out['shares'])
        self.assertEqual({'': 501, '0': 466, '1': 34}, out['toTheOpenOne'])
        self.assertEqual({'': 69, '0': 34, '1': 34}, out['all'])
        self.assertEqual([['a'], []], out['bands'])

    def test_too_narrow_a_brick_shows_its_title_written_vertically_and_stops_following_its_content(self):
        """REDUCE TO A BAND IN WIDTH (B17, step 2, 2026-12-20 — made possible by the 48-column grid ;
        Fabien : « a UI brick too narrow closes and only its tab remains », like Ableton's plugin
        pane). The SAME minimum as the height (`MIN_SIZE`, 69 px) : a brick has a minimal size
        whatever the direction. In a composed brick each brick is judged on its share of the width
        (`narrowsOf`) — parts one under the other share the whole width. A narrowed brick
        stops following its content (its body is hidden : following it would crush it to its bar's
        height) and follows it again once widened. Narrow wins over the height band. Measured
        before : the narrowest declared brick is 139 px wide (`legacy`, 1 500 px) — none switches."""
        engine = self._v8()
        out = self._call(engine, '''(function () {
            var L = window.WamaLayout;
            return [L.narrows(40), L.narrows(68), L.narrows(69), L.narrows(139), L.narrows(0)];
        })()''')
        self.assertEqual([True, True, False, False, False], out)
        layout = _js(LAYOUT_JS)
        self.assertEqual([['b'], ['a', 'b'], []], self._call(engine, '''(function () {
            var L = window.WamaLayout;
            return [L.narrowsOf({columns: [{brick: 'a', size: 3}, {brick: 'b', size: 1}]}, 200),
                    L.narrowsOf({rows: [{brick: 'a'}, {brick: 'b'}]}, 60),
                    L.narrowsOf({rows: [{brick: 'a'}, {brick: 'b'}]}, 200)];
        })()'''))
        for shown in ("contentsOf(key).forEach(function (one) {",
                      # a tab group narrows whole (2026-12-21), each tab by its own tree
                      "(tree ? Layout.narrowsOf(tree, width) : Layout.narrows(width) ? [one] : [])",
                      ".forEach(function (id) { narrow[id] = true; });",
                      "frames[id].section.classList.toggle('is-narrow', !!narrow[id]);",
                      ".forEach(function (id) { if (!narrow[id]) reduced[id] = true; });",
                      "reopened.forEach(refit);",
                      "if (rec.section.classList.contains('is-narrow')) return false;",
                      "narrow: frames[s.id].section.classList.contains('is-narrow'),"):
            self.assertIn(shown, layout)
        css = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'css' / 'wama-surface.css').read_text(encoding='utf-8')
        self.assertIn('.wama-brick-section.is-narrow > .wama-brick-body { display: none; }', css)
        self.assertIn('flex: 1 1 auto; writing-mode: vertical-rl;', css)
        # Its title tools go, but the CROSS, to close the tab (Fabien, 2026-12-20).
        self.assertIn('.wama-brick-section.is-narrow .wama-brick-layout-tools > :not(.wama-brick-remove) { display: none; }', css)
        self.assertIn(".classList.add('wama-brick-remove');", layout)
        self.assertIn('.wama-surface-page.is-frozen .wama-brick-section.is-reduced > .wama-brick-head:not(.has-tools)', css)

    def test_a_joined_neighbour_follows_the_border_one_drags_and_a_gap_keeps_it_still(self):
        """The MAGNETISM (Fabien, 2026-12-19) : two bricks side by side share their border — the
        neighbour follows the edge one drags, its opposite edge staying put ; a gap between them
        leaves the neighbour still. The neighbour keeps at least one column and a FIXED one is never
        resized : the dragged edge stops where it allows. `edges` bounds the followed borders."""
        engine = self._v8()
        out = self._call(engine, '''(function () {
            var L = window.WamaLayout;
            var at = {a: {x: 0, y: 0, w: 6, h: 4}, b: {x: 6, y: 0, w: 6, h: 4}, c: {x: 0, y: 4, w: 4, h: 3},
                      e: {x: 0, y: 8, w: 4, h: 2}, f: {x: 6, y: 8, w: 4, h: 2}};
            var to = function (p, d) { return Object.assign({}, p, d); };
            return {
                grow: L.joints(at, 'a', at.a, to(at.a, {w: 8})),
                shrink: L.joints(at, 'a', at.a, to(at.a, {w: 4})),
                stop: L.joints(at, 'a', at.a, to(at.a, {w: 12})),
                gap: L.joints(at, 'e', at.e, to(at.e, {w: 5})),
                fixedGrow: L.joints(at, 'a', at.a, to(at.a, {w: 8}), {fixed: function (id) { return id === 'b'; }}),
                fixedShrink: L.joints(at, 'a', at.a, to(at.a, {w: 4}), {fixed: function (id) { return id === 'b'; }}),
                west: L.joints(at, 'b', at.b, to(at.b, {x: 5, w: 7})),
                southBounded: L.joints(at, 'a', at.a, to(at.a, {h: 5}), {edges: ['e', 'w']}),
                south: L.joints(at, 'a', at.a, to(at.a, {h: 5})),
                joined: [L.joinedBy(at.a, at.b, 'e'), L.joinedBy(at.a, at.c, 's'), L.joinedBy(at.e, at.f, 'e'),
                         L.joinedBy(at.b, at.a, 'w'), L.joinedBy(at.b, at.c, 's')],
            };
        })()''')
        self.assertEqual({'place': {'x': 0, 'y': 0, 'w': 8, 'h': 4}, 'moves': {'b': {'x': 8, 'y': 0, 'w': 4, 'h': 4}}},
                         out['grow'])
        self.assertEqual({'b': {'x': 4, 'y': 0, 'w': 8, 'h': 4}}, out['shrink']['moves'])
        self.assertEqual({'place': {'x': 0, 'y': 0, 'w': 11, 'h': 4}, 'moves': {'b': {'x': 11, 'y': 0, 'w': 1, 'h': 4}}},
                         out['stop'], 'the neighbour keeps one column ; the dragged edge stops there')
        self.assertEqual({}, out['gap']['moves'], 'a gap : only the dragged edge moves')
        self.assertEqual({'place': {'x': 0, 'y': 0, 'w': 6, 'h': 4}, 'moves': {}}, out['fixedGrow'])
        self.assertEqual({'place': {'x': 0, 'y': 0, 'w': 4, 'h': 4}, 'moves': {}}, out['fixedShrink'],
                         'one may move away from a fixed brick : the gap stays')
        self.assertEqual({'a': {'x': 0, 'y': 0, 'w': 5, 'h': 4}}, out['west']['moves'], 'the near edge too')
        self.assertEqual({}, out['southBounded']['moves'])
        self.assertEqual({'c': {'x': 0, 'y': 5, 'w': 4, 'h': 2}}, out['south']['moves'])
        self.assertEqual([True, True, False, True, False], out['joined'])
        # The grid engine APPLIES the rule during the resize — on the places taken at its start, in
        # the width only, a brick the interface does not let move being fixed — and owns none of it. On
        # every grid of the page (2026-12-24 : the panel lying down is one), a column having no width.
        layout = _js('common/js/wama-brick-layout.js')
        self.assertIn("return alone ? { place: place, moves: {} } : Layout.joints(start, id, start[id], place, {", layout)
        self.assertIn("edges: ['e', 'w'], fixed: function (other) { return !lets(other, 'move') || !lets(other, 'resize'); } });",
                      layout)
        self.assertIn("zones.forEach(function (g) {\n            onGesture(g, 'resizestart', function () {\n"
                      "                jointStart = isColumn(g) ? null : placesNow(g);", layout)
        # By CHOICE (Fabien, 2026-12-19) : the key the interface names, held during the gesture,
        # unsticks the border — only the dragged edge moves, a neighbour that followed goes back.
        self.assertEqual('shiftKey', self._call(engine, 'window.WamaLayout.DETACH_KEY'))
        self.assertIn('var out = pulledTo(jointStart, n.id, placeOfNode(n), Layout.detaching(e));', layout)
        # The held key is followed ONCE by the interface, not by every engine created (revérification
        # du 2026-12-20) ; an event carrying it detaches by itself.
        self.assertEqual([True, False], self._call(
            engine, "[window.WamaLayout.detaching({shiftKey: true}), window.WamaLayout.detaching({})]"))
        self.assertNotIn("global.addEventListener('keydown'", layout)
        self.assertIn('if (!out.moves[id]) out.moves[id] = { x: jointStart[id].x, w: jointStart[id].w };', layout)
        # gridstack keeps ONE handler per gesture event (`_gsEventHandler[name] = callback`) : a
        # second `on` silently replaced the first — the magnetism had taken the grid's end-of-resize
        # `emit('resize')` away. Every gesture goes through the list that calls them all.
        import re
        direct = re.findall(r"\b\w+\.on\('(?:resize\w*|drag\w*)'", layout)
        self.assertEqual([], direct, 'only the list registers a gesture')
        self.assertIn("g.on(name, function (e, el) { list.forEach(function (f) { f(e, el); }); });", layout)
        # INSERTING on a joined border (marche 2, 2026-12-20 : « lâcher sur une frontière jointe insère
        # entre les deux ») — gridstack only pushes down. The joined vertical borders, then the brick
        # between : its own width, at most a THIRD of theirs, each giving its share, keeping one
        # column ; a fixed neighbour, or no room, and nothing is inserted.
        out = self._call(engine, '''(function () {
            var L = window.WamaLayout;
            var at = {q: {x: 0, y: 0, w: 24, h: 12}, e: {x: 24, y: 0, w: 24, h: 3}, t: {x: 0, y: 12, w: 48, h: 1},
                      g: {x: 0, y: 13, w: 10, h: 2}, h: {x: 12, y: 13, w: 10, h: 2}};
            var seams = L.seams(at, 't'), s = seams[0];
            return {
                seams: seams,
                wide: L.insertAt(at, s, {w: 48}),
                own: L.insertAt(at, s, {w: 6}),
                uneven: L.insertAt({a: {x: 0, y: 0, w: 36, h: 4}, b: {x: 36, y: 0, w: 12, h: 4}},
                                   {left: 'a', right: 'b', x: 36, y: 0, h: 4}, {w: 48}),
                tight: L.insertAt({a: {x: 0, y: 0, w: 1, h: 2}, b: {x: 1, y: 0, w: 1, h: 2}},
                                  {left: 'a', right: 'b', x: 1, y: 0, h: 2}, {w: 4}),
                fixed: L.insertAt(at, s, {w: 6}, {fixed: function (id) { return id === 'e'; }}),
                skipped: L.seams(at, 'e'),
            };
        })()''')
        self.assertEqual([{'left': 'q', 'right': 'e', 'x': 24, 'y': 0, 'h': 3}],
                         [seam for seam in out['seams'] if 'h' in seam],
                         'one joined border : the gap between g and h is none')
        self.assertEqual({'place': {'x': 16, 'y': 0, 'w': 16, 'h': 3},
                          'moves': {'q': {'x': 0, 'y': 0, 'w': 16, 'h': 12}, 'e': {'x': 32, 'y': 0, 'w': 16, 'h': 3}}},
                         out['wide'], 'a full-width brick takes a third, each neighbour gives half of it')
        self.assertEqual({'x': 21, 'y': 0, 'w': 6, 'h': 3}, out['own']['place'], 'its own width when it fits')
        self.assertEqual({'a': {'x': 0, 'y': 0, 'w': 24, 'h': 4}, 'b': {'x': 40, 'y': 0, 'w': 8, 'h': 4}},
                         out['uneven']['moves'], 'each gives in proportion to its width')
        self.assertIsNone(out['tight'], 'no room : each keeps one column')
        self.assertIsNone(out['fixed'], 'a fixed neighbour gives nothing')
        self.assertEqual([], [seam for seam in out['skipped'] if 'h' in seam],
                         'the dragged brick has no border of its own')
        # One UNDER the other too (2026-12-23) : in the panel as in the centre, going before or after a
        # brick is aimed BETWEEN two — nobody gives anything, what is lower goes down. Every brick is put
        # back where it was at the start (the engine moved some during the hover).
        out = self._call(engine, '''(function () {
            var L = window.WamaLayout;
            var at = {a: {x: 0, y: 0, w: 1, h: 4}, b: {x: 0, y: 4, w: 1, h: 6}, c: {x: 0, y: 12, w: 1, h: 2}};
            var seams = L.seams(at, 'c'), put = [];
            var find = function (l, r) { return seams.filter(function (s) { return s.left === l && s.right === r; })[0]; };
            L.putAll({b: {x: 0, y: 7}, c: {x: 0, y: 0}}, function (id, p) { put.push([id, p.y]); });
            return {seams: seams, put: put,
                    between: L.insertAt(at, find('a', 'b'), {w: 1, h: 3}, {skip: 'c'}),
                    first: L.insertAt(at, find('', 'a'), {w: 1, h: 2}, {skip: 'c'}).place,
                    sides: L.seams({q: {x: 0, y: 0, w: 24, h: 4}, t: {x: 12, y: 4, w: 36, h: 2}}, '')};
        })()''')
        self.assertEqual([{'left': 'a', 'right': 'b', 'x': 0, 'y': 4, 'w': 1},
                          {'left': '', 'right': 'a', 'x': 0, 'y': 0, 'w': 1}], out['seams'],
                         'the top, and the joint ; the gap above c is none, and c is the dragged one')
        self.assertEqual({'place': {'x': 0, 'y': 4, 'w': 1, 'h': 3},
                          'moves': {'a': {'x': 0, 'y': 0}, 'b': {'x': 0, 'y': 7}}}, out['between'])
        self.assertEqual({'x': 0, 'y': 0, 'w': 1, 'h': 2}, out['first'])
        self.assertIn({'left': 'q', 'right': 't', 'x': 12, 'y': 4, 'w': 12}, out['sides'], 'the columns they share')
        self.assertIn({'left': 't', 'right': '', 'x': 12, 'y': 6, 'w': 36}, out['sides'], 'the end of a column')
        self.assertEqual([['b', 10007], ['c', 10000], ['b', 7], ['c', 0]], out['put'],
                         'all of them far away first : none pushes one already placed')
        # The drop target is the interface's (taken at the START of the gesture, the engine moving
        # bricks while one hovers) ; the engine gives the borders in pixels and applies the plan.
        common = _js('common/js/wama-layout.js')
        self.assertIn("dropping.seams = (host.seams && host.seams(key, dropping.size)) || [];", common)
        self.assertIn("else if (t.kind === 'seam') host.insert(d.key, t.plan);", common)
        self.assertIn("var plan = Layout.insertAt(places, seam, { w: width, h: own && own.h }, { fixed: fixed, skip: skip });", layout)
        self.assertIn("seams: seamTargets, insert: insertAt,", layout)
        # In every ZONE of the page, the panel included (Fabien, 2026-12-23) — a page without a centre
        # grid has its panel alone, whose palette once threw on a null `grid` (`check_panel_layout`).
        self.assertIn("if (!onFullGrid()) return [];", layout)
        self.assertIn("zones.filter(inSight).forEach(function (g) {\n                var places = {}, zone = zoneName(g);", layout)
        self.assertIn("reaches: inPanel,", layout)
        self.assertIn("onGesture(g, 'resizestop', function () { emit('resize'); });", layout)

    def test_every_brick_has_a_known_height_kind_and_every_slot_carries_it(self):
        """The nature is DECLARED once, on the registry (`UIBrick.height`), and carried by every slot
        a page receives — a surface's (`BrickSlot`) and the panel's or the centre's (`PanelSlot`) —
        so no engine and no page says it a second time ; the registry refuses an unknown one. What
        follows its content in an app's centre (`PanelSlot.fit`) is read from that nature too."""
        from dataclasses import replace

        from wama.common.surfaces import (BRICK_HEIGHTS, BRICKS, SURFACES, brick_height, load_all,
                                          register_brick)
        from wama.common.utils.volet import CENTRE_BRICKS, PANEL_SLOTS, centre_kinds, centre_slots
        load_all()
        self.assertEqual({'content', 'fill', 'scroll'}, {b.height for b in BRICKS.values()},
                         'the three natures are in use')
        for brick in BRICKS.values():
            self.assertIn(brick.height, BRICK_HEIGHTS, brick.key)
            self.assertEqual(brick.height, brick.to_dict()['height'], brick.key)
        with self.assertRaises(ValueError):
            register_brick(replace(next(iter(BRICKS.values())), key='probe_height', height='tall'))
        self.assertNotIn('probe_height', BRICKS)
        self.assertEqual('content', brick_height(''), 'a slot no brick holds follows its content')
        for found in SURFACES.values():
            for slot in found.slots:
                self.assertEqual(BRICKS[slot.brick].height, slot.to_dict()['height'], slot.id)
        # A page declares which bricks its centre contains (2026-12-30) : read on one that would hold them all.
        from unittest import mock
        with mock.patch('wama.common.utils.volet.centre_kinds', return_value=tuple(k for k, _h in CENTRE_BRICKS)):
            centre = centre_slots('')
        self.assertEqual([k for k, _h in CENTRE_BRICKS], [slot.kind for slot in centre])
        self.assertEqual((), centre_kinds(''))
        # The grid of a catalogue follows its content, like the entry card : the PAGE scrolls (a grid that
        # scrolls inside it would be the queue's nature, a scroll in a scroll).
        self.assertEqual(['queue'], [slot.kind for slot in centre if not slot.fit])
        for slot in (*PANEL_SLOTS, *centre):
            self.assertEqual(brick_height(slot.brick or slot.kind), slot.to_dict()['height'], slot.id)
            if slot.kind:
                self.assertEqual(brick_height(slot.kind) == 'content', slot.fit, slot.id)

    def test_a_brick_that_does_not_allow_a_gesture_keeps_it_out_of_the_kept_layout(self):
        """The same two settings, held by the layout an account keeps (`clean_layout`) : a brick
        that cannot be moved keeps the place the page gives it, enters no composition and is pinned to no
        edge ; one that cannot be removed stays on the page. Every brick allows both by default."""
        from dataclasses import replace
        from unittest import mock

        from wama.common.surfaces import (ADDED_PREFIX, BRICKS, ROW_HEIGHT, SURFACES, _clean_added, clean_layout,
                                          load_all)
        load_all()
        # Any surface of the registry with two grid places holding different bricks : no app named.
        page, held, free = next((p, a, b) for p in SURFACES.values()
                                for a, b in [([s for s in p.slots if s.zone == 'grid'] + [None, None])[:2]]
                                if a and b and a.brick != b.brick)
        place = lambda s: {'x': s.x, 'y': s.y, 'w': s.w, 'h': s.h, 'zone': s.zone}
        arranged = {'slots': {held.id: place(held), free.id: place(free)}, 'columns': 48,
                    'row_height': ROW_HEIGHT, 'removed': [held.id],
                    'nests': {free.id: {'rows': [{'brick': free.id}, {'brick': held.id}]}}}
        pinned = {'docked': {'bottom': [[held.id]]}}
        # Counter-proof : by default, everything is kept.
        self.assertEqual(['held', 'free'], ['held' if i == held.id else 'free'
                                            for i in clean_layout(page, arranged)['slots']])
        self.assertEqual([held.id], clean_layout(page, arranged)['removed'])
        self.assertEqual(2, len(clean_layout(page, arranged)['nests'][free.id]['rows']))
        self.assertEqual({'bottom': [[held.id]]}, clean_layout(page, pinned)['docked'])
        self.assertNotIn('movable', held.to_dict())
        fixed = replace(BRICKS[held.brick], removable=False, movable=False)
        with mock.patch.dict(BRICKS, {held.brick: fixed}):
            kept = clean_layout(page, arranged)
            self.assertEqual(place(held), {'zone': 'grid', **kept['slots'][held.id]}, 'where the page puts it')
            self.assertEqual([], kept['removed'])
            self.assertEqual(_home(), kept['nests'], 'a composition of one is no composition')
            self.assertEqual({}, clean_layout(page, pinned)['docked'])
            # It stays put and keeps the SIZE an account gave it (2026-12-24 : two settings).
            taller = {**arranged, 'slots': {held.id: {**place(held), 'x': 0, 'y': 90, 'h': held.h + 3, 'sized': True}}}
            self.assertEqual({**place(held), 'h': held.h + 3, 'sized': True},
                             {'zone': 'grid', **clean_layout(page, taller)['slots'][held.id]})
            row = held.to_dict()
            self.assertEqual((False, False), (row['removable'], row['movable']))
            self.assertEqual((False, False), (fixed.to_dict()['removable'], fixed.to_dict()['movable']))
            # An ADDED brick that cannot be removed stays added, even when the layout says removed.
            fits = type('Page', (), {'fit': staticmethod(lambda key: (None, ''))})()
            gone = [f'{ADDED_PREFIX}{held.brick}', f'{ADDED_PREFIX}{free.brick}']
            self.assertEqual([held.brick], _clean_added([held.brick, free.brick], gone, fits))
        fits = type('Page', (), {'fit': staticmethod(lambda key: (None, ''))})()
        self.assertEqual([], _clean_added([held.brick], [f'{ADDED_PREFIX}{held.brick}'], fits),
                         'counter-proof : by default an added brick that is removed goes')
        # One that cannot be RESIZED goes where an account puts it, at the page's size ; one without a pin
        # is pinned to no edge.
        with mock.patch.dict(BRICKS, {held.brick: replace(BRICKS[held.brick], resizable=False, dockable=False)}):
            kept = clean_layout(page, {'columns': 48, 'row_height': ROW_HEIGHT, 'slots': {held.id: {**place(held), 'y': 90, 'h': held.h + 3, 'sized': True}}})
            self.assertEqual({**place(held), 'y': 90}, {'zone': 'grid', **kept['slots'][held.id]})
            self.assertEqual({}, clean_layout(page, pinned)['docked'])
            self.assertEqual((False, False), (held.to_dict()['resizable'], held.to_dict()['dockable']))
        # The slots of an app page carry them the same way (`volet.PanelSlot`).
        from wama.common.utils.volet import PANEL_SLOTS
        preview = next(s for s in PANEL_SLOTS if s.brick)
        with mock.patch.dict(BRICKS, {preview.brick: replace(BRICKS[preview.brick], movable=False)}):
            self.assertEqual(False, preview.to_dict()['movable'])
            self.assertNotIn('removable', preview.to_dict())
        self.assertNotIn('movable', preview.to_dict())

    def test_the_two_side_panels_carry_their_bricks_under_the_same_rules(self):
        """Each side panel is a mother brick with a zone of its own (2026-12-24, `WAMA_VOLETS §3-ter`, step
        4.4 ; Fabien : « toujours les mêmes gestes universels et uniformes »). The proof is a MIRROR : the
        page whose bricks are in one panel, and the one whose same bricks are in the other, give the same
        layout after every gesture, the two names exchanged — column or band, and between the two."""
        from wama.common.surfaces import SIDE_ZONES, clean_layout, panel_columns
        from wama.common.utils.layout_engine import play
        from wama.common.utils.volet import PanelSlot, _PanelDeclaration, layout_changes
        one, other = SIDE_ZONES
        swap = {one: other, other: one, SIDE_ZONES[one]: SIDE_ZONES[other], SIDE_ZONES[other]: SIDE_ZONES[one]}

        def mirror(value):
            if isinstance(value, dict):
                return {swap.get(k, k): mirror(v) for k, v in value.items()}
            if isinstance(value, list):
                return [mirror(v) for v in value]
            return swap.get(value, value) if isinstance(value, str) else value

        def page(zone):
            facing = other if zone == one else one
            return _PanelDeclaration((
                *(PanelSlot(i, i, y, 8, zone=zone, brick='settings_panel') for i, y in (('a', 0), ('b', 8), ('c', 16))),
                PanelSlot('far', 'far', 0, 8, zone=facing, brick='settings_panel'),
                *(PanelSlot(i, '', y, 8, w=48, zone='grid', kind='queue') for i, y in (('q', 0), ('r', 8)))))
        gestures = [('', None, {}), ('move', 'a', {'target': 'c', 'side': 'bottom'}), ('move', 'a', {'zone': 'centre'}),
                    ('move', 'q', {'zone': one}), ('move', 'a', {'target': 'far'}), ('move', 'far', {'zone': one}),
                    ('nest', 'a', {'target': 'b', 'side': 'right'}), ('superpose', 'a', {'target': 'far'}),
                    ('insert', 'q', {'target': ['a', 'b']}), ('resize', 'b', {'rows': 20, 'width': .25}),
                    ('pin', 'a', {'side': 'bottom'}), ('pin', SIDE_ZONES[one], {'side': 'top'}),
                    ('pin', SIDE_ZONES[one], {'side': 'bottom'})]       # (no edge named `left` here : a zone is)
        for lying in ({}, {SIDE_ZONES[one]: {'edge': 'bottom'}}):
            mine, theirs = page(one), page(other)
            layout = clean_layout(mine, {'slots': None, 'side_panels': lying})
            for gesture, brick, how in gestures:
                how = {'rows': 0, 'width': 0, **how}
                here = play([s.to_dict() for s in mine.slots], layout, gesture, brick, how)
                there = play([s.to_dict() for s in theirs.slots], mirror(layout), gesture, mirror(brick), mirror(how))
                self.assertEqual(mirror(here), there, (lying, gesture, brick))
                already = gesture == 'pin' and lying == {brick: {'edge': how['side']}}
                self.assertEqual(not already, here['done'], (lying, gesture, brick))
                # What it gives is a layout the server keeps, and says : each panel by its own words.
                kept = clean_layout(theirs, there['layout'])
                self.assertEqual(there['layout']['slots'], kept['slots'], (lying, gesture))
                if gesture == 'move' and how.get('zone') == one:
                    said = {e['key']: e['names'] for e in layout_changes(theirs, kept)}
                    self.assertEqual(1, len(said[{'panel': 'to_panel', 'left': 'to_left'}[other]]))
        self.assertEqual([1, 48], [panel_columns({SIDE_ZONES[one]: {'edge': 'top'}}, zone) for zone in (other, one)])

    #: What the dockview MOCK-UP does not offer yet of the contract — a list that can only SHRINK
    #: (its gestures and its kept format come with the dockview phase, `WAMA_VOLETS §3-ter`).
    DOCK_GAPS = ['kept', 'places', 'move', 'nest', 'unnest', 'pin', 'remove', 'openWindow', 'closeWindow',
                 'superpose', 'showTab', 'leaveTab', 'resize', 'resizePart', 'insert', 'shift', 'reorderTab',
                 'collapse', 'expand', 'rename', 'setOpacity', 'orderSections']

    #: The gestures of the contract that ask no permission of the brick, each with its reason — every
    #: other gesture has its line in `WamaLayout.GATES`.
    UNGATED = {'putBack': 'gives a removed brick back', 'add': 'the page decides what it can carry',
               'dragIn': 'the palette : adds or puts back', 'closeWindow': 'the panel comes home',
               'showTab': 'a reading, frozen included',
               'collapse': 'a reading, frozen included where the page declares it',
               'expand': 'a reading, frozen included where the page declares it',
               'setOpacity': 'a look, not a place : no brick refuses it',
               'orderSections': 'inside the brick : it says itself that it is made of sections'}

    def test_every_engine_offers_the_whole_contract_or_says_what_it_lacks(self):
        """The interface declares the CONTRACT of an engine (`WamaLayout.CONTRACT`) : read, keep,
        freeze, the palette and the GESTURES by name (move, nest, unnest, pin, remove…) — so a
        guard or the assistant plays a gesture without touching a library. The engine in service
        offers all of it ; the mock-up's gaps are listed, exactly."""
        import re
        contract = self._call(self._v8(), 'window.WamaLayout.CONTRACT')
        self.assertIn('move', contract)
        # The interface is COMPLETE (Fabien, 2026-12-22) : a name of the contract is a gated gesture,
        # an ungated one that says why, or a reading / the state of the layout.
        gates = self._call(self._v8(), 'Object.keys(window.WamaLayout.GATES)')
        self.assertEqual({'build', 'describe', 'kept', 'places', 'frozen', 'setFrozen', 'reset', 'saved',
                          'setShown', 'bricks', 'elementOf'}, set(contract) - set(gates) - set(self.UNGATED))
        self.assertEqual(set(), (set(gates) | set(self.UNGATED)) - set(contract))
        grid, dock = _js(LAYOUT_JS), _js('common/js/wama-dock-layout.js')
        grid_api = grid[grid.index('var api = {'):grid.index('return Layout.adopt(api);')]
        dock_api = dock[dock.index('return Layout.adopt({'):]
        offered = lambda block: {name for name in contract if re.search(r'\b%s\s*:' % name, block)}
        self.assertEqual([], [name for name in contract if name not in offered(grid_api)])
        self.assertEqual(self.DOCK_GAPS, [name for name in contract if name not in offered(dock_api)])
        # The gestures are the engine's own functions — the ones its title tools and drags call.
        for gesture, inner in (('moveGesture', 'moveTo(key'),
                               ('resizeGesture', 'pulledTo(placesNow(g), key,'), ('resizeGesture', 'pins.resize(key, cells)'),
                               ('resizeGesture', "if (how.h === 'content') return releaseHeight(key);"),
                               ('resizePartGesture', 'nesting.resize(id, how || {})'),
                               ('insertGesture', 'insertAt(key, seam.plan)'),
                               ('openWindowGesture', 'windows.open(key)'), ('closeWindowGesture', 'windows.close(key)'),
                               ('pinGesture', 'pins.dock('), ('removeGesture', 'removeBrick(id)')):
            body = grid[grid.index('function %s(' % gesture):]
            self.assertIn(inner, body[:body.index('\n        }\n')], gesture)
        # Those that depend on no engine are the interface's (2026-12-23, `arranging`) : the page and
        # the engine without a screen (the assistant's) play the same ones, neither rewrites them.
        shared = ('nest', 'unnest', 'shift', 'superpose', 'showTab', 'leaveTab', 'reorderTab', 'collapse', 'expand', 'rename',
                  'setOpacity', 'orderSections')
        common, headless = _js('common/js/wama-layout.js'), _js('common/js/wama-layout-headless.js')
        body = common[common.index('function arranging(host) {'):common.index('function widthIn(')]
        for name in shared:
            self.assertIn('            %s: function (' % name, body)
            self.assertIn('%s: arranging.%s' % (name, name), grid_api)
            self.assertNotIn('api.%s = ' % name, headless)
        self.assertIn('var api = Layout.arranging(', headless)
        # What the assistant plays is named by the contract, and the engine says each of them.
        from wama.common.utils.layout_engine import GESTURES
        from wama.common.utils.volet import GESTURE_NEEDS
        self.assertEqual(set(), set(GESTURES) - set(contract))
        self.assertEqual(set(GESTURES), set(GESTURE_NEEDS))
        own = {name for name in GESTURES if 'api.%s = ' % name in headless}
        self.assertEqual(set(GESTURES), own | set(shared))
        # … and the ones it does not, each with its reason.
        self.assertEqual({'remove', 'add', 'putBack', 'dragIn',      # remove_page_brick, add_page_brick
                          'openWindow', 'closeWindow',               # a browser window
                          'resizePart'},                             # `resize` of a nested brick
                         (set(gates) | set(self.UNGATED)) - set(GESTURES))


class TextSectionsSplitTest(SimpleTestCase):
    """The text brick cuts a document at its headings WITHOUT losing a character : what it
    writes back is what was read, plus the user's corrections."""

    CASES = [
        '# Title\n\nIntro.\n\n## Part\nBody\n',
        'No heading at all.\nSecond line.',
        '',
        '# A\n```\n# not a heading, inside code\n```\n# B\n\n\n',
        'Preamble\n# First\ntext',
    ]

    def _split(self, engine, text):
        return json.loads(engine.eval('JSON.stringify(window.__brick.split(%s))' % json.dumps(text)))

    def test_the_sections_rebuild_the_text_exactly(self):
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        engine.eval('var window = {WamaSurface: {registerBrick: function (k, d) { window.__brick = d; }}};'
                    + _js('common/js/surfaces/brick-text-sections.js'))
        for text in self.CASES:
            with self.subTest(text=text):
                self.assertEqual(text, ''.join(self._split(engine, text)))
        self.assertEqual(['# A\n```\n# not a heading, inside code\n```\n', '# B\n\n\n'],
                         self._split(engine, self.CASES[3]),
                         'a « # » inside a code block does not start a section')
        self.assertEqual(['Preamble\n', '# First\ntext'], self._split(engine, self.CASES[4]))


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class TextSurfaceViewsTest(TestCase):
    """A surface whose edited field is a FILE edits its TEXT — the common rule of the Writer's
    fond. Held on the anonymizer, whose `detect` produces `detections_file` and whose `blur`
    depends on it : the same shape as the Writer's `write` → `layout`, without the sandbox."""

    def setUp(self):
        from wama.anonymizer.models import Media
        from wama.common.surfaces import SURFACES, BrickSlot, Surface, register_surface
        from wama.common.utils.media_paths import app_media_dir, get_app_media_path
        _remove_throwaway_media(self)
        self.user = get_user_model().objects.create_user('text_surface_owner', password='x')
        out = get_app_media_path('anonymizer', self.user.id, 'output')
        out.mkdir(parents=True, exist_ok=True)
        (out / 'draft.md').write_text('# Title\nFirst text.\n', encoding='utf-8')
        self.rel = f"{app_media_dir('anonymizer', self.user.id, 'output')}/draft.md"
        self.media = Media.objects.create(user=self.user, file_ext='.png', media_type='image',
                                          detections_file=self.rel)
        register_surface(Surface(
            app='anonymizer', key='text_probe', label='Probe', model='anonymizer.Media',
            slots=(BrickSlot('text', 'text_sections', 0, 0, 12, 10),),
            reads={}, edits='detections_file', reruns='blur'))
        self.addCleanup(SURFACES.pop, 'anonymizer.text_probe', None)
        self.base = f'/common/surface/anonymizer/text_probe/{self.media.pk}/'
        self.client.force_login(self.user)

    def _save(self, value, base=None):
        body = {'value': value}
        if base is not None:
            body['base'] = base
        return self.client.post(self.base + 'save/', json.dumps(body), content_type='application/json')

    def _file(self):
        return (Path(settings.MEDIA_ROOT) / self.rel).read_text(encoding='utf-8')

    def test_the_page_reads_the_text_of_the_file(self):
        data = self.client.get(self.base + 'data/').json()
        self.assertEqual('# Title\nFirst text.\n', data['value'])
        self.assertTrue(data['token'])

    def test_a_save_rewrites_the_file_in_place_and_stales_the_downstream_process(self):
        from wama.anonymizer.function_specs import PIPELINE
        from wama.common.models import ItemRevision
        from wama.common.services import process_runs
        process_runs.succeed(self.media, 'detect', output_ref=self.rel, process_key='anonymizer.detect',
                             settings_snapshot=PIPELINE.snapshot(PIPELINE.spec('detect'), self.media))
        process_runs.succeed(self.media, 'blur', process_key='anonymizer.blur',
                             settings_snapshot=PIPELINE.snapshot(PIPELINE.spec('blur'), self.media))
        token = self.client.get(self.base + 'data/').json()['token']
        res = self._save('# Title\r\nCorrected text.\n', base=token)
        self.assertEqual(200, res.status_code, res.content)
        self.assertEqual('# Title\nCorrected text.\n', self._file(), 'line endings normalised')
        self.media.refresh_from_db()
        self.assertEqual(self.rel, self.media.detections_file.name, 'same path : the process row still designates it')
        self.assertEqual(['blur'], res.json()['stale'], 'the new fingerprint stales the downstream process')
        # Un enregistrement est un GESTE de l'historique de la card, plus une révision (2026-12-13).
        self.assertFalse(ItemRevision.objects.filter(app='anonymizer', object_id=self.media.pk).exists())
        from wama.common.models import CardGesture
        self.assertEqual(['edit:detections_file'], list(CardGesture.objects.filter(
            app='anonymizer', object_id=str(self.media.pk)).values_list('target', flat=True)))

    def test_an_unchanged_text_writes_nothing(self):
        from wama.common.models import ItemRevision
        res = self._save('# Title\nFirst text.\n')
        self.assertEqual(200, res.status_code, res.content)
        self.assertFalse(ItemRevision.objects.filter(app='anonymizer', object_id=self.media.pk).exists())

    def test_a_stale_base_is_refused_and_the_file_is_untouched(self):
        res = self._save('Overwritten.\n', base='not-the-current-state')
        self.assertEqual(409, res.status_code)
        self.assertEqual('# Title\nFirst text.\n', self._file())

    def test_a_file_another_row_designates_is_never_rewritten(self):
        from wama.anonymizer.models import Media
        from wama.common.services import process_runs
        Media.objects.create(user=self.user, file_ext='.png', media_type='image', detections_file=self.rel)
        process_runs.succeed(self.media, 'detect', output_ref=self.rel, process_key='anonymizer.detect')
        res = self._save('# Title\nMine only.\n')
        self.assertEqual(200, res.status_code, res.content)
        self.assertEqual('# Title\nFirst text.\n', self._file(), 'the other holder keeps its file')
        self.media.refresh_from_db()
        new = self.media.detections_file.name
        self.assertNotEqual(self.rel, new)
        self.assertEqual('# Title\nMine only.\n', (Path(settings.MEDIA_ROOT) / new).read_text(encoding='utf-8'))
        self.assertEqual(new, process_runs.line(self.media, 'detect').output_ref,
                         'the process row follows : its output is not taken for lost')

    def test_an_empty_file_field_names_the_process_that_produces_it(self):
        type(self.media).objects.filter(pk=self.media.pk).update(detections_file='')
        self.assertEqual(409, self.client.get(self.base + 'data/').status_code)
        self.assertContains(self.client.get(self.base), 'Détection')

    def test_a_non_string_value_is_refused(self):
        self.assertEqual(400, self._save({'not': 'text'}).status_code)


class ScoreRulesTest(SimpleTestCase):
    """`wama-score.js` — what the score brick does without a DOM : which notes sound at a time
    (voice by voice), where a clicked note starts, how a dragged note is rewritten."""

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.engine = MiniRacer()
        self.engine.eval('var window = {};' + _js('common/js/wama-score.js'))

    def _call(self, expr):
        return json.loads(self.engine.eval('JSON.stringify(window.WamaScore.%s)' % expr))

    def _transpose(self, abc, note, step):
        start = abc.index(note)
        return self._call('transposeAt(%s, %d, %d, %d)' % (json.dumps(abc), start, start + len(note), step))

    #: A full score as `midi_score` writes it : a piano in two hands grouped by `%%score`, drums,
    #: a voice — two systems of blocks.
    FULL = ('X:1\nT:Song\nM:4/4\nL:1/16\nQ:1/4=96\n%%score {P0R P0L} D1 I2\n'
            'V:P0R clef=treble name="Piano" snm="Piano"\nV:P0L clef=bass name="Piano" snm="Piano"\n'
            'V:D1 clef=perc name="Batterie" snm="Batterie"\nV:I2 clef=treble name="Voix" snm="Voix"\n'
            'K:C\nV:P0R\nc4 e4 g4 c\'4|\nV:P0L\nC,8 G,,8|\nV:D1\nF4 F4 F4 F4|\nV:I2\ne8 d8|\n'
            'V:P0R\nd4 f4 a4 d\'4|\nV:P0L\nD,8 A,,8|\nV:D1\nF4 c4 F4 c4|\nV:I2\nc16|\n')

    def test_a_full_score_lists_one_track_per_instrument(self):
        """2026-11-07, Fabien : « récupérer la partition d'une seule piste, la batterie par exemple ».
        A track is an instrument : the two hands of the piano make ONE, named as declared."""
        self.assertEqual([['P0R P0L', 'Piano'], ['D1', 'Batterie'], ['I2', 'Voix']],
                         [[t['key'], t['label']] for t in self._call('tracksOf(%s)' % json.dumps(self.FULL))])
        self.assertEqual(1, len(self._call('tracksOf(%s)' % json.dumps(
            'X:1\nM:4/4\nV: Vocal clef=treble name="Vocal Melody"\nK:C\n% verse\nV: Vocal\nG4c4|\n'))),
            'a reduced score has one track : nothing to choose')

    def test_one_track_alone_is_a_playable_score_of_its_own(self):
        drums = self._call('trackOnly(%s, ["D1"])' % json.dumps(self.FULL))
        self.assertIn('%%score D1', drums)
        self.assertIn('V:D1 clef=perc name="Batterie"', drums)
        self.assertNotIn('Piano', drums)
        self.assertNotIn('V:I2', drums)
        self.assertEqual(['F4 F4 F4 F4|', 'F4 c4 F4 c4|'],
                         [line for line in drums.split('\n') if line.startswith('F4')],
                         'both systems of the drums, in order')
        piano = self._call('trackOnly(%s, ["P0R", "P0L"])' % json.dumps(self.FULL))
        self.assertIn('%%score {P0R P0L}', piano, 'the two hands stay one grand staff')

    def test_a_gesture_on_one_track_lands_in_the_whole_score_and_nothing_else_moves(self):
        drums = self._call('trackOnly(%s, ["D1"])' % json.dumps(self.FULL))
        edited = drums.replace('F4 c4 F4 c4|', 'F4 c4 F4 c2c2|')
        merged = self._call('mergeTrack(%s, ["D1"], %s)' % (json.dumps(self.FULL), json.dumps(edited)))
        self.assertEqual(self.FULL.replace('F4 c4 F4 c4|', 'F4 c4 F4 c2c2|'), merged)
        unchanged = self._call('mergeTrack(%s, ["D1"], %s)' % (json.dumps(self.FULL), json.dumps(drums)))
        self.assertEqual(self.FULL, unchanged, 'counter-proof : no gesture, the score is identical')

    def _lyrics(self, abc, words, duration=0):
        return self._call('withLyrics(%s, %s)' % (json.dumps(abc), json.dumps(
            {'words': [{'word': w, 'start': s, 'end': s + 0.2} for w, s in words],
             'duration': duration})))

    def test_the_heard_words_go_under_the_notes_of_the_singing_voice(self):
        """2026-11-08, Fabien : « afficher les paroles sur la partition réduite, la partition
        complète et la piste de chant ». At Q:1/4=60 and L:1/16, each quarter note (`c4`) lasts
        1 s : a word starting at 2.1 s goes to the THIRD note ; the drums and the piano get none."""
        got = self._lyrics(self.FULL, [('la', 0.05), ('mer', 1.0), ('revient', 2.1)])
        lines = got['abc'].split('\n')
        sung = lines.index('V:I2')
        # The voice : e8 d8 | then c16 | — two halves, then a whole bar, at 96 BPM (Q:1/4=96).
        self.assertTrue(lines[sung + 2].startswith('w: '), lines[sung:sung + 3])
        self.assertNotIn('w:', '\n'.join(lines[lines.index('V:D1'):lines.index('V:D1') + 3]))
        self.assertEqual(sum(1 for line in lines if line.startswith('w:')), len(got['inserts']))

    def test_a_reduced_score_places_each_word_under_the_note_it_starts_on(self):
        reduced = 'X:1\nM:4/4\nL:1/16\nQ:1/4=60\nV: Vocal clef=treble name="Vocal"\nK:C\nV: Vocal\nc4 d4 e4 f4|\n'
        got = self._lyrics(reduced, [('la', 0.05), ('mer', 1.0), ('re-vient', 2.1)])
        self.assertIn('w: la mer re\\-vient *\n', got['abc'])

    def test_positions_of_the_engraved_text_come_back_to_the_edited_text(self):
        """The edited text carries no lyrics : a click on a note of the engraved text (with its
        `w:` lines) lands on the same note of the edited one, and back."""
        got = self._lyrics(self.FULL, [('la', 0.05), ('mer', 1.0)])
        shown, source = got['abc'], self.FULL
        for note in ('d4 f4 a4', 'c16|', 'F4 c4 F4 c4|'):
            at_source, at_shown = source.index(note), shown.index(note)
            self.assertEqual(at_source, self._call('sourceAt(%s, %d)' % (json.dumps(got['inserts']), at_shown)))
            self.assertEqual(at_shown, self._call('shownAt(%s, %d)' % (json.dumps(got['inserts']), at_source)))
        inside = shown.index('w: ')
        self.assertEqual(-1, self._call('sourceAt(%s, %d)' % (json.dumps(got['inserts']), inside + 2)),
                         'a position inside a lyrics line is no note')

    def test_without_a_singing_voice_or_words_nothing_changes(self):
        drums = self._call('trackOnly(%s, ["D1"])' % json.dumps(self.FULL))
        self.assertEqual({'abc': drums, 'inserts': []}, self._lyrics(drums, [('la', 0.0)]))
        self.assertEqual({'abc': self.FULL, 'inserts': []}, self._lyrics(self.FULL, []))

    def test_a_dragged_note_moves_by_degrees_and_follows_the_key(self):
        abc = 'K:C\nC2 ^F/2 "Am"[CEG]2 c\' B,|'
        self.assertEqual('K:C\nD2 ^F/2 "Am"[CEG]2 c\' B,|', self._transpose(abc, 'C2', -1), 'up one degree')
        self.assertEqual('K:C\nB,2 ^F/2 "Am"[CEG]2 c\' B,|', self._transpose(abc, 'C2', 1), 'down across the octave')
        self.assertEqual('K:C\nC2 G/2 "Am"[CEG]2 c\' B,|', self._transpose(abc, '^F/2', -1),
                         'the written accidental is dropped : the moved note follows the key')
        self.assertEqual('K:C\nC2 ^F/2 "Am"[A,CE]2 c\' B,|', self._transpose(abc, '"Am"[CEG]2', 2),
                         'a chord moves as a block, its chord symbol does not')
        self.assertEqual("K:C\nC2 ^F/2 \"Am\"[CEG]2 d' B,|", self._transpose(abc, "c'", -1))
        self.assertEqual('K:C\nC2 ^F/2 "Am"[CEG]2 c\' A,|', self._transpose(abc, 'B,', 1))
        self.assertEqual(abc, self._transpose(abc, 'C2', 0), 'no step, no change')

    def _retime(self, abc, note, op, occurrence=0):
        at = abc.index(note)
        for _ in range(occurrence):
            at = abc.index(note, at + 1)
        return self._call('retime(%s, %d, %s)' % (json.dumps(abc), at, json.dumps(op)))

    def test_a_note_moves_in_time_and_its_neighbours_keep_the_bar_whole(self):
        """2026-10-22, Fabien : ← → shift the note by one step, the neighbour it overlaps gets
        shorter, the previous note fills the gap ; + − change its length, never the bar's."""
        bar = 'K:C\nA4 B4 c4 d4|e16|'
        right = self._retime(bar, 'B4', 'right')
        self.assertEqual('K:C\nA5 B4 c3 d4|e16|', right['abc'], 'the previous note fills the gap')
        self.assertEqual('B4', right['abc'][right['start']:right['end']], 'the moved note stays selected')
        self.assertEqual('K:C\nA3 B4z c4 d4|e16|', self._retime(bar, 'B4', 'left')['abc'],
                         'moving back leaves a rest behind')
        self.assertEqual('K:C\nA4 B5 c3 d4|e16|', self._retime(bar, 'B4', 'longer')['abc'])
        self.assertEqual('K:C\nA4 B3z c4 d4|e16|', self._retime(bar, 'B4', 'shorter')['abc'])
        self.assertEqual('K:C\nzA4 B3 c4 d4|e16|', self._retime(bar, 'A4', 'right')['abc'],
                         'at the start of the bar, a rest opens it')
        self.assertEqual('K:C\nA4 B4 c5 d3|e16|', self._retime(bar, 'd4', 'right')['abc'],
                         'the last note moves on : the end of the bar does not')

    def test_a_rest_gives_way_a_note_never_vanishes(self):
        self.assertEqual('K:C\nA4 B4z c6|', self._retime('K:C\nA4 z B4 c6|', 'B4', 'left')['abc'],
                         'a rest of one step is absorbed, the gap after becomes a rest')
        self.assertIn('error', self._retime('K:C\nA4 B4 c d7|', 'B4', 'longer'), 'the next note would vanish')
        self.assertIn('error', self._retime('K:C\nA4 B4 c4 d4|', 'A4', 'left'), 'the start of the bar')
        self.assertIn('error', self._retime('K:C\nA4 B c4 d7|', 'B', 'shorter'), 'already the shortest')
        self.assertIn('error', self._retime('K:C\nA4 z c4 d7|', 'z', 'right'), 'a rest is not moved')

    def test_rests_merge_ties_to_a_rest_go_and_chord_symbols_keep_their_time(self):
        self.assertEqual('K:C\nA4 B4 z2 c6|', self._retime('K:C\nA4 B5 z c6|', 'B5', 'shorter')['abc'],
                         'the freed step joins the rest that follows')
        self.assertEqual('K:C\nA4 B3z B4 d4|', self._retime('K:C\nA4 B4- B4 d4|', 'B4-', 'shorter')['abc'],
                         'a tie cannot lead to a rest')
        self.assertEqual('K:C\n"Am"zA4 B3 c4 d4|', self._retime('K:C\n"Am"A4 B4 c4 d4|', 'A4', 'right')['abc'],
                         'the chord symbol stays at the start of the bar')
        self.assertEqual('K:C\nA B/ c5/2|', self._retime('K:C\nA/ B/ c3|', 'B/', 'right')['abc'],
                         'the step is the smallest written fraction')

    def test_a_forced_step_overrides_the_automatic_one(self):
        """2026-10-22, Fabien : force a figure (a quarter, a 32nd…) instead of the smallest written
        length — read against the `L:` unit in force ; the automatic step stays the default."""
        bar = 'X:1\nL:1/16\nK:C\nA4 B4 c8|'
        at = bar.index('B4')
        call = lambda step: self._call('retime(%s, %d, "right", %s)' % (json.dumps(bar), at, step))
        self.assertEqual('X:1\nL:1/16\nK:C\nA5 B4 c7|', call('undefined')['abc'], 'automatic : one 16th')
        self.assertEqual('X:1\nL:1/16\nK:C\nA8 B4 c4|', call('1/4')['abc'], 'a quarter = 4 units of L:1/16')
        self.assertEqual('X:1\nL:1/16\nK:C\nA9/2 B4 c15/2|', call('1/32')['abc'],
                         'finer than written : fractional lengths')
        self.assertIn('error', call('1/2'), 'a half does not fit before the end of the bar')
        self.assertIn('error', self._call('retime(%s, %d, "longer", 1/4)' % (
            json.dumps('X:1\nL:1/16\nK:C\nA4 B4 z2 c6|'), 'X:1\nL:1/16\nK:C\nA4 B4 z2 c6|'.index('B4'))),
            'a rest shorter than the forced step cannot give it')
        self.assertEqual([1, 8], self._call('unitAt("K:C\\nA|", 3)'), 'no L: — the 8th of the standard')

    def test_a_bar_it_cannot_read_is_left_alone(self):
        for bar in ('K:C\n(3ABc d4|', 'K:C\nA>B c4|', 'K:C\n{g}A4 B4|', 'K:C\nZ4|'):
            self.assertIn('error', self._call('retime(%s, 5, "right")' % json.dumps(bar)), bar)

    def test_a_bar_keeps_its_length_whatever_the_gesture(self):
        script = '''
            var S = window.WamaScore, bar = 'K:C\\n"C"A2 B3/2 z/2 [ce]2- [ce]2 d4 z2 e2|';
            function total(abc) {
                var span = S.barAt(abc, 5), parsed = S.parseBar(abc.slice(span.start, span.end));
                return parsed.items.reduce(function (s, it) { return s + it.num / it.den; }, 0);
            }
            var out = [], ops = ['left', 'right', 'longer', 'shorter'];
            // le pas automatique, puis des pas FORCÉS (noire, croche, triple croche)
            [undefined, 1 / 4, 1 / 8, 1 / 32].forEach(function (step) {
                for (var at = 7; at < bar.length - 1; at++) ops.forEach(function (op) {
                    var r = S.retime(bar, at, op, step);
                    if (r.abc) out.push(total(r.abc));
                });
            });
            return JSON.stringify({before: total(bar), after: out});'''
        res = json.loads(self.engine.eval('(function(){' + script + '})()'))
        self.assertEqual(16, res['before'])
        self.assertTrue(res['after'], 'some gestures were possible')
        self.assertEqual({16}, set(res['after']), 'no gesture changes the length of the bar')

    def test_each_voice_keeps_its_sounding_note_lit(self):
        tl = ('timeline([{ms: 0, sets: [{voice: 0, ref: "a"}, {voice: 1, ref: "x"}]},'
              ' {ms: 1000, sets: [{voice: 0, ref: "b"}]}, {ms: 2000, sets: [{voice: 0, ref: "c"}]},'
              ' {ms: 2500, sets: [{voice: 1, ref: "y"}]}], 3000)')
        at = lambda ms: sorted(self._call('playingAt(%s, %d)' % (tl.replace('timeline', 'window.WamaScore.timeline'), ms)))
        self.assertEqual(['a', 'x'], at(500))
        self.assertEqual(['b', 'x'], at(1500), "a long note of one voice stays lit while the other moves")
        self.assertEqual(['c', 'y'], at(2600))
        self.assertEqual([], at(3000), 'nothing after the end')
        self.assertEqual([], at(-1))

    # The measured case (2026-11-15, Fabien's split voice #1636) : the voice enters at 24.57 s, the
    # score's bar 10 there — the page reads it from the MARKS the notation wrote, no longer guesses.
    MARKED = ('X:1\\nM:4/4\\nQ:1/4=89\\n% wama-sync: 0:0.342 2697:3.034 24270:24.570 26966:27.262'
              '\\nK:C\\nC4|')

    def test_a_score_is_set_on_the_audio_by_its_marks(self):
        out = json.loads(self.engine.eval('''(function(){
            var S = window.WamaScore, m = S.timeMap(S.syncOf("%s"));
            return JSON.stringify({voice: m.toAudio(24270), between: m.toAudio(25618),
                                   back: m.toScore(27.262), after: m.toAudio(29662),
                                   before: m.toAudio(-2697)});
        })()''' % self.MARKED))
        self.assertAlmostEqual(24.57, out['voice'], places=3, msg='bar 10 where the voice enters')
        self.assertAlmostEqual(25.916, out['between'], places=3, msg='between two marks, pro rata')
        self.assertAlmostEqual(26966, out['back'], places=3)
        self.assertAlmostEqual(27.262 + 2.692, out['after'], places=2, msg='past the last mark : its slope')
        self.assertAlmostEqual(0.342 - 2.692, out['before'], places=2)

    def test_a_score_without_marks_is_set_by_its_first_and_last_attacks(self):
        out = json.loads(self.engine.eval('''(function(){
            var S = window.WamaScore;
            var m = S.timeMap(S.anchorPairs(500, 60500, 24.5, 84.5));
            var one = S.timeMap(S.anchorPairs(500, 500, 24.5, 24.5));
            return JSON.stringify({marks: S.syncOf("X:1\\nK:C\\nC4|"), first: m.toAudio(500),
                                   last: m.toAudio(60500), one: one.toAudio(1500),
                                   none: S.anchorPairs(500, 900, null, null)});
        })()'''))
        self.assertIsNone(out['marks'], 'a supplied score carries no marks')
        self.assertAlmostEqual(24.5, out['first'], places=6)
        self.assertAlmostEqual(84.5, out['last'], places=6)
        self.assertAlmostEqual(25.5, out['one'], places=6, msg='one note : the first, at the written tempo')
        self.assertIsNone(out['none'], 'no attack in the audio : nothing to set it on')

    def test_what_is_listened_decides_the_timing_in_the_page_and_in_the_viewer(self):
        """The ONE rule of the score brick and of the viewer's score face (2026-11-15) : the marks
        on the audio the score is taken from and on its own MIDI reading ; the attacks on the audio
        they were read on ; the written tempo anywhere else. The MIDI follows the marks, or the
        attacks."""
        out = json.loads(self.engine.eval('''(function(){
            var S = window.WamaScore, m = [[0, 1], [10, 2]], a = [[0, 5], [10, 6]];
            function t(o) { var r = S.timingFor(o); return [r.how, r.pairs === m ? 'm' : r.pairs === a ? 'a' : null,
                                                           r.midi === m ? 'm' : r.midi === a ? 'a' : null]; }
            return JSON.stringify({
                source: t({marks: m, anchors: a, listened: 'input', follows: 'input', anchorsOf: ''}),
                other: t({marks: m, anchors: a, listened: 'output', follows: 'input', anchorsOf: ''}),
                own: t({marks: m, anchors: a, listened: '', follows: 'input', anchorsOf: ''}),
                midi: t({marks: m, anchors: a, listened: 'midi:x', follows: 'input', ownMidi: true}),
                supplied: t({marks: null, anchors: a, listened: 'midi:x', ownMidi: true}),
                nothing: t({marks: null, anchors: null, listened: 'input', follows: 'input'}),
                // 2026-12-24 : the audio heard holds the time axis of ANOTHER version (the whole song
                // of a separated track, `axis_of`) — the marks hold there, the attacks do not.
                sameAxis: t({marks: m, anchors: a, listened: '_origin', axis: 'input', follows: 'input',
                             anchorsOf: '_origin'}),
                sameAxisBare: t({marks: null, anchors: a, listened: '_origin', axis: 'input', follows: 'input',
                                 anchorsOf: '_origin'}),
                otherAxis: t({marks: m, anchors: null, listened: '_origin', axis: 'output', follows: 'input'}),
                // 2026-12-05 : the measures another view HEARS, when nothing of its own aligns it.
                peer: S.timingFor({marks: m, listened: 'output', follows: 'input', starts: [0, 10, 20],
                                   peer: {times: [4, 6, 9], bars: [1, 2, 3]}}),
                ownFirst: t({marks: m, listened: 'input', follows: 'input', starts: [0, 10],
                             peer: {times: [4, 6], bars: null}}),
                notItsMidi: t({marks: null, anchors: null, listened: 'midi:x', ownMidi: true, starts: [0, 10],
                               peer: {times: [4, 6], bars: null}})});
        })()'''))
        self.assertEqual(['bars', [[10, 4], [20, 6]]], [out['peer']['how'], out['peer']['pairs']],
                         'its measure n where the heard measure n falls, by RANK (rank 3 is beyond it)')
        self.assertEqual(['marks', 'm', 'm'], out['ownFirst'], 'what it knows of itself comes first')
        self.assertEqual(['', None, None], out['notItsMidi'], 'its own MIDI is never set on another view')
        self.assertEqual(['marks', 'm', 'm'], out['source'])
        self.assertEqual(['', None, 'm'], out['other'], 'another audio : the written tempo')
        self.assertEqual(['anchors', 'a', 'm'], out['own'], 'the audio the attacks were read on')
        self.assertEqual(['marks', 'm', 'm'], out['midi'], 'its MIDI follows its marks')
        self.assertEqual(['anchors', 'a', 'a'], out['supplied'])
        self.assertEqual(['', None, None], out['nothing'])
        self.assertEqual(['marks', 'm', 'm'], out['sameAxis'], 'the marks hold on the song of the track')
        self.assertEqual(['anchors', 'a', 'a'], out['sameAxisBare'],
                         'the attacks stay those of the audio heard')
        self.assertEqual(['', None, 'm'], out['otherAxis'], 'another axis : the written tempo')

    def test_the_score_is_engraved_justified_to_its_zone(self):
        """2026-11-18 (Fabien : « les mesures sortent de la partition sur la droite, ne sont pas
        consistantes et ne sont pas bornées […] alignées à droite dans la zone, comme du texte
        justifié ») : the engraving reflows its measures into the width of its zone (abcjs `wrap`,
        spacing bounded) instead of the lines of the ABC text ; a measure too dense for it makes it
        engrave WIDER — the score is scaled to the zone, never cut. The export prints the same."""
        self.engine.eval(_js('common/js/wama-score-player.js'))
        out = json.loads(self.engine.eval('''(function(){
            var calls = [];
            window.ABCJS = {
              renderAbc: function (paper, abc, o) { calls.push(o); paper.width = o.staffwidth;
                return [{ setUpAudio: function () {}, warnings: [] }]; },
              TimingCallbacks: function () { this.noteTimings = []; }};
            function paper(width, needs) {
              var p = { clientWidth: width, width: 0 };
              p.querySelector = function () { return { viewBox: { baseVal: { width: p.width + 30 } },
                getBBox: function () { return { x: 0, width: Math.max(p.width + 20, needs) }; } }; };
              return p; }
            var P = window.WamaScorePlayer;
            P.engrave(paper(1100, 0), 'X:1', {});
            var fits = calls.slice(); calls.length = 0;
            P.engrave(paper(700, 1000), 'X:1', {});
            var wider = calls.slice(); calls.length = 0;
            document = { body: { appendChild: function () {} }, createElement: function () {
              return { style: {}, innerHTML: '<svg/>', remove: function () {} }; } };
            P.printable('X:1');
            return JSON.stringify({printed: calls.map(function (o) { return o.wrap === P.WRAP && o.oneSvgPerLine; }),
                                   fits: fits.map(function (o) { return [o.staffwidth, !!o.wrap, o.responsive]; }),
                                   wider: wider.map(function (o) { return o.staffwidth; }),
                                   narrow: P.staffWidth(300), zero: P.staffWidth(0)});
        })()'''))
        self.assertEqual([[1070, True, 'resize']], out['fits'], 'one engraving, at the width of its zone')
        self.assertEqual([740, 851, 979], out['wider'], 'too dense : engraved wider, at most three times')
        self.assertEqual(740, out['narrow'], 'a narrow zone : the score is scaled down, not cut')
        self.assertEqual(740, out['zero'])
        brick = _js('common/js/surfaces/brick-score-view.js')
        self.assertEqual([True], out['printed'], 'the export is laid out the same, one image per line')
        self.assertIn('global.WamaScorePlayer.printable(abc)', brick)
        self.assertIn('new global.ResizeObserver', brick, 'a resized zone is laid out again')

    def test_a_score_on_one_line_keeps_its_size_and_slides_under_the_playhead(self):
        """2026-12-05 (Fabien : « deux partitions, l'une au-dessus de l'autre, qui défilent en continu
        dans la largeur ») : on one line, abcjs ignores the line breaks of the text (`lineBreaks`),
        without reflow nor scaling to the zone, at a width that follows the density read on a first
        engraving ; the path of the playhead is the leftmost x of each onset, and the zone is held so
        that it stays at a third of the visible width."""
        self.engine.eval(_js('common/js/wama-score-player.js') + _js('common/js/wama-follow.js'))
        out = json.loads(self.engine.eval('''(function(){
            var calls = [];
            var events = [{type: 'bar', milliseconds: 0},
                          {type: 'event', milliseconds: 0, measureNumber: 0, left: 40},
                          {type: 'event', milliseconds: 0, measureNumber: 0, left: 38},
                          {type: 'event', milliseconds: 500, measureNumber: 0, left: 90},
                          {type: 'event', milliseconds: 1000, measureNumber: 1, left: 150}];
            window.ABCJS = {
              renderAbc: function (paper, abc, o) { calls.push(o); return [{ setUpAudio: function () {}, warnings: [] }]; },
              TimingCallbacks: function () { this.noteTimings = events; }};
            window.WamaScore.timeline = function () { return null; };
            var P = window.WamaScorePlayer;
            var paper = { clientWidth: 900, querySelector: function () { return null; } };
            var engraved = P.engrave(paper, 'X:1', { line: true, dragging: true });
            var zone = { clientWidth: 300, scrollLeft: 0 };
            window.WamaFollow.along(zone, 1000);
            var held = zone.scrollLeft;
            window.WamaFollow.along(zone, 50);
            return JSON.stringify({
              calls: calls.map(function (o) { return [o.staffwidth,
                                                      o.lineBreaks.length > 1 && o.lineBreaks.every(function (l) {
                                                        return Array.isArray(l) && !l.length; }) ? 'none' : 'cut', !!o.wrap,
                                                      o.responsive || '', o.dragging, 'line' in o]; }),
              path: engraved.path, width: P.lineWidth(events), held: held, start: zone.scrollLeft});
        })()'''))
        width = 120 + 3 * 30 + 2 * 26
        # `lineBreaks` is a list PER LINE of the delined tune: a flat empty list crashes abcjs (seen in
        # the browser, 2026-12-05) — empty lists, one per line, mean no break anywhere.
        self.assertEqual([[600, 'none', False, '', True, False], [max(600, width), 'none', False, '', True, False]],
                         out['calls'], 'measured first, then engraved at its size, on one line, unscaled')
        self.assertEqual([[0, 38], [500, 90], [1000, 150]], out['path'], 'the leftmost voice of each onset')
        self.assertEqual(900, out['held'], 'the playhead held at a third of the visible width')
        self.assertEqual(0, out['start'], 'never scrolled before the beginning')
        brick = _js('common/js/surfaces/brick-score-view.js')
        self.assertIn("var line = options.line != null ? !!options.line : readFlag(LINE_STORE);", brick,
                      'the slot chooses the layout, else the reader last did')
        self.assertIn("return !line && (follow.locked() || !selection);", brick,
                      'on one line the follow is horizontal, never the vertical jump')
        self.assertIn('global.WamaFollow.along(paper, x)', brick)

    def test_one_note_of_a_chord_is_picked_and_moved_alone(self):
        """2026-11-19 (Fabien : « on ne sélectionne qu'un accord entier ; impossible de déplacer une
        note d'un accord ») : the notes of a chord, lowest first — the head clicked picks ONE, and
        a transposition rewrites that note only ; fields and quoted symbols are not notes."""
        abc = 'X:1\nK:C\n"C"[ec_G]2 [K:G] G2|'
        start = abc.index('[ec')
        end = abc.index(']', start) + 1
        notes = self._call('chordNotes(%s, %d, %d)' % (json.dumps(abc), start, end))
        self.assertEqual(['_G', 'c', 'e'], [abc[n['start']:n['end']] for n in notes],
                         'lowest first, each with its own accidental')
        middle = notes[1]
        moved = self._call('transposeAt(%s, %d, %d, -1)' % (json.dumps(abc), middle['start'], middle['end']))
        self.assertIn('[ed_G]2', moved, 'the clicked note alone goes up one degree, the others stay')
        quoted = abc.index('"C"')
        self.assertEqual(3, len(self._call('chordNotes(%s, %d, %d)' % (json.dumps(abc), quoted, end))),
                         'a chord symbol before the chord is skipped')
        field = abc.index('[K:G]')
        self.assertEqual([], self._call('chordNotes(%s, %d, %d)' % (json.dumps(abc), field, field + 5)))
        single = abc.index('G2|')
        self.assertEqual([], self._call('chordNotes(%s, %d, %d)' % (json.dumps(abc), single, single + 2)),
                         'a single note : nothing to choose')
        brick = _js('common/js/surfaces/brick-score-view.js')
        self.assertIn('function onNote(abcelem, tuneNumber, classes, analysis, drag, event)', brick,
                      'abcjs gives the mouse event as its 6th argument : the head clicked')
        self.assertIn('var picked = pick(start, end, event);', brick)
        self.assertIn('var at = selection.chord ? selection.chord.start : selection.start;', brick,
                      'a gesture in time moves the whole chord')

    def test_two_views_choose_a_score_by_its_origin_then_its_form(self):
        """2026-11-19 (Fabien, 18/11 : « une brique partition générique […] choisir l'origine de la
        partition », two bricks kept to compare) : the versions of a view are offered by ORIGIN,
        then FORM ; the main score is named by what it is, never shown twice, absent when the card
        has none ; switching origin keeps the form ; a slot opens on the origin it asks for."""
        from wama.composer.surfaces import SCORE_VERSIONS, WORK_KINDS
        engine = self.engine
        engine.eval('var registered = {}; window.WamaSurface = {registerBrick: function (k, d) '
                    '{ registered[k] = d; }};' + _js('common/js/surfaces/brick-score-view.js'))

        def run(expr):
            return json.loads(engine.eval(
                'var V = registered.score_view.versions; var L = V.normalize(%s); '
                'JSON.stringify(%s)' % (json.dumps(SCORE_VERSIONS), expr)))

        def labels(main):
            return run('V.offered(L, %s).map(function (v) { return V.label(v, %s, %s); })'
                       % (json.dumps(main), json.dumps(WORK_KINDS), json.dumps(main)))

        self.assertEqual(["Partition de travail (réduite de l'audio source)", 'Audio source · Complète',
                          'Audio généré · Réduite', 'Audio généré · Complète'], labels('extracted_score'),
                         "a cover : its reduced score IS the work score, not listed twice")
        self.assertEqual(['Partition de travail (importée)', 'Audio source · Réduite',
                          'Audio source · Complète', 'Audio généré · Réduite', 'Audio généré · Complète'],
                         labels('reference_score'))
        self.assertEqual(['Audio source · Réduite', 'Audio source · Complète', 'Audio généré · Réduite',
                          'Audio généré · Complète'], labels(''), 'no main score : no work score')
        self.assertEqual(['Partition de travail', 'Audio source', 'Audio généré'], run('V.origins(L)'))
        full = run('V.switchTo(L, "Audio généré", "Complète")')
        self.assertEqual(('Audio généré', 'Complète'), (SCORE_VERSIONS[full]['origin'], SCORE_VERSIONS[full]['form']))
        self.assertEqual(0, run('V.switchTo(L, "Partition de travail", "Complète")'), 'one form : its only version')
        self.assertEqual(3, run('V.first(L, "Audio généré", "")'), 'the second view opens on the generated audio')
        self.assertEqual(2, run('V.first(L, "", "parts_score")'), 'the first one on the score the page edits')
        self.assertEqual(['', 'parts_score', None], run(
            'V.normalize([{label: "R"}, {field: "parts_score", label: "C"}, {role: "x"}])'
            '.map(function (v) { return v.edits; })'), 'the older form is still read')

    def test_a_clicked_note_gives_its_time_and_its_voice(self):
        timings = json.dumps([{'type': 'bar', 'milliseconds': 0},
                              {'type': 'event', 'milliseconds': 750, 'startCharArray': [12, 40]}])
        self.assertEqual(750, self._call('eventTime(%s, 40)' % timings))
        self.assertIsNone(self._call('eventTime(%s, 99)' % timings))
        self.assertEqual(1, self._call('voiceOf("abcjs-note abcjs-v1 abcjs-n2")'))
        self.assertEqual(12, self._call('voiceOf("abcjs-v12")'))
        self.assertEqual(0, self._call('voiceOf("")'))


#: A DOM just big enough for the common transport (`wama-transport.js`) under V8 : elements that
#: keep their children, attributes, classes and listeners ; `find` / `names` read the bar.
TRANSPORT_DOM = '''
            function element(tag) {
                var e = {tag: tag, children: [], attrs: {}, listeners: {}, className: '', textContent: '',
                    value: '', html: '',
                    classList: {add: function (c) { e.className += ' ' + c; }, remove: function () {},
                                // Tenus pour de vrai (2026-11-26) : le bouton boucle dit son état par une classe.
                                toggle: function (c, on) {
                                    var has = e.classList.contains(c);
                                    if (on === undefined) on = !has;
                                    if (on && !has) e.className += ' ' + c;
                                    if (!on && has) e.className = (' ' + e.className + ' ').replace(' ' + c + ' ', ' ').trim();
                                    return on; },
                                contains: function (c) { return (' ' + e.className + ' ').indexOf(' ' + c + ' ') >= 0; }},
                    setAttribute: function (k, v) { e.attrs[k] = String(v); if (k === 'value' || k === 'max') e[k] = String(v); },
                    getAttribute: function (k) { return k in e.attrs ? e.attrs[k] : null; },
                    appendChild: function (c) { e.children.push(c); return c; },
                    addEventListener: function (k, fn) { (e.listeners[k] = e.listeners[k] || []).push(fn); },
                    querySelector: function () { return e.icon || (e.icon = element('i')); },
                    fire: function (k) { (e.listeners[k] || []).forEach(function (fn) {
                        fn({target: e, key: '', preventDefault: function () {}}); }); }};
                Object.defineProperty(e, 'innerHTML', {set: function (v) { e.html = v; }, get: function () { return e.html; }});
                Object.defineProperty(e, 'title', {set: function (v) { e.attrs.title = String(v); },
                                                   get: function () { return e.attrs.title || ''; }});
                return e;
            }
            function find(root, name) {
                if (root.attrs && root.attrs['data-transport'] === name) return root;
                for (var i = 0; i < (root.children || []).length; i++) {
                    var got = find(root.children[i], name); if (got) return got;
                }
                return null;
            }
            function names(root, out) {
                out = out || [];
                if (root.attrs && root.attrs['data-transport']) out.push(root.attrs['data-transport']);
                (root.children || []).forEach(function (c) { names(c, out); });
                return out;
            }
            var store = {};
            window.localStorage = {getItem: function (k) { return k in store ? store[k] : null; },
                                   setItem: function (k, v) { store[k] = String(v); }};
            globalThis.document = {addEventListener: function () {}, removeEventListener: function () {},
                                   createElement: element};
            window.document = globalThis.document;
'''


class AxisTest(SimpleTestCase):
    """`wama-axis.js` — the shared time axis, run under V8 with an injected clock : commands move
    the axis, observers follow. The axis is the ONLY clock (Fabien, 2026-11-02 — BIND's model) : a
    medium FOLLOWS it, corrected softly then repositioned, and is silenced backward."""

    SETUP = '''
        var window = {}; var T = 0, pending = null;
        var opts = {now: function () { return T; }, frame: function (fn) { pending = fn; return 1; },
                    cancelFrame: function () { pending = null; }};
        function step(ms) { T += ms; var fn = pending; pending = null; if (fn) fn(T); }
        function fakeMedia(duration) {
            var listeners = {}, attrs = {};
            var m = {currentTime: 0, duration: duration, paused: true, playbackRate: 1, readyState: 4,
                     seeking: false, ended: false,
                     addEventListener: function (k, fn) { (listeners[k] = listeners[k] || []).push(fn); },
                     removeEventListener: function (k, fn) {
                         listeners[k] = (listeners[k] || []).filter(function (g) { return g !== fn; }); },
                     fire: function (k) { (listeners[k] || []).forEach(function (fn) { fn(); }); },
                     play: function () { m.paused = false; m.fire('play'); return null; },
                     pause: function () { m.paused = true; m.fire('pause'); },
                     setAttribute: function (k, v) { attrs[k] = String(v); },
                     getAttribute: function (k) { return k in attrs ? attrs[k] : null; },
                     hasAttribute: function (k) { return k in attrs; },
                     removeAttribute: function (k) { delete attrs[k]; }};
            return m;
        }
    '''

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.engine = MiniRacer()
        # La brique des durées que l'horloge de l'axe appelle (2026-11-19), chargée avant lui par base.html.
        self.engine.eval(self.SETUP + _js('common/js/wama-durations.js') + _js('common/js/wama-axis.js'))

    def _eval(self, script):
        return json.loads(self.engine.eval('JSON.stringify((function(){' + script + '})())'))

    def test_commands_move_the_axis_and_observers_follow(self):
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 10}, opts)), seen = [];
            axis.subscribe(function (s) { seen.push(s.reason); });
            axis.seek(12); var clamped = axis.time(); axis.seek(-3); var floor = axis.time();
            axis.play(); step(1000); var played = axis.time();
            axis.setRate(-2); step(250); var back = axis.time(); step(400);
            var stopped = [axis.time(), axis.playing()];
            axis.jump(4); axis.shuttle(0);
            return {clamped: clamped, floor: floor, played: played, back: back, stopped: stopped,
                    jumped: axis.time(), rate: axis.rate(), first: seen[0]};
        ''')
        self.assertEqual(10, out['clamped'])
        self.assertEqual(0, out['floor'])
        self.assertAlmostEqual(1.0, out['played'])
        self.assertAlmostEqual(0.5, out['back'], msg='backward at twice the speed')
        self.assertEqual([0, False], out['stopped'], 'backward play stops at the start')
        self.assertEqual(4, out['jumped'])
        self.assertEqual(1, out['rate'], 'the shuttle stop resets the speed')
        self.assertEqual('subscribe', out['first'], 'an observer gets the present state at once')

    def test_a_speed_track_sets_the_played_speed_at_source_time(self):
        """2026-12-07 (`ROUTE §10.7` « appliquer », décision de Fabien : la lecture d'abord) : the
        axis plays at the chosen speed × the value of its speed track at the source time — keys in
        the common keyframe format, read by `WamaSettingTrack` (the twin the processes agree with).
        The automatic track of a pulse alignment (`pulse_speed_track`) then lands every pulse of
        the medium on its partner ; the shuttle is not scaled ; an empty track restores the speed."""
        from wama_data.core.pulses import speed_keys
        reference = [0.0, 0.82, 1.61, 2.46, 3.37, 4.14]           # a heart, irregular
        other = [0.5 * k for k in range(len(reference))]           # a click at 120
        keys = speed_keys([{'time': a, 'other_time': b} for a, b in zip(reference, other)])
        self.engine.eval(_js('common/js/wama-setting-track.js') + _js('common/js/wama-time-zone.js'))
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 10}, opts)), seen = [];
            axis.subscribe(function (s) { seen.push([s.reason, s.speedTrack]); });
            axis.setSpeedTrack(%s);
            var r = {start: [axis.rate(), axis.speedAt(0.2), axis.speedTrack().length]};
            // The heard time when the source reaches each pulse of the retimed medium.
            var pulses = %s, heard = [], k = 0;
            axis.play();
            while (k < pulses.length && T < 10000) {
                if (axis.time() >= pulses[k] - 1e-9) { heard.push(T / 1000); k++; continue; }
                step(1);
            }
            r.heard = heard;
            axis.pause(); axis.seek(0.1); axis.setSpeed(1.5); r.scaled = axis.rate();
            axis.setTempo({bpm: 100}); r.bpm = axis.tempoTarget().bpm;
            axis.shuttle(2); r.shuttle = axis.rate(); axis.shuttle(0);
            axis.setSpeedTrack([]); r.cleared = [axis.rate(), axis.speedAt(0.1), seen[seen.length - 1]];
            // Revérification du 2026-12-07 (relecteur neuf). ONE track per axis, removed only by
            // whoever posed it.
            axis.setSpeed(1);
            axis.setSpeedTrack([{time: 0, value: 2, shape: 'hold'}], 'zone');
            axis.setSpeedTrack([], 'page'); r.owned = [axis.speedTrack().length, axis.speedTrackOwner(), axis.playedSpeed()];
            axis.setSpeedTrack([], 'zone'); r.owned.push(axis.speedTrack().length, axis.speedTrackOwner());
            // The tempo target is the HEARD tempo : a fixed tempo (`bar`) and U/O do not apply the
            // track twice.
            axis.setSpeedTrack([{time: 0, value: 2, shape: 'hold'}]);
            axis.setTempoMode('bar'); r.bar = [axis.tempoTarget().bpm, axis.rate(), axis.speed()];
            axis.setTempoMode('ratio'); axis.setSpeed(1); axis.nudgeTempo(1);
            r.nudged = [axis.tempoTarget().bpm, Math.round(axis.rate() * 1000) / 1000];
            // A seek while stopped takes the speed of where it lands, at once.
            axis.setSpeed(1); axis.setSpeedTrack([{time: 0, value: 1, shape: 'hold'}, {time: 5, value: 2, shape: 'hold'}]);
            axis.seek(6); r.landed = axis.rate(); axis.seek(1); r.landed2 = axis.rate();
            // A chosen speed out of the bounds is not pulled back by a flat track.
            axis.setSpeedTrack([{time: 0, value: 1}]); axis.setSpeed(8); r.wide = axis.rate();
            axis.setSpeedTrack([{time: 0, value: 0}]); axis.setSpeed(1); r.zero = axis.rate();
            // The WIDE bounds (2026-12-14, Fabien : « les pas fins et les limites larges ») : a curve that
            // LEADS goes from 1/100 to 100 — the axis follows it, a medium is silent outside what a
            // sound holds (0.25–4) and plays again inside.
            var wide = window.WamaAxis.create(Object.assign({duration: 600}, opts)), wm = fakeMedia(600);
            wide.attach(wm);
            wide.setSpeedTrack([{time: 0, value: 0.05, shape: 'hold'}], 'z', 'read'); wide.play(); step(16);
            r.slow = [wide.rate(), wm.paused];
            var from = wide.time(); step(1000); r.slowWalk = wide.time() - from;
            wide.setSpeedTrack([{time: 0, value: 50, shape: 'hold'}], 'z', 'read'); step(16);
            r.fast = [wide.rate(), wm.paused];
            wide.setSpeedTrack([{time: 0, value: 1, shape: 'hold'}], 'z', 'read'); step(16);
            r.inside = [wide.rate(), wm.paused];
            wide.setSpeedTrack([{time: 0, value: 500, shape: 'hold'}], 'z', 'read'); step(16);
            r.capped = wide.rate(); wide.pause();
            // A slow ramp still tells the `rate` observers (compared with what they were told).
            axis.setSpeedTrack([]); axis.setSpeed(1); axis.seek(0);
            axis.setSpeedTrack([{time: 0, value: 1, shape: 'linear'}, {time: 10, value: 2, shape: 'linear'}]);
            var told = seen.length; axis.play();
            for (var i = 0; i < 250; i++) step(16);     // 4 s at the pace of a screen
            axis.pause();
            r.ramp = seen.slice(told).filter(function (e) { return e[0] === 'rate'; }).length;
            r.reasons = seen.slice(told - 2, told).map(function (e) { return e[0]; });
            // The page takes the track from the lanes of the card (`setting_tracks.face_entries`) :
            // the lane the AXIS reads, its lines read again after a gesture when whole, else the keys
            // the index stated ; none without it.
            var Z = window.WamaTimeZone, said = [{time: 0, value: 2, shape: 'hold'}];
            var lanes = [{key: 'setting:blur', setting: {honoured: 'frame', keys: [{time: 0, value: 3}]}},
                         {key: 'setting:speed', setting: {honoured: Z.PLAYBACK, keys: said}}];
            var read = [{rank: 0, mark: {time: 1, value: 0.5, shape: 'hold', origin: 'add'}},
                        {rank: 1, mark: {time: 2, value: 3, masked: true}}];
            r.zone = [Z.PLAYBACK, Z.speedKeysOf(lanes), Z.speedKeysOf(lanes, {'setting:speed': {entries: read}}),
                      Z.speedKeysOf(lanes, {'setting:speed': {entries: read, partial: true}}),
                      Z.speedKeysOf(lanes.slice(0, 1))];
            // Off (2026-12-09) : the curve is kept and ignored — read again after a gesture too.
            lanes[1].setting.mode = 'off';
            r.off = Z.speedKeysOf(lanes, {'setting:speed': {entries: read}});
            return r;
        ''' % (json.dumps(keys), json.dumps(other)))
        from wama.common.services.setting_tracks import PLAYBACK
        self.assertEqual([PLAYBACK, [{'time': 0, 'value': 2, 'shape': 'hold'}],
                          [{'time': 1, 'value': 0.5, 'shape': 'hold'}],
                          [{'time': 0, 'value': 2, 'shape': 'hold'}], None], out['zone'])
        self.assertEqual([], out['off'], 'a speed track in Off mode is ignored, even read again')
        first = (other[1] - other[0]) / (reference[1] - reference[0])
        self.assertAlmostEqual(first, out['start'][0], places=6)
        self.assertEqual(len(keys), out['start'][2])
        for got, want in zip(out['heard'], reference):
            self.assertAlmostEqual(want, got, delta=0.003, msg=(out['heard'], reference))
        self.assertEqual(len(reference), len(out['heard']))
        self.assertAlmostEqual(1.5 * first, out['scaled'], places=6)
        self.assertAlmostEqual(round(100 * 1.5 * first, 1), out['bpm'], places=6)
        self.assertEqual(2, out['shuttle'], 'the shuttle is a gesture, not scaled by the track')
        self.assertEqual([1.5, 1, ['speedTrack', 0]], out['cleared'], 'a track change is said as such')
        self.assertEqual([1, 'zone', 2, 0, ''], out['owned'], 'only its owner removes the track')
        self.assertEqual([200, 2, 1], out['bar'], 'a fixed tempo holds the HEARD tempo, track included')
        self.assertEqual([201, 2.01], out['nudged'], 'U moves the heard tempo by one bpm')
        self.assertEqual([2, 1], [out['landed'], out['landed2']], 'a seek takes the speed where it lands')
        self.assertEqual(8, out['wide'], 'a flat track leaves a chosen speed out of the bounds alone')
        self.assertEqual(0.01, out['zero'], 'a value of zero is the lowest speed, not full speed')
        self.assertEqual([0.05, True], out['slow'], 'below what a sound holds : the axis follows, the medium is silent')
        self.assertAlmostEqual(0.05, out['slowWalk'], places=6)
        self.assertEqual([50, True], out['fast'], 'above it too')
        self.assertEqual([1, False], out['inside'], 'back inside : the medium plays itself again')
        self.assertEqual(100, out['capped'], 'the curve never leads past the bounds of the setting')
        self.assertGreater(out['ramp'], 10, 'a slow ramp still tells the `rate` observers')
        self.assertEqual(['seek', 'speedTrack'], out['reasons'])
        # The common setting and the axis say the SAME bounds, scale and neutral value ; a tempo
        # target keeps to what a sound holds.
        from wama.common.services.setting_tracks import playback_param
        axis_says = json.loads(self.engine.eval('JSON.stringify([window.WamaAxis.SPEED_BOUNDS, '
                                                'window.WamaAxis.TEMPO_SPEED, window.WamaAxis.MEDIA_MIN_RATE, '
                                                'window.WamaAxis.MEDIA_MAX_RATE])'))
        param = playback_param()
        self.assertEqual(axis_says[0], [param.min, param.max])
        self.assertEqual(axis_says[1], axis_says[2:])
        self.assertEqual((1, 'log'), (param.default, param.scale))

    def test_the_mode_of_the_speed_track_says_who_leads_the_curve_or_the_transport(self):
        """2026-12-10 (Fabien : « Off : on applique rien, Consigne : on applique une consigne fixe
        d'un contrôleur comme ici, le transport, read : on lit la courbe, offset… et les autres modes
        d'écriture »). In Read the CURVE leads — the played speed is its value, and the screen says
        it ; touching the transport's speed takes the CONSIGNE (the curve no longer leads) and the
        pilot of the track turns it Off, kept. Offset multiplies the chosen speed ; in a write mode a
        pass writes the transport's speed into the curve."""
        self.engine.eval('window.addEventListener = function () {}; window.removeEventListener = function () {};'
                         + _js('common/js/wama-setting-track.js') + _js('common/js/wama-write-modes.js')
                         + _js('common/js/wama-time-zone.js') + _js('common/js/wama-transport.js'))
        self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 10}, opts)), seen = [];
            axis.subscribe(function (s) { seen.push(s); });
            var curve = [{time: 0, value: 1.5, shape: 'hold'}], r = {};
            axis.setSpeed(2); axis.setSpeedTrack(curve, 'zone', 'read');
            var last = seen[seen.length - 1];
            r.read = [axis.rate(), axis.curveLeads(), last.curveLeads, window.WamaTransport.speedLabel(last)];
            axis.setRate(0.5);
            r.taken = [axis.rate(), axis.curveLeads(), seen.some(function (s) { return s.reason === 'setpoint'; })];
            axis.setSpeedTrack(curve, 'zone', 'read'); r.reposed = [axis.rate(), axis.curveLeads()];
            axis.takeSetpoint(); r.held = axis.rate(); axis.releaseSetpoint(); r.released = axis.rate();
            axis.setSpeedTrack(curve, 'zone', 'offset'); axis.setSpeed(2);
            r.offset = [axis.rate(), axis.curveLeads(), window.WamaTransport.speedLabel(seen[seen.length - 1])];
            axis.setSpeedTrack([], 'zone'); axis.setSpeed(1);
            // The PILOT (`speedDriver`) : Read, then the transport touched -> the track turns Off.
            var posted = [], Z = window.WamaTimeZone;
            var lane = {key: 'setting:playback_speed', setting: {honoured: Z.PLAYBACK, mode: 'read'}};
            var driver = Z.speedDriver({axis: axis, act: function (key, body) { posted.push([key, body]); return true; }});
            driver.update(lane, curve);
            r.driven = [axis.rate(), axis.speedTrackOwner()];
            axis.setRate(1.25);
            window.__speed = {axis: axis, r: r, posted: posted, lane: lane, driver: driver, curve: curve};
            return true;
        ''')
        # A promise settles only BETWEEN two evaluations (`py_mini_racer`) : the pilot's answer.
        out = self._eval('''
            var t = window.__speed, axis = t.axis, r = t.r, posted = t.posted, lane = t.lane;
            var driver = t.driver, curve = t.curve;
            r.off = [posted.slice(), lane.setting.mode, axis.speedTrack().length, axis.rate()];
            // Offset : the transport's speed shifts the whole curve, nothing is written.
            posted.length = 0; lane.setting.mode = 'offset'; driver.update(lane, curve);
            axis.setSpeed(2); r.trim = [axis.rate(), posted.length];
            // Latch : while playing, the transport's speed is WRITTEN into the curve.
            lane.setting.mode = 'latch'; axis.setSpeed(1); driver.update(lane, curve);
            axis.play(); step(1000);
            axis.setRate(0.75); step(1000); axis.setRate(1.25); step(1000); axis.pause();
            r.written = posted.map(function (p) { return [p[1].gesture, p[1].set && p[1].set.origin,
                (p[1].set && p[1].set.samples || []).map(function (s) { return s[1]; })]; });
            r.after = axis.curveLeads();
            driver.destroy(); r.gone = axis.speedTrack().length;
            return r;
        ''')
        self.assertEqual([1.5, True, True, '∿ 1.5×'], out['read'], 'the curve leads, the screen says its speed')
        self.assertEqual([0.5, False, True], out['taken'], 'touching the transport takes the setpoint')
        self.assertEqual([1.5, True], out['reposed'], 'posing the track again gives it back the lead')
        self.assertEqual([1.5, 1.5], [out['held'], out['released']], 'taking the setpoint does not jump')
        self.assertEqual([3, False, '2.0× → 3.0×'], out['offset'], 'Offset multiplies')
        self.assertEqual([1.5, 'time-zone'], out['driven'])
        self.assertEqual([[['setting:playback_speed', {'gesture': 'mode', 'set': {'mode': 'off'}}]],
                          'off', 0, 1.25], out['off'], 'Read touched : the track turns Off, kept')
        self.assertEqual([3, 0], out['trim'])
        # The pass writes the speed of the TRANSPORT from its first sample : the setpoint is
        # announced at the commanded speed, not at the one of the curve (2026-12-12).
        self.assertEqual([['write', 'latch', [0.75, 1.25]]], out['written'])
        self.assertTrue(out['after'], 'after the pass, the curve leads again')
        self.assertEqual(0, out['gone'])

    def test_the_loop_plays_the_selection_else_the_whole_axis(self):
        """2026-11-26 (Fabien : « la lecture en boucle […] ça servira partout ») : looping, the
        axis walks the SELECTION a view set on it — several ranges in order, back to the first —,
        else the whole axis ; backward it walks them the other way. Ranges that touch are one."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 10}, opts)), seen = [];
            axis.subscribe(function (s) { seen.push([s.reason, s.looping, s.selected]); });
            axis.setLoop(true);
            axis.seek(9.5); axis.play(); step(1000);
            var whole = [axis.time(), axis.playing()];
            axis.setSelection([[6, 7], [2, 3], [3, 3.5], [8, 8]]);
            var ranges = axis.selection();
            step(16); var into = axis.time();
            step(1500); var next = axis.time();
            step(1000); var wrapped = axis.time();
            axis.pause(); axis.seek(5); axis.play(); var resumed = axis.time();
            axis.setRate(-1); axis.seek(6.2); step(400); var back = axis.time();
            axis.setLoop(false); axis.setRate(1); axis.seek(9.5); step(1000);
            var off = [axis.time(), axis.playing()];
            // What produced the selection (2026-12-09) : kept, opaque, as long as a selection is
            // there — a range added without saying keeps it ; cleared, it goes.
            var said = {track: 'parts', ranks: [2]};
            axis.setSelection([[1, 2]], said); var picks = axis.selectionPicks() === said;
            axis.editSelection([], [[4, 5]]); var kept = axis.selectionPicks() === said;
            axis.setSelection([]);
            return {whole: whole, ranges: ranges, into: into, next: next, wrapped: wrapped, picks: picks,
                    kept: kept, dropped: axis.selectionPicks(),
                    resumed: resumed, back: back, off: off, cleared: axis.selection(),
                    said: seen.filter(function (x) { return x[0] === 'loop' || x[0] === 'selection'; })};
        ''')
        self.assertAlmostEqual(0.0, out['whole'][0], places=3,
                               msg='at its end the whole axis starts again from its beginning')
        self.assertTrue(out['whole'][1], 'without selection the whole axis loops : no stop at its end')
        self.assertEqual([[2, 3.5], [6, 7]], out['ranges'], 'sorted, touching ranges merged, empty ones dropped')
        self.assertAlmostEqual(2.016, out['into'], places=3,
                               msg='outside the selection just set, play starts at its first range at once')
        self.assertAlmostEqual(6.0, out['next'], places=3, msg='at the end of a range, the next one')
        self.assertAlmostEqual(2.0, out['wrapped'], places=1, msg='after the last range, back to the first')
        self.assertEqual(6, out['resumed'], 'played from outside, it starts at the range that comes')
        self.assertAlmostEqual(3.5, out['back'], places=1, msg='backward, the end of the previous range')
        self.assertEqual([10, False], out['off'], 'the loop off : the axis stops at its end again')
        self.assertEqual([], out['cleared'])
        self.assertEqual([True, True, None], [out['picks'], out['kept'], out['dropped']],
                         'the axis keeps what produced its selection, until the selection is gone')
        self.assertEqual([['loop', True, 0], ['selection', True, 2], ['loop', False, 2],
                          ['selection', False, 1], ['selection', False, 2], ['selection', False, 0]],
                         out['said'])

    def test_the_loop_follows_the_selection_as_it_changes(self):
        """Fabien, 2026-11-28 : « quand la sélection change, la boucle s'ajuste de suite » — out of
        the segment just chosen, play starts again at its beginning ; a segment added further on is
        walked in its turn, play stays where it is ; the segment under the playhead unselected,
        play starts again at the beginning of the FIRST one chosen ; the selection lifted, the loop
        walks the whole axis from where it is. Without the loop, choosing never moves the time."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 100}, opts)), r = {};
            axis.seek(50); axis.play();
            axis.setSelection([[10, 20]]); r.quiet = axis.time();
            axis.setLoop(true); step(16); r.joined = axis.time();
            axis.setSelection([[30, 40]]); r.chosen = axis.time();
            step(2000); r.walking = axis.time();
            axis.setSelection([[30, 40], [60, 70]]); r.added = axis.time();
            step(8500); r.next = axis.time();
            axis.setSelection([[30, 40]]); r.dropped = axis.time();
            axis.setSelection([[10, 20], [30, 40], [60, 70]]); axis.seek(35);
            axis.setSelection([[10, 20], [60, 70]]); r.first = axis.time();
            axis.setSelection([[30, 40], [80, 90]]); axis.seek(85);
            axis.setRate(-1); axis.setSelection([[30, 40]]); r.backward = axis.time();
            axis.setRate(1); axis.setSelection([]); r.lifted = axis.time();
            step(1000); r.whole = [axis.time(), axis.playing()];
            axis.pause(); axis.seek(5); axis.setSelection([[30, 40]]); r.paused = axis.time();
            return r;
        ''')
        self.assertEqual(50, out['quiet'], 'no loop : a selection is a range to look at')
        self.assertEqual(10, out['joined'], 'the loop engaged : play joins the selection')
        self.assertEqual(30, out['chosen'], 'out of the segment just chosen : its beginning, at once')
        self.assertAlmostEqual(32.0, out['walking'], places=3)
        self.assertAlmostEqual(32.0, out['added'], places=3, msg='one more further on : play stays')
        self.assertAlmostEqual(60.0, out['next'], places=3, msg='and the added segment is walked in its turn')
        self.assertEqual(30, out['dropped'], 'the segment under the playhead unselected : the first one')
        self.assertEqual(10, out['first'], 'the FIRST one chosen, not the one that comes next')
        self.assertEqual(40, out['backward'], 'backward : the end of the last one chosen')
        self.assertEqual(40, out['lifted'], 'the selection lifted : no jump')
        self.assertEqual([41, True], out['whole'], 'and the loop walks the whole axis')
        self.assertEqual(5, out['paused'], 'stopped, choosing does not move the time')

    def test_a_view_adds_to_the_selection_and_a_bar_is_found_on_its_beats(self):
        """2026-12-07 (Fabien : « ok pour les ajouts de la boucle ») : a view COMBINES what it chooses
        with what others chose — segments of several tracks, bars clicked on the drawn score — by
        taking off and adding ranges in one change ; the bar of an instant is read on the grid of the
        view that posed it (the last bar ends one beat after its last beat), else the last one posed."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 100}, opts)), seen = 0, r = {};
            axis.subscribe(function (s) { if (s.reason === 'selection') seen++; });
            axis.setSelection([[10, 20]]);
            axis.editSelection([], [[40, 50]]); r.added = axis.selection();
            axis.editSelection([[12, 15]], [[70, 72]]); r.edited = axis.selection();
            r.covers = [axis.covers([40, 50]), axis.covers([10, 20]), axis.covers([15, 20])];
            r.said = seen;
            var four = [0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5].map(function (t, i) { return {t: t, down: i % 4 === 0}; });
            axis.setBeats(four, 'A', 'a');
            r.bars = [axis.barSpan(0.7, 'a'), axis.barSpan(2.9, 'a'), axis.barSpan(4.2, 'a'), axis.barSpan(-1, 'a')];
            axis.setBeats([{t: 0, down: true}, {t: 3, down: true}, {t: 6, down: true}], 'B', 'b');
            r.own = axis.barSpan(1, 'a'); r.last = axis.barSpan(1); r.missing = axis.barSpan(1, 'zz');
            return r;
        ''')
        self.assertEqual([[10, 20], [40, 50]], out['added'])
        self.assertEqual([[10, 12], [15, 20], [40, 50], [70, 72]], out['edited'],
                         'a range taken off leaves the rest of what was chosen')
        self.assertEqual([True, False, True], out['covers'])
        self.assertEqual(3, out['said'], 'one change each time, not two')
        self.assertEqual([[0, 2], [2, 4], None, None], out['bars'])
        self.assertEqual([0, 2], out['own'], 'the grid of the view that clicked')
        self.assertEqual([0, 3], out['last'], 'else the last grid posed')
        self.assertEqual([0, 3], out['missing'], 'a view without its own grid reads the last one')

    def test_play_skips_what_is_cut_and_plays_the_range_it_is_placed_in(self):
        """2026-11-29 (`ROUTE §10.7.14 ⑱`) : the CUT of the axis — ranges an item masks on the
        media it shows. They stay on the axis (its duration and positions do not change) ; play
        that ARRIVES in one goes out by its other edge, forward and backward ; play PLACED in one
        (a seek into it, a start in it) plays that one to its edge, then skips again — one listens
        to what one masked by going there. A medium is set back like after a jump."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 100}, opts)), r = {}, seen = [];
            var media = fakeMedia(100); axis.attach(media);
            axis.subscribe(function (s) { if (s.reason === 'cut') seen.push(s.cut); });
            axis.setCut([[40, 50], [20, 30], [30, 32], [70, 70]]);
            r.ranges = axis.cut(); r.duration = axis.duration();
            axis.seek(60); r.edited = [axis.edited(), axis.editedTime(), axis.sourceTime(38)];
            // `step` is ONE beat of the clock : the time lands in the range, and is taken out of it.
            axis.seek(19.5); axis.play(); step(1000); r.over = axis.time(); r.medium = media.currentTime;
            step(8000); r.next = axis.time();
            axis.seek(25); r.inside = axis.time(); step(2000); r.listened = axis.time();
            step(6000); r.out = axis.time(); step(8000); r.again = axis.time();
            axis.seek(20); step(500); r.edge = axis.time();
            axis.pause(); axis.seek(45); axis.play(); step(1000); r.started = axis.time();
            axis.setRate(-1); axis.seek(55); step(6000); r.backward = axis.time();
            axis.setRate(1); axis.seek(10); axis.setCut([[5, 15]]); step(1000); r.masked = axis.time();
            step(5000); r.left = axis.time(); axis.seek(4.5); step(1000); r.later = axis.time();
            axis.setCut([[95, 100]]); axis.seek(94.5); step(1000); r.end = [axis.time(), axis.playing()];
            axis.setLoop(true); axis.setCut([[0, 10]]); axis.seek(99.5); axis.play(); step(1000);
            r.looped = axis.time();
            axis.setCut([]); r.cleared = axis.cut();
            r.said = seen;
            return r;
        ''')
        self.assertEqual([[20, 32], [40, 50]], out['ranges'], 'sorted, touching ranges merged, empty ones dropped')
        self.assertEqual(100, out['duration'], 'what is cut stays on the axis')
        self.assertEqual([True, 38, 60], out['edited'],
                         'the time of the montage (2026-12-14) : 60 s of the file, less 22 s masked')
        self.assertEqual(32, out['over'], 'arrived at a masked range : its other edge')
        self.assertAlmostEqual(out['over'], out['medium'], delta=0.2, msg='the medium is set back on the axis')
        self.assertEqual(50, out['next'], 'and the next one is skipped in its turn')
        self.assertEqual(25, out['inside'], 'one goes into what is masked')
        self.assertAlmostEqual(27.0, out['listened'], places=1, msg='placed in it, play plays it')
        self.assertAlmostEqual(33.0, out['out'], places=1, msg='to its edge, without a jump')
        self.assertEqual(50, out['again'], 'out of it, the others are skipped')
        self.assertAlmostEqual(20.5, out['edge'], places=1, msg='placed on its first instant : it plays')
        self.assertAlmostEqual(46.0, out['started'], places=1, msg='started in it : it plays')
        self.assertEqual(40, out['backward'], 'backward, out by its beginning')
        self.assertAlmostEqual(11.0, out['masked'], places=1,
                               msg='masking what one listens to does not throw play out of it')
        self.assertAlmostEqual(16.0, out['left'], places=1)
        self.assertEqual(15, out['later'], 'the next pass skips it')
        self.assertEqual([100, False], out['end'], 'a masked end : play stops at the end of the axis')
        self.assertEqual(10, out['looped'], 'looping, a masked beginning is skipped')
        self.assertEqual([], out['cleared'])
        self.assertEqual([2, 1, 1, 1, 0], out['said'], 'each change is said to the views')

    def test_play_follows_the_order_of_the_montage_when_a_track_was_reordered(self):
        """2026-12-14 (`ROUTE §10.7.14 ⑳`) : what the cut keeps, in the ORDER the server gives
        (`setCut(hidden, montage)`, `media_marks.montage_of`) — out of a piece, play goes on to the
        NEXT piece of the order, even earlier in the medium ; backward, to the previous one ; after
        the last, it stops, or starts again from the first when looping ; an open end is the end of
        the medium. Placed in a masked range, play plays it, then the order leads again."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 100}, opts)), r = {};
            var media = fakeMedia(100); axis.attach(media);
            axis.setCut([[0, 10]], [[60, null], [10, 30], [30, 60]]);
            r.montage = axis.montage();
            var said = null; axis.subscribe(function (s) { said = s; });
            axis.seek(15); r.edited = [said.edited, axis.sourceTime(45), axis.editedTime(5)];
            axis.setWholeFile(true); r.whole = [said.edited, said.wholeFile, axis.sourceTime(45)];
            axis.setWholeFile(false);
            axis.seek(99.5); axis.play(); step(1000); r.after_first = axis.time();
            r.medium = media.currentTime;
            axis.seek(29.5); step(1000); r.inside = axis.time();
            axis.seek(59.5); step(1000); r.last = [axis.time(), axis.playing()];
            axis.setLoop(true); axis.seek(59.5); axis.play(); step(1000); r.looped = axis.time();
            axis.setLoop(false); axis.setRate(-1); axis.seek(10.5); step(1000); r.backward = axis.time();
            axis.setRate(1); axis.seek(5); axis.play(); step(1000); r.masked = axis.time();
            step(6000); r.led = axis.time();
            axis.setCut([[0, 10]]); r.cleared = axis.montage();
            axis.seek(99.5); axis.play(); step(1000); r.file_order = [axis.time(), axis.playing()];
            // The BEGINNING of what plays : « Début », the stop, and play again after the end.
            axis.setCut([], [[50, 60], [10, 20]]); r.beginning = axis.beginning();
            axis.seek(19.5); axis.play(); step(1000); r.ended = [axis.time(), axis.playing()];
            axis.play(); step(1000); r.replayed = axis.time();
            axis.stop(); r.stopped = axis.time();
            axis.setCut([[0, 10], [90, 100]]); r.cut_beginning = axis.beginning();
            axis.seek(89.5); axis.play(); step(1000); axis.play(); step(1000); r.cut_replayed = axis.time();
            axis.setCut([]); r.plain = axis.beginning();
            return r;
        ''')
        self.assertEqual(50, out['beginning'], 'the beginning : the first piece of the montage')
        self.assertEqual([20, False], out['ended'], 'the last piece ends in the middle of the file')
        self.assertAlmostEqual(51.0, out['replayed'], places=1,
                               msg='play after the end of the montage : from its first piece')
        self.assertEqual(50, out['stopped'], 'the stop goes back to the first piece')
        self.assertEqual(10, out['cut_beginning'], 'under a cut : the first kept instant')
        self.assertAlmostEqual(11.0, out['cut_replayed'], places=1,
                               msg='after a masked tail : play again from the first kept instant')
        self.assertEqual(0, out['plain'], 'without a cut : the start of the medium')
        self.assertEqual([[60, None], [10, 30], [30, 60]], out['montage'])
        # The TIME OF THE MONTAGE (Fabien, « monté par défaut + bascule ») : what is said is the
        # time of what is watched — 40 s of [60, 100], then 5 s into [10, 30] ; 90 s in all.
        self.assertEqual([{'time': 45, 'duration': 90}, 15, 40], out['edited'],
                         'a masked instant : the montage time where play takes up again')
        self.assertEqual([None, True, 45], out['whole'], 'the whole file : the time of the file')
        self.assertAlmostEqual(10.5, out['after_first'], places=1,
                               msg='out of the first piece, the next one — earlier in the medium')
        self.assertAlmostEqual(out['after_first'], out['medium'], delta=0.2,
                               msg='the medium is set back on the axis')
        self.assertAlmostEqual(30.5, out['inside'], places=1, msg='two pieces that touch : play goes on')
        self.assertEqual([60, False], out['last'], 'after the last piece : play stops at its end')
        self.assertAlmostEqual(60.5, out['looped'], places=1, msg='looping : the first piece again')
        self.assertAlmostEqual(99.5, out['backward'], places=1,
                               msg='backward, out of a piece : the end of the previous one')
        self.assertAlmostEqual(6.0, out['masked'], places=1, msg='placed in what is masked, it plays')
        self.assertAlmostEqual(12.0, out['led'], places=1,
                               msg='out of it, the piece it enters leads the order again')
        self.assertEqual([], out['cleared'], 'no order given : the order of time')
        self.assertEqual([100, False], out['file_order'], 'and play ends at the end of the medium')

    def test_the_axis_is_the_only_clock_and_a_medium_follows_it(self):
        """Until 2026-11-02 a medium playing forward WAS the clock (`s.time = media.currentTime`).
        Now the axis walks on its own and the medium is set back on it."""
        out = self._eval('''
            var axis = window.WamaAxis.create(opts), media = fakeMedia(8);
            axis.attach(media);
            var duration = axis.duration();
            axis.play(); var audible = !media.paused;
            media.currentTime = 3; step(16);
            var kept = axis.time(), placed = media.currentTime;
            step(1000); var walked = axis.time();
            axis.setRate(-1); var silenced = media.paused; var stillPlaying = axis.playing();
            step(500);
            var back = [axis.time(), media.currentTime];
            axis.setRate(1); var resumed = !media.paused;
            return {duration: duration, audible: audible, kept: kept, placed: placed, walked: walked,
                    silenced: silenced, stillPlaying: stillPlaying, back: back, resumed: resumed};
        ''')
        self.assertEqual(8, out['duration'], 'the axis spans what is put on it')
        self.assertTrue(out['audible'], 'the medium plays itself : the listening stays audible')
        self.assertAlmostEqual(0.016, out['kept'], msg='a medium that jumps on its own does not move the axis')
        self.assertAlmostEqual(0.016, out['placed'], msg='it is set back on the axis time')
        self.assertAlmostEqual(1.016, out['walked'], msg='the axis walks in real seconds, whatever the medium')
        self.assertTrue(out['silenced'], 'backward, the medium is silent')
        self.assertTrue(out['stillPlaying'], 'silencing the medium for backward play does not stop the axis')
        self.assertAlmostEqual(0.516, out['back'][0], places=3)
        self.assertAlmostEqual(0.516, out['back'][1], places=3, msg='the silent medium is set back in step')
        self.assertTrue(out['resumed'], 'forward again : the medium plays again')

    def test_backward_a_medium_with_a_reverse_player_is_heard_in_reverse(self):
        """2026-11-18 (Fabien : « je veux entendre le son à l'envers en lecture inversée […] tous les
        logiciels audiovisuels lisent l'audio à reculon ») : backward, a medium attached with a
        reverse player (`attach(el, {reverse})`) is HEARD — its reverse player plays from the axis
        time at the backward speed, restarted when the speed changes, stopped as soon as the axis
        goes forward or stops ; the medium itself stays silent and set back in step. A medium that
        declares nothing stays silent backward."""
        out = self._eval('''
            var axis = window.WamaAxis.create(opts), heard = fakeMedia(8), mute = fakeMedia(8);
            var calls = [];
            var rev = {now: null,
                       play: function (t, r) { calls.push(['play', Math.round(t * 1000), r]); rev.now = t; },
                       stop: function () { calls.push(['stop']); rev.now = null; },
                       time: function () { return rev.now; }};
            axis.attach(heard, {reverse: rev}); axis.attach(mute);
            axis.seek(4); axis.play(); step(16);
            var forward = calls.length;
            axis.shuttle(-2); step(16);
            var back = calls.slice(), silent = [heard.paused, mute.paused];
            rev.now = axis.time(); step(16);
            var steady = calls.length;
            axis.shuttle(-3); step(16);
            var faster = calls[calls.length - 1];
            axis.shuttle(1); step(16);
            var stopped = calls[calls.length - 1];
            axis.shuttle(-1); step(16); axis.pause();
            return {forward: forward, back: back, silent: silent, steady: steady, faster: faster,
                    stopped: stopped, paused: calls[calls.length - 1]};
        ''')
        self.assertEqual(0, out['forward'], 'forward : the medium plays itself')
        self.assertEqual('play', out['back'][0][0])
        self.assertEqual(2, out['back'][0][2], 'at the backward speed')
        self.assertAlmostEqual(4000, out['back'][0][1], delta=60, msg='from the axis time')
        self.assertEqual([True, True], out['silent'], 'both media themselves stay silent')
        self.assertEqual(1, out['steady'], 'in step : not restarted at every beat')
        self.assertEqual(3, out['faster'][2], 'a new speed restarts it')
        self.assertEqual(['stop'], out['stopped'], 'forward again : silent backward player')
        self.assertEqual(['stop'], out['paused'], 'the axis stopped : silent')

    def test_a_follower_catches_up_at_a_fixed_speed_and_is_repositioned_when_far(self):
        """Measured on a real card (composer #880, 2026-11-02) : a speed corrected IN PROPORTION to
        the drift changed at every tick, each change cost the player, and the audio stayed ~30 ms
        behind while playing ×1.03 for good. The catch-up now holds ONE fixed speed until the
        (smoothed) drift crosses zero : two speed changes per catch-up."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts)), m = fakeMedia(60);
            axis.attach(m); axis.play(); step(16);
            // The medium held at `by` from the axis for `n` frames (its own clock keeps pace).
            function hold(by, n) { var r = []; for (var i = 0; i < n; i++) {
                m.currentTime = axis.time() + 0.016 + by; step(16); r.push(m.playbackRate); } return r; }
            var out = {inside: hold(0.01, 8)};
            // ONE noisy reading (`currentTime` moves by steps) is smoothed away : no catch-up.
            out.blip = hold(0, 3).concat(hold(-0.06, 1), hold(0, 6));
            Object.assign(out, {behind: hold(-0.06, 8), stillBehind: hold(-0.01, 2),
                       crossed: hold(0.01, 8), ahead: hold(0.06, 8)});
            out.far = hold(0.5, 1); out.farGap = m.currentTime - axis.time();
            out.defaults = window.WamaAxis.SYNC;
            return out;
        ''')
        changes = lambda rates: sum(1 for a, b in zip(rates, rates[1:]) if a != b)
        self.assertEqual({1}, set(out['inside']), 'within the tolerance, the speed is the axis speed')
        self.assertEqual({1}, set(out['blip']), 'one noisy reading is smoothed : no catch-up')
        self.assertEqual(1.05, out['behind'][-1], 'behind : faster, 5 %')
        self.assertEqual(1, changes(out['behind']), 'ONE speed change to start the catch-up')
        self.assertEqual([1.05, 1.05], out['stillBehind'],
                         'the catch-up is HELD while behind, even within the tolerance')
        self.assertEqual(1, out['crossed'][-1], 'the drift crossed zero : back to the axis speed')
        self.assertEqual(1, changes(out['crossed']), 'ONE speed change to end it')
        self.assertEqual(0.95, out['ahead'][-1], 'ahead : slower, 5 %')
        self.assertEqual([1], out['far'], 'beyond the threshold : at the axis speed')
        self.assertAlmostEqual(0, out['farGap'], places=6, msg='and repositioned on the axis')
        self.assertEqual({'tolerance': 0.02, 'reseek': 0.15, 'maxNudge': 0.05, 'smoothing': 0.3,
                          'hold': 5}, out['defaults'])

    def test_a_playing_medium_waiting_for_its_data_holds_the_axis(self):
        """Fabien, 2026-11-08 : the axis used to run past a medium whose buffer was empty, reposition
        it further, and it went back to loading — a preview frozen 73 % of the time on a link a
        little slower than the video (dev's native player : 9 %). It now WAITS for it ; the other
        follower waits silent WHERE IT IS — repositioned, it went loading in turn and the two videos
        of Comparer held each other (bench at 1.5 Mbit/s : nothing played) —, and everything goes
        on when it can play."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts));
            var a = fakeMedia(60), b = fakeMedia(60);
            axis.attach(a); axis.attach(b); axis.play(); step(16); step(500);
            var before = axis.time(), placed = 0, at = b.currentTime;
            Object.defineProperty(b, 'currentTime', {get: function () { return at; },
                                                     set: function (v) { placed++; at = v; }});
            a.readyState = 2; step(16); var heldAt = axis.time();      // a's buffer runs out
            step(1000);
            var held = {time: axis.time(), playing: axis.playing(), otherSilent: b.paused,
                        otherPlaced: placed, waitingPlays: !a.paused};
            a.readyState = 4; step(16); step(500);                      // its data is there
            return {before: before, heldAt: heldAt, held: held, after: axis.time(),
                    otherResumed: !b.paused};
        ''')
        self.assertAlmostEqual(out['before'], out['heldAt'], places=6, msg='the axis stops at once')
        self.assertAlmostEqual(out['heldAt'], out['held']['time'], places=6,
                               msg='a whole second later, it still waits')
        self.assertTrue(out['held']['playing'], 'waiting is not a pause : the play goes on after')
        self.assertTrue(out['held']['waitingPlays'], 'the waiting medium keeps loading to play')
        self.assertTrue(out['held']['otherSilent'], 'the other follower waits silent')
        self.assertEqual(0, out['held']['otherPlaced'], 'where it is : not repositioned')
        self.assertAlmostEqual(out['heldAt'] + 0.516, out['after'], places=6, msg='then the axis goes on')
        self.assertTrue(out['otherResumed'], 'and the other follower plays again')

    def test_a_seek_during_play_waits_for_the_medium_to_be_placed(self):
        """A reposition (the axis's, or a gesture's) is the moment the chase began : the medium seeks,
        the axis ran ahead of it, the next correction repositioned it again."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts)), m = fakeMedia(60);
            axis.attach(m); axis.play(); step(16);
            axis.seek(30); m.seeking = true; step(16); step(800);
            var during = axis.time();
            m.seeking = false; step(16); step(200);
            return {during: during, after: axis.time()};
        ''')
        self.assertAlmostEqual(30, out['during'], places=6, msg='the axis waits for the seek')
        self.assertAlmostEqual(30.216, out['after'], places=6, msg='then goes on')

    def test_nothing_holds_the_axis_that_is_not_playing_and_loading(self):
        """It still depends on nothing : a medium that refuses to play, has no metadata yet, is in
        error, has ended, is silent (backward), or receives nothing for `SYNC.hold` seconds lets
        the axis walk — while data keeps coming, it holds."""
        out = self._eval('''
            function walks(prepare, o) {
                o = o || {};
                var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts));
                var m = fakeMedia(o.duration || 60);
                axis.attach(m); axis.seek(10); axis.play(); if (o.rate) axis.setRate(o.rate);
                step(16); step(16);
                prepare(m); var t0 = axis.time(); step(16); step(500);
                return Math.abs(axis.time() - t0) > 0.4;
            }
            var out = {
                refused: walks(function (m) { m.paused = true; m.readyState = 2; }),
                noMetadata: walks(function (m) { m.readyState = 0; }),
                error: walks(function (m) { m.readyState = 2; m.error = {code: 2}; }),
                ended: walks(function (m) { m.readyState = 2; m.ended = true; }),
                // a shorter medium at its last image (Comparer, two lengths) : no future data, ever
                atItsEnd: walks(function (m) { m.readyState = 2; m.currentTime = 10.08; }, {duration: 10.1}),
                backward: walks(function (m) { m.readyState = 2; }, {rate: -1}),
                waiting: walks(function (m) { m.readyState = 2; }),
            };
            var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts)), m = fakeMedia(60);
            axis.attach(m); axis.play(); step(16); m.readyState = 2; step(16);
            var t0 = axis.time();
            for (var i = 0; i < 60; i++) { step(100); if (i % 3 === 0) m.fire('progress'); }
            out.fed = axis.time() - t0;
            for (var j = 0; j < 60; j++) step(100);
            out.starvedWalks = axis.time() - t0;
            return out;
        ''')
        for case in ('refused', 'noMetadata', 'error', 'ended', 'atItsEnd', 'backward'):
            self.assertTrue(out[case], f'{case} : the axis walks on')
        self.assertFalse(out['waiting'], 'a playing medium waiting for its data holds it')
        self.assertAlmostEqual(0, out['fed'], places=6, msg='data keeps coming : it still holds')
        self.assertGreater(out['starvedWalks'], 0.5, '5 s without data : the axis walks on alone')

    def test_the_correction_thresholds_are_settings_of_the_axis_and_of_each_medium(self):
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 60, sync: {reseek: 0.03}}, opts));
            var a = fakeMedia(60), b = fakeMedia(60);
            axis.attach(a); axis.attach(b, {sync: {tolerance: 0.05, reseek: 0.15}});
            axis.play(); step(16);
            a.currentTime = b.currentTime = axis.time() + 0.016 + 0.04; step(16);
            return {a: [a.playbackRate, a.currentTime - axis.time()],
                    b: [b.playbackRate, b.currentTime - axis.time()], reseek: axis.sync().reseek};
        ''')
        self.assertEqual([1, 0], [out['a'][0], round(out['a'][1], 6)], 'the axis threshold : repositioned')
        self.assertEqual([1, 0.04], [out['b'][0], round(out['b'][1], 6)],
                         "the medium's own tolerance : left alone, neither nudged nor moved")
        self.assertEqual(0.03, out['reseek'])

    def test_several_media_follow_one_axis_each_with_its_offset(self):
        out = self._eval('''
            var axis = window.WamaAxis.create(opts), a = fakeMedia(10), b = fakeMedia(5), c = fakeMedia(10);
            c.setAttribute('data-wama-multiplay', '');
            axis.attach(a); var dropB = axis.attach(b, {offset: 2});
            var duration = axis.duration();
            var together = [a.getAttribute('data-wama-multiplay'), b.getAttribute('data-wama-multiplay')];
            axis.seek(1); var placed = [a.currentTime, b.currentTime];
            axis.play(); var bothPlay = [!a.paused, !b.paused];
            axis.pause(); axis.seek(4); axis.play(); var past = [!a.paused, b.paused];
            axis.pause();
            var count = axis.medias().length;
            dropB(); var alone = [a.getAttribute('data-wama-multiplay'), b.getAttribute('data-wama-multiplay'),
                                  axis.medias().length];
            axis.attach(c); axis.detach(c);
            return {duration: duration, together: together, placed: placed, bothPlay: bothPlay,
                    past: past, count: count, alone: alone, own: c.getAttribute('data-wama-multiplay')};
        ''')
        self.assertEqual(10, out['duration'], 'the longest span, offsets applied')
        self.assertEqual(['axis', 'axis'], out['together'],
                         'two followers play together : the page exclusivity is told so')
        self.assertEqual([1, 3], out['placed'], 'each medium at the axis time plus its offset')
        self.assertEqual([True, True], out['bothPlay'])
        self.assertEqual([True, True], out['past'], 'a medium the axis has gone past stays silent')
        self.assertEqual(2, out['count'])
        self.assertEqual([None, None, 1], out['alone'], 'alone again : exclusive again, mark removed')
        self.assertEqual('', out['own'], 'a mark the page set itself is never removed by the axis')

    def test_a_gesture_on_a_medium_is_a_command_and_its_end_does_not_stop_the_axis(self):
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 30}, opts));
            var a = fakeMedia(10), v = fakeMedia(30);
            axis.attach(a); axis.attach(v);
            a.play(); var started = [axis.playing(), !v.paused];
            step(16);
            a.ended = true; a.pause(); var goesOn = axis.playing();
            v.pause(); var stopped = [axis.playing(), a.paused];
            v.currentTime = 6; v.fire('seeked'); var sought = [axis.time(), a.currentTime];
            axis.play(); axis.pause(); var ownPause = axis.playing();
            return {started: started, goesOn: goesOn, stopped: stopped, sought: sought, ownPause: ownPause};
        ''')
        self.assertEqual([True, True], out['started'], "the medium's own button plays the AXIS, hence all")
        self.assertTrue(out['goesOn'], 'a medium reaching its own end does not end the axis')
        self.assertEqual([False, True], out['stopped'], 'a pause made on a medium pauses the axis')
        self.assertEqual([6, 6], out['sought'], 'a seek made on a medium moves the axis, and the others')
        self.assertFalse(out['ownPause'], 'the pauses the axis makes are not taken for gestures')

    def test_a_click_in_the_wave_of_a_playing_medium_moves_the_axis(self):
        """Revérification du 2026-11-02 : pendant la lecture, un positionnement fait sur le média (un
        clic dans l'onde du lecteur commun, visible sur la partition du composer) était RECALÉ là
        où était l'axe. C'est une commande ; les positionnements de l'axe lui-même n'en sont pas."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 30}, opts)), m = fakeMedia(30);
            axis.attach(m, {offset: 1}); axis.play(); step(16);
            // Juste après le départ, où l'axe vient lui-même de poser le média : le cas mesuré au
            // navigateur (une fenêtre de temps prenait le clic pour un positionnement de l'axe).
            m.currentTime = 21; m.fire('seeking'); step(16);
            var moved = [axis.time(), m.currentTime];
            axis.seek(4); m.fire('seeking'); step(16);
            return {moved: moved, own: axis.time()};
        ''')
        self.assertAlmostEqual(20.016, out['moved'][0], places=3, msg='the axis goes where the click put the medium')
        self.assertAlmostEqual(21.016, out['moved'][1], places=1, msg='and the medium is not set back')
        self.assertAlmostEqual(4.016, out['own'], places=3, msg="the axis' own placement is no gesture")

    def test_events_the_axis_caused_arrive_late_and_are_not_taken_for_gestures(self):
        """A browser fires `pause` / `play` AFTER the call : backward then forward again, the late
        `pause` of the silencing must not pause the axis, nor the late `play` replay it."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 30}, opts)), m = fakeMedia(30), queue = [];
            m.play = function () { m.paused = false; queue.push('play'); return null; };
            m.pause = function () { m.paused = true; queue.push('pause'); };
            function flush() { var q = queue; queue = []; q.forEach(function (k) { m.fire(k); }); }
            axis.attach(m); axis.play(); flush(); step(16);
            axis.setRate(-1); axis.setRate(1); flush();
            var stillPlaying = axis.playing();
            axis.pause(); flush();
            axis.play(); axis.pause(); flush(); var paused = axis.playing();
            return {stillPlaying: stillPlaying, paused: paused};
        ''')
        self.assertTrue(out['stillPlaying'], 'the late pause of the silencing is the axis own')
        self.assertFalse(out['paused'], 'the late play of a resume does not start the axis again')

    def test_a_play_from_zero_survives_a_first_frame_with_no_elapsed_time(self):
        """A frame timestamp can come BEFORE the instant the play started (rAF gives the frame's
        start) : the backward edge rule stopped a forward play from 0 — measured in the browser."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 30}, opts));
            axis.play(); var fn = pending; pending = null; fn(T - 5);
            var afterFirst = axis.playing(); step(500);
            return [afterFirst, axis.playing(), axis.time() > 0];
        ''')
        self.assertEqual([True, True, True], out)

    def test_a_medium_that_refuses_to_play_does_not_hold_the_axis(self):
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 30}, opts)), m = fakeMedia(30);
            axis.attach(m, {play: function () { return null; }});
            axis.play(); step(1000);
            return [axis.time(), axis.playing(), m.paused];
        ''')
        self.assertAlmostEqual(1.0, out[0])
        self.assertEqual([True, True], out[1:], 'the axis depends on nothing')

    def test_a_click_on_the_picture_plays_or_pauses_the_axis_when_the_attach_asks_for_it(self):
        """The gesture of a video whose commands live elsewhere (strip, surface) is carried by its
        attach (`toggle`), not rewritten by each viewer : silent with native controls, gone with
        the medium."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 30}, opts));
            var v = fakeMedia(30), plain = fakeMedia(30), seen = [];
            var drop = axis.attach(v, {toggle: true}); axis.attach(plain);
            v.fire('click'); seen.push(axis.playing());
            v.fire('click'); seen.push(axis.playing());
            plain.fire('click'); seen.push(axis.playing());
            v.controls = true; v.fire('click'); seen.push(axis.playing());
            v.controls = false; drop(); v.fire('click'); seen.push(axis.playing());
            return seen;
        ''')
        self.assertEqual([True, False], out[:2], 'a click plays, the next one pauses')
        self.assertFalse(out[2], 'a medium attached without the option ignores clicks')
        self.assertFalse(out[3], 'native controls do it themselves : no double toggle')
        self.assertFalse(out[4], 'the gesture leaves with the medium')

    def test_the_step_is_one_period_of_the_finest_declared_cadence(self):
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts));
            var sizes = [axis.stepSize()];
            var drop25 = axis.cadence(25); sizes.push(axis.stepSize());
            var drop2k = axis.cadence(2000); sizes.push(axis.stepSize());
            drop2k(); sizes.push(axis.stepSize());
            axis.attach(fakeMedia(60), {fps: 50}); sizes.push(axis.stepSize());
            axis.cadence(0); axis.cadence(Infinity); sizes.push(axis.stepSize());
            axis.seek(1); axis.play(); axis.step(2); var stepped = [axis.time(), axis.playing()];
            axis.step(-1);
            return {sizes: sizes, stepped: stepped, back: axis.time()};
        ''')
        self.assertEqual([round(1 / 30, 9), 0.04, 0.0005, 0.04, 0.02, 0.02], [round(x, 9) for x in out['sizes']])
        self.assertEqual([1.04, False], [round(out['stepped'][0], 9), out['stepped'][1]],
                         'a step pauses the axis : the STEP of TimerTrip')
        self.assertAlmostEqual(1.02, out['back'])

    def test_under_load_notices_thin_out_but_the_time_stays_right(self):
        """BIND's rule (`TimerTrip.m:369-376`) : refresh degrades, never the coherence of time."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 600}, opts));
            var heavy = true, notices = 0, lastAt = 0;
            axis.subscribe(function (s) { if (s.reason !== 'tick') return; notices++; if (heavy) T += 15; });
            axis.play();
            function frames(n) { for (var i = 0; i < n; i++) { T += 16; lastAt = T; var fn = pending;
                                 pending = null; if (fn) fn(T); } }
            frames(60); var heavyNotices = notices;
            var exact = Math.abs(axis.time() - lastAt / 1000) < 1e-9;
            heavy = false; notices = 0; frames(30); var recovering = notices;
            notices = 0; frames(30);
            return {heavy: heavyNotices, exact: exact, recovering: recovering, light: notices,
                    exactAfter: Math.abs(axis.time() - lastAt / 1000) < 1e-9};
        ''')
        self.assertLess(out['heavy'], 30, 'a costly observer is told less often')
        self.assertTrue(out['exact'], 'and the axis time is still the real elapsed time')
        self.assertGreater(out['recovering'], out['heavy'] / 2, 'it comes back, one notch a frame')
        self.assertEqual(30, out['light'], 'a light observer again : every frame again')
        self.assertTrue(out['exactAfter'])

    def test_no_line_of_the_axis_takes_its_time_from_a_medium(self):
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js' / 'wama-axis.js').read_text(
            encoding='utf-8')
        self.assertNotRegex(source, r's\.time\s*=[^;\n]*currentTime',
                            'the medium master is gone : the axis is the only clock')

    def test_times_are_written_and_read_back(self):
        self.assertEqual('1:23.4', self._eval('return window.WamaAxis.formatTime(83.45, true);'))
        self.assertEqual('1:02:05', self._eval('return window.WamaAxis.formatTime(3725);'))
        self.assertAlmostEqual(83.4, self._eval('return window.WamaAxis.parseTime("1:23.4");'))
        self.assertAlmostEqual(83.4, self._eval('return window.WamaAxis.parseTime("1:23,4");'),
                               msg='a French decimal comma is read (the editor accepted it)')
        self.assertIsNone(self._eval('return window.WamaAxis.parseTime("x");'))

    def test_the_shuttle_is_released_back_to_the_chosen_speed(self):
        """The editor's gestures : K, Space while shuttling, and backward play reaching the start
        all give back the CHOSEN speed — the axis used to fall back to ×1."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts));
            axis.setSpeed(1.5);
            axis.shuttle(4); var fast = [axis.rate(), axis.shuttling(), axis.speed()];
            axis.setSpeed(1.75); var keptDuringShuttle = axis.rate();
            axis.shuttle(0); var stopped = [axis.rate(), axis.playing(), axis.shuttling()];
            axis.shuttle(2); axis.toggle(); var spaced = [axis.rate(), axis.playing(), axis.shuttling()];
            axis.toggle(); var replay = [axis.rate(), axis.playing()]; axis.pause();
            axis.seek(1); axis.shuttle(-2); step(100); step(600);
            var edge = [axis.time(), axis.playing(), axis.shuttling(), axis.rate()];
            return {fast: fast, keptDuringShuttle: keptDuringShuttle, stopped: stopped,
                    spaced: spaced, replay: replay, edge: edge};
        ''')
        self.assertEqual([4, True, 1.5], out['fast'])
        self.assertEqual(4, out['keptDuringShuttle'], 'a speed chosen while shuttling waits for the release')
        self.assertEqual([1.75, False, False], out['stopped'], 'K gives back the chosen speed')
        self.assertEqual([1.75, False, False], out['spaced'], 'Space while shuttling pauses and releases')
        self.assertEqual([1.75, True], out['replay'], 'then Space plays at the chosen speed')
        self.assertEqual([0, False, False, 1.75], out['edge'], 'backward play reaching 0 releases the shuttle')

    def test_the_medium_gets_the_speed_and_its_owner_plays_and_positions_it(self):
        """The player that owns the medium keeps ITS rules — exclusive playback, a position set
        again once the file can be positioned (`WamaAudioPlayer.play` / `.seek`) : the axis hands
        play and seek to it instead of redoing them."""
        out = self._eval('''
            var axis = window.WamaAxis.create(opts), media = fakeMedia(8), played = 0, sought = [];
            axis.attach(media, {offset: 1,
                                play: function () { played++; media.paused = false; return null; },
                                seek: function (t) { sought.push(t); }});
            axis.setSpeed(1.25); var pausedRate = media.playbackRate;
            axis.seek(5); var direct = media.currentTime;
            axis.play();
            return {pausedRate: pausedRate, sought: sought, direct: direct, played: played,
                    playing: !media.paused};
        ''')
        self.assertEqual(1.25, out['pausedRate'], 'the chosen speed reaches the medium while paused')
        self.assertEqual(1, out['sought'][0], 'attached, the medium is set at the axis time (offset applied)')
        self.assertEqual(6, out['sought'][1], "the owner's seek positions the medium (offset applied)")
        self.assertEqual({1, 6}, set(out['sought']), 'never anywhere else')
        self.assertEqual(0, out['direct'], 'the axis does not set the medium time itself')
        self.assertEqual(1, out['played'], "the owner's play hook plays the medium (exclusive playback)")
        self.assertTrue(out['playing'])

    def test_bound_keys_realign_the_shuttle_when_the_axis_releases_it(self):
        # The keyboard goes through the common dispatcher (`wama-keys.js`, 2026-10-29).
        self.engine.eval('''
            var listeners = [];
            globalThis.document = {addEventListener: function (k, fn) { listeners.push(fn); },
                                   removeEventListener: function () {}};
            window.document = globalThis.document;
        ''' + _js('common/js/wama-keys.js'))
        out = self._eval('''
            var level = 0, resets = 0;
            var shuttle = {forward: function () {}, reverse: function () {}, stop: function () {},
                           speed: function () { return level; }, reset: function () { resets++; level = 0; }};
            var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts));
            axis.bindKeys({shuttle: shuttle});
            level = 2; axis.shuttle(2); var during = resets;
            axis.toggle();
            return {during: during, after: resets, level: level};
        ''')
        self.assertEqual(0, out['during'], 'an engaged shuttle is left alone')
        self.assertEqual(1, out['after'], 'released by Space : the J/K/L ladder starts from the stop again')
        self.assertEqual(0, out['level'])

    def test_a_speed_chosen_on_the_medium_is_a_command_the_axis_own_are_not(self):
        """The preview's videos keep their native controls (2026-11-05) : a speed picked in their
        menu was undone by the next correction. It is a COMMAND now — recognised by the value the
        axis set, the event arriving after the fact."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts)), m = fakeMedia(60);
            axis.attach(m); axis.play(); step(16);
            m.playbackRate = 2; m.fire('ratechange');
            var chosen = [axis.rate(), axis.speed()];
            m.currentTime = axis.time() + 0.016 - 0.06; step(16);    // behind : the axis nudges it
            var nudged = m.playbackRate; m.fire('ratechange');
            return {chosen: chosen, nudged: nudged, kept: axis.rate()};
        ''')
        self.assertEqual([2, 2], out['chosen'], "the medium's speed becomes the axis speed, chosen")
        self.assertAlmostEqual(2.1, out['nudged'], msg='the catch-up applies to the chosen speed')
        self.assertEqual(2, out['kept'], "the axis' own change is no gesture")

    def test_a_medium_already_where_the_axis_puts_it_is_not_sought_again(self):
        """Measured on the preview bench (2026-11-05) : a seek made on the video's own controls was
        made TWICE — the axis took it as a command, then set the medium where it already was."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts)), m = fakeMedia(60);
            var t = 0, sets = 0;
            Object.defineProperty(m, 'currentTime', {get: function () { return t; },
                                                     set: function (v) { t = v; sets++; }});
            axis.attach(m); sets = 0;
            t = 12.5; m.fire('seeked');                 // the gesture : the medium is already there
            var own = sets, followed = axis.time(); axis.seek(20);
            var moved = [sets, t];
            axis.play(); axis.pause();                  // currentTime equal to the axis time
            return {axis: followed, own: own, moved: moved, paused: sets - moved[0]};
        ''')
        self.assertEqual(12.5, out['axis'], 'the seek on the medium is a command')
        self.assertEqual(0, out['own'], 'and the medium is not sought again')
        self.assertEqual([1, 20], out['moved'], 'a medium elsewhere still is')
        self.assertEqual(1, out['paused'],
                         'at a pause the medium is set again even at an equal currentTime : a video '
                         'can already SHOW the next frame (measured, two compared videos stopped on '
                         'two frames)')

    def test_a_pause_the_axis_did_not_make_is_not_undone_before_its_event(self):
        """Measured in the browser on the viewer (2026-11-05) : Space on a video's native controls
        paused it, the next tick of the axis PLAYED it again (the `pause` event had not arrived
        yet), then the event paused the axis — a spurious play and pause at every keyboard pause."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts)), m = fakeMedia(60);
            var plays = 0, play = m.play;
            m.play = function () { plays++; return play(); };
            axis.attach(m); axis.play(); step(16); plays = 0;
            m.paused = true;                            // paused by its controls, event pending
            step(16); step(16);
            var replayed = plays;
            m.fire('pause');                            // the event arrives : a command
            var paused = axis.playing();
            axis.play(); var again = [plays, !m.paused];
            return {replayed: replayed, paused: paused, again: again};
        ''')
        self.assertEqual(0, out['replayed'], 'the axis does not play again what it did not silence')
        self.assertFalse(out['paused'], 'the pause event pauses the axis')
        self.assertEqual([1, True], out['again'], 'and the next play plays the medium')

    def test_the_keys_of_the_transport_without_registering_them(self):
        """A LAYER that keeps the keyboard (the viewer) passes the transport keys it does not take
        to its axis (`keys`) — the same transport as a surface's (`bindKeys` registers it). A
        focused medium with NATIVE controls keeps Space : it handles it itself and its play is a
        command ; taking it too toggled it twice (measured in the browser)."""
        self.engine.eval('''
            globalThis.document = {addEventListener: function () {}, removeEventListener: function () {}};
            window.document = globalThis.document;
        ''')
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts)), m = fakeMedia(60);
            axis.attach(m);
            var level = null, shuttle = {forward: function () { level = 1; axis.shuttle(1); },
                reverse: function () {}, stop: function () {}, speed: function () { return 0; },
                reset: function () {}};
            var keys = axis.keys({shuttle: shuttle});
            function press(code, target) { return keys.handle({code: code, target: target || {}}); }
            var space = [press('Space'), axis.playing()];
            var native = [press('Space', {tagName: 'VIDEO', controls: true}), axis.playing()];
            var bare = press('Space', {tagName: 'VIDEO', controls: false});
            var l = [press('KeyL'), level], home = press('Home');
            keys.release();
            return {space: space, native: native, bare: bare, l: l, home: [home, axis.time()],
                    hasBind: typeof axis.bindKeys};
        ''')
        self.assertEqual([True, True], out['space'])
        self.assertEqual([False, True], out['native'], 'a focused native player keeps Space')
        self.assertTrue(out['bare'], 'a video WITHOUT controls does not')
        self.assertEqual([True, 1], out['l'], 'J/K/L through the shuttle')
        self.assertEqual([True, 0], out['home'])

    def test_the_arrows_move_in_time_from_the_finest_to_the_widest_and_a_preset_keeps_a_jump(self):
        """2026-11-15 (defaults Fabien validated on 12/11) : ← / → alone one AXIS step (1/30 s, the
        playback stopped), Ctrl 1 s, Shift a jump (5 s), Alt six jumps (30 s). A brick that carries
        the transport gives it ITS defaults as data (`preset`, the viewer : ← / → keep a jump),
        resolved by the rule of an override (`WamaKeys.resolve`)."""
        self.engine.eval('''
            globalThis.document = {addEventListener: function () {}, removeEventListener: function () {}};
            window.document = globalThis.document;
        ''' + _js('common/js/wama-keys.js'))
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 600}, opts));
            function keysOf(o) {
                var keys = axis.keys(o || {});
                return function (code, mods) {
                    axis.seek(100);
                    keys.handle(Object.assign({code: code, key: code, target: {}}, mods || {}));
                    return Math.round((axis.time() - 100) * 1000) / 1000;
                };
            }
            var d = keysOf(), r = {};
            r.alone = [d('ArrowRight'), d('ArrowLeft')];
            r.ctrl = d('ArrowRight', {ctrlKey: true});
            r.shift = d('ArrowRight', {shiftKey: true});
            r.alt = d('ArrowLeft', {altKey: true});
            axis.play(); d('ArrowRight'); r.stopped = !axis.playing();
            var p = keysOf({preset: {jump_back: ['ArrowLeft'], jump_forward: ['ArrowRight'],
                jump_back_far: ['Shift+ArrowLeft'], jump_forward_far: ['Shift+ArrowRight']}});
            r.preset = [p('ArrowRight'), p('ArrowRight', {shiftKey: true}), p('ArrowRight', {ctrlKey: true}),
                        p('ArrowRight', {altKey: true})];
            r.others = d('ArrowRight', {shiftKey: true});       // the preset is this transport's only
            return r;
        ''')
        self.assertEqual([0.033, -0.033], list(out['alone']), 'one step of the axis')
        self.assertEqual(1, out['ctrl'])
        self.assertEqual(5, out['shift'])
        self.assertEqual(-30, out['alt'])
        self.assertTrue(out['stopped'], 'a step stops the playback')
        self.assertEqual([5, 30, 1, 0], list(out['preset']),
                         '← / → a jump, Shift six, Ctrl from the defaults, Alt given to nothing')
        self.assertEqual(5, out['others'])

    def test_the_sound_of_the_axis_reaches_every_medium_and_each_keeps_its_share(self):
        """2026-11-15 (step 2 of the 12/11 map : what other players had and the common one lacked) —
        the volume and the mute of the AXIS go to every followed medium ; a medium that came muted
        stays so (the second video of Compare) and one that came quieter keeps its share ; nothing
        is set before anyone sets the sound ; a change made on the medium itself (native controls)
        is a command, the axis' own are not."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts));
            var a = fakeMedia(60), b = fakeMedia(60), seen = [];
            a.volume = 1; a.muted = false; b.volume = 0.5; b.muted = true;
            axis.attach(a); axis.attach(b);
            var untouched = [a.volume, a.muted, b.volume, b.muted];
            axis.subscribe(function (s) { if (s.reason === 'sound') seen.push([s.volume, s.muted]); });
            axis.setVolume(0.4);
            var set = [a.volume, a.muted, b.volume, b.muted];
            a.fire('volumechange');                           // the axis' own : no command
            var own = seen.length;
            axis.setMuted(true); var muted = [a.muted, b.muted, axis.muted()];
            axis.setVolume(0.8); var back = [a.muted, b.muted, axis.muted()];
            a.volume = 0.2; a.fire('volumechange');           // the user, on the medium
            var late = fakeMedia(60); late.volume = 1; late.muted = false; axis.attach(late);
            return {untouched: untouched, set: set, own: own, muted: muted, back: back,
                    command: [axis.volume(), b.volume, late.volume], seen: seen.length};
        ''')
        self.assertEqual([1, False, 0.5, True], out['untouched'], 'nothing is set before anyone asks')
        self.assertEqual([0.4, False, 0.2, True], out['set'], 'each medium keeps its share')
        self.assertEqual(1, out['own'], "the axis' own change is no command")
        self.assertEqual([True, True, True], out['muted'])
        self.assertEqual([False, True, False], out['back'], 'a volume above zero unmutes the axis only')
        self.assertEqual([0.2, 0.1, 0.2], out['command'],
                         'a change on the medium is a command ; a medium attached later follows')

    def test_the_history_icons_are_not_the_transport_ones(self):
        """2026-12-09, Fabien : « les icônes de Tout défaire et Tout refaire ne vont pas du tout, elles
        reprennent les sauts de passages ». The history icons are declared ONCE (`HISTORY_ICONS`,
        `wama-timeline.js`) and none is a glyph of the common transport (`wama-transport.js`)."""
        import re
        timeline = _js('common/js/wama-timeline.js')
        block = timeline[timeline.index('var HISTORY_ICONS = {'):]
        block = block[:block.index('};')]
        history = set(re.findall(r'fa-[a-z-]+', block)) - {'fa-flip-horizontal'}
        transport = set(re.findall(r'fa-[a-z-]+', _js('common/js/wama-transport.js')))
        self.assertTrue(history)
        self.assertEqual(set(), history & transport, 'a history icon is a transport icon')
        # …and nothing else in the timeline writes an undo/redo glyph by hand.
        self.assertNotIn("'fa-rotate-left'", timeline)
        # …nor the Actions brick of an edit page (2026-12-10) : it takes the declared icons.
        actions = _js('common/js/surfaces/brick-card-history.js')
        self.assertIn('Timeline.HISTORY_ICONS', actions)
        # …and the rule of its « ⋯ » is the one of a track's « ⋯ » (2026-12-21, one rule).
        self.assertIn('Timeline.historySteps(said)', actions)
        self.assertIn('historySteps(row.track.history)', timeline)
        self.assertEqual([], re.findall(r'fa-rotate-[a-z]+|fa-undo|fa-redo', actions))
        self.assertNotIn("'fa-rotate-right'", timeline)
        # …nor a page that writes its buttons by hand (the Studio, 2026-12-12) : the common history
        # dresses the buttons it serves with the declared icons.
        history_js = _js('common/js/wama-history.js')
        self.assertIn('WamaTimeline.HISTORY_ICONS', history_js)
        self.assertIn("dress(undoSelector, 'undo');", history_js)
        self.assertIn("dress(redoSelector, 'redo');", history_js)
        studio = (settings.BASE_DIR / 'wama' / 'studio' / 'templates' / 'studio' / 'index.html').read_text(encoding='utf-8')
        self.assertEqual([], re.findall(r'fa-rotate-[a-z]+|fa-undo|fa-redo', studio))

    def test_the_transport_shows_a_command_only_with_its_option(self):
        """Step 2 : previous / next step, stop, backward play, position slider, time left, volume
        and mute, position kept per element — each one an OPTION of the common transport
        (`wama-transport.js`) ; without them the bar is the one every page has today."""
        self.engine.eval(TRANSPORT_DOM + _js('common/js/wama-keys.js') + _js('common/js/wama-shuttle.js')
                         + _js('common/js/wama-setting-track.js') + _js('common/js/wama-transport.js'))
        out = self._eval('''
            var plain = element('div');
            window.WamaTransport.mount(plain, {axis: window.WamaAxis.create(Object.assign({duration: 60}, opts)),
                                               options: {}});
            store['wama.transport.position.page.7'] = '12.5';
            var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts)), m = fakeMedia(60);
            m.volume = 1; m.muted = false; axis.attach(m);
            var host = element('div');
            window.WamaTransport.mount(host, {axis: axis, key: 'page.7', options: {step: true, stop: true,
                reverse: true, position: true, remaining: true, volume: true, remember: true}});
            var r = {plain: names(plain), full: names(host), restored: axis.time()};
            r.clock = find(host, 'clock').textContent;
            find(host, 'step-fwd').fire('click'); r.step = Math.round((axis.time() - 12.5) * 1000) / 1000;
            var slider = find(host, 'position'); r.max = slider.max;
            slider.value = '30'; slider.fire('input'); r.dragged = axis.time(); slider.fire('change');
            axis.seek(31); r.follows = slider.value;
            find(host, 'reverse').fire('click'); r.reverse = [axis.playing(), axis.rate() < 0];
            find(host, 'stop').fire('click'); r.stop = [axis.playing(), axis.time(), axis.rate()];
            var volume = find(host, 'volume'); volume.value = '0.3'; volume.fire('input');
            r.volume = [axis.volume(), m.volume];
            find(host, 'mute').fire('click'); r.muted = [axis.muted(), m.muted, find(host, 'mute').icon.className];
            find(host, 'mute').fire('click'); r.unmuted = [axis.muted(), find(host, 'mute').icon.className];
            r.kept = store['wama.transport.position.page.7'];
            // Le TEMPS DU MONTAGE (2026-12-14) : sous une coupe, le compteur, la position et son
            // curseur disent le temps de ce qu'on regarde ; la bascule rend celui du fichier.
            var cutAxis = window.WamaAxis.create(Object.assign({duration: 60}, opts)), cutHost = element('div');
            window.WamaTransport.mount(cutHost, {axis: cutAxis, options: {position: true}});
            r.wholeBefore = find(cutHost, 'whole-file').hidden;
            cutAxis.setCut([[0, 10]]); cutAxis.seek(30);
            var cutSlider = find(cutHost, 'position');
            r.edited = [find(cutHost, 'whole-file').hidden, find(cutHost, 'clock').textContent,
                        cutSlider.max, cutSlider.value];
            cutSlider.value = '5'; cutSlider.fire('input'); r.slid = cutAxis.time(); cutSlider.fire('change');
            find(cutHost, 'whole-file').fire('click');
            r.whole = [cutAxis.wholeFile(), find(cutHost, 'clock').textContent, cutSlider.max];
            var thin = element('div');
            window.WamaTransport.mount(thin, {axis: window.WamaAxis.create(Object.assign({duration: 60}, opts)),
                                              options: {strip: true, position: true}});
            r.strip = [names(thin), thin.className.indexOf('wama-transport-strip') >= 0,
                       plain.className.indexOf('wama-transport-strip') >= 0];
            var T = window.WamaTransport, fast = element('div');
            var quick = window.WamaAxis.create(Object.assign({duration: 600}, opts));
            T.mount(fast, {axis: quick, options: {speed: 'slider'}});
            var knob = find(fast, 'speed-slider');
            r.ends = [T.rateAt(100), T.rateAt(-100), T.rateAt(0), T.rateAt(-1), T.MAX_RATE,
                      Math.max.apply(null, window.WamaShuttle.DEFAULT_LEVELS),
                      Math.min.apply(null, window.WamaShuttle.DEFAULT_LEVELS)];
            r.one = T.rateAt(Math.round(T.positionOf(1)));
            // J / K / L (2026-12-09) : from a stop, ×1 ; J from ×1 slows down (×0.75, ×0.5, ×0.25)
            // before stopping ; past the stop, ×1 backwards.
            var shuttle = window.WamaShuttle.create({apply: function () {}});
            r.shuttle = ['forward', 'forward', 'reverse', 'reverse', 'reverse', 'reverse', 'reverse',
                         'reverse', 'reverse', 'stop'].map(function (g) { shuttle[g](); return shuttle.speed(); });
            // GIVEN steps (the Lab player's) keep the next step from a stop, unless `startAt` says.
            var given = window.WamaShuttle.create({levels: [-2, -1, 0, 0.5, 1, 2], apply: function () {}});
            var started = window.WamaShuttle.create({levels: [-2, -1, 0, 0.5, 1, 2], startAt: 1,
                                                     apply: function () {}});
            r.given = [given, started].map(function (s) { s.forward(); return s.speed(); });
            knob.value = '100'; knob.fire('input'); r.forward = [quick.rate(), quick.speed()];
            knob.value = '-100'; knob.fire('input'); knob.fire('change');
            r.backward = [quick.rate(), quick.speed(), find(fast, 'speed-label').textContent];
            quick.setRate(2); r.followed = T.rateAt(Number(knob.value));
            knob.fire('dblclick'); r.reset = quick.rate();
            // Under a SPEED TRACK (2026-12-07) : the label says the played speed next to the chosen
            // one, and the slider stays on the CHOSEN one — touched, it does not take the played
            // speed for a choice (the track would apply once more at every gesture).
            quick.setSpeedTrack([{time: 0, value: 2, shape: 'hold'}]);
            r.tracked = [find(fast, 'speed-label').textContent, T.rateAt(Number(knob.value))];
            knob.fire('input'); knob.fire('change'); r.touched = [quick.speed(), quick.rate()];
            quick.setSpeedTrack([]);
            r.fastNames = names(fast);
            // La lecture EN BOUCLE (2026-11-26) : le bouton engage celle de l'axe et le dit.
            var cyc = window.WamaAxis.create(Object.assign({duration: 60}, opts)), ring = element('div');
            T.mount(ring, {axis: cyc, options: {}});
            var lb = find(ring, 'loop');
            r.loopButton = [[cyc.looping(), lb.getAttribute('aria-pressed')]];
            lb.fire('click');
            r.loopButton.push([cyc.looping(), lb.getAttribute('aria-pressed'), lb.classList.contains('active')]);
            cyc.setSelection([[1, 2], [5, 9]]); r.loopTitle = lb.title;
            lb.fire('click'); r.loopButton.push([cyc.looping(), lb.getAttribute('aria-pressed')]);
            r.loopButton.push(lb.classList.contains('active'));
            var bare = element('div');
            T.mount(bare, {axis: window.WamaAxis.create(Object.assign({duration: 60}, opts)),
                           options: {loop: false}});
            r.noLoop = names(bare);
            // `keys: false` (2026-11-16) : a host that gives the keys itself (the viewer, a layer)
            // mounts a transport that does not register a magneto on the page.
            var scopes = [], register = window.WamaKeys.register;
            window.WamaKeys.register = function (o) { scopes.push(o.scope); return register(o); };
            T.mount(element('div'), {axis: window.WamaAxis.create(Object.assign({duration: 60}, opts)),
                                     keys: false, options: {strip: true}});
            r.quiet = scopes.slice();
            T.mount(element('div'), {axis: window.WamaAxis.create(Object.assign({duration: 60}, opts)),
                                     options: {strip: true}});
            r.loud = scopes.slice(r.quiet.length);
            window.WamaKeys.register = register;
            // The speed of a VIDEO PLAYER (2026-12-14, Fabien : « un slider et des boutons comme dans
            // youtube […] le choix fin + les états ») : the button opens its panel, built at its first
            // opening — − / value / +, the fine slider over the bounds of the common setting, the states.
            var vp = window.WamaAxis.create(Object.assign({duration: 60}, opts)), vh = element('div');
            T.mount(vh, {axis: vp, options: {}});
            r.closed = names(vh).filter(function (n) { return n.indexOf('rate') === 0; });
            find(vh, 'rate').fire('click');
            r.panel = names(vh).filter(function (n) { return n.indexOf('rate') === 0; });
            var knob2 = find(vh, 'rate-fine');
            knob2.value = '0'; knob2.fire('input'); knob2.fire('change');
            r.fineLow = [vp.speed(), find(vh, 'rate').textContent];
            knob2.value = String(T.FINE_SPAN); knob2.fire('input'); knob2.fire('change');
            r.fineHigh = [vp.speed(), find(vh, 'rate').textContent];
            knob2.value = String(Math.round(T.finePositionOf(1))); knob2.fire('input'); knob2.fire('change');
            r.fineOne = vp.speed();
            find(vh, 'rate-up').fire('click'); find(vh, 'rate-up').fire('click'); r.up = vp.speed();
            ['rate-down', 'rate-down', 'rate-down'].forEach(function (n) { find(vh, n).fire('click'); });
            r.down = vp.speed();
            var states = [];
            (function walk(n) {
                if (n.attrs && n.attrs['data-transport'] === 'rate-preset') states.push(n);
                (n.children || []).forEach(walk);
            })(vh);
            r.states = states.map(function (b) { return Number(b.attrs['data-rate']); });
            states[states.length - 1].fire('click');
            r.state = [vp.speed(), find(vh, 'rate-value').textContent, knob2.value];
            r.active = states.filter(function (b) { return b.classList.contains('active'); })
                .map(function (b) { return b.attrs['data-rate']; });
            r.nudges = [T.nudged(1, 1), T.nudged(1.1, 1), T.nudged(1, -1), T.nudged(0.01, -1),
                        T.nudged(100, 1), T.nudged(0.012, 1)];
            return r;
        ''')
        self.assertEqual(['brick'], out['quiet'], 'keys: false — no magneto registered on the page')
        self.assertEqual(['page', 'brick'], out['loud'], 'by default the transport registers its keys')
        self.assertEqual(['start', 'skip-back', 'play', 'skip-fwd', 'loop', 'whole-file', 'rate', 'clock'],
                         out['plain'], 'no option : the bar of today, and the loop on every '
                                       'transport (Fabien, 2026-11-26 : « ça servira partout »)')
        self.assertEqual(['start', 'skip-back', 'step-back', 'reverse', 'stop', 'play', 'step-fwd',
                          'skip-fwd', 'loop', 'whole-file', 'rate', 'position', 'clock', 'mute', 'volume'],
                         out['full'])
        self.assertEqual(12.5, out['restored'], 'the position kept for this element is taken back')
        self.assertIn('−0:47', out['clock'], 'the time left')
        self.assertEqual(0.033, out['step'])
        self.assertEqual('60', out['max'])
        self.assertEqual(30, out['dragged'], 'dragging the slider goes there')
        self.assertEqual('31', out['follows'], 'released, the slider follows the axis again')
        self.assertEqual([True, True], out['reverse'])
        self.assertEqual([False, 0, 1], out['stop'], 'stop : paused, back at the start, shuttle given back')
        self.assertEqual([0.3, 0.3], out['volume'])
        self.assertEqual([True, True, 'fas fa-volume-xmark'], out['muted'])
        self.assertEqual([False, 'fas fa-volume-high'], out['unmuted'])
        self.assertEqual('12.5', out['kept'], 'kept at most every two seconds')
        self.assertTrue(out['wholeBefore'], 'no cut : no time of the montage to toggle')
        hidden, clock, top, at = out['edited']
        self.assertEqual((False, '50', '20'), (hidden, top, at), '30 s of the file, 10 s masked')
        self.assertTrue(clock.startswith('0:20') and clock.endswith('/ 0:50'), clock)
        self.assertEqual(15, out['slid'], '5 s of the montage : 15 s of the file')
        self.assertTrue(out['whole'][0])
        self.assertTrue(out['whole'][1].endswith('/ 1:00'), out['whole'][1])
        self.assertEqual('60', out['whole'][2], 'the whole file')
        self.assertEqual([['play', 'loop', 'whole-file', 'rate', 'position', 'clock'], True, False], out['strip'],
                         'the thin strip : one narrow line, no start nor jump button')
        # Continuous speed (2026-11-16) : a signed logarithmic slider, the SAME maximum both ways,
        # and the one of the shuttle notches.
        self.assertEqual([32, -32, 0.25, -0.25, 32, 32, -32], out['ends'])
        self.assertEqual([1, 1.25, 1, 0.75, 0.5, 0.25, 0, -1, -1.25, 0], out['shuttle'],
                         'J / K / L : a stop starts at ×1, slowing down passes the slow steps')
        self.assertEqual([0.5, 1], out['given'], 'given steps keep their next one, unless startAt')
        self.assertEqual(1, out['one'])
        self.assertEqual([32, 32], out['forward'], 'forward : it becomes the chosen speed')
        self.assertEqual([-32, 32, '◀◀ 32×'], out['backward'], 'backward : a rate, said as such')
        self.assertEqual(2, out['followed'], 'the slider follows a rate set elsewhere')
        self.assertEqual(1, out['reset'])
        self.assertEqual(['1.0× → 2.0×', 1], out['tracked'], 'the played speed is said, the slider keeps the chosen')
        self.assertEqual([1, 2], out['touched'], 'touching the slider does not compound the track')
        self.assertEqual(['start', 'skip-back', 'play', 'skip-fwd', 'loop', 'whole-file', 'speed-slider',
                          'speed-label', 'clock'], out['fastNames'])
        self.assertEqual([[False, 'false'], [True, 'true', True], [False, 'false'], False],
                         out['loopButton'], 'the button drives the loop of the axis and says it')
        self.assertIn('2 plages', out['loopTitle'], 'and what it walks : the selection')
        self.assertNotIn('loop', out['noLoop'], '`loop: false` takes it away')
        self.assertEqual(['rate'], out['closed'], 'the panel is built at its first opening')
        self.assertEqual(['rate', 'rate-down', 'rate-value', 'rate-up', 'rate-fine'] + ['rate-preset'] * 7,
                         out['panel'])
        self.assertEqual([0.01, '0.01×'], out['fineLow'], 'the fine slider reaches 1/100…')
        self.assertEqual([100, '100×'], out['fineHigh'], '…and 100, the bounds of the common setting')
        self.assertEqual(1, out['fineOne'], '×1 in the middle of a logarithmic slider')
        self.assertEqual([1.2, 0.95], [out['up'], out['down']], '− / + : 5 %, on a readable number')
        self.assertEqual([0.5, 0.75, 1, 1.25, 1.5, 1.75, 2], out['states'])
        self.assertEqual([2, '2.0×', '575'], out['state'], 'a state is chosen, the slider follows')
        self.assertEqual(['2'], out['active'], 'and the chosen state is shown')
        self.assertEqual([1.1, 1.2, 0.95, 0.01, 100, 0.013], out['nudges'],
                         'a step always moves, stays in the bounds')

class MetronomeTest(SimpleTestCase):
    """The METRONOME (2026-12-05, Fabien : « un métronome accessible partout où il y a de la
    lecture » ; « Tempo réglable » ; « avec un tap tempo pour simplifier le réglage ») — the beats of
    the AXIS (a grid a view poses, else the tempo set), heard by a view (`wama-metronome.js`) whose
    button sits on every transport, like the loop."""

    SETUP = AxisTest.SETUP
    _eval = AxisTest._eval

    def setUp(self):
        AxisTest.setUp(self)
        self.engine.eval(TRANSPORT_DOM + _js('common/js/wama-keys.js') + _js('common/js/wama-shuttle.js')
                         + _js('common/js/wama-metronome.js') + _js('common/js/wama-transport.js') + '''
            function fakeAudio() {
                var ac = {currentTime: 0, state: 'running', clicks: [], destination: {}};
                ac.createGain = function () {
                    var g = {gain: {setValueAtTime: function (v, at) { g.level = v; },
                                    exponentialRampToValueAtTime: function () {}},
                             connect: function () {}};
                    return g;
                };
                ac.createOscillator = function () {
                    var o = {frequency: {value: 0}, stopped: false,
                             connect: function (g) { o.gain = g; },
                             start: function (at) { ac.clicks.push(o); o.at = Math.round(at * 1000) / 1000; },
                             stop: function (at) { if (at === undefined) { o.stopped = true; o.stoppedAt = ac.currentTime; } }};
                    return o;
                };
                return ac;
            }
        ''')

    def test_the_axis_counts_the_tempo_set_unless_a_view_posed_its_grid(self):
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 3}, opts)), seen = [];
            axis.subscribe(function (s) { seen.push(s.reason + ':' + s.metronome + ':' + s.beatsFrom); });
            var plain = axis.beats(0, 10);
            axis.setTempo({bpm: 90, perBar: 3}); var set = axis.beats(1, 2.1);
            axis.setTempo({bpm: 1000, perBar: 40}); var bounded = axis.tempo();
            axis.setBeats([{t: 2.5, down: true}, 0.4, {t: -1}, {t: 'x'}], 'la partition');
            var grid = [axis.beats(0, 9), axis.beatsFrom()];
            axis.setBeats([{t: 7, down: true}], 'la partition « B »', 'b');
            var second = axis.beatsFrom(); axis.setBeats([], 'x', 'b'); var first = axis.beatsFrom();
            axis.setBeats([], 'la partition'); var back = [axis.beatsFrom(), axis.beats(0, 0.3).length];
            var keys = axis.keys({});
            var press = {code: 'KeyM', key: 'M', shiftKey: true, ctrlKey: false, altKey: false, metaKey: false,
                         target: {}, preventDefault: function () {}};
            var took = keys.handle(press), on = axis.metronome();
            keys.handle(press);
            return {plain: plain, set: set, bounded: bounded, grid: grid, back: back, took: took, on: on,
                    owners: [second, first],
                    off: axis.metronome(), seen: seen.slice(1)};
        ''')
        self.assertEqual([[0, True], [0.5, False], [1, False], [1.5, False], [2, True], [2.5, False], [3, False]],
                         [[b['t'], b['down']] for b in out['plain']],
                         '120 bpm, four beats a bar from 0, up to the end of the axis')
        self.assertEqual([[round(4 / 3, 6), False], [2, True]], [[round(b['t'], 6), b['down']] for b in out['set']])
        self.assertEqual({'bpm': 300, 'perBar': 12}, out['bounded'])
        self.assertEqual([[[0.4, False], [2.5, True]], 'la partition'],
                         [[[b['t'], b['down']] for b in out['grid'][0]], out['grid'][1]])
        self.assertEqual(['la partition « B »', 'la partition'], out['owners'],
                         'each view poses its grid under its key ; removing one gives the one before back')
        self.assertEqual(['', 2], out['back'], 'its own grid removed, the tempo set (300 bpm) is back')
        self.assertEqual([True, True, False], [out['took'], out['on'], out['off']], 'Shift+M, said by its character')
        self.assertIn('metronome:true:', out['seen'])
        self.assertIn('beats:false:la partition', out['seen'])

    def test_a_tapped_tempo_is_the_mean_gap_since_the_last_pause(self):
        out = self._eval('''
            var M = window.WamaMetronome, tap = M.tapper();
            return {even: M.tapTempo([0, 500, 1000, 1500]), one: M.tapTempo([100]),
                    paused: M.tapTempo([0, 300, 5000, 5600, 6200]),
                    steps: [tap(0), tap(600), tap(1200)]};
        ''')
        self.assertEqual(120, out['even'])
        self.assertIsNone(out['one'])
        self.assertEqual(100, out['paused'], 'a pause of more than two seconds starts the count again')
        self.assertEqual([None, 100, 100], out['steps'])

    def test_the_clicks_fall_on_the_beats_accented_on_the_first_and_follow_the_playback(self):
        out = self._eval('''
            var ac = fakeAudio();
            var axis = window.WamaAxis.create(Object.assign({duration: 30}, opts));
            window.WamaMetronome.forAxis(axis, {context: function () { return ac; }});
            var again = window.WamaMetronome.forAxis(axis) === window.WamaMetronome.forAxis(axis);
            axis.play(); step(100); var silent = ac.clicks.length;          // metronome off : nothing
            axis.pause(); axis.seek(0); axis.toggleMetronome(); axis.play();
            for (var i = 0; i < 80; i++) { ac.currentTime += 1 / 60; step(1000 / 60); }
            var heard = ac.clicks.map(function (o) { return [o.frequency.value > 1500, Math.round(o.at * 100) / 100]; });
            var future = ac.clicks.filter(function (o) { return o.at > ac.currentTime; }).length;
            axis.seek(10);
            var cancelled = ac.clicks.filter(function (o) { return o.stopped && o.at > ac.currentTime; }).length;
            var n = ac.clicks.length;
            axis.setMuted(true); step(1000 / 60); ac.currentTime += 1 / 60; step(1000 / 60);
            var muted = ac.clicks.length;
            axis.pause();
            return {again: again, silent: silent, heard: heard, n: n, future: future, cancelled: cancelled, muted: muted};
        ''')
        self.assertTrue(out['again'], 'one metronome per axis')
        self.assertEqual(0, out['silent'])
        heard = out['heard']
        self.assertEqual([True, False, False], [h[0] for h in heard[:3]], 'the first beat of a bar is accented')
        self.assertEqual([0.0, 0.5, 1.0], [h[1] for h in heard[:3]], 'scheduled on the clock of sound, ahead')
        self.assertTrue(all(b[1] - a[1] > 0.4 for a, b in zip(heard, heard[1:])), 'no beat heard twice')
        self.assertGreaterEqual(out['future'], 1, 'a beat was scheduled ahead of the clock')
        self.assertEqual(out['future'], out['cancelled'], 'a jump cancels what was scheduled beyond it')
        self.assertEqual(out['n'], out['muted'], 'a muted axis clicks no more')

    def test_a_cut_skipped_inside_a_beat_moves_the_clicks_that_follow(self):
        out = self._eval('''
            var ac = fakeAudio(), shared = 0;
            window.WamaApp = {audioContext: function () { shared++; return ac; }};
            var axis = window.WamaAxis.create(Object.assign({duration: 30}, opts));
            window.WamaMetronome.forAxis(axis, {now: opts.now});
            axis.setCut([[0.8, 0.95]]); axis.toggleMetronome(); axis.play();
            for (var i = 0; i < 70; i++) { ac.currentTime += 1 / 60; step(1000 / 60); }
            var live = ac.clicks.filter(function (o) { return !o.stopped || o.at <= o.stoppedAt; })  // heard,
                .map(function (o) { return Math.round(o.at * 100) / 100; });     // read before the pause
            axis.pause();
            return {shared: shared > 0, live: live};
        ''')
        self.assertTrue(out['shared'], "the page's one audio context (`WamaApp.audioContext`)")
        # Beats at 0, 0.5, then 1.0 of the axis, programmed ahead before the cut [0.8, 0.95] is crossed :
        # it brings 1.0 to ~0.85 s of real time, not 1.0.
        self.assertEqual([0.0, 0.5], out['live'][:2])
        self.assertTrue(0.8 <= out['live'][2] <= 0.9, out['live'])

    def test_a_score_posed_again_while_a_click_sounds_lets_it_end(self):
        """The score view poses its grid again at each poll of the server : the click that sounds
        ends, the ones not yet begun are programmed again — none cut, none heard twice."""
        out = self._eval('''
            var ac = fakeAudio(), grid = [{t: 0, down: true}, {t: 0.5}, {t: 1}, {t: 1.5}];
            var axis = window.WamaAxis.create(Object.assign({duration: 30}, opts));
            window.WamaMetronome.forAxis(axis, {context: function () { return ac; }, now: opts.now});
            axis.setBeats(grid, 'la partition'); axis.toggleMetronome(); axis.play();
            for (var i = 0; i < 31; i++) { ac.currentTime += 1 / 60; step(1000 / 60); }
            var ringing = ac.clicks.filter(function (o) { return o.at <= ac.currentTime && o.at + 0.04 > ac.currentTime; });
            axis.setBeats(grid, 'la partition');
            var cut = ringing.filter(function (o) { return o.stopped; }).length;
            for (var j = 0; j < 60; j++) { ac.currentTime += 1 / 60; step(1000 / 60); }
            var heard = ac.clicks.filter(function (o) { return !o.stopped || o.at <= o.stoppedAt; })
                .map(function (o) { return Math.round(o.at * 100) / 100; });
            axis.pause();
            return {ringing: ringing.length, cut: cut, heard: heard};
        ''')
        self.assertEqual(1, out['ringing'], 'the beat at 0.5 sounds when the score is posed again')
        self.assertEqual(0, out['cut'])
        self.assertEqual([0.0, 0.5, 1.0, 1.5], out['heard'])

    def test_every_transport_has_the_button_and_shows_the_tempo_only_without_a_grid(self):
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts)), host = element('div');
            window.WamaTransport.mount(host, {axis: axis, options: {}});
            var btn = find(host, 'metronome'), box = find(host, 'tempo');
            var r = {names: names(host), hidden: [box.hidden]};
            btn.fire('click'); r.hidden.push(box.hidden); r.on = [axis.metronome(), btn.getAttribute('aria-pressed')];
            var t0 = 0; window.performance = {now: function () { return t0; }};
            find(host, 'tap').fire('click'); t0 = 750; find(host, 'tap').fire('click');
            r.tapped = axis.tempo().bpm;
            var bpm = find(host, 'bpm'); bpm.value = '66'; bpm.fire('change');
            var per = find(host, 'per-bar'); per.value = '3'; per.fire('change');
            r.set = axis.tempo();
            axis.setBeats([{t: 1, down: true}], 'la partition');
            r.hidden.push(box.hidden); r.title = btn.title;
            var bare = element('div');
            window.WamaTransport.mount(bare, {axis: window.WamaAxis.create(Object.assign({duration: 60}, opts)),
                                              options: {metronome: false}});
            r.bare = names(bare);
            return r;
        ''')
        self.assertIn('metronome', out['names'])
        self.assertEqual([True, False, True], out['hidden'],
                         'the tempo set shows while it beats without a grid, not over a grid')
        self.assertEqual([True, 'true'], out['on'])
        self.assertEqual(80, out['tapped'], 'two taps 750 ms apart : 80 bpm')
        self.assertEqual({'bpm': 66, 'perBar': 3}, out['set'])
        self.assertIn('la partition', out['title'])
        self.assertNotIn('metronome', out['bare'])
        self.assertNotIn('tempo', out['bare'])

    def test_the_button_shows_for_music_only_or_while_it_beats(self):
        """2026-12-09, Fabien : « ne l'afficher que pour ce qui est musical […] on le masque plutôt
        que le désactiver ». Music is what WAMA knows the beats of — a grid a view poses on the axis
        (a score, the measures of an analysed song) ; a metronome that beats stays to be stopped."""
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts)), host = element('div');
            window.WamaTransport.mount(host, {axis: axis, options: {}});
            var btn = find(host, 'metronome'), M = window.WamaMetronome, r = {btn: [], offered: []};
            var menu = M.menu(axis, {attr: 'data-z', name: 'm'});
            function seen() { r.btn.push(btn.hidden); r.offered.push(M.offered(axis)); r.menu = (r.menu || []).concat([menu.hidden]); }
            seen();                                                         // speech, a plain medium
            axis.setBeats([{t: 0, down: true}, {t: 0.5}], 'la partition'); seen();
            axis.toggleMetronome(); axis.setBeats(null, '', 'la partition'); seen();   // beating : stays
            axis.toggleMetronome(); seen();                                 // stopped, no music : hidden
            r.icon = [btn.innerHTML, menu.children[0].innerHTML].map(function (h) {
                return String(h).indexOf('wama-metronome-icon') >= 0 && String(h).indexOf('fa-drum') < 0; });
            return r;
        ''')
        self.assertEqual([True, True], out['icon'], 'a metronome, declared once by its brick — not a drum')
        self.assertEqual([True, False, False, True], out['btn'])
        self.assertEqual([False, True, True, False], out['offered'])
        self.assertEqual([True, False, False, True], out['menu'], 'the drum of a time zone follows the same rule')

    PRESS = '''
        function press(code, key, mods) {
            mods = mods || {};
            return {code: code, key: key, shiftKey: !!mods.shift, ctrlKey: false, altKey: !!mods.alt,
                    metaKey: false, target: {}, preventDefault: function () {}};
        }
    '''

    def test_the_tempo_target_moves_the_speed_by_beats_per_minute_and_can_hold_every_bar(self):
        """The TEMPO TARGET (2026-12-05, Fabien : « ajuster la vitesse de lecture à partir d'une
        consigne de tempo » ; keys of proposal A, « l'équivalent [de J/K/L] pour le contrôle du
        tempo » ; « a par défaut et b en option ») : U / O one bpm, Shift five, I the original
        tempo, Alt+I a target held at every bar ; one per cent of speed while no tempo is known."""
        out = self._eval(self.PRESS + '''
            var axis = window.WamaAxis.create(Object.assign({duration: 6}, opts)), keys = axis.keys({});
            var r = {unknown: axis.tempoTarget().bpm};
            keys.handle(press('KeyO', 'o')); r.percent = [axis.speed()];
            keys.handle(press('KeyU', 'U', {shift: true})); r.percent.push(axis.speed());
            keys.handle(press('KeyI', 'i')); r.percent.push(axis.speed());
            // Bars of 2 s, 1 s, 2 s, four beats each : 120, 240, 120 bpm — CALIBRATED on what one hears.
            var grid = [0, 0.5, 1, 1.5, 2, 2.25, 2.5, 2.75, 3, 3.5, 4, 4.5, 5].map(function (t, i) {
                return i % 4 === 0 ? {t: t, down: true, bar: i / 4 + 1} : {t: t}; });
            axis.setBeats(grid, 'la partition', 'p', true); axis.seek(0.6);
            r.source = axis.tempoTarget();
            keys.handle(press('KeyO', 'o')); r.ratio = [[axis.speed(), axis.tempoTarget().bpm]];
            keys.handle(press('KeyO', 'O', {shift: true})); r.ratio.push([axis.speed(), axis.tempoTarget().bpm]);
            keys.handle(press('KeyI', 'i')); r.ratio.push([axis.speed(), axis.tempoTarget().bpm]);
            keys.handle(press('KeyI', 'i', {alt: true}));
            r.entered = [axis.tempoMode(), axis.tempoTarget().bpm, axis.speed()];
            keys.handle(press('KeyO', 'O', {shift: true})); r.bars = [[axis.tempoTarget().bpm, axis.speed()]];
            axis.seek(2.1); r.bars.push([axis.tempoTarget().bpm, axis.speed()]);
            axis.seek(2.9); axis.play(); step(300);
            r.bars.push([axis.time() > 3, axis.speed(), axis.rate()]);
            axis.pause();
            keys.handle(press('KeyI', 'i', {alt: true})); r.left = [axis.tempoMode(), axis.speed()];
            keys.handle(press('KeyI', 'i')); r.left.push(axis.speed());
            // I in the bar mode : the original tempo is the proportion again, nothing held (2026-12-06).
            keys.handle(press('KeyI', 'i', {alt: true})); keys.handle(press('KeyI', 'i'));
            r.reset = [axis.tempoMode(), axis.speed()];
            // As slow as a bar can play and no slower : a quarter of ITS tempo (2026-12-06).
            axis.seek(0.6); keys.handle(press('KeyI', 'i', {alt: true}));
            for (var u = 0; u < 25; u++) keys.handle(press('KeyU', 'U', {shift: true}));
            r.floor = [axis.tempoTarget().bpm, axis.speed()];
            axis.seek(2.1); r.floor.push(axis.tempoTarget().bpm, axis.speed());
            // There, U cannot go lower : the target held for the other bars stays (2026-12-06).
            keys.handle(press('KeyU', 'u')); axis.seek(0.6); r.floor.push(axis.tempoTarget().bpm);
            // A grid at the written tempo posed over the heard one : each bar keeps the beats of
            // the grid that gives it (2026-12-06).
            keys.handle(press('KeyI', 'i')); axis.seek(0.6); keys.handle(press('KeyI', 'i', {alt: true}));
            var written = [];
            for (var w = 0; w < 24; w++) written.push(w * 0.25);
            axis.setBeats(written, 'au tempo écrit', 'w');
            r.over = [axis.tempoTarget().bpm, axis.speed()];
            // In proportion too : the original tempo shown is the heard one (2026-12-06, Fabien :
            // « aligne le tempo affiché sur la grille entendue ») — the metronome beats the last posed.
            keys.handle(press('KeyI', 'i'));
            r.over.push(axis.tempoTarget().source, axis.tempoTarget().bpm, axis.beatsFrom());
            // A heard grid WITHOUT bar lines gives its tempo too : the tempo needs beats only
            // (second reviewer of 2026-12-06).
            axis.setBeats(null, '', 'w'); axis.setBeats(null, '', 'p');
            axis.setBeats([0, 0.5, 1, 1.5, 2, 2.5, 3], 'entendu sans mesures', 'q', true);
            axis.setBeats(written, 'au tempo écrit', 'w');
            r.plain = [axis.tempoTarget().source, axis.beatsFrom()];
            axis.setBeats(null, '', 'q');
            axis.setBeats(null, '', 'w');
            // A MASKED bar is absent from the heard grid : the bar before keeps the tempo of its own
            // beats (2026-12-06, Fabien : « corrige la mesure masquée ») — read up to the next bar
            // line, it was halved ; and the last bar has its own tempo.
            axis.setBeats([0, 0.5, 1, 1.5, 4, 4.5, 5, 5.5].map(function (t, i) {
                return i % 4 === 0 ? {t: t, down: true} : {t: t}; }), 'une mesure masquée', 'm', true);
            axis.seek(1); keys.handle(press('KeyI', 'i', {alt: true}));
            r.masked = [axis.speed()];
            keys.handle(press('KeyO', 'o')); r.masked.push(axis.speed());
            axis.seek(5.2); r.masked.push(axis.speed());
            keys.handle(press('KeyI', 'i')); axis.setBeats(null, '', 'm');
            var tapped = 0, tapping = axis.keys({tap: function () { tapped++; }});
            r.tap = [tapping.handle(press('KeyT', 't')), tapped, keys.handle(press('KeyT', 't'))];
            var Metronome = window.WamaMetronome; window.WamaMetronome = undefined;
            r.tap.push(keys.handle(press('KeyT', 't'))); window.WamaMetronome = Metronome;
            return r;
        ''')
        self.assertIsNone(out['unknown'], 'the 120 bpm of a new axis say nothing of the piece')
        self.assertEqual([1.01, 0.96, 1], out['percent'], 'no tempo known : one (five) per cent of speed')
        self.assertEqual(120, out['source']['source'], 'the local tempo : the median gap of the beats around')
        self.assertEqual([[1.0083, 121], [1.05, 126], [1, 120]], out['ratio'],
                         'in proportion : the speed that makes the target move by one (five) bpm')
        self.assertEqual(['bar', 120, 1], out['entered'], 'entering the bar mode keeps the target one hears')
        self.assertEqual([125, 1.0417], out['bars'][0], 'the bar of 120 bpm played at 125')
        self.assertEqual([125, 0.5208], out['bars'][1], 'the bar of 240 bpm played at 125 too')
        self.assertEqual([True, 1.0417, 1.0417], out['bars'][2], 'crossing a bar line, its speed at once')
        self.assertEqual(['ratio', 1.0417], out['left'][:2], 'back in proportion : the speed of the moment')
        self.assertEqual(1, out['left'][2], 'I : the original tempo')
        self.assertEqual(['ratio', 1], out['reset'], 'I in the bar mode : back in proportion, at ×1')
        self.assertEqual([30, 0.25, 60, 0.25, 30], out['floor'],
                         'the target says what is played : a quarter of 120 bpm, then of 240 ; '
                         'U where it cannot go lower leaves the target held for the others')
        self.assertEqual([120, 1], out['over'][:2], 'the bar of 120 bpm counts its four beats, not the eight written')
        self.assertEqual([120, 120, 'au tempo écrit'], out['over'][2:],
                         'in proportion the tempo shown is the heard one ; the metronome beats the last posed')
        self.assertEqual([120, 'au tempo écrit'], out['plain'],
                         'a heard grid without bar lines still gives the tempo shown')
        self.assertEqual([1, 1.0083, 1.0083], out['masked'],
                         'the bar before a masked one, and the last, at the tempo of their own beats')
        self.assertEqual([True, 1, True, False], out['tap'],
                         "T taps through the tap it is given, else the axis' metronome, none without one")

    def test_the_t_key_and_the_tap_button_share_one_sequence_and_the_transport_says_the_target(self):
        out = self._eval(self.PRESS + '''
            var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts)), host = element('div');
            window.WamaTransport.mount(host, {axis: axis, options: {}});
            var badge = find(host, 'tempo-target'), r = {hidden: [badge.hidden]};
            // The keys of a bare magneto — the viewer's, which passes no `tap` (2026-12-06).
            var keys = axis.keys({});
            var t0 = 0; window.performance = {now: function () { return t0; }};
            find(host, 'tap').fire('click'); t0 = 750; r.shared = keys.handle(press('KeyT', 't'));
            r.tapped = axis.tempo().bpm;
            r.hidden.push(badge.hidden); r.text = [badge.textContent];
            keys.handle(press('KeyO', 'o')); r.text.push(badge.textContent);
            keys.handle(press('KeyI', 'i', {alt: true})); r.text.push(badge.textContent);
            r.title = badge.title;
            keys.handle(press('KeyI', 'i')); r.text.push(badge.textContent);
            return r;
        ''')
        self.assertEqual([True, False], out['hidden'], 'shown once the tempo of the piece is known')
        self.assertTrue(out['shared'], 'the T key of any magneto, the viewer’s included : taken')
        self.assertEqual(80, out['tapped'], 'a click then a key, 750 ms apart : 80 bpm')
        # The names of the modes, chosen by Fabien (2026-12-06 : « proportion » was ambiguous).
        self.assertEqual(['♩ 80 bpm · vitesse fixe', '♩ 81 bpm · vitesse fixe', '♩ 81 bpm · tempo fixe',
                          '♩ 80 bpm · vitesse fixe'], out['text'],
                         'I : the original tempo, at a fixed speed again')
        self.assertIn('tenue à chaque mesure', out['title'])

    def test_in_music_the_comma_and_the_period_go_by_a_beat_and_with_alt_by_a_bar(self):
        """The step PROPER to the medium (`WAMA_VOLETS §3-ter` ; 2026-12-06, Fabien : « on reste sur
        ta recommandation ») : once a view posed the beats of what plays, `,` / `.` go by one BEAT and
        Alt by one BAR ; two neighbouring KEYS without Shift — `,` / `;` on AZERTY, where the period
        takes Shift (« je parle des touches, pas des symboles ») ; the parts stay
        with Alt+↑/↓ of the segment list. Without beats : the frame step, and Alt+, / Alt+. are
        nobody's."""
        out = self._eval(self.PRESS + '''
            var axis = window.WamaAxis.create(Object.assign({duration: 10}, opts)), keys = axis.keys({});
            axis.cadence(25);
            function at() { return Math.round(axis.time() * 1000) / 1000; }
            var r = {};
            axis.seek(1.2); keys.handle(press('Period', '.')); r.plain = [at()];
            r.plain.push(keys.handle(press('Period', '.', {alt: true})), at());
            var grid = [1, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5].map(function (t, i) {
                return i % 4 === 0 ? {t: t, down: true} : {t: t}; });
            axis.setBeats(grid, 'la partition', 'p', true);
            axis.seek(1.2); axis.play();
            keys.handle(press('Period', '.')); r.beats = [at(), axis.playing()];
            keys.handle(press('Period', '.')); r.beats.push(at());
            keys.handle(press('Comma', ',')); r.beats.push(at());
            keys.handle(press('Comma', ',')); r.beats.push(at());
            keys.handle(press('Comma', ',')); r.beats.push(at());
            axis.seek(1.5);
            r.bars = [keys.handle(press('Period', '.', {alt: true})), at()];
            keys.handle(press('Period', '.', {alt: true})); r.bars.push(at());
            r.bars.push(keys.handle(press('Period', '.', {alt: true})), at());
            axis.seek(3.2); keys.handle(press('Comma', ',', {alt: true})); r.bars.push(at());
            axis.seek(5); keys.handle(press('Period', '.')); r.past = at();
            // AZERTY : the KEYS `,` and `;`, side by side, without Shift (2026-12-06, Fabien).
            axis.seek(1.5); keys.handle(press('Comma', ';')); r.azerty = [at()];
            keys.handle(press('KeyM', ',')); r.azerty.push(at());
            r.azerty.push(keys.handle(press('Comma', ';', {alt: true})), at());
            keys.handle(press('KeyM', ',', {alt: true})); r.azerty.push(at());
            axis.setBeats(null, '', 'p'); axis.seek(2.2); keys.handle(press('Period', '.')); r.removed = at();
            return r;
        ''')
        self.assertEqual([1.24, False, 1.24], out['plain'],
                         'no beats posed : a frame (25 i/s), and Alt+. is nobody’s')
        self.assertEqual([1.5, False, 2, 1.5, 1, 0.96], out['beats'],
                         'beats posed : one beat, the axis stopped ; before the first one, a frame again')
        self.assertEqual([True, 3, 5, False, 5, 3], out['bars'],
                         'Alt : to the first beat of the next (previous) bar ; none left, nothing moves')
        self.assertEqual(5.04, out['past'], 'past the last beat posed : the frame step')
        self.assertEqual([2, 1.5, True, 3, 1], out['azerty'],
                         'AZERTY : `;` a beat on, `,` a beat back, Alt a bar — no Shift anywhere')
        self.assertEqual(2.24, out['removed'], 'the grid withdrawn : the frame step again')

    def test_a_score_gives_its_beats_from_its_bar_marks_else_from_its_written_tempo(self):
        self.engine.eval(_js('common/js/wama-score.js'))
        out = self._eval('''
            var S = window.WamaScore;
            var abc = 'X:1\\nM:3/4\\nL:1/8\\nQ:1/4=120\\nK:C\\n% wama-sync: 0:1.0 1500:2.2 3000:3.4\\nc2 d2 e2|';
            // A meter that changes : a bar of 1/4 (500 ms written) then one of 3/4.
            var changed = 'X:1\\nM:3/4\\nQ:1/4=120\\nK:C\\n% wama-sync: 0:0.0 500:0.6 2000:2.4\\n[M:1/4]c|[M:3/4]c3|';
            return {marks: S.beatsOf(abc, {pairs: S.syncOf(abc), marks: true}),
                    changed: S.beatsOf(changed, {pairs: S.syncOf(changed), marks: true}),
                    written: S.beatsOf('X:1\\nM:C|\\nQ:1/4=60\\nK:C\\nc4|', {endMs: 3000}),
                    meters: [S.meterOf('M:C'), S.meterOf('M:6/8'), S.meterOf('K:C')]};
        ''')
        self.assertEqual([[1.0, True], [1.4, False], [1.8, False], [2.2, True], [2.6, False], [3.0, False]],
                         [[round(b['t'], 6), b['down']] for b in out['marks']],
                         'each bar between two marks shares into its beats ; the last mark ends the music')
        self.assertEqual([[0.0, True], [0.6, True], [1.2, False], [1.8, False]],
                         [[round(b['t'], 6), b['down']] for b in out['changed']],
                         'a bar has the beats of its WRITTEN length')
        self.assertEqual([[0, True], [2, False]], [[b['t'], b['down']] for b in out['written']],
                         'C| is 2/2 : a half note a beat, at the written tempo')
        self.assertEqual([[4, 4], [6, 8], [4, 4]], out['meters'])

    def test_the_measures_track_of_an_audio_becomes_the_heard_grid(self):
        """2026-12-06 : an AUDIO without a score — the measures track of its analysis (`bars`,
        `catalog/marks.py`), read by its time zone, posed on the axis as HEARD. Each measure in its
        beats : the ones the analysis heard (`beats` — a two-beat pickup in 4/4 has two), else the
        top of the meter of a whole measure (its tempo measured), else its length on the beat of the
        nearest whole measure, the rule of a score ; its rank one less than its number (a pickup is
        measure 1) ; a masked mark gives none ; a measure with no end, its downbeat."""
        self.engine.eval(_js('common/js/wama-time-zone.js'))
        out = self._eval('''
            var axis = window.WamaAxis.create(Object.assign({duration: 9}, opts));
            function grid(marks) {
                return window.WamaAxis.barBeats(window.WamaTimeZone.barsOf(marks.map(function (m, i) {
                    return {rank: i, mark: m}; })));
            }
            // As the analysis writes them : the pickup's meter is the one of its first beat.
            var heard = grid([{start: 0.4, end: 1.0, number: 1, meter: '4/4', tempo: null, beats: 2},
                              {start: 1.0, end: 3.0, number: 2, meter: '4/4', tempo: 120, beats: 4},
                              {start: 3.0, end: 5.0, number: 3, meter: '4/4', tempo: 120, masked: true},
                              {start: 5.0, end: null, number: 4, meter: '4/4', tempo: null}]);
            axis.setBeats(heard, 'les mesures « Mesures »', 'time-zone:measures', true);
            var measures = axis.measures('b');
            // An analysis that did not count them : a whole measure by its meter, the others by the
            // beat of the nearest whole measure.
            var older = grid([{start: 0.4, end: 1.0, number: 1, meter: '4/4', tempo: null},
                              {start: 1.0, end: 3.0, number: 2, meter: '4/4', tempo: 120},
                              {start: 3.0, end: 4.5, number: 3, meter: '4/4', tempo: null}]);
            axis.setBeats(null, '', 'time-zone:measures');
            return {heard: heard, measures: measures, older: older, gone: axis.measures('b')};
        ''')
        self.assertEqual([{'t': 0.4, 'down': True, 'bar': 0}, {'t': 0.7, 'down': False},
                          {'t': 1.0, 'down': True, 'bar': 1}, {'t': 1.5, 'down': False},
                          {'t': 2.0, 'down': False}, {'t': 2.5, 'down': False},
                          {'t': 5.0, 'down': True, 'bar': 3}], out['heard'])
        self.assertEqual({'from': 'les mesures « Mesures »', 'times': [0.4, 1.0, 5.0], 'bars': [0, 1, 3]},
                         out['measures'], 'the measures of a heard audio, by their written rank')
        self.assertEqual([0.4, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0], [b['t'] for b in out['older']],
                         'the pickup (0.6 s : one beat of 0.5 s) and the last measure (1.5 s : three) '
                         'on the beat of their whole neighbour')
        self.assertIsNone(out['gone'], 'the zone that stops showing them takes them off the axis')

    def test_a_score_lands_measure_by_measure_on_the_measures_another_view_hears(self):
        """2026-12-05 (Fabien : « synchroniser les partitions ensemble […] l'appliquer aussi aux
        différents audios comparables ») : the axis gives the MEASURES of what is heard — the first
        beats of the last grid posed as aligned on the heard medium by its own view, never a grid at
        the written tempo nor one itself derived from another ; a score that nothing aligns on the
        heard audio puts its n-th measure where the n-th of that grid falls."""
        self.engine.eval(_js('common/js/wama-score.js'))
        out = self._eval('''
            var S = window.WamaScore, axis = window.WamaAxis.create(Object.assign({duration: 9}, opts));
            axis.setBeats([{t: 0, down: true}, {t: 0.5, down: false}, {t: 2, down: true}], 'au tempo', 'w');
            var none = axis.measures('b');
            axis.setBeats([{t: 1.0, down: true}, {t: 1.6, down: false}, {t: 2.2, down: true},
                           {t: 3.4, down: true}], 'la partition « A »', 'a', true);
            axis.setBeats([{t: 0.2, down: true}, {t: 0.9, down: true}], 'la partition « B »', 'b', false);
            var forB = axis.measures('b'), forA = axis.measures('a');
            var b = 'X:1\\nM:4/4\\nQ:1/4=120\\nK:C\\n% wama-sync: 0:0.0 2000:1.9 4000:3.9 6000:5.0\\nc8|c8|c8|';
            var pairs = S.barPairs(S.barStarts(S.syncOf(b)), forB.times);
            var map = S.timeMap(pairs);
            // A first measure BEFORE 0 s (measured on a real score, 0:-2.410) leaves the grid without
            // shifting the others : each first beat carries its written rank.
            var early = 'X:1\\nM:4/4\\nQ:1/4=120\\nK:C\\n% wama-sync: 0:-2.0 2000:0.5 4000:3.0 6000:5.5\\nc8|c8|c8|';
            axis.setBeats(S.beatsOf(early, {pairs: S.syncOf(early), marks: true}), 'la partition « C »', 'a', true);
            var ranked = axis.measures('b');
            var shifted = S.barPairs(S.barStarts(S.syncOf(b)), ranked.times, ranked.bars);
            // The musical place : rank 1.5 (the middle of the 2nd measure) where C is heard, the same
            // place written in B ; nothing outside the measures.
            var place = S.rankAt(ranked, 1.75), placed = S.writtenAtRank(S.barStarts(S.syncOf(b)), place);
            return {none: none, forB: forB, forA: forA, pairs: pairs, at: map.toAudio(1000),
                    back: map.toScore(2.8), ranked: ranked, shifted: shifted, place: place, placed: placed,
                    outside: [S.rankAt(ranked, 0.2), S.rankAt(ranked, 3.5), S.writtenAtRank([0, 2000], 4)],
                    // Without marks : the measures as abcjs engraves them (its tempo, its lines that
                    // count their measures again), the first attack of each.
                    written: S.barStarts(null, [{type: 'event', milliseconds: 300, line: 0, measureNumber: 0},
                                                {type: 'event', milliseconds: 0, line: 0, measureNumber: 0},
                                                {type: 'bar', milliseconds: 1000},
                                                {type: 'event', milliseconds: 1000, line: 0, measureNumber: 1},
                                                {type: 'event', milliseconds: 2000, line: 1, measureNumber: 0}]),
                    lonely: S.barPairs([0, 2000], [1.0])};
        ''')
        self.assertIsNone(out['none'], 'a grid at the written tempo says nothing of what is heard')
        self.assertEqual({'from': 'la partition « A »', 'times': [1.0, 2.2, 3.4], 'bars': None}, out['forB'])
        self.assertEqual({'from': 'la partition « C »', 'times': [0.5, 3.0], 'bars': [1, 2]}, out['ranked'])
        self.assertEqual([[2000, 0.5], [4000, 3.0]], out['shifted'],
                         'the 2nd measure of one on the 2nd of the other, though the 1st fell before 0 s')
        self.assertIsNone(out['forA'], 'a view never lands on its own grid, nor on one not heard')
        self.assertEqual([[0, 1.0], [2000, 2.2], [4000, 3.4]], out['pairs'],
                         'measure n written of B on measure n of A, as many as both have')
        self.assertAlmostEqual(1.6, out['at'], places=6)
        self.assertAlmostEqual(3000, out['back'], places=6)
        self.assertAlmostEqual(1.5, out['place'], places=6)
        self.assertAlmostEqual(3000, out['placed'], places=6)
        self.assertEqual([None, None, None], out['outside'])
        self.assertEqual([0, 1000, 2000], out['written'], 'without marks : the measures abcjs engraves')
        self.assertIsNone(out['lonely'])
        brick = _js('common/js/surfaces/brick-score-view.js')
        self.assertIn("peer: peer, starts: Score.barStarts(marks, timings)", brick)
        self.assertIn("aligned && (timingHow === 'marks' || timingHow === 'anchors'));", brick,
                      'only a view aligned BY ITSELF gives its measures to the others')
        self.assertIn("if (rank != null && timing && sync.checked && timingHow === 'marks') {", brick,
                      'the musical place is set back by a view aligned on its own MARKS after the switch')
        self.assertIn("!(aligned && timingHow === 'bars')", brick, 'a view set on another drops its grid')

    def test_the_metronome_divides_its_beats_both_ways_and_beats_the_source_chosen(self):
        """The metronome as a TOOL of its own (2026-12-06, Fabien : « sous-diviser les pulsations dans
        un sens comme dans un autre, suivre la signature rythmique d'une partition ») : ×n between two
        beats, or one beat in n counted from the first of the bar ; what it beats chosen by name
        among the grids posed, or the tempo set even under a grid."""
        out = self._eval('''
            var M = window.WamaMetronome, Axis = window.WamaAxis;
            var bar = [{t: 0, down: true}, {t: 0.5}, {t: 1}, {t: 1.5}, {t: 2, down: true}, {t: 2.5}];
            var r = {twice: M.expand(bar, 2), half: M.expand(bar, 0.5), quarter: M.expand(bar.slice(1), 0.25),
                     odd: M.expand(bar, 7)};
            var axis = Axis.create(Object.assign({duration: 30}, opts));
            axis.setBeats([{t: 0.2, down: true}, {t: 0.9}], 'la partition', 'score');
            axis.setBeats([{t: 0.6, down: true}], 'la partition B', 'b');     // posée après : elle vaut
            var at = function (src, div) {
                return M.pending(axis, 0, 1, null, 1.2, {source: src, division: div}).beats
                    .map(function (b) { return [Math.round(b.t * 100) / 100, b.down, b.sub]; });
            };
            r.grid = at(''); r.named = at('score'); r.tempo = at(Axis.TEMPO_SOURCE); r.gone = at('nobody');
            r.subdivided = at('score', 3);
            r.grids = axis.grids();
            return r;
        ''')
        pairs = lambda beats: [[round(b['t'], 3), b['down'], b['sub']] for b in beats]
        self.assertEqual([[0, True, False], [0.25, False, True], [0.5, False, False], [0.75, False, True]],
                         pairs(out['twice'])[:4])
        self.assertEqual([2.5, False, False], pairs(out['twice'])[-1], 'the last beat has no next : no division')
        self.assertEqual([[0, True], [1, False], [2, True]], [[b['t'], b['down']] for b in out['half']],
                         'one beat in two, counted again from each first beat of a bar')
        self.assertEqual([0.5, 2], [b['t'] for b in out['quarter']],
                         'with no first beat yet, counted from the first beat of the list')
        self.assertEqual(len(out['odd']), 6, 'a division not offered is every beat')
        self.assertEqual([[0.6, True, False]], out['grid'], 'the last grid posed')
        self.assertEqual([[0.2, True, False], [0.9, False, False]], out['named'], 'the grid chosen by name')
        self.assertEqual([[0, True, False], [0.5, False, False], [1, False, False]], out['tempo'],
                         'the tempo set, even under the grid of a score')
        self.assertEqual(out['grid'], out['gone'], 'a grid no longer posed : the common rule')
        self.assertEqual([[0.2, True, False], [0.43, False, True], [0.67, False, True], [0.9, False, False]],
                         out['subdivided'][:4])
        self.assertEqual([{'owner': 'score', 'from': 'la partition', 'heard': False, 'count': 2},
                          {'owner': 'b', 'from': 'la partition B', 'heard': False, 'count': 1}], out['grids'])

    def test_the_metronome_sounds_are_declared_and_its_settings_kept_from_page_to_page(self):
        """Its sounds (2026-12-06 : « Permettre d'ajouter des sons de métronome, un battement cardiaque
        pourrait alors y être employé ») : a declared one — the HEART beats twice, low and falling —,
        or a file of the media library ; the sound, division and level kept in the browser, cleaned ;
        what it beats stays with its axis."""
        out = self._eval('''
            var ac = fakeAudio(), M = window.WamaMetronome;
            var axis = window.WamaAxis.create(Object.assign({duration: 30}, opts));
            var m = M.forAxis(axis, {context: function () { return ac; }, now: opts.now});
            var kept = m.configure({sound: 'heart', division: 2, level: 9, source: 'score'});
            var stored = JSON.parse(window.localStorage.getItem('wama.metronome'));
            axis.toggleMetronome(); axis.play();
            for (var i = 0; i < 40; i++) { ac.currentTime += 1 / 60; step(1000 / 60); }
            axis.pause();
            var heard = ac.clicks.map(function (o) { return [Math.round(o.at * 100) / 100, o.type, o.frequency.value]; });
            var shared = M.forAxis(window.WamaAxis.create(Object.assign({duration: 5}, opts))).settings();
            var bad = m.configure({sound: 'file', division: 5, level: 'x'});
            var file = m.configure({sound: 'file', file: {url: '/media/tick.wav', name: 'tick'}});
            return {kept: kept, stored: stored, heard: heard, shared: shared,
                    bad: bad, file: file, sounds: M.SOUNDS.map(function (x) { return x.key; })};
        ''')
        self.assertEqual({'sound': 'heart', 'division': 2, 'level': 2, 'file': None}, out['kept'],
                         'a level is at most 2')
        self.assertEqual(out['kept'], out['stored'], 'kept for the pages to come')
        self.assertEqual({'source': '', **out['kept']}, out['shared'],
                         'another axis of the page plays the same sound, but chooses its own source')
        self.assertEqual(['click', 'wood', 'beep', 'heart'], out['sounds'])
        heard = out['heard']
        self.assertEqual([[0.0, 'sine', 70], [0.16, 'sine', 82]], heard[:2], 'a heart beat : two low thumps')
        self.assertEqual([0.25, 'sine', 70], heard[2], 'a division between two beats : one thump')
        self.assertEqual([0.5, 'sine', 70], heard[3])
        self.assertEqual(out['kept'], out['bad'], 'a file sound without a file, a division not offered, '
                         'a level not a number : each keeps the one before')
        self.assertEqual({'sound': 'file', 'division': 2, 'level': 2,
                          'file': {'url': '/media/tick.wav', 'name': 'tick'}}, out['file'])

    def test_the_metronome_has_its_own_panel_opened_from_every_transport(self):
        """Its own interface (2026-12-06, « qu'il ait sa propre brique UI ») : one panel — on and off,
        what it beats, the tempo set when that is what it beats, its sound, division and level —
        that the button of every transport opens, and that a page with a time axis takes as a brick."""
        out = self._eval('''
            function by(root, name) {
                if (root.attrs && root.attrs['data-metronome'] === name) return root;
                for (var i = 0; i < (root.children || []).length; i++) {
                    var got = by(root.children[i], name); if (got) return got;
                }
                return null;
            }
            function rowOf(root, child) {
                for (var i = 0; i < (root.children || []).length; i++) {
                    var c = root.children[i];
                    if (c === child || (c.children || []).indexOf(child) >= 0) return c;
                }
                return null;
            }
            var axis = window.WamaAxis.create(Object.assign({duration: 60}, opts)), host = element('div');
            var p = window.WamaMetronome.panel(host, axis), root = p.node, r = {};
            var tempo = by(root, 'tempo'), tempoRow = rowOf(root, tempo);
            r.parts = ['toggle', 'source', 'bpm', 'per-bar', 'tap', 'sound', 'preview', 'division', 'level']
                .filter(function (n) { return !by(root, n); });
            by(root, 'toggle').fire('click'); r.on = [axis.metronome(), by(root, 'toggle').getAttribute('aria-pressed')];
            r.tempoShown = [tempoRow.hidden];
            axis.setBeats([{t: 1, down: true}], 'la partition', 'score');
            r.tempoShown.push(tempoRow.hidden); r.status = by(root, 'status').textContent;
            var src = by(root, 'source'); src.value = window.WamaAxis.TEMPO_SOURCE; src.fire('change');
            r.tempoShown.push(tempoRow.hidden); r.beating = window.WamaMetronome.forAxis(axis).beating();
            var div = by(root, 'division'); div.value = '3'; div.fire('change');
            r.division = window.WamaMetronome.forAxis(axis).settings().division;
            var t = element('div');
            window.WamaTransport.mount(t, {axis: axis, options: {}});
            r.menu = !!find(t, 'metronome-settings');
            r.transportTempo = find(t, 'tempo').hidden;
            return r;
        ''')
        self.assertEqual([], out['parts'])
        self.assertEqual([True, 'true'], out['on'])
        self.assertEqual([False, True, False], out['tempoShown'],
                         'the tempo set shows when it is what it beats : no grid, or chosen over one')
        self.assertIn('la partition', out['status'])
        self.assertEqual({'key': '#tempo', 'label': 'tempo réglé', 'tempo': True}, out['beating'])
        self.assertEqual(3, out['division'])
        self.assertTrue(out['menu'], 'the panel opens from the button of every transport')
        self.assertFalse(out['transportTempo'], 'the transport says the same source as the panel')



class TransportKeysOwnershipTest(SimpleTestCase):
    """2026-10-29 (Fabien : « le transport doit être toujours actif avec J/K/L ») — the transport is
    a PRIORITY brick. Measured in the browser the day before : after a click on « +5 s », L did
    nothing and Space replayed « +5 s » (since the axis port of 20/10 ; the editor before kept them).
    A control CLICKED keeps nothing ; reached by the KEYBOARD it keeps Space ; a text field keeps its
    letters, but Ctrl+Space plays/pauses even there."""

    SETUP = '''
        var handlers = {};
        var document = {addEventListener: function (k, fn) { (handlers[k] = handlers[k] || []).push(fn); },
                        removeEventListener: function () {}};
        var window = {document: document}; globalThis.document = document;
        function el(kind) {
            return {kind: kind, isContentEditable: false,
                    matches: function (s) {
                        if (s.indexOf('.modal') >= 0) return false;
                        if (kind === 'text') return s.indexOf('textarea') === 0;
                        if (kind === 'button') return s.indexOf('button') === 0;
                        if (kind === 'select') return s.indexOf('button') === 0 || s.indexOf('select') === 0;
                        return false; },
                    closest: function (s) { return this.matches(s) ? this : null; }};
        }
        function fire(type, props) {
            var e = Object.assign({prevented: false, preventDefault: function () { this.prevented = true; }}, props);
            (handlers[type] || []).forEach(function (fn) { fn(e); });
            return e;
        }
        function press(target, code, mods) { return fire('keydown', Object.assign({target: target, code: code}, mods || {})); }
    '''

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.engine = MiniRacer()
        self.engine.eval(self.SETUP + _js('common/js/wama-keys.js') + _js('common/js/wama-durations.js')
                         + _js('common/js/wama-axis.js') + '''
            var forwards = 0, toggles = 0, jumps = 0;
            var axis = window.WamaAxis.create({duration: 60, now: function () { return 0; },
                                               frame: function () { return 1; }, cancelFrame: function () {}});
            axis.toggle = function () { toggles++; };
            axis.jump = function () { jumps++; };
            axis.bindKeys({shuttle: {forward: function () { forwards++; }, reverse: function () {},
                                     stop: function () {}}});
            function counts() { return {forwards: forwards, toggles: toggles, jumps: jumps}; }
        ''')

    def _eval(self, script):
        return json.loads(self.engine.eval('JSON.stringify((function(){' + script + '})())'))

    def test_a_clicked_button_keeps_no_transport_key(self):
        out = self._eval('''
            var b = el('button');
            fire('pointerdown', {target: b}); fire('focusin', {target: b});
            press(b, 'KeyL'); var space = press(b, 'Space'); var up = fire('keyup', {target: b, code: 'Space'});
            return Object.assign(counts(), {spacePrevented: space.prevented, upPrevented: up.prevented});
        ''')
        self.assertEqual(1, out['forwards'], 'L reaches the shuttle after a click on a button')
        self.assertEqual(1, out['toggles'], 'Space plays instead of re-clicking the button')
        self.assertTrue(out['upPrevented'], "the button is not activated by Space's release")

    def test_a_button_reached_by_keyboard_keeps_space_only(self):
        out = self._eval('''
            var b = el('button');
            fire('pointerdown', {target: b}); fire('focusin', {target: b}); fire('focusout', {target: b});
            fire('focusin', {target: b});         // clicked earlier, left, then reached with Tab
            var space = press(b, 'Space'); press(b, 'KeyL');
            return Object.assign(counts(), {spacePrevented: space.prevented});
        ''')
        self.assertEqual(0, out['toggles'], 'counterproof : Space activates a button reached with Tab')
        self.assertFalse(out['spacePrevented'])
        self.assertEqual(1, out['forwards'], 'J/K/L are never a button key')

    def test_a_text_field_keeps_its_letters_but_ctrl_space_plays(self):
        out = self._eval('''
            var f = el('text');
            press(f, 'KeyL'); press(f, 'Space'); var c = press(f, 'Space', {ctrlKey: true});
            return Object.assign(counts(), {ctrlPrevented: c.prevented});
        ''')
        self.assertEqual(0, out['forwards'], 'L is a letter in a text field')
        self.assertEqual(1, out['toggles'], 'only Ctrl+Space plays/pauses while typing')
        self.assertTrue(out['ctrlPrevented'])

    def test_a_clicked_list_keeps_its_arrows(self):
        out = self._eval('''
            var s = el('select');
            fire('pointerdown', {target: s}); fire('focusin', {target: s});
            press(s, 'ArrowLeft'); press(s, 'KeyL');
            return counts();
        ''')
        self.assertEqual(0, out['jumps'], 'a list moves its own choice with the arrows')
        self.assertEqual(1, out['forwards'])


class KeyDispatcherTest(SimpleTestCase):
    """2026-10-29 — `wama-keys.js`, the common keyboard of the bricks : a key, ONE owner. Measured
    in the browser the same day before it existed : ↓ in the notifications panel also moved the
    chosen card, Escape closing it deselected the card and emptied the multi-selection, Escape
    closing a modal emptied that selection. Order : taken nearer (`defaultPrevented`) > an open
    layer keeps everything > typing passes only declared `typing` keys > the brick WITH THE HAND >
    priority bricks ; observers follow, never claim."""

    SETUP = '''
        var handlers = {};
        var modalOpen = false;
        var document = {addEventListener: function (k, fn) { (handlers[k] = handlers[k] || []).push(fn); },
                        removeEventListener: function () {},
                        querySelector: function (s) { return s === '.modal.show' && modalOpen ? {} : null; },
                        body: {}, documentElement: {}, activeElement: null};
        var window = {document: document};
        function el(kind, inside, dialog) {
            return {kind: kind, inside: inside || null, isContentEditable: false,
                    matches: function (s) {
                        if (kind === 'text') return s.indexOf('textarea') === 0;
                        if (kind === 'button') return s.indexOf('button') === 0;
                        return false; },
                    closest: function (s) {
                        if (s === '[role="dialog"]') return dialog ? {} : null;
                        return this.matches(s) ? this : null; }};
        }
        function root() { var r = {contains: function (x) { return !!x && x.inside === r; }}; return r; }
        function press(target, code, mods) {
            var e = Object.assign({target: target, code: code, key: code, defaultPrevented: false,
                                   preventDefault: function () { this.defaultPrevented = true; }}, mods || {});
            (handlers['keydown'] || []).forEach(function (fn) { fn(e); });
            return e;
        }
        var calls = [];
        function claimer(name, answer, extra) {
            return window.WamaKeys.register(Object.assign({owner: name, handle: function (e) {
                calls.push(name); return answer; }}, extra || {}));
        }
    '''

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.engine = MiniRacer()
        self.engine.eval(self.SETUP + _js('common/js/wama-keys.js'))

    def _eval(self, script):
        return json.loads(self.engine.eval('JSON.stringify((function(){' + script + '})())'))

    def test_the_first_priority_brick_that_handles_takes_the_key_and_observers_follow(self):
        out = self._eval('''
            var seen = null;
            claimer('first', false); claimer('second', true); claimer('third', true);
            window.WamaKeys.register({owner: 'follower', observe: true,
                                      handle: function (e, owner) { seen = owner; }});
            var e = press(el('body'), 'ArrowDown');
            return {calls: calls, seen: seen, taken: e.defaultPrevented};
        ''')
        self.assertEqual(['first', 'second'], out['calls'], 'the third never hears a taken key')
        self.assertEqual('second', out['seen'])
        self.assertTrue(out['taken'])

    def test_a_key_taken_nearer_or_under_a_layer_is_never_distributed(self):
        out = self._eval('''
            var followed = 0;
            claimer('page', true);
            window.WamaKeys.register({owner: 'f', observe: true, handle: function () { followed++; }});
            var nearer = press(el('body'), 'Escape', {defaultPrevented: true});
            modalOpen = true; press(el('body'), 'Escape'); modalOpen = false;
            press(el('row', null, true), 'ArrowDown');          // inside a panel in dialog
            var free = press(el('body'), 'Escape');
            return {calls: calls, followed: followed, free: free.defaultPrevented};
        ''')
        self.assertEqual(['page'], out['calls'], 'only the free key reached the brick')
        self.assertEqual(1, out['followed'], 'an observer obeys the same rule')
        self.assertTrue(out['free'])

    def test_typing_passes_only_the_declared_keys(self):
        out = self._eval('''
            claimer('transport', true, {typing: ['Ctrl+Space']});
            var f = el('text');
            press(f, 'KeyL'); press(f, 'Space');
            var c = press(f, 'Space', {ctrlKey: true});
            return {calls: calls, ctrl: c.defaultPrevented};
        ''')
        self.assertEqual(['transport'], out['calls'])
        self.assertTrue(out['ctrl'])

    def test_the_brick_with_the_hand_goes_before_the_priority_ones(self):
        out = self._eval('''
            var zone = root();
            claimer('transport', true);
            claimer('score', true, {scope: 'brick', root: zone});
            document.activeElement = el('body', zone);
            press(el('body', zone), 'ArrowLeft');
            document.activeElement = el('body');
            press(el('body'), 'ArrowLeft');
            return calls;
        ''')
        self.assertEqual(['score', 'transport'], out,
                         'with the hand the brick wins ; without it, it is not even asked')

    def test_of_two_nested_bricks_with_the_hand_the_inner_one_goes_first(self):
        """2026-12-07 : the time zone is mounted INSIDE a preview whose transport keys are a brick
        too (`media-preview._previewKeys`) — both have the hand, and the order of registration
        decided (the preview, registered first, would have taken ← / → from the zone). The inner
        brick goes first, as a key taken nearer ; what it leaves (J / K / L) still goes to the
        brick that contains it."""
        out = self._eval('''
            var inner = {contains: function (x) { return !!x && x.inside === inner; }};
            var outer = {contains: function (x) {
                return x === inner || (!!x && (x.inside === outer || x.inside === inner)); }};
            window.WamaKeys.register({owner: 'preview', scope: 'brick', root: outer,
                                      handle: function () { calls.push('preview'); return true; }});
            window.WamaKeys.register({owner: 'zone', scope: 'brick', root: inner, handle: function (e) {
                calls.push('zone'); return e.code === 'ArrowLeft'; }});
            var r = {};
            document.activeElement = el('body', inner);
            press(el('body', inner), 'ArrowLeft'); r.arrow = calls.splice(0);
            press(el('body', inner), 'KeyL'); r.left = calls.splice(0);
            document.activeElement = el('body', outer);
            press(el('body', outer), 'ArrowLeft'); r.outside = calls.splice(0);
            return r;
        ''')
        self.assertEqual(['zone'], out['arrow'], 'the inner brick, registered last, takes its key')
        self.assertEqual(['zone', 'preview'], out['left'], 'what it leaves goes to the one containing it')
        self.assertEqual(['preview'], out['outside'], 'the hand outside the inner brick : not asked')

    def test_a_menu_of_the_header_is_heard_ahead_and_only_with_the_focus_inside_it(self):
        """2026-12-30 : Bootstrap hears the keys of its menus in CAPTURE on the document, before any
        listener on the menu itself. `ahead` is the ONE listener that passes before it (capture on
        the window) : it asks the menu the focus is in, and stops the key only if the menu took it."""
        self.engine.eval('''
            var early = [];
            window.addEventListener = function (k, fn, capture) { early.push([k, fn, capture]); };
        ''' + _js('common/js/wama-keys.js'))
        out = self._eval('''
            var menu = root(), other = root();
            function type(target, code) {
                var e = {target: target, code: code, key: code, stopped: false, defaultPrevented: false,
                         preventDefault: function () { this.defaultPrevented = true; },
                         stopPropagation: function () { this.stopped = true; }};
                early[0][1](e);
                return [e.stopped, e.defaultPrevented];
            }
            var off = window.WamaKeys.ahead(menu, function (e) { calls.push(e.code); return e.code !== 'Enter'; });
            window.WamaKeys.ahead(other, function () { calls.push('other'); return true; });
            var r = {listeners: early.length, capture: early[0][0] + ' ' + early[0][2]};
            r.taken = type(el('text', menu), 'ArrowDown');
            r.left = type(el('text', menu), 'Enter');
            r.outside = type(el('body'), 'ArrowDown');
            off(); r.gone = type(el('text', menu), 'ArrowDown');
            r.calls = calls;
            return r;
        ''')
        self.assertEqual((1, 'keydown true'), (out['listeners'], out['capture']), 'one listener, whatever the menus')
        self.assertEqual([True, True], out['taken'], 'Bootstrap never hears a key the menu took')
        self.assertEqual([False, False], out['left'], 'a key the menu leaves goes on (Enter follows the link)')
        self.assertEqual([[False, False]] * 2, [out['outside'], out['gone']])
        self.assertEqual(['ArrowDown', 'Enter'], out['calls'], 'only the menu that has the focus is asked')

    def test_the_roots_with_the_hand_are_marked_and_the_mark_follows_it(self):
        """2026-12-08 (Fabien's decision : the cascade, and SEEING who has the hand rather than a
        hand that expires) : every brick root that has the hand carries `data-wama-keys-hand` —
        set when the hand moves (click, focus), taken off when it leaves or the brick goes."""
        out = self._eval('''
            function marked() {
                var r = {contains: function (x) { return !!x && x.inside === r; }, attrs: {},
                         setAttribute: function (k) { r.attrs[k] = true; },
                         removeAttribute: function (k) { delete r.attrs[k]; }};
                return r;
            }
            var a = marked(), b = marked();
            window.WamaKeys.register({owner: 'a', scope: 'brick', root: a, handle: function () { return true; }});
            var offB = window.WamaKeys.register({owner: 'b', scope: 'brick', root: b,
                                                 handle: function () { return true; }});
            window.WamaKeys.register({owner: 'page', handle: function () { return true; }});
            function click(t) { document.activeElement = null;
                (handlers['pointerdown'] || []).forEach(function (fn) { fn({target: t}); }); }
            function hand(r) { return 'data-wama-keys-hand' in r.attrs; }
            var out = {};
            click(el('body', a)); out.onA = [hand(a), hand(b)];
            click(el('body', b)); out.onB = [hand(a), hand(b)];
            offB(); out.gone = [hand(a), hand(b)];
            click(el('body')); out.nowhere = [hand(a), hand(b)];
            return out;
        ''')
        self.assertEqual([True, False], out['onA'])
        self.assertEqual([False, True], out['onB'], 'the mark follows the hand')
        self.assertEqual([False, False], out['gone'], 'a brick that leaves takes its mark with it')
        self.assertEqual([False, False], out['nowhere'])

    def test_an_open_registered_layer_alone_hears_the_keys(self):
        """The viewer is a LAYER of the common keyboard : open (its modal, or its fullscreen image
        outside any modal), it alone hears the keys ; closed, it is not asked and the page has
        them back."""
        out = self._eval('''
            var open = false;
            claimer('panel', true);
            claimer('viewer', true, {scope: 'layer', open: function () { return open; }});
            press(el('body'), 'ArrowDown');                          // closed : the panel
            open = true; modalOpen = true;
            press(el('body'), 'ArrowDown');                          // its modal : the viewer only
            modalOpen = false;
            press(el('body'), 'ArrowRight');                         // fullscreen image, no modal
            open = false;
            press(el('body'), 'ArrowDown');
            return calls;
        ''')
        self.assertEqual(['panel', 'viewer', 'viewer', 'panel'], out)

    def test_an_open_non_blocking_layer_goes_first_and_leaves_the_rest_to_the_page(self):
        """2026-12-12 (revérification of 2026-12-08) : the read-only notice of a received card is a
        LAYER that blocks nothing (`modal: false`) — shown, it takes Escape before the inspector
        (one key, one gesture : the card stays chosen) and leaves ↓ to the page ; under a blocking
        layer or a modal, the page hears nothing, as before."""
        out = self._eval('''
            var shown = false, menu = false, r = {};
            claimer('page', true);
            window.WamaKeys.register({owner: 'notice', scope: 'layer', modal: false,
                                      open: function () { return shown; },
                                      handle: function (e) { calls.push('notice'); return e.code === 'Escape'; }});
            claimer('menu', false, {scope: 'layer', open: function () { return menu; }});
            press(el('body'), 'Escape'); r.hidden = calls.splice(0);
            shown = true;
            press(el('body'), 'Escape'); r.escape = calls.splice(0);
            press(el('body'), 'ArrowDown'); r.down = calls.splice(0);
            menu = true;
            press(el('body'), 'ArrowDown'); r.blocked = calls.splice(0);
            menu = false; modalOpen = true;
            press(el('body'), 'ArrowDown'); r.modal = calls.splice(0);
            return r;
        ''')
        self.assertEqual(['page'], out['hidden'], 'hidden, the notice is not asked')
        self.assertEqual(['notice'], out['escape'], 'shown, it takes Escape first')
        self.assertEqual(['notice', 'page'], out['down'], 'what it does not take goes to the page')
        self.assertEqual(['notice', 'menu'], out['blocked'], 'a blocking layer keeps the rest')
        self.assertEqual(['notice'], out['modal'], 'and so does a modal')

    def test_the_history_reads_the_produced_character_even_while_typing(self):
        """Ctrl+Z is `KeyW` on an AZERTY keyboard : the history reads `e.key`, so its `typing` is a
        function of the key. It undoes in an edited `contenteditable` (where the edited model
        lives) and leaves Ctrl+Z to a form field (its native stack)."""
        self.engine.eval('document.querySelectorAll = function () { return []; };'
                         + _js('common/js/wama-history.js'))
        out = self._eval('''
            var state = 0, log = [];
            var h = window.WamaHistory.create({snapshot: function () { return state; },
                                               restore: function (s) { state = s; log.push(s); },
                                               shortcuts: true});
            state = 1; h.commit(); state = 2; h.commit();
            var edited = el('body'); edited.isContentEditable = true;
            var azerty = press(edited, 'KeyW', {ctrlKey: true, key: 'z'});
            var field = el('text'); field.tagName = 'TEXTAREA';
            press(field, 'KeyW', {ctrlKey: true, key: 'z'});
            var redo = press(el('body'), 'KeyY', {ctrlKey: true, key: 'y'});
            var plain = press(el('body'), 'KeyW', {key: 'z'});
            return {log: log, azerty: azerty.defaultPrevented, redo: redo.defaultPrevented,
                    plain: plain.defaultPrevented};
        ''')
        self.assertEqual([1, 2], out['log'], 'undone once in the edited text, not in the form field, redone')
        self.assertTrue(out['azerty'])
        self.assertTrue(out['redo'])
        self.assertFalse(out['plain'], 'a bare Z is a letter')

    def test_beyond_the_unsaved_steps_the_history_steps_the_card(self):
        """2026-12-10 (`WAMA_COLLABORATION §7.0bis`, step 3) : an edit page's stack holds only what is
        not saved yet ; empty, undo and redo go to the card history (`beyond`) — redo only when no
        unsaved step is newer — and the buttons light up on what the card can do."""
        self.engine.eval('var buttons = {}; document.querySelectorAll = function (s) {'
                         ' return [buttons[s] = buttons[s] || {}]; };' + _js('common/js/wama-history.js'))
        out = self._eval('''
            var state = 0, steps = [], can = {undo: true, redo: false};
            var h = window.WamaHistory.create({snapshot: function () { return state; },
                restore: function (s) { state = s; },
                beyond: {can: function (k) { return can[k]; },
                         step: function (k) { steps.push(k); return true; }}});
            h.push(); state = 1;
            h.undo(); var local = state;          // the unsaved step, here
            h.undo();                             // nothing unsaved left : the card
            h.redo();                             // the unsaved step undone here comes back first
            var newer = h.redo();                 // a newer unsaved step : nothing beyond
            h.reset();                            // saved
            var lit = !buttons['.wama-undo'].disabled;
            h.redo();
            can.undo = false; h.syncButtons();
            return {local: local, state: state, steps: steps, newer: newer, lit: lit,
                    off: buttons['.wama-undo'].disabled};
        ''')
        self.assertEqual(0, out['local'])
        self.assertEqual(1, out['state'])
        self.assertEqual(['undo', 'redo'], out['steps'])
        self.assertFalse(out['newer'])
        self.assertTrue(out['lit'], 'nothing unsaved, the card can undo : ↶ is lit')
        self.assertTrue(out['off'])


class PageKeyListenersTest(SimpleTestCase):
    """2026-10-29 — a key, ONE owner (`wama-keys.js`). A script that listens to the whole page's
    keyboard by itself escapes the dispatcher's order (a field, a layer, the brick with the hand,
    then the priority bricks). The listeners left are COUNTED here, each with its reason, and a
    count can only go DOWN. Since the same day every brick goes through the dispatcher (step 3) :
    what is left never acts on a key press. A listener on the brick's own element is not counted :
    it is « nearer the focus »."""

    #: path → (page-wide key listeners, why it is still there).
    REMAINING = {
        # They never act on the key press : a first gesture, a release, a standalone page.
        'wama/common/static/common/js/wama-app-base.js': (1, "le 1er geste déverrouille le son (once)"),
        'wama/common/static/common/js/wama-assistant-listen.js': (1, "le 1er geste reprend le micro suspendu"),
        'wama/static/presentation/wama-presentation.js': (1, "page autonome, sans le gabarit de base"),
        'wama/templates/includes/_presentation_nav.html': (1, "inclus par deux pages d'archive autonomes"),
        # The header's submenus and its search left the list on 2026-12-30 : both must pass before
        # Bootstrap's own menu keys, through ONE listener of the common keyboard (`WamaKeys.ahead`).
    }

    def test_page_wide_key_listeners_only_go_down(self):
        """The inline scripts of the templates count too (2026-10-29 reverification : the guard
        read only `.js`, the header's submenu and an archived page escaped it)."""
        import re
        pattern = re.compile(r"""(?:document|window)\.addEventListener\(\s*['"]key(?:down|up|press)['"]""")
        root = Path(settings.BASE_DIR)
        found = {}
        for top in ('wama', 'wama_lab', 'wama_data'):
            for path in (p for ext in ('*.js', '*.html') for p in (root / top).rglob(ext)):
                rel = path.relative_to(root).as_posix()
                if '/vendors/' in rel or re.search(r'/[a-z]+_\d\d/', rel):     # vendored, sandbox twins
                    continue
                count = len(pattern.findall(path.read_text(encoding='utf-8', errors='replace')))
                if count:
                    found[rel] = count
        self.assertEqual({k: n for k, (n, _why) in self.REMAINING.items()}, found,
                         'a NEW page-wide key listener : register it with `WamaKeys` instead ; '
                         'one FEWER : lower its count here (the budget only goes down)')

    def test_the_score_keys_go_through_the_dispatcher(self):
        """2026-10-29 (Fabien : « je devais resélectionner la note à chaque appui ») — each gesture
        re-engraves the score and REPLACED the focused note : the focus fell on the page and the next
        keys never reached the brick. The brick takes the focus back from abcjs, and its keys go
        through the dispatcher as a brick with the hand. Replayed by `common.score_keys`."""
        score = _js('common/js/surfaces/brick-score-view.js')
        self.assertIn("global.WamaKeys.register({ owner: 'score_view', scope: 'brick', root: body", score)
        self.assertIn('setTimeout(focusBrick, 0);', score)
        self.assertNotIn("addEventListener('keydown'", score)

    def test_every_gesture_of_the_score_goes_through_the_track_aware_edit(self):
        """2026-11-07 : a gesture made on ONE track is carried back into the whole score
        (`WamaScore.mergeTrack`) — only the brick's `edit` may call `ctx.edit`, or a gesture on the
        drums alone would replace the score by the drums."""
        score = _js('common/js/surfaces/brick-score-view.js')
        self.assertEqual(1, score.count('ctx.edit('))
        self.assertIn('Score.mergeTrack(v, track.ids, fn(Score.trackOnly(v, track.ids)))', score)


class BrickShortcutsTest(SimpleTestCase):
    """2026-10-29 (Fabien : « les raccourcis clavier attachés aux briques ») — a brick DECLARES its
    keyboard shortcuts (`UIBrick.shortcuts`) : the single source of the list the Actions brick of a
    surface and the bricks catalogue show. The declaration must stay TRUE : every key it names is
    tested by the brick's code (its scripts, or the module it names in `handled_by`) — a presence
    check, the behaviour itself is replayed by `transcriber.editor_parity` — and two PRIORITY
    bricks of one surface never claim the same key."""

    MODIFIERS = {'Ctrl': 'ctrlKey', 'Shift': 'shiftKey', 'Alt': 'altKey'}

    @staticmethod
    def _handled(name, code):
        """Is the key `name` tested in `code` : `'KeyJ'` / `'j'`, `'Space'` / `' '`, a named key
        as a string or an object key (`ArrowLeft: …`), a character as a string."""
        import re
        if name.startswith('Key') and len(name) == 4:
            tokens = (name, f"'{name[3].lower()}'", f"'{name[3]}'")
        elif name == 'Space':
            tokens = ("'Space'", "' '")
        elif len(name) > 1:
            return re.search(rf'\b{name}\b', code) is not None
        else:
            # A character : alone (`'+'`), or the last part of a combination in a table of keys
            # (`'Ctrl+a'` — a letter whose PLACE depends on the keyboard layout).
            tokens = (f"'{name}'", f"+{name}'")
        return any(t in code for t in tokens)

    def _sources(self, brick, shortcut):
        from django.contrib.staticfiles import finders
        texts = []
        for path in (*brick.scripts(), *([shortcut.handled_by] if shortcut.handled_by else [])):
            found = finders.find(path)
            self.assertTrue(found, f'{brick.key} : {path} is not served')
            texts.append(Path(found).read_text(encoding='utf-8', errors='ignore'))
        # 2026-11-12 : a brick that asks the common keyboard for the ACTION of a keystroke has
        # its modifiers read there (`WamaKeys.action`) — that module is then part of its code.
        if any('Keys.action(' in text for text in texts):
            texts.append(_js('common/js/wama-keys.js'))
        return '\n'.join(texts)

    def test_every_declared_key_is_handled_by_the_brick_code(self):
        from wama.common.surfaces import BRICKS, load_all
        load_all()
        declared = [(b, s) for b in BRICKS.values() for s in b.shortcuts]
        self.assertTrue(any(b.key == 'media_transport' for b, _ in declared), 'the transport declares')
        for brick, shortcut in declared:
            code = self._sources(brick, shortcut)
            for key in shortcut.keys:
                *modifiers, name = key.split('+') if key != '+' else ['+']
                with self.subTest(brick=brick.key, key=key):
                    self.assertTrue(self._handled(name, code),
                                    f'{brick.key} declares {key} that its code never tests')
                    for modifier in modifiers:
                        self.assertIn(self.MODIFIERS[modifier], code)

    def test_scopes_are_known_and_a_brick_never_names_a_key_twice_at_one_scope(self):
        from wama.common.surfaces import BRICKS, SHORTCUT_SCOPES, load_all
        load_all()
        for brick in BRICKS.values():
            seen = set()
            for shortcut in brick.shortcuts:
                self.assertIn(shortcut.scope, SHORTCUT_SCOPES, brick.key)
                self.assertTrue(shortcut.action, brick.key)
                for key in shortcut.keys:
                    with self.subTest(brick=brick.key, key=key):
                        self.assertNotIn((key, shortcut.scope, shortcut.option), seen)
                        seen.add((key, shortcut.scope, shortcut.option))

    def test_two_priority_bricks_of_a_surface_never_claim_one_key(self):
        """Counterproof inside : a fake surface putting the transport beside a brick that claims
        Space at page scope is reported."""
        from wama.common.surfaces import (BRICKS, KEYS_OPTION, SURFACES, Shortcut, UIBrick,
                                          key_conflicts, load_all)
        load_all()
        # THE rule lives in the registry since 2026-11-15 (`key_conflicts` — an account's keys
        # are checked by it too) : the keys as the page resolves them, its preset applied.
        clashes = key_conflicts

        class FakeSlot:
            def __init__(self, brick, options=None):
                self.brick, self.options = brick, options or {}

        for name, surface in SURFACES.items():
            with self.subTest(surface=name):
                self.assertEqual([], clashes(surface.slots))
        # The PAGE bricks share every app page (queue, inspector, viewer…) : one owner per key there
        # too — the queue FOLLOWS the inspector's ↑/↓ and Escape, it does not claim them. A brick
        # with its own page (the Studio, a Lab player) meets there only those of every page
        # (`volet.page_groups`, 2026-12-08) : each page is checked as it is.
        from wama.common.utils.volet import page_groups
        groups = page_groups()
        self.assertGreater(len(groups), 1, 'the bricks with their own page are grouped apart')
        for where, keys in groups:
            with self.subTest(page=where):
                self.assertEqual([], clashes([FakeSlot(k) for k in keys]))
        rival = UIBrick(key='rival', name='Rivale', description='',
                        shortcuts=(Shortcut(('Space',), 'autre chose', 'page'),))
        from unittest import mock
        with mock.patch.dict(BRICKS, {'rival': rival}):
            self.assertEqual([('Space', 'media_transport', 'rival')],
                             clashes([FakeSlot('media_transport'), FakeSlot('rival')]))
        # A preset that hands the transport a key of the timeline is a clash too.
        self.assertEqual([('KeyC', 'media_transport', 'media_timeline')],
                         clashes([FakeSlot('media_transport', options={KEYS_OPTION: {'toggle': ['KeyC']}}),
                                  FakeSlot('media_timeline', options={'boundaries': 'retime'})]))

    def test_the_key_preset_of_a_page_is_resolved_alike_by_the_server_and_the_common_keyboard(self):
        """2026-11-14 (Fabien, 12/11 : « le préréglage d'une page se déclare ») — a slot option
        (`keys`, action → keys) ; order : brick default, then the page preset. EVERY registered
        surface's preset names actions its brick names ; the server resolves the shortcuts the
        page help shows by the very rule of `WamaKeys.remap` (played here in V8 on each preset and
        on a moved one) ; the kernel hands the preset to the common keyboard before mounting."""
        from dataclasses import replace

        from py_mini_racer import MiniRacer

        from wama.common.surfaces import (BRICKS, KEYS_OPTION, SURFACES, BrickSlot, load_all,
                                          resolve_shortcuts)
        load_all()
        v8 = MiniRacer()
        v8.eval(KeyDispatcherTest.SETUP + _js('common/js/wama-keys.js'))

        def by_the_server(brick, override):
            return {key: name for s in resolve_shortcuts(BRICKS[brick].shortcuts, override)
                    for key, name in zip(s.keys, s.names)}

        presets = [(name, brick, table) for name, surface in SURFACES.items()
                   for brick, table in surface.keymap().items()]
        self.assertIn('transcriber.correct', {name for name, _b, _t in presets},
                      'the correction page keeps its keys by a declared preset')
        for name, surface in SURFACES.items():
            with self.subTest(surface=name):
                self.assertEqual([], surface.keymap_problems())
        moved = {'nudge_back': ['KeyK'], 'reverse': [], 'toggle': ['Space', 'Enter']}
        for name, brick, table in [*presets, ('moved', 'media_transport', moved)]:
            with self.subTest(preset=name, brick=brick):
                self.assertEqual(self._keyboard_table(v8, brick, table), by_the_server(brick, table))
        # What the moved preset says : K now steps back (taken from the shuttle's stop), the
        # backward shuttle is silenced, ← is left to nobody, Space and Enter both toggle — and the
        # labels follow, no key shown twice.
        resolved = by_the_server('media_transport', moved)
        self.assertEqual(('nudge_back', 'toggle', 'toggle'),
                         (resolved['KeyK'], resolved['Space'], resolved['Enter']))
        self.assertNotIn('ArrowLeft', resolved)
        self.assertNotIn('reverse', resolved.values())
        shown = resolve_shortcuts(BRICKS['media_transport'].shortcuts, moved)
        labels = [s.label for s in shown]
        self.assertIn('Espace / Entrée', labels)
        self.assertIn('L', labels, 'of J / K / L only L is left to the shuttle')
        self.assertIn('K / →', labels)
        named = [key for s in shown if s.names for key in s.keys]
        self.assertEqual(len(named), len(set(named)))
        # The DEFAULTS (Fabien, 12/11, set on 2026-11-15) : arrows are in time, finest to widest —
        # alone one axis step, Ctrl 1 s, Shift a jump, Alt six jumps.
        self.assertEqual(
            ('nudge_back', 'jump_back_short', 'jump_back', 'jump_back_far'),
            tuple(by_the_server('media_transport', None)[k] for k in
                  ('ArrowLeft', 'Ctrl+ArrowLeft', 'Shift+ArrowLeft', 'Alt+ArrowLeft')))
        # The correction page KEEPS its keys by its preset : ← / → a jump, Shift six ; the axis
        # step is left to `,` `.`, Ctrl (1 s) comes with the defaults, Alt is given to nothing.
        correct = SURFACES['transcriber.correct']
        kept = {k: n for s in correct.shortcuts_of('media_transport') for k, n in zip(s.keys, s.names)}
        self.assertEqual(('jump_back', 'jump_forward', 'jump_back_far', 'jump_forward_far'),
                         tuple(kept[k] for k in ('ArrowLeft', 'ArrowRight', 'Shift+ArrowLeft',
                                                 'Shift+ArrowRight')))
        self.assertNotIn('nudge_back', kept.values())
        self.assertNotIn('Alt+ArrowLeft', kept)
        self.assertEqual('jump_back_short', kept['Ctrl+ArrowLeft'])
        # The viewer keeps a jump on ← / → while playing by the SAME rule, as data : its preset
        # names transport actions, and the axis resolves it into this transport's defaults.
        # It is written ONCE, in the registry (`part_keys`) : the page serves it and the viewer
        # reads it (revérification of 2026-12-08 — a copy in `media-preview.js` was held equal).
        from wama.common.utils.volet import page_controls_config
        viewer = _js('common/js/media-preview.js')
        preset = page_controls_config()['part_keys']['media_viewer']['media_transport']
        named = {n for s in BRICKS['media_transport'].shortcuts for n in s.names}
        self.assertTrue(preset and set(preset) <= named, 'it names actions of the transport')
        self.assertEqual((['ArrowLeft'], ['ArrowRight']), (preset['jump_back'], preset['jump_forward']))
        self.assertEqual(BRICKS['media_viewer'].part_keys['media_transport'], preset)
        self.assertNotIn('VIEWER_TRANSPORT_PRESET', viewer, 'no copy left in the script')
        self.assertIn('preset: viewerTransportPreset()', viewer)
        self.assertIn(".part_keys || {}).media_viewer || {}).media_transport", viewer)
        self.assertIn('global.WamaKeys.resolve(TRANSPORT_KEYS, o.preset)', _js('common/js/wama-axis.js'))
        self.assertEqual(correct.keymap(), correct.to_dict()['keys'])
        # A preset that cannot apply is refused when the surface registers.
        slot = next(s for s in correct.slots if s.brick == 'media_transport')
        for bad, said in (({'fly': ['KeyF']}, 'ne nomme pas'),
                          ({'toggle': ['KeyX'], 'stop': ['KeyX']}, 'KeyX'),
                          ({'toggle': 'Space'}, 'liste')):
            broken = replace(correct, slots=(BrickSlot(slot.id, slot.brick, 0, 0, 12, 2, {KEYS_OPTION: bad}),))
            with self.subTest(bad=bad):
                self.assertIn(said, ' ; '.join(broken.keymap_problems()))
        kernel = _js('common/js/surfaces/wama-surface.js')
        self.assertIn('global.WamaKeys.remap(brick, surface.keys[brick]);', kernel)
        # The page mounts its bricks by the common guarded mount (`mountOne`, 2026-11-16).
        page = kernel[kernel.index('function mount(root, config)'):]
        self.assertLess(page.index('WamaKeys.remap(brick'), page.index('mountOne(rec.slot.brick'),
                        'the preset is given before any brick mounts')

    @staticmethod
    def _keyboard_table(v8, brick, override):
        """`{key: action}` of the NAMED keys of a brick and of an override, as `wama-keys.js`
        resolves them — each key pressed for real (`WamaKeys.action`)."""
        from wama.common.surfaces import BRICKS
        defaults = {key: name for s in BRICKS[brick].shortcuts for key, name in zip(s.keys, s.names)}
        return json.loads(v8.eval(
            '(function (d, o) { var K = window.WamaKeys, t = {}; K.remap("b", o);'
            ' var keys = Object.keys(d); Object.keys(o).forEach(function (n) { keys = keys.concat(o[n]); });'
            ' keys.forEach(function (k) { var parts = k === "+" ? ["+"] : k.split("+"), name = parts.pop();'
            '   var e = {code: name, key: name, ctrlKey: parts.indexOf("Ctrl") >= 0,'
            '            altKey: parts.indexOf("Alt") >= 0, shiftKey: parts.indexOf("Shift") >= 0};'
            '   var a = K.action(e, "b", d); if (a) t[k] = a; });'
            ' K.remap("b", null); return JSON.stringify(t); })'
            f'({json.dumps(defaults)}, {json.dumps(override)})'))

    def test_the_transport_reads_an_action_and_its_table_matches_the_registry(self):
        """2026-11-12 (Fabien : shortcuts a user, or an application, can override) — the transport
        no longer tests a key : it asks the common keyboard for the ACTION of a keystroke, from its
        table (`WamaAxis.TRANSPORT_KEYS`). That table and the registry say the same thing, key by
        key and name by name ; the viewer names a subset of it."""
        import re

        from wama.common.surfaces import BRICKS, load_all
        load_all()
        axis = _js('common/js/wama-axis.js')
        block = axis.split('var TRANSPORT_KEYS = {', 1)[1].split('};', 1)[0]
        table = dict(re.findall(r"'([^']+)':\s*'(\w+)'", block))
        declared = {key: name for s in BRICKS['media_transport'].shortcuts if s.scope == 'page'
                    for key, name in zip(s.keys, s.names)}
        self.assertEqual(declared, table)
        for shortcut in BRICKS['media_transport'].shortcuts:
            if shortcut.scope == 'page':
                self.assertEqual(len(shortcut.keys), len(shortcut.names), shortcut.keys)
        # The viewer CONTAINS the transport (2026-12-08) : its magnéto keys are the transport's,
        # inherited (`keys_of`, `part`), resolved by its preset — none written in its declaration.
        from wama.common.surfaces import keys_of, resolve_shortcuts
        viewer = {key: name for s in keys_of('media_viewer') if s.part == 'media_transport'
                  for key, name in zip(s.keys, s.names)}
        preset = BRICKS['media_viewer'].part_keys['media_transport']
        expected = {key: name for s in resolve_shortcuts(BRICKS['media_transport'].shortcuts, preset)
                    if s.scope == 'page' for key, name in zip(s.keys, s.names)}
        # All of them, ←/→ included : the transport goes first in the cascade (`_composed`).
        self.assertEqual(expected, viewer)
        self.assertFalse(any(set(s.names) & set(table.values()) for s in BRICKS['media_viewer'].shortcuts),
                         'no transport action is copied into the viewer any more')
        self.assertNotIn("case 'KeyL'", axis, 'no key is tested by hand any more')
        self.assertIn('Keys.action(e, owner, defaults)', axis)
        # The tempo keys are written ONCE (`tempo_shortcuts`, revérification of 2026-12-06 : two
        # copies whose labels had already drifted) : both bricks carry them, keys, labels and names.
        from wama.common.surfaces import tempo_shortcuts
        written = [(s.keys, s.action, s.names) for s in tempo_shortcuts()]
        for brick in ('media_transport', 'media_viewer', 'item_preview'):
            with self.subTest(brick=brick):
                carried = [(s.keys, s.action, s.names) for s in keys_of(brick)
                           if set(s.names) & {n for _k, _a, names in written for n in names}]
                self.assertEqual(written, carried)
        # The other bricks (timeline, writing, segments, boxes, queue, score) are held by the generic
        # guard `EveryKeyTableFollowsTheRegistryTest` : it reads a LITERAL call
        # `WamaKeys.action(e, '<brick>', TABLE)`, which the transport — read under another name,
        # for the surfaces and the viewer alike — is not.

    def test_an_action_is_resolved_from_the_defaults_then_from_an_override(self):
        """`WamaKeys.action` : the key by its position (`KeyJ`, `Shift+ArrowLeft`) or by the character
        it produces (`,` — wherever the layout puts it) ; `remap` gives an action other keys, by its
        NAME, and leaves the other actions theirs. Counterproof inside : without the override the
        old key still answers."""
        from py_mini_racer import MiniRacer
        v8 = MiniRacer()
        v8.eval(KeyDispatcherTest.SETUP + _js('common/js/wama-keys.js'))
        out = v8.eval('''(function () {
            var K = window.WamaKeys, table = {'KeyJ': 'reverse', 'Shift+ArrowLeft': 'far', ',': 'step_back',
                                              'Alt+KeyL': 'follow', 'Enter': 'edit', 'Ctrl+Enter': 'cut'};
            function ev(code, key, mods) { return Object.assign({code: code, key: key}, mods || {}); }
            var before = [K.action(ev('KeyJ', 'j'), 'x', table),
                          K.action(ev('ArrowLeft', 'ArrowLeft', {shiftKey: true}), 'x', table),
                          K.action(ev('ArrowLeft', 'ArrowLeft'), 'x', table),
                          K.action(ev('KeyM', ','), 'x', table),            // AZERTY : « , » is on M
                          K.action(ev('Comma', ',', {ctrlKey: true}), 'x', table)];
            K.remap('x', {reverse: ['KeyH'], step_back: []});
            var after = [K.action(ev('KeyJ', 'j'), 'x', table), K.action(ev('KeyH', 'h'), 'x', table),
                         K.action(ev('KeyM', ','), 'x', table),
                         K.action(ev('ArrowLeft', 'ArrowLeft', {shiftKey: true}), 'x', table),
                         K.action(ev('KeyJ', 'j'), 'other', table)];
            K.remap('x', null);
            return {before: before, after: after, back: K.action(ev('KeyJ', 'j'), 'x', table),
                    shifted: [K.action(ev('KeyJ', 'J', {shiftKey: true}), 'x', table),
                              K.action(ev('KeyJ', 'j', {shiftKey: true, ctrlKey: true}), 'x', table),
                              K.action(ev('KeyL', 'L', {shiftKey: true, altKey: true}), 'x', table),
                              K.action(ev('KeyL', 'l', {altKey: true, ctrlKey: true}), 'x', table)],
                    numpad: [K.action(ev('NumpadEnter', 'Enter'), 'x', table),
                             K.action(ev('NumpadEnter', 'Enter', {ctrlKey: true}), 'x', table),
                             K.action(ev('NumpadEnter', 'Enter', {shiftKey: true}), 'x', table)],
                    letters: (function () {
                        var t = {'Ctrl+z': 'undo', 'Ctrl+Shift+z': 'redo', 'Ctrl+y': 'redo'};
                        return [K.action(ev('KeyW', 'z', {ctrlKey: true}), 'h', t),   // AZERTY : Z is on W
                                K.action(ev('KeyW', 'Z', {ctrlKey: true, shiftKey: true}), 'h', t),
                                K.action(ev('KeyY', 'Y', {ctrlKey: true, shiftKey: true}), 'h', t),
                                K.action(ev('KeyZ', 'z', {metaKey: true}), 'h', t),
                                K.action(ev('KeyZ', 'z', {ctrlKey: true, altKey: true}), 'h', t),
                                K.action(ev('KeyZ', 'z'), 'h', t)];
                    })()};
        })()''')
        self.assertEqual(['undo', 'redo', 'redo', 'undo', None, None], list(out['letters']),
                         'a letter said by its CHARACTER can name Shift too (Ctrl+Shift+z redoes), and '
                         'Shift never takes away the one that does not (Ctrl+Shift+y)')
        self.assertEqual(['edit', 'cut', 'edit'], list(out['numpad']),
                         'a NAMED key is also read at what it produces : the Enter of the numeric pad '
                         'has another place and the same name')
        self.assertEqual(['reverse', None, 'follow', None], list(out['shifted']),
                         'Shift never takes a key away (Alt+Shift+L still follows) ; Ctrl and Alt '
                         'always make another key')
        self.assertEqual(['reverse', 'far', None, 'step_back', None], list(out['before']))
        self.assertEqual([None, 'reverse', None, 'far', 'reverse'], list(out['after']),
                         'the overridden action moved, a silenced one is gone, the others kept theirs')
        self.assertEqual('reverse', out['back'])

    def test_the_release_of_a_key_goes_to_the_one_who_took_its_press(self):
        """2026-11-12 — the common keyboard only gave out the PRESS : the Touch mode of the writing
        brick (R held) and the transport (Space on a clicked button) each listened to the page's
        `keyup` on their side. The release now goes to the owner that took the press of that key,
        and to nobody else ; a press nobody took has no release."""
        from py_mini_racer import MiniRacer
        v8 = MiniRacer()
        v8.eval(KeyDispatcherTest.SETUP + _js('common/js/wama-keys.js'))
        out = v8.eval('''(function () {
            var ups = [];
            window.WamaKeys.register({owner: 'a', scope: 'page',
                handle: function (e) { return e.code === 'KeyR'; },
                up: function (e) { ups.push('a:' + e.code); }});
            window.WamaKeys.register({owner: 'b', scope: 'page',
                handle: function (e) { return e.code === 'Space'; },
                up: function (e) { ups.push('b:' + e.code); }});
            function fire(kind, code) {
                var e = {target: el('page'), code: code, key: code, defaultPrevented: false,
                         preventDefault: function () { this.defaultPrevented = true; }};
                (handlers[kind] || []).forEach(function (fn) { fn(e); });
            }
            fire('keydown', 'KeyR'); fire('keyup', 'KeyR');
            fire('keyup', 'KeyR');                               // already released : nothing
            fire('keydown', 'KeyX'); fire('keyup', 'KeyX');      // nobody took it : nothing
            fire('keydown', 'Space'); fire('keyup', 'Space');
            return ups;
        })()''')
        self.assertEqual(['a:KeyR', 'b:Space'], list(out))
        for path in ('common/js/wama-axis.js', 'common/js/surfaces/brick-playback-writing.js'):
            self.assertNotIn("addEventListener('keyup'", _js(path), path)

    def test_the_surface_serves_the_declarations_and_the_page_help_lists_them(self):
        from wama.common.surfaces import key_label, surface
        served = surface('transcriber', 'correct').to_dict()['bricks']
        labels = {s['label']: s for s in served['media_transport']['shortcuts']}
        self.assertEqual('page', labels['J / K / L']['scope'])
        self.assertEqual('partout sur la page', labels['J / K / L']['where'])
        self.assertIn('Ctrl+Espace', labels)
        self.assertEqual('Maj+← / Maj+→',
                         ' / '.join(key_label(k) for k in ('Shift+ArrowLeft', 'Shift+ArrowRight')))
        kernel = _js('common/js/surfaces/wama-surface.js')
        self.assertIn('shortcuts: function', kernel)
        # 2026-10-29 : l'aide de la PAGE les liste (en-tête, touche « ? »), plus la brique Actions.
        self.assertIn('controls.addShortcuts(ctx.shortcuts);', kernel)
        self.assertNotIn('ctx.shortcuts()', _js('common/js/surfaces/brick-card-history.js'))
        self.assertNotIn("var help = 'Transport", _js('common/js/wama-transport.js'),
                         'the transport no longer writes its keys beside the registry')


ABC = 'X:1\nM:4/4\nL:1/8\nQ:1/4=80\nK:C\nC2 D2 E2 F2|G8|\n'


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class ComposerScoreSurfaceTest(TestCase):
    """The composer's `score` surface : a score written by EITHER of two alternative processes is
    edited as text ; correcting it keeps the original as a version, then stales the render."""

    def setUp(self):
        from wama.common.utils.media_paths import app_media_dir, get_app_media_path
        from wama.composer.models import ComposerGeneration
        _remove_throwaway_media(self)
        self.user = get_user_model().objects.create_user('score_owner', password='x')
        out = get_app_media_path('composer', self.user.id, 'output')
        out.mkdir(parents=True, exist_ok=True)
        (out / 'score_extracted.abc').write_text(ABC, encoding='utf-8')
        self.rel = f"{app_media_dir('composer', self.user.id, 'output')}/score_extracted.abc"
        self.gen = ComposerGeneration.objects.create(user=self.user, prompt='pop', extracted_score=self.rel)
        self.base = f'/common/surface/composer/score/{self.gen.pk}/'
        self.client.force_login(self.user)

    def _save(self, value, base=None):
        body = {'value': value, **({'base': base} if base else {})}
        return self.client.post(self.base + 'save/', json.dumps(body), content_type='application/json')

    def test_the_page_opens_on_the_score_the_viewer_asks_for_and_on_no_other(self):
        """2026-11-15 : « Éditer » of the viewer's score face opens the page on THAT score
        (`?field=`, one of the `also_edits`) ; a field the surface does not edit is ignored."""
        from wama.common.surface_views import _requested_field
        from wama.common.surfaces import surface
        score = surface('composer', 'score')
        self.assertEqual('parts_score', _requested_field(score, self.gen, 'parts_score'))
        self.assertEqual('', _requested_field(score, self.gen, 'audio_output'))
        self.assertEqual('', _requested_field(score, self.gen, ''))
        page = self.client.get(self.base + '?field=parts_score')
        self.assertEqual(200, page.status_code)
        self.assertEqual('parts_score', page.context['config']['field'])

    def test_the_page_composes_the_score_the_transport_and_the_versions(self):
        from wama.common.surfaces import surface
        score = surface('composer', 'score')
        self.assertEqual(['score_view', 'media_transport', 'score_view', 'text_sections',
                          'card_history', 'card_versions', 'stem_mixer'],
                         [s.brick for s in score.slots])
        view = score.slots[0]
        from wama.common.surfaces import GRID_COLUMNS
        self.assertEqual((0, GRID_COLUMNS), (view.x, view.w), 'the input score, the whole width')
        self.assertEqual(('parts_score',), score.also_edits)
        self.assertEqual('reference_score', score.fields[0])
        # 2026-11-19 (Fabien, 18/11) : two « Partition » views, ONE list of origins and forms — the
        # first opens on what the page edits, the second on the score of the song produced.
        rendered = score.slots[2]
        self.assertIs(view.options['versions'], rendered.options['versions'])
        self.assertEqual(('', 'Audio généré'), (view.options.get('origin', ''), rendered.options['origin']))
        for version in view.options['versions']:
            with self.subTest(version=(version['origin'], version.get('form'))):
                edits = version.get('edits')
                self.assertTrue(edits is None or edits == '' or edits in score.also_edits,
                                'a version edits the main field or one of the `also_edits`')
                if version.get('role'):
                    self.assertIn(version['role'], score.reads)
                    self.assertIn(version['role'], score.texts, 'a score read as text')
                self.assertTrue(edits is not None or version.get('role'), 'shown somehow')
                self.assertIn(version.get('lyrics'), score.reads, 'its own sung words')
                if version.get('same_as'):
                    self.assertIn(version['same_as'], score.fields)
        scripts = score.scripts()
        self.assertLess(scripts.index('vendors/abcjs-6.4.4/abcjs-basic-min.js'),
                        scripts.index('common/js/surfaces/brick-score-view.js'))
        self.assertEqual(1, scripts.count('common/js/wama-axis.js'), 'one axis module for two bricks')
        page = self.client.get(self.base)
        self.assertEqual(200, page.status_code)
        self.assertContains(page, 'abcjs-6.4.4/abcjs-basic-min.js')
        self.assertContains(page, 'brick-media-transport.js')
        # Another step than the one « Appliquer » replays (2026-11-17, « Rendre le mixage ») : the
        # route of the ▶ with the step as a slot, and the box that switches each optional step on,
        # read from the pipeline of the element (`ctx.run`).
        from wama.composer.function_specs import PIPELINE
        config = page.context['config']
        # The slot is SERVED with the route : the page replaces what the server named, never a copy.
        self.assertTrue(config['process_url'].endswith(f"/{config['process_slot']}/"), config['process_url'])
        self.assertEqual({s.key: s.toggle for s in PIPELINE.specs if s.toggle}, config['toggles'])
        self.assertEqual('remix_stems', config['toggles']['remix'])
        # The element named to the common readings of a card (the question before the ▶ of a step).
        self.assertEqual('composer', config['app'])
        self.assertIsNotNone(config['pk'])
        # … by the PREVIEW key of its model, the one of the history route — not the name of the app
        # of the surface (a model of domain has its own key ; second fresh-eyes review, 2026-12-24).
        from unittest import mock as _mock
        from wama.common.utils.preview_registry import PreviewRegistry
        with _mock.patch.object(PreviewRegistry, 'key_of', return_value='composer.other') as key_of:
            self.assertEqual('composer.other', self.client.get(self.base).context['config']['app'])
            self.assertEqual('composer', key_of.call_args.kwargs.get('prefer'))
        # The axis and the shuttle belong to the BASE page since 2026-11-05 (the common preview puts
        # its videos on the axis) : the surface asks for them, and does not load them again — two
        # executions, two listeners (`surface_views.page_scripts`).
        import re
        from collections import Counter
        html = page.content.decode()
        loaded = Counter(re.findall(r'<script src="[^"]*?/static/([\w./-]+\.js)', html))
        self.assertEqual({}, {s: n for s, n in loaded.items() if n > 1})
        for module in ('common/js/wama-axis.js', 'common/js/wama-shuttle.js'):
            self.assertEqual(1, loaded[module], module)
        self.assertLess(html.index('common/js/wama-axis.js'), html.index('brick-media-transport.js'),
                        'the axis is there before the brick that uses it')

    def test_the_transport_offers_the_input_beside_the_render(self):
        """2026-10-26, Fabien : « avoir le choix de l'audio à jouer entrée/sortie pour pouvoir
        comparer ». The cover is the card's INPUT (the Entrée face's declaration), not a process
        output : `sources_of` puts it first, the render stays the default (empty key). Ports come
        from the catalogue, absent in the test base : the two port readings are the live ones."""
        from unittest import mock
        from wama.common.surfaces import INPUT_SOURCE, surface
        from wama.common.utils.media_paths import app_media_dir, get_app_media_path
        folder = get_app_media_path('composer', self.user.id, 'output')
        for name in ('cover.mp3', 'render.wav'):
            (folder / name).write_bytes(b'\0' * 64)
        rel = app_media_dir('composer', self.user.id, 'output')
        type(self.gen).objects.filter(pk=self.gen.pk).update(
            melody_reference=f'{rel}/cover.mp3', audio_output=f'{rel}/render.wav')
        self.gen.refresh_from_db()
        found = surface('composer', 'score')
        ports = (mock.patch('wama.common.utils.preview_utils._input_port_group', return_value='travail'),
                 mock.patch('wama.common.utils.preview_utils._work_natures',
                            return_value={'audio', 'score'}))
        with ports[0], ports[1]:
            versions = found.sources_of(self.gen, 'audio')
            self.assertEqual([(INPUT_SOURCE, 'Entrée', f'{rel}/cover.mp3'),
                              ('', 'Rendu', f'{rel}/render.wav')],
                             [(v['key'], v['label'], v['name']) for v in versions])
            with mock.patch('wama.common.surface_views._server_peaks', return_value=None):
                served = self.client.get(self.base + 'data/').json()['sources']['audio']
            self.assertEqual([INPUT_SOURCE, ''], [v['key'] for v in served])
            self.assertTrue(served[0]['url'].endswith('cover.mp3'))
            with mock.patch('wama.common.utils.waveform.dense_peaks',
                            return_value={'status': 'pending'}) as peaks:
                self.client.get(self.base + f'data/?only=peaks&role=audio&source={INPUT_SOURCE}')
            self.assertEqual(f'{rel}/cover.mp3', peaks.call_args.args[0])
        # Counter-checks : a reference is never the input ; an input already among the versions
        # (the transcriber's, whose read field IS its input) is not offered twice.
        with mock.patch('wama.common.utils.preview_utils._input_port_group', return_value='travail'), \
                mock.patch('wama.common.utils.preview_utils._work_natures', return_value={'score'}):
            self.assertEqual([], found.sources_of(self.gen, 'audio'), 'audio not a work nature')
        type(self.gen).objects.filter(pk=self.gen.pk).update(melody_reference=f'{rel}/render.wav')
        self.gen.refresh_from_db()
        with ports[0], ports[1]:
            self.assertEqual([], found.sources_of(self.gen, 'audio'), 'one file, one version')
        # No render (2026-11-12, #1516 : the render became optional on 2026-11-07) : the input
        # ALONE is the one thing to listen to — it stays offered, the read field being empty.
        type(self.gen).objects.filter(pk=self.gen.pk).update(melody_reference=f'{rel}/cover.mp3',
                                                             audio_output='')
        self.gen.refresh_from_db()
        with ports[0], ports[1]:
            self.assertEqual([(INPUT_SOURCE, f'{rel}/cover.mp3')],
                             [(v['key'], v['name']) for v in found.sources_of(self.gen, 'audio')])

    def test_a_track_offers_its_whole_song_and_a_step_index_is_never_listened_to(self):
        """2026-12-24, Fabien : « une card piste non modifiée devrait suivre la card source […] et
        permettre le switch de source de lecture pour comparaison ». A separated track nothing cuts
        offers the input of its ORIGIN card beside its own, saying whose time axis it holds
        (`axis_of`) — to an account that sees that origin only. And the output of a step is a
        version only when its FILE is of the kind read : the stems index of a separation (a JSON)
        was offered to the transport (#1632, #1859)."""
        from unittest import mock
        from wama.common.services.process_pipeline import AppPipeline
        from wama.common.surfaces import INPUT_SOURCE, ORIGIN_SOURCE, surface
        from wama.common.utils.media_paths import app_media_dir, get_app_media_path
        folder = get_app_media_path('composer', self.user.id, 'output')
        for name in ('cover.mp3', 'voice.wav', 'stems.json'):
            (folder / name).write_bytes(b'\0' * 64)
        rel = app_media_dir('composer', self.user.id, 'output')
        model = type(self.gen)
        model.objects.filter(pk=self.gen.pk).update(melody_reference=f'{rel}/cover.mp3')
        self.gen.refresh_from_db()
        track = model.objects.create(user=self.user, prompt='pop', derived_from=self.gen,
                                     derived_role='vocals', melody_reference=f'{rel}/voice.wav',
                                     extracted_score=self.rel)      # a score : its page opens
        found = surface('composer', 'score')
        other = get_user_model().objects.create_user('score_guest', password='x')
        ports = (mock.patch('wama.common.utils.preview_utils._input_port_group', return_value='travail'),
                 mock.patch('wama.common.utils.preview_utils._work_natures',
                            return_value={'audio', 'score'}))
        with ports[0], ports[1]:
            offered = found.sources_of(track, 'audio', viewer=self.user)
            self.assertEqual([(INPUT_SOURCE, f'{rel}/voice.wav', None),
                              (ORIGIN_SOURCE, f'{rel}/cover.mp3', INPUT_SOURCE)],
                             [(v['key'], v['name'], v.get('axis_of')) for v in offered])
            # Counter-checks : nobody named, an account that does not see the origin, a card of its
            # own, an extract (its own bounds), a cut anywhere in the line.
            alone = [(INPUT_SOURCE, f'{rel}/voice.wav')]
            for viewer in (None, other):
                self.assertEqual(alone, [(v['key'], v['name'])
                                         for v in found.sources_of(track, 'audio', viewer=viewer)])
            self.assertNotIn(ORIGIN_SOURCE, [v['key'] for v in
                                             found.sources_of(self.gen, 'audio', viewer=self.user)])
            model.objects.filter(pk=track.pk).update(derived_role='segment:1.000-2.000')
            self.assertEqual(alone, [(v['key'], v['name']) for v in found.sources_of(
                model.objects.get(pk=track.pk), 'audio', viewer=self.user)])
            model.objects.filter(pk=track.pk).update(derived_role='vocals')
            track = model.objects.get(pk=track.pk)
            for cut in (self.gen.pk, track.pk):             # in its origin, in the track itself
                with mock.patch('wama.common.utils.media_marks.card_cuts', side_effect=lambda card, cut=cut: (
                        {'work_audio': [[1.0, 2.0]]} if card.pk == cut else {})):
                    self.assertEqual(alone, [(v['key'], v['name']) for v in
                                             found.sources_of(track, 'audio', viewer=self.user)])
            # Served to the page with its axis, and its fine peaks read on the ORIGIN's file.
            with mock.patch('wama.common.surface_views._server_peaks', return_value=None):
                served = self.client.get(
                    f'/common/surface/composer/score/{track.pk}/data/?only=state').json()['sources']['audio']
            self.assertEqual([(INPUT_SOURCE, None), (ORIGIN_SOURCE, INPUT_SOURCE)],
                             [(v['key'], v.get('axis_of')) for v in served])
            self.assertTrue(served[1]['url'].endswith('cover.mp3'))
            with mock.patch('wama.common.utils.waveform.dense_peaks',
                            return_value={'status': 'pending'}) as peaks:
                self.client.get(f'/common/surface/composer/score/{track.pk}/data/'
                                f'?only=peaks&role=audio&source={ORIGIN_SOURCE}')
            self.assertEqual(f'{rel}/cover.mp3', peaks.call_args.args[0])
            # The index of the stems, an output of a step declared of the kind of its stems.
            rendered = {'separate': f'{rel}/stems.json'}
            with mock.patch.object(AppPipeline, 'output_of',
                                   side_effect=lambda item, key, model_key=None: rendered.get(key, '')):
                self.assertEqual([(INPUT_SOURCE, f'{rel}/cover.mp3')],
                                 [(v['key'], v['name'])
                                  for v in found.sources_of(self.gen, 'audio', viewer=self.user)])
                rendered['separate'] = f'{rel}/voice.wav'           # a step that renders a SOUND stays
                self.assertIn(('separate', f'{rel}/voice.wav'),
                              [(v['key'], v['name'])
                               for v in found.sources_of(self.gen, 'audio', viewer=self.user)])

    def test_the_filled_alternative_is_the_one_edited(self):
        from wama.common.surfaces import surface
        score = surface('composer', 'score')
        self.assertEqual('extracted_score', score.edited(self.gen))
        data = self.client.get(self.base + 'data/').json()
        self.assertEqual(ABC, data['value'])
        self.assertEqual('', data['reads']['audio'], 'no render yet : nothing to play')
        type(self.gen).objects.filter(pk=self.gen.pk).update(planned_score=self.rel)
        self.gen.refresh_from_db()
        self.assertEqual('planned_score', score.edited(self.gen), 'the declared order decides')

    def test_a_correction_undoes_back_to_the_original_and_stales_the_render(self):
        from wama.common.models import ItemRevision
        from wama.common.services import process_runs
        from wama.composer.function_specs import PIPELINE
        # Une card de COVER dont le modèle reprend l'audio par sa partition : celle pour qui
        # l'extraction a lieu — et dont le rendu suit la partition qu'on corrige. Une ligne
        # d'extraction ne compte que pour elle (`AppPipeline.still_counts`, 2026-10-21) : avec le
        # modèle par défaut (MusicGen, sans partition) et sans audio, le rendu ne la lirait pas.
        # Ce modèle, le catalogue le dit (`ProcessSpec.needs`, 2026-11-06) : YuE2 suit une partition
        # sans prendre l'audio.
        from wama.composer.tests_pipeline import SCORE_MODEL, catalogue_rows
        catalogue_rows()
        type(self.gen).objects.filter(pk=self.gen.pk).update(
            model=SCORE_MODEL, melody_reference=self.rel.replace('score_extracted.abc', 'cover.wav'))
        self.gen.refresh_from_db()
        process_runs.succeed(self.gen, 'extract_score', output_ref=self.rel, process_key='composer.extract_score',
                             settings_snapshot=PIPELINE.snapshot(PIPELINE.spec('extract_score'), self.gen))
        process_runs.succeed(self.gen, 'render', process_key='composer.render',
                             settings_snapshot=PIPELINE.snapshot(PIPELINE.spec('render'), self.gen))
        token = self.client.get(self.base + 'data/').json()['token']
        corrected = ABC.replace('C2 D2', 'D2 D2')
        res = self._save(corrected, base=token)
        self.assertEqual(200, res.status_code, res.content)
        self.assertIn('render', res.json()['stale'], 'the render follows the corrected score')
        self.assertFalse(ItemRevision.objects.filter(app='composer', object_id=self.gen.pk,
                                                     origin='manual').exists(),
                         'a correction is a gesture of the card, no revision (2026-12-13)')
        from wama.common.services import card_history
        self.gen.refresh_from_db()
        card_history.step(self.gen, target='edit:extracted_score', user=self.user)
        self.assertEqual(ABC, self.client.get(self.base + 'data/').json()['value'],
                         'undoing the correction gives the extracted original back')

    def test_the_full_score_is_edited_like_the_reduced_one(self):
        """2026-10-22, Fabien : « pourquoi la partition complète se lit seulement ? » — a second
        edited field (`Surface.also_edits`), read, written and versioned by `field`."""
        from wama.common.models import ItemRevision
        empty = self.client.get(self.base + 'data/?field=parts_score').json()
        self.assertEqual('', empty['value'], 'no full score yet')
        refused = self.client.post(self.base + 'save/', json.dumps({'value': 'X:1\n', 'field': 'parts_score'}),
                                   content_type='application/json')
        self.assertEqual(400, refused.status_code, 'an empty full score is not created from here')
        parts = self.rel.replace('score_extracted.abc', 'score_parts.abc')
        (Path(settings.MEDIA_ROOT) / parts).write_text('X:1\nV:I0\nK:C\nC4|\n', encoding='utf-8')
        type(self.gen).objects.filter(pk=self.gen.pk).update(parts_score=parts)
        data = self.client.get(self.base + 'data/?field=parts_score').json()
        self.assertEqual(('X:1\nV:I0\nK:C\nC4|\n', 'parts_score'), (data['value'], data['field']))
        self.assertEqual(ABC, self.client.get(self.base + 'data/').json()['value'],
                         'without `field`, the reduced score')
        res = self.client.post(self.base + 'save/', json.dumps(
            {'value': 'X:1\nV:I0\nK:C\nD4|\n', 'field': 'parts_score', 'base': data['token']}),
            content_type='application/json')
        self.assertEqual(200, res.status_code, res.content)
        self.assertEqual([], res.json()['stale'], 'the render does not read the full score')
        self.assertEqual('X:1\nV:I0\nK:C\nD4|\n', (Path(settings.MEDIA_ROOT) / parts).read_text(encoding='utf-8'))
        self.assertEqual(ABC, (Path(settings.MEDIA_ROOT) / self.rel).read_text(encoding='utf-8'),
                         'the reduced score is untouched')
        self.assertFalse(ItemRevision.objects.filter(app='composer', object_id=self.gen.pk,
                                                     origin='manual').exists())
        from wama.common.services import card_history
        self.gen.refresh_from_db()
        card_history.step(self.gen, target='edit:parts_score', user=self.user)
        self.assertEqual('X:1\nV:I0\nK:C\nC4|\n', (Path(settings.MEDIA_ROOT) / parts).read_text(encoding='utf-8'),
                         'undoing gives the produced full score back')

    def test_a_field_outside_the_surface_is_never_edited(self):
        self.assertEqual(400, self.client.get(self.base + 'data/?field=audio_output').status_code)
        res = self.client.post(self.base + 'save/', json.dumps({'value': 'x', 'field': 'prompt'}),
                               content_type='application/json')
        self.assertEqual(400, res.status_code)
        self.assertEqual(400, self.client.get(self.base + 'revisions/?field=prompt').status_code)

    def test_only_the_score_is_kept_never_the_render(self):
        from wama.common.services.revisions import record_revision
        audio = Path(settings.MEDIA_ROOT) / self.rel.replace('score_extracted.abc', 'song.wav')
        audio.write_bytes(b'RIFF' + b'\0' * 64)
        type(self.gen).objects.filter(pk=self.gen.pk).update(audio_output=self.rel.replace('.abc', '.wav')
                                                             .replace('score_extracted', 'song'))
        self.gen.refresh_from_db()
        record_revision('composer', self.gen, output_fields=['audio_output', 'extracted_score'])
        self.gen.refresh_from_db()
        self.assertEqual(['extracted_score'], [e['field'] for e in self.gen.kept_outputs],
                         'a render is redone from its score : twenty copies of it are not kept')

    def test_the_beat_grid_of_the_audio_is_served_on_demand(self):
        """A real click track at 120 per minute : the grid finds a beat every half second, and
        the first and last attacks a score without marks is set on (2026-11-15)."""
        import soundfile as sf
        rate = 22050
        track = np.zeros(rate * 12, dtype=np.float32)
        burst = np.sin(2 * np.pi * 880 * np.arange(int(0.03 * rate)) / rate).astype(np.float32)
        for start in range(int(0.5 * rate), len(track) - len(burst), int(0.5 * rate)):
            track[start:start + len(burst)] = burst
        rel = self.rel.replace('score_extracted.abc', 'clicks.wav')
        sf.write(str(Path(settings.MEDIA_ROOT) / rel), track, rate)
        type(self.gen).objects.filter(pk=self.gen.pk).update(audio_output=rel)
        grid = self.client.get(self.base + 'data/?only=rhythm&role=audio').json()['rhythm']
        gaps = np.diff(grid['beats'])
        self.assertAlmostEqual(0.5, float(np.median(gaps)), delta=0.03)
        self.assertAlmostEqual(0.5, grid['first_onset'], delta=0.05, msg='the first click')
        self.assertAlmostEqual(11.5, grid['last_onset'], delta=0.05, msg='the last click')
        self.assertNotIn('chroma', grid, 'nothing guesses on the pitches any more')
        self.assertIsNone(self.client.get(self.base + 'data/?only=rhythm&role=nope').json()['rhythm'])

    def test_the_beat_grid_is_that_of_the_version_listened_to(self):
        """2026-11-18 (Fabien : « la synchro en preview n'est pas du tout gérée ») : the grid was
        that of the role's field ALONE — the composer's render. A cover WITHOUT a render (Plus d'eau,
        #1632) had no attack to follow, page and viewer alike, while its score follows the INPUT.
        The grid is now that of a VERSION of the medium (`?source=`, `Surface.sources_of`) — only
        one the surface offers — and the brick asks for the one listened to."""
        import soundfile as sf
        rate = 22050
        track = np.zeros(rate * 12, dtype=np.float32)
        burst = np.sin(2 * np.pi * 880 * np.arange(int(0.03 * rate)) / rate).astype(np.float32)
        for start in range(int(0.5 * rate), len(track) - len(burst), int(0.5 * rate)):
            track[start:start + len(burst)] = burst
        from unittest import mock

        from wama.common.surfaces import INPUT_SOURCE, Surface
        rel = self.rel.replace('score_extracted.abc', 'cover.wav')
        sf.write(str(Path(settings.MEDIA_ROOT) / rel), track, rate)
        type(self.gen).objects.filter(pk=self.gen.pk).update(melody_reference=rel, audio_output='')
        self.assertIsNone(self.client.get(self.base + 'data/?only=rhythm&role=audio').json()['rhythm'],
                          'no render : the role read has no attacks')
        # The versions the surface offers (`sources_of`, its own rule, tested with it) : the input.
        offered = [{'key': INPUT_SOURCE, 'label': 'Entrée', 'name': rel}]
        with mock.patch.object(Surface, 'sources_of', return_value=offered):
            grid = self.client.get(self.base + f'data/?only=rhythm&role=audio&source={INPUT_SOURCE}').json()['rhythm']
            named = self.client.get(self.base + 'data/?only=rhythm&role=audio&source=melody_reference').json()
        self.assertAlmostEqual(0.5, grid['first_onset'], delta=0.05, msg='the attacks of the input')
        self.assertIsNone(named['rhythm'], 'a field named by the page is never read')
        brick = _js('common/js/surfaces/brick-score-view.js')
        self.assertIn("(key ? '&source=' + encodeURIComponent(key) : '')", brick)
        self.assertIn('anchorsOf: gridKey', brick, 'the attacks hold on the audio they were read on')

    def test_an_unchanged_score_keeps_nothing(self):
        from wama.common.models import ItemRevision
        self.assertEqual(200, self._save(ABC).status_code)
        self.assertFalse(ItemRevision.objects.filter(app='composer', object_id=self.gen.pk).exists())

    def test_a_model_that_composes_without_a_score_says_so(self):
        from wama.composer.models import ComposerGeneration
        plain = ComposerGeneration.objects.create(user=self.user, prompt='rain', model='composer:musicgen-small')
        page = self.client.get(f'/common/surface/composer/score/{plain.pk}/')
        self.assertContains(page, 'compose sans partition')
        # An input AUDIO whose scores are simply not ticked (2026-11-13 : a STEM card inherits its
        # source's boxes) : the page names the declared steps to tick, not a model's limit.
        from wama.common.surfaces import surface
        from wama.composer.function_specs import PIPELINE
        cover = ComposerGeneration.objects.create(user=self.user, prompt='', model='composer:musicgen-small',
                                                  melody_reference='users/1/temp/stem.wav')
        ok, reason = surface('composer', 'score').can_open(cover)
        self.assertFalse(ok)
        self.assertNotIn('compose sans partition', reason)
        for key in ('extract_score', 'parts'):
            self.assertIn(f'« {PIPELINE.spec(key).label} »', reason)

    def test_a_card_with_only_its_full_score_opens_on_it(self):
        """2026-11-13 (real run : a separated stem, « Partition complète » only) : the page said
        « rien à éditer » while the surface declares the full score editable (`also_edits`). An
        empty main field yields to the first filled `also_edits` — opened, served, saved there."""
        from wama.common.surfaces import surface
        from wama.common.utils.media_paths import app_media_dir, get_app_media_path
        from wama.composer.models import ComposerGeneration
        (get_app_media_path('composer', self.user.id, 'output') / 'parts.abc').write_text(ABC)
        rel = app_media_dir('composer', self.user.id, 'output') + '/parts.abc'
        stem = ComposerGeneration.objects.create(user=self.user, prompt='', parts_score=rel,
                                                 melody_reference='users/1/temp/stem.wav')
        score = surface('composer', 'score')
        self.assertEqual((True, ''), score.can_open(stem))
        self.assertEqual('parts_score', score.target(stem))
        data = self.client.get(f'/common/surface/composer/score/{stem.pk}/data/').json()
        self.assertEqual(('parts_score', ABC), (data['field'], data['value']))
        # 2026-11-19 (two « Partition » views) : the page is told which MAIN score the card fills —
        # none here, so no « work score » is offered.
        self.assertEqual('', data['main'])
        # Counter-check : nothing filled at all — still nothing to edit.
        empty = ComposerGeneration.objects.create(user=self.user, prompt='', extract_parts=True,
                                                  melody_reference='users/1/temp/stem.wav')
        self.assertEqual(score.edited(empty), score.target(empty))
        # 2026-11-17 (Fabien : « si on l'a demandée, c'est elle qu'on veut voir ») : BOTH scores
        # filled, the PAGE opens on the full one (`edits_first` → `config.field`) ; without a field
        # the main one is still what is read and written — the reduced one stays a choice away.
        (get_app_media_path('composer', self.user.id, 'output') / 'plan.abc').write_text(ABC)
        both = ComposerGeneration.objects.create(
            user=self.user, prompt='', parts_score=rel,
            planned_score=app_media_dir('composer', self.user.id, 'output') + '/plan.abc')
        page = f'/common/surface/composer/score/{both.pk}/'
        self.assertEqual('parts_score', self.client.get(page).context['config']['field'])
        served = self.client.get(page + 'data/').json()
        self.assertEqual('planned_score', served['field'], 'no field asked : the main score, never the full one')
        self.assertEqual('planned_score', served['main'])
        self.assertEqual('planned_score', self.client.get(page + 'data/?field=parts_score').json()['main'],
                         'the main score does not depend on the field the page edits')
        self.assertEqual('planned_score', score.target(both))
        import dataclasses
        self.assertEqual('', dataclasses.replace(score, edits_first=()).opening_field(both),
                         'counterproof : undeclared, the page opens on the main score')
        self.assertEqual('', score.opening_field(empty), 'no full score : the main one')

    def test_someone_else_neither_reads_nor_writes(self):
        other = get_user_model().objects.create_user('score_other', password='x')
        self.client.force_login(other)
        self.assertEqual(404, self.client.get(self.base + 'data/').status_code)
        self.assertEqual(404, self._save('X:1\n').status_code)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class SuppliedScoreShownAsAbcTest(TestCase):
    """2026-11-10, Fabien : a score supplied as MIDI or MusicXML opens on the edit page by its ABC
    view. The supplied file is never rewritten ; a correction goes to a `.abc` beside it."""

    def setUp(self):
        from wama.common.utils.media_paths import app_media_dir, get_app_media_path
        from wama.composer.models import ComposerGeneration
        _remove_throwaway_media(self)
        self.user = get_user_model().objects.create_user('supplied_owner', password='x')
        self.folder = get_app_media_path('composer', self.user.id, 'input')
        self.folder.mkdir(parents=True, exist_ok=True)
        self.relative = app_media_dir('composer', self.user.id, 'input')
        self.gen = ComposerGeneration.objects.create(user=self.user, prompt='pop')
        self.base = f'/common/surface/composer/score/{self.gen.pk}/'
        self.client.force_login(self.user)

    def _supply(self, name, data) -> bytes:
        (self.folder / name).write_bytes(data)
        type(self.gen).objects.filter(pk=self.gen.pk).update(reference_score=f'{self.relative}/{name}')
        self.gen.refresh_from_db()
        return data

    @staticmethod
    def _midi() -> bytes:
        import io

        import mido
        track = mido.MidiTrack([mido.MetaMessage('track_name', name='Lead', time=0),
                                mido.MetaMessage('set_tempo', tempo=500000, time=0),
                                mido.MetaMessage('time_signature', numerator=4, denominator=4, time=0),
                                mido.Message('program_change', program=65, time=0)])
        for pitch in (60, 62, 64, 65):
            track.append(mido.Message('note_on', note=pitch, velocity=90, time=0))
            track.append(mido.Message('note_off', note=pitch, velocity=0, time=480))
        out = io.BytesIO()
        mido.MidiFile(tracks=[track], ticks_per_beat=480).save(file=out)
        return out.getvalue()

    def _save(self, value, base):
        return self.client.post(self.base + 'save/', json.dumps({'value': value, 'base': base}),
                                content_type='application/json')

    def test_a_supplied_midi_opens_as_abc_with_what_it_says(self):
        supplied = self._supply('take.mid', self._midi())
        data = self.client.get(self.base + 'data/').json()
        self.assertEqual('reference_score', data['field'])
        self.assertIn('T:take', data['value'])
        self.assertIn('%%MIDI program 65', data['value'], 'the instrument of the MIDI is kept')
        self.assertIn('C4D4E4F4|', data['value'])
        self.assertEqual(supplied, (self.folder / 'take.mid').read_bytes())

    def test_a_supplied_musicxml_opens_as_abc_plain_or_compressed(self):
        import io
        import zipfile

        from wama.common.tests.tests_score_input import MUSICXML_CDEF as MUSICXML, MXL_CONTAINER
        self._supply('sheet.musicxml', MUSICXML.encode('utf-8'))
        plain = self.client.get(self.base + 'data/').json()['value']
        self.assertIn('C D E F', plain)
        self.assertIn('T:sheet', plain, 'a file without a written title is named by its file')
        titled = MUSICXML.replace('<part-list>', '<work><work-title>Written</work-title></work><part-list>')
        self._supply('sheet.musicxml', titled.encode('utf-8'))
        self.assertIn('T:Written', self.client.get(self.base + 'data/').json()['value'])
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, 'w') as out:
            out.writestr('META-INF/container.xml', MXL_CONTAINER)
            out.writestr('score.xml', MUSICXML)
        self._supply('sheet.mxl', archive.getvalue())
        self.assertIn('C D E F', self.client.get(self.base + 'data/').json()['value'])

    def test_a_correction_goes_beside_the_source_and_the_render_follows_it(self):
        from wama.common.backends.yue2_3b_backend import YuE2Backend
        from wama.common.models import ItemRevision
        from wama.common.services import process_runs
        from wama.composer.function_specs import PIPELINE
        from wama.composer.tasks import _score_to_follow
        from wama.composer.tests_pipeline import SCORE_MODEL, catalogue_rows
        catalogue_rows()
        supplied = self._supply('take.mid', self._midi())
        type(self.gen).objects.filter(pk=self.gen.pk).update(model=SCORE_MODEL)
        self.gen.refresh_from_db()
        process_runs.succeed(self.gen, 'render', process_key='composer.render',
                             settings_snapshot=PIPELINE.snapshot(PIPELINE.spec('render'), self.gen))
        opened = self.client.get(self.base + 'data/').json()
        corrected = opened['value'].replace('C4D4', 'D4D4')
        res = self._save(corrected, opened['token'])
        self.assertEqual(200, res.status_code, res.content)
        self.assertIn('render', res.json()['stale'], 'the render follows the correction')
        self.gen.refresh_from_db()
        self.assertEqual(f'{self.relative}/take.abc', self.gen.reference_score.name)
        self.assertEqual(corrected, (self.folder / 'take.abc').read_text(encoding='utf-8'))
        self.assertEqual(supplied, (self.folder / 'take.mid').read_bytes(), 'the source stays as it is')
        self.assertEqual(corrected, self.client.get(self.base + 'data/').json()['value'])
        self.assertEqual(self.gen.reference_score.name, _score_to_follow(self.gen, SCORE_MODEL))
        self.assertIn('V: Vocal', YuE2Backend._score_abc(self.gen.reference_score.path),
                      'the engine reads the view it was never written for')
        self.assertFalse(ItemRevision.objects.filter(app='composer', object_id=self.gen.pk).exists(),
                         'a correction is a gesture of the card, no revision (2026-12-13)')
        from wama.common.services import card_history
        self.gen.refresh_from_db()
        card_history.step(self.gen, target='edit:reference_score', user=self.user)
        self.assertEqual(opened['value'], self.client.get(self.base + 'data/').json()['value'],
                         'undoing gives the supplied score back, by its ABC view')
        self.assertEqual(supplied, (self.folder / 'take.mid').read_bytes(), 'the source stays as it is')

    def test_the_view_saved_unchanged_writes_nothing(self):
        from wama.common.models import ItemRevision
        self._supply('take.mid', self._midi())
        opened = self.client.get(self.base + 'data/').json()
        self.assertEqual(200, self._save(opened['value'], opened['token']).status_code)
        self.gen.refresh_from_db()
        self.assertTrue(self.gen.reference_score.name.endswith('take.mid'))
        self.assertFalse((self.folder / 'take.abc').exists())
        self.assertFalse(ItemRevision.objects.filter(app='composer', object_id=self.gen.pk).exists())

    def test_an_unreadable_supplied_score_says_why(self):
        self._supply('broken.mid', b'not a midi file')
        res = self.client.get(self.base + 'data/')
        self.assertEqual(400, res.status_code)
        self.assertIn('broken.mid : partition illisible', res.json()['error'])
        self.assertEqual(200, self.client.get(self.base).status_code, 'the page opens and says it')

    def test_the_page_shows_the_reason_the_server_gives(self):
        """Seen on the served page : a 400 was shown as « Le serveur a répondu 400 ». `readAnswer` in
        V8 on the SERVED file, and every route that returns a reason goes through it."""
        from py_mini_racer import MiniRacer
        source = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js' / 'surfaces'
                  / 'wama-surface.js').read_text(encoding='utf-8')
        self.assertEqual(4, source.count('.then(readAnswer)'),
                         'the load, the save, the other field, the card history recounted')
        engine = MiniRacer()
        engine.eval('var window = {WamaApp: {jsonOrExplain: function () { return "generic"; }}};' + source)
        answer = ('window.WamaSurface.readAnswer({status: %d, json: function () { return {then: '
                  'function (done) { return done({error: "why"}); }}; }})')
        self.assertEqual({'error': 'why', 'httpStatus': 400},
                         json.loads(engine.eval('JSON.stringify(' + answer % 400 + ')')))
        self.assertEqual('generic', engine.eval(answer % 500))

    def test_an_abc_file_is_still_read_and_rewritten_in_place(self):
        self._supply('tune.abc', ABC.encode('utf-8'))
        opened = self.client.get(self.base + 'data/').json()
        self.assertEqual(ABC, opened['value'])
        corrected = ABC.replace('C2 D2', 'D2 D2')
        self.assertEqual(200, self._save(corrected, opened['token']).status_code)
        self.gen.refresh_from_db()
        self.assertEqual(f'{self.relative}/tune.abc', self.gen.reference_score.name)
        self.assertEqual(corrected, (self.folder / 'tune.abc').read_text(encoding='utf-8'))

    def test_a_score_rewritten_in_place_still_stales_the_render(self):
        """Same path, new content : the render's photo of `reference_score` sees nothing change."""
        from wama.common.services import process_runs
        from wama.composer.function_specs import PIPELINE
        from wama.composer.tests_pipeline import SCORE_MODEL, catalogue_rows
        catalogue_rows()
        self._supply('tune.abc', ABC.encode('utf-8'))
        type(self.gen).objects.filter(pk=self.gen.pk).update(model=SCORE_MODEL)
        self.gen.refresh_from_db()
        process_runs.succeed(self.gen, 'render', process_key='composer.render',
                             settings_snapshot=PIPELINE.snapshot(PIPELINE.spec('render'), self.gen))
        opened = self.client.get(self.base + 'data/').json()
        same = self._save(opened['value'], opened['token']).json()
        self.assertEqual([], same['stale'], 'nothing changed : nothing to redo')
        res = self._save(ABC.replace('C2 D2', 'D2 D2'), opened['token']).json()
        self.assertEqual(['render'], res['stale'])

    def test_a_save_alone_keeps_no_version_to_open(self):
        self._supply('take.mid', self._midi())
        opened = self.client.get(self.base + 'data/').json()
        self.assertEqual(200, self._save(opened['value'].replace('C4D4', 'D4D4'), opened['token']).status_code)
        self.assertEqual(404, self.client.get(self.base + 'revisions/1/').status_code,
                         'a save is no version (2026-12-13) : nothing kept to open')

    def test_the_card_button_never_converts(self):
        """`can_open` runs for every card of a queue (the ✎ button) : a conversion reads the file."""
        from unittest import mock

        from wama.common.surfaces import surface
        self._supply('take.mid', self._midi())
        with mock.patch('wama.common.utils.score_source.abc_view') as convert:
            self.assertEqual((True, ''), surface('composer', 'score').can_open(self.gen))
        convert.assert_not_called()


class SurfacesGeneratorTest(SimpleTestCase):
    """A generated app DECLARES its surfaces in its manifest ; `surfaces.py` is rendered (rule D5 :
    only the manifest is written by hand)."""

    def _manifest(self):
        path = Path(settings.BASE_DIR) / 'manifests' / 'app_drafts' / 'writer.json'
        return json.loads(path.read_text(encoding='utf-8'))

    def test_the_writer_surface_is_rendered_from_its_manifest(self):
        from wama.common.manifests.codegen.surfaces_gen import render_surfaces
        src, reason = render_surfaces(self._manifest())
        self.assertIsNone(reason)
        compile(src, 'surfaces.py', 'exec')
        self.assertIn("edits='draft_file'", src)
        self.assertIn("reruns='layout'", src)
        self.assertIn("_APP = __name__.rsplit('.', 2)[-2]", src, 'the label is never written in full')

    def test_what_cannot_be_declared_is_refused_with_its_reason(self):
        from wama.common.manifests.codegen.surfaces_gen import render_surfaces
        cases = {
            'brick': ('slots', 0, 'brick', 'no_such_brick', 'brique inconnue'),
            'grid': ('slots', 0, 'w', 13, 'hors de sa zone (grid'),
            'zone': ('slots', 0, 'zone', 'sidebar', 'zone inconnue'),
            # Read from the brick registry, never declared by a slot (revérification du 2026-12-20).
            'height': ('slots', 0, 'height', 'fill', 'que le registre des briques déclare'),
            'movable': ('slots', 0, 'movable', False, 'que le registre des briques déclare'),
        }
        for name, (facet, index, field, value, expected) in cases.items():
            with self.subTest(case=name):
                m = self._manifest()
                m['body']['surfaces'][0][facet][index][field] = value
                self.assertIn(expected, render_surfaces(m)[1])
        m = self._manifest()
        m['body']['surfaces'][0]['edits'] = 'prompt'
        self.assertIn("n'est la sortie d'aucun process", render_surfaces(m)[1],
                      'a data field carries its validation in Python : never generated')
        m = self._manifest()
        m['body']['surfaces'][0]['reruns'] = 'publish'
        self.assertIn('process rejoué inconnu', render_surfaces(m)[1])
        m = self._manifest()
        del m['body']['surfaces']
        self.assertIsNone(render_surfaces(m)[0])

    def test_a_slot_in_the_panel_column_is_rendered_with_its_zone(self):
        from wama.common.manifests.codegen.surfaces_gen import render_surfaces
        m = self._manifest()
        m['body']['surfaces'][0]['slots'][0].update(x=0, w=1, zone='panel')
        src, reason = render_surfaces(m)
        self.assertIsNone(reason)
        self.assertIn("zone='panel')", src)
        m['body']['surfaces'][0]['slots'][0]['w'] = 2
        self.assertIn('hors de sa zone (panel', render_surfaces(m)[1])

    def test_a_slot_shown_in_a_tab_is_rendered_with_its_step(self):
        """2026-11-19 (`BrickSlot.face`) : the tab of the viewer that also shows a brick is a DATUM
        of the slot — rendered, and refused when it names no step of the app."""
        from wama.common.manifests.codegen.surfaces_gen import render_surfaces
        m = self._manifest()
        m['body']['surfaces'][0]['slots'][0]['face'] = 'layout'
        src, reason = render_surfaces(m)
        self.assertIsNone(reason)
        self.assertIn("face='layout')", src)
        m['body']['surfaces'][0]['slots'][0]['face'] = 'publish'
        self.assertIn("étape inconnue 'publish'", render_surfaces(m)[1])


class SegmentRulesTest(SimpleTestCase):
    """`wama-segments.js` (2026-10-21) — the rules of a suite of SEGMENTS, MOVED from the correction
    page of the transcriber when it became a surface, run under V8 : timed words are kept by a
    split and a merge, silences are what no segment covers, a cut in a silence creates a segment,
    the server's retime is applied as ONE gesture and a refusal changes nothing."""

    SETUP = '''
        var window = {}, edits = [], selected = [], said = [];
        function edit(fn) { edits.push(fn()); }
        function select(i, o) { selected.push([i, !!(o && o.focus)]); }
        function toast(m) { said.push(m); }
        var W = [{word: ' bonjour', start: 0.1, end: 0.5}, {word: ' à', start: 0.6, end: 0.7},
                 {word: ' tous', start: 1.2, end: 1.6}];
        var SEGS = [{start_time: 0, end_time: 2, text: 'bonjour à tous', speaker_id: 'A', words: W},
                    {start_time: 2, end_time: 4, text: 'oui', speaker_id: 'A',
                     words: [{word: ' oui', start: 2.2, end: 2.5}]},
                    {start_time: 4, end_time: 6, text: 'non', speaker_id: 'B'}];
    '''

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.engine = MiniRacer()
        self.engine.eval(self.SETUP + _js('common/js/wama-segments.js'))

    def _eval(self, script):
        return json.loads(self.engine.eval('JSON.stringify((function(){' + script + '})())'))

    def test_a_split_shares_the_words_and_cuts_between_two_of_them(self):
        out = self._eval("var s = window.WamaSegments.splitAt(SEGS, 0, 7); "
                         "return [s.length, s[0].text, s[1].text, s[0].end_time, s[1].start_time, "
                         "s[0].words.length, s[1].words.length, SEGS.length];")
        self.assertEqual([4, 'bonjour', 'à tous', 0.55, 0.55, 1, 2, 3], out,
                         'the cut falls between « bonjour » and « à », not pro rata of the characters')

    def test_merges_keep_the_words_and_compact_joins_one_speaker(self):
        out = self._eval("var S = window.WamaSegments; var m = S.mergeAt(SEGS, 0, 1); "
                         "var r = S.mergeRange(SEGS, 2, 0); var c = S.compact(SEGS); "
                         "return [m.segments[0].text, m.segments[0].words.length, m.join, m.segments[0].end_time, "
                         "r[0].text, r[0].words === undefined, c.length, c[0].text, S.mergeRange(SEGS, 1, 1)];")
        self.assertEqual(['bonjour à tous oui', 4, 15, 4, 'bonjour à tous oui non', True, 2,
                          'bonjour à tous oui', None], out,
                         'a segment without timed words takes them all away (none or all)')

    def test_the_passage_facing_a_segment_is_the_one_it_shares_most_time_with(self):
        """2026-12-29, two versions side by side: each has its own cutting, so its own ranks."""
        out = self._eval("var S = window.WamaSegments; "
                         "return [S.facing(SEGS, 1.5, 3.5), S.facing(SEGS, 0, 1), S.facing(SEGS, 3.9, 5), "
                         "S.facing(SEGS, 8, 9), S.facing([], 0, 1), S.facing([{text: 'x'}], 0, 1)];")
        self.assertEqual([1, 0, 2, -1, -1, -1], out)

    def test_the_original_cut_comes_back_and_keeps_what_was_corrected(self):
        """« Découpe d'origine » (Fabien, 2026-12-10, lot #358) : compacter puis corriger, et la
        découpe du moteur revient — le mot corrigé, le locuteur renommé, « revu » et une coupe faite
        à la main restent ; un second passage ne coupe plus rien."""
        out = self._eval('''
            var S = window.WamaSegments;
            var REF = [{start_time: 0, end_time: 2, text: 'bonjour à tous', speaker_id: 'A'},
                       {start_time: 2, end_time: 4, text: 'oui oui', speaker_id: 'A'},
                       {start_time: 4, end_time: 6, text: 'on commence', speaker_id: 'A'},
                       {start_time: 6, end_time: 8, text: 'non', speaker_id: 'B'}];
            var c = S.compact(REF);
            c[0].text = c[0].text.replace('commence', 'démarre');      // une correction de texte
            c[0].speaker_id = 'Alice'; c[0].reviewed = true;
            var r = S.restoreCut(c, REF), again = S.restoreCut(r.segments, REF);
            var hand = S.splitAt(REF, 0, 7);                           // une coupe faite à la main
            var kept = S.restoreCut(hand, REF);
            return [c.length, r.split, r.segments.map(function (s) {
                        return [s.text, s.start_time, s.end_time, s.speaker_id, !!s.reviewed]; }),
                    again.split, kept.split, kept.segments.length];
        ''')
        self.assertEqual([2, 2, [['bonjour à tous', 0, 2, 'Alice', True], ['oui oui', 2, 4, 'Alice', True],
                                 ['on démarre', 4, 6, 'Alice', True], ['non', 6, 8, 'B', False]],
                          0, 0, 5], out)

    def test_the_original_cut_aligns_words_that_were_changed(self):
        """Des mots retirés et remplacés : la coupe tombe toujours entre les bons mots."""
        out = self._eval('''
            var S = window.WamaSegments;
            var REF = [{start_time: 0, end_time: 3, text: 'euh alors le projet avance', speaker_id: 'A'},
                       {start_time: 3, end_time: 6, text: 'et la date de livraison est fixée', speaker_id: 'A'},
                       {start_time: 6, end_time: 9, text: 'au mois de mars prochain', speaker_id: 'A'}];
            var mine = [{start_time: 0, end_time: 9, speaker_id: 'A',
                         text: 'Alors, le projet avance et la date de livraison est fixée au mois de mai prochain.'}];
            return S.restoreCut(mine, REF).segments.map(function (s) { return s.text; });
        ''')
        self.assertEqual(['Alors, le projet avance', 'et la date de livraison est fixée',
                          'au mois de mai prochain.'], out)

    def test_silences_and_a_cut_inside_one(self):
        out = self._eval("var S = window.WamaSegments; var g = S.gaps(SEGS, 10); var said0 = said.length; "
                         "S.cutAt({url: '/r/', segments: SEGS, t: 8, duration: 10, edit: edit, select: select, toast: toast}); "
                         "return [g, edits[0].length, edits[0][3].start_time, edits[0][3].end_time, "
                         "edits[0][3].speaker_id, selected[0], said.length - said0];")
        self.assertEqual([[[6, 10]], 4, 6, 10, 'B', [3, True], 0], out,
                         'a cut in a silence creates an empty segment of the previous speaker, edited at once')

    def test_a_retime_is_one_gesture_and_a_refusal_changes_nothing(self):
        self.engine.eval('''
            var answers = {ok: {ok: true, segments: [{start_time: 0, end_time: 1, text: 'bonjour'},
                                                    {start_time: 1, end_time: 2, text: 'à tous'}]},
                           no: {ok: false, reason: 'au moins un mot de chaque côté'}};
            var next = 'ok';
            window.WamaApp = {csrfToken: function () { return 't'; },
                csrfFetch: function () { return Promise.resolve({json: function () { return answers[next]; }}); }};
            window.WamaSegments.cutAt({url: '/r/', segments: SEGS, t: 1, duration: 10,
                                       edit: edit, select: select, toast: toast});
        ''')
        self.engine.eval("next = 'no'; window.WamaSegments.cutAt({url: '/r/', segments: SEGS, t: 3, "
                         "duration: 10, edit: edit, select: select, toast: toast});")
        out = self._eval("return [edits.length, edits[0].length, edits[0][1].text, edits[0][2].text, "
                         "selected, said];")
        self.assertEqual([1, 4, 'à tous', 'oui', [[1, False]], ['au moins un mot de chaque côté']], out)

    def test_speakers_are_canonical_and_named_by_the_mapping(self):
        out = self._eval("var S = window.WamaSegments; "
                         "return [S.canonSpeaker('0'), S.canonSpeaker('speaker 12'), S.canonSpeaker('Alice'), "
                         "S.speakers([{speaker_id: '1'}, {speaker_id: 'SPEAKER_01'}, {speaker_id: '0'}]), "
                         "S.speakerName('0', {SPEAKER_00: 'Alice'}), S.severity({confidence: -0.6}), "
                         "S.severity({coh_severity: 'error', confidence: 0})];")
        self.assertEqual(['SPEAKER_00', 'SPEAKER_12', 'Alice', ['SPEAKER_01', 'SPEAKER_00'], 'Alice',
                          'warn', 'error'], out)


class TrackLanesTest(SimpleTestCase):
    """`wama-timeline.js` and `wama-time-zone.js` (2026-11-28, `ROUTE §10.7.14` E1, E2, ㉑) — the
    TIME ZONE of a media : one lane per track of marks under the common names, coloured by what the
    track STATES, a selection that is the axis's (what the loop plays), and the brick that folds
    them under a preview. What is computed without a page, under V8."""

    PARTS = [{'rank': 0, 'mark': {'start': 0, 'end': 10, 'label': 'intro'}},
             {'rank': 1, 'mark': {'start': 10, 'end': 30, 'label': 'verse'}},
             {'rank': 2, 'mark': {'start': 30, 'end': 50, 'label': 'chorus'}},
             {'rank': 3, 'mark': {'start': 50, 'end': None, 'label': 'verse'}}]

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.engine = MiniRacer()
        # The durations brick the zone writes its cut with, loaded before it by base.html.
        self.engine.eval('var window = {};' + _js('common/js/wama-durations.js')
                         + _js('common/js/wama-timeline.js') + _js('common/js/wama-time-zone.js')
                         + f'var T = window.WamaTimeline, Z = window.WamaTimeZone, '
                           f'PARTS = {json.dumps(self.PARTS)};')

    def _eval(self, script):
        return json.loads(self.engine.eval('JSON.stringify((function(){' + script + '})())'))

    def test_a_mark_takes_the_colour_its_track_states(self):
        out = self._eval('''
            var seen = {}, by = {color_by: 'label', scale: 'category'};
            var parts = PARTS.map(function (e) { return T.colorOf(by, e.mark, e.rank, seen); });
            var sev = {color_by: 'level', scale: 'severity', steps: ['ok', 'warn', 'error']};
            var heat = {color_by: 'gap', scale: 'intensity', steps: [10, 0]};
            return [parts, seen,
                    [T.colorOf({}, {}, 0), T.colorOf({}, {}, 1), T.colorOf({}, {}, 2)],
                    ['ok', 'warn', 'error', 'other'].map(function (v) { return T.colorOf(sev, {level: v}); }),
                    T.colorOf(by, {start: 0}, 0, {}),
                    [10, 0, 5, 99].map(function (v) { return T.colorOf(heat, {gap: v}); })];
        ''')
        palette = self._eval('return T.CATEGORY_COLORS;')
        self.assertEqual([palette[0], palette[1], palette[2], palette[1]], out[0],
                         'a category : one hue per value, in the order they appear')
        self.assertEqual({'intro': 0, 'verse': 1, 'chorus': 2}, out[1])
        self.assertEqual(out[2][0], out[2][2])
        self.assertNotEqual(out[2][0], out[2][1], 'no stated attribute : two tones, to see the cuts')
        self.assertEqual(self._eval('return T.SEVERITY_COLORS;'), out[3][:3])
        # The first notch has two shades (`shade_by`, 2026-12-28) ; the others, and a mark that does not
        # say it, keep theirs ; a track that states no shade never shows the pale one.
        frank, pale, unsaid, orange, unstated = self._eval('''
            var t = {color_by: 'level', scale: 'severity', steps: ['ok', 'warn', 'error'], shade_by: 'same'};
            return [T.colorOf(t, {level: 'ok', same: true}), T.colorOf(t, {level: 'ok', same: false}),
                    T.colorOf(t, {level: 'ok'}), T.colorOf(t, {level: 'warn', same: false}),
                    T.colorOf({color_by: 'level', scale: 'severity', steps: t.steps}, {level: 'ok', same: false})];
        ''')
        self.assertEqual([frank, frank, frank], [out[3][0], unsaid, unstated])
        self.assertEqual(out[3][1], orange)
        self.assertNotIn(pale, out[3])
        self.assertEqual(out[3][3], out[4], 'out of the steps, or no value : unknown')
        calm, critical, middle, beyond = out[5]
        self.assertEqual(('hsl(120, 70%, 42%)', 'hsl(0, 70%, 42%)', 'hsl(60, 70%, 42%)', calm),
                         (calm, critical, middle, beyond),
                         'an intensity runs from its calm bound to its critical one, whatever their order')

    def test_the_hues_are_those_wama_already_shows(self):
        import re
        speakers = re.search(r"SPEAKER_COLORS = \[([^\]]+)\]", _js('common/js/media-preview.js'))
        severity = re.search(r"SEV_COLOR = \{ ok: '(#\w+)', warn: '(#\w+)', error: '(#\w+)'",
                             _js('common/js/wama-segments.js'))
        self.assertEqual(re.findall(r'#\w{6}', speakers.group(1)), self._eval('return T.CATEGORY_COLORS;'))
        self.assertEqual(list(severity.groups()), self._eval('return T.SEVERITY_COLORS;'))

    def test_a_mark_is_placed_in_the_window_and_found_under_the_pointer(self):
        out = self._eval('''
            var place = function (m, a, d) {
                var p = T.placeOf(m, a, d, 60);
                return p && [Math.round(p.left * 1000) / 1000, Math.round(p.width * 1000) / 1000];
            };
            return [place(PARTS[1].mark, 0, 60), place(PARTS[1].mark, 20, 20), place(PARTS[0].mark, 10, 20),
                    place(PARTS[3].mark, 0, 60), place({time: 30}, 10, 20), place({time: 31}, 10, 20),
                    T.entryAt(PARTS, 10, 60), T.entryAt(PARTS, 55, 60), T.entryAt(PARTS, 61, 60),
                    T.entryAt([{rank: 0, mark: {time: 5}}, {rank: 1, mark: {time: 9}}], 8.4, 60, 1),
                    T.entryAt([{rank: 0, mark: {time: 5}}], 8, 60, 1),
                    T.titleOf(PARTS[1].mark, function (t) { return t + 's'; }),
                    T.captionOf({color_by: 'label'}, PARTS[2].mark), T.captionOf({}, {start: 0, end: 1})];
        ''')
        self.assertEqual([0.167, 0.333], out[0])
        self.assertEqual([0, 0.5], out[1], 'cut at the edges of the window')
        self.assertIsNone(out[2], 'a segment that only touches the window is not in it')
        self.assertEqual([0.833, 0.167], out[3], 'an open segment runs to the end')
        self.assertEqual(([1, 0], None), (out[4], out[5]))
        self.assertEqual([1, 3, -1, 1, -1], out[6:11],
                         'a bound belongs to the segment it opens ; an event is taken within reach')
        self.assertEqual(['10s – 30s · verse', 'chorus', ''], out[11:])

    def test_a_track_asked_again_is_a_poll_only_its_opening_retries_a_failed_analysis(self):
        """The rule of the fine peaks (`surface_views`, `retry_failed=not poll`) : the zone that
        waits for a queued track, or reads the window it shows, POLLS — it says so."""
        out = self._eval('''
            return [Z.query('work.parts'), Z.query('a b.cuts', null, true),
                    Z.query('work.parts', [2, 4.5], true)];
        ''')
        self.assertEqual(['?track=work.parts', '?track=a%20b.cuts&poll=1',
                          '?track=work.parts&start=2&end=4.5&poll=1'], out)

    def test_what_a_gesture_wrote_on_a_mark_is_drawn_not_read_as_an_attribute(self):
        """2026-11-29 : a derived track marks what a gesture changed (`masked`, `touched`) — said
        in words at hover, never listed as a value of the mark, never its caption."""
        out = self._eval('''
            var clock = function (t) { return t + 's'; };
            return [T.titleOf({start: 0, end: 1, touched: true}, clock),
                    T.titleOf({start: 0, end: 1, label: 'intro', masked: true, touched: true}, clock),
                    T.captionOf({}, {start: 0, end: 1, touched: true, masked: true}),
                    T.captionOf({}, {start: 0, end: 1, score: 9.2}),
                    T.titleOf({start: 0, end: 1, score: 9.2}, clock)];
        ''')
        self.assertEqual(['0s – 1s (retouché)', '0s – 1s · intro (masqué)', '', '',
                          '0s – 1s · 9.2'], out,
                         'a value the track does not state as its name (the strength of a cut) is '
                         'read at hover, it never captions the segment')

    def test_a_click_selects_one_ctrl_adds_shift_takes_a_range(self):
        out = self._eval('''
            return [T.picked([], 2, 'single'), T.picked([2], 2, 'single'), T.picked([1, 2], 2, 'single'),
                    T.picked([2], 0, 'toggle'), T.picked([0, 2], 2, 'toggle'),
                    T.picked([0], 3, 'range', 1), T.picked([0], 0, 'range', 2), T.picked([0], 3, 'range', null),
                    T.rangesOf(PARTS, [0, 2, 3], 60), T.rangesOf(PARTS, [3], 60),
                    T.rangesOf([{rank: 0, mark: {time: 5}}, {rank: 1, mark: {start: 1, end: 2, masked: true}}],
                               [0, 1], 60)];
        ''')
        self.assertEqual([[2], [], [2]], out[:3], 'a click on the only chosen segment lifts it')
        self.assertEqual([[0, 2], [0]], out[3:5])
        self.assertEqual([[1, 2, 3], [0, 1, 2], [3]], out[5:8], 'from the last click to this one')
        self.assertEqual([[[0, 10], [30, 50], [50, 60]], [[50, 60]], []], out[8:],
                         'what the axis plays in a loop : neither an event nor a masked mark')
        # What an EXTRACTION keeps (2026-12-14, `media_marks.extract_segments`) : the chosen
        # segments, or every active one — closed and unmasked, never an event.
        line = ('[{rank: 0, mark: {start: 0, end: 5}}, {rank: 1, mark: {start: 5, end: 9, masked: true}},'
                ' {rank: 2, mark: {start: 9, end: 12}}, {rank: 3, mark: {time: 4}},'
                ' {rank: 4, mark: {start: 12, end: null}}]')
        self.assertEqual([[0, 2], [2], []], self._eval(
            f'return [T.extractable({line}, null, 20), T.extractable({line}, [2, 1, 3], 20),'
            f' T.extractable({line}, [4], 20)];'))

    def test_the_box_of_a_segment_sits_at_its_visible_left_edge_when_it_is_wide_enough(self):
        """2026-11-29 (Fabien : « une petite case directement sur chaque segment ») : a click on
        the box adds the segment to the selection or takes it away — the Ctrl+click of who has no
        keyboard, as on the cards of a queue."""
        out = self._eval('''
            var on = function (mark, t, start, shown, width) { return T.onCheck(mark, t, start, shown, width, 60); };
            return [on(PARTS[1].mark, 10.5, 0, 60, 600), on(PARTS[1].mark, 12, 0, 60, 600),
                    on(PARTS[1].mark, 20.3, 20, 20, 600), on(PARTS[0].mark, 0.5, 0, 60, 100),
                    on({time: 5}, 5, 0, 60, 600), on(PARTS[2].mark, 10.5, 0, 60, 600)];
        ''')
        self.assertEqual([True, False], out[:2], 'within reach of the left edge of the segment')
        self.assertTrue(out[2], 'a segment cut by the window : the box is where the segment shows')
        self.assertEqual([False, False, False], out[3:],
                         'too narrow a segment, an event, another segment : no box under the pointer')

    def test_the_view_offers_what_the_track_allows_on_the_chosen_segments(self):
        """The gestures of an item on a track, on screen : the view says WHAT to post (`offered`,
        the bodies of the action route) from the gestures the item can make there, the chosen
        segments and the playhead — the server alone computes the track."""
        out = self._eval('''
            var cut = [{rank: 0, mark: {start: 0, end: 10, label: 'intro', masked: true, touched: true}},
                       {rank: 1, mark: {start: 10, end: 30}}, {rank: 2, mark: {start: 30, end: 50}},
                       {rank: 3, mark: {time: 55}}];
            var track = function (gestures, edited) { return {gestures: gestures, entries: cut, edited: edited}; };
            var all = ['label', 'mask', 'merge', 'split'];
            var names = function (o) { return Object.keys(o).filter(function (k) { return o[k].length; }); };
            return [T.offered(track(all, 0), [], 20, 60), T.offered(track(all, 2), [0, 1, 2, 3], 10.02, 60),
                    names(T.offered(track(all, 2), [0, 2], 5, 60)),
                    T.offered(track(all, 2), [0], 99, 60).mask, 'undo' in T.offered(track(all, 2), [0], 99, 60),
                    names(T.offered(track(['mask'], 0), [1, 2], 20, 60)),
                    names(T.offered(track([], 3), [1], 20, 60)), names(T.offered(null, [1], 20, 60))];
        ''')
        self.assertEqual({'mask': [], 'split': [{'gesture': 'split', 'mark': 1, 'at': 20}], 'merge': [],
                          'label': [],
                          # Les outils des ÉVÉNEMENTS (images clés, 2026-12-06) : rien sur des segments.
                          'add': [], 'move': [], 'delete': [], 'shape': [],
                          # Réordonner (2026-12-14) : ni l'un ni l'autre sans segment choisi.
                          'earlier': [], 'later': []}, out[0],
                         'nothing chosen : only the cut under the playhead')
        self.assertEqual({'mask': [{'gesture': 'mask', 'mark': 1}, {'gesture': 'mask', 'mark': 2}],
                          'split': [],
                          'merge': [{'gesture': 'merge', 'mark': 0, 'count': 3}],
                          'label': [{'gesture': 'label', 'mark': rank} for rank in (0, 1, 2)],
                          'add': [], 'move': [], 'delete': [], 'shape': [], 'earlier': [], 'later': []}, out[1],
                         'each chosen segment not yet masked ; segments that follow merge ; no cut '
                         'on a bound ; an event takes no gesture')
        self.assertEqual(['mask', 'split', 'label'], out[2], 'two segments apart do not merge')
        self.assertEqual([[{'gesture': 'mask', 'mark': 0, 'set': {'masked': False}}], False],
                         out[3:5], 'a segment already masked : the mask is lifted by a gesture of its own ; '
                         'undo and redo are no tools of the bar any more, they are at the end of the line '
                         'of each track, in the history of the card (Fabien, 2026-12-09)')
        self.assertEqual([['mask'], [], []], out[5:],
                         'only what the track allows ; nothing where no gesture is made')

    def test_one_chosen_segment_goes_before_or_after_its_shown_neighbour(self):
        """Reordering in the montage (2026-12-14, `ROUTE §10.7.14 ⑳`) : the body names the rank of the
        neighbour SHOWN on the line, a segment out of the card leaving a gap in the ranks."""
        out = self._eval('''
            var line = [{rank: 0, mark: {start: 0, end: 10}}, {rank: 3, mark: {start: 30, end: 40}},
                        {rank: 5, mark: {start: 50, end: 60}}, {rank: 6, mark: {time: 55}}];
            var track = function (gestures) { return {gestures: gestures, entries: line}; };
            var both = function (o) { return [o.earlier, o.later]; };
            return [[0], [3], [5], [0, 3], []].map(function (chosen) {
                return both(T.offered(track(['reorder']), chosen, 5, 60)); })
                .concat([both(T.offered(track(['mask']), [3], 5, 60))]);
        ''')
        go = lambda mark, to: [{'gesture': 'reorder', 'mark': mark, 'to': to}]       # noqa: E731
        self.assertEqual([[], go(0, 3)], out[0], 'the first segment has nothing before it')
        self.assertEqual([go(3, 0), go(3, 5)], out[1])
        self.assertEqual([go(5, 3), []], out[2], 'the last one ; an event is no neighbour')
        self.assertEqual([[[], []]] * 3, out[3:], 'several segments, none, or a track that does not allow it')

    def test_a_lane_takes_gestures_only_where_the_item_keeps_them_and_was_told_where(self):
        out = self._eval('''
            var song = {main: 'a.parts', held: true, edit_url: '/edit/', tracks: [
                {key: 'a.parts', label: 'Parties', gestures: ['mask', 'split'], editable: true, edited: 2, count: 4},
                {key: 'a.bars', label: 'Mesures', gestures: ['mask'], status: 'ready'}]};
            var said = function (rows) { return Z.lanes(song, {'a.bars': true}, rows || {}).map(function (l) {
                return [l.key, l.gestures, l.edited]; }); };
            var writable = said(), reread = said({'a.parts': {entries: PARTS, total: 4, edited: 0}});
            delete song.edit_url;
            return [writable, reread, said(),
                    T.captionOf({}, {start: 0, end: 1, label: 'final'}),
                    T.captionOf({color_by: 'speaker'}, {start: 0, end: 1, speaker: 'A', label: 'final'}),
                    Z.cutSaid({hidden: [[3, 10], [60, 125.6]], received: true}),
                    Z.cutSaid({hidden: [[3, 10]], received: false}),
                    Z.cutSaid({hidden: [], received: true}), Z.cutSaid(null)];
        ''')
        # 2026-11-29 : what the zone says of the cut of its face — the time masked, and who minds it.
        self.assertEqual(["Coupe : 1:12 masqué — l'aperçu le saute, le traitement ne le reçoit pas.",
                          "Coupe : 0:07 masqué — l'aperçu le saute, le traitement de cette "
                          "application lit encore le fichier entier.", '', ''], out[5:])
        out = out[:5]
        self.assertEqual([['a.parts', ['mask', 'split'], 2], ['a.bars', [], 0]], out[0],
                         'the gestures the track states, where the item can keep some (`editable`)')
        self.assertEqual(0, out[1][0][2], 'the lane read again says what it carries now')
        self.assertEqual([['a.parts', [], 2], ['a.bars', [], 0]], out[2],
                         'a reader of the item was told no address : nothing to make')
        self.assertEqual(['final', 'A'], out[3:],
                         'a label a gesture set names the segment, after what the track states')

    def test_the_zone_is_worth_showing_only_when_a_track_has_rows(self):
        out = self._eval('''
            var parts = {key: 'audio.parts', label: 'Parties', count: 12, end: 180.5, status: 'ready'};
            var bars = {key: 'audio.bars', label: 'Mesures', status: 'pending'};
            var asked = {key: 'audio.chords', label: 'Accords', status: 'none', on_demand: true};
            var lines = {key: 'lines', label: 'Phrases'};
            var song = {main: 'audio.parts', held: true, tracks: [parts, bars, asked]};
            return [Z.worth(song), Z.worth({held: false, tracks: [parts]}), Z.worth({held: true, tracks: [asked]}),
                    Z.worth({held: true, tracks: [lines]}), Z.worth(null),
                    Z.headline(song), Z.headline({main: 'audio.chords', held: true, tracks: [asked, lines]}),
                    Z.mainOf({main: '', held: true, tracks: [asked, bars]}).key,
                    Z.extentOf(song, null), Z.extentOf(song, 200), Z.extentOf(song, '3:20'),
                    Z.lanes(song, {}, {}).map(function (l) { return [l.key, l.total, l.note]; }),
                    Z.lanes(song, {'audio.bars': true, 'audio.chords': true},
                            {'audio.parts': {entries: PARTS, total: 4}, 'audio.bars': {status: 'failed'},
                             'audio.chords': {entries: PARTS, total: 9000, partial: true}})
                        .map(function (l) { return [l.key, l.total, l.note, l.entries.length]; })];
        ''')
        self.assertEqual([True, False, False, True, False], out[:5],
                         'rows the item reads, and one track at least that has some')
        self.assertEqual(['Ligne de temps — Parties · 12 · + 2 pistes', 'Ligne de temps — Phrases · + 1 piste'],
                         out[5:7], 'a main track never analysed gives way to the first that has rows')
        self.assertEqual(['audio.bars', 180.5, 200, 180.5], out[7:11])
        self.assertEqual([['audio.parts', 12, 'lecture…']], out[11], 'folded lanes are not read')
        self.assertEqual([['audio.parts', 4, '', 4], ['audio.bars', None, 'analyse en échec', 0]], out[12],
                         'a track whose analysis was never asked has nothing to show')

    #: A transcript : its sentences are the main track, under the turns of speech, above the words.
    SPEECH = """var turns = {key: 'turns', label: 'Tours de parole'},
                    lines = {key: 'lines', label: 'Phrases', parent: 'turns'},
                    words = {key: 'words', label: 'Mots', parent: 'lines'},
                    talk = {main: 'lines', held: true, tracks: [turns, lines, words]};
                function shownIn(marks, chosen, rows) {
                  return marks.tracks.filter(function (t) { return Z.isShown(marks, chosen, t, rows); })
                                     .map(function (t) { return t.key; });
                }"""

    def test_by_default_the_highest_level_that_cuts_the_media_is_shown(self):
        """2026-12-03 (Fabien : « afficher par défaut le plus haut niveau de segments […] les tours de
        paroles s'ils ont été calculés, sinon les phrases »). From the root of the parents of the main
        track down to it, the first one that CUTS : speakers never computed are one single run."""
        out = self._eval(self.SPEECH + """
            var parts = {key: 'a.parts', label: 'Parties', count: 1}, bars = {key: 'a.bars', label: 'Mesures', count: 90};
            var song = {main: 'a.parts', held: true, tracks: [bars, parts]};
            var loop = {main: 'x', held: true, tracks: [{key: 'x', label: 'X', parent: 'y'}, {key: 'y', label: 'Y', parent: 'x'}]};
            return [shownIn(talk, {}, {}), shownIn(talk, {}, {turns: {total: 12}}), shownIn(talk, {}, {turns: {total: 1}}),
                    shownIn(talk, {}, {turns: {error: true}}), shownIn(talk, {}, {turns: {status: 'failed'}}),
                    shownIn(talk, {}, {turns: {total: 1}, lines: {total: 1}}),
                    shownIn(song, {}, {}), shownIn(loop, {}, {}),
                    Z.headline(talk), Z.headline(talk, {turns: {total: 12}}), Z.headline(talk, {turns: {total: 1}, lines: {total: 80}})];
        """)
        self.assertEqual([['turns'], ['turns'], ['lines'], ['lines'], ['lines'], ['lines'], ['a.parts']], out[:7],
                         'a main track without a parent is its own level : composer, converter, cam_analyzer')
        self.assertEqual(1, len(out[7]), 'a loop of parents ends')
        self.assertEqual(['Ligne de temps — Phrases · + 2 pistes', 'Ligne de temps — Tours de parole · 12 · + 2 pistes',
                          'Ligne de temps — Phrases · 80 · + 2 pistes'], out[8:],
                         'folded, nothing is read : the title names what is stated, then what is shown')

    def test_every_track_can_be_shown_or_withdrawn_the_default_one_included(self):
        out = self._eval(self.SPEECH + """
            var rows = {turns: {total: 12}};
            return [shownIn(talk, {turns: false}, rows), shownIn(talk, {turns: false, words: true}, rows),
                    shownIn(talk, {lines: true}, rows),
                    shownIn({main: 'p', held: true, tracks: [{key: 'p', label: 'P', status: 'none'}]}, {p: true}, {})];
        """)
        self.assertEqual([[], ['words'], ['turns', 'lines'], []], out,
                         'a choice stands ; a track without rows is never shown')

    def test_what_is_withdrawn_on_one_card_never_empties_the_next_ones(self):
        out = self._eval(self.SPEECH + """
            return [Z.opening(talk, {}), Z.opening(talk, {turns: false}), Z.opening(talk, {turns: false, lines: true}),
                    Z.opening(talk, {turns: false, 'work.parts': true})];
        """)
        self.assertEqual([{}, {}, {'turns': False, 'lines': True}, {'work.parts': True}], out)

    def test_a_view_of_the_whole_follows_a_duration_that_grows(self):
        """The marks arrive page after page, then the medium : a view set on the first page would keep
        showing it alone. A view the user zoomed stays where it is."""
        source = (Path(settings.BASE_DIR) / 'wama/common/static/common/js/wama-timeline.js').read_text(encoding='utf-8')
        body = source[source.index('        function clampView() {'):source.index('        function updateZoomLabel')]
        out = self._eval("var D = 0, o = {window: 'all'}, minView = 0.5, viewStart = 0, viewDur = 0, boundTo = 0;"
                         "function fullDur() { return D; }" + body + """
            function at(d) { D = d; clampView(); return [viewStart, viewDur]; }
            var out = [at(0), at(40), at(100)];
            viewStart = 10; viewDur = 20; out.push(at(300));
            o = {}; viewStart = 0; viewDur = 300; out.push(at(400));
            return out;""")
        self.assertEqual([[0, 0], [0, 40], [0, 100], [10, 20], [0, 300]], out)

    def test_a_long_track_is_read_to_its_end_page_after_page(self):
        """2026-12-03 (cards #135 and #142 : « toute une partie est noire sur toute la fin ») : only the
        first page of a track was read — 2 000 of 2 428 sentences, 2 000 of 20 910 words. The rest is
        asked page after page ; what is not read yet is SAID (`until`), never shown as empty."""
        out = self._eval(self.SPEECH + """
            var some = [{rank: 0, mark: {start: 0, end: 4}}, {rank: 1, mark: {start: 4, end: 9}}];
            function lane(row) {
              row.entries = some;
              var l = Z.lanes(talk, {turns: false, words: true}, {words: row})[0];
              return [l.until, l.note];
            }
            return [Z.query('words'), Z.query('words', null, true, 2000), Z.query('words', [1, 5], true),
                    lane({total: 2}), lane({total: 8, partial: true, progress: 0.25}),
                    lane({total: 8, partial: true}), lane({total: 90000, partial: true, windowed: true}),
                    Z.readUntil([], true), Z.readUntil([{mark: {time: 3}}], true),
                    Z.extentOf(talk, null), Z.extentOf(talk, null, {words: {entries: some}}),
                    Z.lanes(talk, {turns: false, words: true}, {words: {entries: [], total: 0}})[0].note];
        """)
        self.assertEqual(['?track=words', '?track=words&poll=1&offset=2000&limit=5000',
                          '?track=words&start=1&end=5&poll=1'], out[:3])
        self.assertEqual([[None, ''], [9, 'lecture… 25 %'], [9, 'lecture interrompue'],
                          [9, 'zoomer pour tout voir'], 0, 3,
                          0, 9, 'rien à montrer'], out[3:],
                         'a sound not loaded yet has no duration : what is read gives the line its length')

    def test_the_mounted_zone_reads_every_page_then_falls_to_the_level_that_cuts(self):
        """The whole brick, on a fake route : one run of speech → the sentences are read too, in three
        pages, and the lane ends with all of them."""
        self.engine.eval("""
            function node() { return {style: {}, attrs: {}, children: [], classList: {toggle: function () {}, add: function () {}, remove: function () {}},
              setAttribute: function (k, v) { this.attrs[k] = v; }, addEventListener: function (n, f) { this['on' + n] = f; },
              appendChild: function (c) { this.children.push(c); return c; }, isConnected: true}; }
            var document = {createElement: node}, kept = {}, asked = [], mounted = null;
            window.localStorage = {getItem: function (k) { return kept[k] || null; }, setItem: function (k, v) { kept[k] = v; }};
            T.mount = function (host, cfg) { mounted = cfg; return {redraw: function () {}, tools: null}; };
            function page(from, n) { var out = []; for (var i = from; i < from + n; i++) out.push({rank: i, mark: {start: i, end: i + 1}}); return out; }
            function fetch(path) {
              asked.push(path);
              var d = path.indexOf('track=turns') >= 0 ? {marks: page(0, 1), total: 1, next_offset: null}
                : path.indexOf('offset=4') >= 0 ? {marks: page(4, 1), total: 5, next_offset: null}
                : path.indexOf('offset=3') >= 0 ? {marks: page(3, 1), total: 5, next_offset: 4}
                : {marks: page(0, 3), total: 5, next_offset: 3};
              return Promise.resolve({json: function () { return d; }});
            }""")
        self.engine.eval(self.SPEECH + """
            var zone = Z.mount(node(), {marks: talk, url: '/marks', axis: function () { return {}; }}); zone.open();""")
        self.engine.eval('0')            # the promises settle between two evaluations
        out = self._eval("return [asked, mounted.tracks().map(function (l) { return [l.key, l.entries.length, l.until]; }), kept['wama.timeZone.open']];")
        self.assertEqual(['/marks?track=turns', '/marks?track=lines', '/marks?track=lines&poll=1&offset=3&limit=5000',
                          '/marks?track=lines&poll=1&offset=4&limit=5000'], out[0])
        self.assertEqual([['lines', 5, None]], out[1], 'read to its end')
        self.assertEqual('1', out[2])

    def test_the_zone_does_not_repeat_the_loop_and_the_metronome_of_a_transport(self):
        """2026-12-08 (Fabien : under a temporal medium, its transport, then the time zone) : the
        preview's strip carries the loop and the metronome ; a zone whose medium has a transport
        (`cfg.transport`, read when it opens) does not repeat them — a zone mounted alone keeps them."""
        self.engine.eval(self.SPEECH + """
            function node() { return {style: {}, attrs: {}, children: [], classList: {toggle: function () {}, add: function () {}, remove: function () {}},
              setAttribute: function (k, v) { this.attrs[k] = v; }, addEventListener: function (n, f) { this['on' + n] = f; },
              appendChild: function (c) { this.children.push(c); return c; }, isConnected: true}; }
            var document = {createElement: node}, kept = {}, options = [];
            window.localStorage = {getItem: function (k) { return kept[k] || null; }, setItem: function (k, v) { kept[k] = v; }};
            window.WamaMetronome = {menu: function () { var n = node(); n.metronome = true; return n; }};
            T.mount = function (host, cfg) { options.push(cfg.options); return {redraw: function () {}, tools: null}; };
            function fetch() { return Promise.resolve({json: function () { return {marks: [], total: 0}; }}); }
            function opened(cfg) {
              var host = node();
              Z.mount(host, Object.assign({marks: talk, url: '/marks', axis: function () { return {}; }}, cfg)).open();
              var bar = host.children[0].children[1].children[0];
              return [options[options.length - 1].loop, bar.children.some(function (c) { return c.metronome; })];
            }""")
        out = self._eval("""
            return [opened({}), opened({transport: function () { return true; }}),
                    opened({transport: function () { return false; }})];""")
        self.assertEqual([True, True], out[0], 'alone : the zone carries the loop and the metronome')
        self.assertEqual([False, False], out[1], 'under a transport : neither is repeated')
        self.assertEqual([True, True], out[2])

    def test_the_window_of_the_zoom_is_resized_by_its_edges(self):
        """2026-12-03 (Fabien : « pouvoir aussi la redimensionner au clic souris aux limites ») : an edge
        pulled leaves the other in place ; the body moves the window ; out of it, it comes there."""
        out = self._eval("""
            var grips = [9, 10.5, 15, 19.5, 21, 30].map(function (t) { return T.windowGrip(t, 10, 10, 1); });
            var narrow = [10, 10.5, 11].map(function (t) { return T.windowGrip(t, 10, 1, 5); });
            function pull(grip, from, to) { return T.draggedWindow({grip: grip, t: from, start: 10, dur: 10}, to, 0.5, 60); }
            return [grips, narrow, pull('start', 10, 4), pull('start', 10, 99), pull('start', 10, -9),
                    pull('end', 20, 40), pull('end', 20, 0), pull('end', 20, 99),
                    pull('body', 15, 25), pull('body', 15, 99), pull('', 0, 40)];
        """)
        self.assertEqual(['start', 'start', 'body', 'end', 'end', ''], out[0])
        self.assertEqual(['start', 'body', 'end'], out[1], 'a narrow window keeps a body to hold')
        self.assertEqual([{'start': 4, 'dur': 16}, {'start': 19.5, 'dur': 0.5}, {'start': 0, 'dur': 20},
                          {'start': 10, 'dur': 30}, {'start': 10, 'dur': 0.5}, {'start': 10, 'dur': 50},
                          {'start': 20, 'dur': 10}, {'start': 50, 'dur': 10}, {'start': 35, 'dur': 10}], out[2:])


class DataPluginBricksTest(SimpleTestCase):
    """The first GRAPHIC PLUGINS of the Data world (2026-10-29, `WAMA_DATA_WORLD §8.4`) : universal
    bricks that read a TYPED datum (`TypedFrame.to_payload`) and follow the shared axis — curves
    (`timeseries_chart`, drawn by the vendored uPlot) and a video that FOLLOWS the axis like any
    medium (`video_view` — until 2026-11-02 it became the clock), its commands being the common
    transport mounted WITHOUT media."""

    SERVED = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js' / 'surfaces'

    def test_a_typed_frame_is_served_in_columns_time_first_holes_as_null(self):
        import pandas as pd
        from wama.common.catalog.data_types import DataType, TypedFrame
        frame = TypedFrame(pd.DataFrame({'hr': [70.0, float('nan')], 'time': [0.0, 0.5]}),
                           DataType.TIMESERIES, meta={'columns': {'hr': {'label': 'Cœur', 'unit': 'BPM'}}})
        payload = json.loads(json.dumps(frame.to_payload()))
        self.assertEqual(['time', 'hr'], payload['fields'], 'time leads : it is the x of every curve')
        self.assertEqual({'time': [0.0, 0.5], 'hr': [70.0, None]}, payload['columns'],
                         'a missing value is a hole in the curve, never NaN (invalid JSON)')
        self.assertEqual({'label': 'Cœur', 'unit': 'BPM'}, payload['meta']['columns']['hr'])
        self.assertEqual(str(DataType.TIMESERIES), payload['data_type'])

    def test_the_chart_shows_the_columns_the_slot_asks_among_those_present(self):
        """`chartColumns` / `seriesLabel`, run in V8 on the SERVED file."""
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        engine.eval('var window = {WamaSurface: {registerBrick: function () {}}};'
                    + (self.SERVED / 'brick-timeseries-chart.js').read_text(encoding='utf-8'))
        payload = {'fields': ['time', 'hr', 'spo2'],
                   'meta': {'columns': {'hr': {'label': 'Fréquence', 'unit': 'BPM'}, 'spo2': {'label': 'SpO2'}}}}
        run = lambda expr: json.loads(engine.eval('var C = window.WamaTimeseriesChart, p = %s;'
                                                  'JSON.stringify(%s)' % (json.dumps(payload), expr)))
        self.assertEqual(['hr', 'spo2'], run('C.chartColumns(p)'), 'every column but time')
        self.assertEqual(['spo2'], run("C.chartColumns(p, ['spo2', 'gone'])"),
                         'the slot\'s choice, a column absent from the datum dropped')
        self.assertEqual(['Fréquence (BPM)', 'SpO2', 'raw'],
                         run("[C.seriesLabel(p, 'hr'), C.seriesLabel(p, 'spo2'), C.seriesLabel(p, 'raw')]"))

    def test_the_chart_reads_the_cadence_of_its_datum(self):
        """`cadenceOf` : the inverse of the MEDIAN gap — a hole in the data does not change it."""
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        engine.eval('var window = {WamaSurface: {registerBrick: function () {}}};'
                    + (self.SERVED / 'brick-timeseries-chart.js').read_text(encoding='utf-8'))
        run = lambda expr: json.loads(engine.eval('JSON.stringify(window.WamaTimeseriesChart.%s)' % expr))
        self.assertAlmostEqual(2000, run('cadenceOf([0, 0.0005, 0.001, 0.0015, 0.5, 0.5005])'), places=6)
        self.assertEqual(0, run('cadenceOf([1])'))
        self.assertEqual(0, run('cadenceOf(null)'))

    def test_the_chart_tells_the_nearest_sample_and_declares_its_cadence_to_the_axis(self):
        source = (self.SERVED / 'brick-timeseries-chart.js').read_text(encoding='utf-8')
        # The nearest sample to the axis time, by uPlot's own search — never interpolated ; of EACH
        # stream since 2026-12-25 (played in a browser by `wama_data.timeseries_window`).
        for said in ('var idx = plot.valToIdx(now)', 'plot.cursor.dataIdx(plot, i, idx, now)',
                     'axis.cadence(finest)'):
            self.assertTrue(said in source, said)

    def test_the_chart_puts_several_streams_and_their_bands_on_one_graph(self):
        """A datum of several streams (2026-12-25) : a curve names its stream, a unit has ITS scale, a
        dense measure comes as a band (its minimum and maximum) and counts for ONE curve."""
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        engine.eval('var window = {WamaSurface: {registerBrick: function () {}}};'
                    + (self.SERVED / 'brick-timeseries-chart.js').read_text(encoding='utf-8'))
        dense = {'fields': ['time', 'ecg:min', 'ecg:max', 'eda'],
                 'columns': {'time': [0, 1], 'ecg:min': [0, 0], 'ecg:max': [1, 1], 'eda': [2, 2]},
                 'meta': {'bands': {'ecg': ['ecg:min', 'ecg:max']}, 'columns': {'ecg': {'label': 'ecg', 'unit': 'mV'}}}}
        slow = {'fields': ['time', 'v'], 'columns': {'time': [0], 'v': [3]},
                'meta': {'columns': {'v': {'label': 'v', 'unit': 'm/s'}}}}
        gone = {'fields': ['time', 'v'], 'columns': {'time': [], 'v': []}, 'meta': {}}
        datum = {'tracks': {'body': dense, 'car': slow, 'empty': gone}}
        run = lambda expr: json.loads(engine.eval('var C = window.WamaTimeseriesChart, d = %s;JSON.stringify(%s)'
                                                  % (json.dumps(datum), expr)))
        self.assertEqual(['ecg', 'eda'], run('C.chartColumns(d.tracks.body)'))
        self.assertEqual(['body', 'car'], run('C.tracksOf(d).map(function (t) { return t.name; })'),
                         'a stream without a sample in the window draws nothing')
        self.assertEqual([[{'keys': ['ecg:min', 'ecg:max'], 'label': 'body · ecg (mV)', 'scale': 'mV'},
                           {'keys': ['eda'], 'label': 'body · eda', 'scale': 'flux body'}],
                          [{'keys': ['v'], 'label': 'car · v (m/s)', 'scale': 'm/s'}]], run('C.curvesOf(C.tracksOf(d))'))
        self.assertEqual([['ecg', 'y'], ['eda', 'y']],
                         run('C.curvesOf(C.tracksOf(d.tracks.body))[0].map(function (c) '
                             '{ return [c.label.slice(0, 3), c.scale]; })'), 'one stream alone keeps ONE scale')
        # What the reading leaves out is told, and the slot's columns are ASKED for, not only filtered.
        told = {'tracks': {'body': {'meta': {'not_drawn': ['mode'], 'not_shown': ['c11']}}, 'car': {'meta': {}}}}
        self.assertEqual({'text': ['body · mode'], 'more': ['body · c11']}, run('C.leftOut(%s)' % json.dumps(told)))
        self.assertEqual({'text': [], 'more': []}, run('C.leftOut(d.tracks.body)'))
        wide = {'tracks': {'body': {'fields': ['time', 'a'], 'columns': {'time': [0]}, 'meta': {'not_shown': ['c11']}}}}
        for wanted, chosen in ((['c11', 'a', 'gone'], ['c11', 'a']), (['a', 'gone'], None), (None, None)):
            self.assertEqual(chosen, run('C.chosenFields(%s, %s)' % (json.dumps(wide), json.dumps(wanted))),
                             'a column the stream lacks is ignored, asking for it would refuse the window')
        one, both = [{'stream': 'body'}], [{'stream': 'body'}, {'stream': 'car'}]
        for tracks, wanted, asked in ((one, ['c11'], [{'stream': 'body', 'fields': ['c11']}]), (one, None, one),
                                      (both, ['c11'], both),
                                      ([{'stream': 'body', 'fields': ['a']}], ['c11'], [{'stream': 'body', 'fields': ['a']}])):
            view = run('C.viewFor(%s, %s, {buckets: 100})' % (json.dumps({'name': 'v', 'tracks': tracks}), json.dumps(wanted)))
            self.assertEqual({'name': 'v', 'tracks': asked, 'window': {'buckets': 100}}, view)

    def test_the_window_of_a_chart_stays_in_the_recording_and_under_the_pointer(self):
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        engine.eval('var window = {WamaSurface: {registerBrick: function () {}}};'
                    + (self.SERVED / 'brick-timeseries-chart.js').read_text(encoding='utf-8'))
        run = lambda expr: json.loads(engine.eval('JSON.stringify(window.WamaTimeseriesChart.%s)' % expr))
        self.assertEqual([10, 30], run('clampWindow([10, 100], -50, -30, 1)'), 'moved out : the same width, at the edge')
        self.assertEqual([10, 100], run('clampWindow([10, 100], 0, 500, 1)'))
        self.assertEqual([50, 55], run('clampWindow([10, 100], 50, 50.1, 5)'), 'never narrower than a few samples')
        self.assertEqual([15, 25], run('zoomed([10, 30], 0.5, 20)'))
        self.assertEqual([10, 20], run('zoomed([10, 30], 0.5, 10)'), 'the instant under the pointer does not move')

    def test_the_video_view_attaches_its_video_as_a_follower_and_drops_only_it(self):
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        engine.eval('''
            var calls = [];
            function element() { return {hidden: false, className: '', src: '', textContent: '',
                                         addEventListener: function () {}}; }
            var document = {createElement: function () { return element(); }};
            var body = {classList: {add: function () {}}, appendChild: function () {}};
            var axis = {pause: function () { calls.push('pause'); },
                        detach: function () { calls.push('detach-all'); },
                        setDuration: function () { calls.push('setDuration'); },
                        attach: function (el, o) { calls.push(['attach', o.offset, o.fps, o.toggle]);
                                                   return function () { calls.push('drop'); }; }};
            var url = '/v1.mp4', handlers = {};
            var ctx = {axis: function () { return axis; },
                       on: function (k, fn) { handlers[k] = fn; },
                       source: function () { return {url: url}; }};
            var window = {WamaSurface: {registerBrick: function (k, d) { window.def = d; }}};
        ''' + (self.SERVED / 'brick-video-view.js').read_text(encoding='utf-8'))
        out = json.loads(engine.eval('''
            window.def.mount(body, ctx, {offset: 2, fps: 25});
            url = '/v2.mp4'; handlers.source({role: 'video'});
            JSON.stringify(calls)
        '''))
        # 2026-12-01 (Fabien : « poursuivre la lecture en changeant simplement de média ») : changing
        # the video no longer PAUSES the axis — the new one attaches to the running axis and starts
        # at its time, as the sound of the common transport does.
        self.assertEqual([['attach', 2, 25, True], 'drop', ['attach', 2, 25, True]],
                         out, 'its own follower dropped, never every medium ; no duration set by hand ;'
                              ' the click on the picture asked of the attach ; the axis never paused')

    def test_a_transport_without_media_mounts_only_the_commands(self):
        """`options.media: false` : the axis holds the clock on its own — no player is injected."""
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        engine.eval(
            'var mounted = [], injected = 0, body = {classList: {add: function () {}}};'
            'var window = {WamaSurface: {registerBrick: function (k, d) { window.def = d; }},'
            '  WamaTransport: {mount: function (b, o) { mounted.push(o.options.jump); return {}; }},'
            '  WamaAudioPlayer: {inject: function () { injected++; }}};'
            + (self.SERVED / 'brick-media-transport.js').read_text(encoding='utf-8'))
        out = json.loads(engine.eval(
            'var ctx = {config: {pk: 1, surface: {}}, axis: function () { return {}; }};'
            'var r = window.def.mount(body, ctx, {media: false, jump: 5});'
            'JSON.stringify([mounted, injected, r])'))
        self.assertEqual([[5], 0, {}], out)

    def test_the_plugins_ask_their_library_and_its_sheet_apart(self):
        from wama.common.surfaces import BRICKS
        chart, video = BRICKS['timeseries_chart'], BRICKS['video_view']
        self.assertEqual(('timeseries',), chart.consumes)
        self.assertEqual(('video',), video.consumes)
        self.assertIn('vendors/uplot-1.6.32/uPlot.min.css', chart.styles())
        self.assertFalse([p for p in chart.scripts() if p.endswith('.css')], 'a sheet is never a <script>')
        self.assertIn('common/js/wama-axis.js', chart.scripts())

    def test_a_model_without_sharing_lists_only_what_its_user_owns(self):
        """`listable_by` (2026-10-30) : the rule `can_view` already held for a loaded object — a
        model that does not inherit `ScopedVisibility` has no `visible_to`. Its owner field is read
        from the model (`owner_field_of`, 2026-12-07) : here a model with a `user` field."""
        from types import SimpleNamespace
        from unittest import mock
        from wama.common.utils.scoping import listable_by

        class Plain:
            model = SimpleNamespace(_meta=SimpleNamespace(get_field=lambda name: name))

            def filter(self, **kw):
                return kw

        class Shared(Plain):
            def visible_to(self, user):
                return 'shared'

        with mock.patch('wama.accounts.permissions.is_guest_account', return_value=False):
            self.assertEqual({'user': 'u'}, listable_by(Plain(), 'u'))
            self.assertEqual('shared', listable_by(Shared(), 'u'), 'sharing untouched')


class StemMixTest(SimpleTestCase):
    """The LIVE MIX of separated stems (2026-11-17, Fabien : « le mixage temps réel va dans la page
    d'édition »), run in V8 on the SERVED files with a stand-in WebAudio : the rule of the remix
    (original + Σ (gain − 1) · stem), every source started on the same sample — a stem that joins
    during the play included —, only the stems that move decoded, a memory bound said ; the mix a
    MEDIA the real axis follows, played by the transport as a version of the medium read. And its
    THREE MODES (Fabien, the same evening) : nothing moved → the original, one <audio> ; moved at
    ×1 → that exact mix ; moved at another speed → the SUM, one <audio> per stem on the axis — each
    file downloaded once and played from memory (six players would hold the six connections of the
    host), the bytes of one mode reused by the other."""

    SERVED = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'

    #: WebAudio, the least of it : each started source and each level node are recorded.
    FAKE_AUDIO = """
        var window = this, fetched = [], LENGTH = 200 * 48000, ac = null, said = [];
        function FakeAC() { this.currentTime = 10; this.state = 'running'; this.destination = {name: 'out'};
            this.started = []; this.closed = false; ac = this; }
        FakeAC.prototype.createGain = function () {
            var g = {name: 'gain', gain: {value: 1, setTargetAtTime: function (v) { this.value = v; }},
                     connect: function (to) { g.to = to; }}; return g; };
        FakeAC.prototype.createBufferSource = function () {
            var self = this, n = {playbackRate: {value: 1}, connect: function (to) { n.to = to; },
                start: function (when, offset) { self.started.push({key: n.buffer.key, when: when,
                    offset: offset, to: n.to, rate: n.playbackRate.value}); n.on = true; },
                stop: function () { n.on = false; }, disconnect: function () {}}; return n; };
        FakeAC.prototype.decodeAudioData = function (bytes, ok) { decoded.push(bytes.key);
            ok({key: bytes.key, length: LENGTH, numberOfChannels: 2, duration: LENGTH / 48000}); };
        FakeAC.prototype.resume = function () { return Promise.resolve(); };
        FakeAC.prototype.close = function () { this.closed = true; };
        // A <audio> played by the page : routed through a level node (`wired`), loaded from `src`.
        FakeAC.prototype.createMediaElementSource = function (el) {
            return {connect: function (to) { el.wired = to; }}; };
        var decoded = [], audios = [];
        function FakeAudio() { this.on = {}; this.attrs = {}; this.readyState = 0; this.paused = true;
            this.currentTime = 0; this.duration = NaN; this.playbackRate = 1; this.volume = 1;
            this.muted = false; this.seeking = false; this.ended = false; this.error = null; audios.push(this); }
        FakeAudio.prototype.addEventListener = function (n, fn) { (this.on[n] = this.on[n] || []).push(fn); };
        FakeAudio.prototype.removeEventListener = function (n, fn) {
            this.on[n] = (this.on[n] || []).filter(function (f) { return f !== fn; }); };
        Object.defineProperty(FakeAudio.prototype, 'src', {get: function () { return this._src; },
            set: function (v) { var a = this; a._src = v; Promise.resolve().then(function () {
                a.duration = LENGTH / 48000; a.readyState = 4;
                (a.on.loadedmetadata || []).slice().forEach(function (fn) { fn({type: 'loadedmetadata'}); }); }); }});
        FakeAudio.prototype.play = function () { this.paused = false; return Promise.resolve(); };
        FakeAudio.prototype.pause = function () { this.paused = true; };
        FakeAudio.prototype.load = function () {};
        FakeAudio.prototype.setAttribute = function (k, v) { this.attrs[k] = v; };
        FakeAudio.prototype.getAttribute = function (k) { return k in this.attrs ? this.attrs[k] : null; };
        FakeAudio.prototype.hasAttribute = function (k) { return k in this.attrs; };
        FakeAudio.prototype.removeAttribute = function (k) { delete this.attrs[k]; };
        // A file, downloaded : a Blob (its size, its bytes).
        function fakeFetch(url) { fetched.push(url);
            var key = url === '/o.wav' ? '' : url === '/o.m4a' ? 'playback' : url.slice(1, -4);
            return Promise.resolve({key: key, size: 1000, arrayBuffer: function () { return Promise.resolve({key: key}); }}); }
        var TRACKS = [{key: 'drums', label: 'Batterie', url: '/drums.wav', gain: 1},
                      {key: 'bass', label: 'Basse', url: '/bass.wav', gain: 1},
                      {key: 'vocals', label: 'Voix', url: '/vocals.wav', gain: 0.5}];
        function mixer(tracks, extra) { return window.WamaStemMix.create(Object.assign({original: '/o.wav', tracks: tracks || TRACKS,
            audioContext: function () { return new FakeAC(); }, fetch: fakeFetch,
            audio: function () { return new FakeAudio(); },
            objectUrl: function (blob) { return 'blob:' + (blob.key || 'original'); }, revokeUrl: function () {},
            status: function (t, k) { said.push([t, k]); }}, extra || {})); }
    """

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.engine = MiniRacer()
        self.engine.eval(self.FAKE_AUDIO + (self.SERVED / 'wama-stem-mix.js').read_text(encoding='utf-8'))

    def _eval(self, script):
        return json.loads(self.engine.eval('JSON.stringify((function(){' + script + '})())'))

    def _real_player_and_axis(self):
        """The stand-in DOM of the transport run, without its stand-in axis nor its stand-in player :
        the real ones here, and an axis whose time and frames the test drives."""
        self.engine.eval(RegistryTest._FAKE_DOM.split('var axis = {')[0]
                         + 'window.WamaStemMix = WamaStemMix;'
                         + 'document.addEventListener = function () {};'
                         + 'document.getElementById = function () { return null; };'
                         + (self.SERVED / 'wama-durations.js').read_text(encoding='utf-8')
                         + (self.SERVED / 'wama-audio-player.js').read_text(encoding='utf-8')
                         + (self.SERVED / 'wama-axis.js').read_text(encoding='utf-8'))
        self.engine.eval("""var frames = [], T = 0;
            var realAxis = window.WamaAxis.create({now: function () { return T; },
                frame: function (fn) { frames.push(fn); return frames.length; }, cancelFrame: function () {}});""")

    def test_the_mode_follows_the_levels_and_the_speed(self):
        modes = self._eval("""var M = window.WamaStemMix.modeFor;
            return [M({a: 1, b: 1}, 2), M({a: 1, b: 1}, 1), M({a: 1, b: 0}, 1), M({a: 1.5}, 1.0004),
                    M({a: 0.5}, 2), M({a: 0}, 0.5), M({}, 1)];""")
        self.assertEqual(['original', 'original', 'exact', 'exact', 'sum', 'sum', 'original'], modes,
                         'nothing moved : the original at any speed ; moved : exact at ×1 (a re-timing '
                         'nudge is still ×1), the sum at any other speed')

    def test_the_original_plays_its_playback_copy_and_the_exact_mix_decodes_the_original(self):
        """2026-11-18 : an MP3 is heard up to 771 ms off its `currentTime` after a seek, its M4A
        playback copy within 3 ms. The PLAYER of the original plays the copy the server gives
        (`playback`) ; the exact mix DECODES the original — the copy is a re-encode (8.7 % off the
        original, measured), the stems are subtracted from the original itself."""
        self._real_player_and_axis()
        self.engine.eval("""var P = window.WamaAudioPlayer;
            var FLAT = TRACKS.map(function (t) { return Object.assign({}, t, {gain: 1}); });
            var mix = mixer(FLAT, {playback: '/o.m4a'});
            mix.preload().then(function () { P.followLive('mix', mix.media, realAxis, 0, window.WamaStemMix.SYNC); });""")
        first = self._eval("""return {fetched: fetched.slice(), decoded: decoded.slice(),
            followers: realAxis.medias().map(function (m) { return m === mix.media ? 'mix' : m.src; })};""")
        self.assertEqual({'fetched': ['/o.m4a'], 'decoded': [], 'followers': ['mix', 'blob:playback']}, first,
                         'nothing moved : the copy is played, nothing else downloaded')
        self.engine.eval("mix.setGain('drums', 0);")
        exact = self._eval("return {mode: mix.mode(), fetched: fetched.slice(), decoded: decoded.slice()};")
        self.assertEqual('exact', exact['mode'])
        self.assertEqual(['', 'drums'], exact['decoded'], 'the ORIGINAL decoded, never the copy')
        self.assertEqual(['/o.m4a', '/o.wav', '/drums.wav'], exact['fetched'])

    def test_off_unit_speed_plays_the_sum_of_the_stems_each_from_memory(self):
        """Through the REAL common player (`followLive` hands the mix its axis, `joinAxis`) and the
        real axis : nothing moved plays the original alone ; a stem moved at ×2 puts one <audio> per
        audible stem on the axis — each from a `blob:` (no player holds a connection), a level above
        1 through its node ; back at ×1 the exact mix decodes the SAME files, nothing downloaded
        twice ; a stem at 0 leaves the axis."""
        self._real_player_and_axis()
        self.engine.eval("""var P = window.WamaAudioPlayer;
            var FLAT = TRACKS.map(function (t) { return Object.assign({}, t, {gain: 1}); });
            var mix = mixer(FLAT);
            mix.preload().then(function () { P.followLive('mix', mix.media, realAxis, 0, window.WamaStemMix.SYNC); });""")
        def state():
            return self._eval("""return {mode: mix.mode(), fetched: fetched.slice(), decoded: decoded.slice(),
                followers: realAxis.medias().map(function (m) { return m === mix.media ? 'mix' : m.src; }),
                levels: audios.filter(function (a) { return a.wired; }).map(function (a) {
                    return [a.src, a.wired.gain.value, a.wired.to === ac.destination]; }),
                memory: mix.memoryBytes()};""")
        first = state()
        self.assertEqual('original', first['mode'])
        self.assertEqual((['/o.wav'], []), (first['fetched'], first['decoded']),
                         'the original downloaded once, nothing decoded : nothing to mix')
        self.assertEqual(['mix', 'blob:original'], first['followers'], 'the original, played from memory')
        # Another speed, then a stem raised above 1 : the sum, one player per audible stem.
        self.engine.eval("realAxis.setRate(2); mix.setGain('drums', 1.5);")
        summed = state()
        self.assertEqual('sum', summed['mode'])
        self.assertEqual(['mix', 'blob:drums', 'blob:bass', 'blob:vocals'], summed['followers'],
                         'the original left the axis ; every stem joined it, each from a blob')
        self.assertEqual([['blob:drums', 1.5, True], ['blob:bass', 1, True], ['blob:vocals', 1, True]],
                         summed['levels'], 'each stem through its level node, a gain above 1 kept')
        self.assertEqual(4000, summed['memory'], 'four files kept, nothing decoded')
        self.engine.eval("mix.setGain('bass', 0);")
        self.assertEqual(['mix', 'blob:drums', 'blob:vocals'], state()['followers'], 'a stem at 0 leaves the axis')
        # Back at ×1 : the exact mix, decoded from the files already there.
        self.engine.eval("realAxis.setRate(1);")
        exact = state()
        self.assertEqual('exact', exact['mode'])
        self.assertEqual(['mix'], exact['followers'], 'the players left : the mix plays its buffers')
        self.assertEqual(['/o.wav', '/drums.wav', '/bass.wav', '/vocals.wav'], exact['fetched'],
                         'nothing downloaded twice')
        self.assertEqual(['', 'drums', 'bass'], exact['decoded'], 'the original and the moved stems')
        self.engine.eval("realAxis.setRate(0.5);")
        again = state()
        self.assertEqual(('sum', 4), (again['mode'], len(again['fetched'])))

    def _added(self, **track):
        """The tracks of the piece at 100 %, and one ADDED (2026-12-31), 200 s long like the piece."""
        self.engine.eval("var WITH = TRACKS.map(function (t) { return Object.assign({}, t, {gain: 1}); })"
                         ".concat([Object.assign({key: 'added:1', label: 'Ajout 1', url: '/mine.wav', gain: 1, added: true}, %s)]);"
                         % json.dumps(track))

    def test_an_added_track_is_heard_at_its_start_and_changes_nothing_at_zero(self):
        self._added(start=60)
        self.engine.eval('var mix = mixer(WITH); mix.media.currentTime = 30; mix.media.play();')
        first = self._eval("""return {started: ac.started.map(function (s) { return [s.key, s.when, s.offset, s.to.gain.value]; }),
            duration: mix.media.duration};""")
        self.assertEqual(['', 'mine'], [s[0] for s in first['started']], 'the original whole, and the added track')
        original, added = first['started']
        self.assertAlmostEqual(original[1] + 60 - original[2], added[1], msg='it enters when the piece reaches 60 s')
        self.assertEqual([0, 1], added[2:], 'from its beginning, at its whole level')
        self.assertEqual(260, first['duration'], 'it outlasts the piece')
        moved = self._eval("""ac.started.length = 0; ac.currentTime = 20; mix.setStart('added:1', 10);
            return ac.started.map(function (s) { return [s.key, s.when, s.offset]; });""")
        self.assertAlmostEqual(moved[0][2] - 10, moved[1][2], msg='already inside it : on the playhead of the piece')
        self.assertEqual(moved[0][1], moved[1][1])
        modes = self._eval("""var M = window.WamaStemMix.modeFor, A = {'added:1': true};
            return [M({a: 1, 'added:1': 0}, 1, A), M({a: 1, 'added:1': 1}, 1, A), M({a: 1, 'added:1': 1}, 2, A)];""")
        self.assertEqual(['original', 'exact', 'sum'], modes)

    def test_off_unit_speed_an_added_track_plays_beside_the_original(self):
        self._real_player_and_axis()
        self._added(start=60)
        self.engine.eval("""var P = window.WamaAudioPlayer, mix = mixer(WITH); realAxis.setRate(2);
            mix.preload().then(function () { P.followLive('mix', mix.media, realAxis, 0, window.WamaStemMix.SYNC); });""")
        followers = "return realAxis.medias().map(function (m) { return m === mix.media ? 'mix' : m.src; });"
        self.assertEqual(['mix', 'blob:original', 'blob:mine'], self._eval(followers), 'no separated track moved')
        self.engine.eval("mix.setGain('drums', 0);")
        self.assertEqual(['mix', 'blob:bass', 'blob:vocals', 'blob:mine'], sorted(
            self._eval(followers), key=['mix', 'blob:bass', 'blob:vocals', 'blob:mine', 'blob:original'].index))
        self.engine.eval("mix.setGain('drums', 1); mix.setGain('added:1', 0);")
        self.assertEqual(['mix', 'blob:original'], self._eval(followers))

    #: Decoded sounds that hold SAMPLES (10 a second, 1 2 3…) : what `relaid` puts where is read back.
    REAL_SAMPLES = """
        var laidOut = [];
        FakeAC.prototype.decodeAudioData = function (bytes, ok) {
            var n = bytes.key === '' ? 60 : 30, data = Float32Array.from({length: n}, function (_, i) { return (i + 1) / 100; });
            ok({key: bytes.key, length: n, numberOfChannels: 1, sampleRate: 10, duration: n / 10,
                getChannelData: function () { return data; }}); };
        FakeAC.prototype.createBuffer = function (channels, length, rate) {
            var data = new Float32Array(length);
            var made = {key: 'laid', length: length, numberOfChannels: channels, sampleRate: rate, duration: length / rate,
                        getChannelData: function () { return data; }};
            laidOut.push(made); return made; };
        // On the object the brick kept as its global, whatever a stand-in DOM made of `window` since.
        globalThis.Blob = function (parts) { this.key = 'laid'; this.size = parts[0].length; };
        globalThis.WamaApp = {Speech: {wavBytes: function (pcm) { return pcm; }}};
        var LAID = [{key: 'drums', label: 'Batterie', url: '/drums.wav', gain: 0, laid: [[4, 5], [1, 3]]}];
        function placed() { return laidOut.map(function (b) {
            return Array.from(b.getChannelData(0)).map(function (v) { return Math.round(v * 100); }); }); }
    """
    #: Three seconds separated from [4, 5[ then [1, 3[ of a six-second piece : each back at its place.
    AT_THEIR_PLACE = [0] * 10 + list(range(11, 31)) + [0] * 10 + list(range(1, 11))

    def test_a_track_separated_from_a_cut_piece_is_laid_back_where_it_was_taken(self):
        """2026-12-31 : a track separated from the kept parts of a piece holds them end to end, the original plays on the
        time of its file. Subtracted as it was, it ran ahead from the first cut on."""
        self.engine.eval(self.REAL_SAMPLES + 'var mix = mixer(LAID); mix.media.currentTime = 0; mix.media.play();')
        exact = self._eval("""return {placed: placed(), started: ac.started.map(function (s) {
            return [s.key, s.when, Math.round(s.offset * 1000) / 1000, s.to.gain.value]; }), duration: mix.media.duration};""")
        self.assertEqual([self.AT_THEIR_PLACE], exact['placed'])
        self.assertEqual([['', 10.05, 0.05, 1], ['laid', 10.05, 0.05, -1]], exact['started'],
                         'both on the time of the original')
        self.assertEqual(6, exact['duration'], 'the piece, not its track')

    def test_off_unit_speed_the_same_track_plays_laid_back_too(self):
        self._real_player_and_axis()
        self.engine.eval(self.REAL_SAMPLES + """var P = window.WamaAudioPlayer;
            var mix = mixer([Object.assign({}, LAID[0], {gain: 0.5})]); realAxis.setRate(2);
            mix.preload().then(function () { P.followLive('mix', mix.media, realAxis, 0, window.WamaStemMix.SYNC); });""")
        out = self._eval("""return {mode: mix.mode(), placed: placed(), followers: realAxis.medias().map(function (m) {
            return m === mix.media ? 'mix' : m.src; })};""")
        self.assertEqual({'mode': 'sum', 'placed': [self.AT_THEIR_PLACE], 'followers': ['mix', 'blob:laid']}, out)

    def test_every_source_starts_on_the_same_sample_and_only_what_moves_is_decoded(self):
        self.engine.eval('var mix = mixer(); mix.media.currentTime = 30; mix.media.play();')
        first = self._eval("""return {fetched: fetched.slice(), started: ac.started.map(function (s) {
            return [s.key, s.when, s.offset, s.to.name, s.to.gain.value]; }), playing: !mix.media.paused,
            ready: mix.media.readyState, duration: mix.media.duration};""")
        self.assertEqual(['/o.wav', '/vocals.wav'], first['fetched'],
                         'the original first (its length bounds the memory), then the stem the card '
                         'already sets at 50 % — nothing else')
        self.assertEqual([['', 10.05, 30.05, 'gain', 1], ['vocals', 10.05, 30.05, 'gain', -0.5]],
                         first['started'], 'one instant, one offset : the same sample ; the stem at (gain − 1)')
        self.assertEqual((True, 4, 200), (first['playing'], first['ready'], first['duration']))
        # Two seconds later, the drums move : decoded, they JOIN on the playhead of the others.
        self.engine.eval("ac.currentTime = 12; mix.setGain('drums', 0); mix.setGain('bass', 1);")
        joined = self._eval("""var d = ac.started.filter(function (s) { return s.key === 'drums'; });
            return {fetched: fetched.length, drums: d.map(function (s) { return [s.when, s.offset, s.to.gain.value]; }),
                    time: mix.media.currentTime, gains: mix.gains()};""")
        self.assertEqual(3, joined['fetched'], 'the drums decoded, the bass (at 100 %) not')
        self.assertEqual([[12.05, 32.05, -1]], joined['drums'], 'the playhead of the original at that instant')
        self.assertAlmostEqual(32, joined['time'])
        self.assertEqual({'drums': 0, 'bass': 1, 'vocals': 0.5}, joined['gains'])
        # Paused, moved, played again : every source restarts together from where it was set.
        out = self._eval("""mix.media.pause(); var at = mix.media.currentTime; ac.started.length = 0;
            mix.media.currentTime = 50; ac.currentTime = 20; mix.media.play();
            return {at: at, started: ac.started.map(function (s) { return [s.key, s.when, s.offset]; })};""")
        self.assertAlmostEqual(32, out['at'])
        self.assertEqual([['', 20.05, 50.05], ['drums', 20.05, 50.05], ['vocals', 20.05, 50.05]],
                         out['started'])

    def test_a_song_too_long_for_its_stems_is_said_not_decoded(self):
        self.engine.eval("LENGTH = 3000 * 48000; var mix = mixer(); var ok = null;"
                         "mix.preload().then(function () { mix.setGain('drums', 0).then(function (r) { ok = r; }); });")
        out = self._eval("return {ok: ok, said: said.map(function (s) { return s[0]; }), "
                         "bytes: mix.decodedBytes(), bound: window.WamaStemMix.MAX_DECODED_BYTES};")
        self.assertIs(False, out['ok'])
        self.assertTrue(any('mémoire' in s and 'Rendre le mixage' in s for s in out['said']), out['said'])
        self.assertEqual(3000 * 48000 * 8, out['bytes'], 'the original alone : no stem beyond the bound')

    def test_the_axis_follows_the_mix_the_transport_plays_live(self):
        """The real axis (`wama-axis.js`), the real common player and the transport brick : choosing
        the mix version puts the MIX on the axis THROUGH the common player (`followLive`, no file) —
        its exclusive playback both ways, the rule every sound of WAMA follows (the guard of
        `tests_editor_axis` : no `axis.attach(media` in the brick) ; the axis plays it, pauses it,
        and the mix asks the soft re-timing (`SYNC`)."""
        self._real_player_and_axis()
        self.engine.eval((self.SERVED / 'surfaces' / 'wama-surface.js').read_text(encoding='utf-8')
                         + (self.SERVED / 'surfaces' / 'brick-media-transport.js').read_text(encoding='utf-8'))
        self.engine.eval("""
            var mix = mixer();
            var ctx = window.WamaSurface.view({config: {pk: 7}, axis: realAxis, reads: {},
                sources: {audio: [{key: 'input', label: 'Entrée', url: '/in.wav'}]}, chosen: {audio: 'input'},
                slots: [{brick: 'media_transport', body: el('div'), head: el('span'), options: {role: 'audio'}}]});
            ctx.addSource('audio', {key: 'live-mix', label: 'Mixage', url: '', cut: {hidden: [[5, 10]], montage: [[10, null], [0, 5]]},
                render: function () {
                return mix.preload().then(function () {
                    return {media: mix.media, sync: window.WamaStemMix.SYNC, from: 'mixage'}; }); }});
            log.length = 0;
            realAxis.setCut([[1, 2]]);
            ctx.setSource('audio', 'live-mix');
        """)
        # The CUT of the version (2026-12-31) : the axis skips it while it is the one heard, then takes its own back.
        cut = 'return {cut: realAxis.cut(), montage: realAxis.montage()};'
        self.assertEqual({'cut': [[5, 10]], 'montage': [[10, None], [0, 5]]}, self._eval(cut))
        self.engine.eval("ctx.setSource('audio', 'input');")
        self.assertEqual({'cut': [[1, 2]], 'montage': []}, self._eval(cut))
        self.engine.eval("ctx.setSource('audio', 'live-mix');")
        out = self._eval("""var P = window.WamaAudioPlayer;
            var attached = realAxis.medias()[0] === mix.media;
            // Another sound of the page, playing on its own axis : the mix starting cuts it.
            var other = {paused: false, pause: function () { this.paused = true; },
                         play: function () { this.paused = false; return Promise.resolve(); },
                         addEventListener: function () {}, removeEventListener: function () {}};
            P.followLive('other', other, window.WamaAxis.create({}), 0);
            other.paused = false;
            realAxis.play();
            var playing = !mix.media.paused, cut = other.paused, counted = P.isPlaying();
            realAxis.pause();
            var paused = mix.media.paused;
            // And the other way : a sound that cuts every player (`pauseAll`) cuts the mix too.
            realAxis.play(); var again = !mix.media.paused; P.pauseAll();
            return {attached: attached, followers: realAxis.medias().length, playing: playing,
                    cut: cut, counted: counted, paused: paused, again: again, stopped: mix.media.paused,
                    started: ac.started.length, duration: realAxis.duration()};""")
        self.assertTrue(out['attached'], 'the mix is the medium the axis follows')
        self.assertEqual(1, out['followers'], 'the file player left the axis')
        self.assertEqual((True, True), (out['playing'], out['paused']), 'the axis plays it and pauses it')
        self.assertTrue(out['cut'], 'the mix starting cuts the other sounds (exclusive playback)')
        self.assertTrue(out['counted'], 'the common player knows a sound plays (`isPlaying`)')
        self.assertEqual((True, True), (out['again'], out['stopped']), 'cutting every player cuts the mix')
        self.assertEqual(4, out['started'], 'twice the original and the stem at 50 %')
        self.assertEqual(200, out['duration'], 'the axis covers the song')

    def test_the_slider_stops_at_the_bound_of_its_setting(self):
        """2026-11-17 : the bound of a level was written twice (×2 in the brick, ×4 in the remix).
        It is declared once, on the setting the slot names (`levels` → its `max` in the served
        schema) ; the brick reads it there — a setting without a bound gives no gain above 100 %."""
        src = (self.SERVED / 'surfaces' / 'brick-stem-mixer.js').read_text(encoding='utf-8')
        start = src.index('    function maxPercent(')
        rule = src[start:src.index('\n    }\n', start) + 6]
        self.assertIn('maxPercent(ctx, options.levels)', src, 'the slider reads the declared bound')
        self.engine.eval(rule)
        def bound(schema):
            return self.engine.eval("maxPercent({settings: function () { return {schema: %s}; }}, "
                                    "'remix_levels')" % json.dumps(schema))
        self.assertEqual(200, bound([{'name': 'remix_levels', 'max': 2.0}]))
        self.assertEqual(400, bound([{'name': 'other', 'max': 2.0}, {'name': 'remix_levels', 'max': 4}]))
        self.assertEqual(100, bound([{'name': 'remix_levels'}]), 'undeclared : never above the stem')
        self.assertEqual(100, bound([]))

    def test_solo_is_a_listening_aid_that_never_writes_the_levels(self):
        """2026-11-18 (Fabien : « mettre une piste en solo, un bouton S à gauche du bouton
        speaker ») : the tracks in solo alone are HEARD, each at its level ; the others are silent
        while one is in solo. What is written (and rendered) stays the LEVELS — never the solo."""
        src = (self.SERVED / 'surfaces' / 'brick-stem-mixer.js').read_text(encoding='utf-8')
        start = src.index('    function heardLevel(')
        self.engine.eval(src[start:src.index('\n    }\n', start) + 6])
        out = json.loads(self.engine.eval('''JSON.stringify((function () {
            var levels = {voice: 0.5, drums: 1, bass: 0};
            function all(solo) { return ['voice', 'drums', 'bass'].map(function (k) { return heardLevel(levels, solo, k); }); }
            return {none: all({}), voice: all({voice: true}), two: all({voice: true, bass: true}), off: all({voice: false})};
        })())'''))
        self.assertEqual([0.5, 1, 0], out['none'], 'no solo : every level')
        self.assertEqual([0.5, 0, 0], out['voice'], 'the solo track alone, at its level')
        self.assertEqual([0.5, 0, 0], out['two'], 'a muted track in solo stays muted')
        self.assertEqual([0.5, 1, 0], out['off'])
        # A track whose CARD is turned off (2026-12-01, `card_activity`) is not heard, whatever its
        # level or the solo ; its level stays its own — what is written never says it removed
        # (the server sends its level and `active: false`, never a gain 0 : the first gesture on a
        # slider wrote it into `remix_without`, and turning it back on did not bring it back).
        turned_off = json.loads(self.engine.eval('''JSON.stringify((function () {
            var levels = {voice: 0.5, drums: 1};
            return ['voice', 'drums'].map(function (k) { return heardLevel(levels, {drums: true}, k, {drums: true}); });
        })())'''))
        self.assertEqual([0, 0], turned_off)
        self.assertIn("if (t.active === false) off[t.key] = true;", src)
        # Nor listed (2026-12-24, Fabien) — the gesture is `composer.stem_mixer` (nightly, in the page).
        self.assertIn("if (off[t.key]) return;", src)
        self.assertIn("listed.forEach(function (t) { set(t.key, 1); });", src, '« Tout à 100 % » spares it')
        self.assertIn("var g = isFinite(t.gain) ? Number(t.gain) : 1;", src, 'the level, not what is heard')
        self.assertIn('var g = levels[t.key];', src, 'the written values read the levels, not what is heard')
        self.assertLess(src.index('data-mixer="solo"'), src.index('data-mixer="mute"'), 'S left of the speaker')
        css = (Path(settings.BASE_DIR) / 'wama/common/static/common/css/wama-surface.css').read_text(encoding='utf-8')
        self.assertRegex(css, r'\.wama-brick-mixer \{ padding:', 'the brick has its margins')


class BricksOutsideThePageWriteOnlyWhenDeclaredTest(SimpleTestCase):
    """2026-11-19 (Fabien : « pas d'objection de ma part pour ouvrir la preview en écriture là où
    c'est justifié ») : a brick mounted OUTSIDE its page (`WamaSurface.view`, the tab of a step in
    the viewer — `BrickSlot.face`) writes the settings of the element and launches its steps only
    when its host says so (`edit`) — through THE gestures of the page (`gestures`, one writing for
    both), on the served kernel, in V8 : the settings route of the page, the ▶ route of a step with
    its optional box ticked first. Without `edit` : a read-only context, as before."""

    SERVED = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js' / 'surfaces' / 'wama-surface.js'

    def _ctx(self, edit, answer=None):
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        if answer is not None:
            # The common question before the ▶ of a step (`queue-actions.js`), answered `answer`.
            engine.eval("""var asked = [];
                this.WamaQueueActions = {confirmUpstreams: function (coords, process) {
                    asked.push([coords.surface, coords.pk, process]); return Promise.resolve(%s); }};
            """ % json.dumps(answer))
        else:
            engine.eval('var asked = null;')
        base = (self.SERVED.parent.parent / 'wama-app-base.js').read_text(encoding='utf-8')
        engine.eval(base[base.index('  const PAGE = '):base.index('  // Lit une réponse JSON en DISANT')]
                    + """var window = this, posted = [], heard = {}, addEventListener = function () {};
            var document = {addEventListener: function (name, f) { (heard[name] = heard[name] || []).push(f); }};
            var setTimeout = function () { return 0; }, clearTimeout = function () {};
            var fetch = function () { return new Promise(function () {}); };
            window.WamaApp = {csrfToken: function () { return 't'; }, sendLine: sendLine, outlives: outlives,
                nothingUndone: function () { return false; },
                csrfFetch: function (url, token, opts) { posted.push([url, (opts || {}).body || null]);
                    return Promise.resolve({}); },
                jsonOrExplain: function () { return {}; }, toast: function () {}};
        """ + self.SERVED.read_text(encoding='utf-8'))
        engine.eval("""var seen = null;
            window.WamaSurface.registerBrick('probe', {mount: function (body, ctx) { seen = ctx; return {}; }});
            window.WamaSurface.view({edit: %s, canEdit: true,
                config: {settings_url: '/set/7/', process_url: '/run/7/__process__/', process_slot: '__process__',
                         toggles: {remix: 'remix_stems'}, data_url: '/data/7/', app: 'composer', pk: 7},
                settings: {schema: [{name: 'remix_levels'}], values: {}},
                slots: [{brick: 'probe', body: {}}]});
            if (seen.saveSettings) { seen.saveSettings({remix_levels: {drums: '0.5'}}); }
            if (seen.run) { seen.run('remix'); }""" % ('true' if edit else 'false'))
        self.engine = engine
        return json.loads(engine.eval("""JSON.stringify({canEdit: !!seen.canEdit,
            save: typeof seen.saveSettings, run: typeof seen.run, posted: posted, asked: asked,
            settings: seen.settings ? seen.settings().values : null})"""))

    def test_the_tab_writes_through_the_gestures_of_the_page(self):
        out = self._ctx(edit=True)
        self.assertEqual((True, 'function', 'function'), (out['canEdit'], out['save'], out['run']))
        self.assertEqual({'remix_levels': {'drums': '0.5'}, 'remix_stems': True}, out['settings'],
                         'the levels written, then the box of the step ticked before its launch')
        self.assertEqual(['/set/7/', '/set/7/', '/run/7/remix/'], [url for url, _body in out['posted']],
                         'the settings route of the page, then the ▶ route of the step')
        self.assertEqual({'remix_levels': {'drums': '0.5'}}, json.loads(out['posted'][0][1]))

    def test_a_step_launched_from_a_brick_asks_the_common_question_first(self):
        """2026-12-24, fresh-eyes review : « Rendre le mixage » from the tab of the viewer launched
        without the question of the decision of 2026-11-19 (b) — the element was not named to the
        tab. ONE question for every ▶ of a step of the kernel : a brick (`run`) and the bar of the
        page (`apply`) ; a no launches nothing."""
        yes, no = self._ctx(edit=True, answer='kept'), self._ctx(edit=True, answer=False)
        self.assertEqual([['composer', 7, 'remix']], yes['asked'])
        self.assertEqual([['composer', 7, 'remix']], no['asked'])
        self.assertIn('/run/7/remix/', [url for url, _body in yes['posted']])
        self.assertEqual(['/set/7/', '/set/7/'], [url for url, _body in no['posted']],
                         'the box is ticked first (it changes what takes place), then nothing goes')
        kernel = self.SERVED.read_text(encoding='utf-8')
        self.assertIn('acts.askUpstreams(surface.reruns)', kernel, 'the ▶ of the page bar asks too')

    def test_a_step_of_the_history_made_elsewhere_passes_behind_the_tab_and_comes_back_to_it(self):
        """Fresh review, 2026-12-27 : a level moved in the tab, then ↶ in the panel : the level left AFTER the step and
        wrote the undone value again."""
        self._ctx(edit=True)
        read = lambda name: json.loads(self.engine.eval(f'JSON.stringify({name})'))
        for _ in range(8):
            self.engine.eval('0')
        self.engine.eval("""posted = []; var told = [], wait = [], end = null;
            seen.on('flush', function () { seen.saveSettings({remix_levels: {drums: '0.2'}}); });
            seen.on('history', function (said) { told.push(said.settings); });
            function step(pk) { heard['wama:card-step'].forEach(function (f) { f({detail: {wait: wait,
                url: '/common/api/card/composer/' + pk + '/history/', over: new Promise(function (r) { end = r; })}}); }); }
            step(17); 0""")
        self.assertEqual((0, 0, False), (read('posted.length'), read('wait.length'), read('seen.stepping()')), 'another card')
        self.engine.eval('step(7); 0')
        self.assertEqual((['/set/7/'], 1, True), ([u for u, _b in read('posted')], read('wait.length'), read('seen.stepping()')))
        self.engine.eval("""heard['wama:card-settings'].forEach(function (f) { f({detail: {settings: {remix_levels: {drums: '0.9'}},
            url: '/common/api/card/composer/7/history/'}}); }); end(true); 0""")
        self.engine.eval('0')
        self.assertEqual(([{'remix_levels': {'drums': '0.9'}}], {'drums': '0.9'}, False),
                         (read('told'), read('seen.settings().values.remix_levels'), read('seen.stepping()')))

    def test_without_its_host_saying_so_a_brick_outside_the_page_only_reads(self):
        out = self._ctx(edit=False)
        self.assertEqual((False, 'undefined', 'undefined', []),
                         (out['canEdit'], out['save'], out['run'], out['posted']))

    def test_every_tab_a_slot_names_is_a_step_of_its_app(self):
        """The contract of the declaration, on every surface : a slot shown in a tab (`face`) names
        a step of the pipeline of its app — a tab that does not exist would never show it."""
        from wama.common.services.process_pipeline import app_pipeline
        from wama.common.surfaces import SURFACES, load_all
        load_all()
        declared = [(found, slot) for found in SURFACES.values() for slot in found.slots if slot.face]
        self.assertTrue(declared, 'the mixer of the composer declares its tab')
        for found, slot in declared:
            with self.subTest(surface=found.id, slot=slot.id):
                pipeline = app_pipeline(found.app)
                self.assertIsNotNone(pipeline, f'{found.app} has no pipeline')
                self.assertIn(slot.face, [spec.key for spec in pipeline.specs])


class AnUnreadableAvailabilityClosesThePageTest(SimpleTestCase):
    """2026-11-10 — a generated app declares the `available` of its surfaces as a GLUE HOLE until its
    glue is written: the card that carries the ✎ must not break, the page says it is unavailable —
    the rule of every declaration read by string (`process_eta`, `declared_result`)."""

    def _surface(self, available):
        from wama.common.surfaces import BrickSlot, Surface
        return Surface(app='x', key='edit', label='Éditer', model='x.Item',
                       slots=(BrickSlot('text', 'text_sections', 0, 0, 12, 10),),
                       reads={}, edits='draft_file', available=available)

    def test_a_hole_closes_the_page_with_its_reason(self):
        def hole(item):
            raise NotImplementedError('available `hole` non généré (marche B)')
        with self.assertLogs('wama.common.surfaces', level='WARNING'):
            ok, reason = self._surface(hole).can_open(object())
        self.assertFalse(ok)
        self.assertIn('non généré', reason)

    def test_a_refusal_of_the_app_is_still_said_as_written(self):
        ok, reason = self._surface(lambda item: (False, 'Rien à lire.')).can_open(object())
        self.assertEqual((False, 'Rien à lire.'), (ok, reason))


class BrickCompositionTest(SimpleTestCase):
    """2026-12-08 (Fabien : « l'aperçu n'a pas de particularité. Il hérite de ce qu'il contient.
    Donc les raccourcis appartiennent bien aux briques fondamentales. […] Pour j/k/l, ils serviraient
    si l'utilisateur interagit avec la preview, sinon, c'est le transport de la page ») — a brick
    CONTAINS bricks (`UIBrick.contains`, ordered ; shared with the composed timeline zone) and
    inherits their keys at the scope of the hand (`keys_of`) ; a key two levels declare is an
    intended PRIORITY, said in the help (`key_priorities`, `shortcut_rows`)."""

    @staticmethod
    def _bricks():
        from wama.common.surfaces import BRICKS, load_all
        load_all()
        return BRICKS

    def test_every_contained_brick_is_registered_and_none_contains_itself(self):
        bricks = self._bricks()
        composed = {key: b for key, b in bricks.items() if b.contains}
        self.assertTrue({'item_preview', 'media_viewer'} <= set(composed))
        for key, brick in composed.items():
            with self.subTest(brick=key):
                self.assertEqual([], [k for k in brick.contained() if k not in bricks],
                                 'an unknown key in `contains`')
                self.assertNotIn(key, brick.contained())
                self.assertEqual(sorted(brick.contained()), sorted(set(brick.contained())))
                self.assertEqual(list(brick.contains), brick.to_dict()['contains'])

    def test_a_declared_composition_arranges_exactly_the_bricks_it_contains(self):
        """2026-12-23 (prerequisite of the universal card) : HOW a composed brick arranges what it
        contains is declared with the tree of the kept compositions, and refused at registration when it
        says anything else than `contains` — a declaration is not repaired like a kept layout."""
        from unittest import mock

        from wama.common.surfaces import BRICKS, UIBrick, nest_ids, register_brick
        for key, brick in self._bricks().items():
            with self.subTest(brick=key):
                self.assertEqual(list(brick.contains) if brick.composition else [],
                                 nest_ids(brick.composition) if brick.composition else [])
        tree = {'rows': [{'brick': 'entry', 'collapsed': True},
                         {'tabs': [{'brick': 'inputs'}, {'brick': 'preview'}], 'active': 'preview'},
                         {'columns': [{'brick': 'settings', 'size': 2}, {'brick': 'actions'}]}]}
        parts = ('entry', 'inputs', 'preview', 'settings', 'actions')

        def card(contains=parts, composition=tree):
            return UIBrick(key='card', name='card', description='', contains=contains, composition=composition)
        with mock.patch.dict(BRICKS):
            self.assertEqual(tree, register_brick(card()).to_dict()['composition'])
            for wrong in (card(contains=parts[::-1]), card(contains=parts[:-1]),
                          card(composition={'rows': [{'brick': 'entry', 'folded': True}]}, contains=('entry',)),
                          card(composition={'rows': [{'brick': 'entry', 'collapsed': 'yes'}]}, contains=('entry',)),
                          card(composition={'rows': [], 'columns': []}, contains=()),
                          card(composition={'rows': [{'brick': 'entry'}, {'brick': 'entry'}]}, contains=('entry', 'entry'))):
                with self.subTest(wrong=wrong.composition, contains=wrong.contains), self.assertRaises(ValueError):
                    register_brick(wrong)

    def test_the_walk_is_ordered_deep_without_duplicate_nor_cycle(self):
        from unittest import mock

        from wama.common.surfaces import BRICKS, UIBrick

        def brick(key, *contains):
            return UIBrick(key=key, name=key, description='', contains=contains)
        fake = {b.key: b for b in (brick('zone', 'timeline', 'lanes', 'timeline'),
                                   brick('lanes', 'segments', 'automation', 'zone'),
                                   brick('timeline'), brick('segments'), brick('automation'))}
        with mock.patch.dict(BRICKS, fake):
            self.assertEqual(('timeline', 'lanes', 'segments', 'automation'), fake['zone'].contained())
            self.assertEqual([('timeline', ('zone',)), ('lanes', ('zone',)),
                              ('segments', ('zone', 'lanes')), ('automation', ('zone', 'lanes'))],
                             list(fake['zone'].walk()))

    def test_the_preview_inherits_the_transport_keys_at_the_scope_of_the_hand(self):
        from wama.common.surfaces import keys_of
        bricks = self._bricks()
        self.assertEqual((), bricks['item_preview'].shortcuts, 'it declares nothing of its own')
        inherited = keys_of('item_preview')
        page = [s for s in bricks['media_transport'].shortcuts if s.scope == 'page' and not s.option]
        self.assertEqual([(s.keys, s.names) for s in page], [(s.keys, s.names) for s in inherited])
        self.assertEqual({'brick'}, {s.scope for s in inherited})
        self.assertEqual({'media_transport'}, {s.part for s in inherited})
        # Counterproof : without `contains`, the preview has no keys at all — the gap of 2026-12-07.
        from dataclasses import replace
        self.assertEqual((), keys_of(replace(bricks['item_preview'], contains=())))

    def test_an_account_setting_of_the_transport_follows_it_into_what_contains_it(self):
        from wama.common.surfaces import keys_of
        moved = {'media_transport': {'toggle': ['KeyX']}}
        for key in ('item_preview', 'media_viewer'):
            with self.subTest(brick=key):
                actions = {k: n for s in keys_of(key, moved) for k, n in zip(s.keys, s.names)}
                self.assertEqual('toggle', actions['KeyX'])
                self.assertNotIn('Space', actions)

    def test_in_the_viewer_its_transport_goes_first_then_its_browsing(self):
        """The cascade, as the common keyboard runs it (`media-preview.js` : the transport handles
        ←/→ first while playing, the browsing otherwise) — said the same way by the help."""
        from types import SimpleNamespace

        from wama.common.surfaces import _composed, key_priorities, keys_of, shortcut_rows
        claims = {(k, s.part, n) for s in keys_of('media_viewer') for k, n in zip(s.keys, s.names)}
        self.assertIn(('ArrowLeft', '', 'previous_file'), claims)
        self.assertIn(('ArrowLeft', 'media_transport', 'jump_back'), claims, 'its preset (`part_keys`)')
        # What the old copy had forgotten, the viewer takes it : now declared.
        for key, name in (('Shift+KeyL', 'loop'), ('Shift+m', 'metronome'),
                          ('Ctrl+ArrowLeft', 'jump_back_short'), ('Shift+ArrowLeft', 'jump_back_far')):
            self.assertIn((key, 'media_transport', name), claims, key)
        overlaps = {k['key']: k for k in _composed('media_viewer')[1]}
        self.assertEqual(('media_transport', 'media_viewer'),
                         (overlaps['ArrowLeft']['near'][0], overlaps['ArrowLeft']['far'][0]))
        priorities = key_priorities([SimpleNamespace(brick='media_viewer', options={})])
        rows = shortcut_rows('media_viewer', keys_of('media_viewer'), priorities)
        jump = next(r for r in rows if r['part'] == 'media_transport' and 'ArrowLeft' in r['keys'])
        self.assertIn('sinon ← : fichier précédent', jump['action'])
        browse = next(r for r in rows if not r['part'] and 'ArrowLeft' in r['keys'])
        self.assertNotIn('sinon', browse['action'], 'the outer brick is the « otherwise »')
        # A LAYER gives its scope to what it inherits (2026-12-12) : the viewer's transport keys are
        # « quand elle est ouverte », the preview's « quand elle a la main ».
        self.assertEqual({'layer'}, {s.scope for s in keys_of('media_viewer') if s.part == 'media_transport'})
        self.assertEqual({'brick'}, {s.scope for s in keys_of('item_preview') if s.part == 'media_transport'})

    def test_a_key_claimed_at_two_levels_is_a_said_priority_not_a_conflict(self):
        from types import SimpleNamespace

        from wama.common.surfaces import key_conflicts, key_priorities, keys_of, shortcut_rows
        from wama.common.utils.volet import page_groups
        bricks = self._bricks()
        slots = [SimpleNamespace(brick=k, options={}) for k in page_groups()[0][1]]
        self.assertEqual([], key_conflicts(slots))
        found = {(p['key'], p['near']['brick'], p['far']['brick']): p for p in key_priorities(slots)}
        space = found[('Space', 'item_preview', 'inspector_panel')]
        self.assertEqual('', space['inside'])
        self.assertIn('sinon', space['said'])
        self.assertEqual('media_viewer', found[('ArrowLeft', 'media_transport', 'media_viewer')]['inside'])
        rows = shortcut_rows('item_preview', keys_of('item_preview'), list(found.values()))
        toggle = next(r for r in rows if r['names'] == ['toggle'])
        self.assertIn('sinon Espace', toggle['action'])
        self.assertIn(bricks['inspector_panel'].name, toggle['action'])
        # Counterproof : the inspector alone, nothing nearer — no priority.
        self.assertEqual([], key_priorities([SimpleNamespace(brick='inspector_panel', options={})]))
        # A LAYER is nearer too (2026-12-08) : the card menu, open, takes ↓ before the page.
        down = next(p for p in found.values() if p['key'] == 'ArrowDown' and p['near']['brick'] == 'card_menu')
        self.assertIn('est ouvert', down['said'])

    def test_a_key_bound_to_an_absent_option_is_said_nowhere_it_does_not_exist(self):
        """2026-12-17 : the inspector's Tab walks the marks of the chosen card only in a list that
        HAS marks (option `marks` — the cam_analyzer results). A page brick receives no option : the
        app-page help and the assistant must not announce it, like the conflicts and priorities
        never counted it (`offered`, one rule for every reader). And a SURFACE says only what its
        slots offer (`Surface.shortcuts_of` : five surfaces announced « Enter : go to the typed
        time » for a transport without its `goto` field, found at the re-check of the same day)."""
        from types import SimpleNamespace

        from wama.common.app_registry import APP_CATALOG
        from wama.common.surfaces import SURFACES, key_conflicts, keys_of, load_all, offered
        from wama.common.utils.volet import page_bricks, page_controls_config
        self._bricks()
        declared = [s for s in keys_of('inspector_panel') if s.option == 'marks']
        self.assertEqual([('Tab', 'Shift+Tab')], [s.keys for s in declared], 'the rule measures nothing')
        self.assertEqual((), offered(declared))
        self.assertEqual(tuple(declared), offered(declared, {'marks': True}))
        group = next(g for g in page_controls_config()['shortcuts'] if g['brick'] == 'inspector_panel')
        self.assertNotIn('Tab', [k for row in group['items'] for k in row['keys']])
        said = page_bricks(next(iter(APP_CATALOG)))
        entry = next(b for b in said['bricks'] if b['key'] == 'inspector_panel')
        self.assertTrue(entry['shortcuts'], 'the assistant reads the inspector keys')
        self.assertFalse(any('next_mark' in s['names'] for s in entry['shortcuts']))
        # The conflicts see the option too : beside a list of segments (Tab at page scope), the
        # inspector conflicts on Tab only when it is given its marks.
        segments = SimpleNamespace(brick='segment_list', options={})
        self.assertNotIn('Tab', [k for k, *_ in key_conflicts(
            [SimpleNamespace(brick='inspector_panel', options={}), segments])])
        self.assertIn('Tab', [k for k, *_ in key_conflicts(
            [SimpleNamespace(brick='inspector_panel', options={'marks': True}), segments])])
        # Every declared surface : no shortcut said whose option none of the brick's slots gives —
        # and at least one said BECAUSE its slot gives it (else the check would measure nothing).
        load_all()
        given_and_said = 0
        for surface in SURFACES.values():
            for brick in {s.brick for s in surface.slots}:
                options = {k for s in surface.slots if s.brick == brick
                           for k, v in (s.options or {}).items() if v}
                for shortcut in surface.shortcuts_of(brick):
                    if shortcut.option:
                        self.assertIn(shortcut.option, options, f'{surface.id} · {brick} : {shortcut.keys}')
                        given_and_said += 1
        self.assertGreater(given_and_said, 0)

    def test_a_brick_with_its_own_page_meets_only_the_bricks_of_every_page(self):
        from wama.common.utils.volet import always_there, page_groups
        groups = dict(page_groups())
        bricks = self._bricks()
        app_pages = groups.pop("les pages d'application")
        self.assertIn('inspector_panel', app_pages)
        self.assertIn('card_menu', app_pages, 'a brick of every page is on the app pages too')
        # Whichever brick declares its own page (no app named : the registry says which).
        own = {keys[0]: keys for keys in groups.values()}
        self.assertEqual({k for k, b in bricks.items() if b.is_page and b.found_by}, set(own))
        self.assertTrue(own, 'the rule measures nothing without a brick that has its own page')
        for key, keys in own.items():
            with self.subTest(brick=key):
                self.assertNotIn(key, app_pages)
                self.assertIn('media_viewer', keys, 'the base page loads the viewer everywhere')
                self.assertNotIn('inspector_panel', keys, 'an app-page brick is not on that page')
                self.assertTrue(all(always_there(bricks[k]) for k in keys[1:]))

    def test_the_assistant_tells_a_brick_with_its_own_page_on_that_page_only(self):
        """Revérification of 2026-12-08 : the assistant (`page_bricks`) listed the bricks of every
        page and the app pages, never a brick that has ITS page (the Studio canvas, a Lab player, a
        scene) — its keys were said by the « ? » of its page and by nobody else. It is said on ITS
        page (`own_pages`, the routes it declares since 2026-12-30 : it was the folder of its template,
        one key for thirty pages), and nowhere else. A brick a template mounts on its own page declares
        its routes ; every scene is on a page of the constellation."""
        from wama.common.scenes import SCENES
        from wama.common.utils.volet import own_pages, page_bricks, page_key_of, view_of
        bricks = self._bricks()
        for key, brick in bricks.items():
            self.assertEqual(bool(brick.found_by) and brick.mount.endswith('.html'), bool(brick.routes), key)
            for route in brick.routes:
                self.assertEqual(route, view_of(page_key_of(route)), f'{key} : a route WAMA serves')
        self.assertTrue(SCENES)
        for scene in SCENES.values():
            self.assertIn(page_key_of(scene.page_url_name or 'common:scene'), own_pages(bricks['constellation']))
        own = {(k, page) for k, b in bricks.items() for page in own_pages(b)}
        self.assertTrue(own, 'the rule measures nothing without a brick that has its own page')
        for key, page in sorted(own):
            with self.subTest(brick=key, page=page):
                said = page_bricks(page)
                entry = next((b for b in said['bricks'] if b['key'] == key), None)
                self.assertIsNotNone(entry)
                self.assertTrue(entry['own_page'])
                self.assertTrue(entry['shortcuts'], 'its keys are said')
                # Counterproof : another page of the same namespace does not list it, nor an app page.
                for other in ('common-journal', 'studio-pipelines_catalog', 'transcriber'):
                    self.assertNotIn(key, [b['key'] for b in page_bricks(other)['bricks']])

    def test_the_help_and_the_assistant_read_the_inherited_keys(self):
        from wama.common.utils.volet import page_bricks, page_controls_config
        groups = {g['brick']: g for g in page_controls_config()['shortcuts']}
        self.assertIn('item_preview', groups)
        self.assertTrue(any('sinon' in i['action'] for i in groups['item_preview']['items']))
        from wama.common.app_registry import APP_CATALOG
        said = page_bricks(next(iter(APP_CATALOG)))
        entry = next(b for b in said['bricks'] if b['key'] == 'item_preview')
        self.assertIn('media_transport', {s['part'] for s in entry['shortcuts']})
        self.assertTrue(any('Espace' in p for p in said['priorities']))

    def test_an_account_setting_of_a_contained_brick_reaches_the_keyboard_of_the_page(self):
        """What the help says, the common keyboard gets : the preview and the viewer read their
        playback keys under the transport's name, so an account's table for the transport is sent
        with those of the page bricks (`page_controls_config()['keys']`) — the gap of the evening of
        2026-12-08, seen by the fresh-context review."""
        from unittest import mock

        from wama.common.surfaces import keys_of
        from wama.common.utils.volet import page_controls_config
        moved = {'media_transport': {'toggle': ['KeyX']}}
        with mock.patch('wama.common.utils.user_keys.user_keymap', return_value=moved):
            config = page_controls_config()
        self.assertEqual(moved, config.get('keys'))
        help_rows = {g['brick']: g for g in config['shortcuts']}['item_preview']['items']
        self.assertIn('KeyX', [k for r in help_rows if r['names'] == ['toggle'] for k in r['keys']])
        # Counterproof : a brick no page holds nor contains is not sent.
        with mock.patch('wama.common.utils.user_keys.user_keymap', return_value={'score_view': {}}):
            self.assertNotIn('keys', page_controls_config())
        self.assertTrue(keys_of('item_preview'))


class EveryKeyOwnerIsDeclaredTest(SimpleTestCase):
    """2026-12-08 (Fabien : « tout doit être déclaré ») — every owner the common keyboard hears
    (`WamaKeys.register({ owner: '<x>' …`, in the served code of every world) is DECLARED : a brick
    of the registry, or a module a brick names as the one that handles its keys (`handled_by`), or
    the page's own help ; an observer takes no key. What is not yet declared is listed here, a list
    that can only SHRINK (measured on 2026-12-08, the cartography of `WAMA_VOLETS §3-ter`)."""

    #: Owners that take keys without declaring them — EMPTY since the evening of 2026-12-08 (the
    #: seven of the morning are bricks ; the shuttle became a part that takes no key) : any entry
    #: is a new gap.
    NOT_YET_DECLARED = ()
    #: Owners declared otherwise : the page help (`PAGE_HELP_SHORTCUT`), its first-visit hint (an
    #: observer), the history (`card_history`, `handled_by` wama-history.js).
    DECLARED_ELSEWHERE = {'page_controls': 'PAGE_HELP_SHORTCUT', 'page_hint': 'observer',
                          'history': 'common/js/wama-history.js'}

    def test_every_owner_is_declared_but_the_listed_gaps(self):
        import re

        from django.conf import settings

        from wama.common.surfaces import BRICKS, load_all
        load_all()
        base = Path(settings.BASE_DIR)
        owners = set()
        for root in ('wama', 'wama_lab', 'wama_data'):
            for path in (base / root).rglob('*'):
                if path.suffix not in ('.js', '.html') or {'tests', 'vendors', 'vendor'} & set(path.parts):
                    continue
                text = path.read_text(encoding='utf-8', errors='ignore')
                owners |= set(re.findall(r"WamaKeys\.register\(\{\s*owner:\s*'(\w+)'", text))
        self.assertIn('media_transport', owners, 'the scan reads nothing')
        handled = {s.handled_by for b in BRICKS.values() for s in b.shortcuts if s.handled_by}
        self.assertIn(self.DECLARED_ELSEWHERE['history'], handled)
        undeclared = owners - set(BRICKS) - set(self.DECLARED_ELSEWHERE)
        self.assertEqual(sorted(self.NOT_YET_DECLARED), sorted(undeclared),
                         'an owner takes keys without declaring them (declare it as a brick), or a '
                         'declared one is still listed (take it out)')

    @staticmethod
    def registrations():
        """`{owner: {scope, …}}` — the scopes each owner REGISTERS at, in the served code of every
        world (an observer takes no key : not counted ; no scope is the module's default, `page`)."""
        import re
        from collections import defaultdict

        from django.conf import settings
        found = defaultdict(set)
        for root in ('wama', 'wama_lab', 'wama_data'):
            for path in (Path(settings.BASE_DIR) / root).rglob('*'):
                if path.suffix not in ('.js', '.html') or {'tests', 'vendors', 'vendor'} & set(path.parts):
                    continue
                text = path.read_text(encoding='utf-8', errors='ignore')
                for owner, body in re.findall(r"WamaKeys\.register\(\{\s*owner:\s*'(\w+)'(.*?)handle", text, re.S):
                    if re.search(r'observe:\s*true', body):
                        continue
                    scope = re.search(r"scope:\s*'(\w+)'", body)
                    found[owner].add(scope.group(1) if scope else 'page')
        return found

    def test_each_owner_registers_at_the_scope_of_its_registry_entry(self):
        """Revérification of 2026-12-08 : two owners said one scope in the registry and registered
        another — the viewer, a LAYER of the common keyboard, declared « quand elle a la main » ;
        the read-only notice of the card menu, declared with the menu's layer keys, registered at
        the page. The help and the priorities are read from the declaration : it is the scope the
        keyboard applies. Rules : a layer registers as a layer and declares only layer keys (a
        field's keys aside) ; a page registration takes keys the brick declares for the page."""
        from wama.common.surfaces import BRICKS, load_all
        load_all()
        registered = self.registrations()
        self.assertIn('layer', registered['card_menu'], 'the scan reads nothing')
        for owner, scopes in registered.items():
            if owner not in BRICKS:
                continue
            declared = {s.scope for s in BRICKS[owner].shortcuts if s.scope != 'field'}
            with self.subTest(owner=owner, registered=sorted(scopes), declared=sorted(declared)):
                self.assertEqual('layer' in scopes, 'layer' in declared)
                if 'layer' in declared:
                    self.assertEqual({'layer'}, declared, 'a layer declares only what it takes open')
                if 'page' in scopes:
                    self.assertIn('page', declared, 'a page registration takes page keys')


class EveryKeyTableFollowsTheRegistryTest(SimpleTestCase):
    """Generic (2026-11-13) : a brick that asks the common keyboard for the ACTION of a keystroke
    (`WamaKeys.action(e, '<brick>', TABLE)`, in its script or a module it requires) has a table
    equal, key by key and name by name, to what it declares in the registry (`Shortcut.names`) —
    whichever brick, no list to keep : the score view joins by declaring, like the next one.
    And a brick that NAMES its actions without being found turns it red — the first version read
    only a listener named `e` and skipped `image_boxes` (`ev`) in silence (d5's counter-proof)."""

    #: Bricks whose named keys are read through the TRANSPORT's table (`wama-axis.js`,
    #: `Keys.action(e, owner, TRANSPORT_KEYS)` — the owner is a variable) : held by
    #: `BrickShortcutsTest.test_the_transport_reads_an_action_and_its_table_matches_the_registry`.
    #: The viewer left it on 2026-12-08 : it CONTAINS the transport, its own keys are its browsing.
    READ_THROUGH_THE_TRANSPORT = ('media_transport',)
    #: Bricks whose keys are still TESTED BY HAND (no `names`) — measured on 2026-11-13, the rest of
    #: the port to `WamaKeys.action` (`WAMA_VOLETS §3-ter`). A list that can only SHRINK : a ported
    #: brick leaves it in the same commit, a new brick never enters it. Keys not named by design
    #: are not counted : those typed in a field, those the brick only follows, Escape.
    NOT_YET_NAMED = ()          # empty since 2026-11-14 : every entry is now a new gap

    def test_every_brick_names_its_keys_but_the_declared_gaps(self):
        from wama.common.surfaces import BRICKS, load_all
        load_all()
        unnamed = {key for key, brick in BRICKS.items()
                   if any(not s.names and s.scope != 'field' and not s.follows
                          and s.keys != ('Escape',) for s in brick.shortcuts)}
        self.assertEqual(set(self.NOT_YET_NAMED), unnamed,
                         'a brick tests its keys by hand (add its names), or a ported brick is still '
                         'listed (take it out)')

    def test_each_literal_key_table_is_the_declared_one(self):
        import re

        from django.contrib.staticfiles import finders

        from wama.common.surfaces import BRICKS, load_all
        load_all()
        checked = []
        for key, brick in BRICKS.items():
            # The brick's code as `BrickShortcutsTest._sources` reads it : its scripts, and the
            # module that handles a key for it (`handled_by` — a PAGE brick has no script).
            paths = [*brick.scripts(), *{s.handled_by for s in brick.shortcuts if s.handled_by}]
            for path in paths:
                found = finders.find(path) if str(path).endswith('.js') else None
                if not found:
                    continue
                code = Path(found).read_text(encoding='utf-8', errors='ignore')
                call = re.search(r"WamaKeys\.action\(\w+, '%s', (\w+)\)" % re.escape(key), code)
                if not call:
                    continue
                table = re.search(r'(?:var|const|let)\s+%s\s*=\s*\{(.*?)\}\s*;' % call.group(1),
                                  code, re.S)
                # The keys THIS module reads : those it handles for the brick (`handled_by`), or —
                # for the brick's own script — those no other module handles. The viewer's browsing
                # keys are in its page module, its transport keys in the transport's table.
                handles = any(s.handled_by == path for s in brick.shortcuts)
                declared = {k: n for s in brick.shortcuts
                            if (s.handled_by == path if handles else not s.handled_by)
                            for k, n in zip(s.keys, s.names)}
                with self.subTest(brick=key):
                    self.assertTrue(table, f'{key} : table {call.group(1)} not declared in {path}')
                    self.assertEqual(declared, dict(re.findall(r"'([^']+)':\s*'(\w+)'", table.group(1))))
                checked.append(key)
        named = {key for key, brick in BRICKS.items() if any(s.names for s in brick.shortcuts)}
        self.assertEqual(set(), named - set(checked) - set(self.READ_THROUGH_THE_TRANSPORT),
                         'a brick names its actions but no literal `WamaKeys.action` reads its table')
        self.assertIn('score_view', checked, 'the rule measures nothing without its first bricks')


class SettingsOfAPageTest(SimpleTestCase):
    """2026-11-29 (`ROADMAP §17quater` step 5, Fabien : « tout réglage d'un process rapide réglable
    dans la page d'édition ») : the settings a surface declares (`Surface.settings`) are settings
    of the schema of its app, they reach the page WITH the choices read on the output of the
    element (`Param.options_from`, as in the ⚙), and the common brick shows them whatever input
    context the schema keeps them for — the declaration of the surface is the authority."""

    SERVED = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js' / 'surfaces' / 'brick-item-settings.js'

    def test_every_declared_setting_is_in_the_schema_of_its_app(self):
        from wama.common.surfaces import load_all
        from wama.common.utils.param_schema import schema_for_app
        seen = 0
        for found in load_all().values():
            names = found.page_settings()
            if not names:
                continue
            seen += 1
            known = {p.get('name') for p in schema_for_app(found.app)}
            self.assertEqual([], sorted(set(names) - known),
                             f"{found.id} : réglage déclaré absent du schéma de l'app")
        self.assertGreater(seen, 1, 'more than one surface declares settings')
        # A brick that says what a SETTING changes (`options.notice`, 2026-12-04) reads it on the page.
        notices = [(found, slot.options['notice']) for found in load_all().values() for slot in found.slots
                   if (slot.options or {}).get('notice')]
        self.assertTrue(notices, 'the rule measures nothing')
        for found, notice in notices:
            with self.subTest(found.id):
                self.assertIn(notice['setting'], found.page_settings())
                self.assertTrue(notice['text'])

    def test_the_page_receives_the_choices_read_on_the_output_of_the_element(self):
        from unittest import mock
        from wama.common import surface_views
        found = mock.Mock(app='fake')
        found.page_settings.return_value = ('kept',)
        item = mock.Mock(kept=['a'])
        schema = [{'name': 'kept', 'options_from': {'port': 'p', 'property': 'labels'}},
                  {'name': 'other'}]
        resolved = [{'name': 'kept', 'choices': [['a', 'a'], ['b', 'b']]}]
        with mock.patch('wama.common.utils.app_modes.element_schema', return_value=schema),                 mock.patch('wama.common.services.process_pipeline.item_schema_choices',
                           return_value=resolved) as choices:
            out = surface_views._settings_of(found, item)
        choices.assert_called_once_with([schema[0]], item)
        self.assertEqual(resolved, out['schema'], 'the schema of THIS element, its choices resolved')
        self.assertEqual({'kept': ['a']}, out['values'])

    def test_the_brick_shows_a_setting_the_schema_keeps_for_one_input_context(self):
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        engine.eval("""var window = this, rendered = null, mounted = null;
            var setTimeout = function () { return 0; }, clearTimeout = function () {};
            function node() { return {classList: {add: function () {}}, setAttribute: function () {},
                appendChild: function () {}, addEventListener: function () {},
                querySelectorAll: function () { return []; }}; }
            var document = {createElement: node};
            window.WamaParams = {render: function (form, schema, opts) { rendered = {schema: schema, opts: opts}; },
                                 read: function () { return {}; }};
            window.WamaSurface = {registerBrick: function (key, def) { mounted = def.mount; }};
        """ + self.SERVED.read_text(encoding='utf-8'))
        out = json.loads(engine.eval("""(function () {
            var declared = [{name: 'what', contexts: ['item']}, {name: 'how'}, {name: 'elsewhere', contexts: ['item']}];
            mounted(node(), {canEdit: true, settings: function () { return {schema: declared, values: {what: [1]}}; },
                             context: function () { return {}; }, saveSettings: function () {}},
                    {fields: ['what', 'how']});
            return JSON.stringify({names: rendered.schema.map(function (p) { return p.name; }),
                                   contexts: rendered.schema.map(function (p) { return p.contexts || null; }),
                                   declared: declared[0].contexts, context: rendered.opts.context});
        })()"""))
        self.assertEqual(['what', 'how'], out['names'], 'the fields the slot names, among the declared')
        self.assertEqual([None, None], out['contexts'], 'no input context hides a declared setting')
        self.assertEqual(['item'], out['declared'], 'the schema of the page is left as it was')
        self.assertEqual('surface', out['context'])
