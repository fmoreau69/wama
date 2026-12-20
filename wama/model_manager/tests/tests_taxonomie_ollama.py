"""
CATÉGORIE et TÂCHE des modèles Ollama — la découverte ne suppose plus (2026-09-16).

⚠ CE QUE CES GARDES PROTÈGENT. La découverte écrivait `task='text-generation'` pour TOUT ce qui
n'est pas un embedding, et en déduisait `model_type='llm'`. Mesuré : `ollama:glm-ocr:latest` (OCR)
déclarait donc exactement la même chose qu'un modèle de chat — et il a été TIRÉ pour une
conversation de l'assistant, au seul titre qu'il était le plus léger du lot. Le même modèle est
pourtant décrit précisément ailleurs (`reader:glm-ocr`, tâche `ocr`).

La tâche vient désormais d'une déclaration par famille (`FAMILLES_OLLAMA`), et la CATÉGORIE s'en
DÉRIVE par la table commune — plus de typage posé à la main.
"""
from django.test import TestCase

from wama.model_manager.models import AIModel, ModelType
from wama.model_manager.services.model_registry import ModelRegistry, _type_ollama
from wama.model_manager.services.model_selector import select_model


class TacheDeclareeTest(TestCase):

    def _caps(self, nom, brutes):
        return ModelRegistry._capacites_canoniques(set(brutes), nom)

    def test_un_modele_de_chat_reste_un_llm_qui_genere_du_texte(self):
        caps = self._caps('qwen3.8:latest', {'completion', 'tools', 'thinking', 'vision'})
        self.assertEqual('text-generation', caps['task'])
        self.assertEqual(ModelType.LLM, _type_ollama(caps['task']))
        self.assertTrue(caps['vision'], "un modèle de chat qui VOIT reste un llm + vision")

    def test_une_famille_declaree_impose_sa_tache_et_donc_sa_categorie(self):
        caps = self._caps('glm-ocr:latest', {'completion', 'tools', 'vision'})
        self.assertEqual('ocr', caps['task'])
        self.assertEqual(ModelType.OCR, _type_ollama(caps['task']))

    def test_a_declared_family_takes_the_inputs_of_its_task(self):
        """The family's task was applied AFTER the inputs (2026-10-07): `glm-ocr` became `ocr`
        while keeping the inputs of a CHAT model (`prompt`, modality `text`) — an OCR that takes
        no page. And the setting its engine reads, declared once here for every app."""
        caps = self._caps('glm-ocr:latest', {'completion', 'tools', 'vision'})
        self.assertEqual(['work_file'], caps['inputs_required'])
        self.assertEqual(['image', 'document'], caps['modalities'], 'no duplicate image')
        self.assertEqual(['language'], caps['params'])
        # Counter-check: a chat model keeps the inputs of a chat model, and the only setting it
        # reads are its sampling settings (temperature 2026-10-21, seed and top_p 2026-10-22) —
        # Ollama applies them to every model it serves.
        chat = self._caps('qwen3.8:latest', {'completion', 'vision'})
        self.assertEqual(['prompt'], chat['inputs_required'])
        self.assertEqual(['text', 'image'], chat['modalities'])
        self.assertEqual(['temperature', 'seed', 'top_p'], chat['params'])

    def test_a_model_that_sees_or_hears_accepts_the_matching_input(self):
        """Its modalities said `image` while its inputs said `prompt` alone (2026-10-13): no
        `consumes=['work_image']` draw kept it, and the card's matching greyed it."""
        sees = self._caps('qwen3.8:latest', {'completion', 'vision'})
        self.assertEqual(['prompt'], sees['inputs_required'], 'it still converses without')
        self.assertEqual(['work_image'], sees['inputs_optional'])
        both = self._caps('gemma4:e4b', {'completion', 'vision', 'audio'})
        self.assertEqual(['work_image', 'work_audio'], both['inputs_optional'])
        # Counter-checks: a blind model accepts nothing more (written empty: the sync merges key by
        # key, a model that loses `vision` loses the input), and an OCR keeps its page as its input.
        self.assertEqual([], self._caps('qwen3:8b', {'completion'})['inputs_optional'])
        ocr = self._caps('glm-ocr:latest', {'completion', 'tools', 'vision'})
        self.assertNotIn('work_image', ocr.get('inputs_optional') or [])
        self.assertEqual(['work_file'], ocr['inputs_required'])

    def test_a_translator_is_of_the_translation_task_and_a_chat_model_translates_as_secondary(self):
        """2026-12-20 (Fabien, the `translation` task): translategemma was a `text-generation` model
        marked by a SPECIALITY that kept it out of the generalist pool. It now carries the task, its
        category (`nlp`) keeps it out of the chat draws, and the speciality is written EMPTY — the
        sync merges key by key, the old value would have survived and kept it out of the task's
        draw. Every chat model lists translation among its tasks, after its principal one."""
        caps = self._caps('translategemma:12b', {'completion', 'vision'})
        self.assertEqual(('translation', ['translation'], ''),
                         (caps['task'], caps['tasks'], caps['specialisation']))
        self.assertEqual(ModelType.NLP, _type_ollama(caps['task']))
        chat = self._caps('qwen3:8b', {'completion'})
        self.assertEqual(['text-generation', 'translation'], chat['tasks'])
        seeing = self._caps('qwen3.8:latest', {'completion', 'vision'})
        self.assertEqual(['text-generation', 'translation', 'captioning', 'ocr'], seeing['tasks'])
        # Counter-checks: an OCR or an embedding model translates nothing; an undeclared family
        # gets no speciality key at all.
        for name, raw in (('glm-ocr:latest', {'completion', 'vision'}), ('bge-m3:latest', {'embedding'})):
            self.assertNotIn('translation', self._caps(name, raw).get('tasks') or [], name)
        self.assertNotIn('specialisation', chat)

    def test_la_categorie_est_un_membre_de_l_enum_pas_une_chaine(self):
        """Le sync lit `.value` : une chaîne le faisait échouer en silence (mesuré le 16/09)."""
        for tache in ('text-generation', 'ocr', 'feature-extraction', 'inconnue', None):
            self.assertIsInstance(_type_ollama(tache), ModelType, tache)

    def test_un_embedding_reste_un_embedding(self):
        caps = self._caps('bge-m3:latest', {'embedding'})
        self.assertEqual('feature-extraction', caps['task'])
        self.assertEqual(ModelType.EMBEDDING, _type_ollama(caps['task']))


class AptitudesAffichees(TestCase):
    """Ce que les RÔLES disaient — « (Dev) », « (Coder) » — est désormais DÉRIVÉ du catalogue.

    Les rôles épinglaient des noms de modèles, qui vieillissaient (le sélecteur a affiché Qwen3.5
    six jours après son remplacement). Les aptitudes, elles, viennent des capacités déclarées : un
    modèle qui en gagne une l'affiche au sync suivant, sans une ligne de code.
    """
    URL = '/model-manager/api/models/options/?model_type=llm'

    def setUp(self):
        from django.contrib.auth import get_user_model
        AIModel.objects.create(
            model_key='ollama:outille:8b', name='outillé', model_type='llm', source='ollama',
            is_downloaded=True, capabilities={'completion': True, 'task': 'text-generation',
                                              'tools': True, 'vision': True, 'thinking': True})
        AIModel.objects.create(
            model_key='ollama:nu:4b', name='nu', model_type='llm', source='ollama',
            is_downloaded=True, capabilities={'completion': True, 'task': 'text-generation'})
        self.user = get_user_model().objects.create_user('aptitudes', password='x')
        self.client.force_login(self.user)

    def _libelles(self, query=''):
        # Every group: since 2026-10-05 the options are ranged under their ORIGIN (« WAMA
        # local », then each remote source — `views._groups_by_origin`), so a remote model is
        # never in the first group. Reading only `groups[0]` lost it.
        groupes = [o for g in self.client.get(self.URL + query).json()['groups']
                   for o in g['options']]
        return {(o[0] if isinstance(o, list) else o['value']):
                (o[1] if isinstance(o, list) else o['label']) for o in groupes}

    def test_les_aptitudes_declarees_suivent_le_nom_du_modele(self):
        from wama.model_manager.models import ModelAbility
        libelles = self._libelles('&abilities=1')
        # Les libellés sont CEUX de `ModelAbility`, le vocabulaire existant — pas une table à part.
        attendu = ', '.join(str(a.label) for a in (ModelAbility.VISION, ModelAbility.TOOLS,
                                                   ModelAbility.THINKING))
        self.assertEqual(f'outillé ({attendu})', libelles['ollama:outille:8b'])
        self.assertEqual('nu', libelles['ollama:nu:4b'], "rien de déclaré, rien d'affiché")

    def test_un_select_qui_ne_les_declare_pas_garde_le_nom_nu(self):
        self.assertEqual('outillé', self._libelles()['ollama:outille:8b'])

    def test_un_modele_distant_n_est_jamais_dit_a_telecharger(self):
        """Il n'a pas de poids ici : « à télécharger » ne veut rien dire (smoke du 17/09)."""
        from django.test import override_settings

        from wama.accounts.models import UserApiKey
        AIModel.objects.create(model_key='albert:distant', name='distant', model_type='llm',
                               source='albert', execution='cloud', is_downloaded=False,
                               capabilities={'completion': True, 'task': 'text-generation'})
        self.user.profile.cloud_policy = 'cloud_allowed'
        self.user.profile.save()
        with override_settings(SECRET_KEY='k' * 50, SECRET_KEY_FALLBACKS=[]):
            UserApiKey.objects.create(user=self.user, source='albert', api_key='sk',
                                      open_models=['albert:distant'])
        self.assertEqual('distant', self._libelles('&cloud=1')['albert:distant'])

    def test_une_specialite_declaree_s_affiche_aussi(self):
        from wama.model_manager.services.model_selector import abilities_of
        modele = AIModel.objects.create(
            model_key='ollama:traducteur:12b', name='traducteur', model_type='llm',
            source='ollama', capabilities={'completion': True, 'specialisation': 'translation'})
        self.assertEqual(['spécialité : translation'], abilities_of(modele))


class TirageDeConversationTest(TestCase):
    """La conséquence qui a déclenché la correction : un modèle d'OCR ne doit pas être tiré
    pour une conversation, même s'il est le plus léger."""

    def setUp(self):
        AIModel.objects.create(model_key='ollama:chat:8b', name='chat', model_type='llm',
                               source='ollama', is_downloaded=True, vram_gb=8.0,
                               quality_index=50.0, capabilities={'completion': True,
                                                                 'task': 'text-generation'})
        AIModel.objects.create(model_key='ollama:ocr:1b', name='ocr', model_type='ocr',
                               source='ollama', is_downloaded=True, vram_gb=1.0,
                               quality_index=10.0, capabilities={'completion': True,
                                                                 'task': 'ocr'})

    def test_le_domaine_de_l_assistant_ne_retient_que_la_conversation(self):
        choix = select_model(model_type='llm', requires=['completion'], prefer_loaded=False,
                             vram_budget_gb=24.0, quality_intent=0)
        self.assertEqual('ollama:chat:8b', choix.model_key,
                         "curseur au plus RAPIDE : sans catégorie juste, l'OCR (1 Go) gagnait")
