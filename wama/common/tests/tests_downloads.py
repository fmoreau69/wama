"""Le TÉLÉCHARGEMENT — encodage du nom proposé, et RENDU du bouton ⬇.

Deux familles ici, réunies parce qu'elles gardent le même geste par ses deux bouts : ce que
l'utilisateur reçoit (le nom du fichier) et ce sur quoi il clique (le bouton et ses formats).

Contexte (2026-08-25, symptôme signalé par Fabien : « plusieurs fois des soucis d'affichage
des noms de fichiers à cause de l'encodage »). Onze vues écrivaient l'en-tête à la main :

    response['Content-Disposition'] = f'attachment; filename="{nom}"'

Un en-tête HTTP est transmis en latin-1. Django ne lève pas — il replie sur un encodage MIME
(`=?utf-8?b?…?=`) que les navigateurs n'interprètent PAS pour un nom de fichier : l'utilisateur
recevait un nom abîmé. La forme correcte est la RFC 5987 (`filename*=utf-8''…`), et Django la
produit lui-même via `content_disposition_header` — le dépôt savait d'ailleurs la LIRE
(`common/utils/video_utils.py:135`) sans savoir l'écrire.

⚠ Ces tests comptent d'autant plus que la brique de nommage PRÉSERVE désormais les accents
du nom d'origine (décision du 2026-08-25) : les noms non-ASCII sont passés de l'exception à
la norme, donc l'exposition à ce défaut a AUGMENTÉ.
"""
import re
from pathlib import Path

from django.conf import settings
from django.template import Context, Template
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils.http import content_disposition_header


def _rendu(arguments):
    """Rend `{% download_button … %}` et renvoie le HTML, espaces resserrés."""
    html = Template('{% load wama_actions %}{% download_button ' + arguments + ' %}').render(Context({}))
    return re.sub(r'\s+', ' ', html).strip()


class EncodageDuNomTelechargeTests(SimpleTestCase):

    def test_un_nom_accentue_part_en_RFC_5987(self):
        entete = content_disposition_header(True, "Réunion équipe_voice_xtts.wav")
        self.assertIn("filename*=utf-8''", entete)
        self.assertNotIn('Réunion', entete, "le nom brut ne doit pas voyager en latin-1")
        self.assertIn('R%C3%A9union', entete)

    def test_un_nom_ASCII_garde_la_forme_SIMPLE(self):
        """Compatibilité maximale : on ne complique pas ce qui n'en a pas besoin."""
        self.assertEqual(content_disposition_header(True, "rapport.pdf"),
                         'attachment; filename="rapport.pdf"')


class PasDeRecidiveTests(SimpleTestCase):
    """⚠ Garde-fou. Le défaut était RECOPIÉ dans 7 fichiers de vues : le corriger une fois ne
    protège de rien si le prochain copie l'idiome d'à côté. Ce test échoue à la RÉAPPARITION.
    """

    #: `f'attachment; filename="…"'` ou `inline` — l'en-tête composé à la main.
    IDIOME = re.compile(r"""f['"](attachment|inline); filename=""")

    def test_aucune_vue_n_ecrit_Content_Disposition_a_la_main(self):
        racine = Path(settings.BASE_DIR)
        coupables = []
        for chemin in list(racine.glob('wama/*/views.py')) + list(racine.glob('wama_lab/*/views.py')):
            for num, ligne in enumerate(chemin.read_text(encoding='utf-8').splitlines(), 1):
                if self.IDIOME.search(ligne):
                    coupables.append(f"{chemin.relative_to(racine)}:{num}")
        self.assertEqual(
            coupables, [],
            "en-tête Content-Disposition écrit à la main — utiliser "
            "`django.utils.http.content_disposition_header(as_attachment, nom)`, "
            "qui bascule seul en RFC 5987 sur un nom non-ASCII :\n  "
            + "\n  ".join(coupables))


class OneRenderingPerFormatTest(SimpleTestCase):
    """The ⬇ of ONE element of a late-binding app goes through the rendering the app REGISTERED —
    the one of its batch ZIP, the media library and the assistant (2026-10-28). The three
    `download` views recoded their formats next to it : the transcriber wrote its SRT four ways,
    and read it first from the folder of the account DOWNLOADING (empty for a shared transcript)."""

    MARKDOWN = '# Titre\n\n**Gras** et _italique_ — un nom_de_fichier et 2*3.\n\n| a | b |\n|---|---|\n'

    def _reading(self, text=MARKDOWN, raw=''):
        from types import SimpleNamespace
        return SimpleNamespace(result_text=text, raw_result=raw, pk=1, id=1)

    def test_the_download_of_an_element_is_its_registered_rendering(self):
        from wama.common.utils.export_formats import download_response, export_builder_for
        item = self._reading()
        for fmt in ('txt', 'md'):
            with self.subTest(fmt=fmt):
                response = download_response('reader', item, {'format': fmt}, 'stem')
                ext, data = export_builder_for('reader')(item, fmt)
                self.assertEqual(data, response.content)
                self.assertIn(f'stem.{ext}', response['Content-Disposition'])

    def test_a_txt_file_carries_no_markdown_and_an_md_file_keeps_it(self):
        from wama.common.utils.export_formats import export_builder_for
        render = export_builder_for('reader')
        txt = render(self._reading(), 'txt')[1].decode()
        md = render(self._reading(), 'md')[1].decode()
        self.assertEqual(self.MARKDOWN, md)
        for mark in ('# ', '**', '_italique_', '|'):
            self.assertNotIn(mark, txt)
        self.assertIn('nom_de_fichier', txt, 'an underscore INSIDE a word is text, not emphasis')
        self.assertIn('2*3', txt)

    def test_the_reader_preview_strips_markdown_by_the_same_rule(self):
        """The excerpt the reader API serves went through its own copy of the rule, which dropped
        every `_` and `*` (2026-10-29)."""
        from wama.common.utils.document_export import strip_markdown
        from wama.reader.views import _compact_preview
        preview = _compact_preview(self.MARKDOWN)
        self.assertEqual(' '.join(strip_markdown(self.MARKDOWN).split()), preview)
        self.assertIn('nom_de_fichier', preview)
        self.assertNotIn('\n', preview)
        self.assertEqual(12, len(_compact_preview(self.MARKDOWN, max_chars=12)))

    def test_a_text_wama_assembles_is_rendered_once_for_every_format(self):
        """2026-12-25 : a discussion taken away as a file and the document the assistant hands
        (`user_discussions`) are texts WAMA assembles itself — a title, header lines, sections. ONE
        rendering for the four formats, by the rule of every text export : the Markdown file keeps
        the marks, the three others drop them."""
        import io

        from docx import Document

        from wama.common.utils.document_export import TEXT_DOCUMENT_FORMATS, render_text_document
        from wama.common.utils.export_formats import VOCABULARY
        sections = [('Premier avis', '**Gras** et un nom_de_fichier.\n\nSecond paragraphe.'),
                    ('', 'Texte sans intertitre \x0b propre.'), ('Vide', '')]
        meta = [('Auteur', 'x'), ('Sans valeur', '')]
        md = render_text_document('Titre', sections, 'md', meta).decode()
        self.assertEqual('# Titre\n\n- **Auteur** : x\n\n## Premier avis\n\n**Gras** et un '
                         'nom_de_fichier.\n\nSecond paragraphe.\n\nTexte sans intertitre  propre.'
                         '\n\n## Vide\n', md)
        txt = render_text_document('Titre', sections, 'txt', meta).decode()
        self.assertTrue(txt.startswith('Titre\n=====\nAuteur : x\n\nPremier avis\n------------\n'))
        self.assertIn('Gras et un nom_de_fichier.', txt)
        self.assertNotIn('**', txt)
        self.assertTrue(render_text_document('Titre', sections, 'pdf', meta).startswith(b'%PDF'))
        word = Document(io.BytesIO(render_text_document('Titre', sections, 'docx', meta)))
        said = [p.text for p in word.paragraphs if p.text]
        self.assertEqual(['Titre', 'Premier avis', 'Gras et un nom_de_fichier.', 'Second paragraphe.',
                          'Texte sans intertitre  propre.', 'Vide'], said)
        self.assertEqual('x', word.tables[0].rows[0].cells[1].text)
        for fmt in TEXT_DOCUMENT_FORMATS:
            self.assertIn(fmt, VOCABULARY, 'a format the download button cannot name')
        with self.assertRaises(ValueError):
            render_text_document('Titre', sections, 'exe')
        # A long title, an empty one, a heading longer than a PDF line : a file all the same.
        self.assertTrue(render_text_document('', [('h' * 300, 'é — œ « » ' * 400)], 'pdf').startswith(b'%PDF'))

    def test_an_unknown_format_falls_back_on_the_first_declared_and_nothing_is_none(self):
        from wama.common.utils.export_formats import download_response
        response = download_response('reader', self._reading(), {'format': 'exe'}, 'stem')
        self.assertIn('stem.txt', response['Content-Disposition'])
        self.assertIsNone(download_response('reader', self._reading(text=''), {'format': 'txt'},
                                            'stem'), 'no result : no file, the view says it')

    def test_no_late_binding_view_reads_the_format_by_hand_again(self):
        """Guard at the RE-APPEARANCE : the requested format is read by `requested_format`."""
        from wama.common.utils.export_formats import is_late_binding
        idiom = re.compile(r"""GET\.get\(\s*['"](format|fmt)['"]""")
        racine = Path(settings.BASE_DIR)
        offenders = []
        for path in racine.glob('wama/*/views.py'):
            # Les jumelles de bac à sable (`<app>_NN`) sont la sortie du GÉNÉRATEUR, mesurée à part
            # (`sandbox_apps` de la grille) : elles suivront à leur régénération.
            if re.search(r'_\d+$', path.parent.name) or not is_late_binding(path.parent.name):
                continue
            for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
                if idiom.search(line):
                    offenders.append(f'{path.relative_to(racine)}:{number}')
        self.assertEqual([], offenders)


class BoutonTelechargerTests(SimpleTestCase):
    """Les quatre formes du ⬇ commun — dont `split=False`, ajoutée le 2026-08-30 pour la BARRE
    de file. Ce qui est réellement vérifié ici n'est pas l'esthétique : c'est que les formats
    offerts viennent de la DÉCLARATION (`export_formats` du catalogue) et non d'une liste
    recopiée. Le transcriber en avait une, en JS, avec ses quatre formats en dur.
    """

    def test_sans_split_le_menu_est_seul_et_la_rangee_ne_s_elargit_pas(self):
        html = _rendu("'transcriber' '/dl/' True html_id='dl-tout' label='Télécharger tout' split=False")
        self.assertIn('id="dl-tout"', html)
        self.assertIn('Télécharger tout', html)
        self.assertIn('dropdown-toggle', html)
        self.assertNotIn('dropdown-toggle-split', html,
                         "la barre de file rend UN bouton ▾, pas un split button")

    def test_les_formats_offerts_viennent_du_CATALOGUE_pas_d_une_liste_recopiee(self):
        html = _rendu("'transcriber' '/dl/' True split=False")
        for fmt in ('txt', 'srt', 'vtt', 'pdf', 'docx'):
            self.assertIn(f'/dl/?format={fmt}', html)
        self.assertNotIn('format=json', html,
                         "`json` est un `output_types`, pas un `export_formats` — les deux diffèrent")

    def test_le_menu_existe_MEME_desactive_sinon_le_JS_ne_peut_plus_l_activer(self):
        """⚠ Trois apps basculent `disabled` au runtime : la branche doit se rendre quand même."""
        html = _rendu("'transcriber' '/dl/' False html_id='dl-tout' split=False")
        self.assertIn('disabled', html)
        self.assertIn('/dl/?format=txt', html)

    def test_une_card_garde_son_split_button_le_defaut_n_a_pas_bouge(self):
        html = _rendu("'transcriber' '/dl/' True")
        self.assertIn('dropdown-toggle-split', html)
        self.assertIn('href="/dl/?format=txt"', html, "le lien principal = premier format déclaré")
        self.assertNotIn('id=', html, "sans `html_id`, aucun id parasite n'apparaît")

    def test_une_app_sans_formats_declares_rend_un_LIEN_simple(self):
        html = _rendu("'anonymizer' '/dl/' True")
        self.assertIn('href="/dl/"', html)
        self.assertNotIn('dropdown', html)


class WhatAnItemCannotRenderIsDeclaredTest(SimpleTestCase):
    """The reader offers `json` only for an item that carries the engine's raw result. The rule
    lived in its card template alone (2026-10-13) ; the common viewer, which offers the same
    downloads, would have ignored it. It is DECLARED by the app now, and read by both."""

    def _item(self, raw):
        from types import SimpleNamespace
        return SimpleNamespace(raw_result=raw)

    def test_the_card_button_reads_the_declaration(self):
        html = Template("{% load wama_actions %}{% download_button 'reader' '/dl/' True item=it %}") \
            .render(Context({'it': self._item(None)}))
        self.assertIn('/dl/?format=pdf', html)
        self.assertNotIn('format=json', html)
        html = Template("{% load wama_actions %}{% download_button 'reader' '/dl/' True item=it %}") \
            .render(Context({'it': self._item({'pages': []})}))
        self.assertIn('format=json', html)

    def test_an_app_without_declaration_offers_every_declared_format(self):
        from wama.common.utils.export_formats import available_formats
        self.assertIsNone(available_formats('transcriber', self._item(None)))
        self.assertEqual(['txt', 'md', 'pdf', 'docx'], available_formats('reader', self._item(None)))

    def test_no_card_writes_the_rule_by_hand_any_more(self):
        card = Path(settings.BASE_DIR, 'wama', 'reader', 'templates', 'reader', '_item_card.html')
        self.assertNotIn("'txt,md,pdf,docx'", card.read_text(encoding='utf-8'))


class TheCardOffersTheOutputsOfItsStepsTest(TestCase):
    """2026-11-19 (Fabien : « avec tous les médias que porte la card, comment on gère le bouton de
    téléchargement ? Actuellement, le seul téléchargement possible est le rendu d'un cover ») : the
    ⬇ of a card also offers the FILES its steps wrote (`ProcessSpec.outputs`, `export_formats.
    step_outputs`), for every app with a pipeline — read from the card's element in the context,
    nothing written in its template. A data file (an index) is not offered ; the common download
    view serves a step output, and nothing the address would name otherwise."""

    def setUp(self):
        import shutil
        import tempfile
        from django.contrib.auth import get_user_model
        from django.test import override_settings
        self.media = tempfile.mkdtemp()
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, self.media, True)
        self.user = get_user_model().objects.create_user('downloads_steps', password='x')
        # The portal of the apps lets in a role that opens the composer (a test of a view goes
        # THROUGH the gate, never around it).
        from django.contrib.auth.models import Group
        from wama.accounts.permissions import DEFAULT_APP_ACCESS, GROUP_PREFIX
        for role in (DEFAULT_APP_ACCESS.get('composer') or {}).get('roles', []):
            self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])

    def _card(self):
        from wama.composer.models import ComposerGeneration
        for rel, data in (('users/x/composer/output/remix_1.wav', b'RIFF'),
                          ('users/x/composer/output/stems_1.json', b'{}')):
            path = Path(self.media) / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        return ComposerGeneration.objects.create(
            user=self.user, prompt='p', remix_audio='users/x/composer/output/remix_1.wav',
            stems_index='users/x/composer/output/stems_1.json')

    def test_the_menu_offers_the_remix_and_the_view_serves_it(self):
        from django.urls import reverse
        gen = self._card()
        url = reverse('composer:download', args=[gen.pk])
        html = Template("{% load wama_actions %}{% download_button 'composer' u False %}").render(
            Context({'u': url, 'elem': gen}))
        self.assertIn(f'{url}?output=remix_audio', html, 'the step output, read from the context')
        self.assertIn('Refusion des pistes', html, 'named by its step')
        self.assertNotIn('output=stems_index', html, 'a data file is not offered')
        self.assertNotIn('disabled', html.split('dropdown-menu')[0], 'something to download')
        self.client.force_login(self.user)
        served = self.client.get(url, {'output': 'remix_audio'})
        self.assertEqual(200, served.status_code)
        self.assertEqual(b'RIFF', b''.join(served.streaming_content))
        for field in ('stems_index', 'prompt', 'user'):
            with self.subTest(field=field):
                self.assertEqual(404, self.client.get(url, {'output': field}).status_code)

    def test_a_step_alone_is_the_result_of_the_card_not_one_more_file(self):
        """2026-12-26 : the first pipeline of ONE process offered the same file twice, « Résultat »
        then « Sorties des étapes ». With a second process, the steps are told apart again."""
        from types import SimpleNamespace
        from unittest import mock
        from wama.common.utils import export_formats
        card = self._card()
        steps = [SimpleNamespace(key=k, label=k, outputs=('remix_audio',), result_format='')
                 for k in ('one', 'two')]
        for field, count, expected in (('remix_audio', 1, []), ('', 1, ['remix_audio']),
                                       ('remix_audio', 2, ['remix_audio'] * 2)):
            pipeline = SimpleNamespace(ordered=lambda n=count: steps[:n])
            with self.subTest(result=field, steps=count), \
                    mock.patch('wama.common.services.process_pipeline.pipeline_of', return_value=pipeline), \
                    mock.patch.object(export_formats, '_result_field', return_value=field):
                self.assertEqual(expected, [f['field'] for f in export_formats.step_outputs(card)])

    def test_a_json_output_shown_as_text_is_a_content_the_others_stay_internal(self):
        """2026-12-02 (Fabien : « la partition et les paroles d'une nouvelle chanson rendue ») — the
        extension alone left the timed lyrics out with the indexes. What tells them apart is a
        DECLARATION : a surface of the app shows the file as text (`surfaces.text_fields`). For
        every app with a pipeline, every output of its steps, no app named."""
        from wama.common.services.process_pipeline import pipeline_of
        from wama.common.surfaces import text_fields
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.common.utils.export_formats import step_outputs
        shown = internal = 0
        for surface in DetailRegistry.registered_apps():
            model = (DetailRegistry.get(surface) or {}).get('model')
            try:
                pipeline = pipeline_of(model()) if model is not None else None
            except Exception:
                pipeline = None
            if pipeline is None:
                continue
            fields = list(dict.fromkeys(f for spec in pipeline.ordered() for f in spec.outputs))
            texts = text_fields(model._meta.app_label)
            card = model()
            for field in fields:
                rel = f'users/x/{surface}/output/{field}.json'
                (Path(self.media) / rel).parent.mkdir(parents=True, exist_ok=True)
                (Path(self.media) / rel).write_bytes(b'{}')
                setattr(card, field, rel)
            offered = {found['field'] for found in step_outputs(card)}
            for field in fields:
                with self.subTest(surface=surface, field=field):
                    self.assertEqual(field in texts, field in offered)
                    shown += field in texts
                    internal += field not in texts
        self.assertGreater(shown, 0, 'a step writes a JSON its page shows as text (timed lyrics)')
        self.assertGreater(internal, 0, 'a step writes a JSON no page shows as text (an index)')


class AScoreIsTakenAwayInReadableFormatsTest(TheCardOffersTheOutputsOfItsStepsTest):
    """2026-12-02, Fabien : « ok avec ta proposition » (MIDI, MusicXML) « mais il faut aussi pouvoir
    télécharger le pdf lisible ». A step output that IS a score — its extension says it
    (`SCORE_EXTENSIONS`), no app named — is offered in the formats a person can take away, by the ⬇
    of its card and by the one of its lot."""

    #: With chord symbols: abcjs plays an accompaniment from them, which is not in the score.
    ABC = 'X:1\nL:1/8\nM:4/4\nK:C\n"C"CDEF GABc|"G7"[CEG]8|\n% wama-sync: 0.0 2.0\n'

    def _card(self):
        gen = super()._card()
        name = 'users/x/composer/output/partition_1.abc'
        (Path(self.media) / name).write_text(self.ABC, encoding='utf-8')
        gen.extracted_score = name
        gen.save(update_fields=['extracted_score'])
        self.url = '/composer/x/'
        return gen

    def test_the_menu_gives_the_pdf_first_and_the_other_formats_on_its_line(self):
        from django.urls import reverse
        from wama.common.utils.score_export import SCORE_FORMATS
        gen = self._card()
        url = reverse('composer:download', args=[gen.pk])
        html = Template("{% load wama_actions %}{% download_button 'composer' u False %}").render(
            Context({'u': url, 'elem': gen})).replace('&amp;', '&')
        links = re.findall(r'href="([^"]*output=extracted_score[^"]*)"', html)
        self.assertEqual(f'{url}?output=extracted_score&format=pdf', links[0], 'the click reads')
        self.assertEqual([f'{url}?output=extracted_score&format={fmt}' for fmt in SCORE_FORMATS], links[1:])
        self.assertNotIn('output=remix_audio&format=', html, 'an audio keeps its one form')

    def test_every_format_is_served_by_the_card_and_holds_the_same_notes(self):
        import io
        import mido
        import xml.etree.ElementTree as ET
        from unittest import mock
        from django.urls import reverse
        gen = self._card()
        url = reverse('composer:download', args=[gen.pk])
        self.client.force_login(self.user)

        def get(fmt):
            answer = self.client.get(url, {'output': 'extracted_score', 'format': fmt})
            self.assertEqual(200, answer.status_code, fmt)
            self.assertIn(f'partition_1.{fmt}', answer['Content-Disposition'])
            return b''.join(answer.streaming_content) if answer.streaming else answer.content
        notes = [n for n in ET.fromstring(get('musicxml')).iter('note') if n.find('pitch') is not None]
        self.assertEqual(11, len(notes))
        played = [m for track in mido.MidiFile(file=io.BytesIO(get('mid'))).tracks for m in track
                  if m.type == 'note_on' and m.velocity]
        self.assertEqual(11, len(played))
        self.assertEqual(self.ABC, get('abc').decode())
        with mock.patch('wama.common.utils.score_export.abc_to_pdf', return_value=b'%PDF') as engraved:
            self.assertEqual(b'%PDF', get('pdf'))
        self.assertIn('CDEF', engraved.call_args.args[0])
        self.assertEqual(422, self.client.get(url, {'output': 'remix_audio', 'format': 'pdf'}).status_code)
        self.assertEqual(422, self.client.get(url, {'output': 'extracted_score', 'format': 'exe'}).status_code)

    def test_the_archive_of_a_lot_takes_the_format_and_never_loses_an_element(self):
        from types import SimpleNamespace
        from wama.common.utils.batch_views import ResultArchive
        from wama.common.utils.export_formats import lot_content_entries
        from wama.composer.models import ComposerGeneration
        gen = self._card()
        row = next(e for e in lot_content_entries('/lot/7/dl/', [gen]) if e['value'] == 'output:extracted_score')
        self.assertEqual('/lot/7/dl/?output=extracted_score&format=pdf', row['url'])
        request = SimpleNamespace(user=self.user, GET={'format': 'musicxml'})
        for text, expected in ((self.ABC, 'partition_1.musicxml'), ('', 'partition_1.abc')):
            (Path(self.media) / gen.extracted_score.name).write_text(text, encoding='utf-8')
            archive = ResultArchive()
            archive.add_contents(ComposerGeneration, [gen], request, 'output:extracted_score')
            with self.subTest(expected=expected):
                self.assertEqual([expected], [name for name, _d in archive.entries])

    def test_two_scores_of_one_step_are_told_apart_and_a_big_lot_gives_no_pdf(self):
        """The Reader's step writes an ABC and a MusicXML: two lines « Partition » said nothing. A PDF
        takes 2 to 3 s: a hundred of them do not fit in one request."""
        from unittest import mock
        from wama.common.utils import export_formats
        founds = [{'field': f, 'label': 'Partition', 'name': n, 'path': Path(n)}
                  for f, n in (('a', 's.abc'), ('b', 's.musicxml'))]
        with mock.patch.object(export_formats, 'step_outputs', lambda item, on_disk=True: founds), \
                mock.patch.object(export_formats, 'offers_inputs', lambda item: False):
            self.assertEqual(['Partition (abc)', 'Partition (musicxml)'],
                             [e['label'] for e in export_formats.step_output_entries(object(), '/x/')])
            for count, first in ((export_formats.LOT_PDF_LIMIT, 'pdf'),
                                 (export_formats.LOT_PDF_LIMIT + 1, 'musicxml')):
                scores = export_formats.lot_content_entries('/x/', [object()] * count)[1:]
                self.assertEqual(['Partition (abc)', 'Partition (musicxml)'], [e['label'] for e in scores])
                self.assertEqual({first}, {e['variants'][0]['value'] for e in scores})

    def test_the_assistant_gives_the_same_links(self):
        from wama import tool_api
        gen = self._card()
        out = tool_api.get_item_result(self.user, 'composer', gen.pk)
        score = next(d for d in out['downloads'] if 'output=extracted_score' in d['url'])
        self.assertEqual(['pdf', 'musicxml', 'mid', 'abc'], list(score['formats']))


class TimedLyricsAreTakenAwayAsSubtitlesTest(TheCardOffersTheOutputsOfItsStepsTest):
    """2026-12-04 (Fabien : « exporter les paroles en srt pour sous-titrer un clip musical ») — a step
    that writes DATED WORDS (`ProcessSpec.result_format='timed_words'`, the declaration its face already
    reads) is taken away as subtitles, with the words the user corrected."""

    WORDS = [{'word': w, 'start': i, 'end': i + .8} for i, w in enumerate(
        'one morning the see came back. one morning the see came back.'.split())]
    TEXT = '[Chorus]\nOne morning\nthe sea came back.'

    def _card(self, text=TEXT):
        import json
        gen = super()._card()
        name = 'users/x/composer/output/lyrics_1.json'
        (Path(self.media) / name).write_text(json.dumps({'words': self.WORDS}), encoding='utf-8')
        gen.input_lyrics_timed, gen.lyrics = name, text
        gen.save(update_fields=['input_lyrics_timed', 'lyrics'])
        return gen

    def test_every_step_of_dated_words_is_offered_as_subtitles_by_the_card_and_the_lot(self):
        """Every app, every step that says so, no app named."""
        from wama.common.services.process_pipeline import pipeline_of
        from wama.common.utils import export_formats
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.common.utils.subtitles import TIMED_WORDS_FORMATS
        told = 0
        for surface in DetailRegistry.registered_apps():
            model = (DetailRegistry.get(surface) or {}).get('model')
            try:
                pipeline = pipeline_of(model()) if model is not None else None
            except Exception:
                pipeline = None
            for spec in (pipeline.ordered() if pipeline is not None else ()):
                if spec.result_format != 'timed_words':
                    continue
                for field in spec.outputs:
                    card = model()
                    rel = f'users/x/{surface}/output/{field}.json'
                    (Path(self.media) / rel).parent.mkdir(parents=True, exist_ok=True)
                    (Path(self.media) / rel).write_bytes(b'{}')
                    setattr(card, field, rel)
                    for entries in (export_formats.step_output_entries(card, '/x/'),
                                    export_formats.lot_content_entries('/x/', [card])):
                        entry = next(e for e in entries if e['value'] == f'output:{field}')
                        with self.subTest(surface=surface, field=field):
                            self.assertEqual(list(TIMED_WORDS_FORMATS), [v['value'] for v in entry['variants']])
                            self.assertEqual(entry['variants'][0]['url'], entry['url'])
                            told += 1
        self.assertGreater(told, 0)

    def test_the_card_serves_the_corrected_words_at_the_heard_times_and_the_file_as_it_is(self):
        gen = self._card()
        url = reverse('composer:download', args=[gen.pk])
        self.client.force_login(self.user)

        def get(**query):
            answer = self.client.get(url, {'output': 'input_lyrics_timed', **query})
            self.assertEqual(200, answer.status_code, query)
            return answer, (b''.join(answer.streaming_content) if answer.streaming else answer.content).decode()
        answer, srt = get(format='srt')
        self.assertIn('lyrics_1.srt', answer['Content-Disposition'])
        self.assertIn('00:00:00,000 --> 00:00:01,800\nOne morning\n', srt, 'the line of the user')
        self.assertIn('the sea came back.', srt, 'the word of the user')
        self.assertEqual(2, srt.count('the sea came back.'), 'a chorus written once is sung twice')
        self.assertNotIn('see', srt)
        self.assertNotIn('[Chorus]', srt)
        answer, vtt = get(format='vtt')
        self.assertTrue(vtt.startswith('WEBVTT\n\n1\n00:00:00.000 --> 00:00:01.800\n'))
        self.assertIn('text/vtt', answer['Content-Type'])
        self.assertEqual(get()[1], get(format='json')[1], 'the data, as it is')
        self.assertEqual(422, self.client.get(url, {'output': 'input_lyrics_timed', 'format': 'pdf'}).status_code)

    def test_the_lot_and_the_connected_folder_take_them_too(self):
        from types import SimpleNamespace
        from wama.common.services.output_placement import _outputs
        from wama.common.utils.batch_views import ResultArchive
        gen = self._card()
        archive = ResultArchive()
        archive.add_contents(type(gen), [gen], SimpleNamespace(user=self.user, GET={'format': 'vtt'}),
                             'output:input_lyrics_timed')
        self.assertEqual(['lyrics_1.vtt'], [name for name, _d in archive.entries])
        steps = _outputs(gen)[1]
        self.assertLessEqual({'lyrics_1.json', 'lyrics_1.srt', 'lyrics_1.vtt'}, set(steps))
        self.assertIn(b'the sea came back.', steps['lyrics_1.srt'])


class DatedLinesAreWrittenAsSubtitlesTest(SimpleTestCase):
    """`subtitles` : one writing of SRT and WebVTT for the whole of WAMA, read back by the reader of the
    transcriber (the only one)."""

    CUES = [{'start': 0, 'end': 1.5, 'text': 'R&D <3', 'speaker': 'Camille'},
            {'start': 2, 'end': 3, 'text': 'un\n\ndeux'}]

    def test_what_is_written_is_read_back(self):
        from wama.common.utils.subtitles import SUBTITLE_FORMATS, render_subtitles
        from wama.transcriber.utils.transcript_documents import parse_cues
        for fmt in SUBTITLE_FORMATS:
            with self.subTest(fmt=fmt):
                read = parse_cues(render_subtitles(self.CUES, fmt), fmt).segments
                self.assertEqual([('Camille', 0, 1.5), ('', 2, 3)],
                                 [(s['speaker_id'], s['start_time'], s['end_time']) for s in read])
                self.assertEqual('un deux', read[1]['text'], 'an empty line would close the cue')
        self.assertEqual('R&D <3', parse_cues(render_subtitles(self.CUES, 'vtt'), 'vtt').segments[0]['text'])
        # A player reads « < » as a tag and « & » as an entity : WebVTT wants them written so.
        self.assertIn('<v Camille>R&amp;D &lt;3</v>', render_subtitles(self.CUES, 'vtt'))
        with self.assertRaises(ValueError):
            render_subtitles(self.CUES, 'ass')

    def test_a_text_that_is_not_what_was_heard_gives_no_line(self):
        """The lyrics rewritten for a cover, a listening that loops on music : the heard words stay."""
        from wama.common.utils.subtitles import lyric_cues
        heard = [{'word': w, 'start': i, 'end': i + 1} for i, w in enumerate('thank you for watching'.split())]
        self.assertEqual(['thank you for watching'],
                         [c['text'] for c in lyric_cues(heard, 'La mer est revenue\nau matin pour toi')])
        self.assertEqual([], lyric_cues([], 'La mer'))

    def test_what_the_text_does_not_say_is_still_sung(self):
        """Nothing heard is lost, and a short written line does not cut the heard ones to pieces."""
        from wama.common.utils.subtitles import lyric_cues
        sung = 'put your hands up. the rain keeps pouring dawn. put your hands up. go home now.'
        heard = [{'word': w, 'start': i, 'end': i + 1} for i, w in enumerate(sung.split())]
        self.assertEqual(['put your hands up.', 'The rain keeps pouring down', 'put your hands up.', 'go home now.'],
                         [c['text'] for c in lyric_cues(heard, 'Put your\nThe rain keeps pouring down')])

    def test_two_lines_are_never_on_the_screen_together(self):
        from wama.common.utils.subtitles import lyric_cues
        heard = [{'word': w, 'start': i, 'end': i + 3} for i, w in enumerate('a b c d e f'.split())]
        cues = lyric_cues(heard, 'a b c\nd e f')
        self.assertEqual(['a b c', 'd e f'], [c['text'] for c in cues])
        self.assertLessEqual(cues[0]['end'], cues[1]['start'])

    def test_every_cue_ends_after_it_begins(self):
        """WebVTT demands it : a word without a time, a word without a length, two lines at one instant."""
        from wama.common.utils.subtitles import lyric_cues
        for words in ([('a.', 5, 6), ('b', None, None)], [('a.', 5, 5)], [('a.', 5, 5), ('b.', 5, 5), ('c', 6, 7)]):
            cues = lyric_cues([{'word': w, 'start': s, 'end': e} for w, s, e in words])
            with self.subTest(words=words):
                self.assertTrue(all(c['start'] < c['end'] for c in cues), cues)
                self.assertTrue(all(a['end'] <= b['start'] for a, b in zip(cues, cues[1:])), cues)
                self.assertEqual([w for w, *_ in words], ' '.join(c['text'] for c in cues).split())

    def test_a_line_does_not_stay_on_the_screen_through_a_long_silence(self):
        from wama.common.utils.subtitles import lyric_cues
        heard = [{'word': w, 'start': at, 'end': at + 1}
                 for w, at in (('put', 1), ('your', 2), ('hands', 60), ('up', 61))]
        self.assertEqual([(1, 3), (60, 62)],
                         [(c['start'], c['end']) for c in lyric_cues(heard, 'Put your hands up')])

    def test_a_tag_is_not_sung_and_a_script_without_spaces_is_corrected_too(self):
        from wama.common.utils.subtitles import lyric_cues
        heard = [{'word': w, 'start': at, 'end': at + 1} for at, w in enumerate('the see is blue'.split())]
        self.assertEqual(['The sea is blue'], [c['text'] for c in lyric_cues(heard, '[Verse 1] The sea is blue')])
        heard = [{'word': '我爱', 'start': 0, 'end': 2}, {'word': '你', 'start': 2, 'end': 3},
                 {'word': '中过。', 'start': 3, 'end': 5}]
        self.assertEqual([('我爱你中国。', 0, 5)],
                         [(c['text'], c['start'], c['end']) for c in lyric_cues(heard, '我爱你中国。')])
        self.assertEqual(['我爱你中过。'], [c['text'] for c in lyric_cues(heard)], 'no space of ours')

    def test_a_file_that_is_not_dated_words_is_not_rendered_and_breaks_nothing(self):
        import tempfile
        from wama.common.utils.subtitles import render_timed_words
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'words.json'
            for content in ('{"words": ["a", "b"]}', '[1]', '{}', 'not json'):
                path.write_text(content, encoding='utf-8')
                with self.subTest(content=content):
                    self.assertIsNone(render_timed_words(path, 'srt'))


class AScoreConvertsWithoutTheServerLeakingTest(SimpleTestCase):
    """The conversions themselves (`score_export`), on a text a user may have written."""

    def test_an_include_line_never_reads_a_file_of_the_server(self):
        import tempfile
        from wama.common.utils.score_export import abc_to_musicxml
        with tempfile.NamedTemporaryFile('w', suffix='.abc', delete=False) as secret:
            secret.write('T:secret of the server\n')
        self.addCleanup(Path(secret.name).unlink)
        for line in (f'%%abc-include {secret.name}', f'I:abc-include {secret.name}',
                     f'%%ABC-include {secret.name}'):
            with self.subTest(line=line):
                out = abc_to_musicxml(f'X:1\n{line}\nK:C\nCDEF|\n')
                self.assertIn('<step>C</step>', out)
                self.assertNotIn('secret of the server', out)
        # The library cuts its lines with `splitlines`: a form feed or a Unicode separator begins one.
        for cut in '\x0b\x0c\x1c\x85\u2028\r':
            with self.subTest(cut=repr(cut)):
                self.assertNotIn('secret of the server', abc_to_musicxml(
                    f'X:1{cut}%%abc-include {secret.name}\nK:C\nCDEF|\n'))

    def test_a_page_where_nothing_was_engraved_is_not_a_pdf(self):
        """abcjs's failure leaves a blank page: never served, never kept in the cache."""
        import tempfile
        from unittest import mock
        from wama.common.utils.score_export import _NOT_ENGRAVED, abc_to_pdf
        blank = Path(tempfile.mkdtemp()) / 'blank.pdf'
        self.addCleanup(blank.parent.rmdir)

        def html_pdf(page, *, fetch, page_path):
            self.assertIn(_NOT_ENGRAVED, page)
            blank.write_bytes(b'%PDF blank')
            fetch(_NOT_ENGRAVED)
            return blank
        with mock.patch('wama.common.services.page_pdf.html_pdf', html_pdf), self.assertRaises(ValueError):
            abc_to_pdf('X:1\nK:C\nC|')
        self.assertFalse(blank.exists())

    def test_the_page_engraved_by_the_server_cannot_be_broken_by_the_text(self):
        from wama.common.utils.score_export import _print_page
        page = _print_page('X:1\nK:C\nw:</script><img src=x>\nC|', 'A <b> title')
        self.assertNotIn('</script><img', page)
        self.assertIn('<h1>A &lt;b&gt; title</h1>', page, 'a score with no title of its own gets one')
        self.assertNotIn('<h1>', _print_page('X:1\nT:Own\nK:C\nC|', 'Card'))

    def test_the_engraving_of_the_server_is_the_one_of_the_page(self):
        """One engraving (`WamaScorePlayer.printable`), and only statics served to the browser."""
        from wama.common.services.page_pdf import static_fetch
        from wama.common.utils.score_export import _print_page
        page = _print_page('X:1\nK:C\nC|', '')
        sources = re.findall(r'<script src="([^"]+)"', page)
        self.assertEqual(3, len(sources))
        for src in sources:
            with self.subTest(src=src):
                self.assertEqual(200, static_fetch(src)[0])
        for target in ('/composer/', '/media/users/1/x.abc', '/static/../wama/settings.py'):
            with self.subTest(target=target):
                self.assertEqual(404, static_fetch(target)[0])
        brick = (Path(settings.BASE_DIR) / 'staticfiles/common/js/surfaces/brick-score-view.js').read_text(encoding='utf-8')
        self.assertIn('WamaScorePlayer.printable(', brick)
        self.assertNotIn('oneSvgPerLine', brick, 'the engraving to print lives in one place')


class PasDeDropdownReconstruitEnJSTests(SimpleTestCase):
    """⚠ Garde-fou jumeau du précédent, côté JS (2026-08-30).

    La duplication résorbée n'était PAS un gabarit recopié : c'était un dropdown reconstruit en
    JavaScript autour du bouton rendu, avec les formats codés en dur. Aucun test de gabarit ne
    pouvait la voir — d'où ce contrôle sur les sources JS.
    """

    IDIOME = re.compile(r"""classList\.add\(['"]dropdown-toggle['"]\)""")

    def test_aucun_JS_d_app_ne_transforme_un_bouton_en_dropdown(self):
        racine = Path(settings.BASE_DIR)
        coupables = []
        for chemin in racine.glob('wama/*/static/*/js/*.js'):
            for num, ligne in enumerate(chemin.read_text(encoding='utf-8').splitlines(), 1):
                if self.IDIOME.search(ligne):
                    coupables.append(f"{chemin.relative_to(racine)}:{num}")
        self.assertEqual(
            coupables, [],
            "dropdown de téléchargement reconstruit en JS — passer `split=False` au tag "
            "`download_button` (les formats viennent alors du catalogue) :\n  "
            + "\n  ".join(coupables))

    #: Ce par quoi un menu se donne sa PROPRE façon de se placer.
    OWN_PLACING = re.compile(r"popperConfig|data-bs-popper-config|data-bs-strategy|data-bs-boundary"
                             r"|data-bs-display=.static")

    def test_every_menu_is_placed_by_the_one_common_setting(self):
        """2026-12-25 (Fabien) : ouvert dans une barre, un menu la faisait DÉFILER au lieu de
        s'afficher par-dessus. Le réglage qui l'en sort vit une fois (`wama-app-base.js`) ; un menu
        qui se donnait le sien y échappait — trois briques l'avaient fait. Le rendu, lui, se joue au
        navigateur sur chaque page disposée (`ui_smoke_surfaces._menus_open_whole`)."""
        root = Path(settings.BASE_DIR)
        found = sorted(
            f'{path.relative_to(root).as_posix()}:{number}'
            for world in ('wama', 'wama_lab', 'wama_data') for kind in ('*.js', '*.html')
            for path in (root / world).rglob(kind)
            if 'vendors' not in path.parts and not path.name.endswith('.min.js')
            for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1)
            if self.OWN_PLACING.search(line))
        self.assertEqual(1, len(found), found)
        self.assertTrue(found[0].startswith('wama/common/static/common/js/wama-app-base.js:'), found)


class BatchCardZipButtonTests(SimpleTestCase):
    """The ZIP button of a batch's parent card takes its FORM from the app's declaration, through
    the common ⬇ button — as the card and the queue bar already did (2026-10-02). Before, the
    three multi-format apps each passed a `_batch_download_menu.html` partial where their formats
    were copied by hand, with a query spelling of their own (`?fmt=`)."""

    def _card(self, app, has_success=True):
        from types import SimpleNamespace
        from django.template.loader import render_to_string
        batch_info = {'obj': SimpleNamespace(id=7, total=2, pk=7), 'items': [],
                      'has_success': has_success, 'success_count': int(has_success),
                      'running_count': 0, 'failure_count': 0}
        html = render_to_string('common/_batch_card.html',
                                {'batch_info': batch_info, 'app': app, 'download_url': '/lot/7/dl/'})
        return re.sub(r'\s+', ' ', html)

    def test_a_multi_format_app_gets_the_declared_formats_as_a_menu(self):
        from wama.common.utils.export_formats import entries_for_app
        html = self._card('reader')
        declared = [e['value'] for e in entries_for_app('reader')]
        self.assertGreaterEqual(len(declared), 2)
        for fmt in declared:
            self.assertIn(f'/lot/7/dl/?format={fmt}', html)
        self.assertNotIn('?fmt=', html, 'the batch menu speaks the common query, `format`')
        self.assertNotIn('dropdown-toggle-split', html)

    def test_a_single_format_app_gets_a_plain_link(self):
        html = self._card('anonymizer')
        self.assertIn('href="/lot/7/dl/"', html)
        self.assertNotIn('dropdown-menu', html)

    def test_without_a_result_the_button_is_hidden_never_disabled(self):
        """The script that reveals it only lifts `hidden`: a disabled button would stay dead."""
        for app in ('reader', 'anonymizer'):
            with self.subTest(app=app):
                html = self._card(app, has_success=False)
                zip_part = html[html.index('data-batch-zip'):html.index('batch-duplicate-btn')]
                self.assertIn('data-batch-zip hidden', html)
                self.assertNotIn('disabled', zip_part)

    def _scores_card(self, success_count, scores=True):
        """The reader's parent card over two pages read as scores (or as texts) — the first
        `success_count` of them successful (the archive and its formats wait for one, 2026-12-22)."""
        from types import SimpleNamespace
        from django.template.loader import render_to_string
        from wama.reader.models import ReadingItem
        pages = [SimpleNamespace(elem=ReadingItem(score_file='out/p.abc' if scores else None,
                                                  result_text='' if scores else 'texte',
                                                  status='SUCCESS' if index < success_count else 'PENDING'))
                 for index in range(2)]
        batch_info = {'obj': SimpleNamespace(id=7, total=2, pk=7), 'items': pages,
                      'has_success': bool(success_count), 'success_count': success_count,
                      'running_count': 0, 'failure_count': 0}
        return re.sub(r'\s+', ' ', render_to_string(
            'common/_batch_card.html', {'batch_info': batch_info, 'app': 'reader',
                                        'download_url': '/lot/7/dl/'}))

    def test_all_the_outputs_of_a_lot_are_in_one_button(self):
        """2026-11-10, Fabien : « ZIP » and « Fusionné » side by side pushed the row out of the
        card — one ⬇, an icon as on a child card, its menu holding every output."""
        html = self._scores_card(success_count=2)
        actions = html[html.index('data-batch-zip'):html.index('batch-duplicate-btn')]
        self.assertEqual(1, actions.count('fa-download'))
        self.assertEqual(1, actions.count('dropdown-toggle'))
        self.assertNotIn('wama-btn-label', actions, 'an icon, no label that widens the row')
        self.assertIn('/lot/7/dl/?format=txt', actions)
        self.assertIn('Archive ZIP', actions)
        self.assertIn('Tout le lot en un seul fichier', actions)

    def test_the_actions_of_a_parent_card_wrap_inside_it(self):
        """With both side panels open the column is narrow : the row left the card."""
        css = (Path(settings.BASE_DIR) / 'wama/common/static/common/css/wama-inspector.css').read_text(encoding='utf-8')
        self.assertRegex(css, r'\.wama-card\.is-batch \.btn-group-actions \{ flex-wrap: wrap; \}')

    def test_a_card_with_an_open_menu_passes_over_the_next_one(self):
        """A card is a container, which encloses its menu : the next card painted over it."""
        css = (Path(settings.BASE_DIR) / 'wama/common/static/common/css/wama-card-v3.css').read_text(encoding='utf-8')
        self.assertRegex(css, r'\.wama-card:has\(\.dropdown-menu\.show\) \{ position: relative; z-index: \d+; \}')

    def test_the_single_file_shows_once_every_card_of_the_lot_is_done(self):
        """The served `updateBatchHeader`, under V8 : a page that does not reload when a card ends
        (the transcriber's does — the nightly `common.lot.output_menu` sees its server render)."""
        import json
        from py_mini_racer import MiniRacer
        src = (Path(settings.BASE_DIR) / 'staticfiles/common/js/queue-actions.js').read_text(encoding='utf-8')
        start = src.index('    function updateBatchHeader')
        body = src[start:src.index('\n    }\n', start) + 7]
        ctx = MiniRacer()
        ctx.eval(body + """
            function run(success, total) {
                const lists = {'[data-batch-zip]': [{hidden: true}], '[data-batch-combined]': [{hidden: true}, {hidden: true}]};
                const header = {dataset: {}, querySelectorAll: s => lists[s] || []};
                updateBatchHeader({querySelector: () => header},
                                  {total: total, success_count: success, has_success: success > 0}, null);
                return JSON.stringify({zip: lists['[data-batch-zip]'][0].hidden,
                                       joined: lists['[data-batch-combined]'].map(e => e.hidden)});
            }""")
        self.assertEqual({'zip': False, 'joined': [True, True]}, json.loads(ctx.call('run', 1, 2)))
        self.assertEqual({'zip': False, 'joined': [False, False]}, json.loads(ctx.call('run', 2, 2)))

    def test_a_lot_of_derived_cards_shows_its_zip_before_any_success(self):
        """2026-11-27, Fabien : the lot of the separated stems did not offer its ZIP — its cards
        hold their stems from birth. Rendered shown, and the served script keeps it shown when no
        card has succeeded ; the ZIP of an ordinary lot still waits for a result."""
        from types import SimpleNamespace
        from django.template.loader import render_to_string
        from py_mini_racer import MiniRacer
        batch_info = {'obj': SimpleNamespace(id=7, total=2, pk=7), 'items': [], 'has_success': False,
                      'success_count': 0, 'running_count': 0, 'failure_count': 0, 'holds_derived': True}
        html = re.sub(r'\s+', ' ', render_to_string(
            'common/_batch_card.html', {'batch_info': batch_info, 'app': 'anonymizer',
                                        'download_url': '/lot/7/dl/'}))
        self.assertIn('data-batch-zip data-batch-derived>', html)
        src = (Path(settings.BASE_DIR) / 'staticfiles/common/js/queue-actions.js').read_text(encoding='utf-8')
        start = src.index('    function updateBatchHeader')
        ctx = MiniRacer()
        ctx.eval(src[start:src.index('\n    }\n', start) + 7] + """
            function run(derived) {
                const zip = {hidden: false, dataset: derived ? {batchDerived: ''} : {}};
                const header = {dataset: {}, querySelectorAll: s => s === '[data-batch-zip]' ? [zip] : []};
                updateBatchHeader({querySelector: () => header}, {total: 2, success_count: 0, has_success: false}, null);
                return zip.hidden;
            }""")
        self.assertFalse(ctx.call('run', True), 'a lot of derived cards keeps its ZIP')
        self.assertTrue(ctx.call('run', False), 'counter-proof : an ordinary lot hides it')

    def test_a_lot_of_pages_with_no_download_format_keeps_its_zip_in_the_menu(self):
        """The early-binding form : no declared format, the archive is an entry of its own."""
        from wama.common.utils import export_formats
        from unittest import mock
        with mock.patch.object(export_formats, 'combined_formats', return_value=['pdf']):
            menu = export_formats.lot_menu('anonymizer', '/lot/7/dl/', [object(), object()], False)
        self.assertEqual([('zip', '/lot/7/dl/', False), ('pdf', '/lot/7/dl/?combine=1&format=pdf', True)],
                         [(e['value'], e['url'], e.get('hidden', False)) for e in menu])

    def test_the_formats_of_the_archive_wait_for_a_result_like_the_archive(self):
        """2026-12-22 : the declared formats of the archive (txt, srt… for the Transcriber) follow the
        rule of the archive itself — offered once a card succeeded with a result, never before, when
        the lot has its contents to offer. A lot without contents to offer keeps them (no change)."""
        from types import SimpleNamespace
        from unittest import mock
        from wama.common.utils import export_formats
        archive = [{'value': 'zip', 'label': 'ZIP', 'url': '/lot/7/dl/'},
                   {'value': 'txt', 'label': 'TXT', 'url': '/lot/7/dl/?fmt=txt'}]
        contents = [{'value': 'content:all', 'label': 'Tout', 'url': '/lot/7/dl/?content=all'}]

        def menu(status, offered=contents):
            items = [SimpleNamespace(status=status), SimpleNamespace(status='PENDING')]
            with mock.patch.object(export_formats, 'entries_for_app', return_value=archive), \
                    mock.patch.object(export_formats, 'combined_formats', return_value=[]), \
                    mock.patch.object(export_formats, 'lot_content_entries', return_value=offered), \
                    mock.patch.object(export_formats, 'has_declared_result', return_value=True):
                return [e['value'] for e in export_formats.lot_menu('transcriber', '/lot/7/dl/', items, False)]
        self.assertEqual(['zip', 'txt', 'content:all'], menu('SUCCESS'))
        self.assertEqual(['content:all'], menu('PENDING'), 'no result : neither the archive nor its formats')
        self.assertEqual(['zip', 'txt'], menu('PENDING', offered=[]), 'nothing else to offer : unchanged')

    def test_a_lot_the_app_can_join_offers_one_file_in_its_menu(self):
        """2026-11-10, Fabien : the elements of a lot in ONE file (the pages of a score), offered
        by the common ⬇ button with the formats the app joins in — only for a lot fully done."""
        html = self._scores_card(success_count=2)
        part = html[html.index('data-batch-combined'):html.index('batch-duplicate-btn')]
        self.assertNotIn('data-batch-combined hidden', html)
        for fmt in ('abc', 'musicxml'):
            self.assertIn(f'/lot/7/dl/?combine=1&amp;format={fmt}', part)
        self.assertNotIn('format=txt', part, 'only the formats the app joins in')
        self.assertIn('data-batch-combined hidden', self._scores_card(success_count=1),
                      'a lot not fully done is not joined')
        texts = self._scores_card(success_count=2, scores=False)
        self.assertIn('/lot/7/dl/?combine=1&amp;format=txt', texts, 'a lot of texts joins as a text')
        self.assertNotIn('combine=1&amp;format=abc', texts)
        self.assertNotIn('combine=1&amp;format=json', texts, "an engine's raw output does not join")

    def test_no_app_template_lists_batch_formats_by_hand(self):
        """Absence guard: a hand-written batch menu would bring the copied formats back."""
        racine = Path(settings.BASE_DIR)
        pattern = re.compile(r"batch_download[^%]*%\}\?(?:fmt|format)=")
        coupables = [f'{chemin.relative_to(racine)}:{num}'
                     for chemin in racine.glob('wama/*/templates/**/*.html')
                     if not chemin.relative_to(racine).parts[1].endswith('_01')
                     for num, ligne in enumerate(chemin.read_text(encoding='utf-8').splitlines(), 1)
                     if pattern.search(ligne)]
        self.assertEqual([], coupables)


class TheLotMenuOffersItsContentsTest(TestCase):
    """2026-11-27, Fabien : « laisser le choix à l'utilisateur de ce qu'il veut dans le zip avec un
    menu déroulant comme pour les téléchargements multiples ». The ⬇ of a lot offers everything (a
    folder per card), the inputs, and each step output a card carries — on every model whose cards
    derive from one another (the lot of the separated stems), no app named. The archive of the
    results is not offered while no card has one."""

    def setUp(self):
        import shutil
        import tempfile
        from django.test import override_settings
        self.tmp = tempfile.mkdtemp()
        setting = override_settings(MEDIA_ROOT=self.tmp)
        setting.enable()
        self.addCleanup(setting.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _carriers(self):
        from wama.common.tests.tests_queue_delete_contract import derived_card_carriers
        carriers = derived_card_carriers()
        self.assertTrue(carriers, 'witness : a model whose cards can derive from one another')
        return carriers

    def test_a_result_collection_alone_is_a_declared_result(self):
        """`has_declared_result` reads the two forms `send_to.sorties_de` reads : the main result
        and the collection (`result_files`)."""
        from types import SimpleNamespace
        from unittest import mock
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.common.utils.export_formats import has_declared_result
        item = SimpleNamespace(images=['a.png'], video=None)
        with mock.patch.object(DetailRegistry, 'surface_of', return_value='x'):
            for spec, expected in (({'result_files': 'images'}, True), ({'result_file': 'video'}, False),
                                   ({'result_file': 'video', 'result_files': 'images'}, True)):
                with self.subTest(spec=spec), mock.patch.object(DetailRegistry, 'get',
                                                                return_value={'spec': spec}):
                    self.assertIs(expected, has_declared_result(item))

    def test_the_inputs_of_a_card_are_every_port_and_its_instruction(self):
        """2026-12-02 (Fabien : « tout média qui accompagne le process ») — the plan of 2026-11-26
        (`INPUT_MODEL_MATCHING §6.13`, « le ZIP résultat + entrées ») left « the inputs » at ONE
        declared file. They are what the card RECEIVED : the file of each of its ports (a typed
        content lives in the common table, not in the declared entry) and its instruction, rendered
        as text at export (it stays in base). For every app whose card keeps a typed content — on
        the ⬇ of ONE card, which offers the same contents as a lot."""
        import io
        import zipfile
        from django.urls import NoReverseMatch
        from wama.common.tests.tests_queue_delete_contract import (SuppressionDansChaqueAppTest,
                                                                   _instance)
        from wama.common.utils.app_modes import INPUT_TYPES
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.common.utils.export_formats import card_content_entries
        from wama.common.utils.port_fields import (card_inputs, port_field, store_typed_content,
                                                   typed_content_cache, typed_content_port)
        judged = with_instruction = 0
        for surface in DetailRegistry.registered_apps():
            model = (DetailRegistry.get(surface) or {}).get('model')
            if model is None or not typed_content_port(model):
                continue
            try:
                url_of = lambda pk, app=model._meta.app_label: reverse(f'{app}:download', args=[pk])  # noqa: E731
                url_of(1)
            except NoReverseMatch:
                continue
            with self.subTest(surface=surface):
                account = SuppressionDansChaqueAppTest._compte_pour(self, surface)
                card = _instance(model, account)
                self.assertTrue(store_typed_content(card, 'Un texte de travail.'))
                # An instruction is the field of the `prompt` port — never the field that is the
                # CACHE of the content (a twin keeps the text of its document in a `prompt` field).
                instruction = port_field(model, 'prompt')
                if instruction == typed_content_cache(model):
                    instruction = ''
                if instruction:
                    type(card).objects.filter(pk=card.pk).update(**{instruction: 'Une consigne.'})
                    with_instruction += 1
                card.refresh_from_db()
                ports = {port for port, _value in card_inputs(card)}
                self.assertIn(typed_content_port(model), ports)
                self.client.force_login(account)
                url = url_of(card.pk)
                self.assertEqual(['content:all', 'content:inputs'],
                                 [e['value'] for e in card_content_entries(card, url)])
                answer = self.client.get(url, {'content': 'inputs'})
                self.assertEqual(200, answer.status_code, getattr(answer, 'content', b'')[:200])
                names = zipfile.ZipFile(io.BytesIO(b''.join(answer.streaming_content))).namelist()
                self.assertTrue(any(n.endswith('.txt') and n != 'Prompt.txt' for n in names), names)
                self.assertEqual(bool(instruction), f"{INPUT_TYPES['prompt']['label']}.txt" in names,
                                 names)
                self.assertEqual(400, self.client.get(url, {'content': 'nothing'}).status_code)
                # An account that RECEIVES the card takes away its declared entry at most : the
                # other ports (a reference voice, a context, the instruction) are its owner's.
                from types import SimpleNamespace
                from wama.common.utils.batch_views import ResultArchive
                received = ResultArchive()
                received.add_contents(model, [card], SimpleNamespace(user=SimpleNamespace(pk=-1)),
                                      'inputs')
                self.assertLessEqual(len(received._used), 1, received._used)
                self.assertFalse(any(n.startswith(INPUT_TYPES['prompt']['label'])
                                     for n in received._used), received._used)
                judged += 1
        self.assertGreater(judged, 0, 'an app keeps a typed content and serves the ⬇ of a card')
        self.assertGreater(with_instruction, 0, 'an app has an instruction beside its content')

    def _family(self, model):
        """A source and the lot of its two derived cards, each holding its input file."""
        from wama.common.tests.tests_queue_delete_contract import (SuppressionDansChaqueAppTest,
                                                                   _instance, _lot_de)
        from wama.common.utils.detail_registry import DetailRegistry
        surface = DetailRegistry.surface_of(model)
        form = DetailRegistry.get(surface)['spec']['source_file']
        field = form[0] if isinstance(form, (list, tuple)) else form
        account = SuppressionDansChaqueAppTest._compte_pour(self, surface)
        source = _instance(model, account)
        lot, cards = _lot_de(model, account, 2)
        stems = []
        for role, card in zip(('drums', 'bass'), cards):
            rel = f'stems/{model._meta.model_name}_{card.pk}_{role}.wav'
            (Path(self.tmp) / rel).parent.mkdir(parents=True, exist_ok=True)
            (Path(self.tmp) / rel).write_bytes(role.encode())
            model.objects.filter(pk=card.pk).update(derived_from=source, derived_role=role, **{field: rel})
            stems.append(Path(rel).name)
        return account, lot, sorted(stems)

    def test_the_input_of_a_card_under_a_cut_is_served_cut_from_its_source(self):
        """Fabien, 2026-12-21 : *a card that extracts segments POINTS the same source file with temporal
        marks ; downloading its input file runs a cutting pass over the whole source to deliver only the
        useful part* — by the Converter (`inline_convert.cut_to`). The source stays whole ; nothing is
        kept on disk ; a card without a cut gets its file as it is."""
        import io
        import wave
        from types import SimpleNamespace
        from unittest import mock

        from wama.common.utils.batch_views import ResultArchive
        from wama.common.utils.detail_registry import DetailRegistry
        model = next(iter(self._carriers()))
        account, _lot, _stems = self._family(model)
        form = DetailRegistry.get(DetailRegistry.surface_of(model))['spec']['source_file']
        field = form[0] if isinstance(form, (list, tuple)) else form
        card = model.objects.get(user=account, derived_role='drums')
        rel = getattr(card, field).name
        with wave.open(str(Path(self.tmp) / rel), 'wb') as out:            # 3 s of silence, 8 kHz mono
            out.setnchannels(1), out.setsampwidth(2), out.setframerate(8000)
            out.writeframes(b'\0\0' * 8000 * 3)
        source = (Path(self.tmp) / rel).read_bytes()
        request = SimpleNamespace(GET={}, user=account)

        def served(kept):
            archive = ResultArchive()
            with mock.patch('wama.common.utils.media_cut.card_kept',
                            return_value={'kept': kept} if kept else {}):
                archive.add_contents(model, [card], request, 'inputs')
            (name, data), = [(n, d) for n, d in archive.entries if n.endswith('.wav')]
            return data
        whole = served([])
        self.assertEqual(Path(self.tmp) / rel, whole, 'without a cut, the file itself')
        cut = served([[0.5, 1.5]])
        self.assertIsInstance(cut, bytes, 'under a cut, a part made for the download')
        with wave.open(io.BytesIO(cut)) as heard:
            self.assertAlmostEqual(1.0, heard.getnframes() / heard.getframerate(), delta=0.1)
        self.assertEqual(source, (Path(self.tmp) / rel).read_bytes(), 'the source stays whole')

    def test_the_menu_and_the_archives_of_a_lot_of_derived_cards(self):
        import io
        import zipfile
        from wama.common.utils.batch_common import batch_elements
        from wama.common.utils.export_formats import lot_menu
        for model in self._carriers():
            with self.subTest(model=model.__name__):
                account, lot, stems = self._family(model)
                app = model._meta.app_label
                url = reverse(f'{app}:batch_download', args=[lot.pk])
                menu = lot_menu(app, url, list(batch_elements(lot, model)), False)
                values = [e['value'] for e in menu]
                # No card has a result : neither the archive nor ITS FORMATS (2026-12-22 — the
                # Transcriber, which declares archive formats and carries derived cards since the
                # plan d'essais of 2026-12-21, offered txt, srt… of an archive that held nothing).
                # The contents come first ; what follows is the one-file form, hidden until done.
                contents = [e for e in menu if str(e['value']).startswith('content:')]
                self.assertEqual(['content:all', 'content:inputs'], values[:2], values)
                self.assertEqual([], [e['value'] for e in menu if not e.get('joined')
                                      and not str(e['value']).startswith('content:')],
                                 'no card has a result : no archive, no archive format offered')
                # The assistant is given the same choices (`get_batch_result`, read by the API too).
                from wama import tool_api
                from wama.common.utils.detail_registry import DetailRegistry
                told = tool_api.get_batch_result(account, DetailRegistry.surface_of(model), lot.pk)
                self.assertEqual([e['url'] for e in contents[:2]],
                                 [c['download_url'] for c in told.get('contents', [])][:2], told)
                self.client.force_login(account)

                def names(query):
                    answer = self.client.get(url, query)
                    self.assertEqual(200, answer.status_code, getattr(answer, 'content', b'')[:200])
                    return sorted(zipfile.ZipFile(io.BytesIO(b''.join(answer.streaming_content))).namelist())
                self.assertEqual(stems, names({'content': 'inputs'}))
                folders = names({'content': 'all'})
                self.assertTrue(folders and all(n.count('/') == 1 for n in folders),
                                f'each file in the folder of its card : {folders}')
                self.assertEqual(2, len({n.split('/')[0] for n in folders}), folders)
                self.assertEqual(stems, sorted(n.split('/', 1)[1] for n in folders))
                # A folder is named after its card, without an extension WAMA knows ; a point
                # that ends no known extension stays (« Sonate Op.v2 » — its shape alone, short and
                # alphanumeric, would have looked like one).
                from django.test import RequestFactory
                from wama.common.utils.batch_views import ResultArchive
                archive, items = ResultArchive(), list(batch_elements(lot, model))
                given = dict(zip((i.pk for i in items), ('kick.wav', 'Sonate Op.v2')))
                archive.add_contents(model, items, RequestFactory().get('/'), 'all',
                                     folder_of=lambda i: given[i.pk])
                self.assertEqual({'kick', 'Sonate Op.v2'}, {n.split('/')[0] for n, _d in archive.entries})
                # An input bears its REAL name, the one its card says (its provenance,
                # `batch_identity.element_entry`) — the working copy may carry a suffix ; the
                # extension is the served file's when WAMA knows the original one.
                from wama.common.utils.provenance import record_provenance
                form = DetailRegistry.get(DetailRegistry.surface_of(model))['spec']['source_file']
                field = form[0] if isinstance(form, (list, tuple)) else form
                first, second = items[0], items[1]
                record_provenance(first, field, kind='upload', original_name='Kick (master).mp3')
                record_provenance(second, field, kind='upload', original_name='Kick (master).mp3')
                self.assertEqual(['Kick (master).wav', 'Kick (master)_2.wav'], names({'content': 'inputs'}),
                                 'two cards of the same real name : neither overwrites the other')
                self.assertEqual(['Kick (master).wav'] * 2,
                                 sorted(n.split('/', 1)[1] for n in names({'content': 'all'})),
                                 'in its own folder, each keeps the name as it is said')
                # A title imported by URL keeps its « / » as a character, and loses what Windows
                # refuses (`output_naming.user_file_name`) ; a name without an extension takes the
                # served one ; an extension WAMA does not know is not doubled when it is the served one.
                record_provenance(first, field, kind='url', original_name='AC/DC – Live: Why?.mp3')
                record_provenance(second, field, kind='upload', original_name='Sonate Op. 27')
                self.assertEqual(['AC-DC – Live Why.wav', 'Sonate Op. 27.wav'], names({'content': 'inputs'}))
                rel = f'stems/{model._meta.model_name}_{second.pk}_notes_ab12.xyz'
                (Path(self.tmp) / rel).write_bytes(b'notes')
                model.objects.filter(pk=second.pk).update(**{field: rel})
                record_provenance(second, field, kind='upload', original_name='notes.xyz')
                self.assertEqual(['AC-DC – Live Why.wav', 'notes.xyz'], names({'content': 'inputs'}))
                self.assertEqual(400, self.client.get(url, {'content': 'nothing'}).status_code)
                # Another account never gets the files of this lot : the lot is read for the accounts
                # that may see it (`_batch_read` → `scoping.visible_or_404`) before any content is chosen.
                from wama.common.services.nightly_tests import get_test_dev_user, get_test_user
                stranger = get_test_dev_user() if account == get_test_user() else get_test_user()
                self.client.force_login(stranger)
                for query in ({'content': 'inputs'}, {'content': 'all'}):
                    self.assertEqual(404, self.client.get(url, query).status_code, query)
                self.client.force_login(account)
                # The queue says it : the lot of derived cards shows its ⬇ before any success.
                from wama.common.utils.batch_common import build_batches_list
                from wama.common.utils.batch_views import element_declaration
                from wama.common.tests.tests_queue_delete_contract import _lot_de
                link = element_declaration(model)['link']
                plain, _cards = _lot_de(model, account, 2)
                rows = {r['obj'].pk: r for r in build_batches_list(
                    account, batch_model=type(lot), work_attr=link.get('fk_name'))}
                self.assertEqual((True, False), (rows[lot.pk]['holds_derived'],
                                                 rows[plain.pk]['holds_derived']))
