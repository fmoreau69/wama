"""§17ter trou 4 — image → objet 3D : ce qui s'atteste SANS GPU.

La déclaration (spec de fonction, ses ports, son `impl`), le lien modèle ↔ moteur (catalogue →
`backend_for_key` → `TripoSRBackend`), le contrat du backend, le routage Celery, et le geste
neuf de l'exécuteur : une fonction app-bound reçoit les FICHIERS de l'amont par port, sans
jamais recevoir ce que sa tâche n'accepte pas. L'inférence a été jouée le 2026-12-27 ; ce qu'elle
a montré (l'objet couché, ses faces retournées) est gardé ici sur un volume calculé.
"""
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings


def fake_impl(image, user_id, resolution=256):
    """Une `impl` sans Celery : rend ce qu'elle a reçu (le contrat, pas le calcul)."""
    return {'image': image, 'user_id': user_id, 'resolution': resolution}


class LaFonctionEstDeclareeTest(TestCase):
    def setUp(self):
        from wama.common.catalog import function_catalog as fc
        fc.load_all()
        self.fc = fc

    def test_studio_image_to_3d_est_au_catalogue_avec_ses_ports(self):
        """⚠ Les DEUX ports parlent NATURE média (2026-09-17) : une image entre, un objet 3d
        sort. La sortie a porté `DataType.OBJECT_3D` quatre jours — un jumeau du même objet
        dans la taxonomie Data, retiré sur décision de Fabien."""
        from wama.common.catalog.data_types import known_types
        spec = self.fc.get('studio.image_to_3d')
        self.assertIsNotNone(spec)
        self.assertEqual(spec.binding, self.fc.Binding.APP)
        self.assertEqual([(p.key, p.data_type) for p in spec.inputs], [('image', 'image')])
        self.assertEqual(spec.outputs[0].data_type, '3d')
        self.assertNotIn('object_3d', known_types(),
                         'le jumeau est revenu dans la taxonomie du monde Data')
        self.assertIn('plausible', spec.tags)                  # §17ter : déclaré, pas en mémoire

    def test_son_impl_se_resout_et_exige_l_image_et_l_utilisateur(self):
        from wama.studio.tasks import _impl_callable, app_function_job_kwargs
        spec = self.fc.get('studio.image_to_3d')
        self.assertTrue(hasattr(_impl_callable(spec.impl), 'apply_async'))
        self.assertEqual(set(app_function_job_kwargs(spec.impl)), {'image', 'user_id'})


class LeModeleEtSonMoteurTest(TestCase):
    def test_la_decouverte_declare_TripoSR_avec_son_moteur_et_sa_nature_plausible(self):
        from wama.model_manager.services.model_registry import ModelRegistry
        reg = ModelRegistry()
        reg._models = {}
        reg._discover_image_to_3d_models()
        m = reg._models['huggingface:triposr']
        self.assertEqual(m.composition['runtime']['engine'], 'triposr')
        self.assertEqual(m.capabilities['task'], 'image-to-3d')
        self.assertEqual(m.capabilities['reconstruction'], 'plausible')
        self.assertEqual(m.platform_ref, 'huggingface:stabilityai/TripoSR')

    def test_the_framing_has_one_value_said_by_the_engine_and_read_everywhere(self):
        """2026-12-30 : 0.85 was written in four places. The engine says it, the catalogue shows it under the setting
        left empty, the Studio starts from it — and what was not played is not said played."""
        import os
        import tempfile
        import types

        import trimesh
        from PIL import Image

        from wama.common.backends import image_to_3d_backend as engine
        from wama.common.catalog import function_catalog
        from wama.common.utils.param_schema import own_value, unread_settings
        from wama.model_manager.services.model_registry import ModelRegistry
        reg = ModelRegistry()
        reg._models = {}
        reg._discover_image_to_3d_models()
        function_catalog.load_all()
        caps = reg._models['huggingface:triposr'].capabilities
        setting = {'name': 'foreground_ratio', 'type': 'model_range', 'cap_from': [
            {'field': 'model', 'capability': 'params', 'mode': 'reads', 'param': 'foreground_ratio'},
            {'field': 'model', 'capability': 'recommended_foreground_ratio', 'mode': 'recommended'}]}
        self.assertEqual(engine.FOREGROUND_RATIO, own_value(setting, caps))
        self.assertEqual(set(), unread_settings([setting], caps))
        self.assertEqual(engine.FOREGROUND_RATIO, function_catalog.get('studio.image_to_3d').defaults()['foreground_ratio'])

        framed = []
        torch = types.SimpleNamespace(no_grad=mock.MagicMock())
        utils = types.SimpleNamespace(resize_foreground=lambda image, ratio: framed.append(ratio) or image)
        backend = engine.TripoSRBackend()
        backend._model = mock.MagicMock()
        backend._model.extract_mesh.return_value = [trimesh.creation.box()]
        real_import = __import__
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict('sys.modules', {'torch': torch}), \
                mock.patch('builtins.__import__',
                           side_effect=lambda name, *a, **k: utils if name == 'tsr.utils' else real_import(name, *a, **k)):
            for mode, asked, played in (('RGBA', None, engine.FOREGROUND_RATIO), ('RGBA', 0.9, 0.9), ('RGB', 0.9, None)):
                with self.subTest(mode=mode, asked=asked):
                    framed.clear()
                    photo = os.path.join(folder, f'{mode}.png')
                    Image.new(mode, (8, 8)).save(photo)
                    made = backend.reconstruct_object(photo, os.path.join(folder, 'x.glb'), foreground_ratio=asked)
                    self.assertEqual(played, made['employed']['foreground_ratio'])
                    self.assertEqual([played] if played else [], framed)

    def test_the_fineness_left_empty_is_the_one_of_each_model(self):
        """2026-12-30: the slider said 256 for every model, and TRELLIS.2 (512 to 1536) would have been played at its
        coarsest. Each model of the task that reads the setting says its own and its bounds; its engine, asked nothing,
        plays what the catalogue shows."""
        import importlib
        import json
        import sys
        from pathlib import Path

        from django.conf import settings

        from wama.common.catalog import function_catalog
        from wama.common.services.backend_inventory import contract_engines
        from wama.common.utils.param_schema import own_value
        from wama.model_manager.services.model_registry import ModelRegistry
        reg = ModelRegistry()
        reg._models, reg.discovery_errors = {}, []
        reg._discover_image_to_3d_models()
        self.assertEqual([], reg.discovery_errors)
        function_catalog.load_all()
        self.assertIsNone(function_catalog.get('studio.image_to_3d').defaults()['resolution'])
        draft = json.loads((Path(settings.BASE_DIR) / 'manifests/app_drafts/modeler.json').read_text(encoding='utf-8'))
        found, left = [], [draft]
        while left:
            node = left.pop()
            if isinstance(node, dict) and node.get('name') == 'resolution' and node.get('cap_from'):
                found.append(node)
            left.extend(node.values() if isinstance(node, dict) else node if isinstance(node, list) else ())
        (setting,) = found
        engines = contract_engines('image-to-3d')
        for key, info in reg._models.items():
            caps = info.capabilities
            if 'resolution' not in caps['params']:
                continue
            with self.subTest(model=key):
                module, _name = engines[info.composition['runtime']['engine']]
                importlib.import_module(module)
                self.assertEqual(sys.modules[module].RESOLUTION, own_value(setting, caps))
                self.assertTrue(setting['min'] <= caps.get('min_mesh_resolution', setting['min'])
                                <= own_value(setting, caps) <= caps['max_mesh_resolution'] <= setting['max'])

    def test_le_moteur_triposr_est_pilote_par_le_backend_sous_contrat(self):
        from wama.common.backends.base import BaseModelBackend
        from wama.common.backends.image_to_3d_backend import TripoSRBackend
        from wama.common.backends.manager import backend_for_engine
        self.assertIs(backend_for_engine('triposr'), TripoSRBackend)
        self.assertTrue(issubclass(TripoSRBackend, BaseModelBackend))
        self.assertEqual(TripoSRBackend.ENGINE, 'triposr')
        self.assertFalse(TripoSRBackend.supports_cloning)
        self.assertGreater(TripoSRBackend.recommended_vram_gb, 0)

    def test_la_cle_de_catalogue_resout_le_backend(self):
        from wama.common.backends.image_to_3d_backend import TripoSRBackend
        from wama.common.backends.manager import backend_for_key
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='huggingface:triposr', name='TripoSR', model_type='vision',
                               source='huggingface', capabilities={'task': 'image-to-3d'},
                               composition={'runtime': {'engine': 'triposr'}})
        self.assertIs(backend_for_key('huggingface:triposr'), TripoSRBackend)

    def test_missing_packages_nomme_le_code_vendorise_quand_il_manque(self):
        """Le vendoring fait partie de la disponibilité — un backend qui se croirait prêt sans
        `tsr/` planterait au `load()`, pas au grisage. Depuis le 2026-09-30 c'est le contrat
        commun qui le dit (`BaseModelBackend.VENDORED`), pour tout moteur vendorisé."""
        from django.test import override_settings
        from wama.common.backends import image_to_3d_backend as m
        with override_settings(BACKEND_VENDOR_DIR='/nowhere'):
            missing = m.TripoSRBackend.missing_packages()
        self.assertIn('vendor:triposr (manage.py install_library triposr)', missing)


class TheTaskHasItsContractTest(TestCase):
    """`image_to_3d_base` : ce que tout moteur photo → objet tient, lu sur les déclarations."""

    def test_every_engine_of_the_task_takes_the_other_views_or_says_no(self):
        import importlib
        import inspect

        from wama.common.services.backend_inventory import contract_engines
        objects, places = contract_engines('image-to-3d'), contract_engines('place-reconstruction')
        self.assertIn('triposr', objects)
        self.assertIn('mapanything', places)
        self.assertFalse(set(objects) & set(places), 'an engine that invents never serves a place')
        for engine, (module, name) in {**objects, **places}.items():
            with self.subTest(engine=engine):
                cls = getattr(importlib.import_module(module), name)
                work = cls.reconstruct_place if engine in places else cls.reconstruct_object
                self.assertIn('other_views', inspect.signature(work).parameters)
                photos = ['a.png'] * (cls.MOST_VIEWS + 1)
                self.assertEqual(photos[1:], cls().views('a.png', photos[2:]))
                with mock.patch.object(cls, 'load', side_effect=AssertionError('loaded for nothing')), \
                        self.assertRaisesRegex(ValueError, f'en lit {cls.MOST_VIEWS} au plus'):
                    getattr(cls(), work.__name__)('a.png', 'x.glb', other_views=photos[1:])

    def test_a_backend_outside_the_contract_never_serves_the_task(self):
        from wama.common.backends.image_to_3d_backend import TripoSRBackend
        from wama.common.services.backend_inventory import resolvable_entries, resolve_entry
        entries = [e for e in resolvable_entries() if e.name == TripoSRBackend.__name__]
        self.assertEqual(1, len(entries))
        self.assertIs(entries[0], resolve_entry('triposr', 'triposr', entries, task='image-to-3d'))
        with mock.patch('wama.common.services.backend_inventory._class_lineage',
                        return_value={'BaseModelBackend'}):
            self.assertIsNone(resolve_entry('triposr', 'triposr', entries, task='image-to-3d'))

    def test_the_studio_task_hands_the_photo_and_the_settings_by_their_names(self):
        import os
        import tempfile

        from wama.common.backends.image_to_3d_base import ImageTo3DBackend
        from wama.studio import gpu_tasks
        seen = {}

        class Probe(ImageTo3DBackend):
            ENGINE = 'probe'
            is_loaded = True

            def load(self, model=None):
                return True

            def unload(self):
                seen['unloaded'] = True

            def reconstruct_object(self, work_image, output_path, other_views=None, resolution=256, seed=0,
                                   progress_callback=None):
                seen.update(work_image=work_image, output_path=output_path, resolution=resolution)
                return {'path': output_path, 'employed': {}}

        with tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder), \
                mock.patch('django.contrib.auth.get_user_model'), \
                mock.patch('wama.common.utils.media_paths.resolve_media_file', return_value=('/x.png', 'x.png')), \
                mock.patch('wama.common.utils.auto_model.model_for_task', return_value='huggingface:probe'), \
                mock.patch('wama.common.utils.model_readiness.ensure_installed'), \
                mock.patch('wama.common.backends.manager.backend_for_key', return_value=Probe):
            made = gpu_tasks.image_to_3d_task.run.__func__(mock.MagicMock(), 'x.png', 7, resolution='128')
            self.assertEqual({'work_image': '/x.png', 'output_path': os.path.join(folder, made),
                              'resolution': 128, 'unloaded': True}, seen)
        self.assertTrue(made.endswith('x_3d.glb'))


class TheObjectStandsTest(SimpleTestCase):
    """2026-12-27, first mesh : lying down, faces inside out. Played without the model — a density field we know."""

    def test_the_axes_and_the_faces_of_the_model_reach_the_glb(self):
        import os
        import tempfile

        import numpy as np
        from PIL import Image

        from wama.common.backends.image_to_3d_backend import TripoSRBackend
        if TripoSRBackend.missing_packages():
            self.skipTest('TripoSR is not installed here')
        import torch
        import trimesh
        backend = TripoSRBackend()
        surface = TripoSRBackend.import_vendored('tsr.models.isosurface')
        helper = surface.MarchingCubeHelper(48)
        # The model's own frame : 0.8 tall (z), 0.4 deep (x, the photographed side), 0.2 wide (y), its top cut on +x.
        x, y, z = (helper.grid_vertices - 0.5).T
        inside = (x.abs() < 0.2) & (y.abs() < 0.1) & (z.abs() < 0.4) & ~((z > 0.2) & (x > 0))
        vertices, faces = helper(-(inside.float() - 0.5))
        mesh = trimesh.Trimesh(vertices=vertices.numpy() - 0.5, faces=faces.numpy(), process=False,
                               vertex_colors=np.tile([255, 128, 0, 255], (len(vertices), 1)).astype(np.uint8))
        backend._model = mock.MagicMock()
        backend._model.extract_mesh.return_value = [mesh]
        with tempfile.TemporaryDirectory() as folder:
            photo, made = os.path.join(folder, 'a.png'), os.path.join(folder, 'a.glb')
            Image.new('RGB', (8, 8)).save(photo)
            backend.reconstruct_object(photo, made)
            stood = trimesh.load(made, force='mesh')
        self.assertGreater(stood.volume, 0, 'faces inside out')
        # A GLB holds its vertex colours in linear light : the orange of the screen (128) is written 55, or it is read pale.
        self.assertEqual(stood.visual.vertex_colors[0].tolist(), [255, 55, 0, 255])
        np.testing.assert_allclose(stood.extents, [0.2, 0.8, 0.4], atol=0.05)     # wide, tall, deep
        top = stood.vertices[stood.vertices[:, 1] > 0.3]
        self.assertLess(top[:, 2].max(), 0.05, 'the photographed side faces +Z')
        self.assertTrue(torch.is_tensor(vertices))


class TheObjectIsCutOutTest(TestCase):
    """`studio.cut_out` (2026-12-27) : the described object, alone, before « image → objet 3D »."""

    def _cut(self, masks, **given):
        import os
        import tempfile

        import cv2
        import numpy as np

        from wama.studio import gpu_tasks
        engine = mock.MagicMock()
        engine.object_masks.return_value = masks
        with tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder), \
                mock.patch.object(gpu_tasks, '_owner_of', return_value=None), \
                mock.patch.object(gpu_tasks, '_engine_of', return_value=engine) as draw, \
                mock.patch('wama.common.utils.app_metadata.process_prompt_for', return_value='white car'), \
                mock.patch('wama.common.utils.media_paths.resolve_media_file',
                           return_value=(os.path.join(folder, 'x.png'), 'x.png')):
            cv2.imwrite(os.path.join(folder, 'x.png'), np.full((60, 80, 3), 90, np.uint8))
            made = gpu_tasks.cut_out_task.run.__func__(mock.MagicMock(), 'x.png', 7, **given)
            return cv2.imread(os.path.join(folder, made), cv2.IMREAD_UNCHANGED), made, engine, draw

    def test_the_largest_object_is_kept_on_a_transparent_background(self):
        import numpy as np
        near, far = np.zeros((60, 80), np.uint8), np.zeros((60, 80), np.uint8)
        near[20:50, 10:60], far[2:8, 70:78] = 255, 255
        image, made, engine, draw = self._cut([(far, 0.99), (near, 0.6)], subject='la voiture blanche')
        self.assertTrue(made.endswith('x_cut.png'))
        self.assertEqual(4, image.shape[2])
        self.assertTrue(28 <= image.shape[0] <= 34 and 48 <= image.shape[1] <= 54, image.shape)
        self.assertEqual((0, 255), (image[0, 0, 3], image[15, 25, 3]))
        self.assertEqual('white car', engine.object_masks.call_args.args[1])
        self.assertEqual(('prompt',), draw.call_args.kwargs['consumes'], 'only a model that reads a description')
        engine.unload.assert_called_once()

    def test_nothing_asked_and_nothing_found_are_said(self):
        with self.assertRaisesRegex(ValueError, 'dites quel objet'):
            self._cut([], subject='  ')
        with self.assertRaisesRegex(ValueError, 'white car.*pas été trouvé'):
            self._cut([], subject='la voiture blanche')

    def test_what_it_makes_feeds_the_object_node(self):
        from wama.common.catalog import function_catalog as fc
        fc.load_all()
        cut, build = fc.get('studio.cut_out'), fc.get('studio.image_to_3d')
        self.assertEqual(cut.outputs[0].data_type, build.inputs[0].data_type)


class LeRoutageTest(TestCase):
    def test_les_taches_gpu_du_studio_vont_sur_la_file_gpu_pas_sur_l_orchestrateur(self):
        from django.conf import settings
        routes = settings.CELERY_TASK_ROUTES
        self.assertEqual(routes['wama.studio.gpu_tasks.*']['queue'], 'gpu')
        self.assertEqual(routes['wama.studio.tasks.*']['queue'], 'studio')
        from wama.common.services.resource_governor import APP_TIERS
        self.assertIn('studio', APP_TIERS)


class PhotosBecomeAPlaceTest(TestCase):
    """2026-12-30, `studio.photos_to_place`: what is told without the card, on a room computed here."""

    @staticmethod
    def _camera(right, down, ahead, place=(0, 0, 0)):
        import numpy as np
        standing = np.eye(4)
        standing[:3, 0], standing[:3, 1], standing[:3, 2], standing[:3, 3] = right, down, ahead, place
        return standing

    def test_the_place_stands_even_when_every_photo_looks_down(self):
        import numpy as np

        from wama.common.backends.mapanything_backend import upright
        up = np.array([0, 1.0, 0])                          # the real vertical, in a frame where Y is up
        cameras = []
        for angle in (0, 40, 100):
            a, tilt = np.radians(angle), np.radians(30)     # 30 degrees down, around the room
            right = np.array([np.cos(a), 0, -np.sin(a)])
            flat = np.cross(up, right)
            ahead = np.cos(tilt) * flat - np.sin(tilt) * up
            cameras.append(self._camera(right, np.cross(ahead, right), ahead))
        first = cameras[0][:3, :3].T                          # the model speaks in the frame of the first camera
        turn = upright([np.block([[first @ p[:3, :3], np.zeros((3, 1))], [np.zeros((1, 3)), np.eye(1)]]) for p in cameras])
        self.assertTrue(np.allclose(turn @ first @ up, up, atol=0.02), turn @ first @ up)
        self.assertAlmostEqual(1, np.linalg.det(turn), places=6)
        ahead = turn @ first @ cameras[0][:3, 2]
        self.assertLess(ahead[2], -0.8, 'the first camera looks towards -Z')

    def test_a_sheet_carries_its_photo_the_right_way_and_leaves_the_doubt_open(self):
        import io

        import numpy as np
        import trimesh

        from wama.common.backends.mapanything_backend import sheet_of
        height, width = 9, 13
        x, y = np.meshgrid(np.arange(width, dtype=float), -np.arange(height, dtype=float))
        points, photo = np.stack([x, y, -2 * np.ones_like(x)], -1), np.zeros((height, width, 3))
        photo[:4] = (1, 0, 0)                               # the top of the photo is red
        sure = np.ones((height, width), bool)
        for step, cells in ((1, 96), (4, 6)):
            with self.subTest(step=step):
                sheet = sheet_of(points, sure, photo, step)
                self.assertEqual(2 * cells, len(sheet.faces))
                self.assertGreater(sheet.face_normals[:, 2].min(), 0.99, 'it faces the camera')
                read = trimesh.load(io.BytesIO(sheet.export(file_type='glb')), file_type='glb', force='mesh')
                colors = read.visual.to_color().vertex_colors[:, :3]
                self.assertTrue((colors[read.vertices[:, 1] > -3][:, 0] > 200).all(), 'the top is red')
                self.assertTrue((colors[read.vertices[:, 1] < -4][:, 0] < 50).all(), 'the bottom is not')
        sure[4, 6] = False
        self.assertEqual(2 * (96 - 4), len(sheet_of(points, sure, photo, 1).faces), 'the four cells around the doubt')
        self.assertIsNone(sheet_of(points, np.zeros_like(sure), photo, 1))

    def test_the_studio_function_reads_the_photos_and_the_film_before_the_card(self):
        import os
        import tempfile

        import cv2
        import numpy as np

        from wama.common.backends.place_reconstruction_base import PlaceReconstructionBackend
        from wama.common.catalog import function_catalog as fc
        from wama.studio import gpu_tasks
        from wama.studio.tasks import app_function_job_kwargs
        fc.load_all()
        spec = fc.get('studio.photos_to_place')
        self.assertEqual([('photos', 'many'), ('film', 'one')], [(p.key, p.cardinality) for p in spec.inputs])
        self.assertEqual(['user_id'], app_function_job_kwargs(spec.impl), 'photos or a film: neither is required alone')
        seen = {}

        class Probe(PlaceReconstructionBackend):
            ENGINE = 'probe'
            is_loaded = True

            def load(self, model=None):
                return True

            def unload(self):
                seen['unloaded'] = True

            def reconstruct_place(self, work_image, output_path, other_views=None, progress_callback=None):
                views = self.views(work_image, other_views)
                seen['views'] = [os.path.basename(v) if v.endswith('.jpg') else int(cv2.imread(v).mean()) for v in views]
                return {'path': output_path, 'employed': {}, 'size': [1, 2, 3]}

        with tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder), \
                mock.patch('django.contrib.auth.get_user_model'), \
                mock.patch('wama.common.utils.media_paths.resolve_media_file',
                           side_effect=lambda ref, *a, **k: (os.path.join(folder, ref), ref)), \
                mock.patch('wama.common.utils.auto_model.model_for_task', return_value='huggingface:probe') as drawn, \
                mock.patch('wama.common.utils.model_readiness.ensure_installed'), \
                mock.patch('wama.common.backends.manager.backend_for_key', return_value=Probe):
            film = cv2.VideoWriter(os.path.join(folder, 'walk.avi'), cv2.VideoWriter_fourcc(*'MJPG'), 10, (64, 48))
            for rank in range(40):
                film.write(np.full((48, 64, 3), rank * 6, np.uint8))
            film.release()
            for name in ('a.jpg', 'b.jpg'):
                cv2.imwrite(os.path.join(folder, name), np.zeros((8, 8, 3), np.uint8))
            play = gpu_tasks.photos_to_place_task.run.__func__
            made = play(mock.MagicMock(), 7, photos=['a.jpg', 'b.jpg'], film='walk.avi', frames=4)
            self.assertTrue(made.endswith('walk_place.glb'), made)
            self.assertEqual(['a.jpg', 'b.jpg'], seen['views'][:2])
            for expected, level in zip((5, 15, 25, 35), seen['views'][2:], strict=True):
                self.assertAlmostEqual(expected * 6, level, delta=4)
            self.assertTrue(seen['unloaded'])
            with mock.patch.object(PlaceReconstructionBackend, 'MOST_VIEWS', 5):
                play(mock.MagicMock(), 7, photos=['a.jpg', 'b.jpg'], film='walk.avi', frames=60)
                self.assertEqual(5, len(seen['views']), 'the film fills what the photos leave')
            drawn.reset_mock()
            with open(os.path.join(folder, 'broken.avi'), 'wb') as handle:
                handle.write(b'not a film')
            for given, said in (({}, 'photos du lieu'), ({'film': 'broken.avi'}, 'illisible')):
                with self.subTest(given=given), self.assertRaisesRegex(ValueError, said):
                    play(mock.MagicMock(), 7, **given)
            drawn.assert_not_called()


class LExecuteurPasseLesFichiersDeLAmontTest(TestCase):
    def test_une_fonction_app_recoit_ses_fichiers_par_port_et_rien_d_autre(self):
        from wama.common.catalog.function_catalog import FunctionSpec, PortSpec, Binding
        from wama.studio.tasks import _run_app_function
        spec = FunctionSpec(key='t.fake', name='f', description='', category='transform',
                            binding=Binding.APP, app='studio',
                            impl='studio.tests.tests_image_to_3d:fake_impl',
                            inputs=[PortSpec('image', 'image')])
        res = _run_app_function(spec, {'user_id': 7, 'resolution': '128'}, lambda **k: None, 10,
                                inputs={'image': 'users/7/x.png', 'autre': 'ignoré'})
        self.assertEqual(res, {'image': 'users/7/x.png', 'user_id': 7, 'resolution': '128'})

    def test_sans_l_image_le_manque_est_nomme(self):
        from wama.common.catalog.function_catalog import FunctionSpec, PortSpec, Binding
        from wama.studio.tasks import _run_app_function
        spec = FunctionSpec(key='t.fake2', name='f', description='', category='transform',
                            binding=Binding.APP, app='studio',
                            impl='studio.tests.tests_image_to_3d:fake_impl',
                            inputs=[PortSpec('image', 'image')])
        with self.assertRaisesRegex(ValueError, 'image'):
            _run_app_function(spec, {'user_id': 7}, lambda **k: None, 10, inputs={})

    def test_an_upstream_input_the_task_does_not_take_is_said_not_silently_dropped(self):
        """ROUTE §10.6, common position of 2026-10-05: an app-bound node runs the WHOLE task of
        its app; an upstream file that task does not take is not passed — and the console says so."""
        from wama.common.catalog.function_catalog import FunctionSpec, PortSpec, Binding
        from wama.studio.tasks import _run_app_function
        spec = FunctionSpec(key='t.fake3', name='f', description='', category='transform',
                            binding=Binding.APP, app='studio',
                            impl='studio.tests.tests_image_to_3d:fake_impl',
                            inputs=[PortSpec('image', 'image')])
        said = []
        _run_app_function(spec, {'user_id': 7}, lambda **k: None, 10,
                          inputs={'image': 'users/7/x.png', 'draft': 'users/7/d.md'},
                          console=said.append)
        self.assertEqual(1, len(said))
        self.assertIn('draft', said[0])
        self.assertNotIn('image', said[0].split('—')[1].split(':')[0])

    def test_nothing_is_said_when_every_upstream_input_is_taken(self):
        from wama.common.catalog.function_catalog import FunctionSpec, PortSpec, Binding
        from wama.studio.tasks import _run_app_function
        spec = FunctionSpec(key='t.fake4', name='f', description='', category='transform',
                            binding=Binding.APP, app='studio',
                            impl='studio.tests.tests_image_to_3d:fake_impl',
                            inputs=[PortSpec('image', 'image')])
        said = []
        _run_app_function(spec, {'user_id': 7}, lambda **k: None, 10,
                          inputs={'image': 'users/7/x.png'}, console=said.append)
        self.assertEqual([], said)


class Trellis2FamilyTest(TestCase):
    """2026-12-30 : ce qui s'atteste sans la carte — ce que TRELLIS.2 et ce qui est bâti sur lui refusent, et jouent."""

    @staticmethod
    def _family():
        from wama.common.backends.pixal3d_backend import Pixal3DBackend
        from wama.common.backends.trellis2_backend import Trellis2Backend
        return Trellis2Backend, Pixal3DBackend

    def _made(self, photo_mode='RGBA', alpha=0, engine=None, **given):
        import os
        import tempfile

        import trimesh
        from PIL import Image

        backend = (engine or self._family()[0])()
        backend._pipeline = pipeline = mock.MagicMock()
        export = mock.MagicMock()
        export.to_glb.return_value = trimesh.creation.box((1, 2, 3))
        told = []
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.dict('sys.modules', {'o_voxel': mock.MagicMock(), 'o_voxel.postprocess': export}):
            photo = os.path.join(folder, 'x.png')
            image = Image.new(photo_mode, (8, 8), (90, 90, 90, 255)[:len(photo_mode)])
            if photo_mode == 'RGBA':
                image.putpixel((0, 0), (0, 0, 0, alpha))
            image.save(photo)
            made = backend.reconstruct_object(photo, os.path.join(folder, 'x.glb'), progress_callback=told.append, **given)
        return made, pipeline.run.call_args, told

    def test_a_photo_with_its_background_is_refused_before_anything_loads(self):
        for engine in self._family():
            for mode, alpha in (('RGB', 0), ('RGBA', 255)):
                with self.subTest(engine=engine.NAME, mode=mode), self.assertRaisesRegex(ValueError, "détourer l'objet"):
                    self._made(mode, alpha, engine=engine)

    def test_the_fineness_asked_becomes_a_volume_the_model_has_learnt(self):
        base, projecting = self._family()
        for engine, asked, side, played in (
                (base, None, 1024, '1024_cascade'), (base, 256, 512, '512'), (base, 512, 512, '512'),
                (base, 800, 1024, '1024_cascade'), (base, 1536, 1536, '1536_cascade'), (base, 4000, 1536, '1536_cascade'),
                (projecting, None, 1024, '1024_cascade'), (projecting, 512, 1024, '1024_cascade')):
            with self.subTest(engine=engine.NAME, asked=asked):
                made, call, told = self._made(engine=engine, resolution=asked, seed=7)
                self.assertEqual((played, 7), (call.kwargs['pipeline_type'], call.kwargs['seed']))
                self.assertEqual({'resolution': side, 'seed': 7}, made['employed'])
                self.assertEqual(sorted(told), told)
                self.assertEqual(100, told[-1])

    def test_no_weight_is_read_outside_its_folder(self):
        """The upstream file names three repositories of the Hub; the encoder and the structure decoder are read
        beside the others, the background remover (non-commercial) is not loaded at all."""
        import sys
        from pathlib import Path

        from django.conf import settings
        for engine in self._family():
            with self.subTest(engine=engine.NAME):
                main = sys.modules[engine.__module__].HF_REPO
                repos = {f['origin'].get('repo') for f in engine.FILES} - {None}
                for repo in repos - {main}:
                    self.assertTrue(any(f['path'].startswith(f'{repo}/') for f in engine.FILES), repo)
                self.assertFalse([r for r in repos if 'rmbg' in r.lower()])
                patch = (Path(settings.BASE_DIR) / f'patches/{engine.ENGINE}_local.diff').read_text(encoding='utf-8')
                self.assertIn('+        pipeline.rembg_model = None', patch)

    def test_the_camera_stands_where_the_photo_is_filled(self):
        """Pixal3D projects each voxel on the photo: at that distance, a unit volume spans exactly its width."""
        import math
        _made, call, _told = self._made(engine=self._family()[1])
        camera = call.kwargs['camera_params']
        self.assertAlmostEqual(0.5, camera['distance'] * math.tan(camera['camera_angle_x'] / 2))
        self.assertNotIn('camera_params', self._made()[1].kwargs)

    def test_an_object_seen_from_above_comes_out_upright_facing_the_photo(self):
        """Pixal3D answers in the frame of the CAMERA. A four-legged table seen from 25 degrees above comes back leaning; it
        stands on its feet again. A ball, which rests on nothing, is left as it is."""
        import numpy as np
        import trimesh

        from wama.common.backends.pixal3d_backend import Pixal3DBackend, standing_turn
        parts = [trimesh.creation.box((2, .1, 1), trimesh.transformations.translation_matrix((0, 1, 0)))]
        parts += [trimesh.creation.box((.1, 1, .1), trimesh.transformations.translation_matrix((x, .5, z)))
                  for x in (-.9, .9) for z in (-.4, .4)]
        table = trimesh.util.concatenate(parts)
        for degrees in (0, 25, -25):
            with self.subTest(leaning=degrees):
                leaning = table.copy()
                leaning.apply_transform(trimesh.transformations.rotation_matrix(np.radians(degrees), (1, 0, .3)))
                leaning.apply_transform(standing_turn(leaning.vertices))
                self.assertAlmostEqual(1.05, np.ptp(leaning.vertices, axis=0)[1], places=2)
        ball = trimesh.creation.icosphere(subdivisions=4)
        self.assertTrue(np.allclose(np.eye(4), standing_turn(ball.vertices)))
        # What the export gives: up along -Z, the side of the photo along +Y. In a GLB they are +Y and +Z.
        up, front = (np.asarray(Pixal3DBackend.TURN) @ axis for axis in ((0, 0, -1, 0), (0, 1, 0, 0)))
        self.assertEqual(([0, 1, 0], [0, 0, 1]), (up[:3].tolist(), front[:3].tolist()))


class AnObjectReceivesASkeletonTest(TestCase):
    """2026-12-30, `studio.add_skeleton` : what is told without the card."""

    def test_every_vertex_follows_a_bone_and_the_strongest_ones_only(self):
        import numpy as np

        from wama.common.backends.skintokens_backend import INFLUENCES, strongest
        skin = np.array([[.1, .2, .05, .3, .25, .1], [0, 0, 0, 0, 0, 0], [0, 0, 5, 0, 0, 0]], float)
        bones, weights = strongest(skin)
        self.assertEqual((3, INFLUENCES), bones.shape)
        self.assertTrue(np.allclose(1, weights.sum(1)))
        self.assertEqual([3, 4, 1], bones[0, :3].tolist())
        self.assertEqual((0, 1.0), (bones[1, 0], weights[1, 0]), 'a vertex nothing holds follows the root')
        self.assertEqual((2, 1.0), (bones[2, 0], weights[2, 0]))

    def test_the_bones_come_back_in_the_frame_of_the_object(self):
        """The model reads the object in a cube; its bones go back where the object stands, at its size."""
        import numpy as np

        from wama.common.backends.skintokens_backend import back
        real = np.random.default_rng(0).uniform((-1, 2, 0), (1, 3, 9), (50, 3))
        small = (real - (real.min(0) + real.max(0)) / 2) / np.ptp(real, axis=0).max() * 2
        self.assertTrue(np.allclose(real[:5], back(small[:5], small, real)))

    def test_the_studio_function_draws_its_model_and_hands_it_a_glb(self):
        import os
        import tempfile

        from wama.common.backends.rigging_base import RiggingBackend
        from wama.common.catalog import function_catalog as fc
        from wama.common.services.backend_inventory import contract_engines
        from wama.studio import gpu_tasks
        from wama.studio.tasks import app_function_job_kwargs
        fc.load_all()
        spec = fc.get('studio.add_skeleton')
        self.assertEqual(('3d', '3d'), (spec.inputs[0].data_type, spec.outputs[0].data_type))
        self.assertEqual({'object', 'user_id'}, set(app_function_job_kwargs(spec.impl)))
        self.assertIn('skintokens', contract_engines('rigging'))
        seen = {}

        class Probe(RiggingBackend):
            ENGINE = 'probe'
            is_loaded = True

            def load(self, model=None):
                return True

            def unload(self):
                seen['unloaded'] = True

            def add_skeleton(self, work_object3d, output_path, seed=0, progress_callback=None):
                seen.update(read=os.path.basename(work_object3d), seed=seed)
                return {'path': output_path, 'employed': {}, 'bones': 3}

        for name, converted in (('x.glb', 0), ('x.fbx', 1)):
            with self.subTest(file=name), tempfile.TemporaryDirectory() as folder, override_settings(MEDIA_ROOT=folder), \
                    mock.patch('django.contrib.auth.get_user_model'), \
                    mock.patch('wama.common.utils.media_paths.resolve_media_file', return_value=(f'/{name}', name)), \
                    mock.patch('wama.common.utils.auto_model.model_for_task', return_value='huggingface:probe'), \
                    mock.patch('wama.common.utils.model_readiness.ensure_installed'), \
                    mock.patch('wama.common.utils.object3d.prepare_object') as prepared, \
                    mock.patch('wama.common.backends.manager.backend_for_key', return_value=Probe):
                made = gpu_tasks.add_skeleton_task.run.__func__(mock.MagicMock(), name, 7, seed='4')
                self.assertEqual({'read': 'object.glb' if converted else 'x.glb', 'seed': 4, 'unloaded': True}, seen)
                self.assertEqual(converted, prepared.call_count)
                self.assertTrue(made.endswith('x_rigged.glb'))


class TripoSRIsInstalledByTheRouteTest(TestCase):
    """2026-10-18 : TripoSR's weights were pulled by `hf_hub_download` at first load, beside the
    installer. They are DECLARED (`TRIPOSR_FILES`), installed and removed by the `files` driver ;
    the backend only reads them, and the studio task waits for the route's installation."""

    def test_the_catalogue_row_carries_them(self):
        """For every model of the task: declared files, that the driver accepts."""
        from wama.common.backends.image_to_3d_backend import TRIPOSR_FILES
        from wama.model_manager.services.model_installer import declared_files_error
        from wama.model_manager.services.model_registry import ModelRegistry
        registry = object.__new__(ModelRegistry)
        registry._models, registry.discovery_errors = {}, []
        registry._discover_image_to_3d_models()
        self.assertEqual([], registry.discovery_errors)
        self.assertEqual(TRIPOSR_FILES, registry._models['huggingface:triposr'].extra_info['declared_files'])
        for key, info in registry._models.items():
            with self.subTest(model=key):
                self.assertIsNone(declared_files_error({'kind': 'files', 'files': info.extra_info['declared_files'],
                                                        'target_dir': info.extra_info['install_dir']}))

    def test_a_missing_file_says_to_install_it_and_downloads_nothing(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        from wama.common.backends import image_to_3d_backend as m
        # Neutralised so that a REGRESSION never downloads 1.6 GB (lived on 2026-10-18 : the
        # counter-proof with the old loader did).
        with mock.patch.object(m, 'MODEL_DIR', Path(tempfile.mkdtemp())), \
                mock.patch('huggingface_hub.hf_hub_download') as hub:
            with self.assertRaisesMessage(RuntimeError, 'pull_model huggingface:triposr'):
                m.TripoSRBackend()._weights_dir()
        hub.assert_not_called()

    def test_the_studio_task_waits_for_the_route_through_a_redelivery(self):
        from unittest import mock
        from wama.common.utils.task_skeleton import ServiceNotReady
        from wama.studio import gpu_tasks
        task = mock.MagicMock()
        task.request.retries = 0
        task.retry.side_effect = RuntimeError('re-delivered')
        with mock.patch('wama.common.utils.media_paths.resolve_under_media_root',
                        return_value=('/x.png', 'x.png')), \
                mock.patch('wama.common.utils.model_readiness.ensure_installed',
                           side_effect=ServiceNotReady('installing', countdown=30, max_attempts=720)):
            with self.assertRaisesMessage(RuntimeError, 're-delivered'):
                gpu_tasks.image_to_3d_task.run.__func__(task, 'x.png', 7)
        self.assertEqual({'countdown': 30, 'max_retries': 720}, task.retry.call_args.kwargs)

    def test_the_studio_task_draws_its_model_by_its_task(self):
        """`ROUTE §10.6` 5.5 (2026-12-14) : « auto » = le tirage commun parmi les modèles
        installés de la tâche `image-to-3d` ; un modèle nommé par le nœud reste le sien."""
        from unittest import mock
        from wama.common.utils.task_skeleton import ServiceNotReady
        from wama.studio import gpu_tasks
        task = mock.MagicMock()
        task.request.retries = 0
        task.retry.side_effect = RuntimeError('re-delivered')
        for given, drawn, expected in (('auto', 'huggingface:other-3d', 'huggingface:other-3d'),
                                       ('auto', '', 'huggingface:triposr'),
                                       ('huggingface:named', 'x', 'huggingface:named')):
            with self.subTest(given=given), \
                    mock.patch('wama.common.utils.media_paths.resolve_under_media_root',
                               return_value=('/x.png', 'x.png')), \
                    mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                               side_effect=lambda requested, **k: requested
                               if requested != 'auto' else drawn) as draw, \
                    mock.patch('wama.common.utils.model_readiness.ensure_installed',
                               side_effect=ServiceNotReady('installing', countdown=1,
                                                           max_attempts=1)) as ensure:
                with self.assertRaisesMessage(RuntimeError, 're-delivered'):
                    gpu_tasks.image_to_3d_task.run.__func__(task, 'x.png', 7, model=given)
                self.assertEqual(expected, ensure.call_args.args[0])
                self.assertEqual({'task': 'image-to-3d'}, draw.call_args.kwargs['spec'])

    def test_an_exhausted_wait_fails_saying_why(self):
        from unittest import mock
        from celery.exceptions import MaxRetriesExceededError
        from wama.common.utils.task_skeleton import ServiceNotReady
        from wama.studio import gpu_tasks
        task = mock.MagicMock()
        task.request.retries = 720
        task.retry.side_effect = MaxRetriesExceededError("Can't retry")
        with mock.patch('wama.common.utils.media_paths.resolve_under_media_root',
                        return_value=('/x.png', 'x.png')), \
                mock.patch('wama.common.utils.model_readiness.ensure_installed',
                           side_effect=ServiceNotReady('installing', gave_up='still not installed')):
            with self.assertRaisesMessage(RuntimeError, 'still not installed'):
                gpu_tasks.image_to_3d_task.run.__func__(task, 'x.png', 7)
