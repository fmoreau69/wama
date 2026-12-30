"""Le worker choisit le MOTEUR d'après la NATURE de l'avatar (2026-09-30).

Une photo s'anime par MuseTalk (inchangé) ; un avatar 3D riggé (.glb) se rend par TalkingHead,
résolu par son moteur. Le TTS et les moteurs sont simulés : c'est l'AIGUILLAGE qui est testé,
pas le rendu (joué à la main sur la 4090, `PROSPECTION_AVATARS_2026-09-30.md`).
"""
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase

from wama.avatarizer import workers
from wama.avatarizer.models import AvatarJob

User = get_user_model()


def _media(rel, data=b'x'):
    path = Path(settings.MEDIA_ROOT) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return rel


def _silent_wav(path):
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b'\x00\x00' * 1600)
    return str(path)


class FakeRender:
    """Tient lieu de moteur : écrit une « vidéo » là où on la lui demande, et note l'appel."""
    calls = []

    def process(self, *args, **kwargs):
        # CodeFormer est appelé en POSITIONNEL : process(vidéo, dossier de travail).
        FakeRender.calls.append(kwargs or {'args': args})
        folder = kwargs.get('output_dir') or (args[1] if len(args) > 1 else None)
        target = Path(kwargs.get('output_path') or Path(folder) / f'out{len(FakeRender.calls)}.mp4')
        target.write_bytes(b'mp4')
        return str(target)


class EngineFromAvatarNatureTest(TestCase):

    def setUp(self):
        FakeRender.calls = []
        self.user = User.objects.create_user('th_engine_user', password='x')
        wav_dir = Path(settings.MEDIA_ROOT) / 'tmp_tests'
        wav_dir.mkdir(parents=True, exist_ok=True)
        self.tts = patch.object(workers, '_call_tts_service',
                                side_effect=lambda job: _silent_wav(wav_dir / f'tts{job.id}.wav'))
        self.tts.start()
        self.addCleanup(self.tts.stop)
        # Le squelette commun ferme les connexions périmées en entrée (utile dans un worker
        # Celery) : dans un TestCase, cela fermerait la connexion de la transaction du test.
        keep_connection = patch('wama.common.utils.task_skeleton.close_old_connections')
        keep_connection.start()
        self.addCleanup(keep_connection.stop)
        # Un avatar 3D fait TOUJOURS transcrire sa voix (mots datés, 2026-11-02) : par défaut, une
        # transcription qui n'entend rien — un test qui veut des mots pose la sienne par-dessus.
        heard_nothing = patch('wama.common.utils.whisper_utils.transcribe_audio',
                              return_value=self._heard([]))
        heard_nothing.start()
        self.addCleanup(heard_nothing.stop)

    def _job(self, avatar_rel, text='Bonjour, voici une consigne.'):
        return AvatarJob.objects.create(
            user=self.user, mode='pipeline' if text else 'standalone', text_content=text,
            tts_model='synthesizer:kokoro', avatar_source='upload', avatar_upload=avatar_rel,
            use_enhancer=True)

    def _run(self, job):
        with patch.object(workers, 'backend_instance_for_key', return_value=FakeRender()) as by_key:
            workers.generate_avatar.apply(args=[job.id])
        job.refresh_from_db()
        return job, [c.args[0] for c in by_key.call_args_list]

    def _talking_glb(self, name='scientist.glb', complete=True):
        """Un GLB réduit à sa table des matières : squelette + visage ARKit (+ visèmes)."""
        from wama.common.utils.media_probe import ARKIT_BLENDSHAPES, OCULUS_VISEMES
        from wama.media_library.tests.tests_object3d import glb_from_json
        names = ARKIT_BLENDSHAPES + OCULUS_VISEMES if complete else ('jawOpen',)
        doc = {'asset': {'version': '2.0'}, 'skins': [{}] if complete else [],
               'meshes': [{'name': 'Head', 'extras': {'targetNames': list(names)}, 'primitives': []}]}
        return _media(f'avatarizer/{self.user.id}/input/{name}', glb_from_json(doc))

    def _register_talkinghead(self):
        """La ligne de catalogue, avec l'exigence d'attributs que la découverte déclare."""
        from wama.model_manager.models import AIModel
        AIModel.objects.update_or_create(model_key=workers.TALKINGHEAD_KEY, defaults=dict(
            name='TalkingHead', model_type='lipsync', source='avatarizer',
            is_available=True, is_downloaded=True,
            composition={'runtime': {'engine': 'talkinghead'}},
            capabilities={'task': 'lip-sync', 'inputs_required': ['work_object3d', 'work_audio'],
                          'inputs_optional': ['work_text'],     # le texte à dire (2026-11-29)
                          'input_attributes': {'work_object3d': {
                              'require': {'rigged': True, 'face_rig': 'arkit'},
                              'prefer': {'visemes': 'oculus'}}}}))

    def test_a_glb_avatar_is_rendered_by_talkinghead(self):
        self._register_talkinghead()
        job, keys = self._run(self._job(self._talking_glb()))
        self.assertEqual('SUCCESS', job.status, job.error_message)
        # Ni MuseTalk ni CodeFormer : sans objet sur un rendu 3D. Résolu par le CATALOGUE.
        self.assertEqual([workers.TALKINGHEAD_KEY], keys)
        call = FakeRender.calls[0]
        self.assertEqual('Bonjour, voici une consigne.', call['text'], 'le texte donne les lèvres')
        self.assertTrue(call['avatar_path'].endswith('scientist.glb'))
        self.assertIn('talkinghead', job.output_video.name)

    def test_the_3d_render_shows_its_current_frame_while_it_runs(self):
        """Aperçu « pendant » (2026-10-06) : publié PENDANT le rendu, retiré une fois fini."""
        from django.core.cache import cache
        from wama.common.utils import preview_utils
        self._register_talkinghead()
        key = None
        during = []

        class FramingRender(FakeRender):
            def process(self, *args, **kwargs):
                kwargs['on_frame'](b'\xff\xd8witness\xff\xd9', 25)
                during.append(cache.get(preview_utils._partial_variants_key('avatarizer', key)))
                return super().process(*args, **kwargs)

        job = self._job(self._talking_glb())
        key = job.id
        with patch.object(workers, 'backend_instance_for_key', return_value=FramingRender()):
            workers.generate_avatar.apply(args=[job.id])
        job.refresh_from_db()
        self.assertEqual('SUCCESS', job.status, job.error_message)
        self.assertEqual('Animation', (during[0] or {}).get('animation', {}).get('label'),
                         'the frame was not published during the render')
        self.assertIsNone(cache.get(preview_utils._partial_variants_key('avatarizer', job.id)),
                          'the partial must be withdrawn once the render is over')

    def test_a_failing_preview_never_fails_the_render(self):
        self._register_talkinghead()

        class FramingRender(FakeRender):
            def process(self, *args, **kwargs):
                kwargs['on_frame'](b'jpeg', 25)
                return super().process(*args, **kwargs)

        job = self._job(self._talking_glb())
        with patch.object(workers, 'backend_instance_for_key', return_value=FramingRender()), \
                patch('wama.common.utils.preview_utils.PartialFrames.publish',
                      side_effect=OSError('disk full')):
            workers.generate_avatar.apply(args=[job.id])
        job.refresh_from_db()
        self.assertEqual('SUCCESS', job.status, job.error_message)

    def test_a_mesh_without_rig_or_face_is_refused_with_its_reason(self):
        """Le bon RÔLE (objet 3D) mais pas les ATTRIBUTS : un maillage TripoSR ne parlera pas."""
        self._register_talkinghead()
        job, keys = self._run(self._job(self._talking_glb('mesh.glb', complete=False)))
        self.assertEqual('FAILURE', job.status)
        self.assertIn('rigged', job.error_message)
        self.assertIn('ARKit', job.error_message)
        self.assertEqual([], keys, 'refusé AVANT tout rendu')

    def test_a_photo_still_goes_to_musetalk(self):
        """Contre-épreuve : le chemin historique est inchangé (MuseTalk puis CodeFormer)."""
        job, keys = self._run(self._job(_media(f'avatarizer/{self.user.id}/input/face.png')))
        self.assertEqual('SUCCESS', job.status, job.error_message)
        self.assertEqual(['avatarizer:musetalk-v1.5', 'avatarizer:codeformer'], keys)

    def _audio_only_job(self):
        self._register_talkinghead()
        job = self._job(self._talking_glb(), text='')
        job.audio_input = _media(f'avatarizer/{self.user.id}/input/voice.wav',
                                 Path(_silent_wav(Path(settings.MEDIA_ROOT) / 'v.wav')).read_bytes())
        job.save()
        return job

    def _heard(self, words, language='en'):
        from wama.common.utils.whisper_utils import WhisperResult, WhisperSegment
        return WhisperResult(text=' '.join(w['word'] for w in words), language=language,
                             duration=1.0, segments=[WhisperSegment(0.0, 1.0, '', words)])

    def test_an_audio_without_text_is_transcribed_into_dated_words(self):
        """Le sens inverse du TTS : audio → Transcriber (brique commune) → mots DATÉS → lèvres."""
        words = [{'word': ' Hello', 'start': 0.1, 'end': 0.4}, {'word': ' world', 'start': 0.5, 'end': 0.9}]
        with patch('wama.common.utils.whisper_utils.transcribe_audio',
                   return_value=self._heard(words)) as heard, \
                patch('wama.common.utils.model_readiness.ensure_installed') as asked:
            job, keys = self._run(self._audio_only_job())
        self.assertEqual('SUCCESS', job.status, job.error_message)
        heard.assert_called_once()
        from wama.transcriber.backends.manager import DEFAULT_MODEL_KEY
        self.assertIn(DEFAULT_MODEL_KEY, [call.args[0] for call in asked.call_args_list],
                      'the model that listens is asked to the route')
        self.assertEqual([workers.TALKINGHEAD_KEY], keys)
        call = FakeRender.calls[0]
        self.assertEqual(words, call['words'], 'les mots datés vont au moteur tels quels')
        self.assertEqual('en', call['language'], 'la langue ENTENDUE choisit les visèmes')

    def test_a_text_takes_the_time_of_the_words_heard_in_its_voice(self):
        """Card #1532 (2026-11-02) : le texte seul était RÉPARTI sur la durée de l'audio, et les
        lèvres bougeaient pendant les silences. Le texte connu s'ANCRE sur les mots entendus dans
        la voix synthétisée (`word_anchoring.anchor_turns`) : ses mots, aux heures où ils sont dits."""
        self._register_talkinghead()
        heard = [{'word': ' Bonjour,', 'start': 0.2, 'end': 0.6}, {'word': ' voici', 'start': 2.1, 'end': 2.4},
                 {'word': ' une', 'start': 2.4, 'end': 2.5}, {'word': ' consigne.', 'start': 2.5, 'end': 3.0}]
        with patch('wama.common.utils.whisper_utils.transcribe_audio', return_value=self._heard(heard)):
            job, keys = self._run(self._job(self._talking_glb()))
        self.assertEqual('SUCCESS', job.status, job.error_message)
        call = FakeRender.calls[0]
        self.assertEqual('Bonjour, voici une consigne.', call['text'])
        self.assertEqual([('Bonjour,', 0.2, 0.6, 'exact'), ('voici', 2.1, 2.4, 'exact'),
                          ('une', 2.4, 2.5, 'exact'), ('consigne.', 2.5, 3.0, 'exact')],
                         [(w['word'].strip(), w['start'], w['end'], w['timing']) for w in call['words']],
                         'the words of the TEXT, at the times they are said — a silence stays still')

    def _heard_across_a_pause(self):
        return [{'word': ' Bonjour,', 'start': 0.2, 'end': 0.6}, {'word': ' voici', 'start': 0.6, 'end': 2.4},
                {'word': ' une', 'start': 2.4, 'end': 2.5}, {'word': ' consigne.', 'start': 2.5, 'end': 3.0}]

    def test_a_word_dated_across_a_pause_is_realigned_before_the_render(self):
        """Card #1532 (2026-11-03) : Whisper datait « faisant » à cheval sur une pause de la voix,
        et l'avatar articulait dans le silence. Le mot douté est réécouté par l'aligneur du
        catalogue (étage B, `acoustic_alignment`) ; le moteur reçoit l'heure recalée."""
        from wama.common.services import acoustic_alignment
        self._register_talkinghead()
        asked = []

        def doubt(turns, audio_path):
            turns[0]['words'][1]['timing'] = 'estimated'
            return 1

        def refine(turns, audio_path, language, ctx=None):
            asked.append((language, ctx is not None))
            turns[0]['words'][1].update(start=1.9, end=2.4, timing='aligned')
            return turns, {'aligned': 1, 'unsure': 1, 'windows': 1, 'failed': 0, 'too_long': 0}, \
                SimpleNamespace(name='aligneur')

        with patch('wama.common.utils.whisper_utils.transcribe_audio',
                   return_value=self._heard(self._heard_across_a_pause())), \
                patch.object(acoustic_alignment, 'doubt_words_over_silence', side_effect=doubt), \
                patch.object(acoustic_alignment, 'refine', side_effect=refine):
            job, keys = self._run(self._job(self._talking_glb()))
        self.assertEqual('SUCCESS', job.status, job.error_message)
        self.assertEqual([('fr', True)], asked, 'the job language, and the task context (route install)')
        self.assertEqual(('voici', 1.9, 2.4, 'aligned'),
                         next((w['word'].strip(), w['start'], w['end'], w['timing'])
                              for w in FakeRender.calls[0]['words'] if w['word'].strip() == 'voici'))

    def test_a_failing_aligner_keeps_the_times_heard_and_still_renders(self):
        """Contre-épreuve : l'étage B n'est jamais la perte de la vidéo — l'aligneur en échec, les
        mots gardent l'heure de la transcription."""
        from wama.common.services import acoustic_alignment
        self._register_talkinghead()
        with patch('wama.common.utils.whisper_utils.transcribe_audio',
                   return_value=self._heard(self._heard_across_a_pause())), \
                patch.object(acoustic_alignment, 'doubt_words_over_silence', return_value=1), \
                patch.object(acoustic_alignment, 'refine', side_effect=RuntimeError('no GPU')):
            job, keys = self._run(self._job(self._talking_glb()))
        self.assertEqual('SUCCESS', job.status, job.error_message)
        self.assertEqual((0.6, 2.4), next((w['start'], w['end']) for w in FakeRender.calls[0]['words']
                                          if w['word'].strip() == 'voici'))

    def test_a_voice_that_cannot_be_transcribed_still_renders_from_its_text(self):
        """La voix ne se transcrit pas : la vidéo se fait quand même, sur l'estimation du texte —
        on ne perd jamais l'avatar faute de mots datés."""
        self._register_talkinghead()
        with patch('wama.common.utils.whisper_utils.transcribe_audio', side_effect=RuntimeError('no ASR')):
            job, keys = self._run(self._job(self._talking_glb()))
        self.assertEqual('SUCCESS', job.status, job.error_message)
        call = FakeRender.calls[0]
        self.assertIsNone(call['words'])
        self.assertEqual('Bonjour, voici une consigne.', call['text'])

    def test_an_audio_with_no_speech_fails_with_a_reason(self):
        with patch('wama.common.utils.whisper_utils.transcribe_audio', return_value=self._heard([])):
            job, keys = self._run(self._audio_only_job())
        self.assertEqual('FAILURE', job.status)
        self.assertIn('aucune parole', job.error_message)
        self.assertEqual([], keys)


class EmptyDrawFallsBackTest(TestCase):
    """Un tirage que RIEN ne satisfait rend le repli (2026-09-30, brique `select_model_id`).

    Mesuré sur la vraie base : des entrées qu'aucun modèle n'accepte rendaient `musetalk-v1.0`
    — la liste vide de candidats valait « aucune restriction » pour `select_model`."""

    def test_no_matching_model_gives_the_fallback_not_any_model(self):
        from wama.model_manager.models import AIModel
        from wama.model_manager.services import model_selector as ms
        AIModel.objects.create(model_key='avatarizer:other', name='other', model_type='lipsync',
                               source='avatarizer', is_available=True, is_downloaded=True,
                               capabilities={'task': 'lip-sync', 'inputs_required': ['work_image']})
        with patch.object(ms, 'get_registry_models', return_value=([], [])):
            got = ms.select_model_id('avatarizer', requested='auto', fallback='REPLI', task='lip-sync',
                                     available_inputs=['work_audio'], consumes=['work_audio'])
        self.assertEqual('REPLI', got)


class TalkingHeadDeclarationTest(TestCase):
    """La découverte déclare le modèle : son moteur, son RÔLE d'entrée et les ATTRIBUTS exigés."""

    def test_the_catalog_row_carries_engine_role_and_attribute_requirements(self):
        from wama.model_manager.services.model_registry import ModelRegistry
        registry = object.__new__(ModelRegistry)       # hors singleton : aucun état partagé
        registry._models = {}
        registry._discover_avatarizer_models()
        info = registry._models.get('avatarizer:talkinghead')
        if info is None:
            self.skipTest('AI-models/models/lipsync absent : la découverte avatarizer ne tourne pas')
        caps = info.capabilities
        self.assertEqual('talkinghead', info.composition['runtime']['engine'])
        self.assertEqual(['work_object3d', 'work_audio'], caps['inputs_required'])
        self.assertEqual({'rigged': True, 'face_rig': 'arkit'},
                         caps['input_attributes']['work_object3d']['require'])
        from wama.common.utils.app_modes import INPUT_TYPES
        from wama.common.utils.model_capabilities import MODALITIES
        self.assertTrue(set(caps['inputs_required'] + caps['inputs_optional']) <= set(INPUT_TYPES))
        self.assertTrue(set(caps['modalities']) <= set(MODALITIES))


class AddTimeVerdictTest(TestCase):
    """Un GLB qui ne peut pas parler est refusé DÈS L'AJOUT à la file (2026-09-30), pas au
    lancement ; un avatar 3D se cite aussi par son NOM (lot, Studio, assistant)."""

    def setUp(self):
        from django.contrib.auth.models import Group
        from wama.accounts.permissions import DEFAULT_APP_ACCESS, GROUP_PREFIX
        self.user = User.objects.create_user('th_add_user', password='x')
        for role in (DEFAULT_APP_ACCESS.get('avatarizer') or {}).get('roles', []):
            self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
        self.client.force_login(self.user)
        EngineFromAvatarNatureTest._register_talkinghead(self)

    @staticmethod
    def _glb(complete):
        from wama.common.utils.media_probe import ARKIT_BLENDSHAPES, OCULUS_VISEMES
        from wama.media_library.tests.tests_object3d import glb_from_json
        names = ARKIT_BLENDSHAPES + OCULUS_VISEMES if complete else ('jawOpen',)
        return glb_from_json({'asset': {'version': '2.0'}, 'skins': [{}] if complete else [],
                              'meshes': [{'name': 'Head', 'extras': {'targetNames': list(names)},
                                          'primitives': []}]})

    def _create(self, glb_bytes):
        from django.core.files.uploadedfile import SimpleUploadedFile
        return self.client.post('/avatarizer/create/', {
            'text_content': 'Bonjour.', 'avatar_source': 'upload',
            'avatar_upload': SimpleUploadedFile('avatar.glb', glb_bytes, 'model/gltf-binary')})

    def test_a_mute_glb_is_refused_when_added_with_its_reason(self):
        response = self._create(self._glb(complete=False))
        self.assertEqual(400, response.status_code, response.content[:300])
        self.assertIn('rigged', response.json()['error'])
        self.assertFalse(AvatarJob.objects.filter(user=self.user).exists(), 'rien ne naît')

    def test_a_talking_glb_is_added(self):
        response = self._create(self._glb(complete=True))
        self.assertEqual(200, response.status_code, response.content[:300])
        job = AvatarJob.objects.get(pk=response.json()['id'])
        # Rangé sur le port de SA nature, dans la table commune des entrées (2026-11-25).
        from wama.common.utils.port_fields import port_files
        self.assertTrue(job.avatar_file.name.endswith('.glb'))
        self.assertEqual([], port_files(job, 'work_image'))
        self.assertTrue(port_files(job, 'work_object3d')[0].name.endswith('.glb'))

    def test_a_3d_avatar_is_designated_by_its_name(self):
        from wama.media_library.models import UserAsset
        from wama.avatarizer.system_assets import designate_named_avatar
        rel = _media(f'users/{self.user.id}/media_library/assets/scientist.glb', self._glb(True))
        UserAsset.objects.create(user=self.user, name='scientist', asset_type='object3d', file=rel)
        self.assertEqual(rel, designate_named_avatar('scientist', self.user).value)

    def test_only_talking_3d_objects_join_the_avatar_names(self):
        """Studio (liste par nom) : un objet 3D n'y entre que s'il PORTE un visage ARKit."""
        from wama.media_library.models import UserAsset
        from wama.media_library.services import visible_asset_names
        UserAsset.objects.create(user=self.user, name='talker', asset_type='object3d',
                                 file=_media(f'users/{self.user.id}/media_library/assets/t.glb'),
                                 attributes={'rigged': True, 'face_rig': 'arkit'})
        UserAsset.objects.create(user=self.user, name='mesh', asset_type='object3d',
                                 file=_media(f'users/{self.user.id}/media_library/assets/m.glb'),
                                 attributes={'rigged': False})
        self.assertEqual(['talker'], visible_asset_names(self.user, 'object3d',
                                                         attributes={'face_rig': 'arkit'}))
        self.assertEqual(['mesh', 'talker'], visible_asset_names(self.user, 'object3d'),
                         'sans filtre, la nature entière (comportement inchangé)')


class LibraryTabLabelTest(TestCase):
    """La tuile Médiathèque d'un port dit l'onglet par le LIBELLÉ de la nature, jamais sa clé
    (relevé au smoke du 2026-09-30 : « onglet : object3d »)."""

    def setUp(self):
        from wama.model_manager.models import AIModel
        for key, inputs in (('photo', ['work_image', 'work_audio']),
                            ('three_d', ['work_object3d', 'work_audio'])):
            AIModel.objects.create(
                model_key=f'avatarizer:{key}', name=key, model_type='lipsync', source='avatarizer',
                is_available=True, is_downloaded=True,
                capabilities={'task': 'lip-sync', 'inputs_required': inputs})

    def test_each_port_names_its_library_tab_like_the_library_does(self):
        from wama.common.templatetags.wama_actions import input_slots
        from wama.media_library.natures import ASSET_NATURES
        slots = {s['id']: s for s in input_slots('avatarizer')}
        for port, nature in (('work_image', 'avatar'), ('work_object3d', 'object3d')):
            with self.subTest(port=port):
                self.assertEqual(nature, slots[port]['library_prefer'])
                self.assertEqual(ASSET_NATURES[nature].label, slots[port]['library_prefer_label'])
        self.assertEqual('Objet 3D', slots['work_object3d']['library_prefer_label'])

    def test_a_port_without_a_declared_tab_has_no_label(self):
        """Contre-épreuve : pas d'onglet déclaré, pas de libellé inventé."""
        from wama.common.templatetags.wama_actions import input_slots
        slots = {s['id']: s for s in input_slots('avatarizer')}
        self.assertEqual('', slots['work_audio']['library_prefer_label'])
