"""
Page « Mes souvenirs » + accesseur `store.list_memories` (13ᵉ registre, 2026-09-09).

Ce que ces tests protègent, et pourquoi chacun existe :

1. **La liste ACTIVE ne doit jamais diverger du rappel.** Elle réutilise `_visible_memory` ;
   si quelqu'un la remplace un jour par une requête « équivalente », la page montrera des
   souvenirs que l'assistant ne verra pas — on déboguerait alors une différence entre deux
   vérités au lieu d'une seule.
2. **La file de revue n'est PAS scopée** (délibéré : les souvenirs importés portent
   `user=NULL` + `private`, qu'aucune branche de `scoped_visible_q` ne matche). Sa seule garde
   est la garde ADMINISTRATEUR de la vue (`is_admin_tier`, le niveau du profil — elle lisait
   le drapeau `is_staff` jusqu'au 2026-10-21). Une garde qui tient à une ligne de vue se teste, sinon elle
   disparaîtra au premier remaniement sans que rien ne plante.
3. **Un non approuvé ne doit JAMAIS entrer dans la liste active** — c'est la gouvernance
   `WAMA_MEMORY §6`, et son coût est mesuré (4 affirmations fausses sur 6 audits).
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from wama.accounts.permissions import set_account_tier

from ..memory.store import list_memories
from ..models import MemoryItem


def _souvenir(**kw):
    """Écrit en direct : `remember()` embarquerait un vecteur, donc le GPU, dans un test."""
    base = dict(kind=MemoryItem.KIND_SEMANTIC, provenance='test', content='contenu',
                subject='sujet', visibility=MemoryItem.VIS_PRIVATE)
    base.update(kw)
    return MemoryItem.objects.create(**base)


class ListSouvenirsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        U = get_user_model()
        cls.moi = U.objects.create_user('moi', password='x')
        cls.autre = U.objects.create_user('autre', password='x')
        cls.admin = U.objects.create_user('chef_liste', password='x')
        set_account_tier(cls.admin, 'admin')

    def test_la_liste_active_ne_rend_que_les_approuves(self):
        _souvenir(user=self.moi, content='approuvé', approved_at=timezone.now())
        _souvenir(user=self.moi, content='brouillon')
        contenus = [s['content'] for s in list_memories(self.moi)]
        self.assertIn('approuvé', contenus)
        self.assertNotIn('brouillon', contenus,
                         "un souvenir non approuvé est invisible au rappel : la page ne doit "
                         "pas le montrer comme actif")

    def test_la_liste_active_ne_montre_pas_le_souvenir_dun_autre(self):
        _souvenir(user=self.autre, content='chez autre', approved_at=timezone.now())
        self.assertEqual([], [s['content'] for s in list_memories(self.moi)])

    def test_la_file_de_revue_voit_les_souvenirs_SANS_PROPRIETAIRE(self):
        """Le cas qui a motivé la page : 25 souvenirs importés portaient `user=NULL`.

        Scopés, ils seraient invisibles à tout le monde — la file de revue serait vide alors
        que la gouvernance attend une validation humaine. C'est la file d'un ADMINISTRATEUR.
        """
        _souvenir(user=None, provenance='dev-ai', content='importé sans propriétaire')
        contenus = [s['content'] for s in list_memories(self.admin, en_attente=True)]
        self.assertIn('importé sans propriétaire', contenus)

    def test_an_account_reviews_only_its_own_private_memories(self):
        """La règle `review_queue` (2026-11-28) : hors administrateur, la file est ce que le
        compte a fait noter — ni le souvenir d'un autre, ni un souvenir sans propriétaire, ni
        le sien s'il est déjà partagé (le partage se valide par un administrateur)."""
        _souvenir(user=self.moi, content='le mien, privé')
        _souvenir(user=self.moi, content='le mien, public', visibility=MemoryItem.VIS_PUBLIC)
        _souvenir(user=self.autre, content='celui de autre')
        _souvenir(user=None, provenance='dev-ai', content='sans propriétaire')
        self.assertEqual(['le mien, privé'],
                         [s['content'] for s in list_memories(self.moi, en_attente=True)])
        self.assertEqual(4, len(list_memories(self.admin, en_attente=True)))

    def test_un_souvenir_remplace_sort_des_deux_listes(self):
        remplacant = _souvenir(user=self.moi, content='neuf', approved_at=timezone.now())
        _souvenir(user=self.moi, content='vieux', superseded_by=remplacant)
        self.assertNotIn('vieux', [s['content'] for s in list_memories(self.moi)])
        self.assertNotIn('vieux', [s['content'] for s in list_memories(self.moi, en_attente=True)])


class PageSouvenirsTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        U = get_user_model()
        cls.simple = U.objects.create_user('simple', password='x')
        cls.staff = U.objects.create_user('chef', password='x')
        set_account_tier(cls.staff, 'admin')
        _souvenir(user=None, provenance='dev-ai', content='EN-ATTENTE-SECRET')

    def test_la_page_exige_une_connexion(self):
        r = self.client.get(reverse('common:memories'))
        self.assertEqual(302, r.status_code)

    def test_un_simple_connecte_ne_voit_PAS_la_file_de_revue(self):
        """La file n'est pas scopée : sans cette garde, elle exposerait les souvenirs de tous."""
        self.client.force_login(self.simple)
        corps = self.client.get(reverse('common:memories')).content.decode()
        self.assertNotIn('EN-ATTENTE-SECRET', corps)
        self.assertNotIn('File de revue', corps)

    def test_le_staff_voit_la_file_de_revue(self):
        self.client.force_login(self.staff)
        corps = self.client.get(reverse('common:memories')).content.decode()
        self.assertIn('EN-ATTENTE-SECRET', corps)
        self.assertIn('File de revue', corps)

    def test_an_account_is_shown_its_own_proposed_memory_to_validate(self):
        """Sa file à lui : son souvenir, le bouton, pas de choix de portée — et rien d'autrui."""
        _souvenir(user=self.simple, provenance=MemoryItem.PROV_ASSISTANT, content='NOTE-POUR-MOI')
        self.client.force_login(self.simple)
        corps = self.client.get(reverse('common:memories')).content.decode()
        self.assertIn('NOTE-POUR-MOI', corps)
        self.assertIn('data-souv-valider', corps)
        self.assertNotIn('data-souv-portee>', corps)      # le select ; le script, lui, le nomme
        self.assertNotIn('EN-ATTENTE-SECRET', corps)
        self.assertNotIn('File de revue', corps)


class RegistresMemoireTest(TestCase):
    def test_souvenirs_et_prompts_sont_declares_avec_leur_page(self):
        """Un registre sans `url_name` est le défaut que `skills` a porté jusqu'au 27/08 :
        un catalogue que personne ne peut ouvrir."""
        from ..registries import overview
        par_cle = {r['key']: r for r in overview()}
        for cle, url in (('memories', 'common:memories'),
                         ('prompts', 'common:skills_catalog')):
            with self.subTest(registre=cle):
                self.assertIn(cle, par_cle, f"registre `{cle}` absent de la carte")
                self.assertEqual(url, par_cle[cle]['url_name'])

    def test_le_compteur_de_prompts_compte_les_CHAMPS_pas_les_apps(self):
        """⚠ Le total des champs ÉGALE le nombre d'apps aujourd'hui (6 et 6) — par coïncidence.

        Mesuré le 2026-09-09 : `imager` déclare DEUX champs (`prompt`, `negative_prompt`) et
        `synthesizer` ZÉRO — liste vide DÉLIBÉRÉE (décision §16.6 : un texte TTS ne se traduit
        jamais, on prononce ce que l'utilisateur a écrit). Les deux écarts se compensent.
        Comparer les deux nombres ne prouverait donc RIEN ; on vérifie la FORME du comptage.
        """
        from ..registries import overview
        from ..utils.app_metadata import PROMPT_TARGETS

        attendu = sum(len(t) for t in PROMPT_TARGETS.values())
        total = {r['key']: r for r in overview()}['prompts']['total']
        self.assertEqual(attendu, total)

        multi = [a for a, t in PROMPT_TARGETS.items() if len(t) > 1]
        vides = [a for a, t in PROMPT_TARGETS.items() if not t]
        self.assertTrue(multi, "aucune app multi-champs : un comptage par app passerait le test")
        self.assertTrue(vides, "aucune app à liste vide — l'« explicitement rien » a disparu, "
                               "ce qui change le sens du compteur")


class ApprobationTest(TestCase):
    """Le geste de VALIDATION — `store.approve()` + son endpoint.

    Il n'existait NULLE PART avant le 2026-09-09 : ni dans `store.py`, ni en admin, ni en vue.
    `WAMA_MEMORY §6` exigeait pourtant une validation humaine depuis le premier jour, et la
    file se remplissait sans que personne puisse la vider autrement qu'au `manage.py shell`.
    Ces tests gardent les deux refus qui font tout le sens du geste.
    """

    @classmethod
    def setUpTestData(cls):
        U = get_user_model()
        cls.simple = U.objects.create_user('simple_appro', password='x')
        cls.staff = U.objects.create_user('chef_appro', password='x')
        set_account_tier(cls.staff, 'admin')

    def test_approve_refuse_sans_approbateur(self):
        """« Approuvé par personne » est le trou par lequel une sortie LLM entrerait en fait."""
        from ..memory.store import approve
        item = _souvenir(user=None, provenance='dev-ai')
        self.assertIsNone(approve(item, par=None))
        item.refresh_from_db()
        self.assertIsNone(item.approved_at)

    def test_approuver_SANS_portee_laisse_un_souvenir_sans_proprietaire_invisible(self):
        """Le cœur du problème : c'est pourquoi la portée est dans la MÊME signature.

        `scoped_visible_q` ne matche ni `user=NULL` ni `private` — approuver seul rend donc un
        succès qui ne change rien, et le relecteur croit avoir agi.
        """
        from ..memory.store import approve, list_memories
        item = _souvenir(user=None, provenance='dev-ai', content='ORPHELIN')
        self.assertIsNotNone(approve(item, par=self.staff))
        self.assertNotIn('ORPHELIN', [s['content'] for s in list_memories(self.staff)])

    def test_approuver_AVEC_portee_publique_le_rend_rappelable(self):
        from ..memory.store import approve, list_memories
        from ..models import ScopedVisibility
        item = _souvenir(user=None, provenance='dev-ai', content='PUBLIE')
        self.assertIsNotNone(approve(item, par=self.staff,
                                     visibility=ScopedVisibility.VIS_PUBLIC))
        self.assertIn('PUBLIE', [s['content'] for s in list_memories(self.simple)],
                      "approuvé ET publié, il doit entrer dans ce que `recall()` peut rendre")

    def test_une_visibilite_unite_sans_unite_est_REFUSEE(self):
        """Sinon on écrirait `unit` sans `scope_org_unit` : invisible comme avant, mais en
        ayant l'air traité. Un succès qui ne change rien est pire qu'un refus."""
        from ..memory.store import approve
        from ..models import ScopedVisibility
        item = _souvenir(user=None, provenance='dev-ai')
        self.assertIsNone(approve(item, par=self.staff,
                                  visibility=ScopedVisibility.VIS_UNIT, scope_org_unit=None))
        item.refresh_from_db()
        self.assertIsNone(item.approved_at, "un refus ne doit RIEN écrire")

    def test_endpoint_refuse_un_simple_connecte(self):
        """Un souvenir qui n'est pas dans SA file est introuvable pour lui (404 depuis le
        2026-11-28 ; 403 quand l'adresse était réservée aux administrateurs)."""
        item = _souvenir(user=None, provenance='dev-ai')
        self.client.force_login(self.simple)
        r = self.client.post(reverse('common:memories_approve'),
                             {'id': item.pk, 'visibility': 'public'})
        self.assertEqual(404, r.status_code)
        item.refresh_from_db()
        self.assertIsNone(item.approved_at)

    def test_the_owner_validates_its_private_memory_and_it_stays_private(self):
        """E1 (`WAMA_HARNESS §9`) : le compte valide ce que l'assistant a noté pour lui, et le
        souvenir entre dans ce que le rappel peut rendre — à lui seul."""
        from ..memory.store import list_memories
        item = _souvenir(user=self.simple, provenance=MemoryItem.PROV_ASSISTANT, content='A-MOI')
        self.client.force_login(self.simple)
        r = self.client.post(reverse('common:memories_approve'), {'id': item.pk})
        self.assertEqual(200, r.status_code)
        item.refresh_from_db()
        self.assertEqual((self.simple, MemoryItem.VIS_PRIVATE), (item.approved_by, item.visibility))
        self.assertIn('A-MOI', [s['content'] for s in list_memories(self.simple)])
        self.assertNotIn('A-MOI', [s['content'] for s in list_memories(self.staff)])

    def test_the_owner_cannot_share_while_validating(self):
        """Partager reste une validation d'administrateur : rien n'est écrit, et c'est dit."""
        item = _souvenir(user=self.simple, provenance=MemoryItem.PROV_ASSISTANT)
        self.client.force_login(self.simple)
        r = self.client.post(reverse('common:memories_approve'),
                             {'id': item.pk, 'visibility': 'public'})
        self.assertEqual(403, r.status_code)
        item.refresh_from_db()
        self.assertEqual((None, MemoryItem.VIS_PRIVATE), (item.approved_at, item.visibility))

    def test_nobody_but_an_administrator_validates_the_memory_of_another_account(self):
        from ..memory.store import approve
        U = get_user_model()
        other = U.objects.create_user('voisin_appro', password='x')
        item = _souvenir(user=other, provenance=MemoryItem.PROV_ASSISTANT)
        self.assertIsNone(approve(item, par=self.simple), 'la brique porte la règle, pas la vue')
        self.client.force_login(self.simple)
        r = self.client.post(reverse('common:memories_approve'), {'id': item.pk})
        self.assertEqual(404, r.status_code)
        item.refresh_from_db()
        self.assertIsNone(item.approved_at)
        self.assertIsNotNone(approve(item, par=self.staff))

    def test_endpoint_valide_pour_le_staff_et_pose_l_approbateur(self):
        item = _souvenir(user=None, provenance='dev-ai')
        self.client.force_login(self.staff)
        r = self.client.post(reverse('common:memories_approve'),
                             {'id': item.pk, 'visibility': 'public'})
        self.assertEqual(200, r.status_code)
        item.refresh_from_db()
        self.assertIsNotNone(item.approved_at)
        self.assertEqual(self.staff, item.approved_by)

    def test_un_souvenir_deja_approuve_n_est_pas_re_approuvable(self):
        item = _souvenir(user=None, provenance='dev-ai', approved_at=timezone.now())
        self.client.force_login(self.staff)
        r = self.client.post(reverse('common:memories_approve'),
                             {'id': item.pk, 'visibility': 'public'})
        self.assertEqual(404, r.status_code)
