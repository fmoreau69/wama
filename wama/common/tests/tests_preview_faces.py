"""Faces d'aperçu DÉCLARÉES par une app, et Comparer sur des vidéos (2026-10-05, demande de
Fabien : voir la détection de l'anonymizer APRÈS le traitement, « la même formule » que le mode
Comparer des autres apps).

Held here : the « Détection » face exists once the detection ran, serves the INPUT with the
detections document as an overlay, is the reference side of Compare ; Compare is offered for two
videos (not only two images) ; an app that declares no face keeps the old shape.

Since 2026-10-12 the face is the one of the PROCESS `detect` (`preview_utils._process_faces`) —
the hand-written declaration is gone (`REMOVAL_LEDGER R119`) : its key is the process key, its
input url carries the common `?v=` like every face. Everything else is held unchanged here.
"""
import json
import os
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings

from wama.anonymizer.models import Media
from wama.common.utils.media_paths import app_media_dir


class DetectionFaceOfTheAnonymizerTest(TestCase):

    def setUp(self):
        from wama.accounts.permissions import GROUP_PREFIX
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        media = override_settings(MEDIA_ROOT=self.root, MEDIA_URL='/media/')
        media.enable()
        self.addCleanup(media.disable)
        self.user = get_user_model().objects.create_user('preview_faces_owner', password='x')
        self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}recherche')[0])
        self.client.force_login(self.user)

    def _file(self, sub, name, data=b'x'):
        rel = f"{app_media_dir('anonymizer', self.user.id, sub)}/{name}"
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as out:
            out.write(data)
        return rel

    def _media(self, **kw):
        return Media.objects.create(user=self.user, file=self._file('input', 'street.mp4'),
                                    file_ext='.mp4', media_type='video', status='SUCCESS', **kw)

    def _preview(self, media, side=None):
        url = f'/common/preview/anonymizer/{media.pk}/' + (f'?side={side}' if side else '')
        return self.client.get(url).json()

    def test_after_the_detection_the_face_serves_the_input_with_its_detections(self):
        doc = self._file('output', 'street_detections_yolo_1.json',
                         json.dumps({'kind': 'detections', 'frames': []}).encode())
        media = self._media(detections_file=doc,
                            output_file=self._file('output', 'street_blurred_yolo_1.mp4'))
        sides = self._preview(media)['sides']
        self.assertEqual([{'key': 'detect', 'label': 'Détection', 'icon': 'fa-vector-square'}],
                         sides['faces'])
        self.assertEqual('detect', sides['compare_base'])
        self.assertTrue(sides['comparable'], 'two videos are comparable now')
        face = self._preview(media, 'detect')
        self.assertEqual('detect', face['side'])
        self.assertTrue(face['url'].split('?')[0].endswith('/street.mp4'), 'the INPUT is shown')
        self.assertIn('street_detections_yolo_1.json', face['overlay']['url'])
        self.assertEqual('detections', face['overlay']['kind'])

    def test_before_the_detection_there_is_no_face_and_compare_goes_back_to_the_input(self):
        media = self._media(output_file=self._file('output', 'street_blurred_yolo_2.mp4'))
        sides = self._preview(media)['sides']
        self.assertEqual([], sides['faces'])
        self.assertEqual('input', sides['compare_base'])
        self.assertTrue(sides['comparable'])
        self.assertEqual('input', self._preview(media, 'detect')['side'],
                         'an absent face falls back to the input')

    def test_what_is_shown_is_not_a_setting_of_the_card_any_more(self):
        """2026-11-28 (Fabien : « Quoi afficher » leaves the card) : the overlay carries its data
        and the card's blur thresholds — boxes, labels and confidence are display options of the
        overlay itself: since 2026-12-19, LAYERS declared on the server, the account's choice
        (`utils/overlay_layers.py`, `WamaOverlayLayers`)."""
        doc = self._file('output', 'street_detections_yolo_3.json', b'{"kind": "detections"}')
        overlay = self._preview(self._media(detections_file=doc), 'detect')['overlay']
        self.assertEqual({'kind', 'url', 'thresholds'}, set(overlay))
        from wama.common.utils.param_schema import schema_for_app
        names = {p['name'] for p in schema_for_app('anonymizer')}
        self.assertEqual(set(), names & {'show_preview', 'show_boxes', 'show_labels', 'show_conf'})


class CompareLetsBothVideosPlayTest(TestCase):
    """The common « exclusive playback » (`wama-app-base.js`) pauses every other media when one
    starts : the compared video started by the sync paused the reference at once (seen in the
    browser on 2026-10-05). Since 2026-10-06 the panel and the modal build Compare with ONE common
    view (`WamaMediaPreview.compareView`, in the preview brick since 2026-10-13 : the output laid
    OVER the reference, a slider — the modal showed two videos side by side) : the escape hatch
    lives there, and both surfaces use it."""

    @staticmethod
    def _body(name, function, indent='    '):
        from django.conf import settings
        from pathlib import Path
        text = Path(settings.BASE_DIR, 'wama', 'common', 'static', 'common', 'js',
                    name).read_text(encoding='utf-8')
        body = text[text.index(function):]
        return body[:body.index('\n' + indent + '}\n')]

    def test_the_common_compare_view_lets_the_two_videos_play_together(self):
        view = self._body('media-preview.js', 'function compareView')
        self.assertIn("setAttribute('data-wama-multiplay'", view)
        # Both videos FOLLOW one axis (2026-11-05), the only clock — no more « the output follows
        # the reference » (`syncVideos`, retired).
        self.assertIn('playOnAxis(view, [{ el: base, opts: { toggle: true } }, { el: topMedia }])', view)
        self.assertNotIn('syncVideos', view)
        self.assertIn('wama-compare-top', view, 'the output laid over the reference')
        self.assertIn('wama-compare-range', view, 'a slider')

    def test_the_line_is_dragged_with_the_pointer_and_the_slider_follows(self):
        """2026-12-08 (Fabien : « pouvoir la faire glisser directement à la souris, sans avoir besoin
        d'utiliser le curseur ») : a handle ON the line, the only part of the layer that takes the
        pointer, through the common pointer brick (`WamaGestures.track` : mouse, pen, finger) ; the
        pointer sets the slider, which stays. The position is a pure function, run under V8."""
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv')
        from .tests_cap_from_js import FAKE_DOM, JS
        v8 = MiniRacer()
        v8.eval(FAKE_DOM)
        v8.eval((JS / 'media-preview.js').read_text(encoding='utf-8'))
        out = v8.eval("""(function () {
            var at = window.WamaMediaPreview.compareSplitAt, box = {left: 100, width: 400};
            return [at(300, box), at(150, box), at(40, box), at(900, box), at(300, {left: 0, width: 0})];
        })()""")
        self.assertEqual([50, 12.5, 0, 100, None], list(out), 'the middle, a quarter, bounded, unmeasured')
        view = self._body('media-preview.js', 'function compareView')
        self.assertIn("handle.className = 'wama-compare-handle'", view)
        self.assertIn('window.WamaGestures.track(handle', view, 'the common pointer brick, on the handle only')
        self.assertIn('range.value = String(at)', view, 'the pointer sets the slider')
        # La poignée suit la ligne par la variable que la feuille BORNE : écrite en `left`, elle sortait
        # de la référence au bord et faisait défiler l'hôte de côté (2026-12-26).
        self.assertIn("wrap.style.setProperty('--wama-compare-at', range.value + '%')", view,
                      'the handle follows the slider')
        self.assertNotIn('handle.style.left', view, 'never past the edge of the reference')
        from pathlib import Path
        from django.conf import settings
        css = Path(settings.BASE_DIR, 'wama', 'common', 'static', 'common', 'css',
                   'media-preview.css').read_text(encoding='utf-8')
        self.assertIn('.wama-compare-top { pointer-events: none; }', css,
                      'a click on the image still goes to the reference (play / pause)')
        self.assertRegex(css, r'\.wama-compare-handle \{[^}]*cursor: ew-resize')
        self.assertRegex(css, r'\.wama-compare-handle \{[^}]*left: clamp\([^;]*var\(--wama-compare-at, 50%\)',
                         'bounded inside the reference by half its knob, on both edges')

    def test_compare_owns_its_geometry_whatever_the_host(self):
        """2026-10-06 (Fabien : « l'image de sortie s'étire et s'agrandit au lieu de se
        superposer ») : the modal's generic media rules (`max-width: 100%`, full-screen height)
        reached the OUTPUT layer and squeezed it to the clipped width. The host may size the
        REFERENCE only ; the layer keeps the reference's box (`contain`, no host bound)."""
        import re
        from django.conf import settings
        css = os.path.join(settings.BASE_DIR, 'wama', 'common', 'static', 'common', 'css')
        with open(os.path.join(css, 'media-preview.css'), encoding='utf-8') as fh:
            modal = re.sub(r'/\*.*?\*/', '', fh.read(), flags=re.S)       # comments out
        # The HOST rules are the viewer's (`#wamaMediaPreviewModal …`) ; the component's own rules
        # live in the same sheet since 2026-10-13 (moved from wama-inspector.css with its JS).
        rules = re.findall(r'([^{}]+)\{([^}]*)\}', modal)
        host = [(sel, body) for sel, body in rules if '#wamaMediaPreviewModal' in sel]
        selectors = [s.strip() for sel, _body in host for s in sel.split(',')]
        reaching = [s for s in selectors if re.search(r'\.preview-container (img|video)\b', s)]
        self.assertTrue(reaching, 'the instrument sees the host media rules')
        for selector in reaching:
            self.assertIn(':not(.wama-compare', selector, f'host rule reaches Compare : {selector}')
        for sel, body in host:
            self.assertFalse('.wama-compare-top' in sel and re.search(r'width|height', body),
                             f'the host never sizes the output layer : {sel}')
        component = modal
        rule = re.search(r'\.wama-compare \.wama-compare-top > img[^{]*\{([^}]*)\}', component)
        self.assertIsNotNone(rule)
        for declaration in ('max-width: none', 'max-height: none', 'object-fit: contain'):
            self.assertIn(declaration, rule.group(1))

    def test_compared_videos_carry_the_common_strip_not_the_browser_controls(self):
        """2026-12-03 (Fabien : « est-ce que tout est bien parfaitement aligné ») : the common strip
        drives the axis both videos follow. Without the transport brick, the browser's controls on
        BOTH — the layer covers those of the reference over the clipped part."""
        view = self._body('media-preview.js', 'function compareView')
        self.assertNotRegex(view, r'<video[^>]*\bcontrols\b')
        self.assertIn('_stripOn(playOnAxis(', view)
        self.assertIn('else [base, topMedia].forEach(function (m) { m.controls = true; });', view)

    def test_the_panel_and_the_modal_build_compare_with_the_common_view(self):
        # The panel's Compare is the common face viewer's since 2026-10-28 (the assistant's job lines
        # mount the same viewer).
        self.assertIn('P.faceViewer(previewHost', self._body('wama-inspector.js', 'function fillPreview'))
        panel = self._body('media-preview.js', 'function compare(s, failed)', indent='        ')
        # La modale charge (`_modalCompare`) puis rend, fichier par fichier (`_showCompare`).
        modal = (self._body('media-preview.js', 'function _modalCompare')
                 + self._body('media-preview.js', 'function _showCompare'))
        for surface in (panel, modal):
            self.assertIn('compareView(', surface)
            self.assertIn('compareFaces(', surface, 'the two faces are fetched by one brick too')
        self.assertNotIn('buildPreviewContent', modal, 'no more side-by-side copies')
