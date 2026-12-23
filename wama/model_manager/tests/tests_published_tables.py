"""OFFICIAL tables as benchmark sources (2026-10-29, Fabien: « pour 2, les tableaux officiels » —
« compléter la mesure à priori depuis les sources externes du mieux que l'on peut pour débloquer
la sélection auto des modèles »).

Measured that day: 111 installed models without a score. Their authors' tables (Ultralytics docs,
the olmOCR-2 card) and a single-harness French leaderboard (Linagora) score 30 of them. A row is
tied to OUR model by an EXACT identity only — the weight file of a GitHub repository, or a Hub
repository — never by a resemblance: a face fine-tune of YOLOv8 is not YOLOv8 on COCO.
"""
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from wama.model_manager.models import AIModel
from wama.model_manager.services import benchmark_sync as b

ULTRA_PAGE = """
!!! tip "Performance"

    === "Detection (COCO)"

        See [Detection Docs](../tasks/detect.md) for usage examples.

        | Model                                       | size<br><sup>(pixels)</sup> | mAP<sup>val<br>50-95</sup> | Speed<br><sup>CPU ONNX<br>(ms)</sup> |
        | ------------------------------------------- | --------------------------- | -------------------------- | ------------------------------------ |
        | [YOLO11n](https://platform.ultralytics.com/x) | 640                       | 39.5                       | **56.1 ± 0.8**                       |
        | [YOLO11x](https://platform.ultralytics.com/y) | 640                       | **54.7**                   | 462.8 ± 6.7                          |

    === "Segmentation (COCO)"

        | Model                                           | size<br><sup>(pixels)</sup> | mAP<sup>box<br>50-95</sup> | mAP<sup>mask<br>50-95</sup> |
        | ----------------------------------------------- | --------------------------- | -------------------------- | --------------------------- |
        | [YOLO11n-seg](https://platform.ultralytics.com/z) | 640                       | 38.9                       | 32.0                        |
"""

CARD_PAGE = """
## olmOCR-Bench Scores

<table>
  <thead><tr><th align="left"><strong>Model</strong></th><th>ArXiv</th><th>Overall</th></tr></thead>
  <tbody>
    <tr><td align="left">olmOCR pipeline v0.4.0 with olmOCR-2-7B-1025</td><td>82.9</td><td>82.3 ± 1.1</td></tr>
    <tr><td align="left">olmOCR pipeline v0.4.0 with olmOCR-2-7B-1025-FP8</td><td>83.0</td><td>82.4 ± 1.1</td></tr>
  </tbody>
</table>
"""


def _spec(**kw):
    base = {'format': 'markdown', 'after': '=== "Detection (COCO)"', 'column': 'mAP<sup>val'}
    return {**base, **kw}


class TableRowsTest(SimpleTestCase):

    def test_a_markdown_table_after_its_anchor_gives_names_and_the_declared_column(self):
        self.assertEqual([('YOLO11n', 39.5), ('YOLO11x', 54.7)], b.table_rows(ULTRA_PAGE, _spec()))
        seg = _spec(after='=== "Segmentation (COCO)"', column='mAP<sup>mask')
        self.assertEqual([('YOLO11n-seg', 32.0)], b.table_rows(ULTRA_PAGE, seg),
                         'the mask column, not the box column next to it')

    def test_an_html_table_gives_the_overall_cell(self):
        spec = {'format': 'html', 'after': '## olmOCR-Bench Scores', 'column': 'Overall'}
        self.assertEqual([('olmOCR pipeline v0.4.0 with olmOCR-2-7B-1025', 82.3),
                          ('olmOCR pipeline v0.4.0 with olmOCR-2-7B-1025-FP8', 82.4)],
                         b.table_rows(CARD_PAGE, spec))

    def test_a_moved_table_gives_nothing_never_another_column(self):
        self.assertEqual([], b.table_rows(ULTRA_PAGE, _spec(after='=== "Pose (COCO)"')))
        self.assertEqual([], b.table_rows(ULTRA_PAGE, _spec(column='mAP<sup>test')))


class ExactIdentityTest(SimpleTestCase):

    def test_a_github_weight_is_its_repository_and_its_file(self):
        row = AIModel(model_key='anonymizer:yolo:yolo11n.pt', platform_ref='github:ultralytics/assets')
        self.assertIn('ultralytics/assets/yolo11n.pt', b._local_repos(row))
        # Counter-check: a fine-tune of another origin has its own identity, not COCO's.
        face = AIModel(model_key='anonymizer:yolo:yolov8n_face_plate_720p.pt', platform_ref='')
        self.assertFalse({r for r in b._local_repos(face) if r.startswith('ultralytics/')})

    def test_the_github_repository_accessor(self):
        from wama.common.external_sources import github_repo
        self.assertEqual('ultralytics/assets', github_repo('github:ultralytics/assets'))
        self.assertEqual('Phhofm/models', github_repo('github:Phhofm/models/releases/tag/4x'))
        self.assertEqual('', github_repo('huggingface:org/model'))


def _response(text='', payload=None, status=200):
    return SimpleNamespace(text=text, status_code=status, json=lambda: payload,
                           raise_for_status=lambda: None)


class LoadPublishedTablesTest(SimpleTestCase):

    def test_rows_become_entries_with_their_exact_identity(self):
        specs = (
            {'table': 'ultra', 'host': 'published_tables', 'path': 'u.md', 'format': 'markdown',
             'after': '=== "Detection (COCO)"', 'column': 'mAP<sup>val', 'category': 'detect-coco',
             'scale': 'coco_box_map50_95', 'asset_repo': 'ultralytics/assets'},
            {'table': 'card', 'host': 'huggingface', 'path': 'c.md', 'format': 'html',
             'after': '## olmOCR-Bench Scores', 'column': 'Overall',
             'category': 'ocr-olmocr-bench', 'scale': 'hf_bench:allenai/olmOCR-bench:overall',
             'rows': {'olmOCR pipeline v0.4.0 with olmOCR-2-7B-1025': 'allenai/olmOCR-2-7B-1025'}},
        )
        pages = {'u.md': ULTRA_PAGE, 'c.md': CARD_PAGE}
        with mock.patch.object(b, 'PUBLISHED_TABLES', specs), \
                mock.patch('requests.get', side_effect=lambda url, **kw: _response(
                    pages[url.rsplit('/', 1)[-1]])):
            by_category, _ = b.load_published_tables()
        self.assertEqual(['ultralytics/assets/yolo11n.pt', 'ultralytics/assets/yolo11x.pt'],
                         [e['repo'] for e in by_category['detect-coco']])
        ocr = by_category['ocr-olmocr-bench']
        self.assertEqual([('allenai/olmocr-2-7b-1025', 82.3)], [(e['repo'], e['value']) for e in ocr],
                         'only the DECLARED row — the FP8 row is not our weight')
        self.assertEqual(b.PROVENANCE_SELF_DECLARED, ocr[0]['provenance'])


class LoadLinagoraTest(SimpleTestCase):

    def _run(self, runs):
        tree = {'tree': [{'path': f'benchmarks/sota/results/{name}/metadata.json'} for name in runs]}

        def session_get(url, **kw):
            run = url.split('/results/')[1].split('/')[0]
            repo, wer, missing = runs[run]
            if url.endswith('metadata.json'):
                return _response(payload={'model_info': {'hf': repo}})
            dataset = url.rsplit('/', 1)[-1][:-5]
            if dataset == missing:
                return _response(status=404)
            return _response(payload={'wer_nocasepunc': {'wer': wer}})

        session = SimpleNamespace(get=session_get)
        with mock.patch('requests.get', return_value=_response(payload=tree)), \
                mock.patch('requests.Session', return_value=session):
            return b.load_linagora_asr()[0]['speech-to-text-fr-linagora']

    def test_the_mean_of_the_seven_datasets_the_best_decoder_and_the_author_s_own(self):
        entries = self._run({
            'kyutai': ('kyutai/stt-1b-en_fr-trfs', 19.0, None),
            'linto-ctc': ('linagora/linto_stt_fr_fastconformer_pc', 14.0, None),
            'linto-rnnt': ('linagora/linto_stt_fr_fastconformer_pc', 13.0, None),
            'partial': ('someone/partial-asr', 5.0, 'SUMM-RE_max30'),
        })
        by_repo = {e['repo']: e for e in entries}
        self.assertEqual(19.0, by_repo['kyutai/stt-1b-en_fr-trfs']['value'])
        self.assertEqual(13.0, by_repo['linagora/linto_stt_fr_fastconformer_pc']['value'],
                         'one model, two decoders: the best')
        self.assertNotIn('someone/partial-asr', by_repo, 'without the seven datasets: no score')
        self.assertEqual(b.PROVENANCE_INDEPENDENT, by_repo['kyutai/stt-1b-en_fr-trfs']['provenance'])
        self.assertEqual(b.PROVENANCE_SELF_DECLARED,
                         by_repo['linagora/linto_stt_fr_fastconformer_pc']['provenance'])


class LoadPiimbTest(SimpleTestCase):
    """The PII Masking Benchmark (2026-12-23): `pii-detection` had no score at all. One harness,
    six datasets, one JSON per model and per dataset at a pinned revision."""

    def _run(self, runs):
        import json
        import tempfile
        from pathlib import Path
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for run, (name, scores) in runs.items():
            folder = Path(tmp.name) / 'results' / run
            folder.mkdir(parents=True)
            (folder / 'model_meta.json').write_text(
                json.dumps({'name': name, 'n_parameters': 300_000_000}), encoding='utf-8')
            for ds, score in scores.items():
                (folder / f'{ds}.json').write_text(
                    json.dumps({'scores': {'test': [{'main_score': score}]}}), encoding='utf-8')

        def snapshot(repo, **kw):
            self.assertEqual(b.PIIMB_REVISION, kw.get('revision'), 'the pinned revision, always')
            return tmp.name

        with mock.patch('huggingface_hub.snapshot_download', side_effect=snapshot):
            return b.load_piimb()[0]['pii-detection']

    def test_an_unreadable_set_is_an_unavailable_source_never_a_partial_population(self):
        with mock.patch('huggingface_hub.snapshot_download', side_effect=OSError('429')), \
                self.assertRaises(b.SourceUnavailable):
            b.load_piimb()
        # A run missing one of its files at the pinned revision is an incomplete download.
        missing = {'org__a__float32': ('org/a', dict.fromkeys(b.PIIMB_DATASETS, 0.8)),
                   'org__b__float32': ('org/b', dict.fromkeys(b.PIIMB_DATASETS[:5], 0.8))}
        with self.assertRaises(b.SourceUnavailable):
            self._run(missing)

    def test_the_mean_f2_of_the_six_datasets_the_best_precision_and_never_fewer(self):
        six = dict.fromkeys(b.PIIMB_DATASETS, 0.9)
        entries = self._run({
            'fastino__gliner2-privacy-filter-PII-multi__float32':
                ('fastino/gliner2-privacy-filter-PII-multi', six),
            'org__filter__bfloat16': ('org/filter', dict.fromkeys(b.PIIMB_DATASETS, 0.5)),
            'org__filter__float32': ('org/filter', dict.fromkeys(b.PIIMB_DATASETS, 0.6)),
            'org__partial__float32': ('org/partial', {**dict.fromkeys(b.PIIMB_DATASETS[:5], 0.99),
                                                      b.PIIMB_DATASETS[5]: None}),
        })
        by_repo = {e['repo']: e for e in entries}
        gliner = by_repo['fastino/gliner2-privacy-filter-pii-multi']
        self.assertEqual((90.0, 0.3), (gliner['value'], gliner['size_b']))
        self.assertEqual(b.PROVENANCE_INDEPENDENT, gliner['provenance'])
        self.assertEqual(60.0, by_repo['org/filter']['value'], 'one model, two precisions: the best')
        self.assertNotIn('org/partial', by_repo, 'without the six datasets: no score')

    def test_a_pii_model_reads_the_bench_by_its_exact_repository_only(self):
        sources = {'piimb': {'pii-detection': [
            {'name': 'bardsai/eu-pii-anonimization-multilang', 'slug': 'bardsai/eu-pii-anonimization-multilang',
             'repo': 'bardsai/eu-pii-anonimization-multilang', 'identity': None, 'value': 70.0,
             'provenance': b.PROVENANCE_INDEPENDENT}]}}
        older = AIModel(model_key='huggingface:bardsai/eu-pii-anonimization-multilang',
                        name='eu-pii-anonimization-multilang',
                        platform_ref='huggingface:bardsai/eu-pii-anonimization-multilang',
                        capabilities={'task': 'pii-detection'})
        self.assertEqual(['pii-detection'], b._local_categories(older))
        bench, _ = b._benchmark_for_category(older, 'pii-detection', None, sources)
        self.assertEqual((70.0, 'piimb_f2_6_datasets', 'repo'),
                         (bench['value'], bench['scale'], bench['matched_by']))
        # Counter-check: the v3 we install is another model — the v1 score is not its own.
        v3 = AIModel(model_key='huggingface:bardsai/eu-pii-anonimization-multilang-v3',
                     name='eu-pii-anonimization-multilang-v3',
                     platform_ref='huggingface:bardsai/eu-pii-anonimization-multilang-v3',
                     capabilities={'task': 'pii-detection'})
        self.assertIsNone(b._benchmark_for_category(v3, 'pii-detection', None, sources)[0])


class LoadMvsepTest(SimpleTestCase):
    """MVSep (2026-12-23, Fabien: « oui, branche MVSep »): stem separation had no score. The site
    computes the SDR itself on fixed sets; it names algorithms freely, with no repository — a row
    scores one of our models only when `MVSEP_ROWS` declares it, under its exact name."""

    def _pages(self, by_type, fail_at=None):
        """A fake API, paginated by `MVSEP_PAGE` like the real one."""
        def get(url, params=None, **kw):
            if fail_at is not None and params['start'] == fail_at:
                raise OSError('timeout')
            rows = by_type.get(params['dataset_type'], [])
            page = rows[params['start']:params['start'] + params['limit']]
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {'data': page})
        return mock.patch('requests.get', side_effect=get)

    @staticmethod
    def _row(row_id, name, combined=0, **sdr):
        return {'id': row_id, 'algo_name': name, 'is_ensemble': combined,
                **{f'sdr_{k}': v for k, v in sdr.items()}}

    def test_the_mean_sdr_of_the_bench_stems_per_stem_scores_and_never_fewer(self):
        four = dict(vocals=8.0, drums=11.0, bass=12.0, other=5.0)
        multisong = [self._row(262, 'Demucs4 HT (htdemucs_ft)', **four),
                     self._row(1, 'Some ensemble', combined=1, **four),
                     self._row(2, 'Vocals only', vocals=10.0, drums=-1000, bass=-1000, other=-1000)]
        # More rows than a page: the reader follows the pages and reads each row once.
        multisong += [self._row(100 + i, f'other {i}', **four) for i in range(b.MVSEP_PAGE)]
        with self._pages({1: multisong, 10: []}):
            loaded, reasons = b.load_mvsep()
        entries = {e['row']: e for e in loaded['source-separation-multisong']}
        demucs = entries[262]
        self.assertEqual((9.0, 'facebookresearch/demucs/htdemucs_ft', 'mvsep_multisong_sdr_4_stems'),
                         (demucs['value'], demucs['repo'], demucs['scale']))
        self.assertEqual(four, demucs['family_scores'], 'each stem kept for a per-stem draw')
        self.assertNotIn(1, entries, 'an ensemble is not a model one installs')
        self.assertNotIn(2, entries, 'without every stem of the set: no score')
        self.assertEqual(1 + b.MVSEP_PAGE, len(entries))
        self.assertIn('source-separation-drums', reasons, 'an empty set says so')

    def test_the_set_s_own_stems_are_not_a_model_and_listening_measures_are_kept(self):
        """Measured on 2026-12-23, after the first commit: the site ranks the set's original stems,
        re-encoded (wav, mp3, m4a), at the top of the mix bench — up to 115 dB, with no field that
        tells them apart. Counted, they shifted every percentile. Bleedless and fullness (what
        leaks in, what is kept: the artefacts one hears) are kept per stem, not ranked."""
        four = dict(vocals=8.0, drums=11.0, bass=12.0, other=5.0)
        reference = self._row(8705, 'Multisong dataset (Original stems, wav)',
                              vocals=115.0, drums=115.0, bass=115.0, other=115.0)
        model = {**self._row(7, 'A model', **four),
                 'metrics': 'Metric bleedless for vocals: 37.05\nMetric fullness for vocals: 16.7'
                            '\nMetric bleedless for guitar: 3.1\nMetric sdr for drums: 11.0'}
        with self._pages({1: [reference, model], 10: []}):
            loaded, _ = b.load_mvsep()
        entries = {e['row']: e for e in loaded['source-separation-multisong']}
        self.assertEqual([7], list(entries), 'the set itself is not in the population')
        self.assertEqual({'vocals': {'bleedless': 37.05, 'fullness': 16.7}}, entries[7]['listening'],
                         'a stem outside the bench, or another measure, is not taken')
        self.assertEqual({}, b._mvsep_listening(None, ('vocals',)), 'old rows have none')

    def test_an_unreadable_page_is_an_unavailable_set_never_a_partial_population(self):
        rows = [self._row(i, f'm{i}', vocals=1.0, drums=1.0, bass=1.0, other=1.0)
                for i in range(b.MVSEP_PAGE * 2)]
        with self._pages({1: rows, 10: rows}, fail_at=b.MVSEP_PAGE), \
                self.assertRaises(b.SourceUnavailable):
            b.load_mvsep()

    def test_a_declared_row_renamed_on_the_site_scores_nothing(self):
        five = dict(kick=14.0, snare=10.0, toms=10.0, hh=3.0, cymbals=6.0)
        drums = [self._row(8195, 'DrumSep by someone else', **five)]
        with self._pages({1: [], 10: drums}):
            loaded, reasons = b.load_mvsep()
        self.assertEqual('', loaded['source-separation-drums'][0]['repo'])
        self.assertIn('8195', reasons['source-separation-drums'])

    def test_a_demucs_model_reads_the_mix_bench_and_a_drum_model_the_drum_bench(self):
        entry = {'name': 'Demucs4 HT (htdemucs_ft)', 'slug': 'Demucs4 HT (htdemucs_ft)',
                 'repo': 'facebookresearch/demucs/htdemucs_ft', 'identity': None, 'value': 9.34,
                 'family_scores': {'drums': 11.24}, 'row': 262,
                 'scale': 'mvsep_multisong_sdr_4_stems', 'provenance': b.PROVENANCE_INDEPENDENT}
        sources = {'mvsep': {'source-separation-multisong': [entry]}}
        demucs = AIModel(model_key='demucs:htdemucs_ft', name='Demucs v4 — 4 stems (fine-tuned)',
                         platform_ref='github:facebookresearch/demucs',
                         capabilities={'task': 'audio-source-separation'})
        self.assertEqual(['source-separation-multisong', 'source-separation-drums'],
                         b._local_categories(demucs))
        bench, _ = b._benchmark_for_category(demucs, 'source-separation-multisong', None, sources)
        self.assertEqual((9.34, 'repo', {'drums': 11.24}),
                         (bench['value'], bench['matched_by'], bench['family_scores']))
        # Counter-check: the 6-stem weights are another model — the 4-stem row is not theirs.
        six = AIModel(model_key='demucs:htdemucs_6s', name='Demucs v4 — 6 stems',
                      platform_ref='github:facebookresearch/demucs',
                      capabilities={'task': 'audio-source-separation'})
        self.assertIsNone(b._benchmark_for_category(six, 'source-separation-multisong', None,
                                                    sources)[0])


class MatchingTest(SimpleTestCase):

    def test_a_yolo_row_gets_its_author_s_value_and_a_face_fine_tune_does_not(self):
        sources = {'published_tables': {'detect-coco': [
            {'name': 'YOLO11n', 'slug': 'YOLO11n', 'repo': 'ultralytics/assets/yolo11n.pt',
             'identity': None, 'value': 39.5, 'scale': 'coco_box_map50_95',
             'provenance': b.PROVENANCE_SELF_DECLARED}]}}
        yolo = AIModel(model_key='anonymizer:yolo:yolo11n.pt', name='yolo11n.pt',
                       platform_ref='github:ultralytics/assets', capabilities={'task': 'detect'})
        self.assertEqual(['detect-coco'], b._local_categories(yolo))
        bench, _ = b._benchmark_for_category(yolo, 'detect-coco', None, sources)
        self.assertEqual((39.5, 'coco_box_map50_95', 'repo'),
                         (bench['value'], bench['scale'], bench['matched_by']))
        self.assertIsNone(bench['percentile_rank'], 'an author table never gives a rank')
        face = AIModel(model_key='anonymizer:yolo:yolov8n_face_plate_720p.pt',
                       name='yolov8n_face_plate_720p.pt', capabilities={'task': 'detect'})
        self.assertIsNone(b._benchmark_for_category(face, 'detect-coco', None, sources)[0])

    def test_french_transcription_keeps_open_asr_first_and_linagora_second(self):
        self.assertEqual(('speech-to-text-fr', 'speech-to-text-fr-linagora', 'speech-to-text'),
                         b.TASK_TO_BENCH_CATEGORY['transcription'])

    def test_author_tables_are_not_a_discovery_source(self):
        loaded = []
        with mock.patch.object(b, '_load_source',
                               side_effect=lambda s, cache='read': loaded.append(s['key']) or ({}, {})):
            b.leaderboard_repos()
        self.assertNotIn('published_tables', loaded)
        self.assertIn('linagora_asr', loaded, 'a single-harness leaderboard does rank a population')
        self.assertIn('piimb', loaded, 'so does the PII Masking Benchmark')
        self.assertNotIn('mvsep', loaded, 'MVSep names no repository: nothing to propose')
