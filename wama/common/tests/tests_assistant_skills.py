"""
Skills de RÔLE de l'assistant — tests (ROADMAP §19.7).

Ce qu'ils protègent, et qui n'est évident qu'une fois cassé :
  • le domaine choisi atteint RÉELLEMENT le prompt système (une injection silencieusement
    perdue ne se voit pas : l'assistant répond, juste sans sa posture) ;
  • le contexte de laboratoire n'est cherché QUE pour les domaines qui le déclarent — sinon
    chaque « où en est ma transcription ? » paie une recherche vectorielle ;
  • et il n'est JAMAIS injecté à vide, car un contexte hors-sujet dégrade plus qu'il n'aide.

Lancer : `python manage.py test wama.common.tests.tests_assistant_skills` (venv WSL).
Aucun LLM, aucune charge GPU : l'appel au modèle est remplacé par un double.
"""

from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase

from wama.common.services import assistant_engine
from wama.common.utils import assistant_skills as sk


class RegistreDomainesTests(TestCase):

    def test_domaines_declares_ont_tous_leur_fichier(self):
        """Un domaine sans fichier de skill est un domaine muet — la table mentirait."""
        from wama.common.utils.prompt_skills import load_skill
        for d in sk.DOMAINES:
            with self.subTest(domaine=d.key):
                self.assertTrue(load_skill(d.skill), f"skill absent : {d.skill}.md")

    def test_domaine_inconnu_retombe_sur_le_defaut(self):
        self.assertEqual(sk.resolve_domain('inexistant').key, sk.DEFAULT_DOMAIN)
        self.assertEqual(sk.resolve_domain(None).key, sk.DEFAULT_DOMAIN)
        self.assertEqual(sk.resolve_domain('  SCIENCE  ').key, 'science')   # tolérant

    def test_the_announcement_tells_the_model_how_a_user_imposes_a_competence(self):
        """Sans cette ligne, « quelles compétences puis-je imposer ? » n'avait pas de réponse."""
        from wama.common.services.assistant_commands import competence_usage
        announcement = sk.competences_announcement()
        self.assertIn(competence_usage('<key>'), announcement)
        # Chaque compétence que la commande rend est NOMMÉE au modèle, annoncée ou non : un vrai
        # modèle ne citait que les annoncées (6 sur 8, mesuré en service le 2026-11-10).
        for d in sk.DOMAINES:
            if d.program:       # named with the tools of its program, to whoever may drive it
                self.assertNotIn(f'`{d.key}`', announcement, d.key)
                self.assertIn(f'`{d.key}`', sk.program_announcement(d.program, 'X'), d.key)
            else:
                self.assertIn(f'`{d.key}`', announcement, d.key)

    def test_the_competences_of_a_program_name_a_declared_source(self):
        """A typo in `program` would leave its competences announced nowhere, loaded by nobody."""
        from wama.common import external_sources
        programs = {d.program for d in sk.DOMAINES if d.program}
        self.assertTrue(programs)
        for program in programs:
            self.assertEqual('mcp', external_sources.get(program).kind, program)
        self.assertEqual('', sk.program_announcement('no-such-program', 'X'))
        self.assertEqual((), sk.program_competences(''))


class ContexteLaboratoireTests(TestCase):

    def setUp(self):
        self.user = User.objects.create(username='chercheur')

    def test_domaine_sans_rag_ne_cherche_rien(self):
        """La garde qui évite de payer une recherche vectorielle sur une question de statut."""
        with patch('wama.common.memory.store.recall') as recall:
            texte = sk.laboratory_context(self.user, 'où en est ma transcription ?', 'general')
        self.assertEqual(texte, '')
        recall.assert_not_called()

    def test_domaine_avec_rag_cherche_et_injecte_avec_la_reference(self):
        class Faux:
            content = "Le laboratoire étudie le comportement des conducteurs."
            source_id = 'lescot/presentation.md'
        hit = type('H', (), {'obj': Faux()})()

        with patch('wama.common.memory.store.recall', return_value=[hit]) as recall:
            texte = sk.laboratory_context(self.user, 'propose-moi un logo', 'design')

        recall.assert_called_once()
        self.assertIn('comportement des conducteurs', texte)
        # La provenance accompagne l'extrait : sans elle, l'utilisateur ne peut pas vérifier.
        self.assertIn('lescot/presentation.md', texte)

    def test_aucun_extrait_pertinent_donne_un_prompt_INCHANGE(self):
        """Data-gated : on n'injecte jamais de bruit faute de mieux."""
        with patch('wama.common.memory.store.recall', return_value=[]):
            self.assertEqual(sk.laboratory_context(self.user, 'xyz', 'science'), '')

    def test_panne_du_rappel_ne_casse_rien(self):
        """Le RAG est un bonus de contexte, jamais une dépendance de la conversation."""
        with patch('wama.common.memory.store.recall', side_effect=RuntimeError('pgvector down')):
            self.assertEqual(sk.laboratory_context(self.user, 'question', 'science'), '')


class InjectionDansLeMoteurTests(TestCase):
    """Le domaine doit atteindre le prompt système — sinon l'injection est perdue en silence."""

    def setUp(self):
        self.user = User.objects.create(username='chercheur')

    def _prompt_systeme(self, **kw):
        capture = {}

        def _faux_llm(messages, llm_model, provider, user=None, **kwargs):
            capture['system'] = messages[0]['content']
            return 'ok', {'input_tokens': 0, 'output_tokens': 0}

        with patch.object(assistant_engine, '_llm_call', side_effect=_faux_llm):
            assistant_engine.run_assistant_turn(self.user, 'bonjour', **kw)
        return capture['system']

    def test_role_scientifique_present_dans_le_prompt(self):
        systeme = self._prompt_systeme(domain='science')
        self.assertIn('MEASURED', systeme)          # la posture du skill science
        self.assertIn('scientific assistant', systeme.lower())

    def test_role_dev_present_et_distinct(self):
        # ⚠ Le fournisseur est IMPOSÉ depuis le 2026-09-23 : depuis le bridage du 22/09, un
        # domaine `dev` sans modèle de niveau développement DANS LE CATALOGUE refuse le tour
        # (503) avant tout appel au LLM — ce test mesurait alors le contenu de la base de
        # test, pas le rôle dans le prompt, qui est son sujet.
        systeme = self._prompt_systeme(domain='dev', provider='ollama', model='qwen')
        self.assertIn('wama/common/', systeme)      # la règle de centralisation
        # Pas la posture scientifique — par ce qui n'est qu'à elle : le skill `dev` sépare lui aussi
        # le mesuré de l'inféré (2026-12-26).
        self.assertNotIn('scientific assistant', systeme.lower())

    def test_domaine_absent_donne_le_role_general(self):
        systeme = self._prompt_systeme()
        self.assertIn('research laboratory', systeme.lower())

    def test_le_contexte_labo_atteint_le_prompt(self):
        class Faux:
            content = "Acronyme du laboratoire : LESCOT."
            source_id = 'lescot/fiche.md'
        hit = type('H', (), {'obj': Faux()})()

        with patch('wama.common.memory.store.recall', return_value=[hit]):
            systeme = self._prompt_systeme(domain='design')

        self.assertIn('LESCOT', systeme)
        self.assertIn('Laboratory context', systeme)

    def test_la_consigne_de_langue_survit_a_l_injection(self):
        """Le rôle s'AJOUTE à la langue, il ne la remplace pas."""
        systeme = self._prompt_systeme(domain='science')
        self.assertIn('in French', systeme)
        self.assertNotIn('{LANGUE}', systeme)


class ChargementParLAssistantTests(TestCase):
    """
    L'assistant choisit LUI-MÊME sa compétence — arbitrage Fabien (2026-08-21).

    Le choix n'appartient ni à la surface (une vue web, un adaptateur de canal), ni à une
    heuristique sur le nom d'un salon : un canal porte le nom d'un projet de recherche, pas
    d'une discipline. Il appartient au modèle, dans la boucle à outils qui existe déjà.
    """

    def setUp(self):
        self.user = User.objects.create(username='chercheur')

    def test_outil_present_et_decrit(self):
        """Un outil non DÉCRIT est un outil que l'assistant ne saura jamais appeler."""
        from wama.tool_api import TOOL_REGISTRY, tool_descriptions
        self.assertIn('charger_competence', TOOL_REGISTRY)
        self.assertIn('domaine', str(tool_descriptions()['charger_competence']))

    def test_rend_la_consigne_du_bon_domaine(self):
        from wama.tool_api import execute_tool
        science = execute_tool('charger_competence', {'domaine': 'science'}, self.user)
        design = execute_tool('charger_competence', {'domaine': 'design'}, self.user)

        self.assertEqual(science['domaine'], 'science')
        self.assertIn('MEASURED', science['consigne'])
        self.assertIn('logo', design['consigne'].lower())      # posture distincte

    def test_domaine_inconnu_retombe_sur_le_defaut(self):
        from wama.tool_api import execute_tool
        r = execute_tool('charger_competence', {'domaine': 'nimportequoi'}, self.user)
        self.assertEqual(r['domaine'], sk.DEFAULT_DOMAIN)

    def test_les_competences_sont_annoncees_au_prompt_systeme(self):
        """Sans annonce, l'assistant ignore que ces compétences existent."""
        capture = {}

        def _faux_llm(messages, llm_model, provider, user=None, **kwargs):
            capture['system'] = messages[0]['content']
            return 'ok', {'input_tokens': 0, 'output_tokens': 0}

        with patch.object(assistant_engine, '_llm_call', side_effect=_faux_llm):
            assistant_engine.run_assistant_turn(self.user, 'bonjour')

        self.assertIn('charger_competence', capture['system'])
        self.assertIn('`science`', capture['system'])

    def test_le_domaine_actif_n_est_pas_re_annonce(self):
        capture = {}

        def _faux_llm(messages, llm_model, provider, user=None, **kwargs):
            capture['system'] = messages[0]['content']
            return 'ok', {'input_tokens': 0, 'output_tokens': 0}

        with patch.object(assistant_engine, '_llm_call', side_effect=_faux_llm):
            assistant_engine.run_assistant_turn(self.user, 'bonjour', domain='science')

        self.assertNotIn('- `science`', capture['system'])

    def test_annoncer_coute_bien_moins_que_tout_charger(self):
        """La raison d'être de l'annonce : la fenêtre des modèles locaux est étroite."""
        annonce = len(sk.competences_announcement())
        entiers = sum(len(sk.role_instructions(d.key)) for d in sk.DOMAINES)
        # 600 → 700 le 2026-11-10 : la seule ligne qui dit au modèle comment un utilisateur impose
        # une compétence (décision de Fabien). Toute autre ligne se paie à chaque tour.
        # 700 → 750 le même jour : la ligne NOMME aussi les postures d'agent (733 mesurés ;
        # une dizaine de jetons, décision de Fabien).
        # 750 → 800 le 2026-11-16 : quatre postures de plus dans la même ligne (les chapeaux de
        # De Bono, décision de Fabien ; 733 → mesuré ci-dessous, une douzaine de jetons).
        # 800 → 860 le 2026-12-30 : la compétence d'acquisition (demande de Fabien), une ligne, une quinzaine de jetons.
        self.assertLess(annonce, 860)
        self.assertLess(annonce * 5, entiers)     # au moins 5× moins cher
