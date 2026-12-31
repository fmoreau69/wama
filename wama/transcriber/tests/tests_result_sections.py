"""The readable result of each process of the transcriber (`ROUTE §F3b`, faces of the pipeline,
2026-10-12).

The enriched TXT export (`workers._save_output_files`) has long written one section per process —
transcription, speakers, summary, coherence. Those sections are now ALSO the readable result of
their process (`ProcessSpec.result`), read by the common preview as faces. Held here : the export
is byte for byte what it was (golden written against the code before the sections were split),
and each section reader gives the body of its section, or nothing when the process left nothing.
"""
from django.contrib.auth import get_user_model
from django.test import TestCase

from wama.transcriber.models import Transcript, TranscriptSegment

SEP = '=' * 60

# 2026-11-19 : les plages des tours de parole suivent l'horloge commune à la milliseconde
# (`durations.format_clock`, « 0:01.000 » au lieu de « 00:01.000 ») — décision de Fabien, une seule
# écriture des durées ; c'est le seul changement de cet export.
GOLDEN_FULL = '\n'.join([
    SEP, 'TRANSCRIPTION', SEP, 'Bonjour à tous.', '',
    SEP, 'DIARISATION — LOCUTEURS', SEP,
    '[SPEAKER_00]  0:01.000 - 0:04.500', '  Bonjour', '',
    '[Inconnu]  0:04.500 - 0:09.000', '  à tous.', '',
    SEP, 'COMPTE-RENDU DE RÉUNION', SEP, 'Un résumé.', '',
    'Points clés :', '  • a', '  • b', '', 'Actions :', '  • c', '',
    SEP, 'VÉRIFICATION DE COHÉRENCE', SEP, 'Score : 82/100', '',
    'Problèmes détectés :', '  • n1', '  • n2', '',
    'Version corrigée proposée :', '-' * 40, 'Bonjour à tous !', '',
])

GOLDEN_TEXT_ONLY = '\n'.join([SEP, 'TRANSCRIPTION', SEP, 'Bonjour à tous.', ''])


class ResultSectionsTest(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user('result_sections_owner', password='x')

    def _transcript(self, **kw):
        kw.setdefault('text', 'Bonjour à tous.')
        return Transcript.objects.create(user=self.user, audio='transcriber/input/a.wav', **kw)

    def _full(self):
        t = self._transcript(summary='Un résumé.', summary_type='meeting',
                             key_points=['a', 'b'], action_items=['c'], coherence_score=82,
                             coherence_notes='n1\n\nn2', coherence_suggestion='Bonjour à tous !')
        TranscriptSegment.objects.create(transcript=t, speaker_id='SPEAKER_00', start_time=1.0,
                                         end_time=4.5, text='Bonjour', order=0)
        TranscriptSegment.objects.create(transcript=t, speaker_id='', start_time=4.5,
                                         end_time=9.0, text='à tous.', order=1)
        return t

    def test_the_enriched_export_is_unchanged(self):
        from wama.transcriber.utils.transcript_documents import enriched_text
        self.assertEqual(GOLDEN_FULL, enriched_text(self._full()))
        self.assertEqual(GOLDEN_TEXT_ONLY, enriched_text(self._transcript()))

    def test_each_section_reader_gives_the_body_of_its_section(self):
        from wama.transcriber.utils import transcript_documents as docs
        t = self._full()
        self.assertEqual('Bonjour à tous.', docs.transcription_text(t))
        # The speaker turns are SEGMENTS (drawn one by one by the common viewer) ; their text is
        # the common form, the one the export reads.
        from wama.common.services.process_pipeline import segments_text
        segments = docs.diarization_segments(t)
        self.assertEqual([{'speaker': 'SPEAKER_00', 'time_range': '0:01.000 - 0:04.500',
                           'text': 'Bonjour'},
                          {'speaker': 'Inconnu', 'time_range': '0:04.500 - 0:09.000',
                           'text': 'à tous.'}], segments)
        self.assertEqual('[SPEAKER_00]  0:01.000 - 0:04.500\n  Bonjour\n\n'
                         '[Inconnu]  0:04.500 - 0:09.000\n  à tous.', segments_text(segments))
        # The summary is markdown (`result_format`) : its key points and actions are real lists,
        # the way the transcriber's own result modal showed them — the export keeps its bullets.
        self.assertEqual('Un résumé.\n\n### Points clés\n- a\n- b\n\n### Actions à mener\n- c',
                         docs.summary_text(t))
        # The coherence is the REPORT of the common brick, set against the text it checked.
        self.assertEqual({'score': 82, 'level': 'success', 'notes': ['n1', 'n2'],
                          'suggestion': 'Bonjour à tous !', 'original': 'Bonjour à tous.'},
                         docs.coherence_report(t))

    def test_the_translation_is_a_section_of_its_own_at_the_end(self):
        from wama.transcriber.utils import transcript_documents as docs
        t = self._transcript(output_language='en', translated_text='Hello everyone.')
        self.assertEqual('Hello everyone.', docs.translated_text(t))
        self.assertEqual(GOLDEN_TEXT_ONLY + '\n'.join(
            ['', SEP, 'TRADUCTION — ENGLISH', SEP, 'Hello everyone.', '']), docs.enriched_text(t))

    def test_a_process_that_left_nothing_has_no_readable_result(self):
        from wama.transcriber.utils import transcript_documents as docs
        t = self._transcript()
        self.assertIsNone(docs.diarization_segments(t), 'no speaker named : nothing to show')
        self.assertIsNone(docs.summary_text(t))
        self.assertIsNone(docs.coherence_report(t))
        self.assertIsNone(docs.translated_text(t))
        self.assertIsNone(docs.transcription_text(self._transcript(text='')))
