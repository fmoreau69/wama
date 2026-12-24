"""The faces of the common preview ARE the processes of the card's pipeline (`ROUTE §F3b`,
2026-10-12 — Fabien : « le pipeline étant l'unité commune à tout WAMA, la preview pourrait
s'adapter au pipeline »).

Held here :
  - INVENTORY (step 0) : every process of every declared pipeline has a readable result — a
    text (`ProcessSpec.result`, decision n°1 of the day : « le process porte sa sortie ») or
    files (`outputs`) — or is LISTED with its reason. The list can only shrink ;
  - DERIVATION : a process with something to show is a face, in the order of the graph, typed
    by the output port of its function (detections over the input, a score as text, a voice as
    audio) ; a face that shows what the Input, the Output or a previous face shows is not one
    step more ; a reserved side is never a face ; a broken reader breaks no other face ; a file
    announced but gone from the disk is not shown ; an app without pipeline keeps Input | Output ;
  - the transcriber, end to end over HTTP : « Locuteurs », « Résumé », « Cohérence » between its
    Input and its Output (the transcription, which IS its Output, is not repeated) ;
  - the declaration travels with the pipeline : exported to the manifest, read back by the
    generator ;
  - NOTHING the apps' own result modals showed is lost (2026-10-13, Fabien : « on ne doit rien
    perdre, on complète le commun ») : the summary as markdown, the coherence as a REPORT (score
    coloured by its level, notes, the proposal set against the checked text), a word count on
    every text face.
The anonymizer's « Détection » face (the process `detect`) keeps its own parity test,
`tests_preview_faces`.
"""
import ast
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

#: Processes with NO declared readable result, and why — this list can only SHRINK. A process
#: that gains one must leave it (the test fails on a useless entry, like every WAMA exemption).
UNREADABLE = {
    # (`anonymizer.blur` left on 2026-11-08 : `outputs=('output_file',)` since fef25cdb0.)
    'enhancer.generate': "its original is kept apart by the Output process (`native_outputs`) only "
                         "when the Output transforms it — the face of a kept original is to come",
    'imager.generate': "same as `enhancer.generate` : its original is kept by the Output process "
                       "when transformed",
    'synthesizer.generate': "same as `enhancer.generate` : its original is kept by the Output "
                            "process when transformed",
    'avatarizer.enhance': "it renders the card's Output itself (`output_step(transform=)` under "
                          "another key than `output`) : its face IS the Output",
    'transcriber.align': "it re-times words ; its effect reads on the segments (a `segments` "
                         "renderer is to come)",
}


def _real_pipelines():
    from wama.common.catalog import function_catalog
    from wama.common.sandbox import sandbox_labels
    from wama.common.services.process_pipeline import APP_PIPELINES
    function_catalog.load_all()
    twins = set(sandbox_labels())
    return {app: pipe for app, pipe in APP_PIPELINES.items()
            if app not in twins and not app.startswith('demo')}


class EveryProcessHasAReadableResultTest(SimpleTestCase):
    databases = '__all__'

    def test_every_process_shows_something_or_says_why(self):
        from wama.common.services.output_process import OUTPUT_KEY
        unreadable = {f'{app}.{spec.key}'
                      for app, pipe in _real_pipelines().items() for spec in pipe.specs
                      if not (spec.result or spec.outputs or spec.key == OUTPUT_KEY)}
        self.assertEqual(set(UNREADABLE), unreadable,
                         'a new process without readable result, or an entry that became useless')

    def test_each_declared_reader_resolves(self):
        from wama.common.catalog.function_catalog import resolve_impl
        declared = [(app, spec) for app, pipe in _real_pipelines().items()
                    for spec in pipe.specs if isinstance(spec.result, str) and spec.result]
        self.assertTrue(declared, 'the instrument sees the declarations')
        for app, spec in declared:
            with self.subTest(process=f'{app}.{spec.key}'):
                self.assertTrue(callable(resolve_impl(spec.result)))

    def test_the_declaration_travels_with_the_pipeline(self):
        """Exported in the `pipeline` manifest, read back for the generator — like `eta`."""
        from wama.common.manifests.codegen.function_specs_gen import render_function_specs
        from wama.common.manifests.codegen.pipeline_decl import process_specs
        pipe = _real_pipelines()['transcriber']
        read = {s['key']: s['result'] for s in process_specs(pipe.manifest())}
        self.assertEqual('transcriber.utils.transcript_documents:summary_text', read['summarize'])
        self.assertEqual('', read['align'])
        manifest = json.loads((Path(settings.BASE_DIR) / 'manifests' / 'apps' / 'transcriber.json')
                              .read_text(encoding='utf-8'))
        # The real transcriber runs its pipeline from a worker the manifest does not declare as
        # its lifecycle task (not generated) : named here, only to reach the rendering.
        manifest['body'].setdefault('processing', {})['tasks'] = [
            {'function': 'transcribe', 'lifecycle': True}]
        src, reason = render_function_specs(manifest)
        self.assertIsNotNone(src, reason)
        rendered = {}
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.Call) and getattr(node.func, 'id', '') == 'ProcessSpec':
                rendered[node.args[0].value] = {k.arg: getattr(k.value, 'value', None)
                                                for k in node.keywords}
        self.assertEqual(read['summarize'], rendered['summarize'].get('result'))
        self.assertNotIn('result', rendered['align'])
        # The FORM of the result travels the same way (2026-10-13).
        forms = {s['key']: s['result_format'] for s in process_specs(pipe.manifest())}
        self.assertEqual(('markdown', 'coherence', ''),
                         (forms['summarize'], forms['coherence'], forms['align']))
        self.assertEqual('markdown', rendered['summarize'].get('result_format'))
        self.assertEqual('coherence', rendered['coherence'].get('result_format'))
        self.assertNotIn('result_format', rendered['align'])

    def test_the_coherence_checks_are_shown_as_reports(self):
        """Every process that runs the common coherence brick declares the REPORT form — the
        describer and transcriber modals showed its score in colour and its proposal side by
        side ; a plain text face would lose both."""
        coherence = [(app, spec) for app, pipe in _real_pipelines().items() for spec in pipe.specs
                     if spec.key == 'coherence']
        self.assertEqual({'describer', 'transcriber'}, {app for app, _ in coherence})
        for app, spec in coherence:
            with self.subTest(app=app):
                self.assertEqual('coherence', spec.result_format)

    def test_the_speaker_turns_are_shown_as_segments(self):
        """The transcriber's modal drew each turn with its speaker in colour ; a plain text face
        would lose that."""
        self.assertEqual('segments', _real_pipelines()['transcriber'].spec('diarize').result_format)


class _MediaRootMixin:

    def _media_root(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        media = override_settings(MEDIA_ROOT=self.root, MEDIA_URL='/media/')
        media.enable()
        self.addCleanup(media.disable)

    def _file(self, rel, data=b'x'):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as out:
            out.write(data)
        return rel


class ProcessFacesTest(_MediaRootMixin, TestCase):

    def setUp(self):
        self._media_root()
        self.request = RequestFactory().get('/')
        self.user = get_user_model().objects.create_user('pipeline_faces_owner', password='x')

    def _faces(self, app, item, input_data=None, output_data=None, same_as=None):
        from wama.common.utils.preview_utils import _process_faces
        return _process_faces(app, item, self.request, input_data, output_data, same_as)

    def _face_of(self, rel):
        from wama.common.utils.preview_utils import _media_face
        return _media_face(f'/media/{rel}', self.request)

    def test_the_score_of_the_composer_is_a_face_and_its_audio_is_the_output(self):
        from wama.composer.models import ComposerGeneration
        audio = self._file('composer/output/song.wav')
        gen = ComposerGeneration(user=self.user, prompt='p', audio_output=audio,
                                 planned_score=self._file('composer/output/song.abc', b'X:1'))
        faces = self._faces('composer', gen, output_data=self._face_of(audio))
        self.assertEqual(['plan'], list(faces), 'the render IS the Output : not repeated')
        meta, data = faces['plan']
        from wama.composer.function_specs import PIPELINE
        self.assertEqual({'key': 'plan', 'label': PIPELINE.spec('plan').label, 'icon': 'fa-music'},
                         meta)
        self.assertEqual('text/vnd.abc', data['mime_type'], 'a score opens as text, everywhere')

    def test_a_file_gone_from_the_disk_is_not_shown(self):
        from wama.composer.models import ComposerGeneration
        gen = ComposerGeneration(user=self.user, prompt='p', planned_score='composer/output/gone.abc')
        self.assertEqual({}, self._faces('composer', gen))

    def test_a_score_face_is_engraved_and_played_on_the_audio_it_is_taken_from(self):
        """2026-11-15, Fabien : « on bascule sur la partition, la lecture se poursuit […] montrant
        le défilement de la partition avec les notes jouées comme dans la page d'édition ». The
        viewer is told what it needs : the text, the audios of the item and the one the score is
        TAKEN from (a process without upstream reads the input, one after the render the output),
        the page that edits it, and the scripts the bricks declare."""
        from wama.common.utils.preview_utils import INPUT_FACE, _score_face
        from wama.composer.models import ComposerGeneration
        cover = self._file('composer/input/cover.wav')
        song = self._file('composer/output/song.wav')
        abc = b'X:1\nM:4/4\nQ:1/4=60\n% wama-sync: 0:2.000 4000:6.000\nK:C\nC4|\n'
        gen = ComposerGeneration.objects.create(
            user=self.user, prompt='p', melody_reference=cover, audio_output=song,
            extracted_score=self._file('composer/output/reduced.abc', abc),
            parts_score=self._file('composer/output/full.abc', abc),
            rendered_score=self._file('composer/output/played.abc', abc))
        inp, out = self._face_of(cover), self._face_of(song)
        faces = self._faces('composer', gen, inp, out)
        reduced = _score_face('composer', gen, 'extract_score', faces['extract_score'][1], inp, out)['score']
        self.assertIn('wama-sync', reduced['abc'], 'its marks travel with it')
        self.assertEqual([('input', INPUT_FACE), ('output', 'Sortie')],
                         [(a['key'], a['label']) for a in reduced['audios']])
        self.assertEqual('input', reduced['follows'], 'taken from the input : the cover')
        # 2026-11-18 : the face follows the audio its process READS — taken from the REMIX
        # (`cover_from_remix`), the reduced score keeps the input's time, never the output's.
        gen.cover_from_remix = gen.remix_stems = gen.separate_stems = True
        gen.stems_index = self._file('composer/output/stems.json', b'{"stems": []}')
        gen.remix_audio = self._file('composer/output/remix.wav')
        from wama.composer.function_specs import PIPELINE
        self.assertTrue(PIPELINE.upstream_output(gen, 'extract_score', 'audio').endswith('remix.wav'))
        remixed = _score_face('composer', gen, 'extract_score', faces['extract_score'][1], inp, out)['score']
        self.assertEqual('input', remixed['follows'], 'the remix keeps the time of the input')
        gen.cover_from_remix = gen.remix_stems = gen.separate_stems = False
        self.assertEqual(f'/common/surface/composer/score/{gen.pk}/', reduced['edit_url'])
        full = _score_face('composer', gen, 'parts', faces['parts'][1], inp, out)['score']
        self.assertTrue(full['edit_url'].endswith('?field=parts_score'), 'opened on that score')
        played = _score_face('composer', gen, 'rendered_score', faces['rendered_score'][1], inp, out)['score']
        self.assertEqual('output', played['follows'], 'taken from the render : the output')
        self.assertEqual('', played['edit_url'], 'a score the page only reads has no editing')
        scripts = ' '.join(reduced['scripts'])
        for needed in ('abcjs-basic-min.js', 'wama-score.js', 'wama-score-player.js',
                       'wama-midi-player.js'):
            self.assertIn(needed, scripts)
        for loaded in ('wama-axis.js', 'wama-transport.js'):
            self.assertNotIn(loaded, scripts, 'the base page has it already')
        self.assertIn('banks', reduced['sound_banks'])
        self.assertEqual(gen.pk, reduced['pk'])
        # 2026-11-16 (Fabien : « on ne laisse pas deux fonctionnements parallèles ») : the face
        # MOUNTS the bricks of the editing page through the kernel — the kernel first (the bricks
        # register into it as they load), then each brick after what it requires.
        from wama.common.surfaces import BRICKS, SURFACE_SCRIPT
        names = [s.split('?')[0].rsplit('/', 1)[-1] for s in reduced['scripts']]
        kernel = SURFACE_SCRIPT.rsplit('/', 1)[-1]
        self.assertEqual(kernel, names[0])
        for key in ('score_view', 'media_transport'):
            brick = BRICKS[key].script.rsplit('/', 1)[-1]
            self.assertIn(brick, names)
            for needed in BRICKS[key].requires:
                needed = needed.rsplit('/', 1)[-1]
                if needed in names:
                    self.assertLess(names.index(needed), names.index(brick), f'{needed} before {brick}')
        # Its styles : those of the surface page (the transport declares none of its own) — the
        # very stylesheet and kernel the surface template loads.
        from django.conf import settings
        from wama.common.surfaces import SURFACE_STYLESHEET
        self.assertTrue(any(SURFACE_STYLESHEET.split('/')[-1] in s for s in reduced['styles']))
        template = os.path.join(settings.BASE_DIR, 'wama', 'common', 'templates', 'common', 'surface.html')
        with open(template, encoding='utf-8') as handle:
            text = handle.read()
        self.assertIn(f"static_v '{SURFACE_STYLESHEET}'", text)
        self.assertIn(f"static_v '{SURFACE_SCRIPT}'", text)
        self.assertEqual(out, _score_face('composer', gen, 'output', out, inp, out),
                         'a face that is no score is left as it is')

    def test_the_score_face_is_handed_what_the_page_reads_to_set_it(self):
        """2026-11-18 (Fabien : « la synchro en preview n'est pas du tout gérée — réutiliser TOUS
        les mécanismes de resynchro de la page ») : the face is handed what the PAGE reads to set
        its score — its data address (the attacks of the audio listened to), the audio role its
        score follows, that role's file and its VERSIONS (those of the page's transport), and the
        version each face of the preview is, recognised by the file it shows. A score the page
        only reads gets them too ; it just has no editing."""
        from wama.common.surfaces import INPUT_SOURCE
        from wama.common.utils.preview_utils import _score_face
        from wama.composer.models import ComposerGeneration
        cover = self._file('composer/input/cover.wav')
        song = self._file('composer/output/song.wav')
        abc = b'X:1\nM:4/4\nQ:1/4=60\nK:C\nC4|\n'
        gen = ComposerGeneration.objects.create(
            user=self.user, prompt='p', melody_reference=cover, audio_output=song,
            extracted_score=self._file('composer/output/reduced.abc', abc),
            rendered_score=self._file('composer/output/played.abc', abc))
        inp, out = self._face_of(cover), self._face_of(song)
        faces = self._faces('composer', gen, inp, out)
        # The input as a version of the medium read (`Surface.sources_of`, its own rule, tested with
        # it — here the composer's ports are not those of the base) : the cover.
        from unittest import mock
        with mock.patch('wama.common.utils.preview_utils.work_input_name', return_value=cover):
            reduced = _score_face('composer', gen, 'extract_score', faces['extract_score'][1], inp, out)['score']
            played = _score_face('composer', gen, 'rendered_score', faces['rendered_score'][1], inp, out)['score']
        page = reduced['page']
        self.assertEqual(f'/common/surface/composer/score/{gen.pk}/data/', page['data_url'])
        self.assertEqual('audio', page['role'])
        self.assertTrue(page['read'].endswith('song.wav'), 'the role reads the render')
        self.assertEqual({'input': INPUT_SOURCE, 'output': ''}, page['keys'])
        self.assertIn(INPUT_SOURCE, [v['key'] for v in page['sources']])
        self.assertEqual(page['data_url'], played['page']['data_url'])
        self.assertEqual({}, _score_face('composer', gen, 'extract_score',
                                         {**faces['extract_score'][1], 'field': ''}, inp, out)['score']['page'],
                         'no page showing it : nothing')

    def test_the_voice_of_the_avatarizer_is_a_face_between_the_avatar_and_the_video(self):
        from wama.avatarizer.models import AvatarJob
        avatar = self._file('avatarizer/input/face.png')
        video = self._file('avatarizer/output/talk.mp4')
        job = AvatarJob(user=self.user, mode='pipeline', avatar_upload=avatar, output_video=video,
                        audio_input=self._file('avatarizer/output/voice.wav'))
        faces = self._faces('avatarizer', job, self._face_of(avatar), self._face_of(video))
        self.assertEqual(['speak'], list(faces), 'the animation IS the Output : not repeated')
        self.assertEqual(('Voix', 'fa-volume-high'),
                         (faces['speak'][0]['label'], faces['speak'][0]['icon']))
        self.assertTrue(faces['speak'][1]['mime_type'].startswith('audio/'))

    def test_a_voice_that_is_the_input_is_not_one_step_more(self):
        from wama.avatarizer.models import AvatarJob
        voice = self._file('avatarizer/input/voice.wav')
        job = AvatarJob(user=self.user, mode='standalone', audio_input=voice)
        self.assertEqual({}, self._faces('avatarizer', job, self._face_of(voice)))

    def test_an_app_without_pipeline_keeps_input_and_output(self):
        self.assertEqual({}, self._faces('accounts', self.user))

    def test_a_reserved_side_is_never_a_face_and_a_broken_reader_breaks_no_other(self):
        from wama.common.services.process_pipeline import AppPipeline, ProcessSpec

        def broken(item):
            raise RuntimeError('boom')

        pipe = AppPipeline('demo_faces', (
            ProcessSpec('first', label='Premier', result=lambda item: 'un texte'),
            ProcessSpec('broken', depends_on=('first',), result=broken),
            ProcessSpec('output', depends_on=('broken',), result=lambda item: 'la sortie'),
            ProcessSpec('same', depends_on=('output',), result=lambda item: 'un texte'),
        ), label='Demo')
        with mock.patch('wama.common.services.process_pipeline.pipeline_of', return_value=pipe):
            faces = self._faces('demo_faces', self.user)
        self.assertEqual(['first'], list(faces), 'broken : nothing ; output : reserved ; same : '
                                                 'shows what « first » shows')
        self.assertEqual({'name': 'Premier', 'mime_type': 'text/plain', 'content': 'un texte'},
                         faces['first'][1])

    def test_the_furthest_step_done_is_the_latest_side_even_when_a_side_shows_it_already(self):
        """2026-12-24 (`ROUTE §10.6` 4.5 : « l'aperçu d'une card se rafraîchit à chaque fin
        d'étape ») : `?side=latest` is the furthest step of the pipeline that is DONE and up to date
        (`AppPipeline.up_to_date` — the rows decide, an old result still on the disk is not the one
        of the run in flight) and shows something : its face, or the side that already shows what
        it produced (`same_as` — a step that IS the Output). Nothing done, or no pipeline : ''."""
        from wama.common.services.process_pipeline import AppPipeline, ProcessSpec
        from wama.common.utils.preview_utils import RESERVED_SIDES, _latest_side

        pipe = AppPipeline('demo_faces', (
            ProcessSpec('first', label='Premier', result=lambda item: 'un texte'),
            ProcessSpec('main', depends_on=('first',), result=lambda item: 'la sortie'),
            ProcessSpec('again', depends_on=('main',), result=lambda item: 'un texte'),
            ProcessSpec('mute', depends_on=('again',), result=lambda item: ''),
        ), label='Demo')
        same_as = {}
        with mock.patch('wama.common.services.process_pipeline.pipeline_of', return_value=pipe):
            faces = self._faces('demo_faces', self.user, output_data={'content': 'la sortie'},
                                same_as=same_as)
            self.assertEqual(['first'], list(faces))
            self.assertEqual({'main': 'output', 'again': 'first'}, same_as)
            for done, expected in (((), ''), (('mute',), ''), (('first',), 'first'),
                                   (('first', 'main'), 'output'),
                                   (('first', 'main', 'again', 'mute'), 'first')):
                with mock.patch.object(AppPipeline, 'up_to_date', return_value=dict.fromkeys(done)):
                    self.assertEqual(expected, _latest_side(self.user, faces, same_as), done)
        self.assertEqual('', _latest_side(self.user, {}, {}), 'no pipeline : the caller serves the input')
        self.assertIn('latest', RESERVED_SIDES, 'never the key of a process face')

    def test_a_markdown_result_is_served_formatted_and_neutralized(self):
        # 2026-10-13 : the Describer's own modal formatted its summary, the common face showed
        # the raw `##`. The process DECLARES the form ; the text stays under `content` (Copy).
        from wama.common.services.process_pipeline import AppPipeline, ProcessSpec
        text = '## Synthèse\n\n- **un** point\n\n<script>alert(1)</script>'
        pipe = AppPipeline('demo_faces', (
            ProcessSpec('sum', label='Résumé', result=lambda item: text, result_format='markdown'),
            ProcessSpec('raw', depends_on=('sum',), result=lambda item: '## brut'),
        ), label='Demo')
        with mock.patch('wama.common.services.process_pipeline.pipeline_of', return_value=pipe):
            faces = self._faces('demo_faces', self.user)
        formatted, raw = faces['sum'][1], faces['raw'][1]
        self.assertEqual(('text/markdown', text), (formatted['mime_type'], formatted['content']))
        self.assertIn('<h2', formatted['html'])
        self.assertIn('<strong>un</strong>', formatted['html'])
        self.assertNotIn('<script>', formatted['html'], 'raw HTML is never rendered')
        self.assertNotIn('html', raw, 'a plain text result stays plain')

    def test_a_coherence_report_is_served_with_its_level_and_its_text(self):
        from wama.common.services.process_pipeline import AppPipeline, ProcessSpec
        from wama.common.utils.llm_utils import build_coherence_report
        reports = {key: build_coherence_report(score, 'n1\n\n n2 ', 'proposé', 'vérifié')
                   for key, score in (('high', 80), ('mid', 50), ('low', 49))}
        pipe = AppPipeline('demo_faces', tuple(
            ProcessSpec(key, label=key, result=(lambda item, r=report: r), result_format='coherence')
            for key, report in reports.items()), label='Demo')
        with mock.patch('wama.common.services.process_pipeline.pipeline_of', return_value=pipe):
            faces = self._faces('demo_faces', self.user)
        self.assertEqual(['success', 'warning', 'danger'],
                         [faces[k][1]['coherence']['level'] for k in ('high', 'mid', 'low')])
        high = faces['high'][1]
        self.assertEqual({'score': 80, 'level': 'success', 'notes': ['n1', 'n2'],
                          'suggestion': 'proposé', 'original': 'vérifié'}, high['coherence'])
        self.assertEqual('Score : 80/100\n\nRemarques :\n• n1\n• n2\n\nVersion proposée :\nproposé',
                         high['content'], 'the text Copy takes')
        self.assertIsNone(build_coherence_report(None, '', '', 'x'), 'nothing checked : no report')

    def test_speaker_turns_are_served_as_segments_with_their_text(self):
        from wama.common.services.process_pipeline import AppPipeline, ProcessSpec
        turns = [{'speaker': 'A', 'time_range': '0-1', 'text': 'Bonjour'},
                 {'speaker': 'B', 'time_range': '1-2', 'text': 'à tous'}]
        pipe = AppPipeline('demo_faces', (
            ProcessSpec('who', label='Locuteurs', result=lambda item: turns, result_format='segments'),
        ), label='Demo')
        with mock.patch('wama.common.services.process_pipeline.pipeline_of', return_value=pipe):
            face = self._faces('demo_faces', self.user)['who'][1]
        self.assertEqual(turns, face['segments'])
        self.assertEqual('[A]  0-1\n  Bonjour\n\n[B]  1-2\n  à tous', face['content'])

    def test_timed_words_in_a_data_file_are_served_as_dated_lines(self):
        """2026-11-18 (Fabien : « Paroles de l'entrée » disait « Preview not available ») : a step
        whose output is a DATA file (timed lyrics, JSON) declares the form of its face
        (`result_format='timed_words'`, `FILE_FORMATS`) — the words shown as dated lines, drawn
        like speaker turns. One declaration, for any step that has such a file."""
        import json
        from types import SimpleNamespace

        from wama.common.services.process_pipeline import AppPipeline, ProcessSpec, words_segments
        words = [{'word': 'Somewhere,', 'start': 0.0, 'end': 0.6}, {'word': 'the', 'start': 0.6, 'end': 0.8},
                 {'word': 'earth', 'start': 0.8, 'end': 1.2}, {'word': 'cracks.', 'start': 1.2, 'end': 1.9},
                 {'word': 'Sky', 'start': 4.0, 'end': 4.5}, {'word': 'falls', 'start': 7.0, 'end': 7.6}]
        rel = self._file('composer/output/lyrics.json', json.dumps({'words': words, 'language': 'en'}).encode())
        item = SimpleNamespace(pk=1, lyrics=SimpleNamespace(name=rel, path=os.path.join(self.root, rel)))
        pipe = AppPipeline('demo_faces', (
            ProcessSpec('sing', label="Paroles de l'entrée", outputs=('lyrics',), result_format='timed_words'),
        ), label='Demo')
        with mock.patch('wama.common.services.process_pipeline.pipeline_of', return_value=pipe):
            face = self._faces('demo_faces', item)['sing'][1]
        self.assertEqual(['Somewhere, the earth cracks.', 'Sky', 'falls'],
                         [s['text'] for s in face['segments']],
                         'a line ends at a full stop, or at a silence of more than 1.2 s')
        self.assertEqual('0:00.000 - 0:01.900', face['segments'][0]['time_range'],
                         'the common clock to the millisecond (2026-11-19)')
        self.assertIn('Somewhere, the earth cracks.', face['content'], 'the text Copy takes')
        self.assertEqual(14, len(words_segments([{'word': 'w', 'start': i, 'end': i + .5}
                                                 for i in range(20)])[0]['text'].split()),
                         'a line without pause stops at fourteen words')
        item.lyrics = SimpleNamespace(name='', path='')
        with mock.patch('wama.common.services.process_pipeline.pipeline_of', return_value=pipe):
            self.assertNotIn('sing', self._faces('demo_faces', item), 'no file : no face')

    def test_an_unknown_result_form_is_refused_at_declaration(self):
        from wama.common.services.process_pipeline import AppPipeline, ProcessSpec
        with self.assertRaises(ValueError):
            AppPipeline('demo_faces', (ProcessSpec('a', result_format='rst'),), label='Demo')


class TranscriberFacesTest(_MediaRootMixin, TestCase):
    """End to end : the endpoint the panel and the viewer read (`/common/preview/<app>/<pk>/`)."""

    def setUp(self):
        from wama.accounts.permissions import GROUP_PREFIX
        self._media_root()
        self.user = get_user_model().objects.create_user('pipeline_faces_listener', password='x')
        self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}recherche')[0])
        self.client.force_login(self.user)

    def _transcript(self, **kw):
        from wama.transcriber.models import Transcript
        return Transcript.objects.create(user=self.user, text='Bonjour à tous.', status='SUCCESS',
                                         audio=self._file('transcriber/input/a.wav'), **kw)

    def _preview(self, t, side=None):
        url = f'/common/preview/transcriber/{t.pk}/' + (f'?side={side}' if side else '')
        return self.client.get(url).json()

    def test_its_processes_are_faces_between_its_input_and_its_output(self):
        from wama.transcriber.models import TranscriptSegment
        t = self._transcript(summary='Un résumé.', coherence_score=90)
        TranscriptSegment.objects.create(transcript=t, speaker_id='SPEAKER_00', start_time=0,
                                         end_time=1, text='Bonjour à tous.')
        sides = self._preview(t)['sides']
        self.assertTrue(sides['has_input'] and sides['has_output'])
        self.assertEqual([('diarize', 'Locuteurs'), ('summarize', 'Résumé'),
                          ('coherence', 'Cohérence')],
                         [(f['key'], f['label']) for f in sides['faces']],
                         'the transcription IS the Output : it is not repeated as a face')
        summary = self._preview(t, 'summarize')
        self.assertEqual(('summarize', 'Un résumé.'), (summary['side'], summary['content']))
        self.assertIn('<p>Un résumé.</p>', summary['html'], 'the summary is declared markdown')
        self.assertEqual('Bonjour à tous.', self._preview(t, 'output')['content'])

    def test_its_summary_lists_and_its_coherence_report_reach_the_viewer(self):
        # What the transcriber's own modal showed : key points and actions as lists, the score
        # with its level, the proposal set against the transcription.
        t = self._transcript(summary='Un résumé.', key_points=['a'], action_items=['c'],
                             coherence_score=45, coherence_notes='n1',
                             coherence_suggestion='Bonjour à tous !')
        summary = self._preview(t, 'summarize')['html']
        self.assertIn('<li>a</li>', summary)
        self.assertIn('<li>c</li>', summary)
        report = self._preview(t, 'coherence')['coherence']
        self.assertEqual({'score': 45, 'level': 'danger', 'notes': ['n1'],
                          'suggestion': 'Bonjour à tous !', 'original': 'Bonjour à tous.'}, report)

    def test_its_speakers_evaluation_and_downloads_reach_the_viewer(self):
        """What the transcriber's own modal showed besides its texts (retired 2026-10-13, R126) :
        the speaker turns, the measure against a reference AFTER the Output, its downloads."""
        from django.urls import reverse
        from wama.transcriber.models import TranscriptSegment
        t = self._transcript(reference_result=self._file('transcriber/reference/ref.txt'))
        TranscriptSegment.objects.create(transcript=t, speaker_id='SPEAKER_00', start_time=0,
                                         end_time=1, text='Bonjour à tous.')
        sides = self._preview(t)['sides']
        self.assertEqual([{'key': 'evaluation', 'label': 'Évaluation', 'icon': 'fa-scale-balanced'}],
                         sides['after'])
        url = reverse('transcriber:download', args=[t.pk])
        self.assertEqual([f'{url}?format={f}' for f in ('txt', 'srt', 'vtt', 'pdf', 'docx')],
                         [d['url'] for d in sides['downloads']])
        self.assertEqual('SPEAKER_00', self._preview(t, 'diarize')['segments'][0]['speaker'])
        measure = self._preview(t, 'evaluation')
        self.assertEqual(('evaluation', True), (measure['side'], measure['evaluation']['pending']))
        self.assertIn('ref.txt', measure['content'])

    def test_the_latest_side_is_served_by_name_and_falls_back_on_the_input(self):
        """The endpoint : `?side=latest` answers the face it resolved and NAMES it (`side`) — the
        Output for a step that is the Output, the face of a later step, the Input while no step is
        done (content alone does not make a step done) ; a broken reading falls back on the Input."""
        from wama.common.services.process_pipeline import AppPipeline
        from wama.transcriber.models import TranscriptSegment
        t = self._transcript()
        TranscriptSegment.objects.create(transcript=t, speaker_id='SPEAKER_00', start_time=0,
                                         end_time=1, text='Bonjour à tous.')
        self.assertEqual('input', self._preview(t, 'latest')['side'], 'no row : no step done')
        for done, expected in ((('transcribe',), 'output'), (('transcribe', 'diarize'), 'diarize')):
            with mock.patch.object(AppPipeline, 'up_to_date', return_value=dict.fromkeys(done)):
                self.assertEqual(expected, self._preview(t, 'latest')['side'], done)
        with mock.patch.object(AppPipeline, 'up_to_date', side_effect=RuntimeError('boom')):
            self.assertEqual('input', self._preview(t, 'latest')['side'])

    def test_before_its_optional_processes_it_has_no_face(self):
        sides = self._preview(self._transcript())['sides']
        self.assertEqual([], sides['faces'])
        self.assertEqual([], sides['after'], 'no reference : nothing measured')
        self.assertEqual('input', sides['compare_base'])


class ViewerDrawsTheReportTest(SimpleTestCase):
    """The viewer's drawing of a report and its word count — pure functions of the brick, in V8."""

    def setUp(self):
        import importlib.util
        if importlib.util.find_spec('py_mini_racer') is None:
            self.skipTest('py_mini_racer absent de ce venv')
        from py_mini_racer import MiniRacer
        from .tests_cap_from_js import FAKE_DOM, JS
        self.v8 = MiniRacer()
        self.v8.eval(FAKE_DOM)
        self.v8.eval((JS / 'media-preview.js').read_text(encoding='utf-8'))

    def _html(self, report, compact=False):
        return self.v8.eval(f'window.WamaMediaPreview.coherenceHtml({json.dumps(report)}, '
                            f'{json.dumps(compact)})')

    def test_the_score_is_coloured_and_the_proposal_set_against_the_original(self):
        html = self._html({'score': 42, 'level': 'danger', 'notes': ['<b>n1</b>'],
                           'suggestion': 'proposé', 'original': 'vérifié'})
        self.assertIn('badge bg-danger fs-5', html)
        self.assertIn('42/100', html)
        self.assertIn('&lt;b&gt;n1&lt;/b&gt;', html, 'every text is escaped')
        self.assertIn('class="row mt-3"', html, 'side by side in the viewer')
        self.assertLess(html.index('vérifié'), html.index('proposé'))
        self.assertNotIn('row mt-3', self._html({'score': 42, 'level': 'danger',
                                                 'suggestion': 'p', 'original': 'o'}, True),
                         'one under the other in the panel')

    def test_without_a_proposal_there_are_no_columns_and_an_unknown_level_is_neutral(self):
        html = self._html({'score': 90, 'level': '" onmouseover="x', 'notes': []})
        self.assertIn('badge bg-secondary', html)
        self.assertNotIn('wama-coherence-original', html)
        self.assertNotIn('<ul', html)

    def test_each_speaker_keeps_its_colour_and_every_text_is_escaped(self):
        html = self.v8.eval('window.WamaMediaPreview.segmentsHtml(' + json.dumps([
            {'speaker': 'A', 'time_range': '0-1', 'text': '<i>x</i>'},
            {'speaker': 'B', 'time_range': '1-2', 'text': 'y'},
            {'speaker': 'A', 'time_range': '2-3', 'text': 'z'}]) + ', false)')
        colours = re.findall(r'background-color:(#[0-9a-f]{6})', html)
        self.assertEqual(3, len(colours))
        self.assertEqual(colours[0], colours[2], 'the same speaker, the same colour')
        self.assertNotEqual(colours[0], colours[1])
        self.assertIn('&lt;i&gt;x&lt;/i&gt;', html)

    def test_the_downloads_are_links_to_the_declared_formats(self):
        html = self.v8.eval('window.WamaMediaPreview.downloadsHtml(' + json.dumps([
            {'value': 'srt', 'label': 'SRT', 'icon': 'fas fa-closed-captioning',
             'url': '/t/download/3/?format=srt&"x'}]) + ')')
        self.assertIn('href="/t/download/3/?format=srt&amp;&quot;x" download', html)
        self.assertIn('> SRT</a>', html)

    def test_the_evaluation_comes_after_the_output(self):
        keys = self.v8.eval('window.WamaMediaPreview.faceButtons(' + json.dumps({'sides': {
            'has_input': True, 'has_output': True, 'faces': [{'key': 'diarize', 'label': 'L'}],
            'after': [{'key': 'evaluation', 'label': 'Évaluation'}]}}) + ').map(function (b) { return b.key; })')
        self.assertEqual(['input', 'diarize', 'output', 'evaluation'], list(keys))

    def test_a_text_face_counts_its_words(self):
        label = lambda text: self.v8.eval(f'window.WamaMediaPreview.wordsLabel({json.dumps(text)})')
        self.assertEqual(('3 mots', '1 mot', ''), (label(' un  deux\ntrois '), label('un'), label('  ')))
