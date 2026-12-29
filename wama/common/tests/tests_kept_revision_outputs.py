"""Les fichiers de RÉVISION gardés — reste 2 de la marche 8a (`WAMA_COLLABORATION §7.2`).

POURQUOI (2026-10-13). Une révision désignait le fichier VIVANT par son chemin et son empreinte :
la relance suivante, ou la correction du fond à la main, réécrivait au même chemin, et la révision
ne pouvait plus que dire « le fichier a changé depuis » (`outputs_changed_since`). Revenir à la
version précédente était impossible (constat de Fabien sur le Writer). Décision du jour : une app
qui le DÉCLARE garde la copie des fichiers de ses 20 dernières révisions + des publiées. Depuis le
2026-12-02 (Fabien : « on conserve tout ») : de TOUTES ses révisions, sauf limite du compte.

Depuis le 2026-12-21 (règle de Fabien : *aucun fichier n'est copié ; un fichier de sortie est un nouveau
fichier, pointé quand on le garde*), une version POINTE le fichier de son passage, et le passage suivant
écrit un nouveau fichier : le squelette met de côté ce qui est pointé (`set_aside_shared`), que les tests
jouent ici comme lui (`_rewrite`), avant d'écrire au même chemin.

Le contrat, pour CHAQUE modèle installé qui porte la liste (`KeptOutputsMixin`), sans en nommer un :
  - une révision pointe ses fichiers de sortie, sans copie, et le passage suivant ne les touche pas ;
  - un contenu INCHANGÉ est pointé là où il est déjà gardé ;
  - au-delà de la limite du COMPTE (`accounts.limits`, 0 = toutes), le fichier part et la révision le
    dit (`purged`) — une révision PUBLIÉE garde le sien, un fichier encore pointé reste ;
  - une app qui ne le déclare pas ne garde rien ;
  - la liste est vue par le retrait d'une card (elle est déclarée à la rétention), et une copie
    de la card (⧉) repart sans elle.
Aucun modèle porteur installé (clone sans jumelle Writer) : sauté, en le disant.
"""
import os
import shutil
import tempfile
from unittest import mock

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
        """Une card de `model` dont un champ fichier désigne un vrai fichier CHEZ l'app. Son nom porte le
        MODÈLE : deux modèles d'une app (l'Enhancer) au même numéro partageaient le fichier, et quatre tests
        rougissaient les jours où leurs compteurs coïncidaient (2026-12-27)."""
        from wama.common.tests.tests_queue_delete_contract import _instance
        from wama.common.utils.media_paths import app_media_dir
        item = _instance(model, self.user)
        field = next(f.name for f in model._meta.concrete_fields if isinstance(f, models.FileField))
        rel = f"{app_media_dir(model._meta.app_label, self.user.id, 'output')}/kept_{model._meta.model_name}_{item.pk}.md"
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

    def _rewrite(self, item, field, rel, text):
        """A pass that rewrites `field` at the SAME path, as the skeleton plays it : what is pointed is set
        aside first (`set_aside_shared`), then the glue writes and returns the field (`fields`)."""
        from wama.common.utils.queue_duplication import set_aside_shared
        set_aside_shared(item, [field])
        self._write(rel, text)
        type(item).objects.filter(pk=item.pk).update(**{field: rel})
        item.refresh_from_db()

    def _files(self, item):
        """The files on disk that hold a content of `item`'s output (`_card`), set aside or not."""
        import re

        from wama.common.utils.media_paths import app_media_dir
        home = app_media_dir(item._meta.app_label, self.user.id, '')
        found = (os.path.relpath(os.path.join(d, n), self.root).replace('\\', '/')
                 for d, _s, names in os.walk(self.root) for n in names)
        return sorted(p for p in found if p.startswith(home)
                      and re.match(rf'kept_{item._meta.model_name}_{item.pk}[._]', os.path.basename(p)))

    def test_a_revision_points_its_file_and_the_next_pass_writes_a_new_one(self):
        from wama.common.models import ItemRevision
        from wama.common.services.revisions import keep_outputs, kept_file, record_revision
        for model in self.models:
            app = model._meta.app_label
            keep_outputs(app)
            item, field, rel = self._card(model)
            first = record_revision(app, item, output_fields=[field])
            item.refresh_from_db()
            self.assertEqual(rel, kept_file(app, item, first.number, field), 'pointed, not copied')
            self._rewrite(item, field, rel, 'version 2')
            second = record_revision(app, item, output_fields=[field])
            item.refresh_from_db()
            kept = kept_file(app, item, first.number, field)
            self.assertEqual('version 1', self._read(kept))
            self.assertEqual('version 2', self._read(kept_file(app, item, second.number, field)))
            self.assertEqual(rel, kept_file(app, item, second.number, field))
            self.assertEqual(kept, ItemRevision.objects.get(pk=first.pk).outputs[0]['path'],
                             'the revision names the file it was, where it went')
            mine = self._files(item)
            self.assertEqual(sorted([rel, kept]), mine, 'two contents, two files : nothing copied')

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
                self._rewrite(item, field, rel, f'version {n}')
                numbers.append(record_revision(app, item, output_fields=[field]).number)
            item.refresh_from_db()
            self.assertEqual([f'version {n}' for n in range(25)],
                             [self._read(kept_file(app, item, n, field)) for n in numbers])

    def test_an_unchanged_file_is_pointed_at_never_copied_again(self):
        """Fabien, 2026-12-02: « an unchanged file is not copied again […] we simply point to the
        unchanged file ». A version that comes back to a former content points to that file too."""
        from wama.common.services.revisions import keep_outputs, kept_file, record_revision
        from wama.common.utils.file_references import listed_paths
        for model in self.models:
            app = model._meta.app_label
            keep_outputs(app)
            item, field, rel = self._card(model)
            texts, numbers = ('version 1', 'version 1', 'version 2', 'version 1'), []
            for text in texts:
                self._rewrite(item, field, rel, text)
                numbers.append(record_revision(app, item, output_fields=[field]).number)
                item.refresh_from_db()
            paths = [kept_file(app, item, number, field) for number in numbers]
            self.assertEqual(list(texts), [self._read(path) for path in paths])
            self.assertEqual([paths[0], paths[0], paths[0]], [paths[0], paths[1], paths[3]])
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
                self._rewrite(item, field, rel, f'version {n}')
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
            self.assertFalse(os.path.exists(os.path.join(self.root, gone.outputs[0]['path'])))
            self.assertNotIn('version 2', [self._read(p) for p in self._files(item)])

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
            self._rewrite(item, field, rel, 'version 2')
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
        """2026-12-03: an app that declares it keeps its LAST produced state (the Writer adjusts its layout
        from it); passes do not pile up files, and that state is not a version. Pointed since 2026-12-21 :
        the state set aside by the next pass goes once nothing points it any more."""
        from wama.common.services.revisions import keep_outputs, record_revision, versions_of
        for model in self.models:
            app = model._meta.app_label
            keep_outputs(app)
            item, field, rel = self._card(model)
            for n in range(4):
                self._rewrite(item, field, rel, f'pass {n}')
                record_revision(app, item, output_fields=[field], working=True)
            item.refresh_from_db()
            self.assertEqual(['pass 3'], [self._read(e['path']) for e in item.kept_outputs])
            self.assertEqual([rel], self._files(item), 'one file')
            self.assertEqual([], versions_of(app, item))

    def test_a_version_kept_on_demand_keeps_the_file_without_any_declaration(self):
        from wama.common.services import revisions
        for model in self.models:
            app = model._meta.app_label
            revisions._KEEPING.pop(app, None)
            item, field, rel = self._card(model)
            revisions.record_revision(app, item, output_fields=[field], working=True)
            kept = revisions.keep_version(app, item, user=self.user)
            self._rewrite(item, field, rel, 'version 2')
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


class WholeVersionTest(TestCase):
    """A VERSION is the card as it was (2026-12-04), for EVERY element that can keep one: all its results
    (files, lists of files, texts, data, linked rows), its settings and its instruction — although the next
    pass rewrote every file at the same path. It comes back, and deleting it costs nothing to the card.
    Its settings that VARY IN TIME too (keyframes, 2026-12-06) : seen with it, given back with it."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        media = override_settings(MEDIA_ROOT=self.root)
        media.enable()
        self.addCleanup(media.disable)
        self.user = get_user_model().objects.create_user('whole_version_owner', password='x')
        self.tracked = 0

    def _cards(self):
        from wama.common.tests.tests_queue_delete_contract import _instance
        from wama.common.utils.batch_views import _ELEMENT_DECLARATIONS
        from wama.common.utils.detail_registry import DetailRegistry
        for model in _keeping_models():
            if model in _ELEMENT_DECLARATIONS:
                yield DetailRegistry.surface_of(model) or model._meta.app_label, _instance(model, self.user)

    def _write(self, rel, text):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as out:
            out.write(text)

    def _shape(self, app, item):
        """`(result fields, the lists of files among them, instruction fields, on/off settings)`."""
        from wama.common.services import revisions
        from wama.common.utils.file_references import path_list_fields
        from wama.common.utils.port_fields import instruction_fields
        columns = {f.name: f for f in item._meta.concrete_fields}
        results = [n for n in revisions._result_names(app, item)
                   if isinstance(columns[n], (models.FileField, models.TextField, models.JSONField))]
        listed = {name for model, name in path_list_fields() if isinstance(item, model)} & set(results)
        switches = [n for n in revisions.settings_snapshot(app, item)
                    if isinstance(columns.get(n), models.BooleanField)]
        return results, listed, list(instruction_fields(type(item)).values()), switches

    def _pass(self, app, item, tag, on, ext='txt'):
        """One pass: every result rewritten at the SAME paths, as a relaunch does — what a version points is
        set aside first, as the skeleton does before each step (`set_aside_shared`, 2026-12-21)."""
        from wama.common.services import revisions
        from wama.common.utils.media_paths import app_media_dir
        from wama.common.utils.queue_duplication import set_aside_shared
        results, listed, instructions, switches = self._shape(app, item)
        if set_aside_shared(item, results):
            item = type(item).objects.get(pk=item.pk)
        folder = app_media_dir(item._meta.app_label, self.user.id, 'output')
        for name in results:
            field = item._meta.get_field(name)
            rels = [f'{folder}/{name}_{item._meta.model_name}_{item.pk}_{n}.{ext}' for n in (0, 1)]
            if isinstance(field, models.FileField) or name in listed:
                for n, rel in enumerate(rels):
                    self._write(rel, f'{tag} {n}')
            setattr(item, name, rels if name in listed else rels[0] if isinstance(field, models.FileField)
                    else [{'text': tag}] if isinstance(field, models.JSONField) else tag)
        for name in instructions:
            setattr(item, name, f'asked {tag}')
        for name in switches:
            setattr(item, name, on)
        if hasattr(item, 'status'):
            item.status = 'SUCCESS'
        item.save()
        self._track(item, on)
        for rel in revisions.linked_rows(type(item)):
            rel.related_model.objects.filter(**{rel.field.name: item}).delete()
            texts = [f.name for f in rel.related_model._meta.concrete_fields if isinstance(f, models.TextField)]
            rel.related_model.objects.create(**{rel.field.name: item}, **{n: tag for n in texts})
        revisions.record_revision(app, item, output_fields=results, working=True)
        return type(item).objects.get(pk=item.pk)

    def _track(self, item, on):
        """Each setting of the card that can vary in time gets a keyframe of its own for this pass —
        the lowest value its schema allows on one pass, the highest on the other."""
        from wama.common.services import setting_tracks
        from wama.common.utils.param_schema import _pget
        for name in setting_tracks.trackable(item):
            param = setting_tracks.param_of(item._meta.app_label, name)
            value = _pget(param, 'min' if on else 'max')
            if value is not None:
                setting_tracks.set_track(item, name, [{'time': 1, 'value': value}])
                self.tracked += 1

    def _seen(self, app, item):
        """What a reader sees of the card: contents of the files, values, rows, settings, instruction,
        and its keyframes."""
        from wama.common.services import revisions, setting_tracks
        from wama.common.utils.file_references import listed_paths
        results, listed, instructions, switches = self._shape(app, item)

        def read(rel):
            with open(os.path.join(self.root, rel), encoding='utf-8') as source:
                return source.read()
        seen = {}
        for name in results:
            value = getattr(item, name)
            seen[name] = ([read(rel) for field, rel in listed_paths(item) if field == name] if name in listed
                          else read(value.name) if isinstance(item._meta.get_field(name), models.FileField)
                          else value)
        seen.update({name: getattr(item, name) for name in (*instructions, *switches)})
        seen['@tracks'] = setting_tracks.tracks_of(item)
        for rel in revisions.linked_rows(type(item)):
            texts = [f.name for f in rel.related_model._meta.concrete_fields if isinstance(f, models.TextField)]
            seen[rel.name] = [[getattr(row, n) for n in texts] for row in getattr(item, rel.name).all()]
        return seen

    def _history(self, card, version=0):
        """The card's history as a version carries it : `[(target, state, gesture)]` in order."""
        from wama.common.models import CardGesture
        from wama.common.services import card_history
        from wama.common.services.process_runs import address
        return [(row.target, row.state, row.gesture) for row in
                CardGesture.objects.filter(**address(card), version=version).order_by('seq')
                if card_history.carried(row.target)]

    def test_a_version_is_seen_taken_back_and_deleted_whole(self):
        from wama.common.services import card_history, process_pipeline, revisions, setting_tracks
        checked = 0
        for app, card in self._cards():
            with self.subTest(app=app):
                checked += 1
                card = self._pass(app, card, 'first', True)
                first = self._seen(app, card)
                v1 = revisions.keep_version(app, card, user=self.user).number
                # A version carries the history of its modifications (2026-12-12, step 4) : a copy.
                kept_history = self._history(card)
                self.assertEqual(kept_history, self._history(card, v1))
                card = self._pass(app, card, 'second', False)
                second = self._seen(app, card)
                second_history = self._history(card)
                self.assertNotEqual(first, second)
                self.assertEqual(first, self._seen(app, revisions.item_at(app, card, v1)))
                self.assertEqual([False], [row['current'] for row in revisions.version_rows(app, card)])

                with mock.patch('wama.common.utils.derived_cards.settings_follow') as followed:
                    revisions.restore_version(app, card, v1, user=self.user, keep_present=True)
                # Settings taken back reach the variations as any setting changed on a source (2026-12-29).
                (present, former), _user = followed.call_args
                self.assertEqual(card.pk, present.pk)
                self.assertEqual({f.attname for f in card._meta.concrete_fields if not f.primary_key}, set(former))
                card = type(card).objects.get(pk=card.pk)
                self.assertEqual(first, self._seen(app, card), 'the version is the result again')
                rows = revisions.version_rows(app, card)
                self.assertEqual([(v1 + 1, False), (v1, True)], [(r['number'], r['current']) for r in rows])
                self.assertEqual(second, self._seen(app, revisions.item_at(app, card, v1 + 1)))
                self.assertEqual('restored', revisions.current_revision(app, card).origin)
                # Taking a version back takes ITS history back ; the present one went with the
                # present state, kept first.
                self.assertEqual(kept_history, self._history(card), 'the history of the version')
                self.assertEqual(second_history, self._history(card, v1 + 1))
                self.assertEqual(len(second_history), {r['number']: r['gestures'] for r in rows}[v1 + 1])
                if kept_history:
                    # …and it replays on the bases the version kept : undoing all of it gives the card
                    # its curves of before them, redoing all gives the version's back.
                    card_history.step(card, every=True, user=self.user)
                    self.assertEqual({}, setting_tracks.tracks_of(card))
                    card_history.step(card, redo=True, every=True, user=self.user)
                    self.assertEqual(first['@tracks'], setting_tracks.tracks_of(card))

                revisions.delete_version(app, card, v1)
                card = type(card).objects.get(pk=card.pk)
                self.assertEqual(first, self._seen(app, card), 'the live result is untouched')
                self.assertEqual(second, self._seen(app, revisions.item_at(app, card, v1 + 1)))
                revisions.delete_version(app, card, v1 + 1)
                card = type(card).objects.get(pk=card.pk)
                self.assertEqual([], revisions.versions_of(app, card))
                self.assertEqual({}, card_history.gestures_by_version(card), 'their history went with them')
                self.assertEqual([], [e for e in card.kept_outputs or [] if not e.get('working')])
        self.assertGreater(checked, 0, 'no element can keep a version')
        process_pipeline._load_declarations()
        if any(setting_tracks.trackable(app) for app in process_pipeline.APP_PIPELINES):
            self.assertGreater(self.tracked, 0, 'no card that keeps versions had a keyframe to keep')

    def test_a_relaunch_keeps_the_present_result_first_once_the_versions_are_on(self):
        """Decision 3 of 2026-12-08 (`WAMA_COLLABORATION §7.0bis`) : versions ON, a relaunch that rewrites
        the result keeps the present one first as a VERSION — at the one place every launch goes through
        (`begin_processing`). Off, nothing is kept (§7.0 : never by default). The same state is never kept
        twice ; a pass of a repeated lot follows its own box ; another account keeps nothing ; a version
        that cannot be kept stops the relaunch and says why ; a relaunch that rewrites nothing keeps
        nothing. (#3199 : versions on, three passes, no version — 2026-12-20.)"""
        from unittest import mock

        from wama.common.services import process_pipeline, revisions
        from wama.common.utils.process_control import (ALREADY_RUNNING, NOT_FOUND, begin_processing,
                                                       launch_refusal)
        stranger = get_user_model().objects.create_user('whole_version_stranger', password='x')

        def relaunch(card, **options):
            done, err = begin_processing(type(card), card.pk, user=options.pop('user', self.user), **options)
            type(card).objects.filter(pk=card.pk).update(status='SUCCESS')
            return err, [v.number for v in revisions.versions_of(app, type(card).objects.get(pk=card.pk))]

        checked = 0
        for app, card in self._cards():
            with self.subTest(app=app):
                checked += 1
                card = self._pass(app, card, 'first', True)
                first = self._seen(app, card)
                self.assertEqual((None, []), relaunch(card), 'off : a relaunch keeps nothing')
                revisions.set_versions(app, card, True)
                err, kept = relaunch(card)
                self.assertEqual((None, 1), (err, len(kept)), 'on : the present result is kept first')
                card = type(card).objects.get(pk=card.pk)        # the copies are written in the base
                self.assertEqual(first, self._seen(app, revisions.item_at(app, card, kept[0])))
                self.assertEqual((None, kept), relaunch(card), 'the same state is not kept twice')
                # A NEW result (its steps still on : with every switch off, the composer plays no step,
                # so its relaunch rewrites nothing and rightly keeps nothing).
                card = self._pass(app, type(card).objects.get(pk=card.pk), 'second', True)
                repeated = {'id': 'x', 'number': 2, 'total': 3, 'user': self.user.pk, 'keep': False}
                self.assertEqual((None, kept), relaunch(card, passes=repeated), 'a repeated pass: its own box')
                self.assertEqual((NOT_FOUND, kept), relaunch(card, user=stranger))
                # A version that cannot be kept (here, a full disk — a file that cannot be read itself is
                # played by `test_a_card_being_processed_or_whose_files_cannot_be_read…`) stops the relaunch.
                with mock.patch('wama.common.services.revisions.keep_version',
                                side_effect=ValueError('No space left')):
                    err, after = relaunch(card)
                self.assertEqual(kept, after)
                self.assertNotIn(err, (None, NOT_FOUND, ALREADY_RUNNING))
                self.assertIn('No space left', err)
                self.assertEqual((409, err), launch_refusal(err))
                self.assertEqual('SUCCESS', type(card).objects.get(pk=card.pk).status)
                # …while an ordinary relaunch of that same result keeps it : each refusal above was one.
                err, now = relaunch(card)
                self.assertEqual((None, len(kept) + 1), (err, len(now)))
        self.assertGreater(checked, 0, 'no element can keep a version')
        # A relaunch that rewrites nothing (the launcher plays no step) keeps nothing.
        app, card = next(self._cards())
        card = self._pass(app, card, 'first', True)
        revisions.set_versions(app, card, True)
        process_pipeline._load_declarations()
        if process_pipeline.pipeline_of(card) is not None:
            pipeline_class = type(process_pipeline.pipeline_of(card))
            with mock.patch.object(pipeline_class, 'steps_to_run', return_value=[]):
                self.assertEqual((None, []), relaunch(card))
            # …nor one whose steps declare outputs that carry none of the card's results (review of
            # 2026-12-21 : the destructive is read on the DECLARED outputs) ; a step that declares no
            # output is presumed to rewrite.
            from types import SimpleNamespace
            aside = [SimpleNamespace(key='aside', outputs=('no_result_field_here',))]
            with mock.patch.object(pipeline_class, 'steps_to_run', return_value=aside):
                self.assertEqual((None, []), relaunch(card))
            # Any failure of the keep (not only a refusal) stops the relaunch and SAYS why — it was a
            # 500 that cut « Tout lancer » half-way.
            with mock.patch('wama.common.services.revisions.keep_version', side_effect=OSError('disk gone')):
                err, nothing = relaunch(card)
            self.assertEqual([], nothing)
            self.assertIn('disk gone', err or '')
            silent = [SimpleNamespace(key='silent', outputs=())]
            with mock.patch.object(pipeline_class, 'steps_to_run', return_value=silent):
                err, kept = relaunch(card)
            self.assertEqual((None, 1), (err, len(kept)), 'the same card, once the launcher rewrites')

    def test_a_kept_version_leaves_behind_the_gestures_of_a_track_it_does_not_keep(self):
        """A version keeps the FOLLOWED tracks (`tracks_of`) : the gestures of another one — set Off, emptied
        — do not go with it ; taken back, they would rebuild a curve it never had."""
        from wama.common.services import card_history, revisions, setting_tracks
        from wama.common.services.setting_tracks import TRACK_PREFIX
        app, card = next(self._cards())
        card = self._pass(app, card, 'first', True)
        followed = set(setting_tracks.tracks_of(card))
        gone = TRACK_PREFIX + 'not_a_followed_track'
        self.assertNotIn('not_a_followed_track', followed)
        self.assertTrue(card_history.record(card, gone, {'gesture': 'label', 'mark': 1, 'set': {'value': 2}},
                                            user=self.user, place='setting'))
        number = revisions.keep_version(app, card, user=self.user).number
        self.assertIn(gone, [target for target, _state, _gesture in self._history(card)])
        self.assertNotIn(gone, [target for target, _state, _gesture in self._history(card, number)])

    def test_a_version_taken_back_keeps_its_history_when_the_account_limit_drops_it(self):
        """Taking back with the present kept first : the limit of versions of the account can drop the
        very version taken back — and its history with it. Read beforehand, it comes back all the same."""
        from wama.accounts.limits import KEPT_VERSIONS, choose
        from wama.common.services import card_history, revisions, setting_tracks
        from wama.common.services.setting_tracks import TRACK_PREFIX
        app, card = next(self._cards())
        card = self._pass(app, card, 'first', True)
        (name, *_rest) = sorted(setting_tracks.tracks_of(card))
        card_history.record(card, TRACK_PREFIX + name, {'gesture': 'label', 'mark': 1, 'set': {'value': 2}},
                            user=self.user, place='setting')
        number = revisions.keep_version(app, card, user=self.user).number
        kept_history = self._history(card, number)
        self.assertTrue(kept_history)
        card = self._pass(app, card, 'second', False)
        choose(self.user, {KEPT_VERSIONS: 1})
        revisions.restore_version(app, card, number, user=self.user, keep_present=True)
        self.assertEqual([], self._history(card, number), 'the limit dropped the version taken back')
        self.assertEqual(kept_history, self._history(card), 'its history came back all the same')

    def test_a_card_being_processed_or_whose_files_cannot_be_read_keeps_nothing_and_says_so(self):
        """Since 2026-12-21 a version copies nothing : what can still fail is READING its files (their
        fingerprint). Nothing is kept, nothing is written, and the reason is said."""
        from unittest import mock

        from wama.common.services import revisions
        app, card = next(self._cards())
        card = self._pass(app, card, 'first', True)
        before = sorted(os.path.join(d, n) for d, _s, names in os.walk(self.root) for n in names)
        with mock.patch('wama.common.services.revisions._point_outputs',
                        side_effect=OSError(5, 'Input/output error')), \
                self.assertRaisesRegex(ValueError, 'Input/output error'):
            revisions.keep_version(app, card, user=self.user)
        type(card).objects.filter(pk=card.pk).update(status='RUNNING')       # the instance still says SUCCESS
        with self.assertRaises(ValueError):
            revisions.keep_version(app, card, user=self.user)
        self.assertEqual([], revisions.versions_of(app, card))
        self.assertEqual(before, sorted(os.path.join(d, n) for d, _s, names in os.walk(self.root) for n in names))

    def test_a_card_that_was_never_traced_keeps_its_whole_result_under_its_settings(self):
        """Measured on 2026-12-04: results older than the revisions. Only the fields the detail names were
        kept, the settings were read from nowhere."""
        from wama.common.models import ItemRevision
        from wama.common.services import revisions
        for app, card in self._cards():
            with self.subTest(app=app):
                card = self._pass(app, card, 'first', True)
                ItemRevision.objects.filter(app=app, object_id=card.pk).delete()
                type(card).objects.filter(pk=card.pk).update(kept_outputs=[])
                card = type(card).objects.get(pk=card.pk)
                first = self._seen(app, card)
                number = revisions.keep_version(app, card, user=self.user).number
                card = self._pass(app, card, 'second', False)
                self.assertEqual(first, self._seen(app, revisions.item_at(app, card, number)))


    def test_each_gesture_is_open_to_who_may_do_it_on_the_page_and_to_the_assistant(self):
        """Owner and collaborator keep, see, download and take back, on one card or on a whole batch; a reader
        keeps nothing; only the owner deletes (E2); a session that ended keeps nothing."""
        from unittest import mock

        from django.urls import reverse

        from wama.common.models import ObjectGrant, RunOutcome
        from wama.common.services import revisions
        from wama.common.services.access_requests import entry_of
        from wama.common.services.sharing import partager_lot
        from wama.common.tests.tests_queue_delete_contract import SuppressionDansChaqueAppTest, _lot_de
        from wama.common.utils.batch_views import _ELEMENT_DECLARATIONS
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.tool_api import delete_item_version, keep_batch_versions, restore_item_version
        reader, collaborator = (get_user_model().objects.create_user(f'whole_version_{n}', password='x')
                                for n in ('reader', 'collaborator'))
        access = mock.patch('wama.tool_api._refus_app', return_value=None)    # another contract's matter
        access.start()
        self.addCleanup(access.stop)
        downloaded = 0
        for model in _keeping_models():
            if model not in _ELEMENT_DECLARATIONS:
                continue
            app = DetailRegistry.surface_of(model) or model._meta.app_label
            with self.subTest(app=app):
                self.user = SuppressionDansChaqueAppTest._compte_pour(self, model._meta.app_label)
                lot, (card, idle) = _lot_de(model, self.user, 2)
                card = self._pass(app, card, 'first', True)
                partager_lot(self.user, lot, model, 'public')
                entry = entry_of(card)
                ObjectGrant.objects.create(object_type=entry._meta.label, object_id=entry.pk,
                                           beneficiary=collaborator, level='collaborate', state='granted')
                keep = reverse('common:api_card_version_keep', args=[app, card.pk])
                keep_all = reverse('common:api_batch_versions_keep', args=[app, lot.pk])
                take_back, delete = (reverse(f'common:api_card_version_{g}', args=[app, card.pk, 1])
                                     for g in ('restore', 'delete'))
                detail = reverse('common:unified_detail', args=[app, card.pk])

                self.client.logout()
                self.assertEqual(403, self.client.post(keep).status_code)
                self.client.force_login(reader)
                self.assertEqual([404] * 4, [self.client.post(u).status_code
                                             for u in (keep, keep_all, take_back, delete)])
                self.assertIn('error', keep_batch_versions(reader, app, lot.pk))
                self.assertEqual([], revisions.versions_of(app, card))

                self.client.force_login(collaborator)
                done = self.client.post(keep_all).json()
                self.assertEqual(({str(card.pk): 1}, [str(idle.pk)]), (done['kept'], list(done['left'])))
                self.assertTrue(RunOutcome.objects.filter(signal='regle', user=collaborator).exists(), 'E4')
                second = self._seen(app, self._pass(app, model.objects.get(pk=card.pk), 'second', False))
                panel = self.client.get(detail).json()['versions']
                self.assertEqual((True, False), (panel['editable'], panel['deletable']))
                self.assertEqual(404, self.client.post(delete).status_code)
                self.assertIn('error', delete_item_version(collaborator, app, card.pk, 1, confirm=True))
                model.objects.filter(pk=card.pk).update(status='RUNNING')
                self.assertEqual(409, self.client.post(take_back).status_code, 'a result being rewritten')
                model.objects.filter(pk=card.pk).update(status='SUCCESS')
                self.assertEqual([2, 1], [v['number'] for v in self.client.post(
                    take_back, {'keep_present': 'true'}).json()['versions']])
                self.assertEqual(second, self._seen(app, revisions.item_at(app, model.objects.get(pk=card.pk), 2)))

                self.client.force_login(reader)
                panel = self.client.get(detail).json()['versions']
                self.assertEqual((False, False), (panel['editable'], panel['deletable']))
                self.client.force_login(self.user)
                self.assertEqual(404, self.client.get(panel['download'] + '?version=9').status_code)
                served = [self.client.get(f"{panel['download']}?version={n}") for n in (1, 2)]
                if served[0].status_code != 501:            # a twin whose glue is not written yet
                    downloaded += 1
                    self.assertEqual([200, 200], [r.status_code for r in served])
                    self.assertIn('_v1.', served[0]['Content-Disposition'])
                    contents = [b''.join(r.streaming_content) if r.streaming else r.content for r in served]
                    self.assertNotEqual(*contents)
                    if not contents[0].startswith((b'PK', b'%PDF')):
                        self.assertIn(b'first', contents[0])
                        self.assertIn(b'second', contents[1])

                back = restore_item_version(self.user, app, card.pk, 2, keep_present=False)
                self.assertEqual((2, 2), (back.get('restored'), len(back.get('versions') or ())), back)
                self.assertEqual(second, self._seen(app, model.objects.get(pk=card.pk)))
        self.assertGreater(downloaded, 5, 'the download of a version is not measured')

    def test_what_changes_is_said_and_two_versions_are_compared_by_whoever_sees_the_card(self):
        """Fabien, 2026-12-04: compare two versions side by side, say what changes from one to the next."""
        from unittest import mock

        from django.urls import reverse

        from wama.common.services import revisions
        from wama.common.tests.tests_queue_delete_contract import SuppressionDansChaqueAppTest
        from wama.common.utils.param_schema import _show_if_met, schema_for_app
        from wama.tool_api import compare_item_versions, list_item_versions
        stranger = get_user_model().objects.create_user('whole_version_stranger', password='x')
        access = mock.patch('wama.tool_api._refus_app', return_value=None)    # another contract's matter
        access.start()
        self.addCleanup(access.stop)
        texts = settings_said = 0
        for app, card in self._cards():
            with self.subTest(app=app):
                self.user = SuppressionDansChaqueAppTest._compte_pour(self, card._meta.app_label)
                type(card).objects.filter(pk=card.pk).update(user=self.user)
                card = self._pass(app, type(card).objects.get(pk=card.pk), 'first line.\nsame', True)
                for tag, on in (('second line.\nsame', False), ('second line.\nsame', False)):
                    revisions.keep_version(app, card, user=self.user)
                    card = self._pass(app, card, tag, on)
                revisions.keep_version(app, card, user=self.user)
                third, second, first = list_item_versions(self.user, app, card.pk)['versions']
                self.assertIsNone(first['since'])
                self.assertEqual((2, []), (third['since']['from'], third['since']['changes']))
                said = {c['key']: (c['before'], c['after']) for c in second['since']['changes']}
                self.assertFalse(second['since']['same'])
                _results, _listed, instructions, switches = self._shape(app, card)
                states = [r.settings for r in revisions.versions_of(app, card)[1:]]
                named = {f['name']: ('oui', 'non') if any(_show_if_met(f.get('show_if'), s) for s in states) else None
                         for f in schema_for_app(app) if f['name'] in switches}
                settings_said += len([v for v in named.values() if v])
                self.assertEqual(named, {n: said.get(n) for n in named}, 'a setting without effect says nothing')
                if instructions:
                    self.assertIn(('asked first line. same', 'asked second line. same'), said.values())

                url = reverse('common:api_card_versions_compare', args=[app, card.pk])
                self.client.force_login(stranger)
                self.assertIn(self.client.get(url + '?first=1&second=2').status_code, (403, 404))
                self.assertIn('error', compare_item_versions(stranger, app, card.pk, 1, 2))
                self.client.force_login(self.user)
                self.assertEqual([404, 400, 400], [self.client.get(url + q).status_code for q in (
                    '?first=1&second=9', '?first=2&second=2', '?first=1&second=x')])
                seen = self.client.get(url + '?first=0&second=1').json()      # the oldest first, whatever the order
                self.assertEqual([(1, 'Version 1'), (0, 'Résultat présent')],
                                 [(seen[s]['number'], seen[s]['label']) for s in ('first', 'second')])
                self.assertEqual(said, {c['key']: (c['before'], c['after']) for c in seen['changes']})
                told = compare_item_versions(self.user, app, card.pk, 1)
                self.assertEqual(seen['changes'], told['changes'], told)
                if 'text' in seen:
                    texts += 1
                    differing = [r for r in seen['text'] if not r['same']]
                    marked = [[t.strip() for t, changed in r['first'] if changed] for r in differing]
                    self.assertEqual(['first'], marked[0])
                    self.assertEqual(len(differing), told['differing_total'])
                    self.assertNotIn('content', told['first']['face'])
        self.assertGreater(texts, 0, 'no text result was compared')
        self.assertGreater(settings_said, 0, 'no setting of a schema was compared')

    def test_two_versions_of_a_score_are_engraved_one_above_the_other_never_as_text(self):
        """Fabien, 2026-12-05: « une partition ABC est quasiment illisible pour un humain […] deux
        partitions, l'une au-dessus de l'autre ». Every result written as a score: the scores both versions
        show face each other, each with its own text and the audios to play it against — and a result that
        IS a score is never compared line by line."""
        from django.urls import reverse

        from wama.common.services import revisions
        engraved = 0
        self.client.force_login(self.user)
        for app, card in self._cards():
            with self.subTest(app=app):
                card = self._pass(app, card, 'X:1\nK:C\nCDEF|', True, ext='abc')
                revisions.keep_version(app, card, user=self.user)
                card = self._pass(app, card, 'X:1\nK:C\nGABc|', False, ext='abc')
                seen = self.client.get(reverse('common:api_card_versions_compare', args=[app, card.pk])
                                       + '?first=1&second=0').json()
                if 'scores' not in seen:
                    continue                    # its preview shows none of its results as a score
                engraved += 1
                scores = seen['scores']
                self.assertNotIn('text', seen, 'a score is engraved, not compared line by line')
                self.assertTrue(scores['scripts'] and scores['sound_banks'] is not None)
                for pair in scores['pairs']:
                    self.assertEqual({'abc', 'audios', 'follows'}, set(pair['first']))
                    self.assertEqual((True, False), ('CDEF' in pair['first']['abc'], 'CDEF' in pair['second']['abc']),
                                     'the oldest above, each its own score')
                    self.assertIn('GABc', pair['second']['abc'])
        self.assertGreater(engraved, 0, 'no score was compared')


class KeptVersionsInASurfaceTest(TestCase):
    """The « Versions » brick of a surface (`…/revisions/`, `…/revisions/<n>/`) lists the card's kept
    VERSIONS, and only while they are switched on (2026-12-13) : a save of the page is a gesture of the
    card's history, never a revision of its own ; taking a version back reads ITS copy — the live file
    has moved on since. Held on a probe surface over every installed model carrying the list."""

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

    _write = KeptRevisionOutputsTest._write

    def _probe(self, model):
        import json

        from wama.common.surfaces import SURFACES, BrickSlot, Surface, register_surface
        from wama.common.tests.tests_queue_delete_contract import _instance
        from wama.common.utils.media_paths import app_media_dir
        app = model._meta.app_label
        field = next(f.name for f in model._meta.concrete_fields if isinstance(f, models.FileField))
        item = _instance(model, self.user)
        rel = f"{app_media_dir(app, self.user.id, 'output')}/versions_{model._meta.model_name}_{item.pk}.md"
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

    def test_a_save_is_a_gesture_and_the_brick_lists_the_versions_while_they_are_on(self):
        from wama.common.models import CardGesture, ItemRevision
        from wama.common.services.revisions import keep_outputs, keep_version, set_versions, versions_of
        kept_somewhere = False
        for model in self.models:
            app, base, save = self._probe(model)
            keep_outputs(app)
            save('# Fond\nDeuxième texte.\n')
            item = model.objects.get(pk=base.rstrip('/').rsplit('/', 1)[1])
            self.assertFalse(ItemRevision.objects.filter(app=app, object_id=item.pk, origin='manual').exists(),
                             'a save of the page is no revision any more (2026-12-13)')
            self.assertTrue(CardGesture.objects.filter(app=app, object_id=str(item.pk),
                                                       target__startswith='edit:').exists())
            self.assertEqual({'revisions': [], 'keeps': False}, self.client.get(base + 'revisions/').json(),
                             'versions never switched on and none kept : the brick says nothing')
            set_versions(app, item, True)
            try:
                kept = keep_version(app, item, user=self.user)
            except ValueError:
                continue                     # a card whose model names no result here
            kept_somewhere = True
            save('# Fond\nTroisième texte.\n')
            listed = self.client.get(base + 'revisions/').json()
            self.assertTrue(listed['keeps'])
            self.assertEqual([kept.number], [r['number'] for r in listed['revisions']])
            self.assertTrue(listed['revisions'][0]['kept'])
            back = self.client.get(f'{base}revisions/{kept.number}/').json()
            self.assertEqual('# Fond\nDeuxième texte.\n', back['value'],
                             'the kept copy, not the live file that moved on')
            set_versions(app, item, False)
            self.assertEqual({'revisions': [], 'keeps': False}, self.client.get(base + 'revisions/').json(),
                             'switched off : the brick says nothing')
            self.assertEqual([kept.number], [v.number for v in versions_of(app, item)],
                             'switching off deletes no version')
        self.assertTrue(kept_somewhere, 'no installed model kept a version : the test measured nothing')

    def test_an_app_that_does_not_keep_lists_no_version(self):
        from wama.common.services import revisions
        for model in self.models:
            app, base, save = self._probe(model)
            revisions._KEEPING.pop(app, None)
            save('# Fond\nAutre texte.\n')
            listed = self.client.get(base + 'revisions/').json()
            self.assertEqual({'revisions': [], 'keeps': False}, listed)

    def test_the_old_saved_states_become_lines_of_the_history(self):
        """The records of the old « Versions » window (revisions « corrigé à la main », decision (4) of
        2026-12-09) become ONE line « état enregistré » each : dated as they were, undone back to the
        first state then redone to the present ; the revisions leave, with the copies only they held."""
        from django.apps import apps
        from django.conf import settings

        from wama.common.models import CardGesture, ItemRevision
        from wama.common.services import card_history
        from wama.common.services.revisions import kept_path
        from wama.common.utils.provenance import sha256_of
        ported = False
        for model in self.models:
            app, base, _save = self._probe(model)
            item = model.objects.get(pk=base.rstrip('/').rsplit('/', 1)[1])
            field = next(f.name for f in model._meta.concrete_fields if isinstance(f, models.FileField))
            live = os.path.join(settings.MEDIA_ROOT, getattr(item, field).name)
            states = ['# Fond\nPremier texte.\n', '# Fond\nDeuxième texte.\n', '# Fond\nTroisième texte.\n']
            target = dict(app=app, object_type=model.__name__, object_id=item.pk)
            entries = []
            for number, (origin, text) in enumerate(zip(('process', 'manual', 'manual'), states), start=1):
                rel = kept_path(getattr(item, field).name, number)
                self._write(rel, text)
                entries.append({'path': rel, 'field': field, 'revision': number,
                                'sha256': sha256_of(os.path.join(settings.MEDIA_ROOT, rel))})
                ItemRevision.objects.create(number=number, origin=origin, user=self.user,
                                            outputs=[{'field': field, 'path': getattr(item, field).name,
                                                      'sha256': entries[-1]['sha256']}], **target)
            with open(live, 'w', encoding='utf-8') as out:
                out.write(states[-1])
            type(item).objects.filter(pk=item.pk).update(kept_outputs=entries)
            report = card_history.adopt_saved_states(CardGesture, ItemRevision, apps, str(settings.MEDIA_ROOT))
            self.assertEqual(2, report['ported'], report)
            rows = list(CardGesture.objects.filter(app=app, object_id=str(item.pk)).order_by('seq'))
            self.assertEqual([card_history.SAVED_STATE] * 2, [r.gesture['gesture'] for r in rows])
            self.assertEqual({'done'}, {r.state for r in rows})
            self.assertEqual([1], list(ItemRevision.objects.filter(**target).values_list('number', flat=True)),
                             'the ported revisions leave, the process one stays')
            self.assertEqual([1], [e['revision'] for e in model.objects.get(pk=item.pk).kept_outputs])
            self.assertFalse(os.path.exists(os.path.join(settings.MEDIA_ROOT, entries[1]['path'])))
            self.assertTrue(os.path.exists(os.path.join(settings.MEDIA_ROOT, entries[0]['path'])))
            item.refresh_from_db()
            card_history.step(item, target=f'edit:{field}', every=True, user=self.user)
            self.assertEqual(states[0], open(live, encoding='utf-8').read(), 'undone back to the first state')
            card_history.step(item, redo=True, target=f'edit:{field}', every=True, user=self.user)
            self.assertEqual(states[-1], open(live, encoding='utf-8').read(), 'redone to the present')
            CardGesture.objects.filter(app=app).delete()
            ported = True
        self.assertTrue(ported)

    def test_the_switch_shows_or_hides_the_versions_and_deletes_none(self):
        """The versions SWITCH of a card (2026-12-13) : never set, a card follows what it holds ; off,
        the panel, the page brick and the list say nothing and NO version is deleted ; on, all come
        back. The common route reads it for a whole queue (`?ids=`) and sets it for one card."""
        from wama.common.services.revisions import (keep_outputs, keep_version, set_versions,
                                                    versions_of, versions_on, versions_on_ids)
        from wama.common.surfaces import SURFACES
        from wama.common.version_views import version_panel
        measured = False
        for model in self.models:
            app, base, save = self._probe(model)
            keep_outputs(app)
            item = model.objects.get(pk=base.rstrip('/').rsplit('/', 1)[1])
            self.assertFalse(versions_on(app, item), 'never set, nothing kept : off')
            try:
                kept = keep_version(app, item, user=self.user)
            except ValueError:
                continue
            measured = True
            item.refresh_from_db()
            self.assertIsNone(item.versions_enabled)
            self.assertTrue(versions_on(app, item), 'never set : a card that holds versions shows them')
            self.assertEqual({str(item.pk)}, versions_on_ids(app, [item]))
            switch = f'/common/api/card/{app}/{item.pk}/versions/switch/'
            off = self.client.post(switch, {'on': 'false'}).json()
            self.assertEqual((False, True, 1), (off['on'], off['changed'], off['kept']), off)
            item.refresh_from_db()
            self.assertEqual({}, version_panel(app, item, self.user), 'off : the panel shows nothing')
            self.assertEqual({'revisions': [], 'keeps': False}, self.client.get(base + 'revisions/').json())
            listed = self.client.get(f'/common/api/card/{app}/0/versions/switch/?ids={item.pk}').json()
            self.assertEqual([], listed['on'])
            self.assertEqual([kept.number], [v.number for v in versions_of(app, item)], 'none deleted')
            page = SURFACES[f'{app}.versions_probe']
            from wama.common.surfaces import BrickSlot
            from dataclasses import replace
            page = replace(page, slots=page.slots + (BrickSlot('versions', 'card_versions', 0, 10, 4, 4),))
            self.assertEqual(['text'], [s.id for s in page.for_versions(False).slots],
                             'off : the page mounts no brick that serves the versions')
            self.assertEqual(['text', 'versions'], [s.id for s in page.for_versions(True).slots])
            on = self.client.post(switch, {'on': 'true'}).json()
            self.assertTrue(on['on'])
            item.refresh_from_db()
            self.assertEqual([kept.number], [r['number'] for r in version_panel(app, item, self.user)['rows']])
            self.assertEqual(400, self.client.post(switch, {'on': 'maybe'}).status_code)
        self.assertTrue(measured, 'no installed model kept a version : the test measured nothing')

    def test_keeping_a_version_turns_the_versions_back_on(self):
        from wama.common.services.revisions import keep_outputs, keep_version, set_versions, versions_on
        for model in self.models:
            app, base, _save = self._probe(model)
            keep_outputs(app)
            item = model.objects.get(pk=base.rstrip('/').rsplit('/', 1)[1])
            set_versions(app, item, False)
            try:
                keep_version(app, item, user=self.user)
            except ValueError:
                continue
            self.assertTrue(versions_on(app, item), 'keeping is a gesture of versions : it turns them on')
            return
        self.skipTest('no installed model kept a version')
