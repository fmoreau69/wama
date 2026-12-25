"""
Modération à la première connexion (`PROFILES_PERMISSIONS.md §1.8`, corrigée le 2026-10-20).

Vécu : un collègue s'est connecté par l'annuaire, a lu « Wrong ID or password », et personne n'a
reçu de demande. Son compte EXISTAIT, inactif. Le formulaire disait « mauvais identifiants » pour
toute erreur, la demande ne partait que par un email qui ne partait pas, et la tentative suivante
n'était journalisée nulle part. Aucun test ne couvrait ce chemin : ces gardes tiennent ce qu'on ne
voit qu'en se connectant avec un compte NEUF de l'annuaire.

Sans annuaire : le moteur LDAP est simulé au point exact où il rend la main (`authenticate` rend le
compte, `get_or_build_user` le construit) ; le reste — formulaire, vue, gabarit, signaux,
notifications, journal — est le vrai.
"""
from unittest import mock

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from wama.accounts import moderation
from wama.accounts.permissions import set_account_tier
from wama.accounts.ldap_backend import WamaLDAPBackend
from wama.accounts.models import AccessLog
from wama.common.models import Notification

BROWSER = {'REMOTE_ADDR': '10.1.2.3', 'HTTP_USER_AGENT': 'Mozilla/5.0'}


@override_settings(WAMA_MODERATOR_EMAILS=['moderation@test.local'])
class FirstLoginModerationTests(TestCase):

    def setUp(self):
        self.admin = User.objects.create_user('the.admin', password='x', email='admin@test.local')
        set_account_tier(self.admin, 'admin')
        self.root = User.objects.create_superuser('the.root', password='x', email='root@test.local')
        self.dev = User.objects.create_user('the.dev', password='x')
        set_account_tier(self.dev, 'developpeur')

    def _first_login(self, username='new.colleague'):
        """Ce que fait le moteur LDAP pour un nom inconnu de WAMA : il construit le compte, que
        `WamaLDAPBackend` rend inactif, puis django_auth_ldap l'enregistre."""
        built = User(username=username, email=f'{username}@test.local')
        with mock.patch('django_auth_ldap.backend.LDAPBackend.get_or_build_user',
                        return_value=(built, True)):
            user, created = WamaLDAPBackend().get_or_build_user(username, None)
        self.assertTrue(created)
        user.save()
        return user

    def _pending(self, user):
        return Notification.objects.filter(kind=moderation.ACCOUNT_PENDING_KIND,
                                           object_type='User', object_id=str(user.pk))

    def test_a_first_ldap_login_creates_an_inactive_account_and_asks_inside_wama_and_by_email(self):
        user = self._first_login()
        self.assertFalse(User.objects.get(pk=user.pk).is_active)
        self.assertEqual({self.admin, self.root}, {n.recipient for n in self._pending(user)})
        self.assertEqual(reverse('accounts:user-management'), self._pending(user).first().url)
        self.assertEqual(1, len(mail.outbox))
        self.assertEqual(['moderation@test.local'], mail.outbox[0].to)

    def test_the_set_moderator_addresses_are_for_people_never_for_a_test_account(self):
        """Restes du 2026-12-25 : la liste réglée (`WAMA_MODERATOR_EMAILS`) court-circuitait la
        règle des sortes de compte — un compte de test à valider écrivait aux vraies personnes. Il
        écrit à ses administrateurs de test ; un compte de personne garde la liste réglée."""
        from wama.accounts.permissions import TEST_ACCOUNT_PREFIX
        test_admin = User.objects.create_user(f'{TEST_ACCOUNT_PREFIX}mod_admin', password='x',
                                              email='test-admin@test.local')
        set_account_tier(test_admin, 'admin')
        candidate = User(username=f'{TEST_ACCOUNT_PREFIX}candidate')
        self.assertEqual(['test-admin@test.local'], moderation._moderator_emails(like=candidate))
        person = User(username='a.person')
        self.assertEqual(['moderation@test.local'], moderation._moderator_emails(like=person))

    def test_the_request_goes_only_to_those_who_can_activate(self):
        user = self._first_login()
        self.assertNotIn(self.dev, {n.recipient for n in self._pending(user)})
        from wama.accounts.views import is_admin
        self.assertEqual({u for u in User.objects.filter(is_active=True) if is_admin(u)},
                         set(moderation.account_moderators()))

    def test_the_pending_account_learns_it_waits_instead_of_a_password_error(self):
        user = self._first_login()
        with mock.patch.object(WamaLDAPBackend, 'authenticate', return_value=user):
            page = self.client.post(reverse('accounts:login'),
                                    {'username': user.username, 'password': 'ldap-ok'}, **BROWSER)
        self.assertEqual(200, page.status_code)
        self.assertContains(page, 'en attente de validation par un administrateur')
        self.assertNotContains(page, 'Wrong ID or password')
        self.assertNotIn('Invalid credentials.', [str(m) for m in page.context['messages']])
        self.assertFalse(page.wsgi_request.user.is_authenticated)
        row = AccessLog.objects.filter(event='login_denied').latest('pk')
        self.assertEqual((user.username, 'inactive'), (row.username, row.reason))

    def test_a_wrong_password_still_reads_wrong_id_or_password(self):
        """Contre-épreuve : un compte inactif LOCAL n'a rien prouvé (`ModelBackend` le refuse
        avant le formulaire) — il ne doit pas apprendre que le compte existe."""
        User.objects.create_user('local.pending', password='right', is_active=False)
        page = self.client.post(reverse('accounts:login'),
                                {'username': 'local.pending', 'password': 'right'}, **BROWSER)
        self.assertContains(page, 'Wrong ID or password')
        self.assertNotContains(page, 'en attente de validation')

    def test_a_retry_does_not_ask_twice_but_a_read_request_is_asked_again(self):
        user = self._first_login()
        self.assertEqual({'in_app': 0, 'email': False}, moderation.request_moderation(user))
        self.assertEqual(2, self._pending(user).count())
        self.assertEqual(1, len(mail.outbox))
        # Lue sans être traitée : le compte qui retente la remet sous les yeux des modérateurs.
        from django.utils import timezone
        self._pending(user).update(read_at=timezone.now())
        moderation.pending_login(user)
        self.assertEqual(2, self._pending(user).filter(read_at__isnull=True).count())

    def test_the_real_ldap_library_path_from_first_login_to_entry(self):
        """De bout en bout par le VRAI chemin de django_auth_ldap (2026-10-28, Fabien : « il faut
        qu'on soit sûr que ça fonctionne correctement ») : seul l'ANNUAIRE est simulé — son nom
        distingué, son contrôle du mot de passe, ses attributs. La bibliothèque construit le
        compte, le remplit, émet `populate_user` et l'enregistre elle-même ; les gardes
        ci-dessus remplaçaient cette étape et l'enregistraient à sa place."""
        import ldap
        from django_auth_ldap.backend import _LDAPUser

        def load_dn(ldap_user):
            ldap_user._user_dn = f'uid={ldap_user._username},ou=people,dc=test'

        def bind_as(ldap_user, dn, password, sticky=False):
            if password != 'directory-password':
                raise ldap.INVALID_CREDENTIALS()

        def load_attrs(ldap_user):
            ldap_user._user_attrs = {'givenName': ['Nouvelle'], 'sn': ['Collègue'],
                                     'mail': ['nouvelle.collegue@univ.test'],
                                     'uid': [ldap_user._username]}

        def post_login(password):
            return self.client.post(reverse('accounts:login'),
                                    {'username': 'nouvelle.collegue', 'password': password}, **BROWSER)

        directory = mock.patch.multiple(_LDAPUser, _load_user_dn=load_dn, _bind_as=bind_as,
                                        _load_user_attrs=load_attrs)
        attributes = override_settings(AUTH_LDAP_USER_ATTR_MAP={
            'first_name': 'givenName', 'last_name': 'sn', 'email': 'mail'})
        with directory, attributes:
            # Un mot de passe que l'annuaire refuse : aucun compte, « mauvais identifiants ».
            page = post_login('typo')
            self.assertContains(page, 'Wrong ID or password')
            self.assertFalse(User.objects.filter(username='nouvelle.collegue').exists())
            # Le bon : le compte naît INACTIF, rempli par l'annuaire, et la personne lit qu'elle
            # attend — DÈS cette première tentative, c'était le défaut du 20/10.
            page = post_login('directory-password')
            self.assertContains(page, 'en attente de validation par un administrateur')
            self.assertNotContains(page, 'Wrong ID or password')
            newcomer = User.objects.get(username='nouvelle.collegue')
            self.assertFalse(newcomer.is_active)
            self.assertEqual(('Nouvelle', 'nouvelle.collegue@univ.test'),
                             (newcomer.first_name, newcomer.email))
            self.assertFalse(newcomer.has_usable_password(), "le mot de passe reste à l'annuaire")
            # La demande : dans WAMA à ceux qui peuvent activer, une fois ; un email aux modérateurs.
            self.assertEqual({self.admin, self.root},
                             {n.recipient for n in self._pending(newcomer).filter(read_at__isnull=True)})
            self.assertEqual(['moderation@test.local'], mail.outbox[0].to)
            self.assertIn('nouvelle.collegue@univ.test', mail.outbox[0].body)
            # Une seconde tentative ne relance personne, mais elle se lit au journal.
            post_login('directory-password')
            self.assertEqual(2, self._pending(newcomer).count())
            self.assertEqual(1, len(mail.outbox))
            self.assertEqual(2, AccessLog.objects.filter(username='nouvelle.collegue',
                                                         event='login_denied', reason='inactive').count())
            # L'administrateur active depuis la page Utilisateurs : bienvenue, puis la personne entre.
            self.client.force_login(self.admin)
            done = self.client.post(reverse('accounts:user-toggle-active', args=[newcomer.pk]))
            self.assertTrue(done.json()['is_active'])
            self.assertEqual(['nouvelle.collegue@univ.test'], mail.outbox[1].to)
            self.client.logout()
            entered = post_login('directory-password')
            self.assertEqual(302, entered.status_code)
            self.assertTrue(User.objects.get(pk=newcomer.pk).is_active)

    def test_the_button_of_a_row_opens_an_account_by_the_common_gesture_and_spares_the_same(self):
        """One gesture, one function (Fabien, 2026-12-04: « éviter d'avoir trop de chemins pour les
        mêmes gestes ») — the row rewrote it, and would have opened a visitor's service account."""
        from wama.accounts.permissions import VISITOR_ACCOUNT_PREFIX
        self.client.force_login(self.admin)
        waiting = self._first_login()
        visitor = User.objects.create_user(f'{VISITOR_ACCOUNT_PREFIX}abc', is_active=False)

        def press(user):
            return self.client.post(reverse('accounts:user-toggle-active', args=[user.pk])).json()

        with mock.patch.object(moderation, 'activate_accounts',
                               side_effect=moderation.activate_accounts) as gesture:
            self.assertTrue(press(waiting)['is_active'])
            self.assertFalse(press(visitor)['success'])
        self.assertEqual([waiting], [u for call in gesture.call_args_list for u in call.args[0]])
        self.assertFalse(User.objects.get(pk=visitor.pk).is_active)
        self.assertFalse(press(waiting)['is_active'])              # the same button closes it

    def test_an_account_created_before_the_fix_is_asked_for_at_its_next_attempt(self):
        """Les comptes qui attendaient sans que personne le sache (13 et 15/10) : leur prochaine
        tentative repose la demande, qu'aucune notification n'attendait."""
        waiting = User.objects.create_user('waiting.since', password='x', is_active=False)
        self.assertFalse(self._pending(waiting).exists())
        moderation.pending_login(waiting)
        self.assertEqual(2, self._pending(waiting).count())
