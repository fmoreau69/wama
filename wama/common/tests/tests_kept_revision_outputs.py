"""Les fichiers de RÉVISION gardés — reste 2 de la marche 8a (`WAMA_COLLABORATION §7.2`).

POURQUOI (2026-10-13). Une révision désignait le fichier VIVANT par son chemin et son empreinte :
la relance suivante, ou la correction du fond à la main, réécrivait au même chemin, et la révision
ne pouvait plus que dire « le fichier a changé depuis » (`outputs_changed_since`). Revenir à la
version précédente était impossible (constat de Fabien sur le Writer). Décision du jour : une app
qui le DÉCLARE garde la copie des fichiers de ses 20 dernières révisions + des publiées. Depuis le
2026-12-02 (Fabien : « on conserve tout ») : de TOUTES ses révisions, sauf limite du compte.

Le contrat, pour CHAQUE modèle installé qui porte la liste (`KeptOutputsMixin`), sans en nommer un :
  - une révision copie ses fichiers de sortie, et la copie ne bouge plus quand le vivant change ;
  - un contenu INCHANGÉ ne se recopie pas : la version pointe la copie que la card garde déjà ;
  - au-delà de la limite du COMPTE (`accounts.limits`, 0 = toutes), la copie part et la révision le
    dit (`purged`) — une révision PUBLIÉE garde la sienne, une copie encore pointée reste ;
  - une app qui ne le déclare pas ne copie rien ;
  - la liste est vue par le retrait d'une card (elle est déclarée à la rétention), et une copie
    de la card (⧉) repart sans elle.
Aucun modèle porteur installé (clone sans jumelle Writer) : sauté, en le disant.
"""
import os
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.db import models
from django.test import SimpleTestCase, TestCase, override_settings


def _keeping_models():
    from django.apps import apps

    from wama.common.services.revisions import KEPT_FIELD
    return [m for m in apps.get_models()
            if any(f.name == KEPT_FIELD for f in m._meta.concrete_fields)]


class KeptPathTest(SimpleTestCase):

    def test_the_copy_lives_beside_the_file_numbered_by_its_revision(self):
        from wama.common.services.revisions import kept_path
        self.assertEqual('users/1/writer/drafts/revisions/7_draft.r3.md',
                         kept_path('users/1/writer/drafts/7_draft.md', 3))
        self.assertEqual('users/1/x/revisions/sans_extension.r1', kept_path('users/1/x/sans_extension', 1))

    def test_a_state_kept_before_its_first_correction_says_where_it_comes_from(self):
        """2026-11-10 : a field no process of the item writes was SUPPLIED ; an output, or an item
        with no pipeline at all, was produced. Without a pipeline the rule must not fail : the
        first correction would then lose the original, `ensure_kept` swallowing the error."""
        from types import SimpleNamespace
        from unittest import mock
        from wama.common.models import ItemRevision
        from wama.common.services import process_pipeline, revisions
        pipeline = SimpleNamespace(specs=[SimpleNamespace(outputs=('score_file',))])
        cases = ((pipeline, 'score_file', ItemRevision.ORIGIN_PROCESS),
                 (pipeline, 'reference_score', ItemRevision.ORIGIN_SUPPLIED),
                 (None, 'reference_score', ItemRevision.ORIGIN_PROCESS))
        for found, field, origin in cases:
            with self.subTest(pipeline=found is not None, field=field), \
                    mock.patch.object(process_pipeline, 'pipeline_of', return_value=found):
                self.assertEqual(origin, revisions._unkept_state_origin(object(), field))


class KeptRevisionOutputsTest(TestCase):

    def setUp(self):
        self.models = _keeping_models()
        if not self.models:
            self.skipTest('aucun modèle installé ne porte la liste des fichiers gardés')
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        media = override_settings(MEDIA_ROOT=self.root)
        media.enable()
        self.addCleanup(media.disable)
        self.user = get_user_model().objects.create_user('kept_outputs_owner', password='x')
        from wama.common.services import revisions
        saved = dict(revisions._KEEPING)
        self.addCleanup(lambda: (revisions._KEEPING.clear(), revisions._KEEPING.update(saved)))

    def _card(self, model):
        """Une card de `model` dont un champ fichier désigne un vrai fichier CHEZ l'app."""
        from wama.common.tests.tests_queue_delete_contract import _instance
        from wama.common.utils.media_paths import app_media_dir
        item = _instance(model, self.user)
        field = next(f.name for f in model._meta.concrete_fields if isinstance(f, models.FileField))
        rel = f"{app_media_dir(model._meta.app_label, self.user.id, 'output')}/kept_{item.pk}.md"
        self._write(rel, 'version 1')
        setattr(item, field, rel)
        item.save()
        return item, field, rel

    def _write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as out:
            out.write(text)

    def _read(self, rel):
        with open(os.path.join(self.root, rel), encoding='utf-8') as source:
            return source.read()

    def test_a_revision_keeps_a_copy_the_next_write_does_not_touch(self):
        from wama.common.services.revisions import keep_outputs, kept_file, record_revision
        for model in self.models:
            app = model._meta.app_label
            keep_outputs(app)
            item, field, rel = self._card(model)
            first = record_revision(app, item, output_fields=[field])
            self._write(rel, 'version 2')
            second = record_revision(app, item, output_fields=[field])
            item.refresh_from_db()
            self.assertEqual('version 1', self._read(kept_file(app, item, first.number, field)))
            self.assertEqual('version 2', self._read(kept_file(app, item, second.number, field)))
            self.assertEqual(rel, first.outputs[0]['path'], 'the revision still names the live file')

    def _limit(self, versions):
        """The account's own limit (`accounts.limits`), read again by the next record."""
        from wama.accounts.limits import KEPT_VERSIONS, choose
        choose(self.user, {KEPT_VERSIONS: versions})

    def test_without_a_limit_every_version_keeps_its_content(self):
        """Decision of 2026-12-02: « keep everything with the same rules as before versions; the
        user can then delete versions from the card » — no version goes by itself."""
        from wama.common.services.revisions import keep_outputs, kept_file, record_revision
        for model in self.models:
            app = model._meta.app_label
            keep_outputs(app)
            item, field, rel = self._card(model)
            numbers = []
            for n in range(25):
                self._write(rel, f'version {n}')
                numbers.append(record_revision(app, item, output_fields=[field]).number)
            item.refresh_from_db()
            self.assertEqual([f'version {n}' for n in range(25)],
                             [self._read(kept_file(app, item, n, field)) for n in numbers])

    def test_an_unchanged_file_is_pointed_at_never_copied_again(self):
        """Fabien, 2026-12-02: « an unchanged file is not copied again […] we simply point to the
        unchanged file ». A version that comes back to a former content points to that copy too."""
        from wama.common.services.revisions import keep_outputs, kept_file, record_revision
        from wama.common.utils.file_references import listed_paths
        for model in self.models:
            app = model._meta.app_label
            keep_outputs(app)
            item, field, rel = self._card(model)
            paths = []
            for text in ('version 1', 'version 1', 'version 2', 'version 1'):
                self._write(rel, text)
                number = record_revision(app, item, output_fields=[field]).number
                item.refresh_from_db()
                paths.append(kept_file(app, item, number, field))
                self.assertEqual(text, self._read(paths[-1]))
            self.assertEqual([paths[0], paths[0], paths[0]], [paths[0], paths[1], paths[3]])
            folder = os.path.join(self.root, os.path.dirname(paths[0]))
            self.assertEqual(2, len([n for n in os.listdir(folder) if n.startswith(f'kept_{item.pk}.')]),
                             'two contents, two files')
            kept = [path for name, path in listed_paths(item) if name == 'kept_outputs']
            self.assertEqual(sorted({paths[0], paths[2]}), sorted(kept), 'each file counted once')

    def test_beyond_the_limit_of_the_account_the_copy_goes_and_the_revision_says_so(self):
        from wama.common.models import ItemRevision
        from wama.common.services.revisions import keep_outputs, kept_file, publish, record_revision
        self._limit(2)
        for model in self.models:
            app = model._meta.app_label
            keep_outputs(app)
            item, field, rel = self._card(model)
            made = []
            for n in range(1, 5):
                self._write(rel, f'version {n}')
                made.append(record_revision(app, item, output_fields=[field]))
                if n == 1:
                    publish(app, item, made[0].number, user=self.user)
            r1, r2, r3, r4 = made
            item.refresh_from_db()
            self.assertTrue(kept_file(app, item, r1.number, field), 'a published revision keeps its file')
            self.assertEqual('', kept_file(app, item, r2.number, field))
            self.assertTrue(kept_file(app, item, r3.number, field) and kept_file(app, item, r4.number, field))
            gone = ItemRevision.objects.get(pk=r2.pk)
            self.assertTrue(gone.outputs[0].get('purged'), 'the revision stays and says its file is gone')
            self.assertFalse(os.path.exists(os.path.join(
                self.root, rel.rsplit('/', 1)[0], 'revisions', f'kept_{item.pk}.r{r2.number}.md')))

    def test_a_version_that_did_not_rewrite_a_file_is_made_of_the_one_before(self):
        """The composer: a score corrected by hand, then renders only. Under a limit of 1, the copy of
        the score must stay: renders keep nothing, they are not versions and do not count (2026-12-03)."""
        from wama.common.services.revisions import keep_outputs, kept_file, record_revision
        self._limit(1)
        for model in self.models:
            app = model._meta.app_label
            keep_outputs(app)
            item, field, rel = self._card(model)
            first = record_revision(app, item, output_fields=[field])
            self._write(rel, 'version 2')
            corrected = record_revision(app, item, output_fields=[field], origin='manual')
            for _ in range(4):
                record_revision(app, item, output_fields=[])
            item.refresh_from_db()
            self.assertEqual('', kept_file(app, item, first.number, field))
            self.assertEqual('version 2', self._read(kept_file(app, item, corrected.number, field)))

    def test_a_copy_a_kept_version_points_at_survives_the_limit(self):
        from wama.common.services.revisions import keep_outputs, kept_file, record_revision
        self._limit(1)
        for model in self.models:
            app = model._meta.app_label
            keep_outputs(app)
            item, field, _rel = self._card(model)
            record_revision(app, item, output_fields=[field])
            last = record_revision(app, item, output_fields=[field])
            item.refresh_from_db()
            self.assertEqual('version 1', self._read(kept_file(app, item, last.number, field)))

    def test_an_app_that_does_not_declare_it_copies_nothing(self):
        from wama.common.services.revisions import record_revision
        for model in self.models:
            app = model._meta.app_label
            from wama.common.services import revisions
            revisions._KEEPING.pop(app, None)
            item, field, _rel = self._card(model)
            record_revision(app, item, output_fields=[field])
            item.refresh_from_db()
            self.assertEqual([], list(item.kept_outputs or []))

    def test_a_pass_only_leaves_a_working_copy_the_next_one_replaces(self):
        """2026-12-03: an app that declares it keeps the copy of its LAST produced state (the Writer adjusts
        its layout from it); passes do not pile up copies, and that copy is not a version."""
        from wama.common.services.revisions import keep_outputs, record_revision, versions_of
        for model in self.models:
            app = model._meta.app_label
            keep_outputs(app)
            item, field, rel = self._card(model)
            for n in range(4):
                self._write(rel, f'pass {n}')
                record_revision(app, item, output_fields=[field], working=True)
            item.refresh_from_db()
            self.assertEqual(['pass 3'], [self._read(e['path']) for e in item.kept_outputs])
            folder = os.path.join(self.root, os.path.dirname(item.kept_outputs[0]['path']))
            self.assertEqual(1, len([n for n in os.listdir(folder) if n.startswith(f'kept_{item.pk}.')]))
            self.assertEqual([], versions_of(app, item))

    def test_a_version_kept_on_demand_keeps_the_file_without_any_declaration(self):
        from wama.common.services import revisions
        for model in self.models:
            app = model._meta.app_label
            revisions._KEEPING.pop(app, None)
            item, field, rel = self._card(model)
            revisions.record_revision(app, item, output_fields=[field], working=True)
            kept = revisions.keep_version(app, item, user=self.user)
            self._write(rel, 'version 2')
            revisions.record_revision(app, item, output_fields=[field], working=True)
            item.refresh_from_db()
            path = getattr(revisions.item_at(app, item, kept.number), field).name
            self.assertEqual('version 1', self._read(path))
            revisions.delete_version(app, item, kept.number)
            self.assertFalse(os.path.exists(os.path.join(self.root, path)))
            self.assertEqual('version 2', self._read(rel), 'the live result is untouched')

    def test_the_card_carries_its_kept_files_and_a_copy_of_the_card_does_not(self):
        from wama.common.services.revisions import keep_outputs, record_revision
        from wama.common.utils.file_references import listed_paths
        from wama.common.utils.queue_duplication import duplicate_instance
        for model in self.models:
            app = model._meta.app_label
            keep_outputs(app)
            item, field, _rel = self._card(model)
            revision = record_revision(app, item, output_fields=[field])
            item.refresh_from_db()
            kept = [rel for _f, rel in listed_paths(item)]
            self.assertIn(item.kept_outputs[0]['path'], kept,
                          'declared to retention : release, purge and the reference index see it')
            self.assertEqual(revision.number, item.kept_outputs[0]['revision'])
            copy = duplicate_instance(item)
            self.assertEqual([], list(copy.kept_outputs or []))


class KeptVersionsInASurfaceTest(TestCase):
    """The « Versions » brick of a surface (`…/revisions/`, `…/revisions/<n>/`) : each save of the
    edited text file is a revision whose copy is kept, and taking a version back reads THAT copy —
    the live file has moved on since. Held on a probe surface over every installed model carrying
    the list, editing its first file field as text."""

    def setUp(self):
        self.models = _keeping_models()
        if not self.models:
            self.skipTest('aucun modèle installé ne porte la liste des fichiers gardés')
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        media = override_settings(MEDIA_ROOT=self.root)
        media.enable()
        self.addCleanup(media.disable)
        self.user = get_user_model().objects.create_user('kept_versions_owner', password='x')
        self.client.force_login(self.user)
        from wama.common.services import revisions
        saved = dict(revisions._KEEPING)
        self.addCleanup(lambda: (revisions._KEEPING.clear(), revisions._KEEPING.update(saved)))

    def _probe(self, model):
        import json

        from wama.common.surfaces import SURFACES, BrickSlot, Surface, register_surface
        from wama.common.tests.tests_queue_delete_contract import _instance
        from wama.common.utils.media_paths import app_media_dir
        app = model._meta.app_label
        field = next(f.name for f in model._meta.concrete_fields if isinstance(f, models.FileField))
        item = _instance(model, self.user)
        rel = f"{app_media_dir(app, self.user.id, 'output')}/versions_{item.pk}.md"
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as out:
            out.write('# Fond\nPremier texte.\n')
        setattr(item, field, rel)
        item.save()
        register_surface(Surface(app=app, key='versions_probe', label='Probe', model=model._meta.label,
                                 slots=(BrickSlot('text', 'text_sections', 0, 0, 12, 10),),
                                 reads={}, edits=field))
        self.addCleanup(SURFACES.pop, f'{app}.versions_probe', None)
        base = f'/common/surface/{app}/versions_probe/{item.pk}/'

        def save(text):
            token = self.client.get(base + 'data/').json()['token']
            response = self.client.post(base + 'save/', json.dumps({'value': text, 'base': token}),
                                        content_type='application/json')
            self.assertEqual(200, response.status_code, response.content[:300])
        return app, base, save

    def test_each_save_is_a_version_that_can_be_taken_back(self):
        from wama.common.services.revisions import keep_outputs
        for model in self.models:
            app, base, save = self._probe(model)
            keep_outputs(app)
            save('# Fond\nDeuxième texte.\n')
            save('# Fond\nTroisième texte.\n')
            listed = self.client.get(base + 'revisions/').json()
            self.assertTrue(listed['keeps'])
            numbers = [r['number'] for r in listed['revisions']]
            self.assertEqual(sorted(numbers, reverse=True), numbers, 'the most recent first')
            self.assertTrue(all(r['kept'] for r in listed['revisions']))
            oldest = min(numbers)
            back = self.client.get(f'{base}revisions/{oldest}/').json()
            # The state BEFORE the first correction is kept first (`revisions.ensure_kept`,
            # 2026-10-15) : produced before the app kept its outputs, it would be lost otherwise.
            self.assertEqual('# Fond\nPremier texte.\n', back['value'],
                             'the original produced state is kept before it is rewritten in place')
            second = self.client.get(f'{base}revisions/{oldest + 1}/').json()
            self.assertEqual('# Fond\nDeuxième texte.\n', second['value'],
                             'the kept copy, not the live file that moved on')
            self.assertEqual(404, self.client.get(f'{base}revisions/{max(numbers) + 9}/').status_code)

    def test_an_app_that_does_not_keep_lists_no_version(self):
        from wama.common.services import revisions
        for model in self.models:
            app, base, save = self._probe(model)
            revisions._KEEPING.pop(app, None)
            save('# Fond\nAutre texte.\n')
            listed = self.client.get(base + 'revisions/').json()
            self.assertEqual({'revisions': [], 'keeps': False}, listed)
