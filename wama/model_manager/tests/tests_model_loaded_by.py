"""
Un modèle installé dit QUI l'exécute — backend, ou module qui le charge lui-même (2026-10-31).

L'INVENTAIRE QUI A DÉCIDÉ CE MÉCANISME (142 modèles installés et locaux, catalogue réel) : 10
lignes « condamnées » par `backend_missing`, dont SIX servaient pourtant :
  • cinq sont chargées HORS de tout backend, et chaque découverte le disait en commentaire seulement
    (le banc, le service vocal, le Face Analyzer, le Cam Analyzer, le navigateur) →
    `composition.runtime.loaded_by`, le module qui ouvre le fichier ;
  • une a bien un backend (`PyannoteDiarizerBackend`), qui la nomme par sa clé de catalogue dans
    son `SUPPORTED_MODELS` — mais la ligne, arrivée par la prospection, n'avait pas de moteur →
    la découverte lit cette moitié du lien (`_overlay_engines_named_by_backends`).
Le champ `not_runnable` des outils de l'assistant reprend ce verdict : sans ces déclarations, il
aurait dit pyannote ou Smart Turn « inutilisables ».
"""
import importlib.util

from django.test import TestCase

from wama.model_manager.services.model_registry import ModelInfo, ModelRegistry, ModelSource, ModelType

PYANNOTE = 'huggingface:pyannote/speaker-diarization-community-1'


def _registry():
    """Un registre nu (le vrai est un singleton qui balaierait tout le disque)."""
    r = object.__new__(ModelRegistry)
    r._models, r.discovery_errors = {}, []
    return r


def _line(key, composition=None):
    return ModelInfo(id=key, name=key, model_type=ModelType.VISION, source=ModelSource.HUGGINGFACE,
                     composition=composition or {})


class LoadedByTest(TestCase):

    DISCOVERIES = ('_discover_face_analyzer_models', '_discover_road_models',
                   '_discover_quality_metric_models', '_discover_hand_gesture_models',
                   '_discover_turn_end_models', '_discover_language_identification_models',
                   '_discover_page_orientation_models')

    #: La librairie que le moteur déclaré de chaque ligne fait requérir à son manifeste
    #: (2026-11-06). Une ligne SANS moteur y figure avec sa raison : rien d'autre ne l'excuse.
    EXPECTED_LIBRARIES = {
        'github:CAIC-AD/YOLOPv2:V0.0.1': ['opencv-python', 'torch', 'torchvision'],
    }
    #: Exécuté par la version NAVIGATEUR de MediaPipe : aucune librairie Python à requérir.
    WITHOUT_ENGINE = {'mediapipe_models:gesture-recognizer'}

    def _declared(self):
        r = _registry()
        for name in self.DISCOVERIES:
            getattr(r, name)()
        self.assertEqual([], r.discovery_errors)
        return {key: (info.composition or {}).get('runtime', {})
                for key, info in r._models.items()
                if (info.composition or {}).get('runtime', {}).get('loaded_by')}

    def test_each_brick_model_names_a_module_that_exists(self):
        declared = self._declared()
        # 2 depuis le 2026-11-08 : Whisper tiny, l'orientation de page, LPIPS, Smart Turn et le
        # Face Landmarker sont servis par leur backend (`WhisperLanguageBackend`,
        # `DocTROrientationBackend`, `LPIPSBackend`, `SmartTurnBackend`,
        # `MediaPipeFaceLandmarkerBackend`) ; leurs découvertes restent ici, et n'émettent plus de
        # `loaded_by`. Restent YOLOPv2 (Cam Analyzer, session dédiée) et les gestes (navigateur).
        self.assertEqual(2, len(declared), declared)
        for key, runtime in declared.items():
            with self.subTest(model=key):
                self.assertIsNotNone(importlib.util.find_spec(runtime['loaded_by']),
                                     f"{runtime['loaded_by']} introuvable")

    def test_each_loader_names_the_engine_its_manifest_requires(self):
        """Le modèle porte son moteur, et un moteur est une librairie (registre `backends`) :
        sans lui, le manifeste de Whisper tiny disait `requires: []` alors que la sonde des
        langues tourne sur faster-whisper — la désinstaller n'aurait rien refusé."""
        from wama.common.manifests.builtin.model import _requires_librairies
        declared = self._declared()
        self.assertEqual(set(self.EXPECTED_LIBRARIES) | self.WITHOUT_ENGINE, set(declared))
        for key, runtime in declared.items():
            with self.subTest(model=key):
                required = [r['key'] for r in
                            _requires_librairies({'composition': {'runtime': runtime}}, key)]
                if key in self.WITHOUT_ENGINE:
                    self.assertNotIn('engine', runtime)
                    self.assertEqual([], required)
                else:
                    self.assertEqual(self.EXPECTED_LIBRARIES[key], required)

    def test_a_loader_is_never_handed_to_the_backend_of_its_engine(self):
        """Whisper tiny déclare `faster-whisper`, le moteur que pilote le backend Whisper : son
        exécutant reste la brique (`loaded_by`), jamais le backend — la même règle que
        `backend_missing`."""
        from wama.common.backends.manager import backend_for_model
        from wama.common.backends.whisper_backend import WhisperBackend
        runtime = {'engine': 'faster-whisper', 'loaded_by': 'wama.common.utils.spoken_language'}
        self.assertIsNone(backend_for_model(_line('huggingface:Systran/faster-whisper-tiny',
                                                  {'runtime': runtime})))
        # Contre-épreuve : une ligne sans `loaded_by` que le backend liste va au backend du moteur
        # (porteur à `model_key`, le champ que lit la porte : le moteur est partagé, la liste
        # départage — règle 2 de `resolve_entry`).
        from types import SimpleNamespace
        self.assertIs(WhisperBackend, backend_for_model(SimpleNamespace(
            model_key='transcriber:whisper', capabilities={},
            composition={'runtime': {'engine': 'faster-whisper'}})))

    def test_the_backend_inventory_reads_the_same_rule(self):
        """`app_backend_entries` est la lecture SANS import de `backend_for_model` : une ligne
        `loaded_by` n'y fait pas apparaître le backend de son moteur. Contre-épreuve : la même
        ligne sans `loaded_by`, sous une autre source, l'y fait apparaître."""
        from wama.common.services.backend_inventory import app_backend_entries
        from wama.model_manager.models import AIModel
        for source, runtime in (('loaderprobe', {'engine': 'faster-whisper',
                                                 'loaded_by': 'wama.common.utils.spoken_language'}),
                                ('backendprobe', {'engine': 'faster-whisper'})):
            # `whisper` : l'identifiant que `WhisperBackend` liste — `faster-whisper` est partagé
            # (règle 2 de `resolve_entry`).
            AIModel.objects.create(model_key=f'{source}:whisper', name='whisper',
                                   model_type='speech', source=source,
                                   composition={'runtime': runtime})
        self.assertEqual([], app_backend_entries('loaderprobe'))
        self.assertEqual(['wama.common.backends.whisper_backend'],
                         [e.module for e in app_backend_entries('backendprobe')])

    #: A declared anatomy — what the `backend` role reads the weights by (`component_paths`).
    ANATOMY = [{'role': 'model', 'pattern': 'model.safetensors'}]

    def _row(self, key, runtime, source='mediapipe_models', components=None):
        from wama.model_manager.models import AIModel
        composition = {'runtime': runtime, **({'components': components} if components else {})}
        return AIModel.objects.create(model_key=key, name=key, model_type='vision', source=source,
                                      is_downloaded=True, composition=composition)

    def test_the_assistant_does_not_send_a_loader_to_write_a_manifest(self):
        """Le reconnaisseur de gestes n'a délibérément aucun moteur Python : l'outil de
        l'assistant disait « aucun moteur DÉCLARÉ » et proposait d'écrire son manifeste.
        Contre-épreuve : la même ligne sans `loaded_by` reçoit ce conseil."""
        from wama.tool_api import plan_model_integration
        self._row('mediapipe_models:loader', {'loaded_by': 'wama.common.scene_views'})
        self._row('mediapipe_models:bare', {})
        plan = plan_model_integration(None, 'mediapipe_models:loader')
        self.assertEqual('wama.common.scene_views', plan['state']['loaded_by'])
        self.assertIn('chargé par wama.common.scene_views', plan['next_step'])
        self.assertIsNone(plan['human_gesture'])
        self.assertIn('aucun moteur', plan_model_integration(None, 'mediapipe_models:bare')['next_step'])

    def test_classes_the_installed_transformers_lacks_stop_the_route_and_say_why(self):
        """2026-12-06, PP-DocLayoutV3 : `PPDocLayoutV3ForObjectDetection`, absente du transformers du
        venv. La route disait « aucun moteur DÉCLARÉ » et relançait le rôle `model`, qui retirait le
        moteur pour la même raison. Contre-épreuves : du code distant, ou une classe que transformers
        porte, gardent le rôle `model`."""
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest import mock

        from wama.model_manager.services import route_run
        from wama.tool_api import plan_model_integration
        # The published release is measured too (2026-12-09): here it defines nothing.
        nothing = mock.patch('wama.model_manager.services.library_updates.classes_update_known',
                             return_value={'release': '9.9.0', 'defines': False, 'marks': {},
                                           'due': False})
        nothing.start()
        self.addCleanup(nothing.stop)
        cases = (('missing', {'architectures': ['SomethingNoTransformersHas']}, 'environment'),
                 ('remote', {'architectures': ['SomethingNoTransformersHas'], 'auto_map': {'a': 'b'}},
                  'role'),
                 ('known', {'architectures': ['BertModel']}, 'role'))
        for name, config, do in cases:
            with self.subTest(name), TemporaryDirectory() as d:
                rev = Path(d) / 'snapshots' / 'abc'
                rev.mkdir(parents=True)
                (rev / 'config.json').write_text(json.dumps(config), encoding='utf-8')
                (rev / 'model.safetensors').write_bytes(b'\x00')
                row = self._row(f'huggingface:Probe/{name}', {}, source='huggingface')
                row.local_path = d
                row.save(update_fields=['local_path'])
                plan = plan_model_integration(None, row.model_key)
                self.assertEqual(do, plan['action']['do'])
                if do == 'environment':
                    # 2026-12-07: every execution environment is read, none carries the class.
                    self.assertIn("aucun transformers d'un environnement d'exécution",
                                  plan['next_step'])
                    self.assertIn('SomethingNoTransformersHas', plan['next_step'])
                    self.assertIn('transformers 9.9.0) ne les définit pas', plan['next_step'])
                    run = mock.Mock(history=[], requested_by=None)
                    move, said = route_run.next_move(run, plan)
                    self.assertEqual(route_run.STOP, move)
                    # cause, then remedy, said once (the stop message repeated it)
                    self.assertEqual(1, said.count('backend dédié'), said)
                else:
                    self.assertIn('aucun moteur DÉCLARÉ', plan['next_step'])

    def test_a_published_release_that_defines_the_classes_is_proposed_by_the_route(self):
        """2026-12-09, cohere-transcribe-2.0: no environment carried
        `CohereAsrV2ForConditionalGeneration`, transformers 5.27.0 (published the day before) did —
        the route stopped and the assistant looked it up on the web. The release is measured and its
        update, simulated as the weekly scan does, is the decision the route waits for: applied when
        it enters alone, its constraints sought when it would move packages, an environment of its
        own when it breaks. Counter-proof: a release that defines nothing leaves the stop.
        The plan only READS what was measured: it is computed in a web request (the model's fiche),
        where a wheel download and a pip simulation would outlast the server's timeout — what is
        left to measure goes to a background task, and the route waits for it."""
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest import mock

        from wama.model_manager.services import route_run
        from wama.tool_api import plan_model_integration
        never = mock.patch('wama.model_manager.services.library_updates.update_for_classes',
                           side_effect=AssertionError('the plan measured in the request'))
        never.start()
        self.addCleanup(never.stop)
        mark = {'from': '5.22.2', 'to': '5.27.0', 'note': 'elle déplacerait huggingface_hub'}
        cases = (('clean', {'defines': True, 'marks': {'transformers': {**mark, 'verdict': 'clean'}}},
                  'decide', 'library_update', route_run.WAIT, "applique la mise à jour"),
                 ('moves', {'defines': True, 'marks': {'transformers': {**mark, 'verdict': 'moves'}}},
                  'decide', 'library_settle', route_run.WAIT, 'cherche les contraintes'),
                 # 2026-12-28 : contraintes cherchées sans issue, la route redemandait la même recherche ;
                 # elle lance la mesure d'un environnement à part, que le rôle propose.
                 ('settled', {'defines': True, 'marks': {'transformers': {
                     **mark, 'verdict': 'moves', 'settled': {'note': 'ni no_deps ni versions figées'}}}},
                  'role', None, route_run.LAUNCH, 'rôle « librarian »'),
                 # 2026-12-29 : the library lives in two environments ; the search already made in one of
                 # them is enough, the route asks no second one of the administrator.
                 ('settled elsewhere', {'defines': True, 'marks': {
                     'main': {**mark, 'verdict': 'moves'},
                     'transformers': {**mark, 'verdict': 'moves', 'settled': {'note': 'rien'}}}},
                  'role', None, route_run.LAUNCH, 'rôle « librarian »'),
                 ('breaks', {'defines': True, 'marks': {'transformers': {**mark, 'verdict': 'breaks'}}},
                  'role', None, route_run.LAUNCH, 'rôle « librarian »'),
                 ('absent', {'defines': False, 'marks': {}},
                  'environment', None, route_run.STOP, 'environnement à part'),
                 ('measuring', {'defines': None, 'marks': {}, 'due': True},
                  'wait', 'release_measure', route_run.WAIT, 'attend la mesure'))
        for name, offer, do, what, move, said in cases:
            with self.subTest(name), TemporaryDirectory() as d, mock.patch(
                    'wama.model_manager.services.library_updates.classes_update_known',
                    return_value={'release': '5.27.0', 'due': False, **offer}) as offered, \
                    mock.patch('wama.model_manager.services.library_updates.request_classes_measure',
                               return_value=True) as asked:
                rev = Path(d) / 'snapshots' / 'abc'
                rev.mkdir(parents=True)
                (rev / 'config.json').write_text(json.dumps(
                    {'architectures': ['SomethingNoTransformersHas']}), encoding='utf-8')
                (rev / 'model.safetensors').write_bytes(b'\x00')
                row = self._row(f'huggingface:Probe/release-{name}', {}, source='huggingface')
                row.local_path = d
                row.save(update_fields=['local_path'])
                plan = plan_model_integration(None, row.model_key)
                offered.assert_called_once_with('transformers', ['SomethingNoTransformersHas'])
                self.assertEqual(name == 'measuring', asked.called)
                self.assertEqual((do, what), (plan['action']['do'], plan['action'].get('what')))
                if what and do == 'decide':
                    self.assertEqual(('transformers', 'transformers', '5.27.0'),
                                     tuple(plan['action'][k] for k in ('library', 'environment',
                                                                      'version')))
                if do == 'role':
                    self.assertEqual({'dist': 'transformers', 'version': '5.27.0', 'apart': True},
                                     plan['action']['args'])
                run = mock.Mock(history=[], requested_by=None)
                self.assertEqual(move, route_run.next_move(run, plan)[0])
                self.assertIn(said, route_run.next_move(run, plan)[1])
                # Proposée à part puis validée, la version ATTEND un administrateur, quoi que disent
                # les marques de la mise à jour.
                for state, what, awaited in (('proposed', 'library', 'Valide la proposition'),
                                             ('declared', 'library_environment', 'installe « transformers »')):
                    with mock.patch('wama.model_manager.services.library_updates.apart_state',
                                    return_value=(state, 'transformers_2', '5.27.0')):
                        plan = plan_model_integration(None, row.model_key)
                    self.assertEqual(('decide', what), (plan['action']['do'], plan['action']['what']))
                    self.assertEqual(route_run.WAIT, route_run.next_move(run, plan)[0])
                    self.assertIn(awaited, route_run.next_move(run, plan)[1])

    def test_a_missing_library_of_a_loader_gets_the_library_gesture(self):
        """Sans backend, « installer les paquets du backend » n'a pas de sens : le geste est celui
        de la librairie (`plan_library_integration`)."""
        from unittest import mock
        from wama.tool_api import plan_model_integration
        self._row('pytorch_download:loader', {'engine': 'lpips',
                                              'loaded_by': 'wama.model_manager.services.bench'},
                  source='pytorch_download')
        absent = {'dist': 'lpips', 'seeded_in_corpus': True, 'installed_version': None,
                  'in_registry': True}
        with mock.patch('wama.tool_api._etat_librairie', lambda dist: dict(absent, dist=dist)):
            plan = plan_model_integration(None, 'pytorch_download:loader')
        self.assertIn('runtime absent : lpips', plan['next_step'])
        self.assertEqual('manage.py install_library lpips --allow --apply', plan['human_gesture'])

    def test_an_engine_without_backend_is_sent_to_the_backend_role(self):
        """2026-11-07 (ACE-Step) : le geste disait « écrire le backend » — l'assistant aurait écrit
        à la main ce que le rôle `backend` écrit et propose à la validation."""
        from wama.tool_api import plan_model_integration
        # `graphlib` : un moteur dont la librairie est là, et qu'aucun backend ne porte.
        self._row('unservedprobe:m', {'engine': 'graphlib'}, source='unservedprobe',
                  components=self.ANATOMY)
        plan = plan_model_integration(None, 'unservedprobe:m')
        self.assertIn('rôle `backend`', plan['human_gesture'])
        self.assertIn('--catalog unservedprobe:m', plan['human_gesture'])
        self.assertEqual(('role', 'backend'), (plan['action']['do'], plan['action']['role']))

    def test_an_engine_without_backend_nor_anatomy_is_sent_to_the_model_role_first(self):
        """2026-12-09 (VibeVoice-ASR-HF) : the install posed the engine from the repo's card, the
        route counted the anatomy done and sent to role `backend` — which refuses a model without
        `composition.components` (it reads the weights by `component_paths`) ; the followed route
        stopped there. The anatomy comes first, and the route says it is left. Counter-proof : the
        same model with its components goes to role `backend` (test above)."""
        from wama import tool_api
        self._row('unservedprobe:bare-engine', {'engine': 'graphlib'}, source='unservedprobe')
        plan = tool_api.plan_model_integration(None, 'unservedprobe:bare-engine')
        self.assertEqual(('role', 'model'), (plan['action']['do'], plan['action']['role']))
        self.assertIn('run_model_manifest.py', plan['human_gesture'])
        anatomy = next(step for step in plan['route'] if step['key'] == 'anatomy')
        self.assertEqual((False, 'moteur « graphlib », composants non déclarés'),
                         (anatomy['done'], anatomy['detail']))
        self.assertEqual(dict(tool_api.MODEL_ROUTE)['anatomy'], plan['remaining'][0])

    def test_the_library_of_an_engine_without_backend_comes_before_its_backend(self):
        """2026-12-04 : the plan sent to the `backend` role while the library of the engine was not
        there — the role writes on the code of that library and plays its trial with it. Unknown : the
        role that proposes it ; known : its install ; proposed : the administrator's decision."""
        from types import SimpleNamespace
        from unittest import mock
        from wama.common.models import Library
        from wama.tool_api import MODEL_ROUTE, plan_model_integration
        labels = dict(MODEL_ROUTE)
        self._row('unservedprobe:m', {'engine': 'unserved_probe_engine'}, source='unservedprobe',
                  components=self.ANATOMY)

        def action():
            plan = plan_model_integration(None, 'unservedprobe:m')
            self.assertEqual(labels['library'], plan['remaining'][0], 'the step shown left has its gesture')
            return plan['action']
        self.assertEqual({'do': 'role', 'role': 'librarian',
                          'args': {'dist': 'unserved_probe_engine'}, 'retry': False}, action())
        waiting = SimpleNamespace(key='unserved-probe-engine')
        for errors, expected in (([], 'decide'), (['sans version'], 'role')):
            with mock.patch('wama.common.manifests.proposals.pending', return_value=[waiting]),                     mock.patch('wama.common.manifests.proposals.plan', return_value={'errors': errors}):
                self.assertEqual(expected, action()['do'])
        library = Library.objects.create(key='unserved-probe-engine')
        self.assertEqual({'do': 'install_library', 'library': 'unserved-probe-engine'}, action())
        Library.objects.filter(pk=library.pk).update(is_installed=True)
        self.assertEqual('backend', plan_model_integration(None, 'unservedprobe:m')['action']['role'])

    def test_an_engine_whose_backend_does_not_name_the_model_joins_that_backend(self):
        """2026-11-17 (Fluid Speech) : sous le moteur `nemo`, la transcription a UN backend, qui ne
        sert que les modèles qu'il nomme — le rôle `backend` en aurait écrit un SECOND. Le geste est
        d'ajouter le modèle à son `SUPPORTED_MODELS`. Contre-épreuve : un modèle qu'il nomme n'a
        rien à faire."""
        from wama.model_manager.models import AIModel
        from wama.tool_api import plan_model_integration
        for key in ('huggingface:Probe/unnamed-nemo', 'huggingface:FluidVoice-Labs/fluid-speech-pro'):
            AIModel.objects.update_or_create(model_key=key, defaults=dict(
                name=key, model_type='speech', source='huggingface', is_downloaded=True,
                composition={'runtime': {'engine': 'nemo'}}, capabilities={'task': 'transcription'}))
        plan = plan_model_integration(None, 'huggingface:Probe/unnamed-nemo')
        self.assertIn('déjà servi par NemoASRBackend', plan['next_step'])
        self.assertIn('SUPPORTED_MODELS de NemoASRBackend', plan['human_gesture'])
        self.assertNotIn('--catalog', plan['human_gesture'], 'never the role that writes a new module')
        self.assertIsNone(plan_model_integration(None, 'huggingface:FluidVoice-Labs/fluid-speech-pro')['human_gesture'])

    def test_a_waiting_proposal_is_the_next_step_on_the_route(self):
        """2026-11-07 (ACE-Step) : le plan ignorait la file — il renvoyait au rôle déjà joué, sans
        dire que « Valider » refuserait sa proposition. Refusée : relancer le rôle ; acceptable :
        la décision d'un administrateur ; un backend proposé attend de même."""
        from unittest import mock
        from wama.tool_api import plan_model_integration
        self._row('unservedprobe:w', {}, source='unservedprobe')
        refused = {'manifest': {'refused': ['anatomie incomplète : 1 poids (te/model.safetensors)']}}
        with mock.patch('wama.tool_api._awaiting_decision', return_value=refused):
            plan = plan_model_integration(None, 'unservedprobe:w')
        self.assertIn('REFUSERAIT : anatomie incomplète', plan['next_step'])
        self.assertIn('relancer le rôle `model`', plan['human_gesture'])
        with mock.patch('wama.tool_api._awaiting_decision', return_value={'manifest': {'refused': []}}):
            self.assertIn('administrateur', plan_model_integration(None, 'unservedprobe:w')['human_gesture'])
        self._row('unservedprobe:b', {'engine': 'unserved_probe_engine'}, source='unservedprobe')
        with mock.patch('wama.tool_api._awaiting_decision', return_value={'backend': {'backend_x.json': []}}):
            plan = plan_model_integration(None, 'unservedprobe:b')
        self.assertIn('backend_x.json', plan['next_step'])
        self.assertIn('administrateur', plan['human_gesture'])
        # Un backend que « Valider » refuserait (2026-11-08, ACE-Step) : relancer le rôle.
        with mock.patch('wama.tool_api._awaiting_decision',
                        return_value={'backend': {'backend_x.json': ['SUPPORTED_MODELS absent']}}):
            plan = plan_model_integration(None, 'unservedprobe:b')
        self.assertIn('REFUSERAIT : SUPPORTED_MODELS absent', plan['next_step'])
        self.assertIn('relancer le rôle `backend`', plan['human_gesture'])

    def test_the_plan_says_the_whole_route_and_not_the_next_step_alone(self):
        """2026-12-03 (Voice Isolator) : « Installer » said « done » for a model that still needed
        its manifest, its library, its backend and an app, and each step passed announced only the
        next one. The plan carries every step of `MODEL_ROUTE` with its state ; `remaining` names
        those measured NOT done — never one that cannot be measured yet (None)."""
        from unittest import mock
        from wama import tool_api
        keys = [key for key, _label in tool_api.MODEL_ROUTE]
        labels = dict(tool_api.MODEL_ROUTE)
        # No engine declared : the anatomy is the first thing left, the rest is not measured yet.
        self._row('unservedprobe:bare', {}, source='unservedprobe')
        plan = tool_api.plan_model_integration(None, 'unservedprobe:bare')
        self.assertEqual(keys, [step['key'] for step in plan['route']])
        state = {step['key']: step['done'] for step in plan['route']}
        self.assertEqual((True, False, None, None, None),
                         tuple(state[k] for k in ('weights', 'anatomy', 'library', 'backend', 'trial')))
        self.assertEqual([labels['anatomy']], plan['remaining'])
        # An engine nothing serves : the backend is left, and a library known under the engine's
        # name and not installed is left too.
        self._row('unservedprobe:m', {'engine': 'unserved_probe_engine'}, source='unservedprobe',
                  components=self.ANATOMY)
        absent = {'seeded_in_corpus': True, 'installed_version': None, 'in_registry': True}
        with mock.patch('wama.tool_api._etat_librairie', lambda dist: dict(absent, dist=dist)):
            plan = tool_api.plan_model_integration(None, 'unservedprobe:m')
        self.assertEqual([labels['library'], labels['backend']], plan['remaining'])
        # A model a brick loads has no backend of its own : neither step is ever « left ».
        self._row('mediapipe_models:loader', {'loaded_by': 'wama.common.scene_views'})
        plan = tool_api.plan_model_integration(None, 'mediapipe_models:loader')
        state = {step['key']: step for step in plan['route']}
        self.assertEqual([], plan['remaining'])
        self.assertIn('sans objet', state['backend']['detail'])
        self.assertIsNone(state['app']['done'], 'the selects alone never condemn a brick model')

    def test_the_card_of_a_model_reads_its_route_where_the_plan_reads_it(self):
        """2026-12-03 : what was left of a model's route was said at the end of an install and
        after a « Valider », then left the screen. Its card reads it when opened — the plan, no
        second reading ; an account that does not read the queue of proposals is turned away."""
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from wama.accounts.permissions import set_account_tier
        self._row('unservedprobe:card', {'engine': 'graphlib'}, source='unservedprobe',
                  components=self.ANATOMY)
        admin = get_user_model().objects.create_user('route_card_admin', password='x')
        set_account_tier(admin, 'admin')
        plain = get_user_model().objects.create_user('route_card_plain', password='x')
        url = reverse('model_manager:api_model_route') + '?model_id=unservedprobe:card'
        self.client.force_login(admin)
        body = self.client.get(url).json()
        from wama import tool_api
        self.assertEqual([key for key, _label in tool_api.MODEL_ROUTE],
                         [step['key'] for step in body['route']])
        self.assertIn(dict(tool_api.MODEL_ROUTE)['backend'], body['remaining'])
        self.assertIn('rôle `backend`', body['human_gesture'])
        self.client.force_login(plain)
        self.assertNotEqual(200, self.client.get(url).status_code)

    def test_packages_a_backend_misnames_leave_the_backend_due_and_not_the_library(self):
        """2026-12-03 (Voice Isolator) : the validated backend named the DISTRIBUTION in
        `REQUIRED_PACKAGES`, so its packages did not import — and the route said « library : left »
        of a library that was installed. Installed, the step due is the BACKEND ; not installed,
        it is the library."""
        from unittest import mock
        from wama import tool_api
        labels = dict(tool_api.MODEL_ROUTE)
        self._row('huggingface:FluidVoice-Labs/fluid-speech-pro', {'engine': 'nemo'},
                  source='huggingface')
        for version, left in (('1.0.0', labels['backend']), (None, labels['library'])):
            state = {'dist': 'nemo', 'seeded_in_corpus': True, 'in_registry': True,
                     'installed_version': version}
            with mock.patch('wama.common.backends.manager.engine_missing_packages',
                            return_value=['nemo-toolkit']), \
                    mock.patch('wama.common.backends.manager.known_engines', return_value=set()), \
                    mock.patch('wama.tool_api._etat_librairie', return_value=state), \
                    mock.patch('wama.common.services.backend_proposals.applied', return_value=None):
                plan = tool_api.plan_model_integration(
                    None, 'huggingface:FluidVoice-Labs/fluid-speech-pro')
            self.assertEqual([left], plan['remaining'], (version, plan['route']))
            # Every step shown « left » has its gesture : a misnamed package with the library
            # installed sent to the library route, which had nothing to say (an empty gesture).
            self.assertTrue(plan['human_gesture'], (version, plan))
            self.assertFalse(plan['usable'])
            if version:
                self.assertIn('rôle `backend`', plan['human_gesture'])

    def test_a_backend_validated_without_running_stays_on_the_route(self):
        """The faulty backend of Voice Isolator had been validated WITHOUT its trial ever running
        (no smoke for its contract) and nothing said so afterwards. The trial of the validated
        proposal is a step of the route : not played, or failed, it is left."""
        from unittest import mock
        from wama import tool_api
        self._row('huggingface:FluidVoice-Labs/fluid-speech-pro', {'engine': 'nemo'},
                  source='huggingface')
        label = dict(tool_api.MODEL_ROUTE)['trial']
        for smoke, left in (({'ran': True, 'ok': False, 'error': 'TypeError'}, True),
                            ({'ran': True, 'ok': True}, False)):
            with mock.patch('wama.common.services.backend_proposals.applied',
                            return_value={'smoke': smoke}):
                plan = tool_api.plan_model_integration(
                    None, 'huggingface:FluidVoice-Labs/fluid-speech-pro')
            self.assertEqual(left, label in plan['remaining'], (smoke, plan['remaining']))
        # A trial that could NOT run is neither done nor due : not measured, and SAID — counted
        # « due » without a gesture, the card showed a step ✗ beside « nothing is left ».
        for smoke in ({'ran': False, 'reason': 'pas de smoke pour le contrat'}, None):
            with mock.patch('wama.common.services.backend_proposals.applied',
                            return_value={'smoke': smoke}):
                plan = tool_api.plan_model_integration(
                    None, 'huggingface:FluidVoice-Labs/fluid-speech-pro')
            trial = next(step for step in plan['route'] if step['key'] == 'trial')
            self.assertIsNone(trial['done'], smoke)
            self.assertIn('validé SANS exécution', trial['detail'])
            self.assertNotIn(label, plan['remaining'])
        with mock.patch('wama.common.services.backend_proposals.applied', return_value=None):
            plan = tool_api.plan_model_integration(
                None, 'huggingface:FluidVoice-Labs/fluid-speech-pro')
        self.assertNotIn(label, plan['remaining'],
                         'counter-proof: a backend written outside the route has no trial on record')

    def test_a_trial_due_sends_back_to_the_role_and_one_that_cannot_run_does_not(self):
        """The verdict of « Valider » (`backend_proposals.trial_refusal`) is the one the route
        reads : a served model whose backend FAILED its trial, or passed the trial of before, is
        sent back to role `backend` — its proposal replaces the backend in place. A trial that
        could not run stays due without a gesture : replaying the role would change nothing."""
        from unittest import mock
        from wama import tool_api
        key = 'huggingface:FluidVoice-Labs/fluid-speech-pro'
        from wama.model_manager.models import AIModel
        AIModel.objects.update_or_create(model_key=key, defaults=dict(
            name=key, model_type='speech', source='huggingface', is_downloaded=True,
            composition={'runtime': {'engine': 'nemo'}}, capabilities={'task': 'transcription'}))
        for trial, sent_back in (({'ran': True, 'ok': False, 'error': 'boom'}, True),
                                 ({'ran': False, 'reason': 'corpus absent'}, False),
                                 ({'ran': True, 'ok': True}, False)):
            with mock.patch('wama.common.services.backend_proposals.applied',
                            return_value={'smoke': trial}):
                plan = tool_api.plan_model_integration(None, key)
            with self.subTest(trial=trial):
                self.assertEqual(sent_back, 'rôle `backend`' in (plan['human_gesture'] or ''), plan)
                # Its engine serves it : a trial to replay is due, the model is USABLE all the
                # same — its readers no longer say « not usable yet » of a model that runs.
                self.assertTrue(plan['usable'], plan)
                if sent_back:
                    self.assertIn('reste dû', plan['next_step'])
        from wama.model_manager.services import install_history, model_installer
        with mock.patch('wama.common.services.backend_proposals.applied',
                        return_value={'smoke': {'ran': True, 'ok': False, 'error': 'boom'}}):
            steps = model_installer.integration_steps([key])
        self.assertEqual([True], [step['usable'] for step in steps])
        said = install_history.integration_text({'integration': steps})
        self.assertIn('est utilisable ; il reste', said)
        self.assertNotIn("n'est pas encore utilisable", said)

    def test_the_route_reads_the_queue_itself(self):
        """La lecture de la file, sans doublure : une proposition refusée du magasin y est vue."""
        from unittest import mock
        from wama.common.manifests import proposals
        from wama.common.manifests.builtin.model import extract_model
        from wama.tool_api import _awaiting_decision
        self._row('huggingface:Probe/q', {}, source='huggingface')
        manifest = extract_model('huggingface:Probe/q')
        manifest['body']['composition'] = {'components': [{'role': 'm', 'pattern': 'a.safetensors'}],
                                           'runtime': {'engine': 'transformers'}}
        proposals.propose(manifest)
        with mock.patch('wama.model_manager.services.model_installer.anatomy_inventory',
                        return_value=[('a.safetensors', 1), ('te/b.safetensors', 1)]):
            waiting = _awaiting_decision('huggingface:Probe/q')
        self.assertEqual(1, len(waiting['manifest']['refused']), waiting)
        self.assertIn('te/b.safetensors', waiting['manifest']['refused'][0])
        self.assertEqual({}, _awaiting_decision('unservedprobe:w-none'))

    def test_a_model_loaded_by_a_module_is_not_condemned(self):
        from wama.common.backends.manager import backend_missing
        line = _line('pytorch_download:lpips-alexnet',
                     {'runtime': {'loaded_by': 'wama.model_manager.services.bench'}})
        self.assertIsNone(backend_missing(line))
        # Contre-épreuve : la même ligne sans sa déclaration n'a aucune route.
        self.assertIsNotNone(backend_missing(_line('pytorch_download:lpips-alexnet')))

    def test_the_disk_does_not_give_an_engine_to_a_declared_loader(self):
        """Un snapshot diffusers sur le disque : sans `loaded_by`, la passe en dériverait le moteur
        (contre-épreuve sur la ligne voisine, identique mais sans déclaration)."""
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'model_index.json').write_text(json.dumps({'_class_name': 'X'}))
            r = _registry()
            for key, runtime in (('huggingface:o/declared', {'loaded_by': 'wama.common.tts.service'}),
                                 ('huggingface:o/bare', {})):
                line = _line(key, {'runtime': runtime} if runtime else {})
                line.extra_info = {'path': folder}
                r._models[key] = line
            r._overlay_engines_derived_from_disk()
        self.assertNotIn('engine', r._models['huggingface:o/declared'].composition['runtime'])
        self.assertEqual('diffusers',
                         r._models['huggingface:o/bare'].composition['runtime']['engine'])

    def test_the_manifest_accepts_a_loader_or_an_engine_but_not_an_empty_runtime(self):
        from wama.common.manifests.builtin.model import _validate_composition
        self.assertEqual([], _validate_composition({'runtime': {'loaded_by': 'wama.common.tts.service'}}))
        self.assertEqual([], _validate_composition({'runtime': {'engine': 'audio-cpp',
                                                                'family': 'minimax_music3'}}))
        self.assertTrue(_validate_composition({'runtime': {}}))


class EngineNamedByItsBackendTest(TestCase):

    def test_the_inventory_reads_the_catalogue_keys_listed_by_a_backend(self):
        from wama.common.services.backend_inventory import resolvable_entries
        pyannote = [e for e in resolvable_entries() if e.name == 'PyannoteDiarizerBackend']
        self.assertEqual(1, len(pyannote))
        self.assertIn(PYANNOTE, pyannote[0].served_keys)
        self.assertEqual('pyannote', pyannote[0].engine)

    def test_a_line_without_engine_receives_the_engine_of_the_backend_that_names_it(self):
        r = _registry()
        r._models[PYANNOTE] = _line(PYANNOTE)
        r._overlay_engines_named_by_backends()
        self.assertEqual('pyannote', r._models[PYANNOTE].composition['runtime']['engine'])

    def test_a_declared_engine_is_never_replaced(self):
        """Contre-épreuve : la passe ne comble que le vide."""
        r = _registry()
        r._models[PYANNOTE] = _line(PYANNOTE, {'runtime': {'engine': 'autre'}})
        r._overlay_engines_named_by_backends()
        self.assertEqual('autre', r._models[PYANNOTE].composition['runtime']['engine'])
