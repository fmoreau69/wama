"""The VOICE of a composer generation — sung or instrumental (setting `vocals`, 2026-10-04).

Fabien's question: « can the user say singing / no singing in the prompt? Or is a switch
instrumental ↔ song better? » The prompt says it by its FORM (tagged lyrics); `auto` reads that
form, the setting decides when the form is not enough. Who sings is the model's declared
capability (`supports_vocals`), never a model name."""
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from wama.composer.utils import vocals

SONG = "Pop douce\n[Verse]\nSous la pluie je marche"


class TheVoiceIsReadFromTheSettingThenFromThePromptTest(SimpleTestCase):

    def test_auto_sings_only_tagged_lyrics(self):
        self.assertTrue(vocals.wants_vocals('auto', SONG))
        self.assertFalse(vocals.wants_vocals('auto', 'une chanson sur la mer'))

    def test_the_setting_wins_over_the_prompt(self):
        self.assertFalse(vocals.wants_vocals('instrumental', SONG))
        self.assertTrue(vocals.wants_vocals('song', 'une chanson sur la mer'))

    def test_an_unknown_value_reads_as_auto(self):
        self.assertEqual('auto', vocals.normalize('karaoke'))
        self.assertEqual('auto', vocals.normalize(None))


class ThePromptOfThisLaunchFollowsTheVoiceTest(SimpleTestCase):

    def _prepare(self, mode, text, *, singer=True, stored=''):
        said = []
        with mock.patch.object(vocals, 'sings', return_value=singer), \
                mock.patch('wama.composer.utils.model_choice.label_of', return_value='MusicGen'), \
                mock.patch('wama.common.utils.app_metadata.write_lyrics_for',
                           return_value='[Verse]\nla mer revient') as writer:
            out = vocals.prepare_prompt(mode, text, 'composer:x', stored_lyrics=stored,
                                        console=said.append)
        return out, said, writer

    def test_instrumental_drops_the_lyrics_and_says_so(self):
        out, said, _ = self._prepare('instrumental', SONG)
        self.assertEqual('Pop douce', out)
        self.assertIn('instrumental', said[0])

    def test_auto_without_lyrics_changes_nothing_and_writes_nothing(self):
        out, said, writer = self._prepare('auto', 'une chanson sur la mer')
        self.assertEqual('une chanson sur la mer', out)
        self.assertEqual([], said)
        writer.assert_not_called()

    def test_a_model_that_does_not_sing_gets_the_description_only(self):
        out, said, _ = self._prepare('auto', SONG, singer=False)
        self.assertEqual('Pop douce', out)
        self.assertIn('MusicGen ne chante pas', said[0])

    def test_a_singer_keeps_the_user_s_lyrics_and_nothing_is_written(self):
        out, _, writer = self._prepare('song', SONG)
        self.assertEqual(SONG, out)
        writer.assert_not_called()

    def test_song_without_lyrics_writes_nothing_here_any_more_and_says_so(self):
        """2026-11-08 (Fabien) : the lyrics are written by the STEP « Paroles écrites », before
        the composed score — no longer hidden inside the reading of the prompt. The message names
        the step by ITS label, read on the pipeline."""
        from wama.composer.function_specs import PIPELINE
        out, said, writer = self._prepare('song', 'une chanson sur la mer')
        self.assertEqual('une chanson sur la mer', out)
        writer.assert_not_called()
        self.assertIn(f"« {PIPELINE.spec('write_lyrics').label} »", said[0])
        self.assertIn('instrumental', said[0])

    def test_the_card_s_lyrics_are_sung_and_never_rewritten(self):
        out, _, writer = self._prepare('song', 'pop douce', stored='[Chorus]\nla la')
        self.assertEqual('pop douce\n\n[Chorus]\nla la', out)
        writer.assert_not_called()

    def test_under_auto_the_card_s_lyrics_ask_for_a_voice(self):
        out, _, _ = self._prepare('auto', 'pop douce', stored='la la')
        self.assertEqual('pop douce\n\n[Verse]\nla la', out, 'untagged lyrics become a verse')

    def test_lyrics_in_the_prompt_win_over_the_card_s_and_it_is_said(self):
        out, said, _ = self._prepare('song', SONG, stored='[Chorus]\nautre')
        self.assertEqual(SONG, out)
        self.assertIn('celles de la card sont ignorées', said[0])

    def test_instrumental_leaves_the_card_s_lyrics_unsung_but_kept(self):
        out, said, _ = self._prepare('instrumental', 'pop douce', stored='[Verse]\nla')
        self.assertEqual('pop douce', out)
        self.assertIn('instrumental', said[0])


class WrittenLyricsAreKeptOnTheCardTest(TestCase):
    """Fabien, 2026-10-04: « persiste les paroles écrites sur la card » ; 2026-11-08 : elles
    s'écrivent dans une ÉTAPE (`write_lyrics`), à la longueur du morceau, avant la partition."""

    def setUp(self):
        from wama.composer.models import ComposerGeneration
        user = get_user_model().objects.create_user('lyrics_kept', password='x')
        self.gen = ComposerGeneration.objects.create(user=user, prompt='la mer', vocals='song',
                                                     model='huggingface:org/Singer', duration=95)
        self.ctx = SimpleNamespace(app_id='composer', console=lambda *a, **k: None)

    def _write(self, written='[Verse]\nla mer revient'):
        from wama.composer import tasks
        with mock.patch.object(tasks, '_model_key', return_value='huggingface:org/Singer'), \
                mock.patch('wama.common.utils.app_metadata.lyrics_language', return_value='fr'), \
                mock.patch('wama.composer.utils.model_config.clamp_duration',
                           side_effect=lambda value, key: value), \
                mock.patch('wama.common.utils.app_metadata.lyrics_llm',
                           return_value=('gemma4:12b', 'ollama')) as self.drawn, \
                mock.patch('wama.common.utils.app_metadata.write_lyrics_for',
                           return_value=written) as writer:
            try:
                return tasks._write_lyrics(self.gen, self.ctx), writer
            except RuntimeError as error:
                return error, writer

    def test_the_step_writes_them_at_the_length_of_the_song_in_a_language_it_sings(self):
        out, writer = self._write()
        self.assertEqual({'lyrics': '[Verse]\nla mer revient'}, out['fields'],
                         'the skeleton writes them on the card, and in memory for the snapshot')
        self.assertEqual(('fr', 95), (writer.call_args.kwargs['language'],
                                      writer.call_args.kwargs['duration']))

    def test_the_step_writes_with_the_language_model_of_the_card_s_select(self):
        """`ROUTE §10.6` 5.5 B (2026-12-15) : the lyrics LLM is the card's `llm_model` select, drawn
        with the launch context — no longer the server's enrichment setting."""
        out, writer = self._write()
        self.assertEqual(('composer', self.gen, self.ctx),
                         (self.drawn.call_args.args[0], self.drawn.call_args.kwargs['item'],
                          self.drawn.call_args.kwargs['ctx']))
        self.assertEqual(('gemma4:12b', 'ollama'), (writer.call_args.kwargs['model'],
                                                    writer.call_args.kwargs['provider']))

    def test_lyrics_that_could_not_be_written_fail_the_step_and_say_why(self):
        out, _ = self._write(written='')
        self.assertIsInstance(out, RuntimeError)
        self.assertIn('instrumental', str(out))

    def test_lyrics_already_there_are_never_rewritten(self):
        self.gen.lyrics = '[Chorus]\nles miennes'
        out, writer = self._write()
        writer.assert_not_called()
        self.assertNotIn('fields', out)

    def test_the_reading_of_the_prompt_writes_nothing_any_more(self):
        from wama.composer import tasks
        with mock.patch.object(tasks, '_model_key', return_value='huggingface:org/Singer'), \
                mock.patch.object(vocals, 'sings', return_value=True), \
                mock.patch('wama.common.utils.app_metadata.write_lyrics_for') as writer, \
                mock.patch('wama.common.utils.app_metadata.process_prompt_for',
                           side_effect=lambda app, field, text, **kw: text):
            routed = tasks._routed_prompt(self.gen, self.ctx)
        self.assertEqual('la mer', routed)
        writer.assert_not_called()

    def test_the_step_takes_place_before_the_composed_score_for_a_song_without_lyrics(self):
        from wama.composer.function_specs import PIPELINE, _lyrics_to_write
        self.assertTrue(_lyrics_to_write(self.gen, 'any'))
        self.gen.vocals = 'auto'
        self.assertFalse(_lyrics_to_write(self.gen, 'any'), '« Chanson » only')
        self.assertIn('write_lyrics', PIPELINE.spec('plan').depends_on)
        self.assertIn('write_lyrics', PIPELINE.spec('render').depends_on)

    def test_a_card_lyric_change_makes_the_score_and_the_render_stale(self):
        from wama.composer.function_specs import PIPELINE
        for key in ('plan', 'render'):
            watched = PIPELINE.watched_of(PIPELINE.spec(key))   # dérivé des réglages (2026-10-05)
            self.assertIn('lyrics', watched)
            self.assertIn('vocals', watched)
            self.assertIn('prompt_processed', watched)


class WhoSingsIsDeclaredByTheCatalogueTest(TestCase):

    def setUp(self):
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='huggingface:org/Singer', name='Singer',
                               source='huggingface',
                               capabilities={'task': 'text-to-music', 'languages': ['zh', 'en'],
                                             'supports_vocals': True})
        AIModel.objects.create(model_key='composer:musicgen-small', name='MusicGen',
                               source='composer', capabilities={'task': 'text-to-music'})

    def test_only_the_models_with_the_capability_sing(self):
        self.assertTrue(vocals.sings('huggingface:org/Singer'))
        self.assertFalse(vocals.sings('composer:musicgen-small'))
        self.assertEqual(['huggingface:org/Singer'], vocals.singing_models('text-to-music'))

    def test_the_lyrics_language_is_one_the_model_sings(self):
        french = SimpleNamespace(profile=SimpleNamespace(preferred_language='fr'))
        self.assertEqual('en', vocals.lyrics_language('huggingface:org/Singer', french))
        chinese = SimpleNamespace(profile=SimpleNamespace(preferred_language='zh'))
        self.assertEqual('zh', vocals.lyrics_language('huggingface:org/Singer', chinese))

    def _drawn_spec(self, mode, prompt):
        from wama.composer.utils import auto_model
        gen = SimpleNamespace(model='auto:text-to-music', vocals=mode, prompt=prompt,
                              prompt_processed='', melody_reference=None, source_url='',
                              reference_score=None, user=None, quality_intent=None)
        with mock.patch.object(auto_model, 'resolve_model_choice', return_value='x') as draw:
            auto_model.resolve_auto_model(gen)
        return draw.call_args.kwargs['spec']

    def test_auto_draws_among_singers_when_the_voice_is_wanted(self):
        self.assertEqual(['huggingface:org/Singer'], self._drawn_spec('song', 'la mer')['candidates'])
        self.assertEqual(['huggingface:org/Singer'], self._drawn_spec('auto', SONG)['candidates'])

    def test_without_a_voice_the_draw_is_not_narrowed(self):
        self.assertNotIn('candidates', self._drawn_spec('auto', 'la mer'))
        self.assertNotIn('candidates', self._drawn_spec('instrumental', SONG))


class OnlyAskedLyricsAreWrittenTest(SimpleTestCase):

    def test_the_lyrics_skill_exists_and_is_the_composer_s(self):
        from wama.common.utils.prompt_skills import resolve_skill
        self.assertEqual('composer-lyrics', resolve_skill(app='composer', domain='lyrics',
                                                          kind=None)[0])

    def _write(self, llm_out, app='composer'):
        from wama.common.utils.app_metadata import write_lyrics_for
        with mock.patch('wama.common.utils.prompt_enrichment.enrich_generative',
                        return_value=llm_out):
            return write_lyrics_for(app, 'prompt', 'une chanson sur la mer', language='fr')

    def test_the_tagged_lyrics_are_kept_and_a_caption_dropped(self):
        self.assertEqual('[Verse]\nla mer revient', self._write('Titre\n[Verse]\nla mer revient'))

    def test_an_answer_without_a_tag_is_not_lyrics(self):
        self.assertEqual('', self._write('la mer revient sans balise'))

    def test_a_target_without_lyrics_never_gets_any(self):
        self.assertEqual('', self._write('[Verse]\nx', app='imager'))

    def test_the_model_the_app_s_select_draws_writes_them(self):
        """The button (no card, no process) draws the app's `llm_model` for the account ; an app
        without that select keeps the server's setting (`model=None`)."""
        from wama.common.utils.app_metadata import write_lyrics_for
        for app, drawn, expected in (('composer', ('qwen3.5:4b', 'ollama'), 'qwen3.5:4b'),
                                     ('composer', (None, None), None)):
            with self.subTest(drawn=drawn), \
                    mock.patch('wama.common.utils.app_metadata.lyrics_llm',
                               return_value=drawn) as draw, \
                    mock.patch('wama.common.utils.prompt_enrichment.enrich_generative',
                               return_value='[Verse]\nx') as llm:
                write_lyrics_for(app, 'prompt', 'une chanson', language='fr', llm='ollama:x')
            self.assertEqual(expected, llm.call_args.kwargs['model'])
            self.assertEqual('ollama:x', draw.call_args.kwargs['requested'], 'the panel select')
        # The glue drew nothing (`model=None`) : the server's setting, never a second draw outside
        # the launch (relecture du 2026-12-15).
        with mock.patch('wama.common.utils.app_metadata.lyrics_llm') as draw, \
                mock.patch('wama.common.utils.prompt_enrichment.enrich_generative',
                           return_value='[Verse]\nx') as llm:
            write_lyrics_for('composer', 'prompt', 'une chanson', language='fr', model=None)
        draw.assert_not_called()
        self.assertIsNone(llm.call_args.kwargs['model'])

    def test_the_panel_select_reaches_the_common_reading(self):
        """The value the button sends (`write_from['llm']`) is the select's, read by the common
        reading of a card's language model (`card_llm_choice(requested=)`) — never a second rule."""
        from wama.common.utils import app_metadata
        with mock.patch('wama.common.utils.llm_utils.card_llm',
                        return_value=('gemma4:12b', 'ollama')) as named:
            drawn = app_metadata.lyrics_llm('composer', requested='ollama:gemma4:12b')
        self.assertEqual(('gemma4:12b', 'ollama'), drawn)
        self.assertEqual('ollama:gemma4:12b', named.call_args.args[0])

    def test_the_length_of_the_song_is_said_to_the_llm(self):
        """2026-11-08, Fabien : « les paroles sont relatives à la structure et à la durée »."""
        from wama.common.utils.app_metadata import write_lyrics_for
        with mock.patch('wama.common.utils.prompt_enrichment.enrich_generative',
                        return_value='[Verse]\nx') as llm:
            write_lyrics_for('composer', 'prompt', 'une chanson sur la mer', language='fr',
                             duration=210)
        self.assertIn('3:30', llm.call_args.args[0])


class TheWriteButtonLivesOnTheFieldTest(TestCase):
    """« ✍️ Écrire les paroles » (2026-11-08) : déclaré sur le réglage (`Param.write_from`), rendu
    par `WamaParams`, servi par UNE route commune sur la fonction de l'étape (`write_lyrics_for`)."""

    def setUp(self):
        self.user = get_user_model().objects.create_user('lyrics_button', password='x')

    def _post(self, body, login=True):
        import json
        from django.test import Client
        from django.urls import reverse
        client = Client(HTTP_HOST='localhost')
        if login:
            client.force_login(self.user)
        return client.post(reverse('common:write_lyrics'), json.dumps(body),
                           content_type='application/json')

    def test_the_lyrics_setting_names_its_button_on_the_same_function(self):
        from wama.composer.params import PARAMS
        (lyrics,) = [p for p in PARAMS if p.name == 'lyrics']
        self.assertEqual({'app': 'composer', 'target': 'prompt', 'source': 'prompt',
                          'duration': 'duration', 'model': 'model', 'llm': 'llm_model'},
                         {k: v for k, v in lyrics.write_from.items() if k != 'label'})

    def test_the_route_writes_them_with_the_length_and_the_language(self):
        with mock.patch('wama.common.utils.app_metadata.write_lyrics_for',
                        return_value='[Verse]\nla mer revient') as writer, \
                mock.patch('wama.common.utils.app_metadata.lyrics_language', return_value='fr'):
            r = self._post({'app': 'composer', 'target': 'prompt', 'description': 'la mer',
                            'duration': '95', 'model': 'auto:text-to-music',
                            'llm': 'ollama:gemma4:12b'})
        self.assertEqual({'lyrics': '[Verse]\nla mer revient'}, r.json())
        self.assertEqual(('composer', 'prompt', 'la mer'), writer.call_args.args)
        self.assertEqual(('fr', 95.0, 'ollama:gemma4:12b'),
                         (writer.call_args.kwargs['language'], writer.call_args.kwargs['duration'],
                          writer.call_args.kwargs['llm']),
                         'the language model of the panel writes them (2026-12-15)')

    def test_nothing_written_is_said_and_a_visitor_is_refused(self):
        with mock.patch('wama.common.utils.app_metadata.write_lyrics_for', return_value=''):
            self.assertIn('error', self._post({'app': 'imager', 'description': 'x'}).json())
        # The door answers first since 2026-12-27 : no app opens without an account.
        self.assertEqual(403, self._post({'app': 'composer'}, login=False).status_code)


class TheSettingTravelsThroughTheRoutesTest(TestCase):

    def setUp(self):
        user = get_user_model().objects.create_user('voice_me', password='x')
        user.groups.add(*[Group.objects.get_or_create(name=n)[0]
                          for n in ('user', 'role:communication')])
        self.client.force_login(user)

    def test_creation_keeps_the_chosen_voice(self):
        from wama.composer.models import ComposerGeneration
        response = self.client.post(reverse('composer:generate'),
                                    {'prompt': 'la mer', 'model': 'composer:musicgen-small',
                                     'vocals': 'song'})
        self.assertEqual(200, response.status_code, response.content[:200])
        self.assertEqual('song', ComposerGeneration.objects.get(id=response.json()['id']).vocals)

    def test_the_item_settings_keep_it(self):
        from wama.composer.models import ComposerGeneration
        gen = ComposerGeneration.objects.create(user=get_user_model().objects.get(
            username='voice_me'), prompt='la mer', model='composer:musicgen-small')
        url = reverse('composer:update_settings', args=[gen.id])
        self.assertEqual(200, self.client.post(url, {'vocals': 'instrumental'}).status_code)
        gen.refresh_from_db()
        self.assertEqual('instrumental', gen.vocals)

    def test_a_creation_without_duration_takes_the_field_s_default_not_ten_seconds(self):
        # `3624a1f2` moved the default to 3:30 and left two fallbacks of 10 s in the view.
        from wama.composer.models import ComposerGeneration
        with mock.patch('wama.common.utils.user_settings.get_user_app_settings',
                        side_effect=lambda user, app, defaults: dict(defaults)):
            response = self.client.post(reverse('composer:generate'),
                                        {'prompt': 'la mer', 'model': 'composer:minimax-music3'})
        self.assertEqual(200, response.status_code, response.content[:200])
        self.assertEqual(210.0, ComposerGeneration.objects.get(id=response.json()['id']).duration)

    def test_the_lyrics_leave_the_description_and_become_the_file_of_their_port(self):
        """2026-12-01 (`INPUT_MODEL_MATCHING §6.13`, Q5) : the lyrics are SEPARATED from the
        description. Typed under it, they move to the card's lyrics ; given apart (the assistant's or
        the Studio's add tool, `work_text`), or as a file versed on their tab — kept as is, its text
        the cache. Each time they become the file of their port (`work_text`, the common table) ;
        a correction in ⚙ takes the file along, and so does a description corrected with tags."""
        from django.core.files.uploadedfile import SimpleUploadedFile
        from wama.common.utils.port_fields import port_files, typed_content_text
        from wama.composer.models import ComposerGeneration
        url = reverse('composer:generate')
        tagged = self.client.post(url, {'prompt': 'une ballade\n[Verse]\nla mer revient',
                                        'model': 'composer:musicgen-small'})
        self.assertEqual(200, tagged.status_code, tagged.content[:200])
        gen = ComposerGeneration.objects.get(id=tagged.json()['id'])
        self.assertEqual(('une ballade', '[Verse]\nla mer revient'), (gen.prompt, gen.lyrics))
        self.assertEqual('[Verse]\nla mer revient', typed_content_text(gen))
        apart = self.client.post(url, {'prompt': 'une ballade', 'work_text': 'le vent tourne',
                                       'model': 'composer:musicgen-small'})
        gen = ComposerGeneration.objects.get(id=apart.json()['id'])
        self.assertEqual(('une ballade', 'le vent tourne'), (gen.prompt, gen.lyrics))
        self.assertTrue(port_files(gen, 'work_text')[0].name.endswith('.txt'))
        versed = self.client.post(url, {'prompt': 'une ballade', 'model': 'composer:musicgen-small',
                                        'work_text': SimpleUploadedFile('mes_paroles.md', b'# Couplet\nla pluie')})
        self.assertEqual(200, versed.status_code, versed.content[:200])
        gen = ComposerGeneration.objects.get(id=versed.json()['id'])
        self.assertTrue(port_files(gen, 'work_text')[0].name.endswith('.md'), 'kept as given')
        self.assertIn('la pluie', gen.lyrics)
        # Lyrics in the description AND a file : one would be lost in silence — refused, said.
        double = self.client.post(url, {'prompt': 'une ballade\n[Verse]\nla mer',
                                        'model': 'composer:musicgen-small',
                                        'work_text': SimpleUploadedFile('p.txt', b'la pluie')})
        self.assertEqual(400, double.status_code)
        self.assertIn('Paroles en double', double.json()['error'])
        # Typed, pasted, corrected or versed, lyrics take ONE path (Fabien, 2026-12-02) : they
        # become the file of their port. ⚙ saved with the lyrics the versed .md already says : kept.
        settings_url = reverse('composer:update_settings', args=[gen.id])
        self.client.post(settings_url, {'lyrics': gen.lyrics.replace('\n', '\r\n')})
        gen.refresh_from_db()
        self.assertTrue(port_files(gen, 'work_text')[0].name.endswith('.md'), 'nothing was typed')
        # A description corrected with tags gives its lyrics to the card : typed, they replace the
        # .md (released, never dropped in silence).
        former = port_files(gen, 'work_text')[0].name
        self.client.post(settings_url, {'prompt': 'une ballade lente\n[Chorus]\nla pluie danse'})
        gen.refresh_from_db()
        self.assertEqual(('une ballade lente', '[Chorus]\nla pluie danse'), (gen.prompt, gen.lyrics))
        self.assertEqual('[Chorus]\nla pluie danse', typed_content_text(gen))
        from wama.common.models import ReleasedFile
        self.assertTrue(ReleasedFile.objects.filter(path=former).exists())
        # A correction in ⚙ : the lyrics that are SUNG and the file say the same.
        gen = ComposerGeneration.objects.get(id=apart.json()['id'])
        self.client.post(reverse('composer:update_settings', args=[gen.id]),
                         {'lyrics': 'le vent se lève'})
        gen.refresh_from_db()
        self.assertEqual('le vent se lève', gen.lyrics)
        self.assertEqual('le vent se lève', typed_content_text(gen))

    def test_the_card_s_lyrics_are_edited_and_can_be_erased(self):
        from wama.composer.models import ComposerGeneration
        gen = ComposerGeneration.objects.create(user=get_user_model().objects.get(
            username='voice_me'), prompt='la mer', model='composer:musicgen-small',
            lyrics='[Verse]\nla mer')
        url = reverse('composer:update_settings', args=[gen.id])
        self.client.post(url, {'lyrics': '[Verse]\nla mer revient'})
        gen.refresh_from_db()
        self.assertEqual('[Verse]\nla mer revient', gen.lyrics)
        self.client.post(url, {'vocals': 'song'})
        gen.refresh_from_db()
        self.assertEqual('[Verse]\nla mer revient', gen.lyrics, 'not posted: untouched')
        self.client.post(url, {'lyrics': ''})
        gen.refresh_from_db()
        self.assertEqual('', gen.lyrics)
