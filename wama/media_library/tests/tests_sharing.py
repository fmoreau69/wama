"""Le partage d'un asset de médiathèque — mesuré par les VUES, jamais par le queryset.

POURQUOI CE FICHIER. `UserAsset` héritait du mixin de visibilité depuis des mois, mais SANS
`ScopedManager` : `visible_to()` n'existait pas, les deux lectures filtraient par propriétaire, et
un partage ne montrait donc rien — sans la moindre erreur (mesuré le 2026-09-20). C'est le mode de
panne que la doctrine décrit comme le pire des retours : ça n'échoue pas et ça ne marche pas.

Les tests interrogent les ENDPOINTS depuis le compte d'un TIERS : c'est ce qui distingue « la
colonne est écrite » de « la personne voit » (même geste que `common/tests/tests_sharing.py`).

⚠ Identifiants en ANGLAIS, noms de tests compris (décision de Fabien, 2026-09-20) ; commentaires
et docstrings restent en français.
"""
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse

from wama.common.models import ObjectGrant, OrgUnit, ScopedVisibility
from wama.common.services.sharing import partager
from wama.common.utils.batch_common import batch_of
from wama.media_library.models import UserAsset


def _asset(user, name='photo', visibility=ScopedVisibility.VIS_PRIVATE, unit=None):
    return UserAsset.objects.create(
        user=user, name=name, asset_type='image',
        file=SimpleUploadedFile(f'{name}.png', b'\x89PNG'),
        visibility=visibility, scope_org_unit=unit,
    )


def _affiliate(user, code):
    profile = user.profile
    profile.org_entity_code = code
    profile.save(update_fields=['org_entity_code'])


class MediaLibrarySharingTest(TestCase):

    def setUp(self):
        self.owner = User.objects.create_user('proprio', password='x')
        self.other = User.objects.create_user('collegue', password='x')
        self.lab = OrgUnit.objects.create(code='LESCOT_ML', name='Lescot', unit_type='labo')
        _affiliate(self.owner, 'LESCOT_ML')
        self.client_other = Client()
        self.client_other.force_login(self.other)

    def test_the_page_edits_and_deletes_an_asset_at_the_address_of_its_view(self):
        """2026-12-27 : both buttons of the page called a half-composed address (404) since they were
        written. The page's own lines are read : what the template renders, composed as the script does."""
        import re
        from pathlib import Path

        from django.conf import settings
        from django.urls import resolve
        from py_mini_racer import MiniRacer
        html = self.client_other.get(reverse('media_library:index')).content.decode()
        script = (Path(settings.BASE_DIR) / 'staticfiles/media_library/js/media-library.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval('var ML_URLS = {%s};' % re.search(r'const ML_URLS = \{(.*?)\n\};', html, re.S).group(1))
        ctx.eval(re.search(r'const assetUrl = .*', script).group(0).replace('const ', 'var ', 1))
        calls = re.findall(r'fetch\((assetUrl\(ML_URLS\.(\w+)), [\w.]+\), \{', script)
        called = {key: call for call, key in calls}
        self.assertEqual({'edit', 'delete'}, set(called))
        for key, call in called.items():
            with self.subTest(gesture=key):
                match = resolve(ctx.eval(f'{call}, 7)'))
                self.assertEqual((f'api_{key}', {'pk': 7}), (match.url_name, match.kwargs))

    def _names_seen(self, client, **params):
        response = client.get(reverse('media_library:api_list'), params)
        self.assertEqual(200, response.status_code)
        return [a['name'] for a in response.json()['assets']]

    # ── LE test décisif ────────────────────────────────────────────────────────────────
    def test_asset_shared_with_unit_becomes_visible_to_its_members(self):
        asset = _asset(self.owner, 'le_mien')
        self.assertNotIn('le_mien', self._names_seen(self.client_other, scope='visible'))

        partager(self.owner, asset, ScopedVisibility.VIS_UNIT, org_unit_id=self.lab.id)
        self.assertNotIn('le_mien', self._names_seen(self.client_other, scope='visible'),
                         "hors de l'unité, un partage à l'unité ne doit RIEN montrer")

        _affiliate(self.other, 'LESCOT_ML')
        self.assertIn('le_mien', self._names_seen(self.client_other, scope='visible'))

    def test_counters_say_the_same_as_the_grid(self):
        """Un badge qui compte autre chose que ce que la page affiche est un mensonge muet."""
        _asset(self.owner, 'partagee', ScopedVisibility.VIS_PUBLIC)
        _asset(self.other, 'la_sienne')
        response = self.client_other.get(reverse('media_library:api_counts'),
                                         {'scope': 'visible'})
        self.assertEqual(2, response.json()['counts']['image'])
        self.assertEqual(2, len(self._names_seen(self.client_other, type='image',
                                                 scope='visible')))

    # ── La portée se DEMANDE : le sélecteur des apps ne bouge pas ──────────────────────
    def test_without_requested_scope_only_my_own_assets_are_listed(self):
        """`api_list` sert AUSSI `media-picker.js` (imager, imager_01, avatarizer). Le défaut
        reste « les miens » : élargir en silence ferait entrer l'asset d'autrui dans leur
        sélecteur de fichier."""
        _asset(self.owner, 'publique_d_autrui', ScopedVisibility.VIS_PUBLIC)
        _asset(self.other, 'la_mienne')
        self.assertEqual(['la_mienne'], self._names_seen(self.client_other))

    def test_anonymous_visitor_never_sees_public_assets_of_others(self):
        """⚠ Le compte de service anonyme est une VRAIE ligne `User` : `scoped_visible_q` pose
        `Q(visibility='public')` hors du test d'authentification. Sans garde, un visiteur verrait
        tous les assets publics du parc, avec leurs URL de fichier.

        Depuis le 2026-09-29 (`MEDIA_STORAGE_TIERING §8.6` D26) la route exige une connexion : un
        visiteur n'atteint plus la liste. La règle de portée reste mesurée directement — la
        désignation (`media_paths.readable_by`) s'appuie sur elle pour les assets partagés."""
        from wama.accounts.views import get_or_create_anonymous_user
        from wama.common.utils.scoping import listable_by
        from wama.media_library.models import UserAsset
        _asset(self.owner, 'publique_d_autrui', ScopedVisibility.VIS_PUBLIC)
        response = Client().get(reverse('media_library:api_list'), {'scope': 'visible'})
        self.assertEqual(403, response.status_code, 'un visiteur non connecté est refusé')
        self.assertFalse(listable_by(UserAsset.objects.all(), get_or_create_anonymous_user()).exists())

    # ── Le partage est en LECTURE SEULE ────────────────────────────────────────────────
    def test_recipient_can_neither_edit_nor_delete(self):
        asset = _asset(self.owner, 'intouchable', ScopedVisibility.VIS_PUBLIC)
        response = self.client_other.post(
            reverse('media_library:api_edit', args=[asset.id]),
            data='{"name": "vole"}', content_type='application/json')
        self.assertEqual(404, response.status_code)
        response = self.client_other.post(
            reverse('media_library:api_delete', args=[asset.id]))
        self.assertEqual(404, response.status_code)
        asset.refresh_from_db()
        self.assertEqual('intouchable', asset.name)

    def _shared_with_other(self, name='cedee', asset_type='image'):
        from wama.common.services.sharing import share_with_person
        asset = _asset(self.owner, name)
        share_with_person(self.owner, asset, UserAsset, self.other)
        ObjectGrant.objects.filter(beneficiary=self.other).update(state=ObjectGrant.STATE_GRANTED)
        UserAsset.objects.filter(pk=asset.pk).update(asset_type=asset_type)     # its consent was given then
        self.client.force_login(self.owner)
        return asset

    def _read(self, asset):
        return self.client.get(reverse('common:api_rag_from_files'), {'asset': asset.pk}).json()['shared']

    def test_deleting_a_shared_asset_cedes_it_to_those_who_received_it(self):
        """2026-12-27 : it was taken from them. The rule of a card (`WAMA_COLLABORATION §4.8`) holds for an
        asset: its owner relinquishes it, whoever received it keeps it and may take it over."""
        from wama.common.services.access_requests import answer_any
        asset = self._shared_with_other()
        _asset(self.other, 'cedee')                              # the heir already has one of that name
        said = self._read(asset)
        self.assertEqual('', said['refused'])
        self.assertIn('Médiathèque', said['text'], 'an asset leaves the library, not a queue')
        answer = self.client.post(reverse('media_library:api_delete', args=[asset.pk])).json()
        self.assertTrue(answer['relinquished'], answer)
        self.assertNotIn('cedee', self._names_seen(self.client), 'it has left its owner')
        self.assertEqual(2, self._names_seen(self.client_other, scope='visible').count('cedee'), 'still theirs')
        offer = ObjectGrant.objects.get(level=ObjectGrant.LEVEL_OWN, offered=True, beneficiary=self.other)
        answer_any(self.other, offer, True)
        asset.refresh_from_db()
        self.assertEqual((self.other, 'cedee (2)'), (asset.user, asset.name))
        self.assertIn(f'users/{self.other.pk}/', asset.file.name)
        self.assertTrue(asset.file.storage.exists(asset.file.name))

    def test_a_ceded_asset_keeps_its_file_so_nothing_drawn_from_it_is_named_or_taken(self):
        """The window named what comes from the asset, the ticked box also took what had COPIED its file — which
        stays, since the asset only changes hands."""
        from wama.common.models import LineageLink
        from wama.common.services import lineage
        asset, copied = self._shared_with_other(), _asset(self.owner, 'copied')
        lineage.record(copied, relation=LineageLink.RELATION_COPY, path=asset.file.name, user=self.owner)
        read = self.client.get(reverse('common:api_rag_from_files'), {'asset': asset.pk}).json()
        self.assertEqual([], read['drawn'])
        self.client.post(reverse('media_library:api_delete', args=[asset.pk]), {'drawn': '1'})
        self.assertTrue(UserAsset.objects.filter(pk=copied.pk).exists())

    def test_the_name_of_an_asset_waiting_for_its_heir_is_said_taken(self):
        from wama.media_library.services import name_taken
        asset = self._shared_with_other()
        self.assertIn('existe déjà', name_taken(self.owner, asset.name, asset.asset_type))
        self.client.post(reverse('media_library:api_delete', args=[asset.pk]))
        self.assertIn('dessaisi', name_taken(self.owner, asset.name, asset.asset_type))
        self.assertEqual('', name_taken(self.other, asset.name, asset.asset_type))

    def test_a_deleted_asset_leaves_no_trace_of_where_it_came_from(self):
        """Erased everywhere (GDPR) as by its page : the address and the account of its origin go with it."""
        from wama.common.models import LineageLink
        from wama.common.services import lineage, share_removal
        from wama.media_library.services import delete_asset
        for name, gesture in (('page', delete_asset),
                              ('everywhere', lambda a: share_removal.erase(self.owner, a, UserAsset))):
            with self.subTest(gesture=name):
                asset = _asset(self.owner, name)
                lineage.record(asset, relation=LineageLink.RELATION_ASSET, path='connected/origin.wav', user=self.owner)
                links = LineageLink.objects.filter(derived_app='media_library', derived_object_id=asset.pk)
                self.assertEqual(1, links.count())
                gesture(asset)
                self.assertEqual(0, links.count())

    def test_a_voice_shared_with_someone_does_not_change_hands_without_consent(self):
        """A voice is personal content : the refusal of a card, SAID by the window and by the route."""
        asset = self._shared_with_other('ma_voix', 'voice')
        self.assertIn('consentement', self._read(asset)['refused'])
        self.assertNotIn('Transférer', self._read(asset)['refused'], 'no such gesture on an asset')
        response = self.client.post(reverse('media_library:api_delete', args=[asset.pk]))
        self.assertEqual(409, response.status_code)
        self.assertIn('consentement', response.json()['error'])
        self.assertTrue(UserAsset.objects.filter(pk=asset.pk, user=self.owner).exists())

    def test_a_private_asset_is_deleted_and_what_was_made_from_it_only_if_asked(self):
        from wama.common.models import LineageLink
        from wama.common.services import lineage
        self.client.force_login(self.owner)
        for asked in (False, True):
            with self.subTest(asked=asked):
                asset, made = _asset(self.owner, f'source_{asked}'), _asset(self.owner, f'made_{asked}')
                lineage.record(made, relation=LineageLink.RELATION_ASSET, source=asset, user=self.owner)
                read = self.client.get(reverse('common:api_rag_from_files'), {'asset': asset.pk}).json()
                self.assertEqual(({'text': '', 'refused': ''}, 1), (read['shared'], len(read['drawn'])))
                self.client.post(reverse('media_library:api_delete', args=[asset.pk]), {'drawn': '1'} if asked else {})
                self.assertFalse(UserAsset.objects.filter(pk=asset.pk).exists())
                self.assertEqual(not asked, UserAsset.objects.filter(pk=made.pk).exists())

    def test_card_says_who_owns_the_asset(self):
        """Sans `is_mine`, l'interface offrirait « Modifier » sur l'asset d'un autre, et le
        serveur répondrait « Asset introuvable » — un clic pour rien."""
        _asset(self.owner, 'la_sienne', ScopedVisibility.VIS_PUBLIC)
        _asset(self.other, 'la_mienne')
        response = self.client_other.get(reverse('media_library:api_list'),
                                         {'scope': 'visible'})
        by_name = {a['name']: a for a in response.json()['assets']}
        self.assertFalse(by_name['la_sienne']['is_mine'])
        self.assertEqual('proprio', by_name['la_sienne']['owner'])
        self.assertTrue(by_name['la_mienne']['is_mine'])

    # ── Ce que le service commun fait d'un asset (aucun lot) ───────────────────────────
    def test_common_service_shares_an_asset_without_looking_for_a_batch(self):
        asset = _asset(self.owner, 'sans_lot')
        self.assertIsNone(batch_of(asset), "un asset n'appartient à aucun lot")
        report = partager(self.owner, asset, ScopedVisibility.VIS_PUBLIC)
        asset.refresh_from_db()
        self.assertEqual(ScopedVisibility.VIS_PUBLIC, asset.visibility)
        self.assertIsNone(report['lot'])
        self.assertFalse(report['lot_non_partageable'])

    def test_name_uniqueness_stays_per_user(self):
        """Élargir les gardes d'unicité à ce qui est visible bloquerait la création d'un asset
        dès qu'un homonyme public existe quelque part."""
        _asset(self.owner, 'voix', ScopedVisibility.VIS_PUBLIC)
        response = self.client_other.post(reverse('media_library:api_upload'), {
            'name': 'voix', 'asset_type': 'image',
            'file': SimpleUploadedFile('voix.png', b'\x89PNG'),
        })
        self.assertEqual(200, response.status_code, response.content[:200])

    # ── Le geste passe par la route COMMUNE ────────────────────────────────────────────
    def test_media_library_surface_is_registered(self):
        """`api_partage` résout le modèle par le registre d'aperçu. Sans cet enregistrement,
        l'entrée « Partager… » de la médiathèque répondrait « surface inconnue », en silence."""
        from wama.common.utils.preview_registry import PreviewRegistry
        self.assertIs(UserAsset, PreviewRegistry.get_model('media_library'))

    def test_common_route_shares_an_asset_end_to_end(self):
        asset = _asset(self.owner, 'par_le_commun')
        client_owner = Client()
        client_owner.force_login(self.owner)
        url = reverse('common:api_partage', args=['media_library', 'element', asset.id])

        read = client_owner.get(url)
        self.assertEqual(200, read.status_code)
        self.assertEqual(ScopedVisibility.VIS_PRIVATE, read.json()['etat']['visibility'])
        self.assertTrue(read.json()['portees'])

        write = client_owner.post(url, {'visibility': ScopedVisibility.VIS_PUBLIC})
        self.assertEqual(200, write.status_code, write.content[:200])
        asset.refresh_from_db()
        self.assertEqual(ScopedVisibility.VIS_PUBLIC, asset.visibility)
        self.assertIn('par_le_commun', self._names_seen(self.client_other, scope='visible'))

    def test_foreign_pk_returns_404_not_403(self):
        """Un 403 confirmerait l'existence de l'objet d'un autre (même règle que la file)."""
        asset = _asset(self.owner, 'pas_a_toi')
        response = self.client_other.get(
            reverse('common:api_partage', args=['media_library', 'element', asset.id]))
        self.assertEqual(404, response.status_code)

    # ── La garde de non-retour ─────────────────────────────────────────────────────────
    def test_model_exposes_both_named_paths(self):
        """C'est l'oubli qui a duré des mois : le mixin posé, le manager jamais."""
        self.assertTrue(hasattr(UserAsset.objects, 'visible_to'))
        self.assertTrue(hasattr(UserAsset.objects, 'owned_by'))


class SharingAPersonRequiresConsentTest(TestCase):
    """Partager ce qui porte une PERSONNE (une voix) demande un consentement (2026-09-30).

    Décision de Fabien : « s'il partage, c'est pour le rendre atteignable aux autres ; il faut
    juste le prévenir et lui faire valider le consentement. Sinon, il annule. Il peut aussi retirer
    le partage à tout moment. » La nature le DÉCLARE (`Nature.personal`) ; le service commun
    l'exige et en garde la trace (`common.ShareConsent`), retrait compris.
    """

    def setUp(self):
        self.owner = User.objects.create_user('voice_sharer', password='x')
        self.voice = UserAsset.objects.create(
            user=self.owner, name='my_voice', asset_type='voice',
            file=SimpleUploadedFile('my_voice.wav', b'RIFF0000WAVE'))
        self.client_owner = Client()
        self.client_owner.force_login(self.owner)
        self.url = reverse('common:api_partage', args=['media_library', 'element', self.voice.id])

    def _consents(self):
        from wama.common.models import ShareConsent
        return ShareConsent.objects.filter(object_type='media_library.UserAsset',
                                           object_id=self.voice.id)

    def test_the_voice_nature_states_it_carries_a_person_and_an_image_does_not(self):
        self.assertTrue(self.voice.share_consent_subject())
        image = _asset(self.owner, 'landscape')
        self.assertEqual('', image.share_consent_subject())

    def test_the_share_window_is_told_the_statement_before_anything_is_sent(self):
        state = self.client_owner.get(self.url).json()['etat']
        self.assertIn(self.voice.share_consent_subject(), state['consent']['statement'])

    def test_sharing_without_consent_is_refused_and_nothing_changes(self):
        from wama.common.services.sharing import ConsentRequired
        with self.assertRaises(ConsentRequired):
            partager(self.owner, self.voice, ScopedVisibility.VIS_PUBLIC)
        response = self.client_owner.post(self.url, {'visibility': ScopedVisibility.VIS_PUBLIC})
        self.assertEqual(409, response.status_code)
        self.assertTrue(response.json()['consent_required'])
        self.assertIn('retirer', response.json()['statement'])
        self.voice.refresh_from_db()
        self.assertEqual(ScopedVisibility.VIS_PRIVATE, self.voice.visibility)
        self.assertFalse(self._consents().exists())

    def test_sharing_with_consent_is_applied_and_the_statement_is_kept(self):
        response = self.client_owner.post(self.url, {'visibility': ScopedVisibility.VIS_PUBLIC,
                                                     'consent': '1'})
        self.assertEqual(200, response.status_code, response.content[:200])
        self.voice.refresh_from_db()
        self.assertEqual(ScopedVisibility.VIS_PUBLIC, self.voice.visibility)
        record = self._consents().get()
        self.assertEqual((record.user, record.visibility), (self.owner, ScopedVisibility.VIS_PUBLIC))
        self.assertIn(self.voice.share_consent_subject(), record.statement)

    def test_withdrawing_the_share_needs_no_consent_and_is_recorded(self):
        # Retirer un partage PUBLIC demande l'accord du niveau, qui répond par les administrateurs de
        # la sorte du propriétaire (M3, puis `administrators(like=…)`, 2026-12-24) ; un administrateur
        # n'a pas à se le demander. Le propriétaire l'est ici : le retrait est immédiat, et c'est sa
        # TRACE de consentement que ce test garde, pas la voie de l'accord (`tests_person_sharing`).
        from wama.accounts.permissions import set_account_tier
        set_account_tier(self.owner, 'admin')
        partager(self.owner, self.voice, ScopedVisibility.VIS_PUBLIC, consent=True)
        response = self.client_owner.post(self.url, {'visibility': ScopedVisibility.VIS_PRIVATE})
        self.assertEqual(200, response.status_code, response.content[:200])
        self.voice.refresh_from_db()
        self.assertEqual(ScopedVisibility.VIS_PRIVATE, self.voice.visibility)
        latest = self._consents().first()
        self.assertTrue(latest.is_withdrawal)
        self.assertEqual('', latest.statement)
        self.assertEqual(2, self._consents().count())

    def test_an_asset_without_a_person_shares_as_before(self):
        image = _asset(self.owner, 'plain_picture')
        partager(self.owner, image, ScopedVisibility.VIS_PUBLIC)
        image.refresh_from_db()
        self.assertEqual(ScopedVisibility.VIS_PUBLIC, image.visibility)
