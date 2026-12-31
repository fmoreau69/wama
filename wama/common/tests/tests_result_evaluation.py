"""Évaluation d'un résultat contre sa référence (`services/result_evaluation.py`) + son endpoint.

⚠ Surface TÉMOIN : on déclare une évaluation sur `composer`, dont l'élément porte déjà un champ
fichier (`melody_reference`), le temps du test — le registre est restauré ensuite. Le texte
« produit » est le prompt : c'est un témoin de mécanique, pas une évaluation de musique.
⚠ `MEDIA_ROOT` temporaire : aucun fichier n'est écrit dans les vrais médias.
"""
import os
import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings

from wama.common.services import result_evaluation as evaluation

SURFACE = 'composer'


def _read_reference(path):
    with open(path, encoding='utf-8') as handle:
        text = handle.read()
    if 'ILLISIBLE' in text:
        raise ValueError('contenu refusé par le lecteur')
    return text, {'format': 'txt'}


def _spec():
    return evaluation.EvaluationSpec(
        surface=SURFACE, reference_field='melody_reference',
        result_text=lambda item: item.prompt or None,
        read_reference=_read_reference,
        model_key=lambda item: item.model,
        reference_extensions=('.txt',))


class _WitnessSurface(TestCase):

    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, True)
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        previous = evaluation._REGISTRY.get(SURFACE)
        evaluation.register_evaluation(_spec())
        self.addCleanup(lambda: evaluation._REGISTRY.pop(SURFACE, None) if previous is None
                        else evaluation._REGISTRY.__setitem__(SURFACE, previous))
        self.user = User.objects.create_user('evaluation_witness', password='x')

    def _item(self, prompt='le chat dort sur le tapis', model='musicgen-small', **extra):
        from wama.composer.models import ComposerGeneration
        return ComposerGeneration.objects.create(user=self.user, prompt=prompt, model=model, **extra)

    def _upload(self, text, name='reference.txt'):
        return SimpleUploadedFile(name, text.encode('utf-8'), content_type='text/plain')


class MeasureTest(_WitnessSurface):

    def test_a_result_is_measured_on_every_declared_metric(self):
        item = self._item('le chien dort le tapis rouge')
        evaluation.attach_reference(SURFACE, [item], self._upload('le chat dort sur le tapis'))
        view = evaluation.item_evaluation(SURFACE, item)
        wer = view['metrics'][0]
        self.assertEqual(['wer', 'cer'], [m['metric'] for m in view['metrics']])
        self.assertEqual((0.5, 1, 1, 1, 6), (wer['value'], wer['substitutions'], wer['deletions'],
                                             wer['insertions'], wer['reference_length']))
        self.assertEqual('composer:musicgen-small', view['model_key'])
        self.assertEqual('reference.txt', view['reference_name'])
        self.assertEqual(64, len(view['reference_sha256']))
        self.assertEqual({'format': 'txt'}, view['reading'])

    def test_a_relaunched_result_REPLACES_its_measure_it_never_piles_up(self):
        from wama.common.models import ResultEvaluation
        item = self._item('autre chose')
        evaluation.attach_reference(SURFACE, [item], self._upload('le chat dort'))
        item.prompt, item.model = 'le chat dort', 'musicgen-large'
        item.save()
        evaluation.evaluate(SURFACE, item)
        rows = ResultEvaluation.objects.filter(object_id=item.pk, app=SURFACE)
        self.assertEqual(2, rows.count(), 'one row per metric, whatever the number of measures')
        self.assertEqual({'composer:musicgen-large'}, set(rows.values_list('model_key', flat=True)))
        self.assertEqual(0.0, rows.get(metric='wer').value)

    def test_a_version_is_measured_for_itself_and_the_kept_measure_stays_the_card_s(self):
        """2026-12-03 : the stored measure is the present result's. A version shown in the viewer is
        measured when asked, against the card's reference, and writes nothing."""
        import copy
        from wama.common.models import ResultEvaluation
        item = self._item('autre chose')
        evaluation.attach_reference(SURFACE, [item], self._upload('le chat dort'))
        kept = list(ResultEvaluation.objects.values_list('metric', 'value', 'measured_at'))
        version = copy.copy(item)
        version.prompt, version.model = 'le chat dort', 'composer:musicgen-large'
        view = evaluation.version_evaluation(SURFACE, version)
        self.assertEqual((0.0, 'composer:musicgen-large'), (view['metrics'][0]['value'], view['model_key']))
        self.assertEqual(kept, list(ResultEvaluation.objects.values_list('metric', 'value', 'measured_at')))
        version.prompt = ''
        self.assertIsNone(evaluation.version_evaluation(SURFACE, version))

    def test_no_result_yet_means_no_measure(self):
        item = self._item(prompt='')
        evaluation.attach_reference(SURFACE, [item], self._upload('texte'))
        self.assertTrue(evaluation.item_evaluation(SURFACE, item)['pending'],
                        'the reference is there, the measure waits for a result')

    def test_an_undeclared_surface_measures_nothing(self):
        self.assertEqual([], evaluation.evaluate('surface_absente', self._item()))
        self.assertIsNone(evaluation.item_evaluation('surface_absente', self._item()))

    def test_an_unknown_metric_is_refused_at_declaration(self):
        with self.assertRaisesMessage(ValueError, 'bleu'):
            evaluation.register_evaluation(evaluation.EvaluationSpec(
                surface='x', reference_field='f', result_text=str, read_reference=_read_reference,
                model_key=str, metrics=('wer', 'bleu')))


def _turns(text):
    """« locuteur|début|fin|texte » par ligne — des segments, pour le témoin de diarisation."""
    segments = []
    for line in (text or '').splitlines():
        if line.strip():
            speaker, start, end, words = line.split('|')
            segments.append({'speaker_id': speaker, 'start_time': float(start),
                             'end_time': float(end), 'text': words})
    return segments


def _read_turns(path):
    with open(path, encoding='utf-8') as handle:
        return _turns(handle.read())


class SpeakerMetricsTest(_WitnessSurface):
    """cpWER et DER (2026-09-30) : rangés sous le modèle qui ATTRIBUE les locuteurs, et sans
    ligne quand la sortie n'est pas diarisée."""

    REFERENCE = 'A|0|3|le chat dort\nB|3|6|le chien court'

    def setUp(self):
        super().setUp()
        evaluation.register_evaluation(evaluation.EvaluationSpec(
            surface=SURFACE, reference_field='melody_reference',
            result_text=lambda item: ' '.join(s['text'] for s in _turns(item.prompt)) or None,
            read_reference=lambda path: (' '.join(s['text'] for s in _read_turns(path)), {}),
            model_key=lambda item: item.model, reference_extensions=('.txt',),
            metrics=('wer', 'cpwer', 'der'),
            result_segments=lambda item: _turns(item.prompt), read_reference_segments=_read_turns,
            segment_model_key=lambda item: 'diarizer:witness'))

    def test_speaker_measures_are_filed_under_the_diarizer_the_card_keeps_its_model(self):
        from wama.common.models import ResultEvaluation
        item = self._item('x|0|3|le chat dort\nx|3|6|le chien court')
        evaluation.attach_reference(SURFACE, [item], self._upload(self.REFERENCE))
        rows = {r.metric: r for r in ResultEvaluation.objects.filter(app=SURFACE, object_id=item.pk)}
        self.assertEqual(0.0, rows['wer'].value)
        self.assertEqual(('diarizer:witness', 'diar_v1'), (rows['cpwer'].model_key, rows['cpwer'].protocol))
        self.assertEqual(1.0, rows['cpwer'].value,
                         'the 3 words of B given to A: missed for B AND inserted for A')
        self.assertEqual(0.5, rows['der'].value)
        self.assertEqual('composer:musicgen-small', rows['der'].detail['result_model_key'])
        view = evaluation.item_evaluation(SURFACE, item)
        self.assertEqual('composer:musicgen-small', view['model_key'])
        summary = evaluation.batch_evaluation(SURFACE, [item])
        self.assertEqual('composer:musicgen-small', summary['models'][0]['model_key'])
        self.assertEqual(0.5, summary['models'][0]['rates']['der'])

    def test_the_best_version_is_measured_under_no_model_and_named_as_such(self):
        """2026-12-22 (marche 7, livrable 4) : the BEST VERSION of a card's variations has no producer,
        neither for its words nor for its speakers — its rows never feed the quality a model learns
        (`internal_quality` drops the empty key) ; the « Évaluation » face and the lot's line name it
        « Meilleure version ». Before, its speaker rows went under the diarizer of the card."""
        from unittest import mock
        from wama.common.models import ResultEvaluation
        from wama.common.services.fusion_process import FUSION_LABEL
        best = self._item('x|0|3|le chat dort\nx|3|6|le chien court')
        other = self._item('x|0|3|le chat dort\ny|3|6|le chien court', model='musicgen-large')
        with mock.patch.object(evaluation, 'best_versions', side_effect=lambda items: {
                i.pk for i in items if i is not None and i.pk == best.pk}):
            evaluation.attach_reference(SURFACE, [best, other], self._upload(self.REFERENCE))
            rows = ResultEvaluation.objects.filter(app=SURFACE, object_id=best.pk)
            self.assertEqual({('wer', ''), ('cpwer', ''), ('der', '')},
                             set(rows.values_list('metric', 'model_key')))
            self.assertEqual(FUSION_LABEL, evaluation.item_evaluation(SURFACE, best)['model_label'])
            summary = evaluation.batch_evaluation(SURFACE, [best, other])
            labels = {m['model_key']: m['model_label'] for m in summary['models']}
            self.assertEqual(FUSION_LABEL, labels.get(''), labels)
            self.assertEqual({'', 'composer:musicgen-large'}, set(labels))
        # Counter-proof : the same card, not a best version, keeps its model and its diarizer.
        evaluation.evaluate(SURFACE, best)
        self.assertEqual({('wer', 'composer:musicgen-small'), ('cpwer', 'diarizer:witness'),
                          ('der', 'diarizer:witness')},
                         set(ResultEvaluation.objects.filter(app=SURFACE, object_id=best.pk)
                             .values_list('metric', 'model_key')))

    def test_an_undiarized_result_has_no_speaker_rows_and_loses_the_old_ones(self):
        from wama.common.models import ResultEvaluation
        item = self._item('x|0|3|le chat dort\ny|3|6|le chien court')
        evaluation.attach_reference(SURFACE, [item], self._upload(self.REFERENCE))
        self.assertEqual(3, ResultEvaluation.objects.filter(app=SURFACE, object_id=item.pk).count())
        item.prompt = '|0|3|le chat dort\n|3|6|le chien court'
        item.save()
        evaluation.evaluate(SURFACE, item)
        self.assertEqual({'wer'}, set(ResultEvaluation.objects.filter(
            app=SURFACE, object_id=item.pk).values_list('metric', flat=True)))

    def test_a_speaker_metric_without_segment_readers_is_refused_at_declaration(self):
        with self.assertRaisesMessage(ValueError, 'cpwer'):
            evaluation.register_evaluation(evaluation.EvaluationSpec(
                surface='x', reference_field='f', result_text=str, read_reference=_read_reference,
                model_key=str, metrics=('wer', 'cpwer')))


class SpokenResultTest(_WitnessSurface):
    """2026-12-28 : a surface whose result is SPEECH (`EvaluationSpec.spoken`) also says what its word
    errors are made of, and its « cohérence » rate — kept in the detail of the WER, never a metric."""

    REFERENCE = 'euh le le chat dort sur le tapis'

    #: The same words with their times : « sur le tapis » is said while B speaks.
    TIMED = 'A|0|5|euh le le chat dort\nA|5|8|sur le tapis\nB|5|8|bonjour'

    def _measured(self, spoken=True, language='fr', items=None, timed=False):
        import dataclasses
        turns = dict(read_reference=lambda path: (' '.join(s['text'] for s in _read_turns(path)), {}),
                     read_reference_segments=_read_turns) if timed else {}
        evaluation.register_evaluation(dataclasses.replace(
            _spec(), spoken=spoken, language=lambda item: language, **turns))
        items = items or [self._item('le chat dort sous le tapis')]
        evaluation.attach_reference(SURFACE, items, self._upload(self.TIMED if timed else self.REFERENCE))
        return items

    def test_clear_speech_is_read_first_wherever_the_reference_allows_it(self):
        """2026-12-30, Fabien : « Ok pour tout » to « parole claire » put forward. A timed reference says
        who speaks over whom ; the setting « Fidélité » orders the two other rates."""
        import re
        from django.template.loader import render_to_string
        for fidelity, shown in (('verbatim', ['clear_speech', 'verbatim', 'coherence']),
                                ('coherence', ['clear_speech', 'coherence', 'verbatim'])):
            items = self._measured(items=[self._item('le chat court sous le tapis')], timed=True)
            items[0].fidelity = fidelity
            view = evaluation.item_evaluation(SURFACE, items[0])
            self.assertEqual(shown, [rate['fidelity'] for rate in view['front']])
            self.assertEqual(round(1 / 3, 4), view['front'][0]['value'], '« dort » ; « sur » is said over B')
            self.assertIn('Parole claire', evaluation.evaluation_text(view))
            summary = evaluation.batch_evaluation(SURFACE, items)
            self.assertEqual(('clear_speech', 33.3), (summary['front'], summary['models'][0]['clear_speech_percent']))
            line = render_to_string('common/_batch_evaluation_line.html', {'batch_info': {'evaluation': summary}})
            self.assertEqual(shown, re.findall(r'data-fidelity="(\w+)"', line), line)
        # A lot where one engine has no such rate is ordered as before, and still shows it where it is.
        from wama.common.models import ResultEvaluation
        cards = self._measured(items=[self._item(model='a'), self._item(model='b')], timed=True)
        row = ResultEvaluation.objects.get(app=SURFACE, object_id=cards[1].pk, metric='wer')
        row.detail['natures']['clear_speech'] = None
        row.save()
        summary = evaluation.batch_evaluation(SURFACE, cards)
        self.assertEqual('verbatim', summary['front'])
        self.assertEqual([['verbatim', 'coherence', 'clear_speech'], ['verbatim', 'coherence']],
                         sorted(([rate['fidelity'] for rate in m['shown']] for m in summary['models']), key=len, reverse=True))

    def test_unreadable_turns_cost_only_the_clear_speech_rate(self):
        import dataclasses
        items = self._measured(timed=True)

        def broken(_path):
            raise ValueError('turns')
        evaluation.register_evaluation(dataclasses.replace(
            evaluation.evaluation_spec(SURFACE), read_reference_segments=broken))
        with self.assertLogs('wama.common.services.result_evaluation', 'WARNING'):
            evaluation.evaluate(SURFACE, items[0])
        natures = evaluation.item_evaluation(SURFACE, items[0])['natures']
        self.assertEqual((None, True), (natures['clear_speech'], bool(natures['coherence'])))

    def test_the_wer_and_the_metrics_are_the_same_with_and_without(self):
        seen = []
        for spoken in (False, True):
            view = evaluation.item_evaluation(SURFACE, self._measured(spoken)[0])
            seen.append([(m['metric'], m['value'], m['errors'], m['protocol']) for m in view['metrics']])
            self.assertEqual(spoken, bool(view['natures']))
        self.assertEqual(seen[0], seen[1])
        self.assertEqual(['wer', 'cer'], [m[0] for m in seen[1]])

    def test_the_face_its_text_and_the_lot_say_both_rates(self):
        items = self._measured()
        view = evaluation.item_evaluation(SURFACE, items[0])
        self.assertEqual({'hesitation': 1, 'repetition': 1, 'link': 1},
                         {n['key']: n['errors'] for n in view['natures']['natures'] if n['errors']})
        self.assertEqual(round(1 / 6, 4), view['natures']['coherence']['rate'])
        said = evaluation.evaluation_text(view)
        self.assertLess(said.index('Verbatim (mot à mot) : 37.5 %'), said.index('Cohérence (le sens) : 16.7 %'), said)
        summary = evaluation.batch_evaluation(SURFACE, items)
        self.assertEqual((37.5, 16.7), (summary['models'][0]['primary_percent'],
                                        summary['models'][0]['coherence_percent']))
        from django.template.loader import render_to_string
        line = render_to_string('common/_batch_evaluation_line.html', {'batch_info': {'evaluation': summary}})
        self.assertIn('data-fidelity="coherence"', line)

    def test_the_rate_put_forward_is_the_one_the_cards_ask_for(self):
        """2026-12-28 (Fabien) : verbatim for an interview, coherence for everything else, « Auto »
        included, and the person's own choice first. It orders the line of the lot ; the metric it is
        measured by, and the spread, stay the verbatim's."""
        from types import SimpleNamespace
        from wama.common.manifests.builtin.dataset import fidelity_of
        asked = [(usage, own, fidelity_of(SimpleNamespace(usage=usage, fidelity=own)))
                 for usage, own in (('auto', 'auto'), ('interview', 'auto'), ('meeting', 'auto'),
                                    ('meeting', 'verbatim'), ('interview', 'coherence'), ('', ''))]
        self.assertEqual(['coherence', 'verbatim', 'coherence', 'verbatim', 'coherence', 'coherence'],
                         [found for *_asked, found in asked], asked)
        self.assertEqual('verbatim', fidelity_of(SimpleNamespace()), 'a card without the setting : as before')

        # The first says the sense and drops the hesitations ; the second is word for word, but one wrong word.
        faithful, exact = 'le chat dort sur le tapis', 'euh le le chat dort sur le tapir'
        cards = [self._item(faithful, model='sense'), self._item(exact, model='letter')]
        self._measured(items=cards)

        def lot(*fidelities):
            for card, fidelity in zip(cards, fidelities):
                card.fidelity = fidelity
            return evaluation.batch_evaluation(SURFACE, cards)
        self.assertEqual(('verbatim', ['composer:letter', 'composer:sense']),
                         (lot('verbatim', 'verbatim')['front'],
                          [m['model_key'] for m in lot('verbatim', 'verbatim')['models']]))
        self.assertEqual(('coherence', ['composer:sense', 'composer:letter']),
                         (lot('coherence', 'coherence')['front'],
                          [m['model_key'] for m in lot('coherence', 'coherence')['models']]))
        self.assertEqual('verbatim', lot('coherence', 'verbatim')['front'], 'cards that disagree : the strict one')
        for fidelity in ('verbatim', 'coherence'):
            cards[0].fidelity = fidelity
            view = evaluation.item_evaluation(SURFACE, cards[0])
            self.assertEqual(fidelity, view['front'][0]['fidelity'])
            self.assertEqual({'verbatim': 0.25, 'coherence': 0.0},
                             {rate['fidelity']: rate['value'] for rate in view['front']})
            self.assertEqual(['wer', 'cer'], [m['metric'] for m in view['metrics']], 'the metrics keep their order')

    def test_the_line_of_the_lot_shows_the_asked_rate_first_and_the_other_beside(self):
        from django.template.loader import render_to_string
        import re
        for fidelity, shown in (('verbatim', ['verbatim', 'coherence']), ('coherence', ['coherence', 'verbatim'])):
            items = self._measured(items=[self._item('le chat dort sous le tapis')])
            items[0].fidelity = fidelity
            line = render_to_string('common/_batch_evaluation_line.html', {
                'batch_info': {'evaluation': evaluation.batch_evaluation(SURFACE, items)}})
            self.assertEqual(shown, re.findall(r'data-fidelity="(\w+)"', line)[:2], line)

    def test_the_foot_of_a_lot_concludes_on_the_rate_its_line_puts_first(self):
        """The foot says the best engine folded, the line says them all unfolded: whichever rate the evaluation puts
        first (three of them since 2026-12-30), both read the same figures."""
        import re
        from types import SimpleNamespace
        from django.template.loader import render_to_string
        from wama.common.services.batch_identity import foot_of
        fronts = set()
        for timed, fidelity in ((False, 'verbatim'), (False, 'coherence'), (True, 'verbatim')):
            cards = [self._item(text, model=model) for text, model in (
                ('le chat dort sur le tapis', 'sense'), ('euh le le chat dort sur le tapir', 'letter'))]
            items = self._measured(items=cards, timed=timed)
            for card in items:
                card.fidelity = fidelity
            measured = evaluation.batch_evaluation(SURFACE, items)
            fronts.add(measured['front'])
            line = render_to_string('common/_batch_evaluation_line.html', {'batch_info': {'evaluation': measured}})
            foot = foot_of({'derived_of': 1, 'evaluation': measured, 'items': [SimpleNamespace(elem=c) for c in items]})
            first = [float(said.replace(',', '.')) for said in re.findall(r'<strong data-fidelity[^>]*>([\d.,]+)', line)]
            with self.subTest(timed=timed, fidelity=fidelity):
                self.assertEqual(first, [foot['best']['percent'], *(o['percent'] for o in foot['others'])], line)
                self.assertEqual(measured['front_label'], foot['rate'])
        self.assertEqual({'verbatim', 'coherence', 'clear_speech'}, fronts, 'every rate has been put first once')

    def test_a_lot_with_one_element_that_has_no_coherence_shows_none(self):
        """A rate over part of the corpus would be read next to a WER over all of it."""
        from wama.common.models import ResultEvaluation
        items = self._measured(items=[self._item(), self._item()])
        self.assertIsNotNone(evaluation.batch_evaluation(SURFACE, items)['models'][0]['coherence_percent'])
        row = ResultEvaluation.objects.get(app=SURFACE, object_id=items[1].pk, metric='wer')
        row.detail.pop('natures')
        row.save()
        summary = evaluation.batch_evaluation(SURFACE, items)
        self.assertIsNone(summary['models'][0]['coherence_percent'])
        self.assertIsNotNone(summary['models'][0]['primary_percent'])

    def test_kept_measures_receive_their_natures_and_nothing_else_moves(self):
        """`measure_checks --natures` : a measure made before 2026-12-28 is completed, never redone."""
        from io import StringIO
        from unittest import mock
        from django.core.management import call_command
        from wama.common.models import ResultEvaluation
        from wama.common.utils.preview_registry import PreviewRegistry
        items = self._measured(items=[self._item(), self._item()])
        words = ResultEvaluation.objects.filter(app=SURFACE, metric='wer').order_by('object_id')
        for row in words:
            words.filter(pk=row.pk).update(detail={k: v for k, v in row.detail.items() if k != 'natures'})
        # The second card changed since its measure : its count no longer matches, it is left alone.
        type(items[1]).objects.filter(pk=items[1].pk).update(prompt='le chat')
        kept = list(ResultEvaluation.objects.order_by('pk').values_list('pk', 'value', 'measured_at', 'model_key'))
        out = StringIO()
        with mock.patch.object(PreviewRegistry, 'get_model', return_value=type(items[0])):
            call_command('measure_checks', '--natures', '--app', SURFACE, stdout=out)
            self.assertFalse(any('natures' in r.detail for r in words.all()), 'without --apply : counted only')
            call_command('measure_checks', '--natures', '--app', SURFACE, '--apply', stdout=out)
            call_command('measure_checks', '--natures', '--app', SURFACE, '--apply', stdout=out)
        self.assertEqual([True, False], ['natures' in r.detail for r in words.all()])
        self.assertEqual(kept, list(ResultEvaluation.objects.order_by('pk').values_list(
            'pk', 'value', 'measured_at', 'model_key')))
        self.assertIn('1 déjà complète(s)', out.getvalue().splitlines()[-1])
        self.assertIn('1 à remesurer', out.getvalue().splitlines()[0])

    def test_a_language_without_vocabulary_keeps_its_wer_alone(self):
        items = self._measured(language='nl')
        items[0].fidelity = 'coherence'
        view = evaluation.item_evaluation(SURFACE, items[0])
        self.assertIsNone(view['natures'])
        self.assertIsNone(view['front'], 'one rate only : nothing to put forward')
        self.assertEqual('verbatim', evaluation.batch_evaluation(SURFACE, items)['front'])
        self.assertIsNotNone(view['metrics'][0]['value'])

    def test_the_common_renderer_draws_the_natures(self):
        """`WamaEvaluation.renderItem` in V8, on the SERVED file."""
        import json
        from pathlib import Path
        from django.conf import settings
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        engine.eval('var window = {};' + (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                                          / 'wama-evaluation.js').read_text(encoding='utf-8'))
        view = evaluation.item_evaluation(SURFACE, self._measured()[0])

        def drawn(measure):
            return json.loads(engine.eval(
                'var c = {innerHTML: "", querySelectorAll: function () { return []; }};'
                'window.WamaEvaluation.renderItem(c, %s); JSON.stringify(c.innerHTML)' % json.dumps(measure)))
        html = drawn(view)
        self.assertIn('data-nature="hesitation"', html)
        self.assertIn('16.7 %', html)
        self.assertNotIn('data-nature', drawn({**view, 'natures': None}))
        # One rate per nature, and what each derived rate counts of it (2026-12-30).
        import re
        timed = drawn(evaluation.item_evaluation(SURFACE, self._measured(
            items=[self._item('le chat court sous le tapis')], timed=True)[0]))

        def row(html, nature):
            return re.findall(r'>([^<]*)</td>', re.search(rf'<tr data-nature="{nature}">(.*?)</tr>', html).group(1))[1:]
        self.assertEqual(['1', '11.1 %', '1', '0', '0', '—', '—'], row(timed, 'hesitation'))
        self.assertEqual(['1', '11.1 %', '0', '0', '1', '0', '1'], row(timed, 'link'), '« sur » is said over B')
        self.assertEqual(['55.6 %', '33.3 %', '42.9 %'], re.findall(r'>([\d.]+ %)</td>', timed.split('<tfoot>')[1]))
        # A measure kept from before those rates still draws its lines, without their columns.
        old = {**view, 'natures': {**view['natures'], 'natures': [
            {k: v for k, v in n.items() if k not in ('counted_in', 'overlapped', 'rate')} for n in view['natures']['natures']]}}
        self.assertIn('data-nature="hesitation"', drawn(old))
        self.assertNotIn('data-rate', drawn(old))
        # Two rates, the asked one first ; the errors under the common terms, their own words on hover.
        self.assertLess(html.index('data-fidelity="verbatim"'), html.index('data-fidelity="coherence"'))
        asked = drawn({**view, 'front': list(reversed(view['front']))})
        self.assertLess(asked.index('data-fidelity="coherence"'), asked.index('data-fidelity="verbatim"'))
        self.assertNotIn('data-fidelity', drawn({**view, 'front': None}))
        self.assertIn('Faux négatifs', html)
        self.assertIn('data-outcome="false_negative" title="mots oubliés', html)


class CommonOutcomesTest(SimpleTestCase):
    """2026-12-28 (Fabien : « ce qui est général à tout process sont les vrais/faux positifs/négatifs. On
    spécialise par app et avec les usages ») — `catalog/outcomes` READS the counts each measure already
    keeps, by its unit, and says them in the same four terms."""

    def test_every_measure_of_text_and_speakers_is_said_in_the_common_terms(self):
        from wama.common.catalog.outcomes import outcomes
        from wama.common.services.diarization_metrics import DiarizationRate
        from wama.common.services.text_metrics import word_error_rate
        words = outcomes(word_error_rate('le chat dort sur le tapis', 'le chien dort le tapis rouge').as_dict())
        self.assertEqual((4, 1, 1, 1, None), tuple(words[k] for k in (
            'true_positive', 'false_negative', 'false_positive', 'confusion', 'true_negative')))
        self.assertEqual((0.6667, 0.6667), (words['precision'], words['recall']))
        speech = outcomes(DiarizationRate(unit='second', rate=0.6, missed=2.0, false_alarm=1.0, confusion=3.0,
                                          reference_length=10.0, collar=0.0).as_dict())
        self.assertEqual((5.0, 2.0, 1.0, 3.0, ' s'), tuple(speech[k] for k in (
            'true_positive', 'false_negative', 'false_positive', 'confusion', 'symbol')))

    def test_a_result_without_text_is_said_in_the_same_terms(self):
        """Boxes against a truth, as the detection bench keeps them : no text anywhere."""
        from wama.common.catalog.outcomes import outcomes, words_of
        found = outcomes({'unit': 'object', 'errors': 3, 'false_positives': 2, 'reference_length': 10})
        self.assertEqual((7, 3, 2, 0), tuple(found[k] for k in (
            'true_positive', 'false_negative', 'false_positive', 'confusion')))
        self.assertEqual((round(7 / 9, 4), 0.7), (found['precision'], found['recall']))
        self.assertIn('objets', words_of('object')['false_negative'])

    def test_what_a_measure_does_not_count_is_never_invented(self):
        from wama.common.catalog.outcomes import outcomes, words_of
        self.assertIsNone(outcomes(None))
        self.assertIsNone(outcomes({'unit': 'word', 'errors': 1, 'reference_length': 10}), 'counts missing')
        self.assertIsNone(outcomes({'unit': 'unknown', 'reference_length': 10}))
        self.assertEqual({}, words_of('unknown'))


class ReferenceFileTest(_WitnessSurface):

    def test_one_reference_for_a_whole_batch_is_stored_ONCE(self):
        items = [self._item(), self._item(model='musicgen-large')]
        report = evaluation.attach_reference(SURFACE, items, self._upload('le chat dort'))
        for item in items:
            item.refresh_from_db()
        self.assertEqual(1, len({i.melody_reference.name for i in items}))
        self.assertEqual({'reference_name': 'reference.txt', 'targets': 2, 'measured': 2}, report)

    def test_the_shared_file_survives_until_its_LAST_holder_lets_go(self):
        a, b = self._item(), self._item()
        evaluation.attach_reference(SURFACE, [a, b], self._upload('le chat dort'))
        a.refresh_from_db()
        path = a.melody_reference.path
        evaluation.detach_reference(SURFACE, [a])
        self.assertTrue(os.path.exists(path), 'b still designates the file')
        b.refresh_from_db()
        evaluation.detach_reference(SURFACE, [b])
        self.assertFalse(os.path.exists(path), 'nobody designates it any more')
        self.assertIsNone(evaluation.item_evaluation(SURFACE, b))

    def _family(self):
        """A source, two VARIATIONS of it and a PART of it (a separated stem) — no fusion run."""
        source = self._item('le chat dort', model='musicgen-small')
        variations = [self._item('le chat dort', model=model, derived_from=source,
                                 derived_role=f'variation:composer:{model}')
                      for model in ('musicgen-small', 'musicgen-large')]
        part = self._item('le chat', derived_from=source, derived_role='drums')
        return source, variations, part

    def test_a_reference_goes_to_the_whole_family_of_a_plan_and_leaves_with_it(self):
        """2026-12-22 (marche 7, livrable 4) : one input, one truth — a reference put on the source, on
        one variation or on the lot of the family reaches the source AND every variation, and leaves
        them all together ; a part of the source (another nature of derived card) is never touched,
        nor a lot of doubles (the evaluation lots of `asr_eval_corpus`)."""
        source, variations, part = self._family()
        for put_on in ([variations[1]], [source], variations):
            with self.subTest(put_on=[c.derived_role or 'source' for c in put_on]):
                report = evaluation.attach_reference(SURFACE, put_on, self._upload('le chat dort'))
                self.assertEqual(3, report['targets'])
                held = {c.pk: type(c).objects.get(pk=c.pk).melody_reference.name
                        for c in [source, *variations, part]}
                self.assertEqual(1, len({held[c.pk] for c in [source, *variations]}), held)
                self.assertTrue(held[source.pk])
                self.assertFalse(held[part.pk], 'a part is not a version of the same truth')
                evaluation.detach_reference(SURFACE, [put_on[0]])
                self.assertFalse(any(type(c).objects.get(pk=c.pk).melody_reference.name
                                     for c in [source, *variations]))
        doubles = [self._item(), self._item(model='musicgen-large')]
        self.assertEqual(doubles, evaluation.reference_family(doubles), 'a lot of doubles stays itself')

    def test_the_lot_of_variations_is_compared_with_its_source_and_no_other_lot_is(self):
        """The best version sits in the line of its variations' lot (`batch_evaluation`) ; a lot that
        is not the variations of ONE source is read as it is."""
        source, variations, part = self._family()
        self.assertEqual([*variations, source], evaluation.with_family_source(variations))
        self.assertEqual([variations[0], part], evaluation.with_family_source([variations[0], part]))
        doubles = [self._item(), self._item()]
        self.assertEqual(doubles, evaluation.with_family_source(doubles))
        evaluation.attach_reference(SURFACE, [source], self._upload('le chat dort'))
        self.assertEqual(3, evaluation.batch_evaluation(SURFACE, variations)['evaluated_items'])

    def test_an_unread_format_is_refused_by_name(self):
        with self.assertRaisesMessage(evaluation.ReferenceRefused, '.pdf'):
            evaluation.attach_reference(SURFACE, [self._item()],
                                        self._upload('x', name='reference.pdf'))

    def test_an_unreadable_reference_is_refused_AND_left_nowhere(self):
        item = self._item()
        with self.assertRaisesMessage(evaluation.ReferenceRefused, 'illisible'):
            evaluation.attach_reference(SURFACE, [item], self._upload('ILLISIBLE'))
        item.refresh_from_db()
        self.assertFalse(item.melody_reference.name)


class BatchComparisonTest(_WitnessSurface):

    def test_the_corpus_rate_weighs_every_word_not_every_item(self):
        """3 errors on 3 words and 0 on 97: 3 %, not the 50 % a mean of rates would say."""
        short = self._item('x y z', model='a')
        long = self._item(' '.join(['mot'] * 97), model='a')
        evaluation.attach_reference(SURFACE, [short], self._upload('a b c'))
        evaluation.attach_reference(SURFACE, [long], self._upload(' '.join(['mot'] * 97)))
        summary = evaluation.batch_evaluation(SURFACE, [short, long])
        self.assertEqual(0.03, summary['models'][0]['rates']['wer'])

    def test_models_are_ranked_and_the_comparison_says_when_it_is_fair(self):
        good = self._item('le chat dort', model='bon')
        bad = self._item('le chien court', model='moins_bon')
        evaluation.attach_reference(SURFACE, [good, bad], self._upload('le chat dort'))
        summary = evaluation.batch_evaluation(SURFACE, [good, bad])
        self.assertEqual(['composer:bon', 'composer:moins_bon'],
                         [m['model_key'] for m in summary['models']])
        self.assertTrue(summary['comparable'])
        other = self._item('le chat', model='autre')
        evaluation.attach_reference(SURFACE, [other], self._upload('autre référence'))
        self.assertFalse(evaluation.batch_evaluation(SURFACE, [good, bad, other])['comparable'],
                         'different references: ranking them would compare different corpora')

    def _relaunch(self, item, prompt, conditions=None, carried=False, **settings):
        """One more pass of the witness card: its result, its measure, its revision — as the skeleton does."""
        from unittest import mock

        from wama.common.services.revisions import record_revision
        item.prompt = prompt
        for name, value in settings.items():
            setattr(item, name, value)
        item.save()
        with mock.patch('wama.common.services.revisions._conditions', return_value=conditions):
            measures = evaluation.measured(evaluation.evaluate(SURFACE, item))
            record_revision(SURFACE, item, output_fields=['prompt'], working=True, settings=settings,
                            measures={k: {**m, 'carried': True} for k, m in measures.items()} if carried
                            else measures)

    def _spread_of(self, items):
        return evaluation.batch_evaluation(SURFACE, items)['models'][0]['spread']

    def test_the_rate_is_the_last_pass_and_the_spread_says_how_much_it_moves(self):
        """Decision of 2026-12-02: the line shows the LAST pass; a range from two passes, a standard
        deviation from three; only passes that ask the same thing of the same model count."""
        here = {'hardware': 'A'}
        item = self._item('un b c d')
        self._relaunch(item, 'un b c d', here, duration=10)
        evaluation.attach_reference(SURFACE, [item], self._upload('a b c d'))      # the pass receives its measure
        self.assertIsNone(self._spread_of([item]), 'a single pass has no spread')

        self._relaunch(item, 'un deux c d', here, duration=10)
        summary = evaluation.batch_evaluation(SURFACE, [item])
        self.assertEqual(50.0, summary['models'][0]['primary_percent'], 'the last pass')
        self.assertEqual({'passes': 2, 'low': 25.0, 'high': 50.0, 'deviation': None, 'same_conditions': True},
                         self._spread_of([item]))
        self._relaunch(item, 'a b c d', {'hardware': 'B'}, duration=10)
        self.assertEqual({'passes': 3, 'low': 0.0, 'high': 50.0, 'deviation': 25.0, 'same_conditions': False},
                         self._spread_of([item]))

        # The same result measured again (only a summary was replayed): no pass of the model.
        self._relaunch(item, 'a b c d', here, carried=True, duration=10)
        self.assertEqual(3, self._spread_of([item])['passes'])

        # A card of the same configuration that ran once: the corpus was measured once.
        once = self._item('a b c d')
        evaluation.attach_reference(SURFACE, [once], self._upload('a b c d'))
        self.assertIsNone(self._spread_of([item, once]))
        # Other settings, then another reference: passes of something else.
        self._relaunch(item, 'un b c d', here, duration=20)
        self.assertIsNone(self._spread_of([item]))
        self._relaunch(item, 'un b c d', here, duration=20)
        self.assertEqual(2, self._spread_of([item])['passes'])
        evaluation.attach_reference(SURFACE, [item], self._upload('a b c'))
        self.assertIsNone(self._spread_of([item]))

    def test_the_line_of_the_batch_writes_the_spread_only_where_there_is_one(self):
        from django.template.loader import render_to_string
        model = {'model_label': 'M', 'items': 1, 'primary_percent': 12.3, 'spread': None}
        page = lambda **over: render_to_string('common/_batch_evaluation_line.html', {'batch_info': {'evaluation': {
            'primary': 'wer', 'primary_label': 'WER', 'comparable': True, 'evaluated_items': 1, 'total_items': 1,
            'models': [{**model, **over}]}}})
        self.assertNotIn('passages', page())
        shown = page(spread={'passes': 3, 'low': 11.8, 'high': 12.9, 'deviation': 0.6, 'same_conditions': False})
        self.assertIn('3 passages</span>', shown)
        self.assertIn('conditions différentes', shown)

    def test_the_conditions_of_a_pass_are_read_where_they_are_declared(self):
        """Machine, engine libraries, quantization — the pass of a remote model, or without any, has none."""
        from types import SimpleNamespace
        from unittest import mock

        from wama.common.services.pass_conditions import conditions_of
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='composer:witness', name='W', extra_info={'quantization': 'Q8_0'})
        with mock.patch('wama.common.backends.manager.backend_for_key',
                        return_value=SimpleNamespace(REQUIRED_PACKAGES=['django', 'not_installed_here'])):
            found = conditions_of(['composer:witness', ''])
        import django
        self.assertEqual({'django': django.__version__}, {k: v for k, v in found['libraries'].items()})
        self.assertEqual({'composer:witness': 'Q8_0'}, found['quantization'])
        self.assertTrue(found['hardware'])
        with mock.patch('wama.model_manager.services.cloud_models.is_cloud_key', return_value=True):
            self.assertEqual({}, conditions_of(['albert:witness']))
        self.assertEqual({}, conditions_of([]))

    def test_a_batch_without_any_measure_has_no_summary(self):
        self.assertIsNone(evaluation.batch_evaluation(SURFACE, [self._item()]))


class EndpointTest(_WitnessSurface):

    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def _url(self, nature, pk, surface=SURFACE):
        return f'/common/api/result-reference/{surface}/{nature}/{pk}/'

    def test_an_element_receives_reads_and_loses_its_reference(self):
        item = self._item('le chat dort')
        posted = self.client.post(self._url('element', item.pk),
                                  {'file': self._upload('le chat dort')}).json()
        self.assertTrue(posted['ok'])
        self.assertEqual(0.0, posted['item']['metrics'][0]['value'])
        self.assertEqual('reference.txt', self.client.get(self._url('element', item.pk))
                         .json()['item']['reference_name'])
        removed = self.client.post(self._url('element', item.pk), {'action': 'remove'}).json()
        self.assertEqual((1, None), (removed['removed'], removed['item']))

    def test_a_batch_reference_reaches_every_element_and_returns_the_comparison(self):
        from wama.composer.models import ComposerBatch, ComposerBatchItem
        batch = ComposerBatch.objects.create(user=self.user)
        for row, model in enumerate(('a', 'b')):
            ComposerBatchItem.objects.create(batch=batch, row_index=row,
                                             generation=self._item('le chat dort', model=model))
        posted = self.client.post(self._url('lot', batch.pk),
                                  {'file': self._upload('le chat dort')}).json()
        self.assertEqual(2, posted['targets'])
        self.assertEqual(2, len(posted['batch']['models']))

    def test_a_refusal_is_said(self):
        item = self._item()
        answer = self.client.post(self._url('element', item.pk),
                                  {'file': self._upload('x', name='r.pdf')})
        self.assertEqual(400, answer.status_code)
        self.assertIn('.pdf', answer.json()['reason'])

    def test_a_surface_that_does_not_evaluate_and_a_foreign_item_are_404(self):
        item = self._item()
        self.assertEqual(404, self.client.get(self._url('element', item.pk, 'reader')).status_code)
        stranger = User.objects.create_user('evaluation_stranger', password='x')
        self.client.force_login(stranger)
        self.assertEqual(404, self.client.get(self._url('element', item.pk)).status_code)


class InterfaceTest(_WitnessSurface):
    """The gesture, the batch line and the queue data — shown only where an evaluation exists."""

    def test_the_queue_offers_the_gesture_only_for_an_evaluable_surface(self):
        from wama.common.templatetags.wama_actions import queue_dnd_attrs
        evaluable = str(queue_dnd_attrs(SURFACE))
        self.assertIn(f'data-result-reference-url="/common/api/result-reference/{SURFACE}/element/0/"',
                      evaluable)
        self.assertIn('data-result-reference-accept=".txt"', evaluable)
        self.assertNotIn('data-result-reference', str(queue_dnd_attrs('reader')))

    def test_the_queue_rows_carry_the_batch_comparison(self):
        from wama.common.utils.batch_common import build_batches_list
        from wama.composer.models import ComposerBatch, ComposerBatchItem
        batch = ComposerBatch.objects.create(user=self.user)
        item = self._item('le chat dort')
        ComposerBatchItem.objects.create(batch=batch, generation=item)
        evaluation.attach_reference(SURFACE, [item], self._upload('le chat dort'))
        rows = build_batches_list(self.user, batch_model=ComposerBatch, work_attr='generation')
        self.assertEqual(0.0, rows[0]['evaluation']['models'][0]['primary_percent'])
        # A measured lot can be repeated (lot scheduler, marche 5) : the row carries what the gesture
        # reads — the bound of the route ▶ and the kept-versions limit of the OWNER (None when its
        # cards carry no versions) —, never a copy written in the menu.
        from wama.common.services import revisions
        from wama.common.utils.process_control import MAX_PASSES
        self.assertEqual(MAX_PASSES, rows[0]['max_passes'])
        self.assertEqual(revisions.kept_versions_limit(self.user)
                         if revisions.carries_versions(type(item)) else None,
                         rows[0]['kept_versions'])

    def test_the_mother_card_shows_the_line_only_when_the_batch_is_measured(self):
        from django.template.loader import render_to_string
        from wama.composer.models import ComposerBatch
        batch = ComposerBatch.objects.create(user=self.user)
        base = {'obj': batch, 'items': [], 'success_count': 0, 'running_count': 0,
                'failure_count': 0, 'has_success': False}
        silent = render_to_string('common/_batch_card.html', {'batch_info': {**base, 'evaluation': None}})
        self.assertNotIn('wama-batch-evaluation', silent)
        self.assertNotIn('data-max-passes', silent, 'an unmeasured lot offers no repetition')
        self.assertNotIn('data-kept-versions', silent)
        repeatable = render_to_string('common/_batch_card.html', {'batch_info': {
            **base, 'evaluation': None, 'max_passes': 10, 'kept_versions': 0}})
        self.assertIn('data-max-passes="10"', repeatable)
        self.assertIn('data-kept-versions="0"', repeatable, '0 = no limit, still said')
        measured = {'primary': 'wer', 'primary_label': 'WER', 'comparable': False,
                    'evaluated_items': 2, 'total_items': 3,
                    'models': [{'model_label': 'Whisper', 'items': 1, 'primary_percent': 12.3},
                               {'model_label': 'Qwen', 'items': 1, 'primary_percent': 20.0}]}
        html = render_to_string('common/_batch_card.html',
                                {'batch_info': {**base, 'evaluation': measured}})
        self.assertIn('Whisper', html)
        self.assertIn('2/3 mesuré', html)
        self.assertIn('références différentes', html,
                      'a ranking across different references must say so')
        self.assertNotIn('is-best', html, 'no « best » crowned on an unfair comparison')


@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                                       'LOCATION': 'agreement-tests'}})
class AgreementWithoutReferenceTest(_WitnessSurface):
    """Lot SANS référence (M1/M6) : the witness compares prompts, one « input » per `duration`."""

    def setUp(self):
        super().setUp()
        from django.core.cache import cache
        from wama.common.services.divergence import divergence_texte
        cache.clear()
        self.calls = 0

        def disagreement(a, b):
            self.calls += 1
            return divergence_texte(a.prompt, b.prompt)

        evaluation.register_evaluation(evaluation.EvaluationSpec(
            surface=SURFACE, reference_field='melody_reference',
            result_text=lambda item: item.prompt or None, read_reference=_read_reference,
            model_key=lambda item: item.model, reference_extensions=('.txt',),
            input_identity=lambda item: f'input-{item.duration}', disagreement=disagreement))

    def test_two_engines_on_one_input_share_one_disagreement_and_nobody_wins(self):
        a = self._item('le chat dort sur le tapis', model='a')
        b = self._item('le chien dort sur le tapis', model='b')
        group = evaluation.batch_agreement(SURFACE, [a, b])['groups'][0]
        self.assertEqual(1, len({e['isolation'] for e in group['engines']}))
        self.assertIsNone(group['most_isolated'], 'two engines: no one can be « the odd one »')
        self.assertEqual((1, 1), (group['pairs'], group['comparable_pairs']))

    def test_from_three_engines_the_most_ISOLATED_is_signalled(self):
        items = [self._item('le chat dort sur le tapis', model='a'),
                 self._item('le chat dort sur le tapis rouge', model='b'),
                 self._item('rien à voir du tout ici', model='c')]
        group = evaluation.batch_agreement(SURFACE, items)['groups'][0]
        self.assertEqual(items[2].pk, group['most_isolated'])
        self.assertEqual('composer:c', group['engines'][-1]['model_key'], 'most isolated last')

    def test_different_inputs_form_no_group_and_cost_nothing(self):
        self.assertIsNone(evaluation.batch_agreement(SURFACE, [
            self._item('a', model='a'), self._item('b', model='b', duration=99)]))

    def test_the_agreement_is_cached_until_a_result_changes(self):
        a, b = self._item('le chat dort', model='a'), self._item('le chien dort', model='b')
        evaluation.batch_agreement(SURFACE, [a, b])
        evaluation.batch_agreement(SURFACE, [a, b])
        self.assertEqual(1, self.calls, 'second render must read the cache')
        b.prompt = 'le chat dort'
        b.save()
        self.assertEqual(0.0, evaluation.batch_agreement(SURFACE, [a, b])['groups'][0]
                         ['engines'][0]['isolation'])
        self.assertEqual(2, self.calls, 'a changed result changes the fingerprint')

    def test_the_queue_shows_the_agreement_only_without_a_reference(self):
        from wama.common.utils.batch_common import build_batches_list
        from wama.composer.models import ComposerBatch, ComposerBatchItem
        batch = ComposerBatch.objects.create(user=self.user)
        a, b = self._item('le chat dort', model='a'), self._item('le chien dort', model='b')
        for row, item in enumerate((a, b)):
            ComposerBatchItem.objects.create(batch=batch, generation=item, row_index=row)
        row = build_batches_list(self.user, batch_model=ComposerBatch, work_attr='generation')[0]
        self.assertIsNotNone(row['agreement'])
        evaluation.attach_reference(SURFACE, [a, b], self._upload('le chat dort'))
        row = build_batches_list(self.user, batch_model=ComposerBatch, work_attr='generation')[0]
        self.assertIsNotNone(row['evaluation'])
        self.assertIsNone(row['agreement'], 'with a reference, the measure speaks, not the agreement')

    def test_an_engine_put_aside_concludes_nothing_wherever_the_lot_is_read(self):
        """Fresh reviewer, 2026-12-31: only a lot filed under its source left its deactivated cards out, and only for
        the page. One rule (`batch_common.lot_measures`), three doors: the queue, the state read by the assistant
        (`_batch_measures`), the reference of the lot ; for the measure and for the agreement alike."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from django.urls import reverse
        from wama import tool_api
        from wama.common.services import card_activity
        from wama.common.utils.batch_common import build_batches_list
        from wama.composer.models import ComposerBatch, ComposerBatchItem
        self.client.force_login(self.user)

        def lot(*cards):
            batch = ComposerBatch.objects.create(user=self.user)
            for row, card in enumerate(cards):
                ComposerBatchItem.objects.create(batch=batch, generation=card, row_index=row)
            return batch

        def queue():
            return {row['obj'].pk: row for row in build_batches_list(
                self.user, batch_model=ComposerBatch, work_attr='generation')}

        def engines(measured):
            return [m['model_key'] for m in (measured or {}).get('models') or ()]
        cards = [self._item(text, model=name) for text, name in (
            ('le chat dort', 'a'), ('le chien dort', 'b'), ('le loup court', 'c'))]
        batch = lot(*cards)
        self.assertEqual(3, len(queue()[batch.pk]['agreement']['groups'][0]['engines']))
        card_activity.set_active(cards[0], False, user=self.user)
        self.assertEqual(2, len(queue()[batch.pk]['agreement']['groups'][0]['engines']))
        evaluation.attach_reference(SURFACE, cards, self._upload('le chat dort'))
        kept = ['composer:b', 'composer:c']
        told = tool_api._batch_measures(SURFACE, {'items': [{'id': card.pk} for card in cards]})
        state = self.client.get(reverse('common:api_result_reference', args=[SURFACE, 'lot', batch.pk])).json()
        self.assertEqual([kept] * 3, [engines(queue()[batch.pk]['evaluation']), engines(told['evaluation']),
                                      engines(state['batch'])], 'the best engine is put aside')
        # Read once for the page: another lot costs its own measure, never one more reading of what is put aside.
        lot(self._item('le chat dort', model='d'))
        with CaptureQueriesContext(connection) as seen:
            queue()
        self.assertEqual(1, sum('common_batchactivity' in q['sql'].lower() for q in seen.captured_queries))

    def test_a_failing_declaration_never_takes_the_queue_down(self):
        from wama.common.utils.batch_common import build_batches_list
        from wama.composer.models import ComposerBatch, ComposerBatchItem

        def broken(item):
            raise RuntimeError('declaration en panne')
        evaluation.register_evaluation(evaluation.EvaluationSpec(
            surface=SURFACE, reference_field='melody_reference', result_text=broken,
            read_reference=_read_reference, model_key=str, input_identity=broken,
            disagreement=lambda a, b: 0.0))
        batch = ComposerBatch.objects.create(user=self.user)
        ComposerBatchItem.objects.create(batch=batch, generation=self._item())
        row = build_batches_list(self.user, batch_model=ComposerBatch, work_attr='generation')[0]
        self.assertIsNone(row['agreement'])
        self.assertIsNone(row['evaluation'])


class CapabilityAndDeclarationGoTogetherTest(TestCase):
    """`has_reference_result` opens a port; `register_evaluation` reads what enters it. One
    without the other is a port that accepts a file nothing reads, or a reader nobody feeds."""

    # Real apps only: a sandbox twin copies its source's catalogue entry, and what its generator
    # does not yet emit is measured by its own grid (`sandbox_apps`), never by this suite.
    def test_every_app_declaring_the_capability_has_registered_its_evaluation(self):
        from wama.common.app_registry import APP_CATALOG
        from wama.common.sandbox import non_sandbox_apps
        apps = set(non_sandbox_apps(APP_CATALOG))
        declared = {a for a in apps if APP_CATALOG[a].get('has_reference_result')}
        registered = set(evaluation.evaluable_surfaces()) & apps
        self.assertEqual(declared, registered)

    def test_every_app_declaring_the_result_import_can_import(self):
        from wama.common.app_registry import APP_CATALOG
        from wama.common.sandbox import non_sandbox_apps
        apps = set(non_sandbox_apps(APP_CATALOG))
        declared = {a for a in apps if APP_CATALOG[a].get('has_result_import')}
        importing = {s for s in evaluation.evaluable_surfaces()
                     if evaluation.evaluation_spec(s).import_result is not None} & apps
        self.assertEqual(declared, importing)


class MeasuresWithoutReferenceTest(TestCase):
    """The measures WITHOUT a reference of a process output (2026-10-22, decision of Fabien: the
    (b) guard of `WAMA_QUALITE §9bis`) — DECLARED per process (`ProcessSpec.checks`), registered
    once (`register_check`), kept on the process LINE (never in `ResultEvaluation`, the measure
    against a truth), shown by the strip of processes AND by the « Évaluation » face. Witness:
    the transcriber, whose transcription declares `speech_coverage`."""

    TASK = 'launch-checks'

    def setUp(self):
        from wama.common.services import process_runs
        from wama.transcriber.models import Transcript
        self.tmp = tempfile.mkdtemp()
        media = override_settings(MEDIA_ROOT=self.tmp)
        media.enable()
        self.addCleanup(media.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.user = User.objects.create_user('checks_owner', password='x')
        self.item = Transcript.objects.create(user=self.user, status='SUCCESS', backend='auto',
                                              segments_json=[{'start_time': 0.0, 'end_time': 4.0,
                                                              'text': 'bonjour'}])
        self.item.audio.save('voix.wav', SimpleUploadedFile('voix.wav', b'RIFF0000WAVE'))
        process_runs.start(self.item, 'transcribe', process_key='transcriber', task_id=self.TASK)
        process_runs.succeed(self.item, 'transcribe', model_key='albert:whisper-large-v3')

    def _run(self, ratio=0.56, cloud=True, local='transcriber:whisper'):
        from unittest import mock
        measured = {'ratio': ratio, 'active_s': 100.0, 'covered_s': 100.0 * ratio, 'windows': 3,
                    'short': ratio < 0.75}
        with mock.patch('wama.common.utils.speech_activity.speech_coverage',
                        return_value=measured) as probe, \
                mock.patch('wama.model_manager.services.cloud_models.is_cloud_key',
                           side_effect=lambda key: cloud and str(key).startswith('albert:')), \
                mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                           return_value=local):
            written = evaluation.run_checks('transcriber', self.item, self.TASK)
        return written, probe

    def test_the_transcription_names_its_measure_and_the_registry_knows_it(self):
        from wama.transcriber.function_specs import PIPELINE
        self.assertEqual(('speech_coverage',), PIPELINE.spec('transcribe').checks)
        self.assertIn('speech_coverage', evaluation.CHECKS)

    def test_an_unknown_measure_is_refused_at_declaration(self):
        from wama.common.services.process_pipeline import AppPipeline, ProcessSpec
        with self.assertRaises(ValueError):
            AppPipeline('probe_checks', (ProcessSpec('a', checks=('no_such_measure',)),),
                        label='probe')

    def test_a_short_coverage_is_kept_on_its_line_with_the_local_engine_to_relaunch_with(self):
        from wama.common.services import process_runs
        written, probe = self._run()
        self.assertEqual(1, len(written))
        args = probe.call_args
        self.assertTrue(args.args[0].endswith('voix.wav'), 'it judges what the process HEARD')
        self.assertEqual([(0.0, 4.0)], args.args[1])
        (kept,) = process_runs.line(self.item, 'transcribe').output_summary['checks']
        self.assertEqual(('speech_coverage', True, 0.56), (kept['key'], kept['short'], kept['value']))
        self.assertIn('56 %', kept['message'])
        self.assertEqual({'field': 'backend', 'value': 'transcriber:whisper'},
                         {k: kept['suggest'][k] for k in ('field', 'value')},
                         'the model setting of the card, drawn locally')

    def test_under_the_card_cut_the_speech_is_measured_on_what_is_kept(self):
        """2026-12-01 (`ROUTE §10.7.14 ⑱`) : the card masks [1, 3] of a 6 s sound the
        transcription receives cut — a masked sentence is not lost text. The probe gets the kept
        duration (4 s), the segments placed on the kept axis, and a decoder of that axis. The
        ranges are the ones the PROCESS received (`media_cut.card_kept`, per port, on the
        source's duration), never recomputed from the heard file."""
        from unittest import mock
        from wama.transcriber.function_specs import PIPELINE
        self.item.segments_json = [{'start_time': 0.0, 'end_time': 2.0, 'text': 'a'},
                                   {'start_time': 3.5, 'end_time': 4.0, 'text': 'b'}]
        self.item.save(update_fields=['segments_json'])
        received = {'kept': [[0.0, 1.0], [3.0, 6.0]], 'duration': 6.0, 'kept_duration': 4.0}
        with mock.patch.object(type(PIPELINE), 'cut_of', return_value={'work_audio': [[1.0, 3.0]]}), \
                mock.patch('wama.common.utils.media_cut.card_kept',
                           return_value=received) as read:
            _written, probe = self._run()
        self.assertEqual('work_audio', read.call_args.args[1], 'read per port')
        args = probe.call_args
        self.assertEqual([[0.0, 1.0], [1.5, 2.0]], args.args[1])
        self.assertEqual(4.0, args.kwargs['duration_s'])
        self.assertTrue(callable(args.kwargs['decode']), 'the windows are read on the kept axis')

    def test_no_suggestion_when_the_output_came_from_a_local_engine_or_is_complete(self):
        from wama.common.services import process_runs
        self._run(cloud=False)
        (kept,) = process_runs.line(self.item, 'transcribe').output_summary['checks']
        self.assertNotIn('suggest', kept)
        self._run(ratio=0.92)
        (kept,) = process_runs.line(self.item, 'transcribe').output_summary['checks']
        self.assertEqual((False, None), (kept['short'], kept.get('suggest')))

    def test_a_line_of_another_launch_is_not_measured(self):
        from wama.common.services.process_runs import line
        from unittest import mock
        with mock.patch('wama.common.utils.speech_activity.speech_coverage') as probe:
            self.assertEqual([], evaluation.run_checks('transcriber', self.item, 'other-launch'))
        probe.assert_not_called()
        self.assertNotIn('checks', line(self.item, 'transcribe').output_summary or {})

    def test_the_strip_of_processes_says_it_and_offers_the_relaunch(self):
        from django.template.loader import render_to_string
        from wama.transcriber.function_specs import PIPELINE
        self._run()
        rows = PIPELINE.card_rows(self.item, 'albert:whisper-large-v3')
        row = next(r for r in rows if r['key'] == 'transcribe')
        self.assertTrue(row['checks'][0]['short'])
        html = render_to_string('common/_card_processes.html', {
            'processes': rows + [dict(row, key='other', checks=[])], 'card_id': self.item.pk,
            'settings_url': '/transcriber/settings/1/', 'elem': self.item})
        self.assertIn('wcv3-proc-check', html)
        self.assertIn('56 %', html)
        self.assertIn('data-value="transcriber:whisper"', html)
        self.assertIn('data-field="backend"', html)

    def test_a_finished_process_has_one_cycle_button_and_it_says_relaunch(self):
        """2026-10-28, card #2522 (Fabien) : « Transcription » terminée montrait un gros ↻
        « Relancer avec … » à côté de son ▶ « Lancer », resté ▶ quel que soit le statut — deux
        boutons de cycle sur la même étape. Le ▶ d'un process est LE bouton de cycle commun, qui
        suit le statut du process ; la suggestion garde son geste sous une autre icône.
        Contre-épreuve : un process jamais lancé garde son ▶."""
        import re
        from django.template.loader import render_to_string
        from wama.transcriber.function_specs import PIPELINE
        self._run()
        rows = PIPELINE.card_rows(self.item, 'albert:whisper-large-v3')
        row = next(r for r in rows if r['key'] == 'transcribe')
        html = render_to_string('common/_card_processes.html', {
            'processes': [row, dict(row, key='fresh', status='PENDING', checks=[])],
            'card_id': self.item.pk, 'settings_url': '/transcriber/settings/1/', 'elem': self.item})

        def strip(key):
            start = html.index(f'data-process="{key}"')
            following = re.search(r'<span class="wcv3-proc[" ]', html[start:])
            return html[start:start + following.start()] if following else html[start:]

        done = strip('transcribe')
        (cycle,) = re.findall(r'<button[^>]*wama-cycle-btn[^>]*>', done)
        self.assertIn('data-cycle-action="restart"', cycle)
        self.assertIn('data-process="transcribe"', cycle)
        self.assertEqual(1, done.count('fa-rotate-right'), 'the ↻ belongs to the cycle button only')
        self.assertIn('fa-wand-magic-sparkles', done)
        (fresh,) = re.findall(r'<button[^>]*wama-cycle-btn[^>]*>', strip('fresh'))
        self.assertIn('data-cycle-action="start"', fresh)
        self.assertIn('fa-play', strip('fresh'))

    def test_the_served_card_and_face_carry_it(self):
        """On the SERVED surfaces, not the partial: the card route renders the measure and its
        relaunch on the card's own settings route; the evaluation route returns it."""
        from django.urls import reverse
        from wama.common.services.nightly_tests import get_test_user
        self._run()
        self.item.user = get_test_user()      # un compte qui a accès à l'app
        self.item.save(update_fields=['user'])
        self.client.force_login(self.item.user)
        card = self.client.get(reverse('transcriber:card_html', args=[self.item.pk]))
        self.assertEqual(200, card.status_code)
        html = card.content.decode()
        self.assertIn('class="btn btn-sm btn-outline-warning wcv3-proc-suggest"', html)
        self.assertIn('data-settings-url="%s"' % reverse('transcriber:update_settings',
                                                         args=[self.item.pk]), html)
        face = self.client.get(f'/common/api/result-reference/transcriber/element/{self.item.pk}/')
        self.assertEqual('speech_coverage', face.json()['item']['checks'][0]['key'])

    def test_the_viewer_offers_the_evaluation_face_for_a_measure_alone(self):
        """The SERVED preview route: no reference on the element, a measure on its line — the
        « Évaluation » face is offered after the output and carries the measure."""
        self.client.force_login(self.user)
        url = f'/common/preview/transcriber/{self.item.pk}/'
        before = self.client.get(url).json()
        self.assertEqual([], before['sides']['after'], 'counter-proof: nothing measured, no face')
        self._run()
        sides = self.client.get(url).json()['sides']
        self.assertEqual(['evaluation'], [f['key'] for f in sides['after']])
        face = self.client.get(url + '?side=evaluation').json()
        self.assertEqual('evaluation', face['side'])
        self.assertEqual('speech_coverage', face['evaluation']['checks'][0]['key'])
        self.assertIn('56 %', face['content'])

    def test_the_evaluation_shows_it_even_without_a_reference(self):
        self._run()
        measure = evaluation.item_evaluation('transcriber', self.item)
        self.assertIsNotNone(measure, 'no reference, but a measure of the output: a face')
        self.assertEqual([], measure['metrics'])
        self.assertEqual('Transcription', measure['checks'][0]['process_label'])
        self.assertIn('56 %', evaluation.evaluation_text(measure))

    def test_counter_proof_nothing_measured_no_face(self):
        self.assertIsNone(evaluation.item_evaluation('transcriber', self.item))

    def test_the_declaration_travels_through_the_manifest_and_the_generator(self):
        from wama.common.manifests.codegen.pipeline_decl import process_specs
        from wama.transcriber.function_specs import PIPELINE
        graph = PIPELINE.graph()
        node = next(n for n in graph['nodes'] if n['id'] == 'transcribe')
        self.assertEqual(['speech_coverage'], node['process']['checks'])
        read = next(s for s in process_specs({'body': graph}) if s['key'] == 'transcribe')
        self.assertEqual(['speech_coverage'], read['checks'])

    def test_the_common_renderer_draws_the_measures_without_reference(self):
        """`WamaEvaluation.renderItem` in V8, on the SERVED file."""
        import json
        from pathlib import Path
        from django.conf import settings
        from py_mini_racer import MiniRacer
        served = Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js' / 'wama-evaluation.js'
        engine = MiniRacer()
        engine.eval('var window = {};' + served.read_text(encoding='utf-8'))
        check = {'process_label': 'Transcription', 'label': 'Parole transcrite', 'value': 0.56,
                 'short': True, 'message': '56 % seulement de la parole transcrite'}
        out = json.loads(engine.eval(
            'var c = {innerHTML: ""};'
            'var shown = window.WamaEvaluation.renderItem(c, %s);'
            'JSON.stringify({shown: shown, html: c.innerHTML})'
            % json.dumps({'metrics': [], 'pending': False, 'checks': [check]})))
        self.assertTrue(out['shown'])
        self.assertIn('Parole transcrite', out['html'])
        self.assertIn('fa-triangle-exclamation', out['html'])
        nothing = json.loads(engine.eval(
            'var d = {innerHTML: ""};'
            'JSON.stringify(window.WamaEvaluation.renderItem(d, {metrics: [], pending: false, checks: []}))'))
        self.assertFalse(nothing)
