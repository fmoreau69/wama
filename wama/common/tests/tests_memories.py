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
import json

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
        """La règle `review_queue` (2026-11-28) : la file est ce que le compte a fait noter — ni
        le souvenir d'un autre, ni un souvenir sans propriétaire, ni le sien s'il est déjà
        partagé (le partage se valide par un administrateur). Celle d'un administrateur porte
        ce qui est partagé ou porté au commun, JAMAIS le souvenir privé d'un autre compte
        (décision de Fabien du 2026-12-01)."""
        _souvenir(user=self.moi, content='le mien, privé')
        _souvenir(user=self.moi, content='le mien, public', visibility=MemoryItem.VIS_PUBLIC)
        _souvenir(user=self.autre, content='celui de autre')
        _souvenir(user=None, provenance='dev-ai', content='sans propriétaire')
        _souvenir(user=self.admin, content="celui de l'administrateur")
        self.assertEqual(['le mien, privé'],
                         [s['content'] for s in list_memories(self.moi, en_attente=True)])
        self.assertEqual({'le mien, public', 'sans propriétaire', "celui de l'administrateur"},
                         {s['content'] for s in list_memories(self.admin, en_attente=True)})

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
        # Un souvenir s'écoute (2026-12-06) : la voix commune pose le bouton sur son texte.
        self.assertIn('<div class="wama-cat-desc" data-wama-listen="text">NOTE-POUR-MOI</div>', corps)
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

    def test_nobody_validates_the_private_memory_of_another_account_not_even_an_administrator(self):
        """Le propriétaire seul valide son souvenir privé — un administrateur ne le voit plus
        dans sa file ni ne le valide (décision de Fabien du 2026-12-01 : « l'admin ne devrait
        voir qu'un souvenir partagé ou porté au commun »), ni par la brique, ni par l'adresse,
        ni par le rejet."""
        from ..memory.store import approve
        U = get_user_model()
        other = U.objects.create_user('voisin_appro', password='x')
        item = _souvenir(user=other, provenance=MemoryItem.PROV_ASSISTANT, content='PRIVE-AUTRUI')
        for account in (self.simple, self.staff):
            with self.subTest(account=account.username):
                self.assertIsNone(approve(item, par=account),
                                  'la brique porte la règle, pas la vue')
                self.client.force_login(account)
                self.assertEqual(404, self.client.post(reverse('common:memories_approve'),
                                                       {'id': item.pk}).status_code)
                self.assertEqual(404, self.client.post(reverse('common:memories_reject'),
                                                       {'id': item.pk}).status_code)
                self.assertNotIn('PRIVE-AUTRUI',
                                 self.client.get(reverse('common:memories')).content.decode())
        item.refresh_from_db()
        self.assertEqual((None, None), (item.approved_at, item.valid_to))
        self.assertIsNotNone(approve(item, par=other))

    def test_endpoint_valide_pour_le_staff_et_pose_l_approbateur(self):
        item = _souvenir(user=None, provenance='dev-ai')
        self.client.force_login(self.staff)
        r = self.client.post(reverse('common:memories_approve'),
                             {'id': item.pk, 'visibility': 'public'})
        self.assertEqual(200, r.status_code)
        item.refresh_from_db()
        self.assertIsNotNone(item.approved_at)
        self.assertEqual(self.staff, item.approved_by)

    def test_the_scope_an_administrator_sets_goes_through_the_common_sharing(self):
        """2026-12-02 (Fabien : « on passe par le partage commun ») : la portée garde sa DATE (une
        ligne `ObjectGrant` accordée par l'administrateur), sa cible est nettoyée au changement, et
        le souvenir porté au commun reste sans propriétaire."""
        from ..memory.store import approve
        from ..models import ObjectGrant, OrgUnit, ScopedVisibility
        from ..services.sharing import scope_since
        unit = OrgUnit.objects.create(code='MEM-U', name='Unité témoin')
        item = _souvenir(user=None, provenance='dev-ai')
        self.assertIsNotNone(approve(item, par=self.staff, visibility=ScopedVisibility.VIS_UNIT,
                                     scope_org_unit=unit))
        item.refresh_from_db()
        self.assertEqual((ScopedVisibility.VIS_UNIT, unit.pk, None),
                         (item.visibility, item.scope_org_unit_id, item.user_id))
        line = ObjectGrant.in_force().get(object_type='common.MemoryItem', object_id=item.pk)
        self.assertEqual((self.staff, None, unit.pk),
                         (line.granted_by, line.beneficiary, line.scope_org_unit_id))
        self.assertIsNotNone(scope_since(item))
        # L'unité n'a pas à couvrir l'administrateur : il arbitre pour la plateforme. Contre-épreuve
        # sur l'autre chemin — le propriétaire d'un élément ne partage qu'à une unité qui le couvre.
        from ..services.sharing import RefusDePartage, moderate_scope
        with self.assertRaises(RefusDePartage):
            moderate_scope(self.simple, item, ScopedVisibility.VIS_PUBLIC)
        # Changer de portée EFFACE la cible précédente (une unité restée posée reviendrait le
        # jour où le souvenir repasserait « unité »).
        moderate_scope(self.staff, item, ScopedVisibility.VIS_PUBLIC)
        item.refresh_from_db()
        self.assertEqual((ScopedVisibility.VIS_PUBLIC, None),
                         (item.visibility, item.scope_org_unit_id))

    def test_un_souvenir_deja_approuve_n_est_pas_re_approuvable(self):
        item = _souvenir(user=None, provenance='dev-ai', approved_at=timezone.now())
        self.client.force_login(self.staff)
        r = self.client.post(reverse('common:memories_approve'),
                             {'id': item.pk, 'visibility': 'public'})
        self.assertEqual(404, r.status_code)


class ThreadProposalsTest(TestCase):
    """E2 (`WAMA_HARNESS §9`, décision de Fabien du 2026-12-01) : à la fin d'un échange, le modèle
    du compte PROPOSE au plus trois souvenirs, qui attendent dans la file du propriétaire — rien
    dans le fil, rien d'actif avant sa validation, rien pour un compte de test ou un réglage coupé.
    Le modèle est remplacé par un faux qui dit ce qu'on lui a montré."""

    @classmethod
    def setUpTestData(cls):
        from ..models import Conversation, ConversationTurn
        User = get_user_model()
        cls.owner = User.objects.create_user('proposals_owner', password='x')
        cls.conversation = Conversation.objects.create(user=cls.owner, surface='web',
                                                       thread_key='e2')
        now = timezone.now()
        for minutes, role, content in ((120, 'user', "Ancienne séance : j'aime le jazz."),
                                       (20, 'user', "Je dirige l'équipe vision du labo."),
                                       (19, 'assistant', "Noté, l'équipe vision.")):
            turn = ConversationTurn.objects.create(conversation=cls.conversation, role=role,
                                                   content=content)
            ConversationTurn.objects.filter(pk=turn.pk).update(
                created_at=now - timezone.timedelta(minutes=minutes))

    def _chat(self, answer):
        seen = []

        def chat(user, messages):
            seen.append(messages)
            return answer, None
        return chat, seen

    def _forget_the_passes(self):
        from django.core.cache import cache

        from ..memory.thread_proposals import READ_THROUGH
        cache.delete(READ_THROUGH)
        self.addCleanup(cache.delete, READ_THROUGH)

    def _propose(self, answer):
        from ..memory.thread_proposals import propose
        chat, seen = self._chat(answer)
        return propose(self.conversation, chat=chat), seen

    def test_a_proposal_waits_unapproved_in_the_owner_queue(self):
        from ..memory.store import review_queue
        from ..models import ScopedVisibility
        written, _ = self._propose('[{"content": "Fabienne dirige l\'équipe vision du labo.", '
                                   '"kind": "semantic", "subject": "équipe"}]')
        (item,) = written
        self.assertIsNone(item.approved_at)
        self.assertEqual((MemoryItem.PROV_ASSISTANT, ScopedVisibility.VIS_PRIVATE, 'conversation',
                          self.conversation.pk),
                         (item.provenance, item.visibility, item.source_object_type,
                          item.source_object_id))
        self.assertIn(item.pk, set(review_queue(self.owner).values_list('pk', flat=True)))

    def test_at_most_three_readable_proposals_pass(self):
        answer = json.dumps([{'content': f'Fait {i}.', 'kind': 'semantic'} for i in range(5)]
                            + [{'content': '', 'kind': 'semantic'},
                               {'content': 'Genre inventé.', 'kind': 'context'}])
        written, _ = self._propose('Voici : ' + answer)
        self.assertEqual(['Fait 0.', 'Fait 1.', 'Fait 2.'], [m.content for m in written])

    def test_an_answer_without_a_list_writes_nothing(self):
        for answer in ('Rien à retenir.', '[]', '[{"content": "x"'):
            with self.subTest(answer=answer):
                self.assertEqual([], self._propose(answer)[0])
        # Illisible n'est pas « rien à proposer » : le journal les distingue.
        with self.assertLogs('wama.common.memory.thread_proposals', 'WARNING'):
            self._propose('Rien à retenir.')
        with self.assertNoLogs('wama.common.memory.thread_proposals', 'WARNING'):
            self._propose('[]')

    def test_only_the_current_session_is_read_and_known_memories_are_shown(self):
        MemoryItem.objects.create(content='Préfère les exports PDF.', content_hash='k1',
                                  kind='semantic', provenance='assistant', user=self.owner)
        _, (messages,) = self._propose('[]')
        sent = messages[-1]['content']
        self.assertIn("Je dirige l'équipe vision du labo.", sent)
        self.assertNotIn('jazz', sent)
        self.assertIn('Préfère les exports PDF.', sent)

    def test_the_account_setting_and_a_test_account_turn_it_off(self):
        from ..memory.thread_proposals import SETTING, propose
        from ..models import Conversation
        from ..utils.user_settings import save_user_app_settings
        chat, seen = self._chat('[{"content": "x.", "kind": "semantic"}]')
        # Les réglages d'un compte vivent AUSSI dans le cache, que le retour arrière d'un test ne
        # défait pas : le réglage coupé gagnait le test suivant (vu au premier passage).
        save_user_app_settings(self.owner, 'assistant', {SETTING: False})
        try:
            self.assertEqual([], propose(self.conversation, chat=chat))
        finally:
            save_user_app_settings(self.owner, 'assistant', {SETTING: True})
        tester = get_user_model().objects.create_user('wama_proposals_probe', password='x')
        other = Conversation.objects.create(user=tester, surface='web', thread_key='e2t')
        self.assertEqual([], propose(other, chat=chat))
        self.assertEqual([], seen)

    def test_each_finished_session_is_due_once_even_when_the_thread_went_on(self):
        """Une séance est due 30 min après son dernier tour — même si le fil a repris entre-temps :
        jugée au dernier tour du FIL, une séance reprise 45 min plus tard ne l'était jamais (20
        silences réels sur 105, 2026-12-03). Sans repère de passe : la dernière période."""
        from ..memory.thread_proposals import IDLE, due_sessions, session_turns
        from ..models import ConversationTurn
        end = self.conversation.turns.latest('created_at').created_at
        self._forget_the_passes()

        def due(minutes):
            return [(c.pk, until) for c, until in due_sessions(end + timezone.timedelta(minutes=minutes))]
        self.assertEqual([[], [(self.conversation.pk, end)], []], [due(m) for m in (10, 45, 75)])
        resumed = ConversationTurn.objects.create(conversation=self.conversation, role='user',
                                                  content='Je reprends.')
        for gap, expected in ((20, []), (40, [(self.conversation.pk, end)])):
            ConversationTurn.objects.filter(pk=resumed.pk).update(
                created_at=end + timezone.timedelta(minutes=gap))
            with self.subTest(resumed_after=gap):
                self.assertEqual(expected, due(45))
        self.assertNotIn('Je reprends.', [t.content for t in session_turns(self.conversation, end)])
        self.assertEqual(timezone.timedelta(minutes=30), IDLE)

    def test_the_end_of_a_long_session_is_what_the_model_reads_and_a_failure_is_logged(self):
        from types import SimpleNamespace

        from ..memory import thread_proposals as tp
        turns = [SimpleNamespace(role='user', content=f'tour{n:02d} ' + 'x' * tp.TURN_CHARS)
                 for n in range(tp.MAX_TURNS)]
        read = tp._messages(turns, [])[-1]['content']
        self.assertIn(f'tour{tp.MAX_TURNS - 1:02d}', read)
        self.assertNotIn('tour00', read)
        self.assertLess(read.index(f'tour{tp.MAX_TURNS - 2:02d}'),
                        read.index(f'tour{tp.MAX_TURNS - 1:02d}'))
        with self.assertLogs('wama.common.memory.thread_proposals', 'WARNING') as logs:
            tp.propose(self.conversation, chat=lambda user, messages: (None, 'réponse vide'))
        self.assertIn('réponse vide', logs.output[0])

    def test_the_pass_runs_every_idle_period_on_the_gpu_queue(self):
        from django.conf import settings

        from ..memory.thread_proposals import IDLE
        beat = next(e for e in settings.CELERY_BEAT_SCHEDULE.values()
                    if e['task'] == 'common.propose_thread_memories')
        self.assertEqual(IDLE.total_seconds(), float(beat['schedule']))
        self.assertEqual('gpu', settings.CELERY_TASK_ROUTES['common.propose_thread_memories']['queue'])

    def test_a_rejected_proposal_leaves_the_queue_and_is_never_proposed_again(self):
        from ..memory.store import review_queue
        (item,) = self._propose('[{"content": "Aime les réunions du lundi.", '
                                '"kind": "semantic"}]')[0]
        intruder = get_user_model().objects.create_user('proposals_intruder', password='x')
        self.client.force_login(intruder)
        self.assertEqual(404, self.client.post(reverse('common:memories_reject'),
                                               {'id': item.pk}).status_code)
        self.client.force_login(self.owner)
        self.assertEqual(200, self.client.post(reverse('common:memories_reject'),
                                               {'id': item.pk}).status_code)
        item.refresh_from_db()
        self.assertIsNotNone(item.valid_to)
        self.assertNotIn(item.pk, set(review_queue(self.owner).values_list('pk', flat=True)))
        _, (messages,) = self._propose('[]')
        self.assertIn('Aime les réunions du lundi.', messages[-1]['content'].split('CONVERSATION:')[0])

    def test_the_pass_skips_unwilling_accounts_before_its_cap_and_never_runs_twice(self):
        from unittest import mock

        from django.core.cache import cache

        from .. import tasks
        from ..models import Conversation, ConversationTurn
        User = get_user_model()
        now = timezone.now()
        self._forget_the_passes()
        for i in range(tasks.THREAD_PROPOSALS_PER_PASS + 2):
            tester = User.objects.create_user(f'wama_proposals_pass_{i}', password='x')
            ConversationTurn.objects.create(
                conversation=Conversation.objects.create(user=tester, surface='web',
                                                         thread_key=f'p{i}'),
                role='user', content='bonjour')
        ConversationTurn.objects.update(created_at=now - timezone.timedelta(minutes=45))
        calls = []
        with mock.patch('wama.common.memory.thread_proposals._chat',
                        lambda user, messages: calls.append(user.pk) or ('[]', None)):
            self.assertEqual({'read': 1, 'proposed': 0}, tasks.propose_thread_memories_task())
            self.assertEqual([self.owner.pk], calls)
            cache.add(tasks.THREAD_PROPOSALS_LOCK, 1, timeout=60)
            try:
                self.assertEqual({'skipped': 'en cours'}, tasks.propose_thread_memories_task())
            finally:
                cache.delete(tasks.THREAD_PROPOSALS_LOCK)

    def test_a_late_pass_or_a_full_one_loses_no_session_and_reads_none_twice(self):
        """La fenêtre d'horloge perdait les séances d'une passe expirée derrière un traitement, et
        celles au-delà du plafond (relecture du 2026-12-04)."""
        from unittest import mock

        from .. import tasks
        from ..memory.thread_proposals import mark_read_through
        from ..models import Conversation, ConversationTurn
        self._forget_the_passes()
        now = timezone.now()
        ConversationTurn.objects.all().delete()
        threads = []
        for i in range(tasks.THREAD_PROPOSALS_PER_PASS + 2):
            thread = Conversation.objects.create(user=self.owner, surface='web', thread_key=f'late{i}')
            turn = ConversationTurn.objects.create(conversation=thread, role='user', content='bonjour')
            ConversationTurn.objects.filter(pk=turn.pk).update(
                created_at=now - timezone.timedelta(hours=4, minutes=-i))
            threads.append(thread.pk)
        mark_read_through(now - timezone.timedelta(hours=5))        # aucune passe depuis cinq heures
        read = []
        with mock.patch('wama.common.memory.thread_proposals.propose',
                        lambda conversation, until=None: read.append(conversation.pk) or []):
            passes = [tasks.propose_thread_memories_task()['read'] for _ in range(3)]
        self.assertEqual([tasks.THREAD_PROPOSALS_PER_PASS, 2, 0], passes)
        self.assertEqual(threads, read)

    def test_a_late_pass_expires_instead_of_piling_up(self):
        from django.conf import settings
        beat = next(e for e in settings.CELERY_BEAT_SCHEDULE.values()
                    if e['task'] == 'common.propose_thread_memories')
        self.assertLess(beat['options']['expires'], float(beat['schedule']))


class ReviewQueueAnnouncedTest(TestCase):
    """2026-12-02 (Fabien) : la file de revue ne prévenait personne. Un souvenir qui attend prévient
    ceux qui peuvent le valider (`store.review_queue`), par UNE notification qui dit le compte de
    leur file et se met à jour tant qu'elle n'est pas lue."""

    @classmethod
    def setUpTestData(cls):
        U = get_user_model()
        cls.owner = U.objects.create_user('annonce_owner', password='x')
        cls.other = U.objects.create_user('annonce_other', password='x')
        cls.admin = U.objects.create_user('annonce_admin', password='x')
        set_account_tier(cls.admin, 'admin')

    def _note(self, content, **kw):
        from ..memory.store import remember
        return remember(content, kind=MemoryItem.KIND_SEMANTIC,
                        provenance=MemoryItem.PROV_ASSISTANT, embed=False, **kw)

    def _waiting(self, user):
        from ..memory.store import REVIEW_NOTIFICATION
        from ..models import Notification
        return list(Notification.objects.filter(recipient=user, kind=REVIEW_NOTIFICATION)
                    .values_list('title', 'read_at'))

    def test_a_private_memory_tells_its_owner_once_with_the_count_of_the_queue(self):
        self._note('un', user=self.owner)
        self._note('deux', user=self.owner)
        self._note('trois', user=self.owner)
        self.assertEqual([('3 souvenirs à valider', None)], self._waiting(self.owner))
        # Personne d'autre : ni un autre compte, ni un administrateur (le privé d'autrui).
        self.assertEqual(([], []), (self._waiting(self.other), self._waiting(self.admin)))

    def test_a_read_notification_is_followed_by_a_new_one(self):
        from ..models import Notification
        self._note('un', user=self.owner)
        Notification.objects.filter(recipient=self.owner).update(read_at=timezone.now())
        self._note('deux', user=self.owner)
        self.assertEqual({'1 souvenir à valider', '2 souvenirs à valider'},
                         {title for title, _read in self._waiting(self.owner)})

    def test_a_memory_carried_to_the_common_tells_the_administrators(self):
        self._note('commun', user=None)
        self.assertEqual([('1 souvenir à valider', None)], self._waiting(self.admin))
        self.assertEqual([], self._waiting(self.owner))

    def test_the_notice_follows_the_queue_down_and_closes_with_it(self):
        """Validé ou rejeté, un souvenir quitte la file : la notification qui attend dit le compte
        restant, puis passe LUE quand il ne reste rien — jamais « 3 à valider » sur une file vide."""
        from ..memory.store import approve, forget
        first = self._note('un', user=self.owner)
        second = self._note('deux', user=self.owner)
        self.assertIsNotNone(approve(first, par=self.owner))
        self.assertEqual([('1 souvenir à valider', None)], self._waiting(self.owner))
        forget(second, reason='rejeté')
        (title, read_at), = self._waiting(self.owner)
        self.assertIsNotNone(read_at)
        # Rien de neuf n'est créé par une file qui se vide.
        self.assertEqual(1, len(self._waiting(self.owner)))

    def test_an_approved_memory_tells_nobody(self):
        """Contre-épreuve : une projection s'approuve seule, elle n'attend personne."""
        from ..memory.store import remember
        remember('fait', kind=MemoryItem.KIND_SEMANTIC, provenance=MemoryItem.PROV_PROJECTION,
                 user=self.owner, approved=True, embed=False)
        self.assertEqual([], self._waiting(self.owner))

