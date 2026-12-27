"""Étage 3 — la mesure INTERNE d'un modèle, rabattue à la lecture (`services/internal_quality`).

Mesures SEMÉES directement dans `ResultEvaluation` : le calcul se juge sur des comptes connus,
pas sur ce que le parc a mesuré ce jour-là.
"""
from unittest import mock

from django.contrib.auth.models import User
from django.db import connection
from django.test import SimpleTestCase, TestCase
from django.test.utils import CaptureQueriesContext

from wama.common.models import ResultEvaluation
from wama.model_manager.services.internal_quality import internal_scores, scale_name


def _measure(object_id, model_key, errors, words, reference='ref-a', value=None, metric='wer'):
    return ResultEvaluation.objects.create(
        app='transcriber', object_type='Transcript', object_id=object_id, model_key=model_key,
        metric=metric, value=value if value is not None else (errors / words if words else None),
        direction='lower', protocol='text_v1', reference_sha256=reference,
        detail={'errors': errors, 'reference_length': words})


class InternalScoreTest(TestCase):

    def test_the_rate_is_the_CORPUS_rate_not_a_mean_of_rates(self):
        """3 errors on 3 words + 0 on 97: 3 %, not the 50 % a mean of rates would give."""
        _measure(1, 'transcriber:whisper', 3, 3)
        _measure(2, 'transcriber:whisper', 0, 97, reference='ref-b')
        scale = internal_scores()['transcriber:whisper'][0]
        self.assertEqual(0.03, scale['value'])
        self.assertEqual((2, 2, 100), (scale['items'], scale['references'], scale['reference_words']))
        self.assertEqual(scale_name('wer', 'text_v1'), scale['scale'])
        self.assertEqual('lower', scale['direction'])

    def test_models_are_ranked_only_among_those_measured_on_the_SAME_references(self):
        _measure(1, 'transcriber:whisper', 1, 10)
        _measure(2, 'transcriber:vibevoice-asr', 3, 10)
        _measure(3, 'transcriber:qwen3-asr-1.7b', 0, 10, reference='another-audio')
        scores = internal_scores()
        self.assertEqual((1, 2), (scores['transcriber:whisper'][0]['rank'],
                                  scores['transcriber:whisper'][0]['population']))
        self.assertEqual(2, scores['transcriber:vibevoice-asr'][0]['rank'])
        qwen = scores['transcriber:qwen3-asr-1.7b'][0]
        self.assertEqual((None, 1), (qwen['rank'], qwen['population']),
                         'alone on its references: a rank would compare different corpora')

    def test_external_results_and_undefined_rates_have_no_score(self):
        _measure(1, 'external:autre_outil', 0, 10)
        _measure(2, '', 0, 10)
        _measure(3, 'transcriber:whisper', 0, 0, value=None)
        self.assertEqual({}, internal_scores())

    def test_each_metric_is_its_own_scale(self):
        _measure(1, 'transcriber:whisper', 1, 10)
        _measure(1, 'transcriber:whisper', 2, 40, metric='cer')
        scales = internal_scores()['transcriber:whisper']
        self.assertEqual(['internal_cer_text_v1', 'internal_wer_text_v1'], [s['scale'] for s in scales])

    def test_the_filter_keeps_only_the_requested_models(self):
        _measure(1, 'transcriber:whisper', 1, 10)
        _measure(2, 'transcriber:vibevoice-asr', 1, 10)
        self.assertEqual(['transcriber:whisper'], list(internal_scores(['transcriber:whisper'])))


class ReadOnlyByConstructionTest(TestCase):
    """The note is never WRITTEN to the catalogue fields (`benchmark_*`, which `sync_benchmarks`
    replaces whole). Since 2026-10-14 (Q3) selection READS it at sort time instead
    (`InternalStageInSelectionTest` below) — a read, still not a write."""

    def test_the_catalogue_list_carries_the_note_without_touching_the_model_row(self):
        from wama.model_manager.models import AIModel
        model = AIModel.objects.create(model_key='transcriber:whisper', name='Whisper',
                                       source='transcriber')
        _measure(1, 'transcriber:whisper', 1, 10)
        user = User.objects.create_user('internal_quality_reader', password='x')
        self.client.force_login(user)
        rows = self.client.get('/model-manager/api/models/db/?source=transcriber').json()['models']
        row = next(r for r in rows if r['model_key'] == 'transcriber:whisper')
        self.assertEqual(0.1, row['internal_quality'][0]['value'])
        model.refresh_from_db()
        self.assertIsNone(model.benchmark_index)
        self.assertNotIn('internal', model.benchmark_meta or {})


class ABenchKeepsTheMeasuresItReplacesTest(TestCase):
    """2026-12-26 (Fabien : « un rejeu ultérieur du lot pourrait agréger les données d'évaluation sous
    forme de versions dans les données directement » ; the council of the same day : add a measure at
    each replay) : a bench has no card, so its NOTE carries the measures it replaced."""

    WHERE = dict(app='model_manager', object_type='AnyBench', object_id=7, metric='any_rate')

    def _write(self, value, detail, protocol='any_v1', reference='a' * 64, **options):
        from wama.common.models import ResultEvaluation
        from wama.model_manager.services.internal_quality import write_bench_note
        write_bench_note(self.WHERE, {'model_key': 'ollama:any', 'value': value, 'direction': 'lower',
                                      'protocol': protocol, 'reference_sha256': reference,
                                      'detail': detail}, **options)
        return ResultEvaluation.objects.get(**self.WHERE)

    def test_each_replay_adds_a_measure_and_loses_none(self):
        from wama.model_manager.services import internal_quality as iq
        conditions = 'wama.common.services.pass_conditions.conditions_of'
        with mock.patch(conditions, return_value={'hardware': 'card A'}):
            first = self._write(0.4, {'errors': 4, iq.PER_ITEM_KEY: {'p/1': [4, 10]},
                                      iq.FAILED_ATTEMPTS_KEY: {'p': {'items': 1}}})
        self.assertNotIn(iq.EARLIER_KEY, first.detail, 'nothing was replaced')
        with mock.patch(conditions, side_effect=RuntimeError('no card')):
            self._write(0.3, {'errors': 3})
        row = self._write(0.2, {'errors': 2}, protocol='any_v2')
        earlier = row.detail[iq.EARLIER_KEY]
        self.assertEqual([(0.4, 'any_v1', 4), (0.3, 'any_v1', 3)],
                         [(one['value'], one['protocol'], one['errors']) for one in earlier])
        self.assertEqual([{'hardware': 'card A'}, None], [one.get(iq.CONDITIONS_KEY) for one in earlier])
        self.assertEqual(first.measured_at.isoformat(timespec='seconds'), earlier[0]['at'])
        self.assertFalse({iq.PER_ITEM_KEY, iq.FAILED_ATTEMPTS_KEY, iq.EARLIER_KEY}
                         & {name for one in earlier for name in one}, 'the lists per item stay out')
        # A note completed group by group : only the groups measured AGAIN were replaced.
        # Towards another protocol the kept failures stay with the replaced measure, whatever their number.
        many = {f'g{n}': {'items': 1, 'attempts': 2, 'recovered': 0, 'measured': 1012} for n in range(60)}
        self._write(0.2, {iq.FAILED_ATTEMPTS_KEY: many, iq.GROUP_MARKS_KEY: many}, protocol='any_v3')
        last = self._write(0.2, {}, protocol='any_v4').detail[iq.EARLIER_KEY][-1]
        self.assertEqual((many, many), (last[iq.FAILED_ATTEMPTS_KEY], last[iq.GROUP_MARKS_KEY]))
        # Read back, the last replaced comes first.
        self.assertEqual([0.2, 0.2, 0.3, 0.4], [one['value'] for one in iq.earlier_measures()['ollama:any']])

    def test_a_note_completed_by_group_dates_each_group(self):
        """Second reading of the same day : the date and the conditions of the NOTE are those of the last
        pass, and were told of a pair measured days before."""
        from wama.model_manager.services import internal_quality as iq
        conditions = 'wama.common.services.pass_conditions.conditions_of'
        with mock.patch(conditions, return_value={'hardware': 'card A'}):
            first = self._write(0.4, {}, groups={'fr-en': None}).detail
        with mock.patch(conditions, return_value={'hardware': 'card B'}):
            both = self._write(0.3, {}, groups={'en-de': None}).detail
        self.assertNotIn(iq.EARLIER_KEY, both, 'a new group replaces nothing')
        self.assertEqual({'fr-en': 'card A', 'en-de': 'card B'},
                         {g: mark[iq.CONDITIONS_KEY]['hardware'] for g, mark in both[iq.GROUP_MARKS_KEY].items()})
        again = self._write(0.2, {}, groups={'fr-en': {'value': 0.4}}).detail[iq.EARLIER_KEY]
        self.assertEqual([{'fr-en': {'value': 0.4, **first[iq.GROUP_MARKS_KEY]['fr-en']}}],
                         [one[iq.REPLACED_GROUPS_KEY] for one in again])
        # Another protocol takes nothing back : the whole note is replaced, its marks with it.
        other = self._write(0.1, {}, protocol='any_v2', groups={'fr-en': None}).detail
        self.assertEqual((0.2, ['fr-en']), (other[iq.EARLIER_KEY][-1]['value'], list(other[iq.GROUP_MARKS_KEY])))
        # … and so is it when the pass took nothing back of the note (another set, under no name).
        other = self._write(0.5, {}, protocol='any_v2', groups={'es-en': None}, completes=False).detail
        self.assertEqual((0.1, ['es-en']), (other[iq.EARLIER_KEY][-1]['value'], list(other[iq.GROUP_MARKS_KEY])))

    def test_a_pass_that_played_nothing_replaces_no_measure(self):
        from wama.model_manager.services import internal_quality as iq
        conditions = 'wama.common.services.pass_conditions.conditions_of'
        with mock.patch(conditions, return_value={'hardware': 'card A'}):
            first = self._write(0.4, {})
        with mock.patch(conditions, return_value={'hardware': 'card B'}):
            row = self._write(0.4, {}, played=False)
        self.assertEqual(({'hardware': 'card A'}, False, first.measured_at),
                         (row.detail[iq.CONDITIONS_KEY], iq.EARLIER_KEY in row.detail, row.measured_at))
        # Nothing played now, but ANOTHER value (attempts played by a pass that did not record) : kept too.
        self.assertEqual([0.4], [one['value'] for one in self._write(0.5, {}, played=False).detail[iq.EARLIER_KEY]])
        # The same attempts read over ANOTHER set of tasks make another measure : the first one is kept.
        row = self._write(0.6, {}, played=False, reference='b' * 64)
        self.assertEqual([0.4, 0.5], [one['value'] for one in row.detail[iq.EARLIER_KEY]])

    def test_what_is_too_long_to_keep_is_named(self):
        from wama.model_manager.services import internal_quality as iq
        self._write(0.4, {'verdicts': {str(n): 'passed' for n in range(500)}, 'errors': 1})
        kept = self._write(0.3, {}).detail[iq.EARLIER_KEY][0]
        self.assertEqual((['verdicts'], 1), (kept['left_out'], kept['errors']))

    def test_the_sheet_of_the_model_shows_them(self):
        from wama.model_manager.models import AIModel
        from wama.model_manager.services.quality_facts import facts_by_key, quality_facts
        model = AIModel.objects.create(model_key='ollama:any', name='any', source='ollama', model_type='llm')
        # A detail with a `groups` of its own (the page categories of an OCR note) is not a pair redone.
        self._write(0.213, {'groups': {'forms': {'pages': 3}}})
        self.assertNotIn('history', facts_by_key(quality_facts(model)))
        self._write(0.187, {})
        self._write(0.187, {}, groups={'en-fr': {'value': 0.382, 'chrf': 60.0}})
        for _sweep in range(5):
            self._write(None, {})
        told = ' '.join(facts_by_key(quality_facts(model))['history'])
        for expected in ('ANY_RATE remplacée : 21.3 %', 'ANY_RATE remplacée : en-fr 38.2 %'):
            self.assertIn(expected, told)

    def test_no_bench_ranges_its_note_any_other_way(self):
        """Read in the code (AST) : a bench written tomorrow that calls the table itself would replace
        its measure in silence."""
        import ast
        from pathlib import Path

        from django.conf import settings
        writers = []
        for path in sorted((Path(settings.BASE_DIR) / 'wama' / 'model_manager').rglob('*.py')):
            if {'tests', 'migrations'} & set(path.parts):
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr in ('update_or_create', 'create', 'bulk_create', 'get_or_create')
                        and ast.unparse(node.func.value) == 'ResultEvaluation.objects'):
                    writers.append(path.name)
        self.assertEqual(['internal_quality.py'], writers)


class EachScaleLeadsToItsReportTest(TestCase):
    """« Le modèle, de même qu'il porte une note d'évaluation interne, devrait faire le lien avec le
    rapport d'évaluation qui le contient » (Fabien, 2026-11-05). The report page states what it
    evaluates (`common.reports.report_evaluations`) ; each scale carries the reports that present
    IT — a report about the same model on another scale is not linked to this one."""

    def setUp(self):
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='transcriber:whisper', name='Whisper', source='transcriber')
        _measure(1, 'transcriber:whisper', 1, 10)                  # internal_wer_text_v1
        _measure(1, 'transcriber:whisper', 2, 40, metric='cer')    # internal_cer_text_v1
        self.user = User.objects.create_user('internal_report_reader', password='x')

    def _evaluated(self, slug):
        return {'transcription': {'transcriber:whisper': ['internal_wer_text_v1']}}.get(slug, {})

    def test_the_catalogue_list_links_the_scale_its_report_presents(self):
        from unittest import mock
        self.client.force_login(self.user)
        with mock.patch('wama.common.reports.report_evaluations', side_effect=self._evaluated):
            rows = self.client.get('/model-manager/api/models/db/?source=transcriber').json()['models']
        scales = {s['scale']: s for s in next(r for r in rows
                                              if r['model_key'] == 'transcriber:whisper')['internal_quality']}
        self.assertEqual(['/reports/transcription/'],
                         [r['url'] for r in scales['internal_wer_text_v1']['reports']])
        self.assertEqual([], scales['internal_cer_text_v1']['reports'],
                         'the report does not present this scale')

    def test_the_assistant_reads_the_same_link(self):
        from unittest import mock
        from wama import tool_api
        with mock.patch('wama.common.reports.report_evaluations', side_effect=self._evaluated):
            out = tool_api.get_ai_model(self.user, 'transcriber:whisper')
        scales = {s['scale']: s['reports'] for s in out['internal_quality']}
        self.assertEqual(['/reports/transcription/'], [r['url'] for r in scales['internal_wer_text_v1']])
        self.assertEqual([], scales['internal_cer_text_v1'])

    def test_the_three_surfaces_show_the_same_quality_sheet(self):
        """The QUALITY SHEET (`quality_facts.QUALITY_FACTS`, 2026-12-20 — Fabien : « complètement
        schéma-driven ») : the model manager list, the assistant and the model constellation show the
        SAME lines, declared once server-side — the WAMA measure with its report, the unified-index
        capacity a bench carries, the stage it brings to a draw."""
        from unittest import mock
        from wama import tool_api
        from wama.model_manager.models import AIModel
        from wama.model_manager.services.model_scene import model_scene
        from wama.model_manager.services.unified_index import INDEX_VERSION, REMEMBERED_KEY
        AIModel.objects.filter(model_key='transcriber:whisper').update(
            benchmark_index=5.0, benchmark_meta={
                'scale': 'open_asr_wer_multilingual_fr', 'direction': 'lower',
                'benchmarks': [{'category': 'speech-to-text', 'value': 5.0,
                                'scale': 'open_asr_wer_multilingual_fr',
                                'unified': [{'family': 'transcription/capacity/fr', 'capacity': 0.68,
                                             'se': 0.05, 'range': [-3.0, 1.8],
                                             'version': INDEX_VERSION}]}],
                # A capacity drawn from a note the ranking retired (2026-12-21) says so.
                REMEMBERED_KEY: [{'family': 'transcription/capacity/en', 'capacity': -0.4, 'se': 0.1,
                                  'version': INDEX_VERSION, 'remembered': True,
                                  'from_scale': 'open_asr_wer_v1'}]})
        self.client.force_login(self.user)
        with mock.patch('wama.common.reports.report_evaluations', side_effect=self._evaluated):
            rows = self.client.get('/model-manager/api/models/db/?source=transcriber').json()['models']
            assistant = tool_api.get_ai_model(self.user, 'transcriber:whisper')['quality']
            scene = model_scene(self.user)
        listed = next(r for r in rows if r['model_key'] == 'transcriber:whisper')['quality_facts']
        node = next(n for n in scene['nodes'] if n['id'] == 'transcriber:whisper')
        drawn = next(s for s in node['detail']['sections'] if s['title'] == 'Qualité')['rows']

        def lines(facts):
            return [(f['label'], f['text']) for f in facts]
        self.assertEqual(lines(listed), lines(assistant))
        self.assertEqual([label for label, _text in lines(listed)], [row[0] for row in drawn])
        by_label = dict(lines(listed))
        self.assertEqual('mesure WAMA', by_label['Classé par'])
        unified = [text for label, text in lines(listed) if label == 'Indice unifié']
        self.assertEqual(2, len(unified), unified)
        self.assertIn('transcription · capacité · fr : +0.68 ± 0.05', unified[0])
        self.assertNotIn('retirée du classement', unified[0])
        self.assertIn('note open_asr_wer_v1 retirée du classement', unified[1])
        report = next(f for f in listed if f['links'])
        self.assertEqual(['/reports/transcription/'], [link['url'] for link in report['links']])
        self.assertEqual('internal', node['cats']['signal'])
        self.assertIn('internal', scene['colorings']['signal']['palette'])

    def test_the_sheet_says_how_often_the_model_failed(self):
        """2026-12-25, décision 2 de Fabien (« conserver la connaissance des échecs pour ajouter une
        mesure de nombre d'échecs des modèles […] en donner l'info en complément à l'utilisateur ») :
        the failed runs of cards that NAME the model (`task_skeleton._failure`), and the failed
        attempts an evaluation note keeps, recovered or not — on the same sheet as the measure. A
        failure that names no model counts for nobody ; another model's failures are not his."""
        from wama import tool_api
        from wama.common.models import RunOutcome
        from wama.model_manager.services.internal_quality import FAILED_ATTEMPTS_KEY, PER_ITEM_KEY

        def run(signal, keys, cause='', served=(), kind=''):
            detail = {**({'classe': cause} if cause else {}), **({'servis': list(served)} if served else {}),
                      **({'erreur': kind} if kind else {})}
            RunOutcome.objects.create(app='transcriber', object_type='Transcript', object_id=1,
                                      signal=signal, model_keys=keys, detail=detail)
        for _ in range(3):
            run('produit', ['transcriber:whisper'])
        run('echec', ['transcriber:whisper'], 'transient')
        run('echec', [])                                   # names nobody
        run('echec', ['transcriber:other'])               # not his
        # A run of two models counts for EACH (second fresh review, 2026-12-25) : a success names every
        # model of its played steps, a failure the models of its failed step only (`_executed_models`).
        run('echec', ['transcriber:whisper', 'transcriber:other'], 'transient')
        run('produit', ['transcriber:whisper', 'transcriber:other'])
        # Third fresh review : a failure DOWNSTREAM keeps the model that served before it — one run
        # more for whisper, no failure of his ; an `echec` that names nobody but kept one counts too.
        run('echec', ['transcriber:other'], 'transient', served=['transcriber:whisper'])
        run('echec', [], served=['transcriber:whisper'])
        run('echec', ['transcriber:whisper'], 'unknown')  # the model's own failure
        # Fresh-eyes review of 2026-12-26 (Fabien : « de quel taux d'échec du modèle parles-tu ? ») : a
        # defect of WAMA's route and a step stopped at its maximum duration are not the model's either —
        # set apart, and said.
        run('echec', ['transcriber:whisper'], 'route')
        run('echec', ['transcriber:whisper'], 'unknown', kind='duree_max')
        note = _measure(9, 'transcriber:whisper', 1, 10, reference='flores')
        # A pair kept before the split of 2026-12-26 (`failure_split` : its recovered sentence was the
        # provider's, the other the model's), and a pair kept after it.
        note.detail.update({PER_ITEM_KEY: {f'en-fr/{k}': [0, 10] for k in range(10)},
                            FAILED_ATTEMPTS_KEY: {'en-fr': {'sentences': 2, 'attempts': 5, 'recovered': 1},
                                                  'en-de': {'items': 3, 'attempts': 7, 'recovered': 1,
                                                            'measured': 10, 'model': 1, 'provider': 6,
                                                            'provider_lasting': 1}}})
        note.save()
        facts = tool_api.get_ai_model(self.user, 'transcriber:whisper')['quality']
        lines = [f['text'] for f in facts if f['label'] == 'Échecs']
        self.assertEqual(2, len(lines), lines)
        # 2026-12-26 (Fabien : a provider outage, « surement pas un échec de traduction ») : the MODEL's
        # failures only — a transient failure, and a run it prevented, are not his.
        self.assertIn('1 échec sur 7 exécutions de cards (14.3 %), hors 2 échecs qui ne tiennent pas au '
                      'modèle', lines[0])
        self.assertIn('évaluations : 2 éléments en échec sur 19 (10.5 %)', lines[1])
        # … they go to the AVAILABILITY of its source : cards and evaluation calls.
        available = [f['text'] for f in facts if f['label'] == 'Disponibilité']
        self.assertEqual(2, len(available), available)
        self.assertIn('2 exécutions de cards sur 11 tombées sur une panne passagère (18.2 %)', available[0])
        self.assertIn("10 appels d'évaluation sur 29 refusés ou sans réponse (34.5 %), "
                      '1 élément laissé sans résultat', available[1])
        # The kinds of failure read here are the ones the skeleton WRITES : a kind renamed there would
        # silently count against the model again.
        import inspect

        from wama.common.services.run_outcome import NOT_MODEL_FAILURES
        from wama.common.utils import task_skeleton
        source = inspect.getsource(task_skeleton)
        for kind in NOT_MODEL_FAILURES:
            self.assertIn(f"_failure(ctx, '{kind}'", source)

    def test_a_source_shows_the_availability_of_its_models(self):
        """2026-12-26 (Fabien : « ok pour les chiffres par modèle et calcul de la vue par fournisseur à
        l'affichage ») : the sum over the models of a source, made when the page is read, with the most
        hit first ; a source without an outage and a local model say nothing."""
        from django.urls import reverse
        from wama.model_manager.models import EXECUTION_CLOUD, AIModel
        from wama.model_manager.services.internal_quality import FAILED_ATTEMPTS_KEY, PER_ITEM_KEY
        from wama.model_manager.services.quality_facts import source_availability

        def model(source, name, execution, provider, pk):
            key = f'{source}:{name}'
            AIModel.objects.create(model_key=key, name=name, model_type='llm', source=source,
                                   execution=execution, is_available=True)
            line = _measure(pk, key, 1, 10, reference='flores')
            line.detail.update({PER_ITEM_KEY: {f'en-fr/{k}': [0, 10] for k in range(10)},
                                FAILED_ATTEMPTS_KEY: {'en-fr': {
                                    'items': provider, 'attempts': provider, 'recovered': 0, 'measured': 10,
                                    'model': 0, 'provider': provider, 'provider_lasting': 0}}})
            line.save()
        model('ilaas', 'little', EXECUTION_CLOUD, 1, 21)
        model('ilaas', 'most', EXECUTION_CLOUD, 4, 22)
        model('albert', 'fine', EXECUTION_CLOUD, 0, 23)
        model('ollama', 'here', 'local', 5, 24)
        # One run of a card that used TWO models of the source : one run for the source, one for each.
        from wama.common.models import RunOutcome
        RunOutcome.objects.create(app='transcriber', object_type='Transcript', object_id=1, signal='echec',
                                  model_keys=['ilaas:little', 'ilaas:most'], detail={'classe': 'transient'})
        seen = source_availability()
        self.assertEqual(['ilaas'], list(seen))
        self.assertEqual(['ilaas:most', 'ilaas:little'], [m['model_key'] for m in seen['ilaas']['models']])
        own = [text for m in seen['ilaas']['models'] for text in m['texts']]
        self.assertIn("4 appels d'évaluation sur ", own[1])
        self.assertEqual(2, len(seen['ilaas']['texts']))
        self.assertIn('1 exécution de cards sur 1 ', seen['ilaas']['texts'][0])
        self.assertIn("5 appels d'évaluation sur ", seen['ilaas']['texts'][1])
        self.client.force_login(self.user)
        page = self.client.get(reverse('common:sources_catalog'))
        self.assertEqual(200, page.status_code)
        told = {line['key']: line['availability'] for line in page.context['lignes'] if line['availability']}
        self.assertEqual(seen, told)
        self.assertContains(page, 'data-source-availability', count=2)


def _upscaler(key, vram_gb):
    from wama.model_manager.models import AIModel
    return AIModel.objects.create(
        model_key=key, name=key.split(':')[1], model_type='upscaling', source='enhancer',
        vram_gb=vram_gb, is_available=True, is_downloaded=True, is_proposed=False,
        capabilities={'task': 'upscale', 'scale': 4})


class SharedNoteTest(TestCase):
    """2026-12-27 (Fabien : « on ne fait pas repasser un même modèle distant ou local sur plusieurs
    providers ») : the note of a remote model also serves the same model served elsewhere — same declared
    Hub repository. Its own measure comes first, a compressed local version keeps its own, and one note
    read by several keys counts for ONE model."""

    SCALE = 'internal_lpips_bicubic_x4_v1'

    def setUp(self):
        from wama.model_manager.models import EXECUTION_CLOUD, AIModel

        def model(key, repo, execution=EXECUTION_CLOUD, **extra):
            return AIModel.objects.create(
                model_key=key, name=key, source=key.split(':')[0], model_type='upscaling',
                execution=execution, is_available=True, is_downloaded=True,
                platform_ref=f'huggingface:{repo}', extra_info=extra)
        model('one:m', 'org/m')
        model('two:m', 'org/m')
        model('two:m:batch', 'org/m')
        model('two:other', 'org/other')
        model('here:m-q4', 'org/m-gguf', 'local', base_model='org/m',
              base_model_relation='quantized')
        model('here:m', 'org/m', 'local')
        model('here:other-size', 'org/m', 'local')
        self.lot = ['one:m', 'two:m', 'two:m:batch', 'two:other', 'here:m-q4']

    def test_the_note_serves_the_same_model_elsewhere_and_says_where_it_was_measured(self):
        from wama.model_manager.models import AIModel
        from wama.model_manager.services.internal_quality import item_measures
        from wama.model_manager.services.quality_facts import facts_by_key, quality_facts
        _bench_row(1, 'one:m', 0.2)
        _bench_row(2, 'two:other', 0.3)
        scores = internal_scores(self.lot)
        self.assertEqual({'one:m', 'two:m', 'two:m:batch', 'two:other'}, set(scores), 'no compressed version')
        told = {key: [(e['value'], e['rank'], e['population'], e['note_of'], e['measured_on'])
                      for e in scores[key]] for key in scores}
        self.assertEqual([(0.2, 1, 2, 'one:m', [])], told['one:m'])
        self.assertEqual([(0.2, 1, 2, 'one:m', ['one:m'])], told['two:m'], 'one model in the population')
        self.assertEqual([(0.3, 2, 2, 'two:other', [])], told['two:other'])
        # Asked without the model that was measured, the note is still found.
        alone = internal_scores(['two:m', 'two:m:batch'])
        self.assertEqual([(0.2, 1, 'two:m')] * 2,
                         [(e['value'], e['population'], e['note_of']) for k in alone for e in alone[k]])
        self.assertEqual({'one:m', 'two:other'}, set(internal_scores()), 'the measured ones only')
        self.assertEqual({'two:m'}, set(item_measures(['two:m'], 'lpips', 'bicubic_x4_v1', 'lower')))
        with CaptureQueriesContext(connection) as read:
            item_measures(['two:m'], 'lpips', 'bicubic_x4_v1', 'lower')
        self.assertFalse([q for q in read.captured_queries if '"measured_at"' in q['sql']
                          and '"value"' not in q['sql'] and '"detail"' not in q['sql']], 'no query per row')
        sheet = facts_by_key(quality_facts(AIModel.objects.get(model_key='two:m')))
        self.assertIn('mesuré sur one:m', ' '.join(sheet['internal']))

    def test_an_uncompressed_local_version_is_the_same_model_two_local_lines_are_not(self):
        """Fabien said « distant ou local » and excepted the compressed versions only ; one local repository
        may hold several models (five sizes of a plate detector)."""
        from wama.model_manager.services.model_evaluation import measured_elsewhere
        _bench_row(1, 'one:m', 0.2)
        self.assertEqual({'here:m'}, set(internal_scores(['here:m', 'here:m-q4'])))
        self.assertEqual('one:m', measured_elsewhere('here:m', {'one:m'}))
        self.assertEqual('here:m', measured_elsewhere('two:m', {'here:m'}))
        self.assertEqual('', measured_elsewhere('here:other-size', {'here:m'}))
        self.assertEqual('', measured_elsewhere('here:m-q4', {'one:m'}))

    def test_of_two_holders_as_complete_the_latest_measure_is_read(self):
        from datetime import timedelta

        from django.utils import timezone
        _bench_row(1, 'one:m', 0.2)
        _bench_row(2, 'two:m', 0.4)
        ResultEvaluation.objects.filter(model_key='one:m').update(
            measured_at=timezone.now() - timedelta(days=9))
        self.assertEqual(['two:m'], internal_scores(['two:m:batch'])['two:m:batch'][0]['measured_on'])

    def test_what_announces_a_ranking_counts_models_not_keys(self):
        """Fresh reader of the same day : the draw abstained, but the families and pairs « that can rank »
        still counted one model measured twice for two."""
        from wama.model_manager.services.internal_quality import (FAMILIES_KEY, group_carriers,
                                                                  measured_families, measured_groups)
        detail = {'errors': 1, 'reference_length': 10, FAMILIES_KEY: {'fam': ['en-fr/1', 'en-fr/2']}}
        for number, key in enumerate(('one:m', 'two:m'), 1):
            _bench_row(number, key, 0.2)
        ResultEvaluation.objects.update(detail=detail)
        self.assertEqual((set(), [], {'en-fr': {'one:m'}}),
                         (measured_families(), measured_groups('fam'), group_carriers('fam')))
        _bench_row(3, 'two:other', 0.3)
        ResultEvaluation.objects.update(detail=detail)
        self.assertEqual(({'fam'}, ['en-fr']), (measured_families(), measured_groups('fam')))

    def test_a_model_is_not_admitted_beside_its_own_note(self):
        from wama.model_manager.services.model_selector import _measured_alongside
        _bench_row(1, 'one:m', 0.2)
        self.assertEqual(set(), _measured_alongside(['two:m'], ['one:m']))
        _bench_row(2, 'two:other', 0.3)
        self.assertEqual({'two:m'}, _measured_alongside(['two:m'], ['one:m', 'two:other']))

    def test_its_own_measure_comes_first(self):
        _bench_row(1, 'one:m', 0.2)
        _bench_row(2, 'two:m', 0.4)
        scores = internal_scores(self.lot)
        self.assertEqual((0.4, [], 'two:m'), tuple(scores['two:m'][0][k] for k in
                                                   ('value', 'measured_on', 'note_of')))
        self.assertEqual(0.2, scores['one:m'][0]['value'])

    def test_two_providers_are_never_mixed_into_one_note(self):
        """Fresh reader of the same day : shared reference by reference, the measure of a twin on ANOTHER
        set entered the note of a model already ranked, and took its rank and its peer's away."""
        _bench_row(1, 'one:m', 0.1)
        _bench_row(2, 'two:other', 0.2)
        before = {k: (v[0]['value'], v[0]['rank'], v[0]['population']) for k, v in
                  internal_scores(['one:m', 'two:other']).items()}
        self.assertEqual({'one:m': (0.1, 1, 2), 'two:other': (0.2, 2, 2)}, before)
        _bench_row(3, 'two:m', 0.5, reference='another-set')
        scores = internal_scores(self.lot)
        self.assertEqual(before, {k: (scores[k][0]['value'], scores[k][0]['rank'], scores[k][0]['population'])
                                  for k in before})
        self.assertEqual((0.5, []), (scores['two:m'][0]['value'], scores['two:m'][0]['measured_on']))
        self.assertEqual(['two:m'], scores['two:m:batch'][0]['measured_on'], 'one holder, the latest, not both')

    def test_one_note_read_twice_is_not_a_comparison(self):
        """The draw needs two MODELS measured : two providers of one model would have compared it to
        itself, and set aside a model never measured."""
        from wama.model_manager.models import AIModel
        from wama.model_manager.services import model_selector
        _bench_row(1, 'one:m', 0.2)
        candidates = list(AIModel.objects.filter(model_key__in=self.lot))
        self.assertFalse(model_selector._internal_values(candidates)[0])
        # … nor are two notes of ONE model, measured twice by explicit choice.
        _bench_row(3, 'two:m', 0.4)
        self.assertFalse(model_selector._internal_values(candidates)[0])
        ResultEvaluation.objects.filter(model_key='two:m').delete()
        _bench_row(2, 'two:other', 0.3)
        values = model_selector._internal_values(candidates)[0]
        self.assertTrue(values)
        held = {m.model_key for m in candidates if values.get(id(m)) is not None}
        self.assertEqual({'one:m', 'two:m', 'two:m:batch', 'two:other'}, held)

    def test_at_equal_note_the_measured_provider_is_drawn(self):
        """Read on the real draws : Gemma 4 moved from the provider measured to the first by name."""
        from wama.model_manager.services.model_selector import select_model
        _bench_row(1, 'two:m', 0.2)
        _bench_row(2, 'two:other', 0.3)
        drawn = select_model(model_type='upscaling', quality_intent=100, downloaded_only=False,
                             cloud_keys={'one:m', 'two:m', 'two:m:batch', 'two:other'})
        self.assertEqual('two:m', drawn.model_key)


def _bench_row(object_id, model_key, value, *, metric='lpips', direction='lower',
               reference='div2k-val', requirement=''):
    return ResultEvaluation.objects.create(
        app='model_manager', object_type='UpscaleBench', object_id=object_id, model_key=model_key,
        metric=metric, value=value, direction=direction, protocol='bicubic_x4_v1',
        reference_sha256=reference, detail={'errors': value * 100, 'reference_length': 100,
                                            'unit': 'image',
                                            **({'requirement': requirement} if requirement else {})})


class RememberedVerdictTest(SimpleTestCase):
    """2026-12-25 : the draws repeat the same comparisons ; the tie verdict of the same items is
    kept under their digest — another count, another digest, judged again."""

    def test_the_same_items_are_judged_once(self):
        from unittest import mock

        from wama.model_manager.services.internal_quality import _remembered_verdict
        rows = [(1.0, 100.0, 2.0, 100.0), (3.0, 100.0, 3.5, 100.0), (0.1234, 100.0, 9.0, 100.0)]
        judge = mock.Mock(return_value=True)
        self.assertTrue(_remembered_verdict(rows, judge))
        self.assertTrue(_remembered_verdict(list(rows), judge))
        self.assertEqual(1, judge.call_count)
        self.assertTrue(_remembered_verdict(rows[:2], judge))
        self.assertEqual(2, judge.call_count, 'other items : judged again')
        # Another setting of the judge : the verdicts kept before are not read again.
        with mock.patch('wama_data.functions.uncertainty.resampling.SCREEN_SIGMAS', 9.0):
            self.assertTrue(_remembered_verdict(rows, judge))
        self.assertEqual(3, judge.call_count)
        # No cache to reach : the verdict is computed, every time.
        with mock.patch('django.core.cache.cache.get', side_effect=OSError('no cache')):
            self.assertTrue(_remembered_verdict(rows, judge))
        self.assertEqual(4, judge.call_count)


class InternalStageInSelectionTest(TestCase):
    """Q3 settled by Fabien on 2026-10-14 — « étage 3 générique »: what WAMA measured itself on a
    reference comes FIRST in the ladder (`model_selector._internal_values`). Seeded on upscalers,
    whose catalogue carried no quality at all: the slider drew the same model at 0 and at 100."""

    def setUp(self):
        _upscaler('enhancer:big', 0.3)
        _upscaler('enhancer:small', 0.1)
        _upscaler('enhancer:mid', 0.2)

    def _drawn(self, intent=100):
        from wama.model_manager.services.model_selector import select_model
        return select_model(model_type='upscaling', quality_intent=intent).model_key

    def test_without_a_measure_quality_is_only_the_size(self):
        self.assertEqual('enhancer:big', self._drawn())

    def test_the_measured_quality_drives_the_slider(self):
        _bench_row(1, 'enhancer:big', 0.30)
        _bench_row(2, 'enhancer:small', 0.20)
        _bench_row(3, 'enhancer:mid', 0.25)
        self.assertEqual('enhancer:small', self._drawn(100),
                         'the lowest LPIPS is the best, whatever its size')

    def test_a_lone_measured_model_does_not_win_by_default(self):
        _bench_row(2, 'enhancer:small', 0.20)
        self.assertEqual('enhancer:big', self._drawn())

    def test_models_measured_on_different_references_do_not_compare(self):
        _bench_row(1, 'enhancer:big', 0.30, reference='div2k-val')
        _bench_row(2, 'enhancer:small', 0.20, reference='another-set')
        self.assertEqual('enhancer:big', self._drawn())

    def _items_row(self, object_id, model_key, errors_per_item, length=100):
        """A bench row that carries its ITEMS (`internal_quality.PER_ITEM_KEY`)."""
        from wama.model_manager.services.internal_quality import PER_ITEM_KEY
        errors = sum(errors_per_item)
        total = length * len(errors_per_item)
        return ResultEvaluation.objects.create(
            app='model_manager', object_type='UpscaleBench', object_id=object_id,
            model_key=model_key, metric='lpips', value=errors / total, direction='lower',
            protocol='bicubic_x4_v1', reference_sha256='div2k-val',
            detail={'errors': errors, 'reference_length': total, 'unit': 'image',
                    PER_ITEM_KEY: {f'img{k}': [e, length] for k, e in enumerate(errors_per_item)}})

    def test_a_model_the_measure_cannot_tell_from_a_cheaper_one_gives_way_to_it(self):
        """2026-12-01, Fabien : « un modèle plus léger et plus rapide de même qualité devrait être
        choisi à la place du plus lent ». « big » is a hair better, inside the noise of its items :
        at full quality the cheaper one is drawn — the stretch of the lot no longer makes 0.1
        point a whole step."""
        self._items_row(1, 'enhancer:big', [4, 5, 3, 6, 4, 5, 4, 3, 5, 4] * 2)
        self._items_row(2, 'enhancer:small', [5, 4, 4, 5, 3, 6, 4, 4, 4, 5] * 2)
        self.assertEqual('enhancer:small', self._drawn(100))

    def test_speed_does_not_buy_a_model_far_below_the_best(self):
        """2026-12-07, Fabien : « un seuil de qualité » under which speed no longer buys. « small »
        makes 4.5 times the errors of « big » : not drawn even at the fastest position — « mid »,
        1.5 times, still is (the cursor keeps its whole range above the floor)."""
        from wama.model_manager.models import AIModel
        from wama.model_manager.services.model_selector import _best_by_vram
        self._items_row(1, 'enhancer:big', [2, 3, 2, 1, 2, 3, 2, 2, 1, 2] * 2)
        self._items_row(2, 'enhancer:mid', [3, 4, 3, 2, 3, 4, 3, 3, 2, 3] * 2)
        self._items_row(3, 'enhancer:small', [9, 8, 10, 9, 7, 9, 8, 10, 9, 8] * 2)
        self.assertEqual('enhancer:mid', self._drawn(0))
        report = {}
        _best_by_vram(list(AIModel.objects.filter(model_type='upscaling')), None,
                      quality_intent=0, report=report)
        self.assertEqual(['enhancer:small'], report['below_floor'])

    def test_a_gap_the_measure_can_tell_still_counts(self):
        self._items_row(1, 'enhancer:big', [2, 3, 2, 1, 2, 3, 2, 2, 1, 2] * 2)
        self._items_row(2, 'enhancer:small', [9, 8, 10, 9, 7, 9, 8, 10, 9, 8] * 2)
        self.assertEqual('enhancer:big', self._drawn(100))

    def test_the_draw_says_which_model_gave_way(self):
        from wama.model_manager.models import AIModel
        from wama.model_manager.services.model_selector import _best_by_vram
        self._items_row(1, 'enhancer:big', [4, 5, 3, 6, 4, 5, 4, 3, 5, 4] * 2)
        self._items_row(2, 'enhancer:small', [5, 4, 4, 5, 3, 6, 4, 4, 4, 5] * 2)
        report = {}
        pool = list(AIModel.objects.filter(model_type='upscaling'))
        _best_by_vram(pool, None, quality_intent=100, report=report)
        self.assertEqual(['enhancer:big'], report['set_aside'])

    def test_two_comparable_scales_abstain_rather_than_pick_one(self):
        """LPIPS says « small », PSNR says « big »: which one counts is not ours to choose."""
        _bench_row(1, 'enhancer:big', 0.30)
        _bench_row(2, 'enhancer:small', 0.20)
        _bench_row(1, 'enhancer:big', 32.0, metric='psnr', direction='higher')
        _bench_row(2, 'enhancer:small', 29.0, metric='psnr', direction='higher')
        self.assertEqual('enhancer:big', self._drawn(),
                         'the stage abstains: the ladder goes down to the size, as before')

    def test_the_measure_that_counts_follows_what_the_draw_requires(self):
        """2026-12-01, Fabien (the depth : the ORDER, and the METRES) : a measure says the capability
        it decides (`requirement`) — a draw that requires it reads that one, a free draw reads the
        one that decides none ; the two no longer make the stage abstain."""
        from wama.model_manager.services.model_selector import select_model
        _bench_row(1, 'enhancer:big', 0.30)
        _bench_row(2, 'enhancer:small', 0.20)
        _bench_row(1, 'enhancer:big', 32.0, metric='psnr', direction='higher', requirement='scale')
        _bench_row(2, 'enhancer:small', 29.0, metric='psnr', direction='higher', requirement='scale')
        self.assertEqual('enhancer:small', self._drawn(100), 'free : the measure tied to nothing')
        self.assertEqual('enhancer:big', select_model(model_type='upscaling', quality_intent=100,
                                                      requires=['scale']).model_key,
                         'requiring the capability : the measure that decides it')
        self.assertEqual('enhancer:small', select_model(model_type='upscaling', quality_intent=100,
                                                        requires=['task']).model_key,
                         'requiring what no measure decides : the measure tied to nothing')

    #: The item SPACE a bench row declares (`internal_quality.ITEM_SPACE_KEY`) : its set and its judge.
    SPACE = 'div2k|lpips:alex:v0.1'

    def _population(self, object_id, model_key, errors_per_item, reference, space=SPACE, first=0):
        """A bench row of the `div2k` set measured on its own population (`reference`), items
        `img<first>`… ; `space` : the item space it declares ('' : none)."""
        from wama.model_manager.services.internal_quality import ITEM_SPACE_KEY, PER_ITEM_KEY
        row = self._items_row(object_id, model_key, errors_per_item)
        row.detail[PER_ITEM_KEY] = {f'img{first + k}': [e, 100] for k, e in enumerate(errors_per_item)}
        if space:
            row.detail[ITEM_SPACE_KEY] = space
        row.reference_sha256 = f'{reference}-sha'
        row.reference_name = reference
        row.save()
        return row

    def test_two_populations_of_one_set_compare_on_their_common_items(self):
        """2026-12-24, Fabien : « comparaison sur les phrases communes ». « big » measured on 20
        items, « small » on the first 10, better there : the draw compares them on those 10 — a
        note of more pairs no longer stops comparing with one of fewer. A model whose items barely
        meet the others' (« mid », 3 items) keeps its own scale and does not empty the comparison ;
        the same two notes without a DECLARED item space still do not compare."""
        from wama.model_manager.services.internal_quality import (
            MIN_PAIRED_ITEMS, indistinguishable_pairs,
        )
        self._population(1, 'enhancer:big', [2] * 20, 'div2k_whole')
        self._population(2, 'enhancer:small', [1] * 10, 'div2k_half')
        self._population(3, 'enhancer:mid', [0] * 3, 'div2k_few', first=17)
        lot = ['enhancer:big', 'enhancer:small', 'enhancer:mid']
        scores = internal_scores(lot, common=True)
        self.assertEqual('enhancer:small', self._drawn(100))
        big, small, mid = (scores[k][0] for k in lot)
        self.assertEqual((10, 10), (big['common_items'], small['common_items']))
        self.assertEqual(big['reference_set'], small['reference_set'])
        self.assertEqual((0.02, 0.01), (big['value'], small['value']), 'on the common items only')
        self.assertEqual((2, 1), (big['rank'], small['rank']))
        self.assertLess(3, MIN_PAIRED_ITEMS)
        self.assertEqual((None, 0.0), (mid['common_items'], mid['value']), 'its own population')
        self.assertEqual(0.02, internal_scores(lot)['enhancer:big'][0]['value'],
                         'the pages : each note on its whole population')
        # Indistinguishable on their common items : a tie (the cheaper one stays).
        ResultEvaluation.objects.filter(model_key__in=lot).delete()
        self._population(1, 'enhancer:big', [4, 5, 3, 6, 4, 5, 4, 3, 5, 4] * 2, 'div2k_whole')
        self._population(2, 'enhancer:small', [5, 4, 4, 5, 3, 6, 4, 4, 4, 5], 'div2k_half')
        pair = {frozenset({'enhancer:big', 'enhancer:small'})}
        self.assertEqual(pair, indistinguishable_pairs(lot[:2], 'lpips', 'bicubic_x4_v1',
                                                       'lower', common=True))
        self.assertEqual(set(), indistinguishable_pairs(lot[:2], 'lpips', 'bicubic_x4_v1',
                                                        'lower'), 'two populations, no common')

    def test_populations_judged_differently_do_not_compare(self):
        """Revérification à neuf du 2026-12-25 : the item space is DECLARED by the row, judge included
        (another sacrebleu version, the printed and handwritten pages of an OCR set) — two notes of
        the same items but another judge, or no declaration at all, keep the rule of identical
        populations."""
        lot = ['enhancer:big', 'enhancer:small']
        self._population(1, 'enhancer:big', [2] * 20, 'div2k_whole')
        self._population(2, 'enhancer:small', [1] * 10, 'div2k_half', space='div2k|lpips:alex:v0.2')
        self.assertIsNone(internal_scores(lot, common=True)['enhancer:big'][0]['common_items'])
        self.assertEqual('enhancer:big', self._drawn(100), 'not compared : the size decides')
        ResultEvaluation.objects.filter(model_key='enhancer:small').delete()
        self._population(2, 'enhancer:small', [1] * 10, 'div2k_half', space='')
        self.assertIsNone(internal_scores(lot, common=True)['enhancer:big'][0]['common_items'])
        self.assertEqual('enhancer:big', self._drawn(100))

    def test_the_model_that_leaves_the_common_items_is_the_one_that_empties_them(self):
        """Revérification à neuf du 2026-12-25 : with no item common to all, the model that leaves is
        the one whose leaving keeps the MOST common items — no longer the one with the fewest items,
        then the alphabet. And the models of the drawn task (`anchors`) leave last : a generalist
        measured on other pairs does not push the specialist out."""
        from wama.model_manager.services.internal_quality import common_items
        a = {f'a{k}': [1, 1] for k in range(10)}
        b = {f'b{k}': [1, 1] for k in range(10)}
        c = {f'c{k}': [1, 1] for k in range(11)}
        kept, names = common_items({'x': a, 'y': {**a, **b}, 'z': c})
        self.assertEqual((['x', 'y'], sorted(a)), (kept, names),
                         'z (11 items, met by nobody) leaves, not x (the fewest)')
        members = {'gen1': {**a, **b}, 'gen2': {**a, **b}, 'other': b, 'spec': a}
        self.assertEqual(['gen1', 'gen2', 'other'], common_items(members)[0],
                         'without anchors, a tie leaves on the key')
        self.assertEqual((['gen1', 'gen2', 'spec'], sorted(a)), common_items(members, ['spec']))

    def test_a_tie_is_judged_on_the_items_the_rank_was_computed_on(self):
        """Revérification à neuf du 2026-12-25 : the rank of a group compared on its common items is
        computed on the items ALL of them share ; the tie between two of them is judged there too,
        not on the wider items of that pair alone."""
        from wama.model_manager.services.internal_quality import indistinguishable_pairs
        noise_a, noise_b = [4, 5, 3, 6, 4, 5, 4, 3, 5, 4], [5, 4, 4, 5, 3, 6, 4, 4, 4, 5]
        self._population(1, 'enhancer:big', noise_a + [1] * 9, 'div2k_whole')
        self._population(2, 'enhancer:small', noise_b + [9] * 9 + [9], 'div2k_half')
        self._population(3, 'enhancer:mid', [4] * 10, 'div2k_few')
        pair = frozenset({'enhancer:big', 'enhancer:small'})
        lot = ['enhancer:big', 'enhancer:small', 'enhancer:mid']
        self.assertIn(pair, indistinguishable_pairs(lot, 'lpips', 'bicubic_x4_v1', 'lower',
                                                    common=True), 'alike on the 10 common items')
        self.assertNotIn(pair, indistinguishable_pairs(lot[:2], 'lpips', 'bicubic_x4_v1', 'lower',
                                                       common=True), 'apart on their 19')
        # Second reading (2026-12-25) : two models of the SAME population in a group compared on its
        # common items are judged on those items too, not on their whole population.
        self._population(4, 'enhancer:twin', noise_b + [9] * 9, 'div2k_whole_again')
        twin = frozenset({'enhancer:big', 'enhancer:twin'})
        self.assertIn(twin, indistinguishable_pairs(['enhancer:big', 'enhancer:twin', 'enhancer:mid'],
                                                    'lpips', 'bicubic_x4_v1', 'lower', common=True))
        self.assertNotIn(twin, indistinguishable_pairs(['enhancer:big', 'enhancer:twin'], 'lpips',
                                                       'bicubic_x4_v1', 'lower', common=True))

    def test_the_specialist_stays_in_the_common_items_when_the_lot_is_ranked(self):
        """Second reading (2026-12-25) : the models whose task carries the family asked (the
        translator for the translation note) leave the common items LAST when the draw RANKS the lot,
        as they do when a generalist is admitted beside them."""
        from types import SimpleNamespace

        from wama.model_manager.services.model_selector import _internal_values
        self._population(1, 'enhancer:gen1', [3] * 20, 'div2k_whole')
        self._population(2, 'enhancer:gen2', [4] * 20, 'div2k_whole_b')
        self._population(3, 'enhancer:other', [5] * 10, 'div2k_b', first=10)
        self._population(4, 'enhancer:spec', [1] * 10, 'div2k_a')
        batch = [SimpleNamespace(model_key=f'enhancer:{k}', capabilities={'task': task})
                 for k, task in (('gen1', 'text-generation'), ('gen2', 'text-generation'),
                                 ('other', 'text-generation'), ('spec', 'translation'))]
        internal = _internal_values(batch, family='translation')[0]
        self.assertIn(id(batch[3]), internal, 'the translator is ranked with the generalists')
        self.assertNotIn(id(batch[2]), internal, 'the generalist that meets it on nothing leaves')

    def _family_row(self, object_id, model_key, errors_per_item):
        """A bench row whose items are ranged by FAMILY (`internal_quality.FAMILIES_KEY`) : items
        0-9 are « faces », 10-19 « text »."""
        from wama.model_manager.services.internal_quality import FAMILIES_KEY
        row = self._items_row(object_id, model_key, errors_per_item)
        row.detail[FAMILIES_KEY] = {'faces': [f'img{k}' for k in range(10)],
                                    'text': [f'img{k}' for k in range(10, 20)],
                                    'empty': []}
        row.save()
        return row

    def test_the_family_asked_reads_the_measure_of_its_items(self):
        """2026-12-06, Fabien : « adapter la sélection automatique du modèle en fonction de ce qu'il
        fait le mieux ». « big » is better on the whole and on faces, « small » on text : a draw
        asking « text » reads the text items only ; a family no row ranges reads the whole."""
        from wama.model_manager.services.model_selector import select_model
        self._family_row(1, 'enhancer:big', [1] * 10 + [3] * 10)
        self._family_row(2, 'enhancer:small', [9] * 10 + [2] * 10)

        def drawn(family):
            return select_model(model_type='upscaling', quality_intent=100,
                                benchmark_family=family).model_key
        self.assertEqual('enhancer:big', drawn(None), 'no family : the whole measure')
        self.assertEqual('enhancer:small', drawn('text'))
        self.assertEqual('enhancer:big', drawn('faces'))
        self.assertEqual('enhancer:big', drawn('tables'), 'a family nobody measured : the whole')
        self.assertEqual('enhancer:big', drawn('empty'), 'a family with no item : the whole')

    def test_a_family_scale_is_said_apart_and_only_when_asked(self):
        self._family_row(1, 'enhancer:big', [1] * 10 + [3] * 10)
        self._family_row(2, 'enhancer:small', [9] * 10 + [2] * 10)
        self.assertEqual({''}, {s['family'] for s in internal_scores(['enhancer:big'])['enhancer:big']})
        scales = {s['family']: s for s in internal_scores(['enhancer:big', 'enhancer:small'],
                                                          family='text')['enhancer:small']}
        self.assertEqual(0.02, scales['text']['value'])
        self.assertEqual((1, 2), (scales['text']['rank'], scales['text']['population']))
        self.assertEqual(0.055, scales['']['value'], 'the whole row stays as it was')

    def _single_family_row(self, object_id, model_key, errors_per_item):
        """A row whose items ALL belong to one family (« text ») — like a model measured on code
        alone (banc `code-fix`, family `coding`)."""
        from wama.model_manager.services.internal_quality import FAMILIES_KEY
        row = self._items_row(object_id, model_key, errors_per_item)
        row.detail[FAMILIES_KEY] = {'text': [f'img{k}' for k in range(len(errors_per_item))],
                                    'empty': []}
        row.save()
        return row

    def test_a_single_family_row_counts_for_its_family_only(self):
        """Décision B1 of Fabien (2026-12-21) : a model measured on one family only (code) does not
        rank for every draw of its task (assistant, summary) — only for that family. Its scale is
        still read, said as its family's, with or without a family asked."""
        from wama.model_manager.services.model_selector import select_model
        self._single_family_row(1, 'enhancer:big', [9] * 20)
        self._single_family_row(2, 'enhancer:small', [1] * 20)

        def drawn(family):
            return select_model(model_type='upscaling', quality_intent=100,
                                benchmark_family=family).model_key
        self.assertEqual('enhancer:big', drawn(None),
                         'no family : the measure does not rank, the size decides as without it')
        self.assertEqual('enhancer:small', drawn('text'), 'its family : the measure ranks')
        for family in ('', 'text'):
            scales = internal_scores(['enhancer:big', 'enhancer:small'], family=family)
            self.assertEqual({'text'}, {s['family'] for s in scales['enhancer:small']},
                             f'asked {family!r} : the family part alone, never the whole row')

    def test_a_single_family_row_judges_no_model_dominated(self):
        """A model worse on code alone is not worse at everything its line does : the dominance
        (proposal to remove) reads whole rows only."""
        from wama.model_manager.services.internal_quality import dominance, item_measures
        self._single_family_row(1, 'enhancer:big', [9] * 20)
        self._single_family_row(2, 'enhancer:small', [1] * 20)
        self.assertEqual({}, item_measures(['enhancer:big', 'enhancer:small'], 'lpips',
                                           'bicubic_x4_v1', 'lower'))
        self.assertEqual(2, len(item_measures(['enhancer:big', 'enhancer:small'], 'lpips',
                                              'bicubic_x4_v1', 'lower', 'text')))
        self.assertEqual({}, dominance(['enhancer:big', 'enhancer:small'], lambda x, y: True))

    #: Two datasets of two usages (`USAGE_PROFILES`) : a meeting set, a lecture set.
    USAGE_CORPUS = {'meet': {'body': {'usage': {'speakers': 'many', 'overlap': 'some'}}},
                    'talk': {'body': {'usage': {'speakers': 'one', 'sound': 'room'}}}}

    def _usage_rows(self):
        """« big » is better on the lecture references and on the whole, « small » on the meeting
        ones ; the references carry their dataset's key in their name (`dataset_of_reference`), and
        their items, so that the paired comparison can tell the two apart."""
        for object_id, (model_key, set_key, errors) in enumerate(
                [('enhancer:big', 'meet', 30), ('enhancer:small', 'meet', 20),
                 ('enhancer:big', 'talk', 5), ('enhancer:small', 'talk', 40)], start=1):
            row = self._items_row(object_id, model_key, [errors] * 10)
            row.reference_sha256 = f'{set_key}-sha'
            row.reference_name = f'{set_key}_test_{object_id}'
            row.save()

    def test_the_usage_asked_reads_the_measure_of_the_sets_that_serve_it(self):
        """2026-12-19 (`WAMA_QUALITE §10.13` M5 marche 2, décision 2 : « une card tire sur la mesure
        de son usage, à défaut sur le jeu entier ») — the draw of a meeting card ranks on the
        meeting references ; a usage no set serves, or none, ranks on the whole ; the forecast
        says the usage it ranked on."""
        from unittest import mock

        from wama.model_manager.services.model_selector import select_model
        self._usage_rows()

        def drawn(usage):
            report = {}
            with mock.patch('wama.common.services.datasets.manifests',
                            return_value=self.USAGE_CORPUS):
                key = select_model(model_type='upscaling', quality_intent=100, usage=usage,
                                   report=report).model_key
            return key, report.get('basis', '')
        self.assertEqual('enhancer:big', drawn(None)[0], 'no usage : the whole measure')
        key, basis = drawn('meeting')
        self.assertEqual('enhancer:small', key)
        self.assertIn('usage Réunion', basis)
        self.assertEqual('enhancer:big', drawn('lecture')[0])
        self.assertEqual('enhancer:big', drawn('phone')[0], 'a usage no set serves : the whole')

    def test_a_family_a_draw_can_rank_on_is_carried_by_two_models(self):
        """What the Reader asks before sorting its pages : a type one model alone carries would
        not change the draw (it reads the whole measure), an empty one neither."""
        from wama.model_manager.services.internal_quality import measured_families
        self._family_row(1, 'enhancer:big', [1] * 20)
        self.assertEqual(set(), measured_families(), 'one model alone ranks nothing')
        self._family_row(2, 'enhancer:small', [2] * 20)
        self.assertEqual({'faces', 'text'}, measured_families())

    def _pair_row(self, object_id, model_key, errors_by_pair):
        """A row whose items are named `<pair>/<id>` and all belong to one family (« text ») — the
        shape of the FLORES+ note (`bench.read_translation_reference`)."""
        from wama.model_manager.services.internal_quality import FAMILIES_KEY, PER_ITEM_KEY
        row = self._items_row(object_id, model_key, [0])
        row.detail[PER_ITEM_KEY] = {f'{pair}/s{k}': [e, 100] for pair, errors in errors_by_pair.items()
                                    for k, e in enumerate(errors)}
        row.detail[FAMILIES_KEY] = {'text': list(row.detail[PER_ITEM_KEY])}
        row.save()
        return row

    def test_the_pair_asked_ranks_on_its_own_items_when_two_models_carry_it(self):
        """2026-12-25, Fabien : « la comparaison devrait se faire par couple de langues ». « big » is
        better on en-fr, « small » on en-pl and on the whole family : a draw for en-fr ranks on the
        en-fr items ; a pair carried by one model alone (en-de), or by nobody, ranks on the family ;
        the forecast says the pair it ranked on."""
        from wama.model_manager.services.model_selector import select_model
        self._pair_row(1, 'enhancer:big', {'en-fr': [1] * 10, 'en-pl': [9] * 10, 'en-de': [9] * 10})
        self._pair_row(2, 'enhancer:small', {'en-fr': [5] * 10, 'en-pl': [2] * 10})

        def drawn(pair):
            report = {}
            key = select_model(model_type='upscaling', quality_intent=100, benchmark_family='text',
                               item_group=pair, report=report).model_key
            return key, report.get('basis', '')
        key, basis = drawn('en-fr')
        self.assertEqual('enhancer:big', key)
        self.assertIn(', en-fr', basis)
        self.assertEqual('enhancer:small', drawn('en-pl')[0])
        self.assertEqual('enhancer:small', drawn(None)[0], 'no pair : the whole family')
        key, basis = drawn('en-de')
        self.assertEqual('enhancer:small', key, 'one model alone on the pair : the whole family')
        self.assertNotIn(', en-de', basis)
        self.assertEqual('enhancer:small', drawn('de-pt')[0], 'a pair nobody carries, nor its target')

    def test_a_pair_too_few_models_carry_falls_back_on_its_target_language_and_says_so(self):
        """2026-12-25, décision 5 de Fabien (« oui, mais il ne faut pas le faire en silence ») : de-fr
        is carried by nobody, en-fr by both — « big » wins on the French it writes, where the whole
        family would have chosen « small ». The forecast says it, the card console too ; a pair that
        ranks on itself says nothing more."""
        from types import SimpleNamespace

        from wama.common.catalog.measures import group_fallbacks
        from wama.common.utils.auto_model import group_fallback_said
        from wama.model_manager.services.model_selector import select_model
        self.assertEqual((['*-pl'], [], []),
                         (group_fallbacks('en-pl'), group_fallbacks(''), group_fallbacks('*-pl')))
        self._pair_row(1, 'enhancer:big', {'en-fr': [1] * 10, 'en-pl': [9] * 10})
        self._pair_row(2, 'enhancer:small', {'en-fr': [5] * 10, 'en-pl': [2] * 10})
        report = {}
        key = select_model(model_type='upscaling', quality_intent=100, benchmark_family='text',
                           item_group='de-fr', report=report).model_key
        self.assertEqual('enhancer:big', key)
        self.assertIn('vers fr, même langue cible', report['basis'])
        said = group_fallback_said('de-fr', report)
        self.assertIn('paire de-fr', said)
        self.assertIn('vers fr', said)
        report = {}
        select_model(model_type='upscaling', quality_intent=100, benchmark_family='text',
                     item_group='en-fr', report=report)
        self.assertEqual('', group_fallback_said('en-fr', report), 'the pair itself ranked')
        # Through the common resolution with a launch context : the console receives it.
        heard = []
        ctx = SimpleNamespace(console=lambda text, level='info': heard.append(text))
        from wama.common.utils.auto_model import resolve_model_choice
        resolve_model_choice('auto', spec={'model_type': 'upscaling', 'quality_intent': 100,
                                           'benchmark_family': 'text', 'item_group': 'de-fr'},
                             ctx=ctx)
        self.assertEqual(1, len(heard))
        self.assertIn('vers fr', heard[0])

    def test_a_pair_reads_only_the_items_named_after_it(self):
        """The pair part is DERIVED from the item names (nothing new is written to a note) : the items
        of `text/en-fr` are the « text » items that start with « en-fr/ » — never « en-fr-x/… »."""
        from wama.model_manager.services.internal_quality import (
            group_carriers, group_family, item_measures, measured_groups,
        )
        self._pair_row(1, 'enhancer:big', {'en-fr': [1] * 3, 'en-fr-x': [9] * 3})
        self._pair_row(2, 'enhancer:small', {'en-fr': [2] * 3})
        self.assertEqual('text/en-fr', group_family('text', 'en-fr'))
        self.assertEqual('', group_family('text', ''))
        measures = item_measures(['enhancer:big', 'enhancer:small'], 'lpips', 'bicubic_x4_v1',
                                 'lower', group_family('text', 'en-fr'))
        self.assertEqual({'en-fr/s0', 'en-fr/s1', 'en-fr/s2'},
                         {name for items in measures.values() for _origin, name in items})
        self.assertEqual(['en-fr'], measured_groups('text'), 'en-fr-x : one model alone')
        # The one count of « which pairs, measured by whom » (2026-12-25 review) : the draw and the
        # languages registry both read it.
        self.assertEqual({'en-fr': {'enhancer:big', 'enhancer:small'}, 'en-fr-x': {'enhancer:big'}},
                         group_carriers('text'))


class PrincipalScaleTest(TestCase):
    """Décision ④ of `WAMA_QUALITE §10.13` (2026-12-20) — two scales of ONE task on the same lots
    (the WER and the CER of a transcription) : the declared principal one ranks
    (`measures.PRINCIPAL_METRICS`), the other stays apart ; a task that declares none abstains."""

    def setUp(self):
        for object_id, (key, wer, cer) in enumerate([('asr:a', 0.30, 0.10), ('asr:b', 0.20, 0.15)],
                                                    start=1):
            for metric, value in (('wer', wer), ('cer', cer)):
                _bench_row(object_id, key, value, metric=metric, reference='talk-sha')

    def _values(self, task):
        from types import SimpleNamespace

        from wama.model_manager.services.model_selector import _internal_values
        models = [SimpleNamespace(model_key=k, capabilities={'task': task}) for k in ('asr:a', 'asr:b')]
        values = _internal_values(models)[0]
        return {m.model_key: values.get(id(m)) for m in models}

    def test_the_principal_scale_ranks_and_without_it_the_stage_abstains(self):
        ranked = self._values('transcription')
        self.assertGreater(ranked['asr:b'], ranked['asr:a'], 'the WER ranks : « b » is better')
        self.assertEqual({'asr:a': None, 'asr:b': None}, self._values('no-principal-task'),
                         'two scales, none principal : the stage abstains, as before')


class CostlierTwinsTest(SimpleTestCase):
    """`model_selector._without_costlier_twins` : the cheapest first, compared to the KEPT only —
    a tie does not carry over (A ≈ B and B ≈ C do not say A ≈ C)."""

    def _run(self, ties, costs):
        from types import SimpleNamespace

        from wama.model_manager.services.model_selector import _without_costlier_twins
        models = {name: SimpleNamespace(model_key=name) for name in 'ABC'}
        pairs = {frozenset((id(models[a]), id(models[b]))) for a, b in ties}
        kept, aside = _without_costlier_twins(
            list(models.values()), pairs, {id(models[n]): c for n, c in costs.items()})
        return [m.model_key for m in kept], [m.model_key for m in aside]

    def test_a_tie_does_not_carry_over(self):
        self.assertEqual((['A', 'C'], ['B']), self._run([('A', 'B'), ('B', 'C')],
                                                        {'A': 1, 'B': 2, 'C': 3}))

    def test_an_unknown_cost_never_sets_another_aside_and_equal_costs_stay(self):
        self.assertEqual((['A', 'B', 'C'], []), self._run([('A', 'B')], {'A': 2, 'B': 2, 'C': 1}))
        self.assertEqual((['A', 'C'], ['B']), self._run([('A', 'B')], {'A': 1, 'C': 3}),
                         'B has no cost : the worst of the lot, it gives way to A')


class QualityFloorTest(SimpleTestCase):
    """`model_selector._below_quality_floor` (2026-12-07) : twice the errors of the best, or under
    half its successes — read on WAMA's own error rates only, never inside the noise."""

    def _below(self, rates, *, ties=(), stage='internal', direction='lower'):
        from types import SimpleNamespace

        from wama.model_manager.services.model_selector import QualityLadder, _below_quality_floor
        models = {name: SimpleNamespace(model_key=name) for name in rates}
        ladder = QualityLadder({id(models[n]): -r for n, r in rates.items()}, False, stage,
                               ties=frozenset(frozenset((id(models[a]), id(models[b])))
                                              for a, b in ties),
                               direction=direction)
        return [m.model_key for m in _below_quality_floor(list(models.values()), ladder)]

    def test_both_faces_of_the_gap(self):
        self.assertEqual(['C'], self._below({'A': 0.01, 'B': 0.019, 'C': 0.03}),
                         'three times the errors')
        self.assertEqual(['C'], self._below({'A': 0.41, 'B': 0.65, 'C': 0.80}),
                         '18 % of successes against 59 %, though under twice the errors')

    def test_the_noise_the_other_stages_and_other_directions_set_nothing_aside(self):
        self.assertEqual([], self._below({'A': 0.01, 'C': 0.05}, ties=[('A', 'C')]))
        self.assertEqual([], self._below({'A': 0.01, 'C': 0.05}, stage='benchmark'))
        self.assertEqual([], self._below({'A': 0.01, 'C': 0.05}, direction='higher'))
