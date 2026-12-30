"""The guard of BOTH writing directions of a manifest (2026-11-08, Fabien).

A manifest is edited to apply a change to the registries (`ingest.write_back`) and regenerated
from them after a change (`manifest_export`). When both happen at once, the second writer erased
what the first had set, silently. Lived the same day: Albert stopped announcing the vision of its
models, the catalogue lost the `image` modality of three models that do see, and the export was
about to remove it from the versioned corpus.

One rule for both doors (`manifests/losses.py`): a fact present before and absent after is a LOSS,
and a loss is written only when explicitly accepted.
"""
import io
import json
import tempfile
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase

from wama.common.manifests.losses import changed_facts, describe_changes, lost_facts
from wama.model_manager.models import AIModel

KEY = 'huggingface:Org/Seer'


class LostFactsTest(SimpleTestCase):

    def test_a_removed_key_a_removed_item_and_an_emptied_value_are_losses(self):
        before = {'a': 1, 'caps': {'modalities': ['text', 'image']}, 'license': 'mit'}
        after = {'caps': {'modalities': ['text']}, 'license': ''}
        self.assertEqual(
            [('a', '1'), ('caps.modalities', '"image"'), ('license', '"mit"')],
            [(x['path'], x['lost']) for x in lost_facts(before, after)])

    def test_a_replaced_value_an_addition_and_a_new_order_are_not(self):
        before = {'description': 'Snapshot HF', 'modalities': ['text', 'image'], 'n': 4}
        after = {'description': 'A real description', 'modalities': ['image', 'text', 'audio'],
                 'n': 11, 'new': True}
        self.assertEqual([], lost_facts(before, after))

    def test_the_objects_of_a_list_are_matched_by_what_names_them(self):
        before = {'requires': [{'kind': 'library', 'key': 'a'}, {'kind': 'model', 'key': 'm'}],
                  'params': [{'name': 'x', 'help': 'h'}, {'name': 'y', 'help': 'g'}]}
        after = {'requires': [{'kind': 'model', 'key': 'm'}, {'kind': 'library', 'key': 'b'}],
                 'params': [{'name': 'y', 'help': 'g'}, {'name': 'x', 'help': ''}]}
        self.assertEqual(
            [('requires', 'library'), ('params[name=x].help', '"h"')],
            [(x['path'], 'library' if 'library' in x['lost'] else x['lost'])
             for x in lost_facts(before, after)])

    def test_the_provenance_of_a_rewritten_description_is_replaced_whole(self):
        """2026-11-09 : the 63 summaries rewritten in English cite other pages — 68 « losses » at
        the export, all addresses of the provenance they replaced. Only its disappearance is one."""
        old = {'origin': 'web', 'ref': ['https://a', 'https://b'], 'date': '2026-10-30'}
        new = {'origin': 'fiche', 'ref': ['https://c'], 'date': '2026-11-09'}
        self.assertEqual([], lost_facts({'extra_info': {'description_source': old}},
                                        {'extra_info': {'description_source': new}}))
        self.assertEqual(['extra_info.description_source'],
                         [x['path'] for x in lost_facts({'extra_info': {'description_source': old}},
                                                        {'extra_info': {'description_source': {}}})])
        # Counter-check: any other list keeps its items as facts.
        self.assertEqual(['extra_info.aliases'],
                         [x['path'] for x in lost_facts({'extra_info': {'aliases': ['a', 'b']}},
                                                        {'extra_info': {'aliases': ['c']}})][:1])

    def test_objects_sharing_a_key_are_not_confused(self):
        """The three bounds of a temperature setting all carry `field: model` (false positives at
        the first guarded export): they are named by ALL their natural keys, in any order."""
        bounds = [{'capability': 'params', 'field': 'model', 'param': 'temperature'},
                  {'capability': 'max_temperature', 'field': 'model'},
                  {'capability': 'min_temperature', 'field': 'model', 'mode': 'min'}]
        self.assertEqual([], lost_facts({'cap_from': bounds},
                                        {'cap_from': list(reversed(bounds))}))
        self.assertEqual(['cap_from[capability=params].param'],
                         [x['path'] for x in lost_facts(
                             {'cap_from': bounds},
                             {'cap_from': [{'capability': 'params', 'field': 'model'}, *bounds[1:]]})])

    def test_a_replacement_shows_all_that_changes_and_nothing_else(self):
        """D16 (2026-12-24): what is SHOWN before a manifest replaces another. An object put first does
        not make the others « change », an order is not a change, an absent field and an empty one are
        the same, and two long texts are shown from where they differ."""
        before = {'name': 'Trip', 'body': {'subjects': ['face', 'car'], 'signals': [{'key': 'speed', 'unit': 'm/s'}],
                                           'note': 'x' * 200 + 'old end'}}
        after = {'name': 'Trip', 'description': '', 'body': {
            'subjects': ['car', 'face', 'road'], 'note': 'x' * 200 + 'new end',
            'signals': [{'key': 'gaze'}, {'key': 'speed', 'unit': 'km/h'}]}}
        found = {c['path']: (c['was'], c['now']) for c in changed_facts(before, after)}
        self.assertEqual({'body.subjects': ('', '"road"'), 'body.signals': ('', '{"key": "gaze"}'),
                          'body.signals[key=speed].unit': ('"m/s"', '"km/h"')},
                         {k: v for k, v in found.items() if k != 'body.note'})
        self.assertTrue('old end' in found['body.note'][0] and 'new end' in found['body.note'][1], found)
        self.assertEqual([], changed_facts(before, json.loads(json.dumps(before))))
        self.assertEqual(['a : ajouté 1', 'b : retiré 2', 'c : 3 → 4'],
                         describe_changes(changed_facts({'b': 2, 'c': 3}, {'c': 4, 'a': 1}))[2:3]
                         + describe_changes(changed_facts({'b': 2, 'c': 3}, {'c': 4, 'a': 1}))[:2])


def _row(**fields):
    defaults = dict(name='Seer', model_type='llm', source='huggingface', is_downloaded=True,
                    capabilities={'task': 'text-generation', 'modalities': ['text', 'image']})
    defaults.update(fields)
    return AIModel.objects.create(model_key=KEY, **defaults)


class ExportRefusesALossTest(TestCase):
    """Registries → manifest: the file on disk may carry a fact the registry lost."""

    def _export(self, out, **options):
        call_command('manifest_export', KEY, kind='model', out=out, verbosity=0,
                     stdout=options.pop('stdout', mock.MagicMock()), **options)
        from wama.common.management.commands.manifest_export import _nom_fichier
        return json.loads((Path(out) / f"{_nom_fichier(KEY)}.json").read_text(encoding='utf-8'))

    def test_a_lost_modality_is_not_written_until_accepted(self):
        row = _row()
        with tempfile.TemporaryDirectory() as out:
            self.assertIn('image', self._export(out)['body']['capabilities']['modalities'])
            row.capabilities = {**row.capabilities, 'modalities': ['text']}
            row.save(update_fields=['capabilities'])
            with self.assertRaises(CommandError):
                self._export(out)
            on_disk = json.loads(next(Path(out).glob('*.json')).read_text(encoding='utf-8'))
            self.assertIn('image', on_disk['body']['capabilities']['modalities'],
                          'the file keeps the fact')
            written = self._export(out, accept_losses=True)
            self.assertEqual(['text'], written['body']['capabilities']['modalities'])

    def test_a_lifted_fact_is_written_and_any_other_loss_still_refused(self):
        """2026-11-11 : la dorsale d'ACE-Step rendue aux choix gardait au corpus son exclusion — la
        garde tenait la levée pour une perte. Le geste qui lève la déclare (`--lifted`)."""
        row = _row(extra_info={'exclusion': {'by': 'uninstall', 'date': '2026-11-11'}})
        lifted = ['body.extra_info.exclusion']
        with tempfile.TemporaryDirectory() as out:
            self.assertIn('exclusion', self._export(out)['body']['extra_info'])
            row.extra_info = {}
            row.capabilities = {**row.capabilities, 'modalities': ['text']}
            row.save(update_fields=['extra_info', 'capabilities'])
            with self.assertRaises(CommandError):        # la modalité perdue n'est pas levée
                self._export(out, lifted=lifted)
            row.capabilities = {**row.capabilities, 'modalities': ['text', 'image']}
            row.save(update_fields=['capabilities'])
            with self.assertRaises(CommandError):        # contre-épreuve : sans la déclaration
                self._export(out)
            self.assertNotIn('exclusion', self._export(out, lifted=lifted)['body'].get('extra_info') or {})

    def test_check_names_the_loss_and_writes_nothing(self):
        row = _row()
        with tempfile.TemporaryDirectory() as out:
            self._export(out)
            row.capabilities = {**row.capabilities, 'modalities': ['text']}
            row.save(update_fields=['capabilities'])
            report = io.StringIO()
            with self.assertRaises(SystemExit):
                call_command('manifest_export', KEY, kind='model', out=out, check=True,
                             verbosity=0, stdout=report)
            self.assertIn('PERTE', report.getvalue())
            self.assertIn('capabilities.modalities : "image"', report.getvalue())

    def test_a_change_without_loss_is_written_as_before(self):
        """Counter-check: a fact ADDED or REPLACED is not a loss — the export writes it."""
        row = _row()
        with tempfile.TemporaryDirectory() as out:
            self._export(out)
            row.capabilities = {**row.capabilities, 'modalities': ['text', 'image', 'audio']}
            row.save(update_fields=['capabilities'])
            self.assertIn('audio', self._export(out)['body']['capabilities']['modalities'])


class AnUninstalledModelLeavesTheAppsThatCitedItTest(TestCase):
    """2026-12-01 : `huggingface:unsloth/flux-3-image-klein-GGUF`, uninstalled by the route on
    11-12, stayed required by the imager's manifest — the export following the uninstall
    (`corpus.follow_apps`) refused its removal as a LOSS, and the imager's manifest stopped following
    the app. A declared uninstall (`uninstalled_at`) is no loss ; a row gone from the catalogue
    still is."""

    APP = 'converter'
    GONE = 'huggingface:Org/Uninstalled'

    def setUp(self):
        AIModel.objects.create(model_key=self.GONE, name='Uninstalled', model_type='diffusion',
                               source='huggingface', is_downloaded=False,
                               extra_info={'uninstalled_at': '2026-11-12T00:00:00+00:00'})
        # The registries' side is the corpus file as it is : an app's extraction costs two
        # minutes cold, and the guard under test is the export's, not the extraction's.
        from wama.common.manifests.corpus import corpus_folder
        self.extracted = json.loads((corpus_folder('app') / f'{self.APP}.json')
                                    .read_text(encoding='utf-8'))

    def _export(self, out):
        with mock.patch('wama.common.manifests.ingest.extract',
                        side_effect=lambda kind, key: json.loads(json.dumps(self.extracted))), \
                mock.patch('wama.common.manifests.ingest.resolve_requires', return_value=([], [])):
            # The references of a real app are not under test : the models it requires have no row
            # in a test database, its libraries no package in a worktree (red since 2026-12-16).
            call_command('manifest_export', self.APP, kind='app', out=out, verbosity=0,
                         stdout=mock.MagicMock())
        return Path(out) / f'{self.APP}.json'

    def _cite(self, path, key):
        manifest = json.loads(path.read_text(encoding='utf-8'))
        manifest.setdefault('requires', []).append({'kind': 'model', 'key': key})
        path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + '\n',
                        encoding='utf-8')

    def test_the_file_is_read_without_the_uninstalled_models_it_cites(self):
        from wama.common.management.commands.manifest_export import _without_uninstalled_models
        kept = 'huggingface:Org/Kept'
        manifest = {'requires': [{'kind': 'model', 'key': self.GONE}, {'kind': 'model', 'key': kept},
                                 {'kind': 'library', 'key': self.GONE}],
                    'body': {'models': {'catalog_keys': [kept, self.GONE]},
                             'help_fallback': {self.GONE: 'aide', kept: 'aide'},
                             'aliases': [self.GONE]}}
        # Only CITATIONS go : a requirement, a catalogue key, an entry keyed by the model — the same
        # string elsewhere is a fact of its own (revérification of 2026-12-01).
        self.assertEqual({'requires': [{'kind': 'model', 'key': kept},
                                       {'kind': 'library', 'key': self.GONE}],
                          'body': {'models': {'catalog_keys': [kept]},
                                   'help_fallback': {kept: 'aide'}, 'aliases': [self.GONE]}},
                         _without_uninstalled_models(manifest))

    def test_the_citation_of_an_uninstalled_model_goes_and_an_absent_row_is_still_guarded(self):
        with tempfile.TemporaryDirectory() as out:
            path = self._export(out)
            self._cite(path, self.GONE)
            text = self._export(out).read_text(encoding='utf-8')
            self.assertNotIn(self.GONE, text, 'the declared removal is written')
            # Counter-proof : a model with NO row (a base that lost it) is still a loss.
            self._cite(path, 'huggingface:Org/NoRowAnyMore')
            with self.assertRaises(CommandError):
                self._export(out)
            self.assertIn('huggingface:Org/NoRowAnyMore', path.read_text(encoding='utf-8'))


class ApplyRefusesALossTest(TestCase):
    """Manifest → registries: a manifest written before a change would revert it."""

    def _manifest(self, license_id):
        from wama.common.manifests.ingest import extract
        manifest = extract('model', KEY)
        manifest['body'].setdefault('identity', {})['license'] = license_id
        return manifest

    def test_a_late_manifest_does_not_erase_a_fact_until_accepted(self):
        from wama.common.manifests.ingest import write_back
        _row(license='mit')
        result = write_back(self._manifest(''), apply=True)
        self.assertEqual(['body.identity.license'], [x['path'] for x in result['losses']])
        self.assertEqual('mit', AIModel.objects.get(model_key=KEY).license,
                         'nothing written: the savepoint was rolled back')
        write_back(self._manifest(''), apply=True, accept_losses=True)
        self.assertEqual('', AIModel.objects.get(model_key=KEY).license)

    def test_a_manifest_that_loses_nothing_applies(self):
        """Counter-check: a replaced value is applied, with no refusal."""
        from wama.common.manifests.ingest import write_back
        _row(license='mit')
        result = write_back(self._manifest('apache-2.0'), apply=True)
        self.assertNotIn('losses', result)
        self.assertEqual('apache-2.0', AIModel.objects.get(model_key=KEY).license)
