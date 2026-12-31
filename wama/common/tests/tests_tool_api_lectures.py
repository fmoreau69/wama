"""
Gardes des LECTURES TRANSVERSES du pivot assistant — `list_my_items`, `get_item_detail`,
`list_registries` (décision `WAMA_MEMORY.md §9ter`, jalon 12).

POURQUOI un fichier de gardes plutôt que le seul scénario nocturne. Le scénario
`common.tool_api.lectures` appelle chaque lecture À VIDE : il attrape « ça lève » ou « ça rend
une erreur », rien de plus. Or ce que ces trois outils promettent n'est pas « ça répond » —
c'est l'ISOLATION entre utilisateurs, le refus nommé, et les deux réserves explicites de §9ter
(date comparable, clés brutes à côté de l'affichage). Rien de tout cela ne se voit à vide.
⭐ Leçon de la session du 2026-09-10, appliquée ici : *lancer n'est pas garder.*

⚠ `get_item_detail` EXIGE (app, pk) : il est volontairement absent de la liste nocturne, où un
appel à vide rendrait une erreur légitime comptée comme un échec. Sa garde est ICI.
"""
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase

from wama import tool_api as T


def _utilisateur(nom, role='communication'):
    """Utilisateur qui FRANCHIT le portier d'app, il ne le contourne pas.

    ⚠ Mesuré ici le 2026-09-11 : un compte neuf n'a AUCUN rôle, donc aucun accès à `imager` —
    les tests d'écriture rendaient tous `forbidden`, y compris ceux du chemin heureux. La voie
    `is_superuser=True` est ÉCARTÉE (même raison que `synthesizer/tests.py:38`) : neutraliser
    le portier rendrait ces tests aveugles à une régression du gating, qui est précisément ce
    que `_refus_app` doit tenir. `imager` exige le rôle `communication` (mesuré dans
    `DEFAULT_APP_ACCESS`), on l'accorde — et rien de plus, pour qu'il reste des apps REFUSÉES
    sur lesquelles éprouver la garde.
    """
    from django.contrib.auth.models import Group

    from wama.accounts.permissions import GROUP_PREFIX
    user = get_user_model().objects.create_user(username=nom, password='x')
    if role:
        groupe, _ = Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')
        user.groups.add(groupe)
    return user


def _item(user, prompt='une image de test'):
    """Le modèle le plus léger du registre de détail : ni fichier, ni dépendance."""
    from wama.imager.models import ImageGeneration
    return ImageGeneration.objects.create(user=user, prompt=prompt)


class ListMyItemsTest(TestCase):
    def setUp(self):
        self.moi = _utilisateur('moi')
        self.autre = _utilisateur('autre')

    def test_ne_rend_que_mes_elements(self):
        """L'ownership est la SEULE garantie de ces outils transverses (ils ne passent pas par
        le gating d'app) — c'est donc elle qu'il faut prouver, pas supposer."""
        _item(self.moi, 'à moi')
        _item(self.autre, 'à l’autre')
        out = T.list_my_items(self.moi)
        titres = ' '.join(str(i.get('titre') or '') for i in out['items'])
        self.assertNotIn('à l’autre', titres)
        self.assertTrue(all(i['app'] for i in out['items']))

    def test_refuse_un_statut_inconnu_en_nommant_les_valides(self):
        """Une erreur qui ne dit pas les valeurs acceptables oblige le modèle à deviner."""
        out = T.list_my_items(self.moi, statut='nawak')
        self.assertIn('error', out)
        self.assertIn('nawak', out['error'])
        self.assertIn('all', out['error'])

    def test_borne_la_limite_au_lieu_de_casser(self):
        """Un LLM envoie volontiers `limite=100000` ou `limite='beaucoup'`."""
        _item(self.moi)
        self.assertLessEqual(len(T.list_my_items(self.moi, limite=10 ** 6)['items']), 100)
        self.assertIsInstance(T.list_my_items(self.moi, limite='beaucoup')['items'], list)

    def test_la_date_est_comparable_pas_un_affichage(self):
        """Réserve 1 de §9ter : l'adapter rend « 12/08/2026 14:03 », lossy pour le calcul.
        Le listing doit rendre une date qu'on peut TRIER et COMPARER."""
        _item(self.moi)
        date = T.list_my_items(self.moi)['items'][0]['date']
        self.assertIsNotNone(date)
        from datetime import datetime
        datetime.fromisoformat(date)          # lève si ce n'est pas de l'ISO

    def test_refuse_l_anonyme(self):
        from django.contrib.auth.models import AnonymousUser
        self.assertIn('error', T.list_my_items(AnonymousUser()))


class ListUserFilesTest(TestCase):
    """`list_user_files` est transverse, donc autorisé à tous par `tool_accessible` : seul son
    corps peut refuser un appel sans compte (audit des droits, 2026-10-30)."""

    def test_an_anonymous_call_is_refused_and_creates_no_folder(self):
        from pathlib import Path

        from django.conf import settings
        from django.contrib.auth.models import AnonymousUser
        folder = Path(settings.MEDIA_ROOT) / 'users' / 'None'
        self.assertIn('error', T.list_user_files(AnonymousUser()))
        self.assertFalse(folder.exists())

    def test_a_signed_in_user_lists_their_folder(self):
        """Contre-épreuve : la garde ne ferme pas l'outil à ceux qui y ont droit."""
        user = _utilisateur('lister')
        out = T.list_user_files(user)
        self.assertNotIn('error', out)
        self.assertEqual(f'users/{user.id}/temp', out['folder'])

    @staticmethod
    def _write(relative):
        from pathlib import Path

        from django.conf import settings
        target = Path(settings.MEDIA_ROOT) / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b'x')
        return relative

    def test_every_folder_of_the_tree_is_listed_and_readable(self):
        """The scope is the File Manager's tree, read at its declaration — never a list of
        folders written in the tool (six of them until 2026-11-16)."""
        from wama.common.services.user_files import search_roots
        user = _utilisateur('tree')
        named = T.list_user_files(user, folder='')['locations']
        self.assertEqual([r['path'] for r in search_roots(user)], [l['path'] for l in named])
        self.assertGreater(len(named), 6)
        for location in named:
            if location['connected']:
                continue
            with self.subTest(folder=location['path']):
                path = self._write(f"{location['path']}/deep/witness.bin")
                out = T.list_user_files(user, folder=location['path'])
                self.assertEqual([path], [f['path'] for f in out['files']])
                self.assertEqual(('.bin', True), (out['files'][0]['ext'], out['complete']))
                below = T.list_user_files(user, folder=f"{location['path']}/deep")
                self.assertEqual([path], [f['path'] for f in below['files']])

    def test_a_folder_outside_the_tree_is_refused_and_the_tree_is_named(self):
        me, other = _utilisateur('inside'), _utilisateur('outside')
        self._write(f'users/{other.id}/temp/secret.bin')
        for folder in (f'users/{other.id}/temp', f'users/{me.id}/temp/../../{other.id}/temp',
                       'users', 'anon_input', '/etc'):
            with self.subTest(folder=folder):
                out = T.list_user_files(me, folder=folder)
                self.assertIn('error', out)
                self.assertNotIn('files', out)
                self.assertTrue(out['locations'])


class ManageUserFileTest(TestCase):
    """The File Manager's gestures on a file, by the page's own views (`manage_user_file`, 2026-12-07)
    : what the page does, the tool does — no second body ; deleting waits for the user's yes."""

    def setUp(self):
        self.user = _utilisateur('files_owner')
        self.temp = f'users/{self.user.id}/temp'
        ListUserFilesTest._write(f'{self.temp}/note.txt')

    def test_create_rename_move_inspect_and_delete_like_the_page(self):
        from pathlib import Path

        from django.conf import settings
        root = Path(settings.MEDIA_ROOT)
        made = T.manage_user_file(self.user, 'mkdir', new_name='rangement')
        self.assertTrue(made['done'] and (root / self.temp / 'rangement').is_dir(), made)
        # A parent named as list_user_files names it (from the media root), like the page.
        inner = T.manage_user_file(self.user, 'mkdir', f'{self.temp}/rangement', new_name='inner')
        self.assertTrue(inner['done'] and (root / self.temp / 'rangement' / 'inner').is_dir(), inner)
        renamed = T.manage_user_file(self.user, 'rename', f'{self.temp}/note.txt', new_name='memo.txt')
        self.assertEqual(f'{self.temp}/memo.txt', renamed['new_path'])
        moved = T.manage_user_file(self.user, 'move', f'{self.temp}/memo.txt',
                                   destination=f'{self.temp}/rangement')
        self.assertEqual(f'{self.temp}/rangement/memo.txt', moved['new_path'])
        seen = T.inspect_user_file(self.user, moved['new_path'])
        self.assertIn('usage', seen, "la fenêtre « Informations » du gestionnaire")
        gone = T.manage_user_file(self.user, 'delete', moved['new_path'])
        self.assertTrue(gone['done'])
        self.assertFalse((root / moved['new_path']).exists())

    def test_inspecting_a_result_file_names_its_card_by_the_tree_menu_s_view(self):
        """2026-12-16 — « de quelle card ce fichier est-il le résultat ? », the question of the tree's
        menu (`common:api_item_for_path`, `send_to.item_for_output_path`), read by its view."""
        from types import SimpleNamespace
        from unittest import mock
        path = f'{self.temp}/note.txt'
        with mock.patch('wama.common.services.send_to.item_for_output_path',
                        return_value=('transcriber', SimpleNamespace(pk=5))) as asked:
            seen = T.inspect_user_file(self.user, path)
        self.assertEqual({'app': 'transcriber', 'pk': 5}, seen['output_of'])
        self.assertEqual(path, asked.call_args.args[1])
        with mock.patch('wama.common.services.send_to.item_for_output_path',
                        return_value=(None, None)):
            self.assertNotIn('output_of', T.inspect_user_file(self.user, path))

    def test_another_account_file_and_an_unknown_action_get_an_error(self):
        other = _utilisateur('files_other')
        ListUserFilesTest._write(f'users/{other.id}/temp/secret.txt')
        out = T.manage_user_file(self.user, 'delete', f'users/{other.id}/temp/secret.txt')
        self.assertIn('error', out)
        self.assertIn('error', T.manage_user_file(self.user, 'shred', f'{self.temp}/note.txt'))
        from django.contrib.auth.models import AnonymousUser
        self.assertIn('error', T.manage_user_file(AnonymousUser(), 'mkdir', new_name='x'))

    def test_a_file_cards_use_is_kept_and_said_not_done(self):
        from unittest import mock
        # The page's view counts the cards by `file_references.usage` (imported at the call).
        used = {'count': 2, 'copies': 0, 'cards': [{'app': 'transcriber', 'object_type': 'x', 'pk': 1}]}
        with mock.patch('wama.common.utils.file_references.usage', return_value=used):
            out = T.manage_user_file(self.user, 'delete', f'{self.temp}/note.txt')
        # Not deleted, and said as such : the assistant's « done » list reads `result_error`.
        from wama.common.services.tool_trace import result_error
        self.assertTrue(out.get('in_use') and result_error(out), out)
        from pathlib import Path

        from django.conf import settings
        self.assertTrue((Path(settings.MEDIA_ROOT) / self.temp / 'note.txt').exists())

    def test_only_deleting_and_emptying_wait_for_the_user_s_yes(self):
        when = T.manage_user_file.wama_effect['when']
        self.assertTrue(T.manage_user_file.wama_effect['approval'])
        self.assertEqual({'delete': True, 'empty': True, 'rename': False, 'move': False, 'mkdir': False},
                         {a: when({'action': a}, self.user) for a in T._FILE_GESTURES})


class ListMediaAssetsTest(TestCase):
    """`list_media_assets` reads the page's own view in the page's scope : what the user may
    DESIGNATE (`media_paths.readable_by`) is what the tool lists — theirs, what is shared with
    them, the system's. Until 2026-11-16 it read the user's rows only."""

    @classmethod
    def setUpTestData(cls):
        from wama.media_library.models import SystemAsset, UserAsset
        cls.me, cls.other = _utilisateur('assets_me'), _utilisateur('assets_other')
        UserAsset.objects.create(user=cls.me, name='my voice', asset_type='voice',
                                 file=f'users/{cls.me.id}/media_library/assets/mine.wav')
        UserAsset.objects.create(user=cls.other, name='shared voice', asset_type='voice',
                                 file=f'users/{cls.other.id}/media_library/assets/shared.wav',
                                 visibility='public')
        UserAsset.objects.create(user=cls.other, name='private voice', asset_type='voice',
                                 file=f'users/{cls.other.id}/media_library/assets/private.wav')
        system = SystemAsset.objects.create(name='system voice', asset_type='voice')
        SystemAsset.objects.filter(pk=system.pk).update(file='media_library/system/voice.wav')
        SystemAsset.objects.create(name='system avatar', asset_type='avatar')

    def _origins(self, **kwargs):
        out = T.list_media_assets(self.me, **kwargs)
        self.assertNotIn('error', out)
        return {a['name']: a['origin'] for a in out['assets']}

    def test_mine_shared_and_system_are_listed_never_another_private_one(self):
        self.assertEqual({'my voice': 'mine', 'shared voice': 'shared', 'system voice': 'system'},
                         self._origins(asset_type='voice'))

    def test_each_row_carries_the_path_the_user_may_designate(self):
        from wama.common.utils.media_paths import readable_by
        out = T.list_media_assets(self.me, asset_type='voice')
        self.assertEqual(3, out['total'])
        for asset in out['assets']:
            with self.subTest(asset=asset['name']):
                self.assertTrue(readable_by(asset['path'], self.me))

    def test_one_origin_alone_and_a_search(self):
        self.assertEqual({'system voice': 'system', 'system avatar': 'system'},
                         self._origins(origin='system'))
        self.assertEqual({'shared voice': 'shared'}, self._origins(origin='shared'))
        self.assertEqual({'system avatar': 'system'}, self._origins(q='avatar'))
        self.assertIn('error', T.list_media_assets(self.me, origin='everyone'))

    def test_without_an_account_nothing_is_read(self):
        from django.contrib.auth.models import AnonymousUser
        self.assertIn('error', T.list_media_assets(AnonymousUser()))


class MediaLibraryGesturesTest(TestCase):
    """The media library's gestures by the page's own views (2026-12-07) : an asset edited or
    deleted by its owner only, the prompt keywords, the external banks' list."""

    def setUp(self):
        from wama.media_library.models import UserAsset
        self.me, self.other = _utilisateur('gestures_me'), _utilisateur('gestures_other')
        self.mine = UserAsset.objects.create(user=self.me, name='my voice', asset_type='voice',
                                             file=f'users/{self.me.id}/media_library/assets/m.wav')
        self.theirs = UserAsset.objects.create(user=self.other, name='their voice', asset_type='voice',
                                               file=f'users/{self.other.id}/media_library/assets/t.wav',
                                               visibility='public')

    def test_an_asset_is_edited_and_deleted_by_its_owner_only(self):
        from wama.media_library.models import UserAsset
        edited = T.manage_media_asset(self.me, 'edit', self.mine.pk, name='narrator', tags='calm')
        self.assertEqual(('narrator', 'calm'), (edited['name'], edited['tags']), edited)
        self.assertIn('error', T.manage_media_asset(self.me, 'edit', self.theirs.pk, name='x'),
                      'partagé = lecture seule')
        self.assertIn('error', T.manage_media_asset(self.me, 'delete', self.theirs.pk))
        self.assertTrue(UserAsset.objects.filter(pk=self.theirs.pk).exists())
        self.assertEqual({'deleted': self.mine.pk}, T.manage_media_asset(self.me, 'delete', self.mine.pk))
        self.assertFalse(UserAsset.objects.filter(pk=self.mine.pk).exists())

    def test_a_keyword_is_added_shared_copied_and_removed_like_on_the_page(self):
        added = T.manage_prompt_keyword(self.me, 'add', text='golden hour', category='style')
        self.assertTrue(added.get('success'), added)
        pk = added['keyword']['id']
        listed = T.list_prompt_keywords(self.me)
        words = [i.get('text') for c in listed['categories'].values() for i in c['items']]
        self.assertIn('golden hour', words)
        shared = T.manage_prompt_keyword(self.me, 'share', pk, scope='public')
        self.assertTrue(shared.get('success'), shared)
        copied = T.manage_prompt_keyword(self.other, 'copy', pk)
        self.assertTrue(copied.get('success'), copied)
        # Another author's keyword stays : the page's view answers `success: false`, said as an error.
        self.assertIn('error', T.manage_prompt_keyword(self.other, 'delete', pk))
        self.assertTrue(T.manage_prompt_keyword(self.me, 'delete', pk).get('success'))
        self.assertIn('error', T.manage_prompt_keyword(self.me, 'rename', pk))

    def test_what_waits_for_a_yes_and_what_is_refused_at_once(self):
        from wama.accounts.permissions import set_account_tier
        admin = _utilisateur('gestures_admin')
        set_account_tier(admin, 'admin')
        held = {a: T._keyword_needs_approval({'action': a}, self.me) for a in T._KEYWORD_ACTIONS}
        self.assertEqual({'share', 'delete'}, {a for a, h in held.items() if h})
        # Making system is an administrator's decision : asked of them, refused at once to others.
        self.assertTrue(T._keyword_needs_approval({'action': 'promote'}, admin))

    def test_the_banks_are_listed_and_an_import_reaches_the_page_s_domain_check(self):
        self.assertIn('providers', T.search_media_banks(self.me, asset_type='image'))
        # A query with no bank searches every bank the account can use, in one call (2026-12-25: tried one
        # by one, they used up the eight actions of a turn) ; a bank that refuses is said, not taken for empty.
        from wama.media_library.providers import base
        busy, asked = b'{"error": {"info": "Search is currently too busy."}}', []

        def answer(provider, url, *a, **k):
            asked.append(provider.slug)
            import io
            return io.BytesIO(busy if provider.slug == 'wikimedia' else json.dumps({'results': [
                {'id': str(i), 'title': 'deer', 'url': 'https://x.example/d.jpg'} for i in range(9)]}).encode())
        with mock.patch.object(base.BaseProvider, 'open_url', answer):
            found = T.search_media_banks(self.me, 'reindeer', 'image')
        self.assertEqual({'wikimedia', 'openverse'}, set(asked), 'a bank whose key is missing is not tried')
        self.assertEqual(['openverse'] * T.RESULTS_PER_BANK, [r['provider'] for r in found['results']])
        self.assertIn('too busy', found['banks_that_failed']['Wikimedia Commons'])
        # The import needs the number only: WAMA remembers the address, which a model copied wrong.
        self.assertNotIn('download_url', found['results'][0])
        with mock.patch.object(T, '_page_view', return_value=(None, {'id': 1})) as view:
            T.import_from_media_bank(self.me, 'openverse', '3', 'Un renne', download_url='https://wrong.example')
        self.assertEqual(('https://x.example/d.jpg', 'Un renne', 'image'), tuple(
            view.call_args.kwargs['data'][k] for k in ('_download_url', 'title', 'asset_type')))
        self.assertIn('refaire la recherche', T.import_from_media_bank(self.me, 'openverse', '999')['error'])
        # The import's arguments reach the view : the bank's declared domains judge the address.
        out = T.import_from_media_bank(self.me, 'wikimedia', '1', 'x', 'image',
                                       'https://elsewhere.example/x.jpg')
        self.assertIn('Domaine non autorisé', out.get('detail', ''), out)
        self.assertEqual({'edit': False, 'delete': True},
                         {a: T.manage_media_asset.wama_effect['when']({'action': a}, self.me)
                          for a in ('edit', 'delete')})
        from django.contrib.auth.models import AnonymousUser
        self.assertIn('error', T.search_media_banks(AnonymousUser()))


class GetItemDetailTest(TestCase):
    def setUp(self):
        self.moi = _utilisateur('moi2')
        self.autre = _utilisateur('autre2')

    def test_refuse_l_element_d_un_autre_utilisateur(self):
        """MÊME règle que `unified_detail` : si les deux portes divergent, l'assistant voit
        autre chose que l'inspecteur."""
        item = _item(self.autre)
        out = T.get_item_detail(self.moi, 'imager', item.pk)
        self.assertEqual(out.get('error'), 'forbidden')

    def test_nomme_les_apps_connues_quand_l_app_est_inconnue(self):
        out = T.get_item_detail(self.moi, 'app_qui_nexiste_pas', 1)
        self.assertIn('error', out)
        self.assertIn('imager', out['error'])

    def test_dit_introuvable_sans_lever_sur_un_pk_absent(self):
        out = T.get_item_detail(self.moi, 'imager', 10 ** 9)
        self.assertIn('error', out)
        self.assertNotEqual(out.get('error'), 'forbidden')

    def test_porte_les_cles_BRUTES_a_cote_de_l_affichage(self):
        """Réserve 1 de §9ter, l'autre moitié : `detail` est fait pour être lu, `raw` pour être
        calculé. Sans `raw`, un statut n'est lisible que via un libellé traduit."""
        item = _item(self.moi)
        out = T.get_item_detail(self.moi, 'imager', item.pk)
        self.assertIn('detail', out)
        self.assertIn('raw', out)
        self.assertIn('status', out['raw'])
        self.assertEqual(out['raw']['status'], item.status)


class GetItemMarksTest(TestCase):
    """The marks an item carries on its axis (`catalog/marks`, `ROUTE §10.7.14` step 1quater),
    by the common reader : the tool names no app — a statement of tracks is all it reads. The
    tracks are stated here on the lightest model of the journal, for the time of a test."""

    LABEL = 'imager.imagegeneration'
    LINES = [{'start': 0, 'end': 4, 'text': 'a'}, {'start': 4, 'end': 9, 'text': 'b'},
             {'start': 9, 'end': 12, 'text': 'c'}]
    TICKS = [{'time': 1.0}, {'time': 5.0}, {'time': 8.5}]

    def setUp(self):
        from wama.common.catalog import marks
        from wama.common.catalog.data_types import DataType
        previous = marks._REGISTRY.get(self.LABEL)
        marks.register_tracks(self.LABEL, (
            marks.Track('lines', 'Lines', source=lambda card: self.LINES, attributes=('text',),
                        main=True),
            marks.Track('ticks', 'Ticks', source=lambda card: self.TICKS, kind=DataType.EVENTS)))

        def restore():
            marks._REGISTRY.pop(self.LABEL, None)
            if previous is not None:
                marks._REGISTRY[self.LABEL] = previous
        self.addCleanup(restore)
        self.moi = _utilisateur('moi_marks')
        self.item = _item(self.moi)

    def _marks(self, **args):
        return T.get_item_marks(self.moi, 'imager', self.item.pk, **args)

    def test_without_a_track_it_lists_the_tracks_their_count_and_how_far_they_go(self):
        out = self._marks()
        self.assertEqual([('lines', 'segments', 3, 0.0, 12.0, True), ('ticks', 'events', 3, 1.0, 8.5, False)],
                         [(t['key'], t['kind'], t['count'], t['start'], t['end'], t['main'])
                          for t in out['tracks']])
        self.assertNotIn('marks', out)
        in_span = self._marks(start=4, end=9)
        self.assertEqual({'start': 4.0, 'end': 9.0}, in_span['span'])
        self.assertEqual({'lines': 1, 'ticks': 2}, {t['key']: t['in_span'] for t in in_span['tracks']})

    def test_a_track_is_read_whole_or_within_the_range_of_one_mark_of_another(self):
        whole = self._marks(track='lines')
        self.assertEqual((3, 3, [0, 1, 2]),
                         (whole['total'], whole['returned'], [m['rank'] for m in whole['marks']]))
        self.assertEqual({'start': 4.0, 'end': 9.0, 'text': 'b', 'origin': 'lines'},
                         whole['marks'][1]['mark'], 'under the common names')
        self.assertNotIn('span', whole)
        out = self._marks(track='ticks', within_track='lines', within_mark=1)
        self.assertEqual({'start': 4.0, 'end': 9.0, 'track': 'lines', 'rank': 1}, out['span'])
        self.assertEqual([{'rank': 1, 'mark': {'time': 5.0, 'origin': 'ticks'}, 'inside': True},
                          {'rank': 2, 'mark': {'time': 8.5, 'origin': 'ticks'}, 'inside': True}],
                         out['marks'])
        crossed = self._marks(track='lines', start=3, end=5)
        self.assertEqual([(0, False), (1, False)],
                         [(m['rank'], m['inside']) for m in crossed['marks']])
        self.assertEqual({'start': 0.0, 'end': 4.0, 'text': 'a', 'origin': 'lines'},
                         crossed['marks'][0]['mark'], 'a mark across the range is not cut')

    def test_a_long_track_comes_by_pages_and_says_where_to_read_on(self):
        first = self._marks(track='lines', limit=2)
        self.assertEqual((3, 2, 2), (first['total'], first['returned'], first['next_offset']))
        last = self._marks(track='lines', limit=2, offset=first['next_offset'])
        self.assertEqual([2], [m['rank'] for m in last['marks']])
        self.assertNotIn('next_offset', last)
        self.assertEqual(3, self._marks(track='lines', limit=10 ** 6, offset=-1)['returned'])
        from unittest import mock
        with mock.patch.object(T, 'MARKS_LIMIT_MAX', 2):
            capped = self._marks(track='lines', limit=10 ** 6)
        self.assertEqual((2, 2), (capped['returned'], capped['next_offset']),
                         'whatever is asked, one answer stays within the budget of a tool result')

    def test_the_item_of_someone_else_is_not_read(self):
        other = _item(_utilisateur('autre_marks'))
        self.assertEqual('forbidden',
                         T.get_item_marks(self.moi, 'imager', other.pk, track='lines').get('error'))
        self.assertIn('error', T.get_item_marks(None, 'imager', self.item.pk))

    def test_what_cannot_be_read_is_said_with_what_can(self):
        from wama.common.catalog import marks
        from wama.common.services.journal import sources
        self.assertIn('imager', T.get_item_marks(self.moi, 'no_such_app', 1)['error'])
        self.assertIn('lines', self._marks(track='absent')['error'])
        self.assertIn('lines', self._marks(track='ticks', within_track='absent', within_mark=0)['error'])
        self.assertIn('rang', self._marks(track='ticks', within_track='lines', within_mark=7)['error'])
        self.assertIn('invers', self._marks(track='lines', start=9, end=2)['error'])
        gone = T.get_item_marks(self.moi, 'imager', 10 ** 9)
        self.assertIn('introuvable', gone['error'])
        # Une card dont l'app ne déclare rien et qui ne porte aucun média analysé : rien à lire.
        stating = next(s.app for s in sources() if marks.tracks_of(s.model)
                       and s.model._meta.label_lower != self.LABEL)
        marks._REGISTRY.pop(self.LABEL, None)
        said = self._marks()['error']
        self.assertIn('aucune piste', said)
        self.assertIn(stating, said, 'and the apps whose items carry tracks are named')

    def test_it_answers_through_the_real_door_with_plain_data(self):
        out = T.execute_tool('get_item_marks', {'app': 'imager', 'pk': self.item.pk,
                                                'track': 'lines', 'start': 0}, self.moi)
        self.assertNotIn('error', out)
        self.assertEqual(out, json.loads(json.dumps(out)))

    def test_every_model_that_states_tracks_is_within_reach_of_the_tool(self):
        """The tool finds the model of an item where `list_my_items` found the item : the journal.
        An app that states tracks on a model the journal does not know would never be read."""
        from wama.common.catalog import marks
        from wama.common.services.journal import sources
        known = {s.model._meta.label_lower for s in sources()}
        stated = set(marks.registered())
        self.assertGreaterEqual(len(stated), 3, 'two worlds state tracks, and this test')
        self.assertEqual(set(), stated - known)


def witness_frames(path):
    """The analysis of a witness producer of IMAGES and VIDEOS (no real analysis, no ffmpeg)."""
    return [{'start': 0.0, 'end': 3.0}, {'start': 3.0, 'end': 7.0}]


class CardFileTracksTest(TestCase):
    """`ROUTE §10.7.14 ㉑` — the use : an item reads, with its own tracks, those of the media files
    it carries, keyed by their PLACE in the item (the port that holds the file, else the field of
    a result) — what WAMA detects in a file belongs to the file, every item that uses it sees it."""

    KEY = 'witness_cuts'

    def setUp(self):
        import shutil
        import tempfile
        from unittest import mock

        from django.test import override_settings

        from wama.common.catalog import marks
        from wama.common.catalog.data_types import DataType
        from wama.common.utils import media_marks as mm
        self.mm, self.marks = mm, marks
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        for patch in (override_settings(MEDIA_ROOT=self.root, CACHES={'default': {
                'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                'LOCATION': 'card-file-tracks'}}),):
            patch.enable()
            self.addCleanup(patch.disable)
        from django.core.cache import cache
        cache.clear()
        mm.producers()                      # the apps have registered : restored after the test
        registry = mock.patch.dict(mm._PRODUCERS, clear=True)
        registry.start()
        self.addCleanup(registry.stop)
        mm.register_producer(mm.Producer(
            track=marks.Track(self.KEY, 'Cuts', kind=DataType.SEGMENTS, origin=self.KEY,
                              gestures=marks.CUT_GESTURES, edits=marks.DERIVED),
            natures=('image', 'video'), detect=f'{__name__}:witness_frames'))
        self.moi = _utilisateur('moi_card_tracks')
        self.item = _item(self.moi)

    def _put(self, field, rel):
        import os
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as out:
            out.write(b'not really a media')
        type(self.item).objects.filter(pk=self.item.pk).update(**{field: rel})
        self.item.refresh_from_db()
        return rel

    def test_an_item_reads_the_tracks_of_its_files_under_their_place(self):
        from wama.common.utils.port_fields import port_field_map
        port = next((p for p, f in port_field_map(self.item).items() if f == 'reference_image'),
                    'reference_image')
        image = self._put('reference_image', f'users/{self.moi.pk}/imager/input/start.png')
        video = self._put('output_video', f'users/{self.moi.pk}/imager/output/clip.mp4')
        self.assertEqual([(port, image), ('output_video', video)], self.mm.card_media(self.item))
        listed = T.get_item_marks(self.moi, 'imager', self.item.pk)
        keys = [t['key'] for t in listed['tracks']]
        # No playback speed : the video is a RESULT, only an input file is set on an axis
        # (`setting_tracks.plays`, 2026-12-07).
        self.assertEqual([f'{port}.{self.KEY}', f'output_video.{self.KEY}'], keys,
                         'the place names the media : two files, two tracks, never mixed')
        self.assertEqual({'pending'}, {t['status'] for t in listed['tracks'][:2]},
                         'a page that opens queues the analysis of each file')
        self.assertFalse(any(t['main'] for t in listed['tracks']), 'the main track is stated')
        self.assertIn(' — ', listed['tracks'][1]['label'])
        self.assertTrue(self.mm.make_media_marks(video, self.KEY))
        read = T.get_item_marks(self.moi, 'imager', self.item.pk, track=f'output_video.{self.KEY}')
        self.assertEqual([(0.0, 3.0), (3.0, 7.0)],
                         [(m['mark']['start'], m['mark']['end']) for m in read['marks']])
        waiting = T.get_item_marks(self.moi, 'imager', self.item.pk, track=f'{port}.{self.KEY}')
        self.assertEqual(('pending', f'{port}.{self.KEY}'), (waiting['status'], waiting['track']))
        self.assertNotIn('marks', waiting)

    def test_the_tracks_the_app_states_come_first_and_keep_the_main_one(self):
        from wama.common.catalog.data_types import DataType
        previous = self.marks._REGISTRY.get(GetItemMarksTest.LABEL)
        self.marks.register_tracks(GetItemMarksTest.LABEL, (self.marks.Track(
            'lines', 'Lines', source=lambda card: GetItemMarksTest.LINES, kind=DataType.SEGMENTS,
            main=True),))
        self.addCleanup(lambda: self.marks._REGISTRY.__setitem__(GetItemMarksTest.LABEL, previous)
                        if previous is not None else self.marks._REGISTRY.pop(
                            GetItemMarksTest.LABEL, None))
        self._put('output_video', f'users/{self.moi.pk}/imager/output/clip.mp4')
        tracks = self.mm.card_tracks(self.item)
        self.assertEqual(['lines', f'output_video.{self.KEY}'], [t.key for t in tracks])
        self.assertEqual(['lines'], [t.key for t in tracks if t.main])
        self.assertEqual([], self.marks.validate(tracks), 'one statement, the common control')

    def _state_lines(self):
        from wama.common.catalog.data_types import DataType
        previous = self.marks._REGISTRY.get(GetItemMarksTest.LABEL)
        self.marks.register_tracks(GetItemMarksTest.LABEL, (self.marks.Track(
            'lines', 'Lines', source=lambda card: [
                {'start': 0, 'end': 4, 'text': 'a' * 500}, {'start': 4, 'end': 9, 'text': 'b'}],
            kind=DataType.SEGMENTS, attributes=('text',), main=True),))
        self.addCleanup(lambda: self.marks._REGISTRY.__setitem__(GetItemMarksTest.LABEL, previous)
                        if previous is not None else self.marks._REGISTRY.pop(
                            GetItemMarksTest.LABEL, None))

    def test_the_page_reads_the_same_tracks_by_the_route_of_the_item_lightened(self):
        """2026-11-28, the time zone of a card : the page reads the tracks of an item by a route
        addressed as its preview — the body of the assistant's tool, marks lightened (bounds and
        what the track states, a long text cut, nothing of what follows a mark)."""
        from django.urls import reverse
        self._state_lines()
        video = self._put('output_video', f'users/{self.moi.pk}/imager/output/clip.mp4')
        self._put('reference_image', f'users/{self.moi.pk}/imager/input/start.png')
        self.assertTrue(self.mm.make_media_marks(video, self.KEY))
        url = reverse('common:unified_marks', args=['imager', self.item.pk])
        self.client.force_login(self.moi)
        listed = self.client.get(url).json()
        told = T.get_item_marks(self.moi, 'imager', self.item.pk)
        self.assertEqual([t['key'] for t in told['tracks']], [t['key'] for t in listed['tracks']])
        self.assertEqual(told['tracks'], listed['tracks'], 'one body : the tool and the page')
        cuts = self.client.get(url, {'track': f'output_video.{self.KEY}'}).json()
        self.assertEqual([{'rank': 0, 'mark': {'start': 0.0, 'end': 3.0}},
                          {'rank': 1, 'mark': {'start': 3.0, 'end': 7.0}}], cuts['marks'])
        lines = self.client.get(url, {'track': 'lines'}).json()
        text = lines['marks'][0]['mark']['text']
        self.assertEqual((self.mm.LIGHT_TEXT + 1, '…'), (len(text), text[-1]))
        self.assertEqual({'start': 4.0, 'end': 9.0, 'text': 'b'}, lines['marks'][1]['mark'])
        window = self.client.get(url, {'track': 'lines', 'start': '5', 'end': '8'}).json()
        self.assertEqual(([1], {'start': 5.0, 'end': 8.0}),
                         ([m['rank'] for m in window['marks']], window['span']),
                         'the window the page shows : ranks of the whole track')
        paged = self.client.get(url, {'track': 'lines', 'limit': '1'}).json()
        self.assertEqual((2, 1, 1), (paged['total'], paged['returned'], paged['next_offset']))
        port = next(t['key'] for t in listed['tracks'] if t['key'].endswith(self.KEY)
                    and not t['key'].startswith('output_video'))
        waiting = self.client.get(url, {'track': port})
        self.assertEqual((200, 'pending'), (waiting.status_code, waiting.json()['status']))
        self.assertNotIn('marks', waiting.json())
        # An analysis that FAILED is tried again by a page that OPENS, never by a poll (the zone
        # asking again for a queued track, or reading a window) — the rule of the fine peaks.
        place = port[:-len(self.KEY) - 1]
        self.mm.mark_failed(dict(self.mm.card_media(self.item))[place], self.KEY)
        self.assertEqual('failed', self.client.get(url, {'track': port, 'poll': '1'}).json()['status'])
        self.assertEqual('pending', self.client.get(url, {'track': port}).json()['status'])
        self.assertEqual(400, self.client.get(url, {'track': 'absent'}).status_code)
        self.client.force_login(_utilisateur('autre_card_tracks'))
        self.assertEqual(403, self.client.get(url).status_code, 'the rule of the preview')

    def test_a_face_names_its_tracks_under_the_keys_of_the_item(self):
        """The preview says, for the face it shows, the tracks of the time zone : those of the file
        shown, under their place in the item ; on the face that shows the item's AXIS, those the
        app states too — stated without being read, the main one theirs."""
        self._state_lines()
        video = self._put('output_video', f'users/{self.moi.pk}/imager/output/clip.mp4')
        face = self.mm.card_face_marks(self.item, video)
        self.assertEqual((video, '', True, [f'output_video.{self.KEY}']),
                         (face['file'], face['main'], face['held'], [t['key'] for t in face['tracks']]))
        on_axis = self.mm.card_face_marks(self.item, video, axis=True)
        # A RESULT that is a video gets no playback speed : only an INPUT file is set on an axis
        # (`setting_tracks.plays`, 2026-12-07).
        self.assertEqual(('lines', ['lines', f'output_video.{self.KEY}']),
                         (on_axis['main'], [t['key'] for t in on_axis['tracks']]))
        self.assertNotIn('count', on_axis['tracks'][0], 'a stated track is not read for a preview')
        self.assertIn('count', on_axis['tracks'][1])
        # The parent of a file's track is named under the item's keys too : the page walks up from the
        # main track to its highest level (`wama-time-zone.js`, `levelOf`).
        nested = {'file': video, 'main': 'fine', 'tracks': [{'key': 'wide', 'parent': ''}, {'key': 'fine', 'parent': 'wide'}]}
        with mock.patch.object(self.mm, 'face_marks', return_value=nested) as read:
            said = self.mm.card_face_marks(self.item, video, retry_failed=False)
        self.assertEqual([('output_video.wide', ''), ('output_video.fine', 'output_video.wide')],
                         [(t['key'], t['parent']) for t in said['tracks']])
        self.assertFalse(read.call_args.kwargs['retry_failed'], 'a poll is passed on')
        # Un fichier que la card ne porte pas : ses pistes se disent, sous leurs clés de fichier —
        # la card ne lit pas leurs lignes.
        import os
        stray = f'users/{self.moi.pk}/elsewhere/other.mp4'
        os.makedirs(os.path.dirname(os.path.join(self.root, stray)), exist_ok=True)
        open(os.path.join(self.root, stray), 'wb').close()
        apart = self.mm.card_face_marks(self.item, stray)
        self.assertEqual((False, [self.KEY]), (apart['held'], [t['key'] for t in apart['tracks']]))
        self.assertEqual({}, self.mm.card_face_marks(self.item, f'users/{self.moi.pk}/notes.txt'))
        self.assertEqual({}, self.mm.card_face_marks(self.item, ''))

    def test_a_gesture_of_the_item_is_kept_with_its_use_of_the_file_and_replayed(self):
        """2026-11-29 (Fabien, 2026-11-28 : the track goes with the FILE, the gestures with the
        USE of the file by the item) : a gesture made on the track of an input file is kept in the
        row of its port, the track read as the item shows it — and the file's own track, like
        another item that uses the same file, stays whole. The assistant's tool and the page's
        route are one body."""
        from django.urls import reverse
        image = self._put('reference_image', f'users/{self.moi.pk}/imager/input/start.png')
        video = self._put('output_video', f'users/{self.moi.pk}/imager/output/clip.mp4')
        for rel in (image, video):
            self.assertTrue(self.mm.make_media_marks(rel, self.KEY))
        port = dict((rel, place) for place, rel in self.mm.card_media(self.item))[image]
        key = f'{port}.{self.KEY}'
        done = T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'mask', mark=0)
        self.assertEqual((1, 2, 1, []),
                         (done.get('edits'), done.get('count'), done.get('masked'), done.get('skipped')),
                         done)
        read = T.get_item_marks(self.moi, 'imager', self.item.pk, track=key)
        self.assertEqual(([True, None], 1),
                         ([m['mark'].get('masked') for m in read['marks']], read['edited']))
        listed = {t['key']: t for t in T.get_item_marks(self.moi, 'imager', self.item.pk)['tracks']}
        self.assertEqual((1, None), (listed[key].get('edited'),
                                     listed[f'output_video.{self.KEY}'].get('edited')))
        self.assertFalse(any(m.get('masked') for m in self.mm.read_media_tracks(image)[self.KEY]),
                         'the track of the file is never modified')
        twin = _item(self.moi)
        type(twin).objects.filter(pk=twin.pk).update(reference_image=image)
        other_use = T.get_item_marks(self.moi, 'imager', twin.pk, track=key)
        self.assertEqual(([None, None], False),
                         ([m['mark'].get('masked') for m in other_use['marks']], 'edited' in other_use),
                         'another item cuts the same file its own way')

        self.client.force_login(self.moi)
        edit = reverse('common:api_marks_edit', args=['imager', self.item.pk])

        def post(**body):
            return self.client.post(edit, data=json.dumps({'track': key, **body}),
                                    content_type='application/json')
        split = post(gesture='split', mark=1, at=5).json()
        self.assertEqual((2, 3, 1), (split['edits'], split['count'], split['masked']))
        shown = self.client.get(reverse('common:unified_marks', args=['imager', self.item.pk]),
                                {'track': key}).json()
        self.assertEqual([{'start': 0.0, 'end': 3.0, 'masked': True, 'touched': True},
                          {'start': 3.0, 'end': 5.0, 'touched': True},
                          {'start': 5.0, 'end': 7.0, 'touched': True}],
                         [m['mark'] for m in shown['marks']], 'the page draws the derived track')
        self.assertEqual(2, shown['edited'])
        counted = {t['key']: t['count'] for t in self.client.get(
            reverse('common:unified_marks', args=['imager', self.item.pk])).json()['tracks']}
        self.assertEqual(3, counted[key], 'the index counts the track as the item shows it')
        self.assertEqual((1, 2), tuple(post(gesture='undo').json()[n] for n in ('edits', 'count')))
        self.assertEqual((0, 0), tuple(post(gesture='reset').json()[n] for n in ('edits', 'masked')))
        self.assertNotIn('edited', T.get_item_marks(self.moi, 'imager', self.item.pk, track=key))

        # The history SLIDES, it never blocks (Fabien, 2026-12-09) : beyond its limit the oldest
        # gesture is FROZEN — still in the list, no longer undone. A note is cut, each gesture is
        # signed and dated. On the twin item, so the item above keeps its own history.
        from unittest import mock
        from wama.common.services import card_history
        from wama.common.utils.port_fields import port_edits
        with mock.patch.object(card_history, 'LIMIT', 1):
            self.assertEqual(1, T.edit_item_marks(self.moi, 'imager', twin.pk, key, 'mask',
                                                  mark=0, note='n' * 900).get('edits'))
            self.assertEqual(2, T.edit_item_marks(self.moi, 'imager', twin.pk, key, 'mask',
                                                  mark=1).get('edits'))
        self.assertEqual({key: {'undo': 1, 'redo': 0}}, card_history.counts(twin))
        self.assertEqual(1, T.edit_item_marks(self.moi, 'imager', twin.pk, key, 'undo')['edits'])
        nothing = T.edit_item_marks(self.moi, 'imager', twin.pk, key, 'undo').get('error', '')
        self.assertIn('Aucun geste', nothing, 'the frozen gesture is not undone')
        self.assertIn('1 geste(s) plus ancien(s) restent appliqués, figés', nothing,
                      'and the answer says what stays applied')
        twin.refresh_from_db()
        (kept,) = port_edits(twin, port, 0)[self.KEY]
        self.assertEqual((self.mm.NOTE_LIMIT, self.moi.username, True),
                         (len(kept['note']), kept['by'], bool(kept['on'])), 'the FIRST gesture is kept')

        # What cannot be done is said, and changes nothing.
        said = [T.edit_item_marks(self.moi, 'imager', self.item.pk, f'output_video.{self.KEY}',
                                  'mask', mark=0).get('error', ''),
                T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'delete', mark=0).get('error', ''),
                T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'undo').get('error', ''),
                T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'split', mark=0, at=99).get('error', ''),
                T.edit_item_marks(self.moi, 'imager', self.item.pk, 'absent', 'mask', mark=0).get('error', ''),
                T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'reset').get('error', '')]
        for expected, got in zip(('RÉSULTAT', 'ne le permet pas', 'Aucun geste', 'coupe', 'inconnue',
                                  'confirm=true'), said):
            self.assertIn(expected, got)
        self.assertEqual(400, post(gesture='split', mark=0, at=99).status_code)
        self.assertEqual(400, self.client.post(edit, data='{}', content_type='application/json').status_code)
        self.assertEqual(405, self.client.get(edit).status_code)
        stranger = _utilisateur('autre_gestes')
        self.assertEqual('forbidden', T.edit_item_marks(stranger, 'imager', self.item.pk, key,
                                                        'mask', mark=0).get('error'))
        self.client.force_login(stranger)
        self.assertEqual(404, post(gesture='mask', mark=0).status_code)
        # Seeing an item is not editing it — the rule of every write on an item
        # (`scoping.editable_or_404`) : a reader of a shared item reads its tracks and is refused
        # the gesture ; a COLLABORATOR makes it, and it is traced to them (E4).
        from wama.common.models import ObjectGrant, RunOutcome
        from wama.common.services.access_requests import entry_of
        from wama.common.services.sharing import partager
        partager(self.moi, self.item, 'public')
        self.assertEqual(200, self.client.get(
            reverse('common:unified_marks', args=['imager', self.item.pk])).status_code)
        self.assertEqual(404, post(gesture='mask', mark=0).status_code)
        entry = entry_of(self.item)
        ObjectGrant.objects.create(object_type=entry._meta.label, object_id=entry.pk,
                                   beneficiary=stranger, level='collaborate', state='granted')
        self.assertEqual(1, post(gesture='mask', mark=0).json()['edits'])
        traced = RunOutcome.objects.filter(signal='regle', user=stranger, object_id=self.item.pk)
        self.assertEqual(1, traced.count(), 'the gesture of a collaborator is traced, once done')
        self.assertEqual(0, T.edit_item_marks(stranger, 'imager', self.item.pk, key, 'undo').get('edits'))
        self.assertEqual(2, traced.count(), 'by the assistant as by the page : one body')
        self.assertFalse(RunOutcome.objects.filter(signal='regle', user=self.moi).exists(),
                         'nothing is noted for the owner')
        self.assertNotIn('edited', T.get_item_marks(self.moi, 'imager', self.item.pk, track=key))

    def test_a_mask_is_lifted_by_a_gesture_and_the_face_says_where_gestures_are_kept(self):
        """2026-11-29, the gestures on screen, then 2026-12-09 (`WAMA_COLLABORATION §7.0bis`) :
        undoing ONE gesture among the others is gone — the mask of a segment is lifted by a gesture
        of its own (`mask`, `set` {masked: false}), without undoing what was done since ; undo
        takes back the last gesture of the TRACK, and redo makes it again. The face of the preview
        says where the item can keep gestures (`editable` : the track of an INPUT that states
        some), counting the track as the item shows it. Gestures kept OUTSIDE the item's history
        (before it, or by code running before the relaunch) enter it, never lost."""
        image = self._put('reference_image', f'users/{self.moi.pk}/imager/input/start.png')
        video = self._put('output_video', f'users/{self.moi.pk}/imager/output/clip.mp4')
        for rel in (image, video):
            self.assertTrue(self.mm.make_media_marks(rel, self.KEY))
        port = dict((rel, place) for place, rel in self.mm.card_media(self.item))[image]
        key = f'{port}.{self.KEY}'

        def said(rel):
            (track,) = self.mm.card_face_marks(self.item, rel)['tracks']
            return track.get('editable'), track['count'], track.get('edited')

        def steps(rel):
            (track,) = self.mm.card_face_marks(self.item, rel)['tracks']
            return track.get('history')

        self.assertEqual(((True, 2, None), (None, 2, None)), (said(image), said(video)),
                         'gestures are kept with the use of an input, never on the track of a result')
        self.assertEqual(({'undo': 0, 'redo': 0}, None), (steps(image), steps(video)),
                         'a track the item keeps gestures on says what it can undo and redo (the '
                         'tools at the end of its line, 2026-12-09) ; the track of a result says nothing')

        def edit(gesture, **more):
            return T.edit_item_marks(self.moi, 'imager', self.item.pk, key, gesture, **more)
        edit('mask', mark=0)
        edit('split', mark=1, at=5)
        self.assertEqual((True, 3, 2), said(image), 'the face counts the track as the item shows it')
        lifted = edit('mask', mark=0, values={'masked': False})
        self.assertEqual((3, 3, 0, []), tuple(lifted.get(n) for n in ('edits', 'count', 'masked', 'skipped')),
                         'the mask is lifted, the cut made after it stays')
        self.assertIn("n'est pas masqué", edit('mask', mark=0, values={'masked': False}).get('error', ''))
        back = edit('undo')
        self.assertEqual((2, 1), (back.get('edits'), back.get('masked')), 'undo : the last of the track')
        self.assertEqual({'undo': 2, 'redo': 1}, steps(image), 'the face counts the history of the track')
        redone = edit('redo')
        self.assertEqual((3, 0), tuple(redone.get(n) for n in ('edits', 'masked')), redone)
        for _ in range(3):
            edit('undo')
        self.assertEqual((True, 2, None), said(image))
        # Kept outside the history (here, written straight into the row of the port) : the next
        # gesture adopts them first — undoing then takes back the right one.
        from wama.common.services import card_history
        from wama.common.utils.port_fields import port_edits, store_port_edits
        card_history.forget(self.item)
        kept = self.mm.revised_edits(next(t for t in self.mm.card_tracks(self.item) if t.key == key),
                                     self.marks.read_track(self.item, key, self.mm.card_tracks(self.item)),
                                     [], 'mask', 0, by=self.moi.username)
        store_port_edits(self.item, port, self.KEY, kept)
        self.assertEqual(2, edit('split', mark=1, at=5).get('edits'))
        self.assertEqual(['migrated', 'assistant'], [e['place'] for e in reversed(
            card_history.entries(self.item)['entries'])][:2])
        # Each line of the ONE history says WHERE it was made (decision 2 of 2026-12-08) : its place,
        # and its target named as the time zone names the track ; the panel of the clicked card
        # carries it (decision 6), its two bricks with it — nothing for an item without a gesture.
        from django.urls import reverse

        from wama.common.history_views import history_panel
        self.assertEqual({f'Cuts — {self.mm._place_label(self.item, port)}'},
                         {e['target_label'] for e in card_history.entries(self.item)['entries']})
        self.assertEqual((2, True), (history_panel('imager', self.item, self.moi)['total'],
                                     history_panel('imager', self.item, self.moi)['editable']))
        self.assertEqual({}, history_panel('imager', _item(self.moi), self.moi), 'no gesture, no brick')
        self.client.force_login(self.moi)
        detail = self.client.get(reverse('common:unified_detail', args=['imager', self.item.pk])).json()
        self.assertEqual((2, {'versions': 'card_versions', 'history': 'card_history'}),
                         (detail['history']['total'], detail['bricks']['slots']), detail)
        self.assertTrue(any(s.endswith('brick-card-history.js') or 'brick-card-history.js?' in s
                            for s in detail['bricks']['scripts']), detail['bricks'])
        self.assertEqual(1, edit('undo').get('edits'))
        self.assertEqual(1, len(port_edits(self.item, port, 0)[self.KEY]), 'the adopted mask stays')
        # The list after a request is computed apart from where it is kept (`revised_edits`) — the
        # list given is never changed.
        track = next(t for t in self.mm.card_tracks(self.item) if t.key == key)
        source = self.marks.read_track(self.item, key, self.mm.card_tracks(self.item))
        kept = self.mm.revised_edits(track, source, [], 'mask', 1)
        self.assertEqual(([], 1), (self.mm.revised_edits(track, source, kept, 'undo'), len(kept)))
        with self.assertRaises(self.mm.EditRefused):
            self.mm.revised_edits(track, source, kept, 'delete', 0)

    def test_the_history_holds_when_files_move_inputs_go_or_the_table_is_missing(self):
        """The re-reading of 2026-12-09 (`WAMA_COLLABORATION §7.0bis`) : a copy whose input file
        is another file carries its gestures ONCE ; gestures kept outside the history enter it
        before Ctrl+Z on the whole item ; Ctrl+Z goes past a track whose input is gone ; and before
        the relaunch (no table), a gesture applies, undo takes back the last one, redo says why
        not."""
        import shutil
        from unittest import mock

        from wama.common.services import card_history
        from wama.common.utils.port_fields import copy_inputs, port_edits, store_port_edits
        image = self._put('reference_image', f'users/{self.moi.pk}/imager/input/start.png')
        self.assertTrue(self.mm.make_media_marks(image, self.KEY))
        port = dict((rel, place) for place, rel in self.mm.card_media(self.item))[image]
        key = f'{port}.{self.KEY}'

        def edit(item, gesture, **more):
            return T.edit_item_marks(self.moi, 'imager', item.pk, key, gesture, **more)
        edit(self.item, 'mask', mark=0)
        edit(self.item, 'split', mark=1, at=5)
        # A copy holding ANOTHER file in the column : the gestures follow that file, never twice.
        other = _item(self.moi)
        moved = f'users/{self.moi.pk}/imager/input/start_copy.png'
        shutil.copy(f'{self.root}/{image}', f'{self.root}/{moved}')
        type(other).objects.filter(pk=other.pk).update(reference_image=moved)
        other.refresh_from_db()
        self.assertTrue(self.mm.make_media_marks(moved, self.KEY))
        copy_inputs(self.item, other)
        card_history.copy(self.item, other)
        self.assertEqual(2, len(port_edits(other, port)[self.KEY]))
        walked = T.undo_item_gestures(self.moi, 'imager', other.pk)
        self.assertEqual({key: {'undo': 1, 'redo': 1}}, walked.get('counts'), walked)
        self.assertEqual(1, len(port_edits(other, port)[self.KEY]), 'undo changed the copy, once')
        self.assertEqual({'assistant'}, {e['place'] for e in card_history.entries(other)['entries']},
                         'the copied gestures are the history of the copy, not gestures found outside it')
        # Kept OUTSIDE the history (written straight into the row) : Ctrl+Z on the whole item
        # adopts it first, then takes back the right gesture.
        track = next(t for t in self.mm.card_tracks(self.item) if t.key == key)
        source = self.marks.read_track(self.item, key, self.mm.card_tracks(self.item))
        current = port_edits(self.item, port)[self.KEY]
        store_port_edits(self.item, port, self.KEY, self.mm.revised_edits(
            track, source, current, 'mask', 2, by=self.moi.username))
        self.assertEqual(1, T.undo_item_gestures(self.moi, 'imager', self.item.pk).get('count'))
        self.assertEqual(current, port_edits(self.item, port)[self.KEY], 'the outside gesture, undone')
        self.assertEqual(3, card_history.entries(self.item)['total'], 'adopted, never lost')
        # The input gone : the track cannot be rebuilt, Ctrl+Z still goes past it.
        type(self.item).objects.filter(pk=self.item.pk).update(reference_image='')
        self.item.refresh_from_db()
        gone = T.undo_item_gestures(self.moi, 'imager', self.item.pk)
        self.assertNotIn('error', gone)
        self.assertEqual(1, gone.get('count'))
        # Before the relaunch (no table) : the path of before, redo says it waits for the relaunch.
        from wama.common.models import CardGesture
        rows = CardGesture.objects.count()
        with mock.patch.object(card_history, 'ready', return_value=False):
            self.assertEqual(2, edit(other, 'split', mark=0, at=0.5).get('edits'))
            self.assertEqual(1, edit(other, 'undo').get('edits'))
            self.assertIn('relancer', edit(other, 'redo').get('error', ''))
            self.assertIn('relance', T.undo_item_gestures(self.moi, 'imager', other.pk).get('error', ''))
        self.assertEqual(rows, CardGesture.objects.count())
        self.assertEqual({key: {'undo': 1, 'redo': 1}}, card_history.counts(other),
                         'without the table, the history is left as it was')

    def test_what_an_item_masks_of_an_input_file_is_its_cut_of_that_file(self):
        """2026-11-29 (`ROUTE §10.7.14 ⑱`) : the time an item masks on the tracks of an input file
        is its CUT of that file — said with the face of the preview (the axis skips it), with the
        track read again after a gesture, and to the assistant ; and whether a processing of the
        app RECEIVES it (a process states the port in `cut_inputs`) or only the preview skips it.
        Another item, the file itself, a result : no cut."""
        from unittest import mock

        from django.urls import reverse

        from wama.common.services.process_pipeline import AppPipeline, ProcessSpec
        image = self._put('reference_image', f'users/{self.moi.pk}/imager/input/start.png')
        video = self._put('output_video', f'users/{self.moi.pk}/imager/output/clip.mp4')
        for rel in (image, video):
            self.assertTrue(self.mm.make_media_marks(rel, self.KEY))
        port = dict((rel, place) for place, rel in self.mm.card_media(self.item))[image]
        key = f'{port}.{self.KEY}'

        def read(**more):
            return T.get_item_marks(self.moi, 'imager', self.item.pk, **more)

        untouched = self.mm.card_face_marks(self.item, image)
        self.assertNotIn('cut', untouched)
        self.assertNotIn('cuts', read())
        self.assertEqual({'hidden': [], 'received': False}, read(track=key)['cut'])
        self.assertEqual({'rel': image, 'hidden': []}, self.mm.card_cut(self.item, port))
        self.assertEqual({}, self.mm.card_cut(self.item, 'no_such_port'))

        T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'split', mark=1, at=5)
        self.assertNotIn('cut', self.mm.card_face_marks(self.item, image), 'a split masks nothing')
        T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'mask', mark=2)
        said = {'hidden': [[5.0, 7.0]], 'received': False}
        face = self.mm.card_face_marks(self.item, image)
        self.assertEqual(said, face['cut'])
        # La coupe s'ajoute à la face : le fichier et sa piste principale restent dits.
        self.assertEqual((image, untouched['main']), (face['file'], face['main']),
                         'a cut keeps the file and its main track')
        self.assertNotIn('cut', self.mm.card_face_marks(self.item, video), 'a result has no cut')
        self.assertEqual({port: said}, read()['cuts'])
        self.assertEqual(said, read(track=key)['cut'])
        self.assertEqual({'hidden': [], 'received': False},
                         read(track=f'output_video.{self.KEY}')['cut'])
        self.assertEqual({'rel': image, 'hidden': [[5.0, 7.0]]}, self.mm.card_cut(self.item, port))
        self.assertEqual({port: [[5.0, 7.0]]}, self.mm.card_cuts(self.item))
        self.client.force_login(self.moi)
        page = self.client.get(reverse('common:unified_marks', args=['imager', self.item.pk]),
                               {'track': key}).json()
        self.assertEqual(said, page['cut'], 'the page reads the cut with the track, after a gesture')
        twin = _item(self.moi)
        type(twin).objects.filter(pk=twin.pk).update(reference_image=image)
        self.assertEqual({}, self.mm.card_cuts(twin), 'another item cuts the same file its own way')
        whole = self.mm.marks_answer({}, image, 'the file', tracks=self.mm.media_tracks(image))
        self.assertEqual((1, False), (len(whole['tracks']), 'cuts' in whole),
                         'the file itself is never cut')

        # Received by a processing : a process of the app states the port.
        taking = AppPipeline('imager', (ProcessSpec('render', cut_inputs=(port,)),), label='x')
        with mock.patch('wama.common.services.process_pipeline.pipeline_of', return_value=taking):
            self.assertEqual({'hidden': [[5.0, 7.0]], 'received': True},
                             self.mm.card_face_marks(self.item, image)['cut'])
            self.assertTrue(read(track=key)['cut']['received'])

        # Masked next to it : one range ; the masks lifted : no cut, and the page is told so.
        T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'mask', mark=1)
        self.assertEqual([[3.0, 7.0]], self.mm.card_face_marks(self.item, image)['cut']['hidden'])
        T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'reset', confirm=True)
        self.assertNotIn('cut', self.mm.card_face_marks(self.item, image))
        self.assertEqual([], self.client.get(
            reverse('common:unified_marks', args=['imager', self.item.pk]),
            {'track': key}).json()['cut']['hidden'])

        # RÉORDONNÉE (2026-12-14) : rien de masqué, et pourtant une coupe — l'ordre où ce qui est
        # gardé s'enchaîne. La page et l'assistant reçoivent les morceaux (`montage`, une fin None
        # étant la fin du fichier), le traitement l'ordre, et sa photo en change.
        T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'reorder', mark=1, to=0)
        montage = [[3.0, 7.0], [0.0, 3.0], [7.0, None]]
        said = {'hidden': [], 'montage': montage, 'received': False}
        self.assertEqual(said, self.mm.card_face_marks(self.item, image)['cut'])
        self.assertEqual(said, read(track=key)['cut'])
        self.assertEqual({port: said}, read()['cuts'])
        self.assertEqual({'rel': image, 'hidden': [], 'order': [[3.0, 7.0], [0.0, 3.0]]},
                         self.mm.card_cut(self.item, port))
        self.assertEqual({}, self.mm.card_cuts(self.item), 'nothing is masked')
        self.assertEqual({port: {'hidden': [], 'order': [[3.0, 7.0], [0.0, 3.0]]}},
                         self.mm.port_cuts(self.item), 'what the snapshot of a process keeps')
        T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'reset', confirm=True)
        self.assertEqual({}, self.mm.port_cuts(self.item), 'back in the order of time : no cut')

    def test_a_file_out_of_the_media_or_of_no_analysed_nature_brings_no_track(self):
        self._put('reference_image', f'users/{self.moi.pk}/imager/input/prompts.txt')
        self.assertEqual([], self.mm.card_media(self.item))
        type(self.item).objects.filter(pk=self.item.pk).update(output_video='../elsewhere/clip.mp4')
        self.item.refresh_from_db()
        self.assertEqual([], self.mm.card_media(self.item))
        self.assertIn('aucune piste', T.get_item_marks(self.moi, 'imager', self.item.pk)['error'])


def witness_parts(path):
    """Three parts of a witness media, a gap between the second and the third."""
    return [{'start': 0.0, 'end': 3.0}, {'start': 3.0, 'end': 7.0}, {'start': 8.0, 'end': 10.0}]


class ExtractSegmentTest(TestCase):
    """`ROUTE §10.7.14 ⑳` (Fabien, 2026-12-09 : « extraire le segment en une nouvelle card fille ou
    unitaire ») : the gesture `extract` makes a card BORN of the segment — a copy of the item that
    points to the same file, its cut keeping the segment alone ; the item's track does not change.
    The witness set-up of `CardFileTracksTest`, its producer replaced by one that states `extract`."""

    KEY = CardFileTracksTest.KEY
    _put = CardFileTracksTest._put

    def setUp(self):
        from wama.common.catalog.data_types import DataType
        CardFileTracksTest.setUp(self)
        self.mm._PRODUCERS.clear()
        self.mm.register_producer(self.mm.Producer(
            track=self.marks.Track(self.KEY, 'Parts', kind=DataType.SEGMENTS, origin=self.KEY,
                                   gestures=('extract', 'mask', 'split'), edits=self.marks.DERIVED),
            natures=('image', 'audio'), detect=f'{__name__}:witness_parts'))

    def _analysed(self, card, field, rel):
        self.item = card
        self._put(field, rel)
        self.assertTrue(self.mm.make_media_marks(rel, self.KEY))
        place = dict((r, p) for p, r in self.mm.card_media(card))[rel]
        return f'{place}.{self.KEY}'

    def test_a_unitary_card_points_to_the_segment_alone(self):
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.common.utils.batch_common import batch_of
        lot, (first, _second) = _lot_de(type(self.item), self.moi, 2)
        image = f'users/{self.moi.pk}/imager/input/start.png'
        key = self._analysed(first, 'reference_image', image)
        source = self.item
        self.assertFalse(self.mm.card_face_marks(source, image)['extract_children'],
                         'the imager ranges no card under another : the page offers the unitary card')
        done = T.edit_item_marks(self.moi, 'imager', source.pk, key, 'extract', mark=1,
                                 values={'child': False})
        self.assertEqual((False, 3.0, 7.0, 2, [[7.0, 8.0]]),
                         (done.get('child'), done.get('start'), done.get('end'), done.get('masked'),
                          done.get('uncovered')), done)
        born = type(source).objects.get(pk=done['card'])
        self.assertNotEqual(source.pk, born.pk)
        self.assertEqual((1, 2), (batch_of(born).items.count(), lot.items.count()),
                         'a unitary card is alone in its lot, even when its source has sisters')
        self.assertEqual([[0.0, 3.0], [8.0, 10.0]], self.mm.card_cuts(born)[key.split('.')[0]])
        self.assertEqual({}, self.mm.card_cuts(source), 'the source keeps its track as it was')
        self.assertEqual(image, born.reference_image.name, 'no copy of the file')
        # 2026-12-14 : the born card STARTS AFRESH from what was kept — its history is frozen at
        # birth, neither undoing nor going back to the file's track gives the whole file again.
        from wama.common.services import card_history
        if card_history.ready():
            with self.assertRaises(self.mm.EditRefused):
                card_history.step(born, every=True, user=self.moi)
        T.edit_item_marks(self.moi, 'imager', born.pk, key, 'reset', confirm=True)
        self.assertEqual([[0.0, 3.0], [8.0, 10.0]], self.mm.card_cuts(born)[key.split('.')[0]])

    def test_a_selection_or_the_active_segments_make_one_card_showing_only_them(self):
        """2026-12-14 (Fabien : « extraire une sélection de segments […] une duplication qui ne
        montrerait que les segments actifs choisis par l'utilisateur ») : several segments, chosen
        or active, make ONE card ; the others are outside it — cut, absent from its timeline, out
        of reach of a gesture."""
        image = f'users/{self.moi.pk}/imager/input/start.png'
        key = self._analysed(self.item, 'reference_image', image)
        place = key.split('.')[0]
        chosen = T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'extract',
                                   values={'child': False, 'ranks': [2, 0]})
        self.assertEqual(([0, 2], [[0.0, 3.0], [8.0, 10.0]], 0.0, 10.0, 1),
                         (chosen.get('ranks'), chosen.get('segments'), chosen.get('start'),
                          chosen.get('end'), chosen.get('masked')), chosen)
        born = type(self.item).objects.get(pk=chosen['card'])
        self.assertEqual([[3.0, 7.0]], self.mm.card_cuts(born)[place])
        page = self.mm.marks_answer({}, born, 'x', track=key, tracks=self.mm.card_tracks(born),
                                    edits=self.mm.card_edits(born), light=True)
        self.assertEqual(([0, 2], 2), ([e['rank'] for e in page['marks']], page['total']),
                         'its timeline shows its segments only, each at its rank')
        counted = self.mm.marks_answer({}, born, 'x', tracks=self.mm.card_tracks(born),
                                       edits=self.mm.card_edits(born))
        self.assertEqual(2, next(t for t in counted['tracks'] if t['key'] == key)['count'])
        refused = T.edit_item_marks(self.moi, 'imager', born.pk, key, 'mask', mark=1,
                                    values={'masked': False})
        self.assertIn('hors de la card', refused.get('error', ''))
        # Without the history table, going back stops at the starting point as well.
        track = next(t for t in self.mm.card_tracks(born) if t.key == key)
        listed = self.mm.card_edits(born)[key]
        self.assertEqual(listed, self.mm.revised_edits(track, [], listed, 'reset'))
        with self.assertRaisesRegex(self.mm.EditRefused, 'point de départ'):
            self.mm.revised_edits(track, [], listed, 'undo')
        forged = T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'mask', mark=0,
                                   values={'outside': True})
        self.assertIn("extraction", forged.get('error', ''), 'only an extraction leaves a segment outside')
        # The ACTIVE segments : what the source keeps unmasked.
        T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'mask', mark=1)
        active = T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'extract',
                                   values={'child': False, 'active': True})
        self.assertEqual([0, 2], active.get('ranks'), active)
        again = type(self.item).objects.get(pk=active['card'])
        self.assertEqual([[3.0, 7.0]], self.mm.card_cuts(again)[place])
        # Extracted again from the extracted card : what is outside stays outside.
        nested = T.edit_item_marks(self.moi, 'imager', again.pk, key, 'extract',
                                   values={'child': False, 'ranks': [2]})
        self.assertEqual([[0.0, 7.0]], self.mm.card_cuts(type(self.item).objects.get(pk=nested['card']))[place])
        T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'mask', mark=0)
        T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'mask', mark=2)
        none = T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'extract',
                                 values={'child': False, 'active': True})
        self.assertIn('Aucun segment actif', none.get('error', ''))

    def test_what_cannot_be_extracted_is_said_and_nothing_is_born(self):
        image = f'users/{self.moi.pk}/imager/input/start.png'
        key = self._analysed(self.item, 'reference_image', image)
        count = type(self.item).objects.count()
        child = T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'extract', mark=1,
                                  values={'child': True})
        self.assertIn('unitaire', child.get('error', ''))
        T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'mask', mark=0)
        masked = T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'extract', mark=0)
        self.assertIn('masqué', masked.get('error', ''))
        absent = T.edit_item_marks(self.moi, 'imager', self.item.pk, key, 'extract', mark=9)
        self.assertIn('Aucun segment', absent.get('error', ''))
        self.assertEqual(count, type(self.item).objects.count())

    def test_a_child_card_is_ranged_under_its_source_once(self):
        from wama.composer.models import ComposerGeneration
        gen = ComposerGeneration.objects.create(user=self.moi, prompt='x', model='musicgen-small')
        audio = f'users/{self.moi.pk}/composer/input/song.wav'
        key = self._analysed(gen, 'melody_reference', audio)
        self.assertTrue(self.mm.card_face_marks(gen, audio)['extract_children'])
        done = self.mm.extract_segments(gen, key, [1], user=self.moi, place='preview')
        born = ComposerGeneration.objects.get(pk=done['card'])
        self.assertEqual((True, False, gen.pk, 'segment:3.000-7.000', 'Extrait 0:03 – 0:07'),
                         (done['child'], done['existing'], born.derived_from_id, born.derived_role,
                          born.derived_label))
        self.assertEqual([[0.0, 3.0], [8.0, 10.0]], self.mm.card_cuts(born)['work_audio'])
        again = self.mm.extract_segments(gen, key, [1], user=self.moi)
        self.assertEqual((born.pk, True, 0), (again['card'], again['existing'], again['masked']),
                         'extracting the same segment twice gives the same card')
        self.assertEqual(1, ComposerGeneration.objects.filter(derived_from=gen).count())
        # Several segments : one child card, named by their number and their extent.
        pair = self.mm.extract_segments(gen, key, [0, 2], user=self.moi)
        both = ComposerGeneration.objects.get(pk=pair['card'])
        self.assertTrue(both.derived_role.startswith('segments:2:0.000-10.000:'), both.derived_role)
        self.assertEqual('Extrait, 2 segments 0:00 – 0:10', both.derived_label)
        self.assertEqual(pair['card'], self.mm.extract_segments(gen, key, [2, 0], user=self.moi)['card'],
                         'the same segments, in any order, give the same card')
        self.assertEqual(2, ComposerGeneration.objects.filter(derived_from=gen).count())


class ListRegistriesTest(TestCase):
    def test_rend_chaque_registre_avec_sa_nature(self):
        """La `nature` est ce qui dit à l'assistant CE QU'IL LIT : une mesure du système réel
        n'a pas le même statut épistémique qu'une redéclaration de code."""
        out = T.list_registries(_utilisateur('moi3'))
        self.assertGreater(out['count'], 0)
        natures = {r['nature'] for r in out['registries']}
        self.assertTrue(natures <= {'mesure', 'derive', 'redeclaration', 'scan'}, natures)
        self.assertTrue(all(r['key'] and r['label'] for r in out['registries']))


class GetItemPreviewTest(TestCase):
    def setUp(self):
        self.moi = _utilisateur('prev1')
        self.autre = _utilisateur('prev2')

    def test_l_hote_FABRIQUE_ne_fuite_JAMAIS_dans_une_reponse(self):
        """🔴 LA garde de cet outil. Les adapters appellent `build_absolute_uri()`, qui exige un
        hôte : la requête synthétique en fabrique un FAUX. S'il sortait, l'assistant proposerait
        une URL qui ne résout nulle part — un lien mort présenté comme valide."""
        from wama.tool_api import _HOTE_SYNTHETIQUE
        item = _item(self.moi)
        out = T.get_item_preview(self.moi, 'imager', item.pk)
        self.assertNotIn(_HOTE_SYNTHETIQUE, json.dumps(out, default=str))

    def test_le_normaliseur_rend_bien_un_chemin_relatif(self):
        """Garde DIRECTE du normaliseur — le test ci-dessus serait vert sur une charge SANS
        aucune URL (donc vacueux). Celui-ci ne peut pas l'être : il fournit les URL lui-même."""
        from wama.tool_api import _HOTE_SYNTHETIQUE, _url_relative
        charge = {'url': f'http://{_HOTE_SYNTHETIQUE}/media/a.png',
                  'liste': [{'u': f'http://{_HOTE_SYNTHETIQUE}/media/b.png?x=1'}],
                  'intact': 'https://exemple.org/c.png'}
        out = _url_relative(charge)
        self.assertEqual(out['url'], '/media/a.png')
        self.assertEqual(out['liste'][0]['u'], '/media/b.png?x=1')
        self.assertEqual(out['intact'], 'https://exemple.org/c.png')   # hôte tiers préservé

    def test_annonce_ce_qui_EXISTE_avant_qu_on_le_demande(self):
        """`sides` est ce qui permet de répondre « où en est mon job » : `has_during` dit qu'un
        job en cours a DÉJÀ quelque chose à montrer."""
        item = _item(self.moi)
        out = T.get_item_preview(self.moi, 'imager', item.pk)
        self.assertIn('sides', out)
        for cle in ('has_input', 'has_output', 'has_during', 'during_capable'):
            self.assertIn(cle, out['sides'])

    def test_refuse_l_element_d_un_autre_utilisateur(self):
        """La permission n'est pas réécrite ici : elle vient de l'endpoint réutilisé."""
        item = _item(self.autre)
        self.assertEqual(T.get_item_preview(self.moi, 'imager', item.pk).get('error'), 'forbidden')

    def test_refuse_un_side_invalide_en_nommant_les_valides(self):
        out = T.get_item_preview(self.moi, 'imager', 1, side='nawak')
        self.assertIn('during', out['error'])
        self.assertIn('latest', out['error'])

    def test_latest_is_answered_by_the_face_it_resolved_not_as_a_missing_side(self):
        """2026-12-24 : `side='latest'` (the furthest step the item has finished) is a resolution,
        not a fallback — the tool hands the face the server chose and its `side` names it, where any
        other side answered by another face is told as missing."""
        item = _item(self.moi)
        out = T.get_item_preview(self.moi, 'imager', item.pk, side='latest')
        self.assertNotIn('error', out)
        self.assertEqual(out['side'], T.get_item_preview(self.moi, 'imager', item.pk)['side'],
                         'no step done : what the item starts from')

    def test_app_inconnue_sans_lever(self):
        self.assertIn('error', T.get_item_preview(self.moi, 'pasunapp', 1))

    def _during_frame(self, item):
        """Une image « pendant » publiée comme le fait la diffusion de l'imager (PartialFrames)."""
        import shutil
        import tempfile

        import io

        from django.test import override_settings
        from PIL import Image

        from wama.common.utils.preview_utils import PartialFrames
        jpeg = io.BytesIO()
        Image.new('RGB', (8, 8)).save(jpeg, format='JPEG')
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        media = override_settings(MEDIA_ROOT=root, MEDIA_URL='/media/')
        media.enable()
        self.addCleanup(media.disable)
        frames = PartialFrames('imager', item.pk, f'{root}/u/partials')
        self.addCleanup(frames.close)
        frames.publish({'latent': ('Diffusion', jpeg.getvalue())})

    def test_the_assistant_SEES_the_image_being_built(self):
        """2026-10-20 (Fabien : « que l'assistant bénéficie de la preview, y compris during »).
        La face Pendant, regardée par le modèle de vision de `look_at_image` — sur le fichier que
        l'aperçu commun vient de servir."""
        from unittest import mock
        item = _item(self.moi)
        self._during_frame(item)
        with mock.patch('wama.model_manager.services.vision_probe.describe_image_ollama',
                        return_value={'ok': True, 'description': 'un ciel', 'model': 'vlm'}) as vlm:
            out = T.get_item_preview(self.moi, 'imager', item.pk, side='during', look=True,
                                     question='le ciel ?')
        self.assertEqual('during', out['side'])
        self.assertEqual('un ciel', out['look']['images'][0]['description'])
        self.assertTrue(vlm.call_args.args[0].endswith(f'during_{item.pk}_latent.jpg'))
        self.assertEqual('le ciel ?', vlm.call_args.kwargs['prompt'])

    def test_a_face_that_does_not_exist_is_SAID_not_replaced_by_another(self):
        """Le serveur replie sur l'entrée quand la face demandée manque : sans ce contrôle,
        l'assistant décrirait l'entrée comme si c'était ce qui se construit."""
        item = _item(self.moi)
        out = T.get_item_preview(self.moi, 'imager', item.pk, side='during')
        self.assertIn('error', out)
        self.assertIn('during', out['error'])

    def test_compare_needs_an_output(self):
        item = _item(self.moi)
        self.assertIn('error', T.get_item_preview(self.moi, 'imager', item.pk, side='compare'))


class GetMyAccessTest(TestCase):
    def test_dit_les_apps_REFUSEES_autant_que_les_permises(self):
        """Sans la liste des refus, l'assistant ne peut qu'OMETTRE une app en silence — et
        l'utilisateur découvre le refus en cliquant au lieu de se l'entendre dire."""
        out = T.get_my_access(_utilisateur('acces1'))
        self.assertIn('apps_allowed', out)
        self.assertIn('apps_denied', out)
        from wama.accounts.permissions import all_gated_apps
        self.assertEqual(set(out['apps_allowed']) | set(out['apps_denied']), all_gated_apps())
        self.assertEqual(set(out['apps_allowed']) & set(out['apps_denied']), set())

    def test_n_elargit_aucun_droit_il_ne_fait_que_DIRE_la_decision(self):
        """La garde : cet outil doit rendre EXACTEMENT ce que `accessible()` décide. S'ils
        divergeaient, on aurait deux vérités sur les droits — la pire des deux."""
        from wama.accounts.permissions import accessible
        user = _utilisateur('acces2')
        out = T.get_my_access(user)
        for app in out['apps_allowed']:
            self.assertTrue(accessible(user, 'app', app), app)
        for app in out['apps_denied']:
            self.assertFalse(accessible(user, 'app', app), app)

    def test_refuse_l_anonyme(self):
        from django.contrib.auth.models import AnonymousUser
        self.assertIn('error', T.get_my_access(AnonymousUser()))


class ListMyMemoriesTest(TestCase):
    def test_ne_rend_jamais_la_file_de_revue(self):
        """🔴 LA garde de cet outil. `list_memories(en_attente=True)` est la file de revue
        (`store.review_queue` : ce qu'un compte peut valider). Si l'outil en rendait le
        contenu, l'assistant lirait du NON APPROUVÉ, que §6 rend volontairement invisible au
        rappel — voire les souvenirs d'autrui. Seul son compte sort (`pending_review`)."""
        from wama.common.memory.store import list_memories, remember
        moi = _utilisateur('mem1')
        remember('un souvenir non approuvé', kind='fact', provenance='test', user=moi)
        en_attente = [m['content'] for m in list_memories(moi, en_attente=True)]
        # ⚠ SANS CETTE LIGNE LE TEST SERAIT VACUEUX : une file de revue vide le rendrait vert
        # sans rien exclure — et il le resterait le jour où `remember()` approuverait d'office.
        self.assertTrue(en_attente, "file de revue vide : le test n'exclurait rien")
        rendus = [m['content'] for m in T.list_my_memories(moi)['memories']]
        for contenu in en_attente:
            self.assertNotIn(contenu, rendus)

    def test_est_aligne_sur_ce_que_le_rappel_peut_rendre(self):
        """Même source que la page « Mes souvenirs » et que `recall()` — jamais une requête
        parallèle, sinon on débogue une différence entre deux vérités."""
        from wama.common.memory.store import list_memories
        moi = _utilisateur('mem2')
        self.assertEqual(T.list_my_memories(moi)['total'], len(list_memories(moi)))

    def test_borne_la_limite_et_rend_une_date_comparable(self):
        moi = _utilisateur('mem3')
        out = T.list_my_memories(moi, limite=10 ** 6)
        self.assertLessEqual(len(out['memories']), 100)
        for m in out['memories']:
            if m['cree_le']:
                from datetime import datetime
                datetime.fromisoformat(m['cree_le'])

    def test_refuse_l_anonyme(self):
        from django.contrib.auth.models import AnonymousUser
        self.assertIn('error', T.list_my_memories(AnonymousUser()))


class VerbesDeCycleTest(TestCase):
    """🔴 Écritures. Leur garde d'app n'est portée NI par le registre (elles sont transverses
    par leur nom, donc `tool_accessible` les autorise) NI par `AppAccessMiddleware` (elles
    appellent la vue par une requête synthétique). Elle n'existe que dans leur corps — donc
    c'est elle qu'il faut prouver, et elle seule protège."""

    def setUp(self):
        self.moi = _utilisateur('cyc1')
        self.autre = _utilisateur('cyc2')

    def _app_refusee(self):
        refusees = T.get_my_access(self.moi)['apps_denied']
        if not refusees:
            self.skipTest("ce compte a accès à toutes les apps : la garde n'est pas éprouvable ici")
        return refusees[0]

    def test_la_garde_d_APP_tient_alors_que_les_DEUX_couches_habituelles_sont_absentes(self):
        """Le test qui justifie tout le bloc. On vérifie d'abord que les deux couches sont
        bien inertes ici — sinon on croirait tester la garde alors qu'autre chose protège."""
        from wama.accounts.permissions import tool_accessible
        app = self._app_refusee()
        self.assertTrue(tool_accessible(self.moi, 'delete_item'),
                        "si le registre gardait déjà, ce test ne prouverait rien")
        self.assertIsNone(T.app_id_for_tool('delete_item'))
        for outil in (T.delete_item, T.duplicate_item):
            self.assertEqual(outil(self.moi, app, 1).get('error'), 'forbidden', outil.__name__)
        self.assertEqual(T.clear_my_queue(self.moi, app, confirm=True).get('error'), 'forbidden')

    def test_clear_my_queue_REFUSE_sans_confirmation(self):
        """Un geste de masse qui part sur un malentendu ne se rattrape pas."""
        out = T.clear_my_queue(self.moi, 'imager')
        self.assertIn('error', out)
        self.assertNotEqual(out['error'], 'forbidden')      # c'est bien le REFUS de confirmation
        self.assertIn('confirm', out['error'])

    def test_ne_supprime_PAS_l_element_d_un_autre_utilisateur(self):
        from wama.imager.models import ImageGeneration
        item = _item(self.autre)
        T.delete_item(self.moi, 'imager', item.pk)
        self.assertTrue(ImageGeneration.objects.filter(pk=item.pk).exists(),
                        "l'élément d'autrui a été supprimé")

    def test_supprime_bien_le_MIEN(self):
        """Contre-épreuve du test précédent : sans elle, un outil qui ne supprime JAMAIS rien
        passerait les deux."""
        from wama.imager.models import ImageGeneration
        item = _item(self.moi)
        out = T.delete_item(self.moi, 'imager', item.pk)
        self.assertNotIn('error', out)
        self.assertFalse(ImageGeneration.objects.filter(pk=item.pk).exists())

    def test_a_shared_item_is_relinquished_and_the_tool_says_so(self):
        """Un élément PARTAGÉ ne part pas (2026-12-23, marche M1) : l'outil rend ce que dit la vue —
        `relinquished`, l'héritier, le message —, jamais « supprimé »."""
        from wama.common.services.sharing import share_with_person
        from wama.imager.models import ImageGeneration
        item = _item(self.moi)
        share_with_person(self.moi, item, ImageGeneration, self.autre, surface='imager')
        out = T.delete_item(self.moi, 'imager', item.pk)
        self.assertEqual((False, True, [self.autre.username]),
                         (out.get('deleted'), out.get('relinquished'), out.get('heirs')), out)
        self.assertTrue(ImageGeneration.objects.filter(pk=item.pk).exists())

    def test_removing_a_shared_item_for_all_is_confirmed_then_asked_of_each_share(self):
        """« Supprimer pour tous… » par l'outil de partage (2026-12-23, marche M2) : un geste que la
        page fait confirmer — sans `confirm`, rien n'est demandé ; avec, la vue pose une demande à
        chaque partage, et l'élément reste tant qu'ils n'ont pas consenti. Depuis le 2026-12-24, seul
        qui s'en est SERVI est sollicité (`share_removal.used_by`) : l'autre compte le télécharge."""
        from wama.common.models import ObjectGrant
        from wama.common.services import run_outcome
        from wama.common.services.sharing import share_with_person
        from wama.imager.models import ImageGeneration
        item = _item(self.moi)
        share_with_person(self.moi, item, ImageGeneration, self.autre, surface='imager')
        run_outcome.record('imager', item, 'telecharge', user=self.autre)
        waiting = T.share_item(self.moi, 'imager', item.pk, remove_for_all=True)
        self.assertTrue(waiting.get('awaiting_confirmation'), waiting)
        self.assertFalse(ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_REMOVE).exists())
        out = T.share_item(self.moi, 'imager', item.pk, remove_for_all=True, confirm=True)
        self.assertEqual((True, [self.autre.username]),
                         (out.get('removal_requested'), out.get('parties')), out)
        self.assertTrue(ImageGeneration.objects.filter(pk=item.pk).exists())

    def test_taking_back_one_share_line_asks_its_holder_through_the_page_route(self):
        """« retirer » UNE ligne de partage (2026-12-23) : `unshare='grant:<id>'` poste la route de
        la page Partages — la seule voie vers un partage transmis, dont le nom reste caché ; le
        partage reste jusqu'à l'accord de qui l'a reçu — s'il s'en est SERVI (2026-12-24,
        `share_removal.used_by`) ; sinon il part aussitôt. Une ligne d'autrui est refusée."""
        from wama.common.models import ObjectGrant
        from wama.common.services import run_outcome
        from wama.common.services.sharing import share_with_person
        from wama.imager.models import ImageGeneration
        unused = _item(self.moi)
        share_with_person(self.moi, unused, ImageGeneration, self.autre, surface='imager')
        quiet = ObjectGrant.objects.get(object_id=unused.pk, beneficiary=self.autre,
                                        object_type=unused._meta.label)
        out = T.share_item(self.moi, 'imager', unused.pk, unshare=f'grant:{quiet.pk}')
        self.assertEqual((1, False), (out.get('withdrawn'), out.get('unshare_requested')), out)
        item = _item(self.moi)
        share_with_person(self.moi, item, ImageGeneration, self.autre, surface='imager')
        run_outcome.record('imager', item, 'telecharge', user=self.autre)
        line = ObjectGrant.objects.get(object_id=item.pk, beneficiary=self.autre,
                                       object_type=item._meta.label)
        out = T.share_item(self.moi, 'imager', item.pk, unshare=f'grant:{line.pk}')
        self.assertTrue(out.get('unshare_requested'), out)
        self.assertTrue(ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_UNSHARE,
                                                   beneficiary=self.autre).exists())
        self.assertIn('error', T.share_item(self.autre, 'imager', item.pk,
                                            unshare=f'grant:{line.pk}'))
        self.assertIn('error', T.share_item(self.moi, 'imager', item.pk, unshare='grant:abc'))

    def test_duplique_le_MIEN_et_rend_un_nouvel_element(self):
        from wama.imager.models import ImageGeneration
        item = _item(self.moi, 'à dupliquer')
        avant = ImageGeneration.objects.filter(user=self.moi).count()
        out = T.duplicate_item(self.moi, 'imager', item.pk)
        self.assertNotIn('error', out, out)
        self.assertEqual(ImageGeneration.objects.filter(user=self.moi).count(), avant + 1)

    def test_les_trois_verbes_resolvent_sur_les_10_apps(self):
        """🔴 RECTIFICATION du 2026-09-12 (relevé de Fabien). La version du 11/09 affirmait
        « `duplicate` n'existe pas sur anonymizer, ni aucune des trois sur audio_enhancer ».
        LES DEUX ÉTAIENT FAUX, pour deux raisons différentes :
          • anonymizer nommait ses gestes d'après son modèle (`duplicate_media`,
            `clear_all_media`) — j'avais mesuré un NOM DE ROUTE et conclu sur l'existence d'un
            GESTE. Alias ajoutés à `ROUTE_ALIASES`, qui existe exactement pour ça (celui de
            `duplicate_media` retiré le 2026-10-31 : la route a pris le nom commun) ;
          • `audio_enhancer` n'est PAS une app : c'est la branche audio d'`enhancer`, et
            `TOOL_APP_ALIAS` le déclarait déjà.
        ⭐ *Un relevé par motif ne conclut pas.* Ce test remplace l'affirmation par la mesure.
        Depuis le 2026-11-27, chaque SURFACE de domaine aussi (`audio_enhancer`, celle que rend
        l'ajout d'un audio à l'enhancer) : ses gestes vivent sous l'app et le préfixe que son
        domaine DÉCLARE (`app_modes.surface_routes`) — l'assistant ne pouvait pas supprimer la
        card audio qu'il venait d'ajouter."""
        from wama.common.manifests.codegen.urls_gen import served_route
        from wama.common.utils.app_modes import domain_surface, get_domains, surface_routes
        apps = ['anonymizer', 'avatarizer', 'composer', 'converter', 'describer',
                'enhancer', 'imager', 'reader', 'synthesizer', 'transcriber']
        manques, surfaces = [], set()
        for app in apps:
            for surface in {app} | {domain_surface(app, d.get('id')) for d in get_domains(app)}:
                surfaces.add(surface)
                base, prefix = surface_routes(surface)
                for verbe, args in (('delete', [1]), ('duplicate', [1]), ('clear_all', [])):
                    if not served_route(base, verbe, args, prefix=prefix):
                        manques.append(f'{surface}.{verbe}')
        self.assertIn('enhancer.audio', surfaces, 'une clé de domaine est bien parcourue')
        self.assertEqual(manques, [], f'routes non résolues : {manques}')

    def test_dit_clairement_qu_une_route_MANQUE_au_lieu_d_echouer_obscurement(self):
        """Le cas reste à garder : une app SANS la route doit s'entendre dire laquelle manque,
        pas recevoir une trace. (`audio_enhancer` en était le cas réel jusqu'au 2026-11-27 : sa
        route se résout désormais sous l'enhancer — l'absence se simule.)"""
        from unittest import mock
        with mock.patch('wama.common.manifests.codegen.urls_gen.served_route', return_value=''):
            out = T.duplicate_item(self.moi, 'enhancer', 1)
        self.assertIn('error', out)
        self.assertIn('duplication', out['error'].lower())

    def test_an_audio_card_of_the_enhancer_is_deleted_by_its_surface(self):
        """The add tool names the card it creates by its KEY (`enhancer.audio`) : the delete
        tool takes that name and removes THAT card through the enhancer's audio route — never an
        image card of the same number (2026-11-27, found by playing the tool for real)."""
        from unittest import mock
        with mock.patch.object(T, '_refus_app', return_value=None) as guard, \
                mock.patch.object(T, '_poster_vue', return_value=(200, {})) as post:
            out = T.delete_item(self.moi, 'enhancer.audio', 7)
        self.assertEqual({'deleted': True, 'app': 'enhancer.audio', 'id': 7}, out)
        self.assertEqual(('enhancer', 'audio_delete', [7]), post.call_args.args[1:4])
        # The guard is given the element too since 2026-12-31 : a share opens its app for it (`§3bis.5`).
        guard.assert_called_once_with(self.moi, 'enhancer.audio', 7, change=False)

    def test_app_inconnue_sans_lever(self):
        for outil in (T.delete_item, T.duplicate_item):
            self.assertIn('error', outil(self.moi, 'pasunapp', 1))

    def test_refusent_l_anonyme(self):
        from django.contrib.auth.models import AnonymousUser
        a = AnonymousUser()
        self.assertIn('error', T.delete_item(a, 'imager', 1))
        self.assertIn('error', T.duplicate_item(a, 'imager', 1))
        self.assertIn('error', T.clear_my_queue(a, 'imager', confirm=True))


class AddItemToMediaLibraryTest(TestCase):
    """3ᵉ surface du geste médiathèque (menu « … » · route d'app · assistant). Ce qui se garde
    ici, c'est qu'elle n'en soit pas une VARIANTE : même brique, donc mêmes refus."""

    def setUp(self):
        self.moi = _utilisateur('mlib1')
        self.autre = _utilisateur('mlib2')

    def _avec_sortie(self, user):
        from django.core.files.base import ContentFile
        from wama.composer.models import ComposerGeneration
        gen = ComposerGeneration.objects.create(user=user, prompt='t', model='musicgen')
        gen.audio_output.save('wama_temoin_outil.wav', ContentFile(b'\x00'), save=True)
        return gen

    def test_a_role_declared_by_the_app_is_taken_without_asking(self):
        """Depuis le 2026-10-02 (`1ec0fd795`) le composer DÉCLARE le rôle de sa sortie
        (`result_role` : une musique est une musique) — le test d'avant attendait encore des
        candidats et était rouge depuis (relevé le 2026-11-08)."""
        gen = self._avec_sortie(self.moi)
        out = T.add_item_to_media_library(self.moi, 'composer', gen.pk)
        self.assertNotIn('candidates', out, out)
        self.assertEqual('audio_music', out.get('asset_type'), out)

    def test_without_a_declared_role_it_does_not_guess_and_lists_the_candidates(self):
        """Contre-épreuve : la même sortie, son rôle déclaré retiré du détail — un .wav peut être
        une voix, une musique ou un bruitage, le geste ne tranche pas (`admissible_roles`)."""
        from unittest import mock

        from wama.common.utils.detail_registry import DetailRegistry
        entry = dict(DetailRegistry.get('composer'))
        adapter = entry['adapter']
        entry['adapter'] = lambda instance: {k: v for k, v in adapter(instance).items()
                                             if k != 'result_role'}
        gen = self._avec_sortie(self.moi)
        with mock.patch.object(DetailRegistry, 'get', return_value=entry):
            out = T.add_item_to_media_library(self.moi, 'composer', gen.pk)
        self.assertIn('error', out)
        self.assertIn('audio_music', out.get('candidates') or [], out)
        self.assertGreater(len(out['candidates']), 1, out)

    def test_range_quand_le_role_est_fourni(self):
        from wama.media_library.models import UserAsset
        gen = self._avec_sortie(self.moi)
        out = T.add_item_to_media_library(self.moi, 'composer', gen.pk,
                                         asset_type='audio_music')
        self.assertNotIn('error', out, out)
        self.assertEqual(UserAsset.objects.get(pk=out['asset_id']).user, self.moi)

    def test_refuse_l_element_d_un_autre(self):
        gen = self._avec_sortie(self.autre)
        out = T.add_item_to_media_library(self.moi, 'composer', gen.pk,
                                         asset_type='audio_music')
        self.assertEqual(out.get('error'), 'forbidden')

    def test_n_est_pas_pris_pour_une_triade_add_to(self):
        """Son nom COMMENCE par `add_` : s'il matchait `add_to_<app>`, il serait gaté sur une
        app fantôme « item_to_media_library » et refusé à tout le monde."""
        self.assertIsNone(T.tool_role('add_item_to_media_library'))
        self.assertIsNone(T.app_id_for_tool('add_item_to_media_library'))


_LECTURES = ('list_my_items', 'get_item_detail', 'get_item_preview', 'get_item_result',
             'get_item_marks', 'get_file_marks', 'list_registries',
             'get_my_access', 'list_my_memories', 'list_datasets', 'list_languages')
_ECRITURES = ('delete_item', 'duplicate_item', 'clear_my_queue',
              'add_item_to_media_library')


class PorteTest(TestCase):
    """Les lectures doivent passer par `execute_tool`, qui promet de ne JAMAIS lever."""

    def test_toutes_sont_au_registre_et_decrites(self):
        desc = T.tool_descriptions()
        for nom in _LECTURES + _ECRITURES:
            self.assertIn(nom, T.TOOL_REGISTRY)
            self.assertTrue(str(desc[nom]['description']).strip(), nom)

    def test_aucune_n_est_prise_pour_un_outil_de_triade(self):
        """`get_item_detail` et `get_my_access` commencent par `get_` : si le motif de triade
        les attrapait, ils seraient gatés sur une app fantôme et refusés à tout le monde."""
        for nom in _LECTURES + _ECRITURES:
            self.assertIsNone(T.tool_role(nom), nom)
            self.assertIsNone(T.app_id_for_tool(nom), nom)

    def test_repondent_par_la_porte_reelle(self):
        moi = _utilisateur('moi4')
        _item(moi)
        for nom in ('list_my_items', 'list_registries', 'get_my_access', 'list_my_memories',
                    'list_datasets', 'list_languages'):
            self.assertNotIn('error', T.execute_tool(nom, {}, moi) or {}, nom)
