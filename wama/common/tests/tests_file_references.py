"""D20 — un fichier que des cards désignent : le déplacer les fait suivre, le supprimer se confirme.

Décision de Fabien du 2026-09-22 (`MEDIA_STORAGE_TIERING §8.6` D20) :
  * déplacer ou renommer un fichier depuis le gestionnaire met à jour le lien des cards, sans
    rien demander ;
  * supprimer un fichier qu'une card utilise demande une confirmation qui dit combien de cards il
    touche ; confirmée, les cards restent et sont DÉTACHÉES du fichier disparu.

Et la moitié qui rend la première possible : la PROVENANCE est enregistrée par le répartiteur
« Envoyer vers » pour tous les importeurs (un seul sur onze le faisait).

Tout est GÉNÉRIQUE : les témoins sont fabriqués sur chaque app du parc sans la nommer
(`tests_queue_delete_contract._surfaces` / `_instance`). Une app de plus est couverte sans
toucher à ce fichier.
"""
import json
import shutil
import tempfile
from pathlib import Path

from django.db import models
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from wama.common.tests.tests_queue_delete_contract import (SuppressionDansChaqueAppTest, _instance,
                                                     _surfaces)


class _TempMediaMixin:
    """Un `MEDIA_ROOT` jetable : aucun test ne touche un fichier réel."""

    _account_for = SuppressionDansChaqueAppTest._compte_pour

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        setting = override_settings(MEDIA_ROOT=self.tmp)
        setting.enable()
        self.addCleanup(setting.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _write(self, rel):
        path = Path(self.tmp) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'x')
        return rel

    def _fleet(self):
        """(surface, compte, modèle) pour chaque app de file du parc."""
        from wama.common.utils.preview_registry import PreviewRegistry
        for surface, _delete_route, _card_route in _surfaces():
            account = self._account_for(surface)
            model = PreviewRegistry.get_model(surface)
            self.assertIsNotNone(model, f"aucun modèle d'élément déclaré pour {surface}")
            yield surface, account, model

    def _card_pointing_at(self, model, account, rel):
        """Un élément dont le PREMIER champ fichier désigne `rel` (les autres restent vides)."""
        field = next(f for f in model._meta.concrete_fields if isinstance(f, models.FileField))
        el = _instance(model, account)
        for f in model._meta.concrete_fields:
            if isinstance(f, models.FileField):
                setattr(el, f.name, rel if f is field else '')
        el.save()
        return el, field.name

    @staticmethod
    def _temp(account, name):
        return f'users/{account.id}/temp/{name}'


class FileReferencesBrickTest(_TempMediaMixin, TestCase):
    """La brique seule (`common/utils/file_references.py`), sur chaque app du parc."""

    def test_the_fleet_is_measured(self):
        """Non-vacuité : sans les apps de file, les sous-tests ne garderaient rien."""
        self.assertGreaterEqual(len(list(self._fleet())), 11)

    def test_every_card_designating_a_file_is_found_and_only_those(self):
        from wama.common.utils.file_references import direct_references
        for surface, account, model in self._fleet():
            with self.subTest(surface=surface):
                rel = self._write(self._temp(account, f'src_{surface}.bin'))
                el, field = self._card_pointing_at(model, account, rel)
                other, _ = self._card_pointing_at(model, account,
                                                  self._write(self._temp(account, f'o_{surface}.bin')))
                found = {(r['label'], r['pk'], r['field']) for r in direct_references(rel)}
                self.assertIn((model._meta.label, el.pk, field), found)
                self.assertNotIn((model._meta.label, other.pk, field), found,
                                 'une card qui désigne un AUTRE fichier ne doit pas être comptée')

    def test_moving_a_file_repoints_its_cards_and_leaves_the_others(self):
        from wama.common.utils.file_references import repoint
        for surface, account, model in self._fleet():
            with self.subTest(surface=surface):
                old = self._temp(account, f'a_{surface}.bin')
                new = self._temp(account, f'sub/a_{surface}.bin')
                el, field = self._card_pointing_at(model, account, old)
                bystander_rel = self._temp(account, f'b_{surface}.bin')
                bystander, _ = self._card_pointing_at(model, account, bystander_rel)
                counts = repoint(old, new)
                el.refresh_from_db()
                bystander.refresh_from_db()
                self.assertEqual(new, getattr(el, field).name)
                self.assertEqual(bystander_rel, getattr(bystander, field).name,
                                 'contre-épreuve : une card qui ne désignait pas le fichier bouge')
                self.assertGreaterEqual(counts['direct'], 1)

    def test_moving_a_folder_repoints_every_card_below_it(self):
        from wama.common.utils.file_references import repoint
        for surface, account, model in self._fleet():
            with self.subTest(surface=surface):
                el, field = self._card_pointing_at(
                    model, account, self._temp(account, f'dossier_{surface}/deep/f.bin'))
                repoint(self._temp(account, f'dossier_{surface}'),
                        self._temp(account, f'moved_{surface}'), folder=True)
                el.refresh_from_db()
                self.assertEqual(self._temp(account, f'moved_{surface}/deep/f.bin'),
                                 getattr(el, field).name)

    def test_an_input_and_a_released_file_are_drawn_from_their_source_and_follow_it(self):
        """Filiation, marche ② (2026-12-26, `ROUTE §10.7.17`) : la trace d'une entrée écrit son lien
        (remplacée ou oubliée, il part avec elle), le fichier qu'une card libère est issu d'elle, et un
        déplacement emmène les deux liens ; la note qui part (fichier repris, supprimé) emporte le sien."""
        from wama.common.models import LineageLink, ReleasedFile
        from wama.common.services.released_files import release_path
        from wama.common.utils.file_references import repoint
        from wama.common.utils.provenance import forget_provenance, record_provenance
        for surface, account, model in self._fleet():
            with self.subTest(surface=surface):
                src = self._write(self._temp(account, f'src_{surface}.bin'))
                el, field = self._card_pointing_at(model, account,
                                                   self._temp(account, f'copy_{surface}.bin'))

                def inputs():
                    return set(LineageLink.objects.filter(
                        derived_object_type=model.__name__, derived_object_id=str(el.pk),
                        relation=LineageLink.RELATION_INPUT).values_list('source_path', flat=True))
                record_provenance(el, field, kind='temp', ref=src)
                self.assertEqual({src}, inputs())
                moved = self._temp(account, f'sub/src_{surface}.bin')
                self.assertGreaterEqual(repoint(src, moved)['lineage'], 1)
                self.assertEqual({moved}, inputs(), 'the link follows the file')
                record_provenance(el, field, kind='url', ref='https://example.org/a.bin')
                self.assertEqual({'https://example.org/a.bin'}, inputs(),
                                 'a replaced trace takes its link with it')
                forget_provenance(el, field)
                self.assertEqual(set(), inputs())

                out = self._write(self._temp(account, f'out_{surface}.bin'))
                release_path(out, account, origin='x', card=el)
                link = LineageLink.objects.get(derived_path=out,
                                               relation=LineageLink.RELATION_RELEASED)
                self.assertEqual((model.__name__, str(el.pk)),
                                 (link.source_object_type, link.source_object_id))
                renamed = self._temp(account, f'out2_{surface}.bin')
                (Path(self.tmp) / out).rename(Path(self.tmp) / renamed)
                repoint(out, renamed)
                self.assertTrue(LineageLink.objects.filter(
                    derived_path=renamed, relation=LineageLink.RELATION_RELEASED).exists())
                ReleasedFile.objects.filter(path=renamed).delete()
                self.assertFalse(LineageLink.objects.filter(derived_path=renamed).exists(),
                                 'the note leaves, its link too')

    def test_moving_a_file_or_a_folder_carries_the_execution_lines_too(self):
        """2026-10-28 (Fabien) : the line of a process RECOPIES the field of its card — moving the
        file left it behind, and the band said « sortie perdue » for a file that had only moved."""
        from wama.common.services import process_runs
        from wama.common.utils.file_references import repoint
        for surface, account, model in self._fleet():
            with self.subTest(surface=surface):
                old = self._write(self._temp(account, f'line_{surface}/out.bin'))
                el, _field = self._card_pointing_at(model, account, old)
                process_runs.succeed(el, 'render', output_ref=old)
                bystander, _ = self._card_pointing_at(model, account, self._temp(account, 'b.bin'))
                process_runs.succeed(bystander, 'render', output_ref=self._temp(account, 'b.bin'))
                moved = self._temp(account, f'line_{surface}/renamed.bin')
                (Path(self.tmp) / old).rename(Path(self.tmp) / moved)
                self.assertEqual(1, repoint(old, moved)['lines'])
                line = process_runs.line(el, 'render')
                self.assertEqual(moved, line.output_ref)
                self.assertFalse(process_runs.output_lost(line), 'a moved file is not lost')
                self.assertEqual(self._temp(account, 'b.bin'),
                                 process_runs.line(bystander, 'render').output_ref)
                folder = self._temp(account, f'line_{surface}')
                repoint(folder, self._temp(account, f'moved_line_{surface}'), folder=True)
                self.assertEqual(self._temp(account, f'moved_line_{surface}/renamed.bin'),
                                 process_runs.line(el, 'render').output_ref)

    def test_moving_a_file_or_a_folder_carries_the_card_versions_too(self):
        """2026-12-15 (domain realignment, D3): a version notes the address of each result; a move left it
        behind, and keeping or restoring that version looked for the file where it no longer was."""
        from wama.common.models import ItemRevision
        from wama.common.utils.app_modes import surface_app
        from wama.common.utils.file_references import repoint
        for surface, account, model in self._fleet():
            with self.subTest(surface=surface):
                old = self._temp(account, f'version_{surface}/out.bin')
                el, field = self._card_pointing_at(model, account, old)
                kept = self._temp(account, f'kept_{surface}.bin')
                revision = ItemRevision.objects.create(
                    app=surface_app(surface), object_type=model.__name__, object_id=el.pk, number=1,
                    outputs=[{'path': old, 'field': field, 'sha256': 'x'},
                             {'path': kept, 'field': 'other', 'sha256': 'y'}])
                moved = self._temp(account, f'version_{surface}/renamed.bin')
                self.assertEqual(1, repoint(old, moved)['versions'])
                revision.refresh_from_db()
                self.assertEqual([moved, kept], [ref['path'] for ref in revision.outputs],
                                 'the noted result follows, the other entry stays where it is')
                self.assertEqual('x', revision.outputs[0]['sha256'], 'a move keeps the fingerprint')
                repoint(self._temp(account, f'version_{surface}'),
                        self._temp(account, f'moved_version_{surface}'), folder=True)
                revision.refresh_from_db()
                self.assertEqual(self._temp(account, f'moved_version_{surface}/renamed.bin'),
                                 revision.outputs[0]['path'])

    def test_what_names_the_file_of_a_card_follows_it_too(self):
        """2026-12-26 (`ROUTE §10.7.17`, marche ②): the use row of a port (the cut, the masks), the
        gestures of the history and the inputs of a kept version NAME their file. Left behind by a rename,
        the cut fell silent and the version lost its inputs. The runs and the outputs of a version answer
        each other by the ORIGINAL address of the result: they keep it."""
        from wama.common.models import CardGesture, ElementInput, ItemRevision
        from wama.common.services.process_runs import address
        from wama.common.utils.file_references import repoint
        for surface, account, model in self._fleet():
            with self.subTest(surface=surface):
                old = self._temp(account, f'named_{surface}/été 1.bin')
                other = self._temp(account, f'named_{surface}/été 1.bin.bis')
                el, field = self._card_pointing_at(model, account, old)
                where = address(el)
                use = ElementInput.objects.create(**where, port='p', rank=0, user=account,
                                                  edits={'file': old, 'tracks': {'cuts': [{'mark': 1}]}})
                gestures = [CardGesture.objects.create(**where, seq=i, acted=i, target='work.cuts', gesture=g)
                            for i, g in enumerate(({'edit': {'mark': 1}, 'file': old},
                                                   {'edit': {'mark': 2}, 'file': other}, {'set': old}))]
                kept = {'inputs': [{'file': old, 'edits': {'file': old}}, {'file': other}],
                        'facts': {field: old, 'note': 'n'}, 'linked': {'rows': [{'media': old}]},
                        'runs': [{'output_ref': old}]}
                revision = ItemRevision.objects.create(
                    app=where['app'], object_type=where['object_type'], object_id=el.pk, number=1, kept=kept)

                def named():
                    for row in (use, revision, *gestures):
                        row.refresh_from_db()
                    return [use.edits['file'], gestures[0].gesture['file'], revision.kept['inputs'][0]['file'],
                            revision.kept['inputs'][0]['edits']['file'], revision.kept['facts'][field],
                            revision.kept['linked']['rows'][0]['media']]
                moved = self._temp(account, f'named_{surface}/renamed.bin')
                counts = repoint(old, moved)
                self.assertEqual([moved] * 6, named())
                self.assertEqual((2, 1), (counts['gestures'], counts['versions']))
                self.assertEqual({'cuts': [{'mark': 1}]}, use.edits['tracks'], 'the gestures are untouched')
                self.assertEqual((other, {'set': old}, other),
                                 (gestures[1].gesture['file'], gestures[2].gesture,
                                  revision.kept['inputs'][1]['file']), 'a neighbour does not move')
                self.assertEqual([{'output_ref': old}], revision.kept['runs'])
                repoint(self._temp(account, f'named_{surface}'), self._temp(account, f'nm_{surface}'),
                        folder=True)
                self.assertEqual([self._temp(account, f'nm_{surface}/renamed.bin')] * 6, named())

    def test_referenced_paths_reads_every_card_of_the_fleet(self):
        """The read shared by the media audit and the bounded pull (`referenced_paths`)."""
        from wama.common.utils.file_references import referenced_paths
        cards = []
        for surface, account, model in self._fleet():
            rel = self._temp(account, f'referenced_{surface}.bin')
            el, field = self._card_pointing_at(model, account, rel)
            cards.append((rel, f'{model._meta.label}.{field} #{el.pk}'))
        found = referenced_paths()
        for rel, origin in cards:
            with self.subTest(path=rel):
                self.assertEqual(origin, found.get(rel))
        self.assertNotIn(self._temp(account, 'nobody.bin'), found)

    def test_deleting_a_file_keeps_the_line_which_says_the_output_is_lost(self):
        from wama.common.services import process_runs
        from wama.common.utils.file_references import detach
        surface, account, model = next(self._fleet())
        rel = self._write(self._temp(account, f'deleted_{surface}.bin'))
        el, _field = self._card_pointing_at(model, account, rel)
        process_runs.succeed(el, 'render', output_ref=rel)
        (Path(self.tmp) / rel).unlink()
        detach(rel)
        line = process_runs.line(el, 'render')
        self.assertEqual(rel, line.output_ref, 'the line keeps the address it produced')
        self.assertTrue(process_runs.output_lost(line))

    def test_detaching_empties_the_link_and_keeps_the_card(self):
        from wama.common.utils.file_references import detach, direct_references
        for surface, account, model in self._fleet():
            with self.subTest(surface=surface):
                rel = self._temp(account, f'gone_{surface}.bin')
                el, field = self._card_pointing_at(model, account, rel)
                self.assertGreaterEqual(detach(rel), 1)
                self.assertTrue(model.objects.filter(pk=el.pk).exists(), 'la card doit RESTER')
                el.refresh_from_db()
                self.assertFalse(getattr(el, field).name)
                self.assertEqual([], direct_references(rel))

    def test_the_file_managers_own_index_is_never_counted_as_a_card(self):
        """`UserFile` indexe tout le temp : le compter ferait de chaque fichier un fichier « utilisé »."""
        from wama.common.utils.file_references import usage
        from wama.filemanager.models import UserFile
        from wama.common.services.nightly_tests import get_test_user
        user = get_test_user()
        rel = self._write(self._temp(user, 'indexed_only.bin'))
        uf = UserFile.objects.create(user=user, original_name='indexed_only.bin')
        uf.file.name = rel
        uf.save()
        self.assertEqual(0, usage(rel)['count'])

    def test_a_copy_made_from_a_source_is_information_never_a_blocker(self):
        """La card qui a sa COPIE ne perd rien si la source part : `copies`, pas `count`."""
        from wama.common.utils.file_references import usage
        from wama.common.utils.provenance import record_provenance
        surface, account, model = next(self._fleet())
        src = self._write(self._temp(account, 'source.bin'))
        el, field = self._card_pointing_at(model, account, 'users/x/copie.bin')
        record_provenance(el, field, kind='temp', ref=src, user=account)
        u = usage(src)
        self.assertEqual((0, 1), (u['count'], u['copies']))


class SharingAcrossAppsTest(_TempMediaMixin, TestCase):
    """Un fichier désigné par DEUX modèles différents ne part qu'avec son dernier porteur.

    Né le 2026-09-23 d'une mesure sur les données réelles : la garde de partage ne regardait que
    le MÊME modèle et le MÊME champ, alors que le partage entre apps existe déjà (trois jobs du
    converter désignent un fichier rangé chez l'anonymizer ; la voix de la médiathèque partage son
    fichier avec la voix clonée du synthesizer). Supprimer le dernier porteur de l'app
    PROPRIÉTAIRE détruisait donc le fichier d'une autre app, sans une erreur.
    """

    def _other_model(self, model):
        """Un modèle à champ fichier d'une AUTRE app que `model` — pris au parc, pas nommé."""
        from wama.common.utils.file_references import file_field_models
        for other, fields in file_field_models():
            if other._meta.app_label != model._meta.app_label and any(
                    f.name for f in fields) and other._meta.label != 'filemanager.UserFile':
                try:
                    if other._meta.get_field('user').related_model:
                        return other, next(f.name for f in fields)
                except Exception:
                    continue
        return None, None

    def test_a_file_designated_by_another_app_survives_the_owners_deletion(self):
        from wama.common.utils.queue_duplication import safe_delete_file
        from wama.common.utils.media_paths import app_media_dir
        for surface, account, model in self._fleet():
            with self.subTest(surface=surface):
                # Le fichier vit CHEZ l'app du témoin : il lui appartient, la propriété ne le
                # protège donc pas — seul le partage peut le sauver.
                rel = self._write(f'{app_media_dir(model._meta.app_label, account.id, "output")}'
                                  f'/partage_{surface}.bin')
                owner, field = self._card_pointing_at(model, account, rel)
                other_model, other_field = self._other_model(model)
                self.assertIsNotNone(other_model, 'aucun second modèle à champ fichier au parc')
                other = _instance(other_model, account)
                setattr(other, other_field, rel)
                other.save()

                self.assertFalse(safe_delete_file(owner, field),
                                 'le fichier est désigné par une autre app : il doit RESTER')
                self.assertTrue((Path(self.tmp) / rel).exists())

                # Dernier porteur parti → le fichier peut enfin s'en aller.
                other.delete()
                self.assertTrue(safe_delete_file(owner, field))
                self.assertFalse((Path(self.tmp) / rel).exists())

    def test_a_deliberate_asset_deletion_keeps_a_file_another_row_still_uses(self):
        """Le geste « supprimer ma voix » n'a pas de règle de propriété (l'asset n'est à aucune
        app) mais garde celle du partage — c'est le cas mesuré sur les données réelles."""
        from wama.common.utils.queue_duplication import delete_file_unless_shared
        surface, account, model = next(self._fleet())
        rel = self._write(self._temp(account, 'voix_partagee.wav'))
        holder, field = self._card_pointing_at(model, account, rel)

        from wama.media_library.models import UserAsset
        asset = UserAsset(user=account, name='Voix témoin', asset_type='voice')
        asset.file.name = rel
        asset.save()

        self.assertFalse(delete_file_unless_shared(asset, 'file'))
        self.assertTrue((Path(self.tmp) / rel).exists(), 'la card désigne encore ce fichier')

        holder.delete()
        self.assertTrue(delete_file_unless_shared(asset, 'file'))
        self.assertFalse((Path(self.tmp) / rel).exists())

    def test_the_existence_check_ignores_the_row_it_is_called_for(self):
        """Contre-épreuve du filtre d'exclusion : sans elle, un fichier ne serait JAMAIS
        supprimable — la ligne se verrait elle-même comme un autre porteur."""
        from wama.common.utils.file_references import is_referenced_elsewhere
        surface, account, model = next(self._fleet())
        rel = self._write(self._temp(account, 'seule.bin'))
        el, field = self._card_pointing_at(model, account, rel)
        self.assertFalse(is_referenced_elsewhere(rel, label=model._meta.label, pk=el.pk,
                                                 field=field))
        self.assertTrue(is_referenced_elsewhere(rel))


class FileManagerGesturesTest(_TempMediaMixin, TestCase):
    """Les quatre gestes du gestionnaire, par leurs VUES, sur chaque app du parc."""

    def _login(self, account):
        self.client.force_login(account)

    def _post(self, name, body):
        r = self.client.post(reverse(f'filemanager:{name}'), data=json.dumps(body),
                             content_type='application/json')
        return r, (json.loads(r.content) if r.content else {})

    def test_deleting_a_used_file_asks_first_then_detaches_its_cards(self):
        for surface, account, model in self._fleet():
            with self.subTest(surface=surface):
                self._login(account)
                rel = self._write(self._temp(account, f'used_{surface}.bin'))
                el, field = self._card_pointing_at(model, account, rel)

                r, data = self._post('api_delete', {'path': rel})
                # 200 et non 409 : demander confirmation est le déroulement NORMAL du geste — un
                # statut d'erreur ferait écrire une erreur dans la console du navigateur, que le
                # filet nocturne surveille (relevé par le smoke du 2026-09-26).
                self.assertEqual(200, r.status_code, data)
                self.assertTrue(data['in_use'])
                self.assertFalse(data.get('deleted'), 'rien ne doit être supprimé sans confirmation')
                self.assertGreaterEqual(data['count'], 1)
                self.assertTrue((Path(self.tmp) / rel).exists(),
                                'sans confirmation, le fichier ne doit PAS partir')
                el.refresh_from_db()
                self.assertEqual(rel, getattr(el, field).name, 'ni la card être touchée')

                r, data = self._post('api_delete', {'path': rel, 'confirm': True})
                self.assertEqual(200, r.status_code, data)
                self.assertTrue(data['deleted'])
                self.assertFalse((Path(self.tmp) / rel).exists())
                el.refresh_from_db()
                self.assertFalse(getattr(el, field).name,
                                 'confirmée : la card reste, détachée du fichier disparu')

    def test_deleting_an_unused_file_needs_no_confirmation(self):
        """Contre-épreuve : la confirmation n'est demandée QUE pour un fichier utilisé."""
        surface, account, model = next(self._fleet())
        self._login(account)
        rel = self._write(self._temp(account, 'free.bin'))
        r, data = self._post('api_delete', {'path': rel})
        self.assertEqual(200, r.status_code, data)
        self.assertEqual(0, data['detached'])

    def test_emptying_a_folder_asks_first_when_a_card_uses_a_file_inside(self):
        surface, account, model = next(self._fleet())
        self._login(account)
        rel = self._write(self._temp(account, 'lot/deep/used.bin'))
        el, field = self._card_pointing_at(model, account, rel)
        folder = self._temp(account, 'lot')

        r, data = self._post('api_delete_all', {'path': folder})
        self.assertEqual(200, r.status_code, data)
        self.assertTrue(data['in_use'])
        self.assertTrue((Path(self.tmp) / rel).exists())

        r, data = self._post('api_delete_all', {'path': folder, 'confirm': True})
        self.assertEqual(200, r.status_code, data)
        self.assertEqual(1, data['detached'])
        el.refresh_from_db()
        self.assertFalse(getattr(el, field).name)

    def test_moving_or_renaming_a_used_file_makes_its_cards_follow_silently(self):
        for surface, account, model in self._fleet():
            with self.subTest(surface=surface):
                self._login(account)
                rel = self._write(self._temp(account, f'mv_{surface}.bin'))
                (Path(self.tmp) / self._temp(account, f'dest_{surface}')).mkdir(parents=True)
                el, field = self._card_pointing_at(model, account, rel)

                r, data = self._post('api_move', {'source': rel,
                                                  'destination': self._temp(account, f'dest_{surface}')})
                self.assertEqual(200, r.status_code, data)
                el.refresh_from_db()
                self.assertEqual(data['new_path'], getattr(el, field).name)

                r, data = self._post('api_rename', {'path': data['new_path'],
                                                    'new_name': f'renamed_{surface}.bin'})
                self.assertEqual(200, r.status_code, data)
                el.refresh_from_db()
                self.assertEqual(self._temp(account, f'dest_{surface}/renamed_{surface}.bin'),
                                 getattr(el, field).name)
                self.assertTrue((Path(self.tmp) / getattr(el, field).name).exists(),
                                'le lien de la card désigne le fichier là où il est')


    def _drawn_from(self, surface, account, model, rel):
        """A card that keeps a COPY of `rel`, and one that carries `rel` itself : both are linked to it."""
        from wama.common.models import LineageLink
        from wama.common.services import lineage
        copy = self._card_pointing_at(model, account, self._write(self._temp(account, f'copy_{surface}.bin')))[0]
        holder = self._card_pointing_at(model, account, rel)[0]
        for card in (copy, holder):
            lineage.record(card, relation=LineageLink.RELATION_INPUT, path=rel, user=account)
        return copy, holder

    def test_deleting_a_file_names_what_was_drawn_from_it_and_takes_it_only_when_asked(self):
        """2026-12-27 : the file manager says what the user made from a file (a card that copied it), as the
        window of a card does. The card that still CARRIES the file is said by `in_use` and only detached."""
        from wama.common.services.lineage import left_names
        for surface, account, model in self._fleet():
            for route, asked in (('api_delete', True), ('api_delete', False), ('api_delete_all', True)):
                with self.subTest(surface=surface, route=route, asked=asked):
                    self._login(account)
                    rel = self._write(f'users/{account.id}/temp/drawn_{surface}_{route}_{asked}/source.bin')
                    copy, holder = self._drawn_from(surface, account, model, rel)
                    path = rel if route == 'api_delete' else rel.rsplit('/', 1)[0]
                    query = {'path': path, **({'folder': '1'} if route == 'api_delete_all' else {})}
                    read = self.client.get(reverse('common:api_rag_from_files'), query).json()['drawn']
                    self.assertEqual(1, len(read), read)
                    self.assertIn(left_names([copy])[0], read[0])
                    _, said = self._post(route, {'path': path, 'confirm': True, 'drawn': asked})
                    self.assertEqual(not asked, model.objects.filter(pk=copy.pk).exists())
                    self.assertTrue(model.objects.filter(pk=holder.pk).exists(), 'detached, never taken')
                    self.assertEqual([copy.pk] if asked else [],
                                     [gone['id'] for gone in said.get('drawn', {}).get('removed', [])])
                    model.objects.filter(pk__in=[copy.pk, holder.pk]).delete()

    def test_a_file_still_used_keeps_what_was_drawn_from_it_until_confirmed(self):
        """The first request only ASKS (`in_use`) : it takes nothing, ticked or not."""
        surface, account, model = next(self._fleet())
        self._login(account)
        rel = self._write(self._temp(account, 'asked_first.bin'))
        copy, _holder = self._drawn_from(surface, account, model, rel)
        _, said = self._post('api_delete', {'path': rel, 'drawn': True})
        self.assertTrue(said['in_use'])
        self.assertTrue(model.objects.filter(pk=copy.pk).exists())


class PointingInsteadOfCopyingTest(_TempMediaMixin, TestCase):
    """Un fichier DÉJÀ dans l'arbre de l'utilisateur est POINTÉ, pas recopié.

    Décision de Fabien du 2026-09-23 (cible annoncée le 12/09). La brique `reference_or_copy`
    décide seule ; les importeurs ne savent pas ce qu'ils obtiennent. Ce qui se copie encore est
    éprouvé ici aussi : l'arbre d'un AUTRE utilisateur, et une source hors de `MEDIA_ROOT`
    (un dossier connecté).
    """

    def _files_under(self, rel_dir):
        base = Path(self.tmp) / rel_dir
        return {p.relative_to(Path(self.tmp)).as_posix() for p in base.rglob('*') if p.is_file()} \
            if base.exists() else set()

    def test_a_file_already_in_the_users_tree_is_pointed_not_copied(self):
        from wama.common.utils.media_paths import reference_or_copy
        for surface, account, model in self._fleet():
            with self.subTest(surface=surface):
                app = model._meta.app_label
                rel = self._write(self._temp(account, f'point_{surface}.bin'))
                before = self._files_under(f'users/{account.id}/{app}')
                path, got = reference_or_copy(Path(self.tmp) / rel, app, account.id, 'input')
                self.assertEqual(rel, got, 'le path rendu doit être CELUI du fichier')
                self.assertEqual(before, self._files_under(f'users/{account.id}/{app}'),
                                 'aucun fichier ne doit apparaître dans le dossier de l’app')
                self.assertTrue(Path(path).exists())

    def test_a_source_outside_the_users_tree_is_still_copied(self):
        """Contre-épreuve : hors de son arbre (dossier connecté, arbre d'someone_else), on copie."""
        import tempfile

        from wama.common.utils.media_paths import reference_or_copy
        surface, account, model = next(self._fleet())
        app = model._meta.app_label

        outside = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside, True)
        source = outside / 'venu_d_ailleurs.bin'
        source.write_bytes(b'x')
        _p, rel = reference_or_copy(source, app, account.id, 'input')
        self.assertTrue(rel.startswith(f'users/{account.id}/{app}/input/'), rel)
        self.assertTrue((Path(self.tmp) / rel).exists(), 'la copie doit exister')

        # L'arbre d'un AUTRE utilisateur : jamais pointé — condition du chiffrement par utilisateur.
        someone_else = self._write(f'users/{account.id + 99999}/temp/pas_a_moi.bin')
        _p2, rel2 = reference_or_copy(Path(self.tmp) / someone_else, app, account.id, 'input')
        self.assertTrue(rel2.startswith(f'users/{account.id}/{app}/input/'), rel2)

    def test_the_same_source_sent_to_two_apps_creates_no_copy_at_all(self):
        """Le gain mesuré : chaîner deux apps sur la même source ne duplique plus les octets."""
        from wama.common.utils.media_paths import reference_or_copy
        fleet = list(self._fleet())
        (s1, account, m1), (s2, _a2, m2) = fleet[0], fleet[1]
        rel = self._write(self._temp(account, 'une_seule_fois.bin'))
        total_before = len(list(Path(self.tmp).rglob('*')))
        for model in (m1, m2):
            _p, got = reference_or_copy(Path(self.tmp) / rel, model._meta.app_label,
                                           account.id, 'input')
            self.assertEqual(rel, got)
        self.assertEqual(total_before, len(list(Path(self.tmp).rglob('*'))),
                         'aucun fichier ni dossier nouveau : les deux apps désignent le même')

    def test_send_to_an_app_points_the_users_file(self):
        """Le geste RÉEL, par la vue : « Envoyer vers » ne recopie plus un fichier du temp.

        Une app qui lit ses entrées PAR DOSSIER (cam_analyzer, RTMaps) reste une exception assumée :
        elle ne crée aucune card, donc ce contrat ne la contredit pas — et son importeur le dit.
        """
        from wama.common.app_registry import APP_CATALOG
        from wama.common.services.nightly_tests import get_test_user
        from wama.common.utils.file_references import direct_references
        from wama.filemanager.views import IMPORTERS

        user = get_test_user()
        self.client.force_login(user)
        pointed = []
        for app in IMPORTERS:
            exts = {e.lower() for e in (APP_CATALOG.get(app) or {}).get('input_extensions', ())}
            if '.txt' not in exts:
                continue
            with self.subTest(app=app):
                rel = self._temp(user, f'envoi_{app}.txt')
                path = Path(self.tmp) / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('Bonjour.', encoding='utf-8')
                r = self.client.post(reverse('filemanager:api_import'),
                                     data=json.dumps({'path': rel, 'app': app}),
                                     content_type='application/json')
                data = json.loads(r.content)
                self.assertTrue(data.get('imported'), data)
                refs = direct_references(rel)
                for ref in refs:
                    self.assertEqual(rel, ref['name'])
                if refs:
                    pointed.append(app)
        # Mesuré le 2026-09-23 : 3 apps créent, depuis un `.txt`, une card dont le champ d'entrée
        # désigne le fichier (converter, describer, synthesizer). Les autres acceptent le `.txt`
        # pour un autre usage : l'imager en fait un LOT de prompts, l'anonymizer y lit une liste
        # de chemins — aucune ne range le .txt dans un champ. Le compte ne peut que monter.
        self.assertGreaterEqual(len(pointed), 3, f'apps pointées : {pointed}')


class SendToRecordsProvenanceTest(_TempMediaMixin, TestCase):
    """« Envoyer vers » : chaque card créée depuis le temp se souvient de sa source.

    Le répartiteur enregistre UNE fois pour tous les importeurs (2026-09-22 : un seul sur onze
    le faisait). Mesuré par la vue, pour chaque app qui reçoit, avec un fichier réel qu'elle
    accepte — sans quoi la provenance de ses cards ne serait jamais vérifiée.
    """

    #: Une source fabriquée par extension : du texte, une image PNG, un son WAV réels. Une app
    #: dont aucune extension n'a de fabrique est SAUTÉE en le disant (`skipped`), jamais en
    #: silence.
    @staticmethod
    def _make(path: Path):
        ext = path.suffix.lower()
        if ext in ('.txt', '.md', '.csv'):
            path.write_text('Bonjour. Ceci est un témoin.', encoding='utf-8')
        elif ext == '.png':
            from PIL import Image
            Image.new('RGB', (8, 8), (200, 10, 10)).save(path)
        elif ext == '.wav':
            import wave
            with wave.open(str(path), 'wb') as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(8000)
                w.writeframes(b'\x00\x00' * 800)
        else:
            return False
        return True

    def test_every_card_created_by_send_to_carries_its_source(self):
        from wama.common.app_registry import APP_CATALOG
        from wama.common.services.nightly_tests import get_test_user
        from wama.common.utils.file_references import direct_references
        from wama.common.utils.provenance import provenance_of
        from wama.filemanager.views import IMPORTERS
        from django.apps import apps as django_apps

        user = get_test_user()
        self.client.force_login(user)
        covered, skipped = [], []
        # Chaque extension fabricable qu'une app accepte : une app a plusieurs VOIES d'import
        # (l'imager : un .txt devient un lot de prompts, une image une card de référence).
        cases = []
        for app in IMPORTERS:
            exts = {e.lower() for e in (APP_CATALOG.get(app) or {}).get('input_extensions', ())}
            mine = [e for e in ('.txt', '.png', '.wav') if e in exts]
            if not mine:
                skipped.append(app)
            cases += [(app, e) for e in mine]
        for app, ext in cases:
            with self.subTest(app=app, ext=ext):
                rel = self._temp(user, f'send_{app}_{ext[1:]}{ext}')
                path = Path(self.tmp) / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                self._make(path)
                r = self.client.post(reverse('filemanager:api_import'),
                                     data=json.dumps({'path': rel, 'app': app}),
                                     content_type='application/json')
                data = json.loads(r.content)
                self.assertTrue(data.get('imported'), data)
                # ⚠ Ne PAS écarter le cas « le path rendu est celui de la source » : depuis le
                # pointage (2026-09-23) c'est le cas NORMAL, et l'écarter faisait taire ce test.
                copy = data.get('path')
                refs = direct_references(copy) if copy else []
                for ref in refs:
                    el = django_apps.get_model(ref['label']).objects.get(pk=ref['pk'])
                    prov = provenance_of(el, ref['field'])
                    self.assertIsNotNone(prov, f"{ref['label']} #{ref['pk']} : aucune provenance")
                    self.assertEqual(('temp', rel), (prov.kind, prov.ref))
                if refs:
                    covered.append(app)
        # Non-vacuité : le câblage est prouvé sur le parc, pas sur une app. Mesuré le 2026-09-22 :
        # 8 apps (les deux analyseurs n'acceptent que de la vidéo, qu'on ne fabrique pas ici).
        self.assertGreaterEqual(len(set(covered)), 8,
                                f'couvertes {sorted(set(covered))}, sautées {skipped}')

    def test_the_source_kind_follows_the_path_it_comes_from(self):
        from wama.common.utils.provenance import kind_of
        self.assertEqual('temp', kind_of('users/7/temp/a.png'))
        self.assertEqual('mount', kind_of('mounts/3/photos/a.png'))
        self.assertEqual('app', kind_of('users/7/describer/output/a.txt'))


class ToleratedReadInsideATransactionTest(TestCase):
    """Une lecture TOLÉRÉE qui échoue n'empoisonne plus la transaction (2026-10-07).

    Mesuré sur le live : « Transférer à… » répondait 500 parce que la table d'une jumelle de bac à
    sable ne suivait plus son modèle — la lecture de cette table, tolérée par un `try/except`, avait
    échoué à l'intérieur de la transaction du transfert, et sous PostgreSQL la requête SUIVANTE
    (sans rapport) tombait alors en « current transaction is aborted »."""

    def test_a_failed_tolerated_read_leaves_the_transaction_usable(self):
        from django.contrib.auth import get_user_model
        from django.db import connection, transaction
        from wama.common.utils.file_references import _tolerated

        def broken():
            with connection.cursor() as cursor:
                cursor.execute('SELECT * FROM table_qui_n_existe_pas_wama')
            return ['jamais']

        with transaction.atomic():
            self.assertEqual([], _tolerated(broken, default=[]))
            # La requête suivante, sans rapport, doit passer : c'est elle qui tombait.
            self.assertGreaterEqual(get_user_model().objects.count(), 0)


class FileFieldLengthTest(SimpleTestCase):
    """A file field stores the WHOLE path (`users/<uid>/<app>/input/` + the name): at Django's
    default of 100 characters, a PDF named with 91 failed its import (« value too long for type
    character varying(100) », 2026-11-03), and a POINTED file cannot be shortened. Every file field
    of a real app — and of an app the generator writes — keeps 500."""

    LENGTH = 500

    def test_every_file_field_of_a_real_app_keeps_the_whole_path(self):
        from django.apps import apps
        from wama.common.sandbox import load_registry
        twins = {e.get('label') for e in load_registry() if isinstance(e, dict)}
        short = [f'{model._meta.label}.{field.name} ({field.max_length})'
                 for model in apps.get_models()
                 if model.__module__.startswith(('wama', 'wama_lab', 'wama_data'))
                 and model._meta.app_label not in twins
                 for field in model._meta.local_concrete_fields
                 if isinstance(field, models.FileField) and field.max_length < self.LENGTH]
        self.assertEqual([], short)

    def test_the_generator_writes_file_fields_that_keep_the_whole_path(self):
        import ast
        import json
        from wama.common.manifests.codegen.models_gen import render_models
        from wama.common.tests.tests_codegen_from_scratch import DRAFT
        src, reason = render_models(json.loads(DRAFT.read_text(encoding='utf-8')))
        self.assertIsNotNone(src, reason)
        calls = [node for node in ast.walk(ast.parse(src)) if isinstance(node, ast.Call)
                 and getattr(node.func, 'attr', '') == 'FileField']
        self.assertTrue(calls)
        for call in calls:
            length = next((ast.literal_eval(k.value) for k in call.keywords
                           if k.arg == 'max_length'), 100)
            self.assertGreaterEqual(length, self.LENGTH, ast.unparse(call))
