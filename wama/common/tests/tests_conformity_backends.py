"""Grille F4/F5 après l'EXTERNALISATION des backends (397cbe25, 2026-09-08).

Le 08/09 au matin, une remesure de la grille rendait `backend_packages` 0/10,
`hf_cache_isolation` 🔶 9/10, `backend_contract` rouge sur 4 apps — la nuit même où les
35 classes de backend avaient quitté `wama/<app>/backends/` pour `wama/common/backends/`.
Aucune app n'avait rien perdu : les critères lisaient `wama/<app>/**/*.py`, et ce qu'ils
cherchaient (REQUIRED_PACKAGES, BaseModelBackend, cache_dir=) avait déménagé AVEC les classes.

Ce fichier tient les deux moitiés du correctif :
  • la RÉSOLUTION statique (`backend_inventory.app_backend_paths`) — une app résout ses
    backends par le catalogue (`AIModel.source` → moteur → `ENGINE`/`SUPPORTED_MODELS`),
    jamais par son dossier, et sans importer ;
  • la SURFACE lue par les critères (`_AppFiles.backend_paths` / `find_py`) — code de l'app
    PLUS ses backends résolus, avec un repli par imports quand le catalogue est muet.

Les cas sont SEMÉS (un `TestCase` mesure la base de test, vide) ; l'état réel se lit par la
commande `check_app_conformity`, jamais ici.
"""
import sys
import tempfile
from pathlib import Path

from django.test import SimpleTestCase, TestCase

from wama.common.services import backend_inventory as bi
from wama.common.services import conformity_checker as cc

COMMUN = cc.WAMA_ROOT / 'common' / 'backends'


class _Fichiers(cc._AppFiles):
    """`_AppFiles` dont les backends résolus — et au besoin le dossier d'app — sont IMPOSÉS."""

    def __init__(self, app, backends, root=None):
        super().__init__(app)
        self._backend_paths = list(backends)
        if root is not None:
            self.root = Path(root)


def _ecrire(dossier, nom, contenu) -> Path:
    p = Path(dossier) / nom
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(contenu, encoding='utf-8')
    return p


BACKEND_CONFORME = '''
from wama.common.backends.base import BaseModelBackend

class UnBackend(BaseModelBackend):
    REQUIRED_PACKAGES = ['torch']
    def load(self, model_id):
        return AutoModel.from_pretrained(model_id, cache_dir=str(MON_DIR))
'''


class ResolutionStatiqueTest(TestCase):
    """Une app résout ses backends par le CATALOGUE, statiquement."""

    @staticmethod
    def _semer(cle, moteur):
        from wama.model_manager.models import AIModel
        return AIModel.objects.create(
            model_key=cle, name=cle, model_type='audio', source=cle.split(':')[0],
            is_available=True, is_downloaded=True,
            composition={'runtime': {'engine': moteur}})

    def test_une_app_resout_ses_backends_par_le_catalogue_sans_les_importer(self):
        deja = 'wama.common.backends.whisper_backend' in sys.modules
        self._semer('appx:whisper', 'faster-whisper')
        chemins = bi.app_backend_paths('appx')
        self.assertEqual([p.name for p in chemins], ['whisper_backend.py'])
        self.assertEqual(chemins[0].parent, COMMUN)
        if not deja:
            self.assertNotIn('wama.common.backends.whisper_backend', sys.modules,
                             'la résolution de la grille doit rester une LECTURE, jamais un import')

    def test_un_moteur_partage_est_departage_par_supported_models(self):
        """`diffusers` est piloté par 8 backends : la clé du modèle tranche (règle de
        `resolve_entry`, la même que `backend_for_model`)."""
        self._semer('appx:mochi-1-preview', 'diffusers')
        self._semer('appx:stable-diffusion-v1-5', 'diffusers')
        noms = sorted(p.name for p in bi.app_backend_paths('appx'))
        self.assertEqual(noms, ['diffusers_backend.py', 'mochi_backend.py'])

    def test_un_moteur_hors_processus_ne_resout_rien(self):
        self._semer('appx:un-llm', 'ollama')
        self.assertEqual(bi.app_backend_paths('appx'), [])

    def test_une_app_sans_modele_au_catalogue_ne_resout_rien(self):
        self.assertEqual(bi.app_backend_entries('app_sans_modele'), [])

    def test_resolve_backend_ne_decide_plus_rien_lui_meme(self):
        """La DÉCISION vit dans `resolve_entry` ; `resolve_backend` importe ce qu'elle a choisi.
        Garde par AST : un second chemin de décision divergerait en silence."""
        import ast
        import inspect
        src = inspect.getsource(bi.resolve_backend)
        appels = {n.func.id for n in ast.walk(ast.parse(src))
                  if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        self.assertIn('resolve_entry', appels)
        self.assertNotIn('inventory', appels)


class SurfaceLueParLaGrilleTest(TestCase):
    """`_AppFiles.backend_paths` = lien du catalogue ∪ imports de l'app — sans base, le repli."""

    def test_sans_catalogue_le_repli_lit_les_imports_de_l_app(self):
        """Le transcriber lit des faits de deux moteurs dans leurs modules (`utils/model_config` :
        dépôts de Whisper, langues de NeMo) ; son manager n'en nomme plus aucun depuis le
        2026-12-03. `base` et `manager` du substrat ne sont jamais des backends."""
        noms = {p.stem for p in cc._AppFiles('transcriber').backend_paths()}
        self.assertTrue({'whisper_backend', 'nemo_asr_backend'} <= noms, noms)
        self.assertFalse({'base', 'manager'} & noms)

    def test_un_import_de_module_sans_point_est_lu_aussi(self):
        """`from wama.common.backends import anonymize` (anonymizer/tasks.py)."""
        noms = {p.stem for p in cc._AppFiles('anonymizer').backend_paths()}
        self.assertIn('anonymize', noms)

    def test_les_bases_metier_suivent_leurs_backends(self):
        """anonymize → `.detection_base` → BaseModelBackend : c'est la base métier qui porte
        le contrat. Sans elle, l'anonymizer sortait « ne dérive pas du contrat » (08/09)."""
        noms = {p.stem for p in cc._AppFiles('anonymizer').backend_paths()}
        self.assertIn('detection_base', noms)
        self.assertFalse({'base', 'manager'} & noms)
        etat, preuve = cc._backend_contract(cc._AppFiles('anonymizer'))
        self.assertIs(etat, True, preuve)
        self.assertIn('common/backends/detection_base.py', preuve)

    def test_un_test_qui_importe_un_backend_ne_le_resout_pas(self):
        """reader/tests_table_transformer.py importe table_transformer_backend ; le code du
        reader, lui, ne le nomme pas (il passe par backend_for_key)."""
        with tempfile.TemporaryDirectory() as tmp:
            _ecrire(tmp, 'tests_x.py', 'from wama.common.backends.whisper_backend import WhisperBackend\n')
            _ecrire(tmp, 'tasks.py', 'from wama.common.backends.doctr_backend import DoctrBackend\n')
            f = _Fichiers('app_jetable', [], root=tmp)
            f._backend_paths = None
            # The test file's whisper is NOT counted. `ocr_base` is: docTR derives from the OCR
            # contract since 2026-10-07, and the grid reads a backend's business base (as
            # `detection_base` for the anonymizer, above).
            self.assertEqual([p.stem for p in f.backend_paths()], ['doctr_backend', 'ocr_base'])

    def test_le_catalogue_et_les_imports_s_unissent(self):
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='transcriber:pyannote-test', name='p', model_type='audio',
                               source='transcriber', is_available=True, is_downloaded=True,
                               composition={'runtime': {'engine': 'pyannote'}})
        noms = {p.stem for p in cc._AppFiles('transcriber').backend_paths()}
        self.assertIn('pyannote_diarizer', noms)
        self.assertIn('whisper_backend', noms)


class CriteresSurBackendsResolusTest(SimpleTestCase):
    """Chaque critère du 1ᵉʳ tableau lit les backends résolus — vert quand la déclaration y
    est, rouge/partiel quand elle n'y est pas, et jamais vert sur un harnais."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _app(self, contenu_backend, code_app=None):
        backends = [_ecrire(self.tmp / 'backends', 'b.py', contenu_backend)]
        root = self.tmp / 'app'
        root.mkdir(exist_ok=True)
        for nom, texte in (code_app or {}).items():
            _ecrire(root, nom, texte)
        return _Fichiers('app_jetable', backends, root=root)

    def test_backend_conforme_au_substrat_rend_les_quatre_criteres_verts(self):
        f = self._app(BACKEND_CONFORME)
        for critere in (cc._backend_packages, cc._backend_contract, cc._hf_cache_routing,
                        cc._vram_unloader):
            etat, preuve = critere(f)
            self.assertIs(etat, True, f'{critere.__name__}: {preuve}')
            self.assertIn('b.py', preuve, critere.__name__)

    def test_backend_muet_rend_rouge_ou_partiel_et_dit_pourquoi(self):
        f = self._app('import torch\n\nclass Rien:\n    pass\n')
        self.assertEqual(cc._backend_packages(f)[0], False)
        self.assertIn('aucun ne déclare REQUIRED_PACKAGES', cc._backend_packages(f)[1])
        self.assertEqual(cc._backend_contract(f)[0], False)
        self.assertEqual(cc._hf_cache_routing(f)[0], 'partial')
        self.assertEqual(cc._vram_unloader(f)[0], False, 'torch importé, aucun unloader')

    def test_sans_torch_ni_backend_l_unloader_est_non_applicable(self):
        f = self._app('x = 1\n')
        self.assertIsNone(cc._vram_unloader(f)[0])

    def test_une_mutation_d_environnement_dans_un_backend_resolu_condamne_l_app(self):
        f = self._app("import os\nos.environ['HF_HUB_CACHE'] = '/x'\n")
        etat, preuve = cc._hf_cache_routing(f)
        self.assertIs(etat, False)
        self.assertIn('mutation', preuve)

    def test_un_harnais_qui_cite_le_contrat_n_est_pas_une_preuve(self):
        """08/09 : `backend_contract` du reader était VERT via `tests_table_transformer.py:12`,
        celui de l'enhancer via `nightly_scenarios.py:22`."""
        f = self._app('x = 1\n', code_app={
            'tests_x.py': 'from wama.common.backends.base import BaseModelBackend\n',
            'nightly_scenarios.py': 'from wama.common.backends.base import BaseModelBackend\n'})
        self.assertIs(cc._backend_contract(f)[0], False)
        self.assertIsNone(cc._vram_unloader(f)[0])

    def test_weights_installed_by_the_route_and_read_by_path_are_explicit_routing(self):
        """2026-11-03 : l'enhancer et le reader, portés la veille sur des fichiers déclarés lus par
        chemin (R208, R211), tombaient à « aucun routage explicite » — la forme la plus explicite."""
        for call in ('declared_files_present(folder(), FILES)', "component_paths('enhancer:x')",
                     "installed_snapshot('reader:x')"):
            with self.subTest(call=call):
                state, evidence = cc._hf_cache_routing(self._app(f'def load():\n    return {call}\n'))
                self.assertIs(state, True, evidence)
                self.assertIn('installés par la route', evidence)
        self.assertEqual('partial', cc._hf_cache_routing(
            self._app('# declared_files_present(folder(), FILES)\nx = 1\n'))[0])

    def test_a_test_docstring_is_no_evidence_for_the_f4_criteria(self):
        """2026-11-03 : l'imager et le synthesizer étaient verts par la docstring d'un test."""
        f = self._app('x = 1\n', code_app={
            'tests.py': 'def test_x():\n    """le dossier passé en `cache_dir=` ; select_model(…)"""\n'})
        self.assertEqual('partial', cc._hf_cache_routing(f)[0])
        self.assertIsNone(f.find_py(r'cache_dir\s*=|select_model', code=True))

    def test_un_commentaire_ne_fait_plus_de_preuve(self):
        f = self._app('# REQUIRED_PACKAGES = []  BaseModelBackend cache_dir=\nx = 1\n')
        self.assertIs(cc._backend_packages(f)[0], False)
        self.assertIs(cc._backend_contract(f)[0], False)
        self.assertEqual(cc._hf_cache_routing(f)[0], 'partial')

    def test_une_sonde_vram_maison_dans_un_backend_resolu_est_vue(self):
        f = self._app("import subprocess\nsubprocess.run(['nvidia-smi'])\n")
        etat, preuve = cc._select_model(f)
        self.assertIs(etat, False)
        self.assertIn('sélecteur maison', preuve)

    def test_backend_routes_dit_la_vraie_raison_quand_les_classes_sont_au_substrat(self):
        f = self._app(BACKEND_CONFORME)
        etat, preuve = cc._backend_routes(f)
        self.assertIs(etat, False)
        self.assertIn('résolu(s) au substrat', preuve)
        self.assertNotIn('enfoui', preuve)

    def test_sans_aucun_backend_resolu_le_manque_est_dit(self):
        f = _Fichiers('app_jetable', [], root=self.tmp / 'vide')
        self.assertIn('aucun backend résolu', cc._backend_packages(f)[1])
        self.assertIn('enfoui', cc._backend_routes(f)[1])


class BackendRoutingIsDeclaredAndReadTest(SimpleTestCase):
    """`backend_routes`, recalé le 2026-10-06 : deux déclarations légitimes (397cbe25), chacune
    LUE par sa porte — ROUTES par nature (`route_for_nature`), catalogue par modèle
    (`backend_for_key` / `backend_for_model`). Partiel : ce qui déclare sans lire, ou ce qui
    contourne la porte."""

    ROUTES = "ROUTES = {'image': 'backends.image_backend.convert_image'}\n"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / 'app'
        self.addCleanup(self._tmp.cleanup)

    def _app(self, files):
        for name, text in files.items():
            _ecrire(self.root, name, text)
        return _Fichiers('app_jetable', [], root=self.root)

    def test_routes_read_by_the_nature_door_are_green(self):
        f = self._app({'backends/__init__.py': self.ROUTES,
                       'tasks.py': 'convert = route_for_nature(__package__, job.media_type)\n'})
        state, proof = cc._backend_routes(f)
        self.assertIs(True, state, proof)
        self.assertIn('NATURE', proof)

    def test_routes_nobody_reads_are_a_dead_declaration(self):
        """The converter until 2026-10-05: ROUTES declared, an `if/elif` in the task."""
        f = self._app({'backends/__init__.py': self.ROUTES,
                       'tasks.py': "if job.media_type == 'image':\n    convert_image()\n"})
        state, proof = cc._backend_routes(f)
        self.assertEqual('partial', state)
        self.assertIn('morte', proof)

    def test_the_catalogue_door_is_a_declaration_by_model(self):
        f = self._app({'tasks.py': 'cls = backend_for_key(model_key)\n'})
        state, proof = cc._backend_routes(f)
        self.assertIs(True, state, proof)
        self.assertIn('MODÈLE', proof)

    def test_a_backend_instantiated_by_its_module_path_is_a_bypass(self):
        """The anonymizer's YOLO path, beside SAM3 resolved by the catalogue."""
        f = self._app({'tasks.py': 'from wama.common.backends import anonymize\n'
                                   'cls = backend_for_key("anonymizer:sam3")\n'
                                   'model = anonymize.Anonymize(source_dir=x)\n'})
        state, proof = cc._backend_routes(f)
        self.assertEqual('partial', state)
        self.assertIn('CHEMIN', proof)

    def test_a_base_module_is_not_a_backend(self):
        f = self._app({'tasks.py': 'from wama.common.backends import manager\n'
                                   'cls = manager.backend_for_key(k)\n'})
        self.assertIs(True, cc._backend_routes(f)[0])

    def test_an_engine_table_written_in_the_app_is_partial(self):
        """The synthesizer: `ENGINE_BACKENDS = {…}` repeats the backends' own `ENGINE`."""
        f = self._app({'backends/__init__.py': "ENGINE_BACKENDS = {'kokoro': KokoroBackend}\n"})
        state, proof = cc._backend_routes(f)
        self.assertEqual('partial', state)
        self.assertIn('ENGINE', proof)

    def test_the_launch_door_is_a_declaration_by_model(self):
        """The reader since 2026-10-07 (`backend_instance_for_key` + `run_contract`) — red until
        2026-10-12 because the criterion only knew the class doors."""
        f = self._app({'tasks.py': 'engine = backend_instance_for_key(item.backend, user=u)\n'})
        state, proof = cc._backend_routes(f)
        self.assertIs(True, state, proof)
        self.assertIn('MODÈLE', proof)

    def test_an_engine_table_derived_from_the_declarations_is_green(self):
        """The synthesizer since 2026-10-12 : the table is `engine_classes(task)`, no longer
        written — the class derives from each backend's `ENGINE`."""
        f = self._app({'backends/__init__.py':
                       "ENGINE_BACKENDS = engine_classes('text-to-speech')\n"})
        self.assertIs(True, cc._backend_routes(f)[0])

    def test_a_selection_delegated_to_the_common_coverage_is_an_adoption(self):
        """The anonymizer since R117 (2026-10-12) : its only selector declares the app's choices
        and calls `couvrir_classes`, the common multi-model brick — no longer a home-made one."""
        body = ("from wama.model_manager.models import AIModel\n"
                "def select_best_models_by_precision(classes):\n"
                "    return couvrir_classes(classes, source='anonymizer')\n")
        self.assertIs(True, cc._select_model(self._app({'utils/model_selector.py': body}))[0])
        home_made = body.replace("couvrir_classes(classes, source='anonymizer')",
                                 "AIModel.objects.all()")
        self.assertEqual('partial', cc._select_model(self._app({'utils/model_selector.py': home_made}))[0])

    def test_a_comment_citing_a_door_is_no_proof(self):
        f = self._app({'backends/__init__.py': self.ROUTES,
                       'tasks.py': '# TODO: route_for_nature(__package__, nature)\n'})
        self.assertEqual('partial', cc._backend_routes(f)[0])


class ImportDeDossierTest(SimpleTestCase):
    """`recursive_import` : le CLIC et le DÉPÔT sont deux moitiés, pas un seul motif.

    Confronté au geste nocturne `<app>.folder_import` le 2026-09-08 : 7 apps vertes,
    3 SAUTÉES faute d'affordance de clic (composer, imager, avatarizer). La grille disait
    avatarizer ✅ et imager ❌ — fausse dans les deux sens.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _app(self, fichiers):
        root = self.tmp / 'app'
        for nom, texte in fichiers.items():
            _ecrire(root, nom, texte)
        f = cc._AppFiles('transcriber')          # app à entrées média (pas la branche N/A)
        f.root = root
        f._backend_paths = []
        return f

    def test_l_affordance_de_clic_rend_VERT(self):
        f = self._app({'templates/index.html': "<input id='x' webkitdirectory>"})
        etat, preuve = cc._recursive_import(f)
        self.assertIs(etat, True, preuve)

    def test_le_depot_par_la_brique_SEUL_rend_PARTIEL(self):
        """Le cas imager : `WamaImport` appelle `WamaFolderImport.collect`, donc le dossier
        DÉPOSÉ est traversé — mais aucun bouton ne l'offre au clic."""
        f = self._app({'static/js/index.js': "WamaImport({ dropZoneId: 'z' });"})
        etat, preuve = cc._recursive_import(f)
        self.assertEqual(etat, 'partial')
        self.assertIn('folder_input_id', preuve)

    def test_un_handler_de_drop_maison_rend_PARTIEL_aussi(self):
        """Le cas avatarizer : `WamaFolderImport.collect` dans son propre handler. Il était
        VERT ici pendant que son geste SAUTAIT."""
        f = self._app({'static/js/index.js': 'WamaFolderImport.collect(e.dataTransfer)'})
        self.assertEqual(cc._recursive_import(f)[0], 'partial')

    def test_a_comment_naming_the_folder_input_is_not_an_affordance(self):
        """L'avatarizer était VERT par son commentaire « Pas de `folder_input_id` » (2026-11-28)."""
        f = self._app({'templates/index.html': "{% comment %}Pas de folder_input_id ici.{% endcomment %}",
                       'static/js/index.js': "WamaImport({ dropZoneId: 'z' });"})
        self.assertEqual(cc._recursive_import(f)[0], 'partial')

    def test_a_card_that_joins_is_measured_like_any_other(self):
        """Geste explicite (2026-11-25) : un dossier déposé sur une card qui JOINT remplit son port
        et fait un lot au clic — plus de NON APPLICABLE pour l'imager, qui joint."""
        f = self._app({'static/js/index.js': "WamaImport({ dropZoneId: 'z', attach: 'card' });"})
        f.app = 'imager'
        self.assertEqual(cc._recursive_import(f)[0], 'partial')

    def test_ni_l_un_ni_l_autre_reste_ROUGE(self):
        f = self._app({'static/js/index.js': 'const x = 1;'})
        self.assertIs(cc._recursive_import(f)[0], False)

    def test_l_exemption_de_Fabien_du_13_08_est_INTACTE(self):
        """Une app sans entrée média-fichier déclarée reste NON APPLICABLE, même si elle
        instancie la brique — c'est un verdict, pas un effet de bord du motif."""
        f = self._app({'static/js/index.js': "WamaImport({ dropZoneId: 'z' });"})
        f.app = 'composer'
        self.assertIsNone(cc._recursive_import(f)[0])


class MesureSurLArbreReelTest(SimpleTestCase):
    """Sans catalogue (base de test), le repli par imports suffit à ce que les apps qui
    nomment leurs backends redeviennent vertes — la preuve pointe le SUBSTRAT."""

    def test_le_transcriber_declare_ses_paquets_au_substrat(self):
        etat, preuve = cc._backend_packages(cc._AppFiles('transcriber'))
        self.assertIs(etat, True, preuve)
        self.assertTrue(preuve.startswith('common/backends/'), preuve)

    def test_le_synthesizer_derive_du_contrat_au_substrat(self):
        etat, preuve = cc._backend_contract(cc._AppFiles('synthesizer'))
        self.assertIs(etat, True, preuve)
        self.assertTrue(preuve.startswith('common/backends/'), preuve)


class EveryDoorOfTheDrawIsKnownTest(SimpleTestCase):
    """Une PORTE de la brique d'auto-sélection que la grille ignore rend ROUGE l'app qui l'emprunte
    (2026-12-26 : `launch_model_choice`, née le 13/12, tenait describer et synthesizer pour non
    conformes). Une porte = une fonction publique d'`auto_model` qui reçoit le choix `requested` : la
    suivante entre ici d'elle-même."""

    def test_the_grid_recognizes_each_public_door(self):
        import ast
        import re
        from django.conf import settings
        source = (Path(settings.BASE_DIR) / 'wama/common/utils/auto_model.py').read_text(encoding='utf-8')
        doors = [n.name for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)
                 and not n.name.startswith('_') and any(a.arg == 'requested' for a in n.args.args)]
        self.assertLessEqual({'launch_model_choice', 'model_for_task'}, set(doors))
        self.assertEqual([d for d in doors if not re.fullmatch(cc._DRAW, d)], [])
