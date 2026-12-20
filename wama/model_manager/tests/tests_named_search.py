"""La recherche CIBLÉE rend le dépôt qu'on a DÉSIGNÉ (2026-09-29).

LE DÉFAUT MESURÉ. Pour installer Supra2-IMG, trois recherches collées depuis la barre d'adresse
(`https://huggingface.co/SupraLabs/Supra2-IMG`) ont rendu 0 résultat : HF cherchait la chaîne
entière. Puis « Supra2-IMG » a écarté l'OFFICIEL — 0,4 Go, sous le plancher de 1 Go du
texte→image, pris pour une LoRA — et n'a laissé que deux reconditionnements tiers, dont l'un a été
installé à sa place.

CE QUE CES GARDES TIENNENT :
  1. une URL de page HF, avec ou sans schéma ni sous-chemin, désigne son dépôt ;
  2. le dépôt désigné passe le plancher de poids ; un dépôt voisin de la même recherche, non ;
  3. le dépôt désigné entre même quand la recherche plein texte ne le rend pas.
Aucun réseau : `HfApi` est simulé.
"""
from types import SimpleNamespace
from unittest import mock

from django.test import TestCase

from wama.model_manager.services import prospector


def _repo(repo_id, downloads=0):
    return SimpleNamespace(id=repo_id, pipeline_tag='text-to-image', downloads=downloads, likes=0,
                           card_data=None, tags=['text-to-image'])


class NamedRepoTest(TestCase):

    def test_a_page_url_or_an_id_names_its_repo(self):
        for q in ('https://huggingface.co/SupraLabs/Supra2-IMG',
                  'huggingface.co/SupraLabs/Supra2-IMG/tree/main',
                  'SupraLabs/Supra2-IMG'):
            self.assertEqual('SupraLabs/Supra2-IMG', prospector.named_repo(q), q)
        self.assertIsNone(prospector.named_repo('kokoro onnx'))
        self.assertIsNone(prospector.named_repo('Supra2-IMG'))


class DesignatedRepoFloorTest(TestCase):

    def _search(self, query, listed, info=None):
        api = mock.Mock()
        api.list_models.return_value = listed
        api.model_info.return_value = info
        written = []
        # Ce que chaque proposition écrit (`write_candidate`), par clé — ses capacités comprises.
        self.written_kwargs = {}
        with mock.patch('huggingface_hub.HfApi', return_value=api), \
             mock.patch.object(prospector, '_repo_weight_gb', return_value=0.4), \
             mock.patch.object(prospector, 'analyze_license', return_value=None), \
             mock.patch('wama.model_manager.services.prospect_ollama.write_candidate',
                        side_effect=lambda key, **kw: (written.append(key),
                                                       self.written_kwargs.update({key: kw}))
                        and True):
            res = prospector.seed_hf_search(query)
        return res, written, api

    def test_the_named_repo_passes_the_weight_floor_and_its_neighbours_do_not(self):
        res, written, _ = self._search('Supra2-IMG', [_repo('SupraLabs/Supra2-IMG', 689),
                                                      _repo('someone/Supra2-IMG-LoRA', 5)])
        self.assertEqual(['proposed:hf:SupraLabs/Supra2-IMG'], written)
        self.assertEqual(1, res['skipped'])

    def test_a_pasted_url_searches_the_repo_and_puts_it_first(self):
        res, written, api = self._search('https://huggingface.co/SupraLabs/Supra2-IMG', [],
                                         info=_repo('SupraLabs/Supra2-IMG', 689))
        self.assertEqual('SupraLabs/Supra2-IMG', api.list_models.call_args.kwargs['search'])
        api.model_info.assert_called_once_with('SupraLabs/Supra2-IMG')
        self.assertEqual(['proposed:hf:SupraLabs/Supra2-IMG'], written)

    def test_an_unnamed_search_keeps_the_floor(self):
        """Contre-épreuve : un listing SUBI garde sa garde anti-LoRA."""
        res, written, _ = self._search('supra image', [_repo('SupraLabs/Supra2-IMG', 689)])
        self.assertEqual([], written)
        self.assertEqual(1, res['skipped'])


def _vlm(repo_id, tags):
    return SimpleNamespace(id=repo_id, pipeline_tag='image-text-to-text', downloads=10, likes=0,
                           card_data=None, tags=['image-text-to-text', *tags])


class DesignatedRepoOutsideTheSweepTest(TestCase):
    """2026-10-11 : « lightonai/lightonocr-3-1b » rendait 0 résultat — un VLM (`image-text-to-text`,
    hors balayage) qui tague `ocr`. Le dépôt NOMMÉ est jugé sur la tâche que sa carte déclare."""

    _search = DesignatedRepoFloorTest._search

    def test_a_named_vlm_that_tags_ocr_is_proposed_as_ocr(self):
        repo = _vlm('lightonai/lightonocr-3-1b', ['ocr'])
        res, written, _ = self._search('lightonai/lightonocr-3-1b', [repo], info=repo)
        self.assertEqual(['proposed:hf:lightonai/lightonocr-3-1b'], written)
        self.assertEqual(0, res['skipped'])

    def test_a_named_vlm_without_a_finer_tag_is_a_chat_model_that_sees(self):
        """Contre-épreuve : sans tag plus fin, un VLM est un modèle de CONVERSATION qui voit
        (2026-12-18). Il était écarté (« un VLM qui ne dit que décrire reste dehors ») — ce que
        Fabien n'avait jamais décidé : Qwen 4 en sortait, alors qu'Ollama le sert et que WAMA
        l'installe. Il entre en `text-generation`/`llm`, et sa vue lui ouvre décrire et lire."""
        repo = _vlm('someone/captioner', [])
        res, written, _ = self._search('someone/captioner', [repo], info=repo)
        self.assertEqual(['proposed:hf:someone/captioner'], written)
        self.assertEqual(0, res['skipped'])
        kw = self.written_kwargs['proposed:hf:someone/captioner']
        caps = kw['capabilities']
        self.assertEqual(('llm', 'text-generation', True),
                         (kw['model_type'], caps['task'], caps.get('vision')))
        self.assertEqual(['text-generation', 'translation', 'captioning', 'ocr'], caps['tasks'])

    def test_an_uninstalled_repo_can_be_proposed_again(self):
        """2026-10-11 : la ligne d'un modèle désinstallé reste (son historique) ; elle ne doit plus
        compter comme « déjà chez nous ». Contre-épreuve : une ligne installée, si."""
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='ollama:hf.co/x/LightOnOCR-3-4B-GGUF:Q6_K', name='q6',
                               model_type='ocr', source='ollama', is_downloaded=False,
                               platform_ref='huggingface:lightonai/LightOnOCR-3-4B',
                               extra_info={'uninstalled_at': '2026-10-11T01:41:46'})
        repo = _vlm('lightonai/LightOnOCR-3-4B', ['ocr'])
        res, written, _ = self._search('lightonai/LightOnOCR-3-4B', [repo], info=repo)
        self.assertEqual(['proposed:hf:lightonai/LightOnOCR-3-4B'], written)
        AIModel.objects.filter(platform_ref='huggingface:lightonai/LightOnOCR-3-4B').update(is_downloaded=True)
        res, written, _ = self._search('lightonai/LightOnOCR-3-4B', [repo], info=repo)
        self.assertEqual([], written)
        self.assertEqual(1, res['already'])

    def test_an_unnamed_search_reads_the_card_task_of_a_vlm(self):
        """2026-12-14 (Fabien) : chercher « DeepSeek-OCR » écartait `DeepSeek-OCR-2`, un VLM qui
        tague `ocr` — la carte dit la tâche, nommé ou non. Contre-épreuve : un VLM qui ne fait que
        décrire reste dehors, la recherche n'invente pas de catégorie."""
        ocr = _vlm('deepseek-ai/DeepSeek-OCR-2', ['ocr'])
        res, written, _ = self._search('DeepSeek-OCR', [ocr, _vlm('someone/captioner', [])])
        self.assertEqual(['proposed:hf:deepseek-ai/DeepSeek-OCR-2'], written)
        self.assertEqual(1, res['skipped'])


class TheSearchReadsTheCardTagsTest(TestCase):
    """2026-11-11 : `ACE-Step/acestep-v15-sft`, taguée `music` et `text2music` sur le Hub, s'est
    installée en `text-to-audio` — les bruitages du Composer. La règle qui départage existe
    (`hf_task_to_wama`), mais la recherche ne demandait pas les TAGS (`expand` ne rend que ce qu'il
    nomme) : la règle lisait un sac vide."""

    def test_the_search_asks_the_hub_for_the_tags_and_a_music_repo_is_music(self):
        repo = SimpleNamespace(id='org/music-model', pipeline_tag='text-to-audio', downloads=5,
                               likes=0, card_data=None, tags=['audio', 'music', 'text2music'])
        api = mock.Mock()
        api.list_models.return_value = [repo]
        written = {}
        with mock.patch('huggingface_hub.HfApi', return_value=api), \
             mock.patch.object(prospector, '_repo_weight_gb', return_value=5.0), \
             mock.patch.object(prospector, 'analyze_license', return_value=None), \
             mock.patch('wama.model_manager.services.prospect_ollama.write_candidate',
                        side_effect=lambda key, **kw: written.update({key: kw}) or True):
            prospector.seed_hf_search('music model')
        self.assertIn('tags', api.list_models.call_args.kwargs['expand'])
        self.assertEqual('text-to-music',
                         written['proposed:hf:org/music-model']['capabilities']['task'])


def _carded(repo_id, card, downloads=0):
    return SimpleNamespace(id=repo_id, pipeline_tag='text-to-image', downloads=downloads, likes=0,
                           card_data=card, tags=['text-to-image'])


class ARepackClimbsToItsOriginalTest(TestCase):
    """2026-11-10 (Fabien, ACE-Step) : la recherche « ACE-Step » rendait `Comfy-Org/ACE-Step-1.5`
    (58,8 Go) et des GGUF d'un publieur, jamais l'officiel de l'auteur. Un reconditionnement
    remonte à l'ORIGINAL que sa carte déclare ; un second reconditionnement du même original ne
    prend pas de place (il est l'une de ses options d'installation)."""

    ORIGINAL = 'ACE-Step/Ace-Step1.5'

    def _search(self, query, listed):
        api = mock.Mock()
        api.list_models.return_value = listed
        api.model_info.side_effect = lambda repo, **kw: _carded(repo, None, 90000)
        written = []
        with mock.patch('huggingface_hub.HfApi', return_value=api), \
             mock.patch.object(prospector, '_repo_weight_gb', return_value=9.0), \
             mock.patch.object(prospector, 'analyze_license', return_value=None), \
             mock.patch('wama.model_manager.services.prospect_ollama.write_candidate',
                        side_effect=lambda key, **kw: written.append(key) or True):
            res = prospector.seed_hf_search(query)
        return res, written

    def test_the_repacks_give_the_original_once(self):
        res, written = self._search('ACE-Step', [
            _carded('Comfy-Org/ACE-Step-1.5', {'base_model': self.ORIGINAL}, 500000),
            _carded('Serveurperso/ACE-Step-1.5-GGUF',
                    {'base_model': [self.ORIGINAL], 'base_model_relation': 'quantized'}, 9000),
            _carded('someone/other-model', None, 10)])
        self.assertEqual([f'proposed:hf:{self.ORIGINAL}', 'proposed:hf:someone/other-model'], written)
        self.assertEqual(1, res['grouped'])
        self.assertEqual({'Comfy-Org/ACE-Step-1.5': self.ORIGINAL}, res['climbed'])

    def test_an_installed_original_makes_its_repack_already_ours(self):
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key=f'huggingface:{self.ORIGINAL}', name='ace', model_type='music',
                               source='huggingface', is_downloaded=True,
                               platform_ref=f'huggingface:{self.ORIGINAL}')
        res, written = self._search('ACE-Step', [
            _carded('Comfy-Org/ACE-Step-1.5', {'base_model': self.ORIGINAL})])
        self.assertEqual([], written)
        self.assertEqual(1, res['already'])

    def test_a_finetune_or_a_renamed_derivative_is_its_own_model(self):
        """Contre-épreuve : un affinage déclare aussi `base_model` — c'est un autre modèle."""
        self.assertIsNone(prospector.repack_original(
            'someone/ACE-Step-1.5-anime', {'base_model': self.ORIGINAL, 'base_model_relation': 'finetune'}))
        self.assertIsNone(prospector.repack_original(
            'someone/music-gen', {'base_model': self.ORIGINAL}))
        self.assertIsNone(prospector.repack_original(
            'ACE-Step/acestep-v15-sft', {'base_model': self.ORIGINAL}), "même auteur : pas un repack")
        # La relation `quantized` seule ne suffit pas : le Hub la pose parfois sur un affinage (la
        # règle de `provenance.quantized_base_identity`) — le NOM complet de l'original, si.
        self.assertIsNone(prospector.repack_original(
            'someone/gguf-of-it', {'base_model': self.ORIGINAL, 'base_model_relation': 'quantized'}))
        self.assertEqual(self.ORIGINAL, prospector.repack_original(
            'someone/Ace-Step1.5-GGUF', {'base_model': self.ORIGINAL, 'base_model_relation': 'quantized'}))

    def test_a_designated_repack_is_kept(self):
        """Contre-épreuve : un reconditionnement NOMMÉ est celui qu'on a demandé."""
        repack = _carded('Comfy-Org/ACE-Step-1.5', {'base_model': self.ORIGINAL})
        api = mock.Mock()
        api.list_models.return_value = []
        api.model_info.return_value = repack
        written = []
        with mock.patch('huggingface_hub.HfApi', return_value=api), \
             mock.patch.object(prospector, '_repo_weight_gb', return_value=9.0), \
             mock.patch.object(prospector, 'analyze_license', return_value=None), \
             mock.patch('wama.model_manager.services.prospect_ollama.write_candidate',
                        side_effect=lambda key, **kw: written.append(key) or True):
            prospector.seed_hf_search('Comfy-Org/ACE-Step-1.5')
        self.assertEqual(['proposed:hf:Comfy-Org/ACE-Step-1.5'], written)


class ARepackIsGroupedUnderItsOriginalTest(TestCase):
    """2026-12-08 (Fabien, page des propositions) : quatre cards pour Drama-3, et GLM rangé à part.
    Mesuré en base : 16 propositions reconditionnent un autre dépôt, 15 un modèle lui-même proposé.
    Trois défauts : la recherche ne rangeait un reconditionnement sous un retenu que si ce retenu le
    PRÉCÉDAIT dans le tri du Hub (`Jmica/Drama-3-GGUF`, plus téléchargé que `fishaudio/drama-3`) ; le
    nom se comparait comme une sous-chaîne (`comfyicu/LTX-2.5` sous `Lightricks/LTX-2`) et un
    marqueur se lisait jusque dans l'auteur (`Comfy-Org/LongCat-Video-Avatar` sous `LongCat-Video`) ;
    les propositions déjà enregistrées restaient à part. Décision : regroupées à la LECTURE, rien
    d'effacé."""

    ORIGINAL = 'fishaudio/drama-3'

    def test_a_name_is_compared_by_whole_words(self):
        self.assertTrue(prospector.names_the_same_model('Lightricks/LTX-2', 'x/LTX-2-GGUF'))
        self.assertFalse(prospector.names_the_same_model('Lightricks/LTX-2', 'comfyicu/LTX-2.5'))
        self.assertTrue(prospector.names_the_same_model('black-forest-labs/FLUX.2-dev',
                                                        'Comfy-Org/Flux-2-Dev'))
        self.assertTrue(prospector.names_the_same_model(self.ORIGINAL, 'x/drama3-small-GGUF'))

    def test_a_repack_name_adds_only_packaging(self):
        yes = [(self.ORIGINAL, 'Jmica/Drama-3-GGUF'),
               ('black-forest-labs/FLUX.2-dev', 'Comfy-Org/Flux-2-Dev'),
               ('openvdn/vdn-minimax-h3', 't8star/Vdn-Minimax-H3-Comfy'),
               ('org/Some-Model', 'x/Some-Model-Q4_K_M-GGUF'),
               ('org/Some-Model', 'org/Some-Model-GGUF')]          # l'auteur qui l'emballe
        no = [('meituan-longcat/LongCat-Video', 'Comfy-Org/LongCat-Video-Avatar'),
              ('MiniMaxAI/MiniMax-H3', 't8star/Vdn-Minimax-H3-Comfy'),
              ('Lightricks/LTX-2', 'comfyicu/LTX-2.5'),
              ('webAI-Official/TwIL-8B', 'Austriani/TwIL-8B-ARA-Abliterated'),   # un affinage
              ('comfy/Some-Model', 'comfy/Some-Model'),           # le même dépôt
              ('org/Some-Model', 'mirror/Some-Model')]            # rien ne dit un emballage
        for original, repo in yes:
            self.assertTrue(prospector.is_repack_name(original, repo), (original, repo))
        for original, repo in no:
            self.assertFalse(prospector.is_repack_name(original, repo), (original, repo))

    def _search(self, listed):
        api = mock.Mock()
        api.list_models.return_value = listed
        written = []
        with mock.patch('huggingface_hub.HfApi', return_value=api), \
             mock.patch.object(prospector, '_repo_weight_gb', return_value=3.0), \
             mock.patch.object(prospector, 'analyze_license', return_value=None), \
             mock.patch('wama.model_manager.services.prospect_ollama.write_candidate',
                        side_effect=lambda key, **kw: written.append(key) or True):
            res = prospector.seed_hf_search('drama 3')
        return res, written

    def test_a_repack_listed_before_its_original_is_one_of_its_options(self):
        res, written = self._search([_carded('Jmica/Drama-3-GGUF', None, 269530),
                                     _carded(self.ORIGINAL, None, 17017),
                                     _carded('Comfy-Org/Drama-3-Avatar', None, 10)])
        self.assertEqual([f'proposed:hf:{self.ORIGINAL}', 'proposed:hf:Comfy-Org/Drama-3-Avatar'],
                         written)
        self.assertEqual(1, res['grouped'])

    def test_an_installed_original_makes_a_repack_named_like_it_already_ours(self):
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key=f'huggingface:{self.ORIGINAL}', name='drama', model_type='speech',
                               source='huggingface', is_downloaded=True,
                               platform_ref=f'huggingface:{self.ORIGINAL}')
        res, written = self._search([_carded('Jmica/Drama-3-GGUF', None, 269530)])
        self.assertEqual([], written)
        self.assertEqual(1, res['already'])

    def _proposal(self, repo, **info):
        from wama.model_manager.models import AIModel
        return AIModel.objects.create(
            model_key=f'proposed:hf:{repo}', name=repo.split('/')[-1], model_type='speech',
            source='huggingface', is_proposed=True, platform_ref=f'huggingface:{repo}',
            extra_info={'prospect': {'downloads': 7}, **info})

    def test_the_saved_proposals_are_grouped_when_read_and_none_is_erased(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        from wama.model_manager.models import AIModel
        from wama.model_manager.supervision import pending_candidates
        from wama.tool_api import list_ai_models
        original = self._proposal(self.ORIGINAL)
        self._proposal('Jmica/Drama-3-GGUF')
        self._proposal('sakasegawa/drama-3-GGUF', base_model=self.ORIGINAL,
                       base_model_relation='quantized')
        other = self._proposal('meituan-longcat/LongCat-Video')
        self._proposal('Comfy-Org/LongCat-Video-Avatar')
        rows = list(AIModel.objects.filter(is_proposed=True))
        self.assertEqual({'proposed:hf:Jmica/Drama-3-GGUF': original.model_key,
                          'proposed:hf:sakasegawa/drama-3-GGUF': original.model_key},
                         prospector.repack_proposals(rows))
        self.assertEqual(['Jmica/Drama-3-GGUF', 'sakasegawa/drama-3-GGUF'],
                         sorted(r.hf_repo for r in prospector.proposed_repacks_of(original)))
        self.assertEqual([], prospector.proposed_repacks_of(other))
        self.assertEqual(5, AIModel.objects.filter(is_proposed=True).count(), 'nothing erased')

        admin = get_user_model().objects.create_superuser('repack_listing', password='x')
        self.client.force_login(admin)
        listed = {m['model_key']: m for m in
                  self.client.get(reverse('model_manager:api_models_db')).json()['models']}
        self.assertNotIn('proposed:hf:Jmica/Drama-3-GGUF', listed)
        self.assertEqual(['Jmica/Drama-3-GGUF', 'sakasegawa/drama-3-GGUF'],
                         listed[original.model_key]['proposed_variants'])
        self.assertIn('proposed:hf:Comfy-Org/LongCat-Video-Avatar', listed, 'another model stays')

        said = {m['key']: m for m in list_ai_models(admin, proposed_only=True)['models']}
        self.assertEqual(3, len(said))
        self.assertEqual(listed[original.model_key]['proposed_variants'],
                         said[original.model_key]['proposed_variants'])
        self.assertIn('3 modèles candidats', pending_candidates(admin)[0]['label'])
        # Grouped within what the filters keep, like the page : a filter that leaves the original
        # out shows its repacks instead of hiding both (revérification du 2026-12-08).
        said = [m['key'] for m in list_ai_models(admin, proposed_only=True, query='gguf')['models']]
        self.assertEqual(['proposed:hf:Jmica/Drama-3-GGUF', 'proposed:hf:sakasegawa/drama-3-GGUF'],
                         sorted(said))

    def test_the_install_options_of_the_original_offer_its_saved_repacks(self):
        original = self._proposal(self.ORIGINAL)
        original.extra_info = {'prospect': {'spec': {'kind': 'hf', 'ref': self.ORIGINAL},
                                            'quant_variants': [], 'family': [],
                                            'own_quant_method': ''}}
        original.save()
        repack = self._proposal('Jmica/Drama-3-GGUF')
        with mock.patch.object(prospector, '_siblings', return_value=[]), \
             mock.patch.object(prospector, '_reads_quant_method', return_value=False), \
             mock.patch.object(prospector, '_ollama_runs_task', return_value=False):
            options = prospector.install_options(original)['options']
            self.assertIn('Jmica/Drama-3-GGUF', [o['ref'] for o in options])
            # Read, not kept : the Hub variants saved on the original stay the Hub's, and once the
            # repack proposal is gone it is no longer an option (revérification du 2026-12-08).
            original.refresh_from_db()
            prospect = original.extra_info['prospect']
            self.assertEqual([], prospect['quant_variants'])
            self.assertIn('jmica/drama-3-gguf', prospect['repack_reads'])
            repack.delete()
            options = prospector.install_options(original)['options']
        self.assertNotIn('Jmica/Drama-3-GGUF', [o['ref'] for o in options])


class ANameTypedLooselyTest(TestCase):
    """2026-12-02 (Fabien : « je dois indiquer précisément le nom du modèle avec les tirets aux bons
    endroits, sinon il ne trouve rien ») : mesuré au journal du jour — « voice isolator » rendait 20
    dépôts du Hub, dont 8 reconditionnements de `inworld/voice-isolator`, tous écartés (0 candidat) ;
    « voice-isolator » en créait 5. Un dépôt est DÉSIGNÉ quand son nom, ou son id entier, égale la
    saisie une fois les deux réduits à leurs lettres et chiffres (`bare_name`) ; et ce que la
    recherche écarte est DIT, avec sa raison."""

    _search = DesignatedRepoFloorTest._search

    def test_spaces_case_or_the_organisation_spelled_out_designate_the_repo(self):
        for query in ('supra2 img', 'SUPRA2_IMG', 'Supra2IMG', 'supralabs supra2 img'):
            with self.subTest(query=query):
                res, written, _ = self._search(query, [_repo('SupraLabs/Supra2-IMG', 689),
                                                       _repo('someone/Supra2-IMG-LoRA', 5)])
                self.assertEqual(['proposed:hf:SupraLabs/Supra2-IMG'], written,
                                 'designated : it passes the weight floor, its neighbour does not')

    def test_a_repack_found_under_a_loose_name_gives_the_original_it_designates(self):
        """The measured case : the Hub returns repacks ; the original they climb to bears the name
        typed with a space — it is the designated repo (under the floor here, kept all the same)."""
        api = mock.Mock()
        api.list_models.return_value = [
            _carded(f'{who}/voice-isolator-GGUF',
                    {'base_model': 'inworld/voice-isolator', 'base_model_relation': 'quantized'})
            for who in ('Etherll', 'cstr')]
        api.model_info.side_effect = lambda repo, **kw: _carded(repo, None, 900)
        written = []
        with mock.patch('huggingface_hub.HfApi', return_value=api), \
             mock.patch.object(prospector, '_repo_weight_gb', return_value=0.4), \
             mock.patch.object(prospector, 'analyze_license', return_value=None), \
             mock.patch('wama.model_manager.services.prospect_ollama.write_candidate',
                        side_effect=lambda key, **kw: written.append(key) or True):
            res = prospector.seed_hf_search('Voice Isolator')
        self.assertEqual(['proposed:hf:inworld/voice-isolator'], written)
        self.assertEqual(written, res['keys'], 'the keys said are the keys written')
        self.assertEqual([], res['left_out'])

    def test_what_the_search_leaves_out_is_said_with_its_reason_and_read_once(self):
        """Contre-épreuve et second défaut : une saisie qui ne DÉSIGNE rien (« isolator ») garde le
        plancher — mais le dépôt écarté est nommé avec sa raison (la page disait « 0 candidat »
        comme si le Hub n'avait rien rendu), et l'original de trois reconditionnements est lu UNE
        fois (il l'était à chacun : huit lectures mesurées, une source de 429)."""
        api = mock.Mock()
        api.list_models.return_value = [
            _carded(f'{who}/voice-isolator-GGUF',
                    {'base_model': 'inworld/voice-isolator', 'base_model_relation': 'quantized'})
            for who in ('a', 'b', 'c')]
        api.model_info.side_effect = lambda repo, **kw: _carded(repo, None, 900)
        written = []
        with mock.patch('huggingface_hub.HfApi', return_value=api), \
             mock.patch.object(prospector, '_repo_weight_gb', return_value=0.4), \
             mock.patch.object(prospector, 'analyze_license', return_value=None), \
             mock.patch('wama.model_manager.services.prospect_ollama.write_candidate',
                        side_effect=lambda key, **kw: written.append(key) or True):
            res = prospector.seed_hf_search('isolator')
        self.assertEqual([], written)
        self.assertEqual(1, api.model_info.call_count, 'the original is read once')
        self.assertEqual(['inworld/voice-isolator'], [o['repo'] for o in res['left_out']])
        self.assertIn('plancher', res['left_out'][0]['why'])

    def test_a_longer_name_is_still_a_search_not_a_designation(self):
        """Contre-épreuve : « supra2 » ne désigne pas `Supra2-IMG` — la tolérance porte sur
        l'ÉCRITURE d'un nom, pas sur sa longueur ; le dépôt écarté est dit."""
        res, written, _ = self._search('supra2', [_repo('SupraLabs/Supra2-IMG', 689)])
        self.assertEqual([], written)
        self.assertEqual(['SupraLabs/Supra2-IMG'], [o['repo'] for o in res['left_out']])

    def test_the_bare_name_is_the_one_rule_of_two_spellings(self):
        self.assertEqual('voiceisolator', prospector.bare_name(' Voice_Isolator '))
        self.assertEqual(prospector.bare_name('inworld voice isolator'),
                         prospector.bare_name('inworld/voice-isolator'))
        self.assertTrue(prospector.names_the_same_model('org/chandra-ocr-2', 'x/chandra-ocr-2-GGUF'))
        self.assertFalse(prospector.names_the_same_model('org/Qwen3-4B-Base', 'x/Qwen3-Embedding-4B-GGUF'))


class EverySourceAnswersANamedSearchTest(TestCase):
    """2026-12-04 (Fabien, Inkling 2 Mini) : l'officiel, image + texte, était écarté du Hub parce que
    « les VLM viennent d'Ollama », et la recherche par nom ne lisait pas Ollama — seul un affinage de
    particulier sortait. `seed_named_search` est le corps unique de la page et de l'assistant."""

    OFFICIAL = 'thinkingmachines/Inkling-2-Mini'
    LIBRARY = {'inkling-2-mini': {'vision', 'tools'}, 'inkling-2-small': {'vision'},
               'bge-m3': {'embedding'}, 'translategemma': set(), 'qwen3.8': {'vision'},
               'qwen4': {'vision', 'tools', 'thinking'}}

    def _library(self, **asked):
        """The site: it also matches descriptions (`translategemma` answers « bge m3 »)."""
        wanted, capability = prospector.bare_name(asked.get('requete', '')), asked.get('capacite')
        found = [n for n in self.LIBRARY if wanted in prospector.bare_name(n)]
        if wanted == 'bgem3':
            found.append('translategemma')
        return tuple(n for n in found if not capability or capability in self.LIBRARY[n])

    def _search(self, query, hub=(), library=None, digests=None, remote=None, pulls=None):
        from wama.model_manager.services import ollama_registry as reg
        from wama.model_manager.services import update_checker
        answer = hub if callable(hub) else (lambda *a, **kw: {
            'ok': True, 'total': 0, 'skipped': len(hub), 'refs': [], 'keys': [],
            'left_out': [{'repo': r, 'why': 'image-text-to-text'} for r in hub]})
        with mock.patch.object(prospector, 'seed_hf_search', side_effect=answer) as self.hub, \
                mock.patch.object(reg, 'search', side_effect=library or self._library), \
                mock.patch.object(reg, 'existe',
                                  side_effect=pulls or (lambda n, tag: tag != 'missing')), \
                mock.patch.object(reg, 'size_gb', return_value=17.7), \
                mock.patch.object(reg, 'remote_digest',
                                  side_effect=lambda n, tag: (remote or {}).get(tag)), \
                mock.patch.object(update_checker, 'local_digests', return_value=digests or {}):
            return prospector.seed_named_search(query)

    def _row(self, key):
        from wama.model_manager.models import AIModel
        return AIModel.objects.get(model_key=key)

    def test_the_official_the_hub_search_drops_is_proposed_from_the_library(self):
        res = self._search('Inkling 2 Mini', hub=[self.OFFICIAL, 'someone/Other-VLM'])
        self.assertEqual(['proposed:ollama:inkling-2-mini:latest'], res['keys'])
        self.assertEqual({self.OFFICIAL: 'inkling-2-mini:latest'}, res['served'])
        self.assertEqual(['someone/Other-VLM'], [o['repo'] for o in res['left_out']])
        self.assertEqual(1, res['skipped'])
        row = self._row('proposed:ollama:inkling-2-mini:latest')
        self.assertEqual(('llm', 17.7, 'text-generation'),
                         (row.model_type, row.disk_gb, row.capabilities['task']))
        self.assertIn('image', row.capabilities['modalities'])
        self.assertEqual('ollama', row.composition['runtime']['engine'],
                         'its route has no manifest left to validate')
        self.assertNotIn('audio', row.capabilities, 'the library says nothing of it : not a « no »')

    def test_a_repository_or_its_page_names_one_model_of_the_library(self):
        for query in (self.OFFICIAL, f'https://huggingface.co/{self.OFFICIAL}',
                      'someone/Inkling-2-Mini-GGUF'):
            with self.subTest(query=query):
                self.assertEqual(['inkling-2-mini:latest'], self._search(query)['refs'])
        self.assertEqual(['inkling-2-mini:latest', 'inkling-2-small:latest'],
                         self._search('inkling')['refs'])

    def test_a_name_of_ollama_is_not_searched_on_the_hub(self):
        for query in ('qwen3.8:27b', 'https://ollama.com/library/qwen3.8:27b'):
            with self.subTest(query=query):
                self.assertEqual(['qwen3.8:27b'], self._search(query)['refs'])
                self.hub.assert_not_called()

    def test_a_publisher_name_finds_its_models_by_what_the_hub_listed(self):
        # Three derivatives come first in the real answer : the official ones are still reached.
        res = self._search('thinkingmachines', hub=['a/x-ThinkingMachines', 'b/y', 'c/z', self.OFFICIAL,
                                                    'thinkingmachines/Inkling-2-Mini-GGUF'])
        self.assertEqual((['inkling-2-mini:latest'], 1), (res['refs'], res['total']))
        self.assertEqual(3, len(res['left_out']))

    def test_a_size_in_the_name_is_the_tag_and_the_same_weights_are_already_ours(self):
        from wama.model_manager.models import AIModel
        self.assertEqual(['qwen3.8:27b'], self._search('Qwen/Qwen3.8-27B')['refs'])
        AIModel.objects.filter(is_proposed=True).delete()
        AIModel.objects.create(model_key='ollama:qwen3.8:latest', name='qwen3.8:latest',
                               model_type='llm', source='ollama', is_downloaded=True)
        # The installed copy may be older than what the library publishes today : two tags of one
        # published manifest are one model, its update belongs to the prospection.
        for digests, remote in (({'qwen3.8:latest': 'new'}, {'27b': 'new'}),
                                ({'qwen3.8:latest': 'old'}, {'27b': 'new', 'latest': 'new'})):
            with self.subTest(digests=digests):
                res = self._search('Qwen/Qwen3.8-27B', hub=['Qwen/Qwen3.8-27B'],
                                   digests=digests, remote=remote)
                self.assertEqual(([], 1, {'Qwen/Qwen3.8-27B': 'qwen3.8:latest'}),
                                 (res['refs'], res['already'], res['served']))
        # Counter-check : another size of the same family is another model ; a silent registry
        # proves nothing.
        for remote in ({'27b': 'big', 'latest': 'small'}, {}):
            AIModel.objects.filter(is_proposed=True).delete()
            self.assertEqual(['qwen3.8:27b'], self._search('Qwen/Qwen3.8-27B', remote=remote,
                                                           digests={'qwen3.8:latest': 'small'})['refs'])

    def test_an_uninstalled_model_can_be_proposed_again(self):
        from wama.model_manager.models import AIModel
        row = AIModel.objects.create(model_key='ollama:inkling-2-mini:latest', model_type='llm',
                                     name='inkling-2-mini:latest', source='ollama', is_downloaded=True)
        self.assertEqual(([], 1), tuple(self._search('inkling-2-mini')[k] for k in ('refs', 'already')))
        row.is_downloaded, row.extra_info = False, {'uninstalled_at': '2026-12-04T10:00:00'}
        row.save()
        self.assertEqual(['inkling-2-mini:latest'], self._search('inkling-2-mini')['refs'])

    def test_a_derivative_is_not_its_original_and_what_cannot_be_pulled_serves_nothing(self):
        self.assertEqual([], self._search('someone/Qwen3.8-27B-Uncensored')['refs'])
        res = self._search('inkling-2-mini:missing')
        self.assertEqual(([], ['inkling-2-mini:missing']),
                         (res['refs'], [o['repo'] for o in res['left_out']]))

    def test_the_size_is_read_and_every_other_word_stays_in_the_family(self):
        for name, read in (('Qwen3.8-27B', ('Qwen3.8', '27b')), ('gemma-4-E4B-it', ('gemma-4', 'e4b')),
                           ('Llama-3.2-11B-Vision-Instruct', ('Llama-3.2-Vision', '11b')),
                           ('Qwen3.8-27B-Uncensored', ('Qwen3.8-Uncensored', '27b')),
                           ('Qwen3.8-27B-Base', ('Qwen3.8-Base', '27b')),
                           ('Qwen3-Coder-30B-A3B-Instruct', ('Qwen3-Coder', '30b')), ('Inkling-2-Mini', ('', ''))):
            with self.subTest(name=name):
                self.assertEqual(read, prospector.sized_name(name))
        for name, tags in (('Qwen4-35B-A3B', ('35b', '35b-a3b')), ('Qwen3.8-27B', ('27b',)),
                           ('Inkling-2-Mini', ())):
            with self.subTest(name=name):
                self.assertEqual(tags, prospector.size_tags(name))

    def test_a_model_of_experts_published_under_its_active_parameters_is_found(self):
        """2026-12-18 : « Qwen4-35B-A3B » proposait `qwen4:35b`, absent du registre — la bibliothèque
        ne publie que `35b-a3b`. Counter-check : a size the library publishes alone stays the tag."""
        only_active = lambda n, tag: tag in ('latest', '35b-a3b')     # noqa: E731
        hub = ['Qwen/Qwen4-35B-A3B']
        res = self._search('Qwen4-35B-A3B', hub=hub, pulls=only_active)
        self.assertEqual((['qwen4:35b-a3b'], {}), (res['refs'], {o['repo']: o['why'] for o in res['left_out']}))
        self.assertEqual({'Qwen/Qwen4-35B-A3B': 'qwen4:35b-a3b'}, res['served'])
        from wama.model_manager.models import AIModel
        AIModel.objects.filter(is_proposed=True).delete()
        self.assertEqual(['qwen4:35b'], self._search('Qwen4-35B-A3B', hub=hub)['refs'])

    def test_a_family_search_serves_the_sized_repositories_the_library_holds(self):
        res = self._search('qwen3.8', hub=['Qwen/Qwen3.8-27B', 'someone/Qwen3.8-27B-Uncensored'])
        self.assertEqual({'Qwen/Qwen3.8-27B': 'qwen3.8:27b'}, res['served'])
        self.assertEqual(['someone/Qwen3.8-27B-Uncensored'], [o['repo'] for o in res['left_out']])

    def test_one_content_is_proposed_once_and_the_installed_one_is_named(self):
        from wama.model_manager.models import AIModel
        self._search('qwen3.8')
        res = self._search('qwen3.8:27b', remote={'27b': 'same', 'latest': 'same'})
        self.assertEqual((['qwen3.8:latest'], 0), (res['refs'], res['created']))
        self.assertEqual(1, AIModel.objects.filter(is_proposed=True).count())
        AIModel.objects.all().delete()
        for size in ('4b', '9b'):
            AIModel.objects.create(model_key=f'ollama:qwen3.8:{size}', name=f'qwen3.8:{size}',
                                   model_type='llm', source='ollama', is_downloaded=True)
        res = self._search('org/Qwen3.8-9B', hub=['org/Qwen3.8-9B'])
        self.assertEqual((['qwen3.8:9b'], ['ollama:qwen3.8:9b'], {'org/Qwen3.8-9B': 'qwen3.8:9b'}),
                         (res['sources']['ollama']['installed'], res['keys'], res['served']))

    def test_asking_for_a_model_never_takes_the_proposal_that_replaces_another(self):
        """Installing a successor UNINSTALLS the model it replaces : a name typed must not lead there."""
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='ollama:inkling:latest', name='inkling:latest', model_type='llm',
                               source='ollama', is_downloaded=True)
        AIModel.objects.create(
            model_key='proposed:ollama:inkling:latest', name='inkling-2-mini:latest', model_type='llm',
            source='ollama', is_proposed=True, proposal_kind='update', extra_info={'prospect': {
                'kind': 'update', 'origin_key': 'ollama:inkling:latest', 'cible': 'inkling-2-mini:latest'}})
        same = {'latest': 'same', '26b': 'same'}
        self.assertEqual(['proposed:ollama:inkling-2-mini:latest'],
                         self._search('inkling-2-mini', remote=same)['keys'])
        self.assertEqual(['proposed:ollama:inkling-2-mini:latest'],
                         self._search('inkling-2-mini:26b', remote=same)['keys'])

    def test_a_neighbour_of_a_word_is_not_a_request_and_a_catalogue_key_is_not_a_tag(self):
        from wama.model_manager.models import AIModel
        AIModel.objects.create(
            model_key='proposed:ollama:inkling-2-small:latest', name='inkling-2-small:latest',
            model_type='llm', source='ollama', is_proposed=True, proposal_kind='new',
            composition={'runtime': {'engine': 'ollama', 'quantization': 'Q4'}},
            extra_info={'prospect': {'role': 'llm'}})

        def asked():
            return prospector.asked_by_name(
                self._row('proposed:ollama:inkling-2-small:latest').extra_info['prospect'])
        self._search('inkling')
        self.assertFalse(asked())
        self._search('inkling-2-small')
        self.assertTrue(asked())
        self.assertFalse(prospector.ollama_name('huggingface:depthpro')[2])
        self.assertEqual(('qwen3.8', '27b', True), prospector.ollama_name('ollama:qwen3.8:27b'))

    def test_a_request_outlives_the_sweeps(self):
        """Born of a request: a role never rewrites it. Proposed by a role, then asked: never purged."""
        from wama.model_manager.models import AIModel
        from wama.model_manager.services import ollama_registry as reg
        from wama.model_manager.services import prospect_ollama

        def sweep(listed):
            with mock.patch.object(reg, 'search', side_effect=lambda **asked:
                                   listed if asked.get('capacite') == 'vision' else ()), \
                    mock.patch.object(reg, 'tag_equivalent', return_value='latest'), \
                    mock.patch('wama.model_manager.services.update_checker.check_updates',
                               return_value={'ollama_review': []}), \
                    mock.patch('wama.model_manager.services.update_checker.local_digests',
                               return_value={}):
                prospect_ollama.prospect_ollama()
        self._search('inkling-2-mini')
        before = self._row('proposed:ollama:inkling-2-mini:latest').capabilities
        sweep(('inkling-2-mini', 'inkling-2-small', 'qwen3.8'))
        self.assertEqual(before, self._row('proposed:ollama:inkling-2-mini:latest').capabilities)
        self._search('inkling-2-small')
        sweep(('inkling-2-small',))         # refreshed by its role : still asked for
        sweep(())
        self.assertEqual({'inkling-2-mini:latest', 'inkling-2-small:latest'},
                         set(AIModel.objects.filter(is_proposed=True).values_list('name', flat=True)),
                         'the one nobody asked for (qwen3.8) is purged')

    def test_a_partial_silence_of_the_library_leaves_the_task_unsaid(self):
        def library(**asked):
            return None if asked.get('capacite') == 'embedding' else self._library(**asked)
        self._search('bge-m3', library=library)
        self.assertEqual({}, self._row('proposed:ollama:bge-m3:latest').capabilities)

    def test_an_embedder_is_proposed_as_one_and_a_description_match_is_not_a_name(self):
        self.assertEqual(['bge-m3:latest'], self._search('bge m3')['refs'])
        self.assertEqual('embedding', self._row('proposed:ollama:bge-m3:latest').model_type)

    def test_a_silent_source_is_said_and_does_not_silence_the_other(self):
        res = self._search('inkling', library=lambda **kw: None)
        self.assertTrue(res['ok'])
        self.assertIn('injoignable', res['sources']['ollama']['error'])
        res = self._search('inkling-2-mini', hub=mock.Mock(side_effect=OSError('429')))
        self.assertEqual(1, res['total'])
        self.assertIn('429', res['sources']['huggingface']['error'])
        res = self._search('inkling', library=lambda **kw: None, hub=mock.Mock(side_effect=OSError('429')))
        self.assertFalse(res['ok'])
        self.assertIn('Ollama', res['error'])
        self.assertIn('429', res['error'])

    def test_the_page_and_the_assistant_share_the_search(self):
        import json

        from django.contrib.auth import get_user_model
        from wama import tool_api
        admin = get_user_model().objects.create_superuser('named_search', password='x')
        self.client.force_login(admin)
        found = {'ok': True, 'total': 1, 'refs': ['inkling-2-mini:latest'], 'keys': [], 'sources': {}}
        with mock.patch.object(prospector, 'seed_named_search', return_value=found) as seed:
            page = self.client.post('/model-manager/api/prospect/ollama/',
                                    json.dumps({'search': 'inkling'}), content_type='application/json')
            tool = tool_api.search_models(admin, 'inkling')
        self.assertEqual(['inkling', 'inkling'], [c.args[0] for c in seed.call_args_list])
        self.assertEqual(found['refs'], page.json()['summary']['search']['refs'])
        self.assertEqual(found['refs'], tool['refs'])

    def test_the_library_keeps_an_answer_for_a_while_and_never_a_silence(self):
        """`lru_cache` kept a network failure until WAMA restarted, and a list for days."""
        from wama.model_manager.services import ollama_registry as reg
        page = '<a href="/library/inkling-2-mini">'
        self.addCleanup(reg.search.cache_clear)
        reg.search.cache_clear()
        with mock.patch.object(reg, '_get', side_effect=[None, page, page]) as get:
            self.assertIsNone(reg.search(requete='a & b'))
            self.assertEqual(('inkling-2-mini',), reg.search(requete='a & b'))
            reg.search(requete='a & b')
            self.assertEqual(2, get.call_count)
            with mock.patch.object(reg.time, 'monotonic',
                                   return_value=reg.time.monotonic() + reg.KEPT_S + 1):
                reg.search(requete='a & b')
            self.assertEqual(3, get.call_count)
        self.assertTrue(get.call_args.args[0].endswith('/search?q=a+%26+b'))
