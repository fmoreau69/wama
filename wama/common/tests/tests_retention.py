"""La PURGE automatique suit la même règle que la suppression d'une card — `MEDIA_STORAGE_TIERING §8.6`.

POURQUOI (2026-09-22). `services/retention.py` efface chaque nuit les médias expirés de six
modèles, et n'avait AUCUN test : un geste qui détruit des fichiers sans intervention humaine, sans
contrat. Or c'est exactement là qu'une règle manquante coûte le plus — personne ne regarde.

Ce que le contrat exige, pour CHAQUE modèle déclaré (`RETENTION_MODELS`), sans en nommer un :
  - un élément expiré dont les fichiers vivent CHEZ l'app : l'élément et ses fichiers partent ;
  - un élément expiré qui ne fait que RÉFÉRENCER des fichiers de l'utilisateur : les fichiers restent ;
  - un élément expiré dont les fichiers sont PARTAGÉS par une copie récente : ils restent, la copie
    les utilise encore ;
  - les listes de chemins (`path_lists`) suivent la règle de propriété, comme les champs.

⚠ Ce contrat a été retourné le matin du 2026-10-01 (« la purge LIBÈRE ») puis RÉTABLI le jour même
sur la précision de Fabien : *« si l'utilisateur applique une période de rétention qui n'est pas
nulle, c'est qu'il souhaite la suppression des fichiers au bout de la durée qu'il indique »*. La
décision D34 (prévenir, l'utilisateur supprime) ne vise que le RETRAIT d'une card par l'utilisateur.
"""
import shutil
import tempfile
from datetime import timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import models
from django.test import TestCase, override_settings
from django.utils import timezone


class RetentionFollowsTheDeletionRuleTest(TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        setting = override_settings(MEDIA_ROOT=self.tmp)
        setting.enable()
        self.addCleanup(setting.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        from wama.accounts.models import UserProfile
        self.user = get_user_model().objects.create_user('retention_contrat', password='x')
        profile, _created = UserProfile.objects.get_or_create(user=self.user)
        profile.media_retention_days = 1
        profile.save()

    def _file(self, rel):
        path = Path(self.tmp) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'x')
        return path

    def _witness(self, model, folder, expired=True):
        """Un élément dont chaque champ fichier désigne un vrai fichier sous `folder`."""
        from wama.common.services.retention import RETENTION_MODELS
        from wama.common.tests.tests_queue_delete_contract import _instance
        item = _instance(model, self.user)
        files = []
        for f in model._meta.concrete_fields:
            if isinstance(f, models.FileField):
                rel = f'{folder}/retention_{item.pk}_{f.name}.bin'
                files.append(self._file(rel))
                setattr(item, f.name, rel)
        item.save()
        if expired:
            # Le champ de date DÉCLARÉ (`anonymizer.Media` : `uploaded_at`, 2026-10-02).
            date_field = next((e.get('date', 'created_at') for e in RETENTION_MODELS
                               if e['model'] == model._meta.label), 'created_at')
            model.objects.filter(pk=item.pk).update(
                **{date_field: timezone.now() - timedelta(days=30)})
        return item, files

    def _models(self):
        from django.apps import apps
        from wama.common.services.retention import RETENTION_MODELS
        declared = [(apps.get_model(e['model']), e.get('path_lists', [])) for e in RETENTION_MODELS]
        self.assertGreaterEqual(len(declared), 5, 'la rétention ne déclare presque rien : garde affaiblie')
        return declared

    def test_every_queue_app_is_under_retention(self):
        # D9 (2026-10-02) : cinq des dix apps de file étaient hors rétention — la durée choisie au
        # profil ne valait rien pour elles, sans que rien ne le dise. Toute app de file en relève.
        from wama.common.services.retention import RETENTION_MODELS
        from wama.common.tests.tests_queue_delete_contract import _surfaces
        from wama.common.utils.preview_registry import PreviewRegistry
        declared = {e['model'] for e in RETENTION_MODELS}
        missing = []
        for surface, _delete, _card in _surfaces():
            model = PreviewRegistry.get_model(surface)
            if model is not None and not model._meta.app_label.endswith('_01') \
                    and model._meta.label not in declared:
                missing.append(model._meta.label)
        self.assertEqual([], missing, 'apps de file hors rétention')

    def test_a_model_is_declared_once(self):
        """The reader was declared twice: its cards counted double in the notice and the calendar."""
        from wama.common.services.retention import RETENTION_MODELS
        labels = [entry['model'] for entry in RETENTION_MODELS]
        self.assertEqual(sorted(set(labels)), sorted(labels))

    def _home(self, model):
        from wama.common.utils.media_paths import app_media_dir
        return app_media_dir(model._meta.app_label, self.user.id, 'output')

    def test_expired_items_lose_their_own_files_and_keep_the_ones_they_reference(self):
        from wama.common.services.retention import purge_expired_media
        cases = []
        for model, _lists in self._models():
            owned, owned_files = self._witness(model, self._home(model))
            referenced, ref_files = self._witness(model, f'users/{self.user.id}/temp')
            cases.append((model, owned, owned_files, referenced, ref_files))
        purge_expired_media()
        for model, owned, owned_files, referenced, ref_files in cases:
            with self.subTest(model=model._meta.label):
                self.assertFalse(model.objects.filter(pk__in=[owned.pk, referenced.pk]).exists(),
                                 'un élément expiré a survécu à la purge')
                self.assertEqual([], [p.name for p in owned_files if p.exists()],
                                 'la purge a laissé les fichiers de l’app sur le disque — la '
                                 'rétention choisie par l’utilisateur VAUT suppression')
                self.assertEqual([], [p.name for p in ref_files if not p.exists()],
                                 'la purge a DÉTRUIT des fichiers que l’élément ne faisait que '
                                 'référencer')

    def test_a_file_shared_by_a_recent_copy_survives_the_purge(self):
        from wama.common.services.retention import purge_expired_media
        from wama.common.utils.queue_duplication import duplicate_instance
        cases = []
        for model, _lists in self._models():
            original, files = self._witness(model, self._home(model))
            copy = duplicate_instance(original)          # récente : elle, n'expire pas
            cases.append((model, original, copy, files))
        purge_expired_media()
        for model, original, copy, files in cases:
            with self.subTest(model=model._meta.label):
                self.assertFalse(model.objects.filter(pk=original.pk).exists())
                self.assertTrue(model.objects.filter(pk=copy.pk).exists())
                # La copie partage ce que l'utilisateur a DONNÉ ; ce que les process de l'original
                # ont écrit, elle ne le désigne pas (`AppPipeline.produced_fields`, 2026-10-21) —
                # c'est à l'original seul, et sa purge vaut suppression.
                copy.refresh_from_db()
                kept = {str(getattr(copy, f.name) or '') for f in model._meta.concrete_fields
                        if isinstance(f, models.FileField)}
                shared = [p for p in files if p.relative_to(self.tmp).as_posix() in kept]
                self.assertTrue(shared, 'la copie ne désigne plus rien : le contrat ne mesure rien')
                self.assertEqual([], [p.name for p in shared if not p.exists()],
                                 'la purge a détruit un fichier que la COPIE récente utilise encore')
                self.assertEqual([], [p.name for p in files if p not in shared and p.exists()],
                                 'un résultat de l’original, que la copie ne désigne pas, a survécu '
                                 'à sa purge')

    def test_path_lists_follow_the_ownership_rule(self):
        from wama.common.services.retention import purge_expired_media
        cases = []
        for model, lists in self._models():
            for field in lists:
                item, _files = self._witness(model, self._home(model))
                own = self._file(f'{self._home(model)}/liste_{item.pk}.png')
                ref = self._file(f'users/{self.user.id}/temp/liste_{item.pk}.png')
                model.objects.filter(pk=item.pk).update(**{field: [
                    str(own.relative_to(self.tmp)).replace('\\', '/'),
                    str(ref.relative_to(self.tmp)).replace('\\', '/')]})
                cases.append((model, field, own, ref))
        self.assertTrue(cases, 'aucune liste de chemins déclarée : le contrat ne mesure rien')
        purge_expired_media()
        for model, field, own, ref in cases:
            with self.subTest(model=model._meta.label, field=field):
                self.assertFalse(own.exists(), 'un chemin de la liste, chez l’app, est resté')
                self.assertTrue(ref.exists(), 'un chemin de la liste, HORS de l’app, a été détruit')


class TempFolderRetentionTest(TestCase):
    """Le DOSSIER TEMPORAIRE a sa propre durée (2026-10-02, D9 — décision de Fabien : deux réglages,
    la médiathèque sans durée, défaut illimité). Un fichier qu'une card désigne n'est JAMAIS purgé."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        setting = override_settings(MEDIA_ROOT=self.tmp, WAMA_MAX_RETENTION_DAYS=0)
        setting.enable()
        self.addCleanup(setting.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        from wama.accounts.models import UserProfile
        self.user = get_user_model().objects.create_user('temp_retention', password='x')
        self.profile, _created = UserProfile.objects.get_or_create(user=self.user)

    def _file(self, rel, age_days):
        import os
        path = Path(self.tmp) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'x')
        stamp = (timezone.now() - timedelta(days=age_days)).timestamp()
        os.utime(path, (stamp, stamp))
        return path

    def test_the_default_is_unlimited(self):
        from wama.accounts.models import UserProfile
        self.assertEqual(0, UserProfile._meta.get_field('temp_retention_days').default)
        old = self._file(f'users/{self.user.id}/temp/vieux.png', 400)
        from wama.common.services.retention import purge_expired_temp
        purge_expired_temp()
        self.assertTrue(old.exists(), 'durée illimitée : rien ne doit partir')

    def test_old_unused_temp_files_go_and_designated_or_recent_ones_stay(self):
        from wama.common.services.retention import purge_expired_temp, upcoming_temp_expirations
        from wama.common.tests.tests_queue_delete_contract import _instance
        from wama.describer.models import Description
        self.profile.temp_retention_days = 10
        self.profile.save()
        old = self._file(f'users/{self.user.id}/temp/sous/vieux.png', 30)
        designated = self._file(f'users/{self.user.id}/temp/designe.png', 30)
        recent = self._file(f'users/{self.user.id}/temp/recent.png', 2)
        soon = self._file(f'users/{self.user.id}/temp/bientot.png', 9)
        elsewhere = self._file(f'users/{self.user.id}/describer/input/hors_temp.png', 30)
        card = _instance(Description, self.user)
        card.input_file = f'users/{self.user.id}/temp/designe.png'
        card.save()
        self.assertEqual({self.user.id: 1}, upcoming_temp_expirations(3), 'pré-avis : le fichier de J-1')
        self.assertEqual(1, purge_expired_temp()['deleted'])
        self.assertFalse(old.exists(), 'un vieux fichier inutilisé du temp est resté')
        self.assertTrue(designated.exists(), 'un fichier qu’une card DÉSIGNE a été supprimé')
        self.assertTrue(recent.exists() and soon.exists(), 'un fichier récent a été supprimé')
        self.assertTrue(elsewhere.exists(), 'la purge du temp a touché HORS du temp')

    def test_the_notice_names_the_rag_documents_of_what_will_go(self):
        """Q2 de `WAMA_MEMORY §7ter` (décision de Fabien du 2026-12-25) : la purge ne retire rien du
        RAG ; le PRÉAVIS nomme les documents tirés de ce qui va partir — cards et dossier temporaire
        —, une fois pour un compte qui reçoit les deux préavis."""
        from unittest import mock

        from wama.common import tasks
        from wama.common.memory.index import add_to_rag
        from wama.common.services.retention import expiring_rag_documents
        from wama.common.tests.tests_queue_delete_contract import _instance
        from wama.describer.models import Description
        self.profile.temp_retention_days = 10
        self.profile.media_retention_days = 10
        self.profile.notify_email = True
        self.profile.save()
        soon = f'users/{self.user.id}/temp/notes_bientot.txt'
        self._file(soon, 9)
        add_to_rag(self.user, 'les notes qui vont partir', source_ref=soon,
                   source_id=f'file:{self.user.pk}:soon')
        later = f'users/{self.user.id}/temp/notes_recentes.txt'
        self._file(later, 1)
        add_to_rag(self.user, 'des notes récentes', source_ref=later,
                   source_id=f'file:{self.user.pk}:later')
        card = _instance(Description, self.user)
        Description.objects.filter(pk=card.pk).update(created_at=timezone.now() - timedelta(days=9))
        add_to_rag(self.user, 'la description qui va partir', source_ref=f'describer:{card.pk}',
                   source_id=f'describer:{card.pk}')
        self.assertEqual({f'file:{self.user.pk}:soon', f'describer:{card.pk}'},
                         {d['source_id'] for d in expiring_rag_documents(self.user, 3)})
        with mock.patch('wama.common.utils.notifications.notify_user') as sent:
            told = tasks._send_retention_notices({self.user.pk: [('describer.Description', 1)]}, 3)
        body = sent.call_args.args[2]
        self.assertIn('notes_bientot.txt', body)
        self.assertNotIn('notes_recentes.txt', body)
        self.assertIn('« Mon RAG »', body)
        self.assertEqual({self.user.pk}, told)
        with mock.patch('wama.common.utils.notifications.notify_user') as sent:
            tasks._send_temp_notices({self.user.pk: 1}, 3, told)
        self.assertNotIn('notes_bientot.txt', sent.call_args.args[2], 'said once, not twice')

    def test_the_notice_leaves_out_a_card_the_purge_lets_live(self):
        """Une card PARTAGÉE n'est pas supprimée à l'échéance : son propriétaire s'en dessaisit et
        elle vit chez ceux qui l'ont reçue (`_relinquished_instead`). Le préavis ne la nomme pas
        (`card_transfer.ceded_on_removal`, la décision du dessaisissement lue avant) — ni dans ses
        documents du RAG, ni dans son compte (« N de vos médias seront supprimés »)."""
        from wama.common.memory.index import add_to_rag
        from wama.common.models import ScopedVisibility
        from wama.common.services.retention import expiring_rag_documents, upcoming_expirations
        from wama.common.tests.tests_queue_delete_contract import _instance
        from wama.describer.models import Description
        self.profile.media_retention_days = 10
        self.profile.save()
        cards = [_instance(Description, self.user) for _ in range(2)]
        Description.objects.filter(pk__in=[c.pk for c in cards]).update(
            created_at=timezone.now() - timedelta(days=9))
        Description.objects.filter(pk=cards[1].pk).update(visibility=ScopedVisibility.VIS_PUBLIC)
        for card in cards:
            add_to_rag(self.user, f'la description {card.pk}', source_ref=f'describer:{card.pk}',
                       source_id=f'describer:{card.pk}')
        self.assertEqual({f'describer:{cards[0].pk}'},
                         {d['source_id'] for d in expiring_rag_documents(self.user, 3)})
        self.assertEqual([('describer.Description', 1)], upcoming_expirations(3)[self.user.pk])

    def test_the_notice_counts_every_card_with_no_ceiling(self):
        """The notice read at most `EXPIRATIONS_READ_MAX` cards per model: an account with more heard
        that ceiling announced (2026-12-25). It now counts them all, and decides one by one only the
        cards that CAN be ceded (`card_transfer.maybe_ceded_ids`). A PRIVATE card left in a shared lot is
        announced : nobody sees it, the purge deletes it (2026-12-27 — it was handed over with the lot)."""
        from unittest import mock

        from wama.common.models import ScopedVisibility
        from wama.common.services import retention
        from wama.common.tests.tests_queue_delete_contract import _instance
        from wama.describer.models import BatchDescription, Description
        from wama.describer.views import _wrap_description_in_batch
        self.profile.media_retention_days = 10
        self.profile.save()
        cards = [_instance(Description, self.user) for _ in range(4)]
        Description.objects.filter(pk__in=[c.pk for c in cards]).update(
            created_at=timezone.now() - timedelta(days=9))
        Description.objects.filter(pk=cards[1].pk).update(visibility=ScopedVisibility.VIS_PUBLIC)
        lot = _wrap_description_in_batch(cards[2])
        BatchDescription.objects.filter(pk=lot.pk).update(visibility=ScopedVisibility.VIS_PUBLIC)
        with mock.patch.object(retention, 'EXPIRATIONS_READ_MAX', 1):
            counted = retention.upcoming_expirations(3)[self.user.pk]
            named = retention._announced(Description, {'model': 'describer.Description'},
                                         self.user.pk, None, timezone.now() - timedelta(days=7))
        self.assertEqual([('describer.Description', 3)], counted)
        self.assertEqual({cards[0].pk, cards[2].pk, cards[3].pk}, {c.pk for c in named})

    def test_saving_one_duration_keeps_the_other(self):
        import json
        self.profile.temp_retention_days = 15
        self.profile.save()
        self.client.force_login(self.user)
        from django.urls import reverse
        answer = self.client.post(reverse('accounts:profile-retention'),
                                  json.dumps({'media_retention_days': 7}),
                                  content_type='application/json').json()
        self.assertEqual((7, 15), (answer['media_retention_days'], answer['temp_retention_days']))
