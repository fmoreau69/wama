"""Objets 3D en médiathèque — ROADMAP §17ter, trous 2 et 3 (2026-09-13).

Trou 2 : un `.glb` déposé est un `UserAsset(object3d)` dont les `attributes` (nature A′) sont
LUS du fichier par la sonde commune — format, faces, rig, animations — et dont l'aperçu porte un
MIME `model/…`. Trou 3 : la nature déclare son `DataType` inter-mondes, et il existe.

Le témoin est un CUBE glTF 2.0 fabriqué ici, octet par octet (aucune dépendance) : 8 sommets,
12 triangles, 1 maillage, 0 rig, 0 animation — des nombres qu'on peut vérifier à la main.
"""
import re
import shutil
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse

from wama.common.utils.media_probe import probe_media, probe_object3d


def cube_glb(animated: bool = False) -> bytes:
    """Le cube témoin vit UNE fois, dans la brique nocturne (`ui_smoke.witness_glb`) — le
    nocturne et ces tests fabriquent le même octet par octet."""
    from wama.common.services.ui_smoke import witness_glb
    return witness_glb(animated=animated)


class LaSondeLitLaTableDesMatieresTest(TestCase):
    def _fichier(self, octets, nom='cube.glb'):
        import tempfile
        p = tempfile.NamedTemporaryFile(suffix=nom[nom.rfind('.'):], delete=False)
        p.write(octets); p.close()
        return p.name

    def test_un_cube_glb_donne_ses_faces_son_rig_et_ses_animations(self):
        info = probe_object3d(self._fichier(cube_glb()))
        self.assertEqual(info['attributes'], {'format': 'glb', 'geometry': 'mesh', 'polygons': 12,
                                              'size': [1.0, 1.0, 1.0], 'units': 'm', 'scale': 1.0,
                                              'rigged': False, 'animations': []})
        self.assertEqual(info['properties'], 'GLB • 1 maillage • 12 faces • 1 × 1 × 1 m')
        anime = probe_object3d(self._fichier(cube_glb(animated=True)))
        self.assertEqual(anime['attributes']['animations'], ['tourne'])
        self.assertTrue(anime['attributes']['rigged'])
        self.assertIn('riggé', anime['properties'])

    def test_a_geometry_file_says_its_size_and_never_an_unit_it_does_not_carry(self):
        from wama.common.services.ui_smoke import witness_geometry
        from wama.media_library.natures import normalize_attributes
        for ext, geometry, faces in (('.stl', 'mesh', 12), ('.obj', 'mesh', 12), ('.ply', 'mesh', 12),
                                     ('.points.ply', 'points', 0), ('.gaussians.ply', 'gaussians', 0)):
            info = probe_object3d(self._fichier(witness_geometry(ext), 'x' + ext[ext.rfind('.'):]))
            attrs = info['attributes']
            self.assertEqual((geometry, faces, [1.0, 2.0, 3.0]),
                             (attrs['geometry'], attrs['polygons'], attrs['size']), ext)
            self.assertNotIn('units', attrs, ext)
            self.assertIn('unité non dite', info['properties'], ext)
            self.assertEqual(attrs, normalize_attributes('object3d', attrs), ext)

    def test_a_consumer_can_refuse_what_has_no_surface(self):
        from wama.common.services.ui_smoke import witness_geometry
        from wama.common.utils.input_match import input_attribute_verdict
        needs = {'input_attributes': {'work_object3d': {'require': {'geometry': 'mesh'}}}}
        verdicts = {ext: input_attribute_verdict(
            needs, 'work_object3d', self._fichier(witness_geometry(ext), 'x.ply'))[0]
            for ext in ('.ply', '.points.ply', '.gaussians.ply')}
        self.assertEqual({'.ply': 'compatible', '.points.ply': 'incompatible',
                          '.gaussians.ply': 'incompatible'}, verdicts)

    def test_the_size_follows_the_nodes_and_for_a_character_its_bones(self):
        cube = {'asset': {'version': '2.0'}, 'meshes': [{'primitives': [{'attributes': {'POSITION': 0}}]}],
                'accessors': [{'count': 3, 'min': [0, 0, 0], 'max': [1, 2, 3]}], 'scenes': [{'nodes': [0]}]}
        size = lambda nodes, **more: probe_object3d(self._fichier(   # noqa: E731
            glb_from_json({**cube, 'nodes': nodes, **more})))['attributes']['size']
        self.assertEqual([10.0, 20.0, 30.0], size([{'scale': [10, 10, 10], 'children': [1]}, {'mesh': 0}]))
        quarter = 2 ** -0.5                                          # a quarter turn around X : y <-> z
        self.assertEqual([1.0, 3.0, 2.0], size([{'rotation': [quarter, 0, 0, quarter], 'mesh': 0}]))
        # A skinned mesh ignores its own node, and follows its first bone.
        self.assertEqual([0.5, 1.0, 1.5], size(
            [{'children': [1, 2]}, {'scale': [9, 9, 9], 'mesh': 0, 'skin': 0}, {'scale': [.5, .5, .5]}],
            skins=[{'joints': [2]}]))

    def test_un_format_sans_table_des_matieres_ne_dit_que_son_format(self):
        self.assertEqual(probe_object3d(self._fichier(b'solid x\nendsolid x\n', 'a.stl')),
                         {'properties': 'STL', 'attributes': {'format': 'stl'}})

    def test_un_glb_corrompu_ne_leve_jamais(self):
        self.assertEqual(probe_object3d(self._fichier(b'pas un glb', 'x.glb'))['attributes'], {'format': 'glb'})

    def test_la_sonde_generique_dispatch_la_categorie_3d(self):
        self.assertEqual(probe_media(self._fichier(cube_glb()))['media_type'], '3d')


class ObjectIsPreparedTest(TestCase):
    """La mise en état commune (`common/utils/object3d`, ROADMAP §17ter.1) : le Blender de WAMA lit
    l'objet, le ramène au mètre, l'écrit — et la sonde relit le résultat."""

    @classmethod
    def setUpClass(cls):
        # Avant `super()` : un saut levé après laisserait sa transaction ouverte, et tous les tests
        # suivants de la suite perdraient leur connexion (147 erreurs, 2026-12-29).
        from unittest import SkipTest
        from wama.common.manifests.builtin.library import vendored_executable
        if vendored_executable('blender') is None:
            raise SkipTest('Blender de WAMA non installé')
        super().setUpClass()

    def setUp(self):
        import tempfile
        from pathlib import Path
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def _prepared(self, name, content, written, **settings):
        from wama.common.utils.object3d import prepare_object
        source, made = self.folder / name, self.folder / f'made.{written}'
        source.write_bytes(content)
        return prepare_object(source, made, written, **settings), probe_object3d(str(made))['attributes']

    def test_a_file_without_unit_comes_out_in_metres_and_standing(self):
        from wama.common.services.ui_smoke import witness_geometry
        facts, seen = self._prepared('a.stl', witness_geometry('.stl'), 'glb')
        self.assertEqual([0.001, 0.002, 0.003], seen['size'], "un STL se lit d'usage en millimètres")
        self.assertTrue(facts['closed'])
        facts, seen = self._prepared('a.stl', witness_geometry('.stl'), 'glb', unit='m', ground=True)
        self.assertEqual(([1.0, 2.0, 3.0], 'm', 12), (seen['size'], seen['units'], seen['polygons']))
        facts, seen = self._prepared('a.obj', witness_geometry('.obj'), 'stl')
        self.assertEqual(([1000, 2000, 3000], 'mm'), ([round(v) for v in seen['size']], facts['unit']))

    @staticmethod
    def _archive(**files):
        from io import BytesIO
        from zipfile import ZipFile
        out = BytesIO()
        with ZipFile(out, 'w') as archive:
            for name, content in files.items():
                archive.writestr(name.replace('__', '/').replace('_', '.'), content)
        return out.getvalue()

    #: Un banc : 2 de large, 1 de profond, 3 de haut, posé sur Z — un OBJ ne dit pas lequel est son axe du haut.
    LYING = (b'mtllib C:\\\\secret\\\\other.mtl\nusemtl wood\nvt 0 0\nvt 1 0\nvt 1 1\n'
             + b''.join(b'v %g %g %g\n' % (x, y, z) for z in (0, 3) for y in (-.5, .5) for x in (-1, 1))
             + b''.join(b'f %d/1 %d/2 %d/3\n' % f for f in (
                 (1, 3, 4), (1, 4, 2), (5, 6, 8), (5, 8, 7), (1, 2, 6), (1, 6, 5),
                 (3, 7, 8), (3, 8, 4), (1, 5, 7), (1, 7, 3), (2, 4, 8), (2, 8, 6))))

    def _picture(self):
        from io import BytesIO

        from PIL import Image
        out = BytesIO()
        Image.new('RGB', (8, 8), (120, 60, 20)).save(out, 'JPEG')
        return out.getvalue()

    def test_an_archive_comes_out_as_one_standing_object_with_its_pictures(self):
        """2026-12-29: a media library publishes an object as an archive, its pictures beside it — named in the material
        by a Windows path and in another case, and with an axis the file does not say."""
        from wama.common.utils.media_probe import _gltf_document
        material = b'newmtl wood\nKd 1 1 1\nmap_Kd C:\\maps\\Wood.JPG\n'
        facts, seen = self._prepared('a.zip', self._archive(
            bench_obj=self.LYING, bench_mtl=material, maps__wood_jpg=self._picture(), readme_txt=b'x'), 'glb')
        self.assertEqual([2.0, 3.0, 1.0], [round(v, 3) for v in seen['size']], 'largeur, HAUTEUR, profondeur')
        self.assertEqual((0, 1), (facts['dropped_images'],
                                  len(_gltf_document(str(self.folder / 'made.glb')).get('images') or [])))

    def test_a_standing_archive_is_left_as_it_is(self):
        """The counter-case: the same shape standing on Y, the axis the format is read with."""
        standing = b'\n'.join(b'v %s %s %s' % (x, z, y) if kind == b'v' else line for line in self.LYING.split(b'\n')
                              for kind, x, y, z in [(line.split() + [b''] * 4)[:4]])
        _, seen = self._prepared('a.zip', self._archive(bench_obj=standing), 'glb')
        self.assertEqual([2.0, 3.0, 1.0], [round(v, 3) for v in seen['size']])

    def test_an_archive_that_is_not_one_object_is_refused_in_plain_words(self):
        from wama.common.utils.object3d import Object3dError
        for content, said in ((b'not an archive', 'illisible'), (self._archive(readme_txt=b'x'), 'Aucun objet 3D'),
                              (self._archive(a_obj=self.LYING, b_obj=self.LYING), '2 objets')):
            with self.subTest(said=said), self.assertRaisesRegex(Object3dError, said):
                self._prepared('a.zip', content, 'glb')

    def test_an_archive_writes_nothing_outside_its_folder(self):
        import tempfile
        from pathlib import Path
        from wama.common.utils.object3d import _unpack
        source, folder = self.folder / 'a.zip', self.folder / 'in' / 'deep'
        folder.mkdir(parents=True)
        source.write_bytes(self._archive(a_obj=self.LYING, **{'..__..__out_jpg': b'x'}))
        _unpack(source, folder)
        self.assertEqual({'source.obj', 'out.jpg'}, {p.name for p in folder.iterdir()})
        self.assertEqual({'a.zip', 'in'}, {p.name for p in self.folder.iterdir()})

    def test_an_archive_made_to_hang_or_fill_the_server_is_stopped_at_once(self):
        """2026-12-29, fresh review: it is read by the web server, before Blender and its confinement."""
        from time import perf_counter
        from unittest import mock

        from wama.common.utils import object3d
        source, folder = self.folder / 'a.zip', self.folder / 'in'
        folder.mkdir()
        blanks = self._archive(a_obj=self.LYING, a_mtl=b'\n' * 200_000 + b'map_Kd ' + b' ' * 200_000 + b'a/wood.jpg x')
        source.write_bytes(blanks)
        start = perf_counter()
        object3d._unpack(source, folder)
        self.assertLess(perf_counter() - start, 5, 'the time follows the size, not its square')
        for content, said in ((self._archive(a_obj=b'v ' + b'1' * (3 << 20)), 'lignes est démesurée'),
                              (self._archive(a_obj=self.LYING, a_mtl=b'#' * (2 << 20)), 'matière')):
            source.write_bytes(content)
            with self.subTest(said=said), self.assertRaisesRegex(object3d.Object3dError, said):
                object3d._unpack(source, folder)
        for content in (self.LYING * 40, b'mtllib a.mtl\n' * 400):           # what is left out is counted too
            source.write_bytes(self._archive(a_obj=content))
            with self.subTest(content=content[:8]), mock.patch.object(object3d, 'MOST_BYTES', 4000), \
                    self.assertRaisesRegex(object3d.Object3dError, 'dépasse'):
                object3d._unpack(source, folder)
        # A `mtllib` straddling the bound of a line does not slip through, archive or not.
        (self.folder / 'a.obj').write_bytes(b' ' * (object3d.MOST_LINE - 3) + b'mtllib /etc/x.mtl\n')
        with self.assertRaises(object3d.Object3dError):
            object3d._copy_alone(self.folder / 'a.obj', self.folder / 'b.obj')

    def test_a_material_names_the_picture_beside_it(self):
        from wama.common.utils.object3d import _named_beside
        for line, expected in (('map_Kd C:\\maps\\Wood 01.JPG', 'map_Kd Wood 01.JPG'),
                               ('  map_Kd -s 1 1 1 -o 0.5 -0.5 maps/a.png ', 'map_Kd -s 1 1 1 -o 0.5 -0.5 a.png'),
                               ('bump -bm 0.3 ../../x/n.png', 'bump -bm 0.3 n.png'), ('map_Kd -1', 'map_Kd -1'),
                               ('Kd 1 1 1', 'Kd 1 1 1'), ('newmtl map/wood', 'newmtl map/wood'), ('map_Kd', 'map_Kd')):
            with self.subTest(line=line):
                self.assertEqual(expected, _named_beside(line))

    def test_an_open_shape_is_measured_open_then_closed(self):
        from wama.common.services.ui_smoke import witness_geometry
        opened = b'\n'.join(witness_geometry('.obj').strip().split(b'\n')[:-2]) + b'\n'    # two faces less
        self.assertFalse(self._prepared('a.obj', opened, 'stl')[0]['closed'])
        self.assertTrue(self._prepared('a.obj', opened, 'stl', close=True)[0]['closed'])

    def test_a_heavy_shape_is_lightened_and_keeps_its_size(self):
        side = range(21)
        grid = ''.join(f'v {x / 10} {z / 10} 0\n' for z in side for x in side) + ''.join(
            f'f {a} {a + 1} {a + 22} {a + 21}\n' for z in range(20) for a in [z * 21 + x + 1 for x in range(20)])
        facts, seen = self._prepared('a.obj', grid.encode(), 'glb', max_faces=200)
        self.assertLessEqual(facts['polygons'], 200)
        self.assertGreater(facts['polygons'], 100)
        self.assertEqual([2.0, 2.0], seen['size'][:2])

    def test_a_mesh_is_remade_as_one_closed_skin_that_keeps_size_and_colours(self):
        """2026-12-30: two boxes that overlap (an inside that shows nothing), one open: one regular closed skin comes out."""
        import json
        import struct
        corners = [(x, y, z) for x in (0, 1) for y in (0, 1) for z in (0, 1)]
        faces = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4),
                 (1, 5, 7), (1, 7, 3)]
        boxes = [[c for x, y, z in corners for c in (x * 2, y, z)], [c for x, y, z in corners for c in (.5 + x, .5 + y, z)]]
        content = b''.join(struct.pack('<24f', *box) for box in boxes) + b''.join(struct.pack('<3H', *f) for f in faces)
        mesh = lambda k, count: {'primitives': [{'attributes': {'POSITION': k}, 'indices': 2 + k, 'material': 0}]}   # noqa: E731
        document = {
            'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0, 1]}], 'nodes': [{'mesh': 0}, {'mesh': 1}],
            'meshes': [mesh(0, 12), mesh(1, 10)], 'buffers': [{'byteLength': len(content)}],
            'materials': [{'pbrMetallicRoughness': {'baseColorFactor': [1, 0, 0, 1], 'roughnessFactor': .25}}],
            'bufferViews': [{'buffer': 0, 'byteOffset': 0, 'byteLength': 192}, {'buffer': 0, 'byteOffset': 192, 'byteLength': 72}],
            'accessors': [{'bufferView': 0, 'byteOffset': 96 * k, 'componentType': 5126, 'count': 8, 'type': 'VEC3',
                           'min': [min(box[i::3]) for i in range(3)], 'max': [max(box[i::3]) for i in range(3)]}
                          for k, box in enumerate(boxes)]
            + [{'bufferView': 1, 'componentType': 5123, 'count': count, 'type': 'SCALAR'} for count in (36, 30)]}
        head = json.dumps(document).encode()
        head += b' ' * (-len(head) % 4)
        glb = (struct.pack('<4sII', b'glTF', 2, 28 + len(head) + len(content)) + struct.pack('<I4s', len(head), b'JSON') + head
               + struct.pack('<I4s', len(content), b'BIN\0') + content)
        facts, seen = self._prepared('a.glb', glb, 'glb', remake=True, max_faces=12000)
        self.assertTrue(facts['closed'])
        self.assertTrue(6000 < facts['polygons'] < 16000, facts)
        for expected, size in zip((2.0, 1.5, 1.0), seen['size']):
            self.assertAlmostEqual(expected, size, delta=0.03)
        import trimesh
        made = trimesh.load(str(self.folder / 'made.glb'), force='mesh')
        self.assertEqual(1, trimesh.Trimesh(made.vertices, made.faces).body_count)
        import numpy as np
        shown = np.asarray(made.visual.material.baseColorTexture.convert('RGB')).reshape(-1, 3)
        red = shown[(shown > 60).any(axis=1)].mean(axis=0)
        self.assertGreater(red[0], 200)
        self.assertLess(red[1:].max(), 30)

    def test_what_moves_is_never_remade(self):
        from wama.common.utils.object3d import Object3dError
        with self.assertRaisesRegex(Object3dError, 'ne se refait pas'):
            self._prepared('a.gltf', self._gltf(24, shapes=True), 'glb', remake=True)

    def test_a_skeleton_is_laid_without_touching_the_object_and_moves_its_skin(self):
        """2026-12-30: the shape is read, its bones come from elsewhere, and they are laid back on the SAME vertices —
        two objects, one of them moved and mirrored by its node, as a file lays them."""
        import numpy as np
        import trimesh

        from wama.common.utils.object3d import Object3dError, read_shape, write_skeleton
        scene, column = trimesh.Scene(), trimesh.creation.box((.4, 2, .4)).subdivide().subdivide()
        scene.add_geometry(column, node_name='b')
        placed = np.diag([-1.0, 1, 1, 1])
        placed[:3, 3] = 0, 2, 0
        scene.add_geometry(trimesh.creation.box((.8, .4, .8)), node_name='a', transform=placed)
        source, made = self.folder / 'still.glb', self.folder / 'rigged.glb'
        scene.export(source)
        shape = read_shape(source)
        up = shape['vertices'][:, 2]
        self.assertAlmostEqual(3.2, float(np.ptp(up)), places=4)            # metres, height along Z
        bones = np.stack([np.zeros(len(up), int), np.ones(len(up), int)], 1)
        high = (up > 0).astype(float)
        self.assertEqual(3, write_skeleton(
            source, made, joints=[(0, 0, -1), (0, 0, 0), (0, 0, 1.5)], parents=[-1, 0, 1], names=['root', 'back', 'head'],
            bones=bones, weights=np.stack([1 - high, high], 1)))
        document, blob = self._document(made)
        self.assertEqual(['root', 'back', 'head'], [document['nodes'][k]['name'] for k in document['skins'][0]['joints']])
        self.assertEqual(sum(len(g.faces) for g in scene.geometry.values()),
                         sum(document['accessors'][p['indices']]['count'] // 3
                             for mesh in document['meshes'] for p in mesh['primitives']))
        def read(number, kind, width):
            accessor = document['accessors'][number]
            view = document['bufferViews'][accessor['bufferView']]
            return np.frombuffer(blob, kind, accessor['count'] * width, view.get('byteOffset', 0)).reshape(-1, width)
        for mesh in document['meshes']:
            for part in mesh['primitives']:
                held = part['attributes']
                heights = read(held['POSITION'], '<f4', 3)[:, 1]
                first = read(held['JOINTS_0'], 'u1', 4)[np.arange(len(heights)), read(held['WEIGHTS_0'], '<f4', 4).argmax(1)]
                self.assertEqual((heights > 0).astype(int).tolist(), first.tolist())
        with self.assertRaisesRegex(Object3dError, 'déjà un squelette'):
            read_shape(made)

    @staticmethod
    def _document(path):
        import json
        import struct
        content = path.read_bytes()
        size, = struct.unpack_from('<I', content, 12)
        return json.loads(content[20:20 + size]), content[28 + size:]

    def test_the_collision_shape_bears_the_name_unreal_looks_for(self):
        from wama.common.services.ui_smoke import witness_geometry
        facts, _seen = self._prepared('a.obj', witness_geometry('.obj'), 'fbx', collision=True)
        self.assertEqual(1, facts['collisions'])
        self.assertIn(b'UCX_', (self.folder / 'made.fbx').read_bytes())

    def test_a_file_naming_other_files_or_without_surface_is_refused_before_blender(self):
        from unittest import mock

        from wama.common.services.ui_smoke import witness_geometry
        from wama.common.utils.object3d import Object3dError
        nested = {'asset': {'version': '2.0'}, 'extensions': {'X': [{'uri': '../../.env'}]}}
        with mock.patch('wama.common.utils.blender_host.blender_session', side_effect=AssertionError('opened')):
            for name, content in (
                    ('a.glb', glb_from_json({'asset': {'version': '2.0'}, 'buffers': [{'uri': '/etc/passwd'}]})),
                    # `data:` without `;base64,` is read as a PATH by Blender (seen on 2026-12-27).
                    ('g.glb', glb_from_json({'asset': {'version': '2.0'},
                                             'buffers': [{'uri': 'data:/../../../../proc/self/environ'}]})),
                    ('h.glb', glb_from_json({'asset': {'version': '2.0'},
                                             'images': [{'uri': 'data:image/png,/../../../a.png'}]})),
                    ('i.glb', glb_from_json({'asset': {'version': '2.0'}, 'buffers': [{'uri': ['x']}]})),
                    ('j.glb', glb_from_json({'asset': {'version': '2.0'}, 'meshes': [1]})),
                    ('b.glb', glb_from_json(nested)), ('c.glb', b'not a glb'), ('d.usdz', b'PK'),
                    ('e.ply', witness_geometry('.gaussians.ply')), ('f.ply', witness_geometry('.points.ply'))):
                with self.assertRaises(Object3dError, msg=name):
                    self._prepared(name, content, 'stl')

    def test_an_image_of_the_server_never_enters_the_result(self):
        """Un OBJ dont la matière est ailleurs : elle n'est pas ouverte. Un FBX qui désigne une image
        d'ailleurs : elle est écartée, et c'est dit."""
        from PIL import Image

        from wama.common.services.ui_smoke import witness_geometry
        elsewhere = self.folder / 'elsewhere'
        elsewhere.mkdir()
        Image.new('RGB', (8, 8), 'red').save(elsewhere / 'secret.png')
        (elsewhere / 'm.mtl').write_text(f'newmtl m\nmap_Kd {elsewhere / "secret.png"}\n')
        # The importer reads a path RELATIVE to the file, and lets it climb out of its folder.
        content = f'mtllib ../../{self.folder.name}/elsewhere/m.mtl\n'.encode() + witness_geometry('.obj').replace(
            b'\nf ', b'\nusemtl m\nf ', 1)
        from wama.common.utils.object3d import _copy_alone
        (self.folder / 'first.obj').write_bytes(content)
        _copy_alone(self.folder / 'first.obj', self.folder / 'alone.obj')
        self.assertNotIn(b'mtllib', (self.folder / 'alone.obj').read_bytes())
        facts, _seen = self._prepared('a.obj', content, 'glb')
        self.assertNotIn(b'PNG', (self.folder / 'made.glb').read_bytes())
        self.assertEqual(0, facts['dropped_images'], 'la bibliothèque de matières a été ouverte')

        from wama.common.utils.blender_host import blender_session
        script = self.folder / 'witness.py'
        script.write_text('''import bpy, json, sys
job = json.load(open(sys.argv[-1]))
matter = bpy.data.materials.new('m')
matter.use_nodes = True
nodes = matter.node_tree.nodes
picture = nodes.new('ShaderNodeTexImage')
picture.image = bpy.data.images.load(job['image'])
shader = next(n for n in nodes if n.type == 'BSDF_PRINCIPLED')
matter.node_tree.links.new(picture.outputs['Color'], shader.inputs['Base Color'])
bpy.ops.mesh.primitive_cube_add()
bpy.context.object.data.materials.append(matter)
bpy.ops.export_scene.fbx(filepath=job['made'], path_mode='ABSOLUTE')
json.dump({}, open(job['result'], 'w'))
''')
        with blender_session() as session:
            here = session.folder / 'secret.png'               # a pass opens nothing outside its folder
            here.write_bytes((elsewhere / 'secret.png').read_bytes())
            session.run(script, {'image': str(here), 'made': str(session.folder / 'w.fbx')})
            named = (session.folder / 'w.fbx').read_bytes()
        here.parent.mkdir()                                    # the picture the FBX names EXISTS on the server
        self.addCleanup(shutil.rmtree, here.parent)
        here.write_bytes((elsewhere / 'secret.png').read_bytes())
        self.assertIn(str(here).encode(), named)
        facts, _seen = self._prepared('b.fbx', named, 'glb')
        self.assertNotIn(b'PNG', (self.folder / 'made.glb').read_bytes())
        self.assertEqual(1, facts['dropped_images'], 'an absent picture is told')

    def _gltf(self, count, shapes=False, inline=True):
        import base64
        import json as _json
        import struct
        points = b''.join(struct.pack('<3f', i % 3, i // 3, i % 2) for i in range(24))
        accessor = {'componentType': 5126, 'count': count, 'type': 'VEC3', 'min': [0, 0, 0], 'max': [2, 7, 1]}
        if inline:
            accessor['bufferView'] = 0
        primitive = {'attributes': {'POSITION': 0}, **({'targets': [{'POSITION': 0}]} if shapes else {})}
        return _json.dumps({
            'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}], 'nodes': [{'mesh': 0}],
            'meshes': [{'primitives': [primitive]}], 'accessors': [accessor],
            'bufferViews': [{'buffer': 0, 'byteLength': len(points)}],
            'buffers': [{'byteLength': len(points),
                         'uri': 'data:application/octet-stream;base64,' + base64.b64encode(points).decode()}]}).encode()

    def test_the_reader_itself_opens_no_other_file(self):
        """The second barrier, once the first one is out of the way: the pass fails, nothing is read."""
        from wama.common.utils import object3d
        from wama.common.utils.blender_host import BlenderError
        (self.folder / 'witness.bin').write_bytes(bytes(288))
        doc = self._gltf(24).replace(b'data:application/octet-stream;base64,', b'data:/../../../../../..'
                                     + str(self.folder / 'witness.bin').encode() + b'?')
        doc = re.sub(rb'witness\.bin\?[^"]*', b'witness.bin', doc)
        with mock.patch.object(object3d, '_linked_files', lambda node: False):
            with self.assertRaisesRegex(BlenderError, 'un autre fichier'):
                self._prepared('a.gltf', doc, 'glb')

    def _textured(self, picture=b'not a picture at all', **image):
        import struct
        points = struct.pack('<9f', 0, 0, 0, 1, 0, 0, 0, 1, 0) + struct.pack('<6f', 0, 0, 1, 0, 0, 1)
        blob = points + picture
        return glb_from_json({
            'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}], 'nodes': [{'mesh': 0}],
            'meshes': [{'primitives': [{'attributes': {'POSITION': 0, 'TEXCOORD_0': 1}, 'material': 0}]}],
            'materials': [{'pbrMetallicRoughness': {'baseColorTexture': {'index': 0}}}],
            'textures': [{'source': 0}], 'images': [image or {'bufferView': 2, 'mimeType': 'image/png'}],
            'accessors': [{'bufferView': 0, 'componentType': 5126, 'count': 3, 'type': 'VEC3',
                           'min': [0, 0, 0], 'max': [1, 1, 0]},
                          {'bufferView': 1, 'componentType': 5126, 'count': 3, 'type': 'VEC2'}],
            'bufferViews': [{'buffer': 0, 'byteLength': 36}, {'buffer': 0, 'byteOffset': 36, 'byteLength': 24},
                            {'buffer': 0, 'byteOffset': 60, 'byteLength': len(picture)}],
            'buffers': [{'byteLength': len(blob)}]}, blob)

    def test_the_name_of_an_image_never_becomes_a_path(self):
        """The USD writer joins it to its folder: `../../x` wrote a file anywhere (seen on 2026-12-27)."""
        import io
        import zipfile

        from PIL import Image
        outside, png = self.folder / 'outside', io.BytesIO()
        Image.new('RGB', (4, 4), 'red').save(png, 'PNG')
        name = '../' * 12 + str(outside / 'x').lstrip('/')
        for picture in (b'not a picture at all', png.getvalue()):
            self._prepared('a.glb', self._textured(picture, name=name, bufferView=2, mimeType='image/png'), 'usdz')
            self.assertFalse(outside.exists())
        kept = [n for n in zipfile.ZipFile(self.folder / 'made.usdz').namelist() if n.startswith('textures/')]
        self.assertEqual(1, len(kept), 'the picture stays with the object, under a name of its own')
        self.assertNotIn('../', kept[0])

    def test_two_pictures_of_one_name_both_stay(self):
        """`x` and `x.png` made a single file of the USDZ, and one picture took the place of the other."""
        import io
        import json as _json
        import zipfile

        from PIL import Image
        for names in (('x', 'x.png'), ('y' * 300, 'y' * 299 + 'z')):
            document, blob = None, b''
            for number, (name, colour) in enumerate(zip(names, ('red', 'blue'))):
                png = io.BytesIO()
                Image.new('RGB', (4, 4), colour).save(png, 'PNG')
                part = self._textured(png.getvalue(), name=name, bufferView=2, mimeType='image/png')
                size = int.from_bytes(part[12:16], 'little')
                one, data = _json.loads(part[20:20 + size]), part[28 + size:]
                if document is None:
                    document, blob = one, data
                    continue
                views, accessors = len(document['bufferViews']), len(document['accessors'])
                document['bufferViews'] += [{**v, 'byteOffset': v.get('byteOffset', 0) + len(blob)}
                                            for v in one['bufferViews']]
                document['accessors'] += [{**a, 'bufferView': a['bufferView'] + views} for a in one['accessors']]
                document['images'] += [{**i, 'bufferView': i['bufferView'] + views} for i in one['images']]
                document['textures'].append({'source': number})
                document['materials'].append({'pbrMetallicRoughness': {'baseColorTexture': {'index': number}}})
                document['meshes'].append({'primitives': [{'attributes': {
                    'POSITION': accessors, 'TEXCOORD_0': accessors + 1}, 'material': number}]})
                document['nodes'].append({'mesh': number})
                document['scenes'][0]['nodes'].append(number)
                blob += data
                document['buffers'][0]['byteLength'] = len(blob)
            facts, _seen = self._prepared('a.glb', glb_from_json(document, blob), 'usdz')
            self.assertEqual(0, facts['dropped_images'])
            made = zipfile.ZipFile(self.folder / 'made.usdz')
            kept = [made.read(n) for n in made.namelist() if n.startswith('textures/')]
            self.assertEqual(2, len(set(kept)), made.namelist())

    def test_a_report_that_is_not_one_is_a_plain_failure(self):
        """The program that writes it has read a file of anyone."""
        from wama.common.utils import object3d
        from wama.common.utils.blender_host import BlenderError
        sound = {'size': [1, 2, 3], 'polygons': 4, 'closed': True}
        self.assertEqual([1.0, 2.0, 3.0], object3d._told(sound)['size'])
        for wrong in ({}, {**sound, 'size': 5}, {**sound, 'size': [1, 2]}, {**sound, 'size': [1, 2, float('nan')]},
                      {**sound, 'polygons': 'many'}, {**sound, 'polygons': 10 ** 4000}):
            with self.subTest(), self.assertRaises(BlenderError):
                object3d._told(wrong)

    def test_a_picture_keeps_its_place_whatever_it_is_called(self):
        """The object finds its picture again in the USDZ: the writer names the file and the matter that looks
        for it after two different names of the picture (`wood (1).png` was lost on 2026-12-27)."""
        import io
        import zipfile

        from PIL import Image
        from wama.common.utils.blender_host import blender_session
        png = io.BytesIO()
        Image.new('RGB', (4, 4), 'red').save(png, 'PNG')
        for name in ('wood', 'wood (1)', 'wood+oak', 'bois été'):
            with self.subTest(name=name):
                with blender_session() as session:              # an FBX that BEARS a picture named so
                    script = self.folder / 'witness.py'
                    script.write_text("""import bpy, json, sys
job = json.load(open(sys.argv[-1]))
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_plane_add()
matter = bpy.data.materials.new('m')
matter.use_nodes = True
nodes = matter.node_tree.nodes
picture = nodes.new('ShaderNodeTexImage')
picture.image = bpy.data.images.load(job['image'])
shader = next(n for n in nodes if n.type == 'BSDF_PRINCIPLED')
matter.node_tree.links.new(picture.outputs['Color'], shader.inputs['Base Color'])
bpy.context.object.data.materials.append(matter)
bpy.ops.export_scene.fbx(filepath=job['made'], path_mode='COPY', embed_textures=True)
json.dump({}, open(job['result'], 'w'))
""", encoding='utf-8')
                    (session.folder / f'{name}.png').write_bytes(png.getvalue())
                    session.run(script, {'image': str(session.folder / f'{name}.png'),
                                         'made': str(session.folder / 'w.fbx')})
                    borne = (session.folder / 'w.fbx').read_bytes()
                facts, _seen = self._prepared('b.fbx', borne, 'usdz')
                self.assertEqual(0, facts['dropped_images'])
                made = zipfile.ZipFile(self.folder / 'made.usdz')
                kept = [n for n in made.namelist() if n.startswith('textures/')]
                self.assertEqual(1, len(kept), made.namelist())
                scene = made.read(next(n for n in made.namelist() if n.endswith(('.usdc', '.usda'))))
                # `zipfile` reads a name without its UTF-8 mark as `cp437`: the same bytes.
                self.assertIn(kept[0].rpartition('/')[2].encode('cp437'), scene, 'the matter names the file that is there')

    def test_what_a_file_says_freely_can_be_recorded(self):
        """PostgreSQL refuses a null character or half a character: the deposit failed on the name of a
        movement."""
        path = self.folder / 'a.glb'
        said = [{'name': 'a\x00b'}, {'name': '\ud800'}, {'name': float('nan')}, {'name': 'x' * 999}, {}] + [{}] * 300
        path.write_bytes(glb_from_json({'asset': {'version': '2.0'}, 'animations': said,
                                        'meshes': [{'extras': {'targetNames': 5}}, {'extras': {'targetNames': [{}]}}]}))
        facts = probe_object3d(str(path))
        names = facts['attributes']['animations']
        self.assertEqual(['ab', 'animation 2', 'animation 3', 'x' * 80, 'animation 5'], names[:5])
        self.assertEqual(200, len(names))
        self.assertIn('305 animations', facts['properties'])

    def test_a_small_file_never_holds_the_server(self):
        """A thousand nodes posing a mesh of a thousand parts: 51 KB took 14 s and 784 MB; 300 KB of skeletons, 35 s
        (2026-12-27). Beyond a bound the size is NOT told, never approached. Nested without end: a plain refusal."""
        from wama.common.utils import media_probe
        from wama.common.utils.object3d import _linked_files
        many = {'asset': {'version': '2.0'}, 'scenes': [{'nodes': list(range(3000))}],
                'nodes': [{'mesh': 0, 'translation': [i, 0, 0]} for i in range(3000)],
                'meshes': [{'primitives': [{'attributes': {'POSITION': 0}}] * 3000}],
                'accessors': [{'count': 3, 'min': [0, 0, 0], 'max': [1, 2, 3]}]}
        path = self.folder / 'many.glb'
        few = {**many, 'nodes': many['nodes'][:10], 'scenes': [{'nodes': list(range(10))}]}
        path.write_bytes(glb_from_json(few))
        kept, read = [], media_probe._mesh_corners
        with mock.patch.object(media_probe, '_mesh_corners', lambda *a: kept.append(read(*a)) or kept[-1]):
            self.assertEqual([10.0, 2.0, 3.0], probe_object3d(str(path))['attributes']['size'])
        self.assertEqual(1, len(kept), 'read once')
        alone = [{'mesh': 0, 'skin': 0}] * 3
        for case, doc in (('corners', many), ('nodes', {**few, 'nodes': [{'mesh': 0}] * 20_001}),
                          ('skins', {**few, 'nodes': alone, 'skins': [{'joints': [0]}] * 201})):
            with self.subTest(case=case):
                path.write_bytes(glb_from_json(doc))
                facts = probe_object3d(str(path))['attributes']
                self.assertNotIn('size', facts)
                self.assertIn('polygons', facts, 'the rest is told')
        with mock.patch.object(media_probe, '_mesh_corners', return_value=None) as read:
            path.write_bytes(glb_from_json({**few, 'meshes': [{'primitives': [{}] * 500_001}]}))
            probe_object3d(str(path))
        read.assert_not_called()
        path.write_bytes(glb_from_json({**few, 'accessors': [{'count': 10 ** 4000}]}))
        self.assertLess(len(str(probe_object3d(str(path)))), 1000)
        path.write_bytes(glb_from_json(few))
        with mock.patch.object(media_probe, 'DOCUMENT_VALUES', 1000):
            self.assertEqual({'format': 'glb'}, probe_object3d(str(path))['attributes'])
        deep = {}
        for _ in range(100_000):
            deep = {'x': [deep]}
        self.assertFalse(_linked_files(deep))
        while deep:                                             # Python frees it without calling itself either
            deep = deep['x'].pop() if deep.get('x') else None
        with mock.patch('wama.common.utils.media_probe.GEOMETRY_TEXT_LIMIT', 1000):
            self.assertEqual({'format': 'glb'}, probe_object3d(str(path))['attributes'])

    def test_the_reader_itself_opens_no_picture_either(self):
        from wama.common.utils import object3d
        from wama.common.utils.blender_host import BlenderError
        with mock.patch.object(object3d, '_linked_files', lambda node: False):
            with self.assertRaisesRegex(BlenderError, 'un autre fichier'):
                self._prepared('a.glb', self._textured(uri='picture.png'), 'glb')

    def test_a_size_without_end_is_not_told(self):
        """PostgreSQL refuses `NaN` and `Infinity`: the deposit failed after creating the element."""
        for wrong in ('nan', '1e999'):
            path = self.folder / 'n.obj'
            path.write_text(f'v {wrong} 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n')
            facts = probe_object3d(str(path))['attributes']
            self.assertEqual((1, False), (facts['polygons'], 'size' in facts))

    def test_a_long_text_file_is_measured_to_its_end(self):
        path = self.folder / 'long.obj'
        path.write_text('v 0 0 0\n' * 50_000 + 'v 1 2 3\nf 1 2 50001\n')          # read by slices of 50 000
        self.assertEqual([1.0, 2.0, 3.0], probe_object3d(str(path))['attributes']['size'])

    def test_a_free_note_on_a_shape_does_not_make_it_unreadable(self):
        path = self.folder / 'a.gltf'
        path.write_bytes(self._gltf(24).replace(b'"primitives"', b'"extras": "note", "primitives"'))
        self.assertEqual(8, probe_object3d(str(path))['attributes']['polygons'])

    def test_a_shape_that_bears_forms_is_never_lightened_in_silence(self):
        from wama.common.utils.object3d import Object3dError
        self.assertEqual(8, self._prepared('a.gltf', self._gltf(24, shapes=True), 'glb')[0]['polygons'])
        with self.assertRaisesRegex(Object3dError, 'Au moins 8'):
            self._prepared('a.gltf', self._gltf(24, shapes=True), 'glb', max_faces=5)

    def test_a_tiny_file_announcing_billions_of_points_stops_at_the_memory_bound(self):
        import time

        from wama.common.utils.blender_host import BlenderError
        started = time.monotonic()
        with self.assertRaisesRegex(BlenderError, 'allocate|MemoryError'):
            self._prepared('a.gltf', self._gltf(1_500_000_000, inline=False), 'glb')
        self.assertLess(time.monotonic() - started, 60)


def glb_from_json(doc: dict, blob: bytes = b'') -> bytes:
    """Un GLB réduit à sa table des matières (chunk JSON seul) — c'est tout ce que la sonde lit. `blob` : ses
    octets, pour un lecteur qui les ouvre."""
    import json
    import struct
    body = json.dumps(doc).encode('utf-8')
    body += b' ' * (-len(body) % 4)
    blob += bytes(-len(blob) % 4)
    held = struct.pack('<I4s', len(blob), b'BIN\0') + blob if blob else b''
    return (struct.pack('<4sII', b'glTF', 2, 12 + 8 + len(body) + len(held))
            + struct.pack('<I4s', len(body), b'JSON') + body + held)


def talking_glb() -> bytes:
    """Un avatar qui PARLE : riggé, visage ARKit et visèmes complets (table des matières seule)."""
    from wama.common.utils.media_probe import ARKIT_BLENDSHAPES, OCULUS_VISEMES
    return glb_from_json({'asset': {'version': '2.0'}, 'skins': [{}], 'meshes': [
        {'name': 'Head', 'extras': {'targetNames': list(ARKIT_BLENDSHAPES + OCULUS_VISEMES)},
         'primitives': []}]})


class FaceRigIsMeasuredFromTheFileTest(TestCase):
    """`face_rig` / `visemes` (2026-09-30) : lus dans les NOMS des formes, posés si le jeu est complet."""

    def _probe(self, names):
        import tempfile
        from wama.common.utils.media_probe import probe_object3d
        doc = {'asset': {'version': '2.0'}, 'skins': [{}],
               'meshes': [{'name': 'Head', 'extras': {'targetNames': list(names)}, 'primitives': []}]}
        p = tempfile.NamedTemporaryFile(suffix='.glb', delete=False)
        p.write(glb_from_json(doc)); p.close()
        return probe_object3d(p.name)

    def test_a_complete_arkit_and_viseme_set_is_named(self):
        from wama.common.utils.media_probe import ARKIT_BLENDSHAPES, OCULUS_VISEMES
        info = self._probe(ARKIT_BLENDSHAPES + OCULUS_VISEMES + ('mouthOpen',))
        self.assertEqual('arkit', info['attributes']['face_rig'])
        self.assertEqual('oculus', info['attributes']['visemes'])
        self.assertIn('visage ARKit', info['properties'])

    def test_a_partial_set_is_not_claimed(self):
        """Contre-épreuve : une forme de moins et la bouche ne bougerait pas — l'attribut se tait."""
        from wama.common.utils.media_probe import ARKIT_BLENDSHAPES, OCULUS_VISEMES
        info = self._probe(ARKIT_BLENDSHAPES[1:] + OCULUS_VISEMES[1:])
        self.assertNotIn('face_rig', info['attributes'])
        self.assertNotIn('visemes', info['attributes'])

    def test_the_measured_values_belong_to_the_nature_vocabulary(self):
        from wama.media_library.natures import normalize_attributes
        from wama.common.utils.media_probe import ARKIT_BLENDSHAPES, OCULUS_VISEMES
        attrs = self._probe(ARKIT_BLENDSHAPES + OCULUS_VISEMES)['attributes']
        self.assertEqual(attrs, normalize_attributes('object3d', attrs), 'hors vocabulaire déclaré')

    def test_the_assistant_avatar_is_a_complete_talking_head(self):
        from django.contrib.staticfiles import finders
        glb = finders.find('vendors/avatars/brunette.glb')
        if not glb:
            self.skipTest('avatar de test absent (gitignoré)')
        attrs = probe_object3d(glb)['attributes']
        self.assertEqual((True, 'arkit', 'oculus'),
                         (attrs['rigged'], attrs.get('face_rig'), attrs.get('visemes')))


class UnDepotDeGlbEstUnAssetObject3dTest(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('obj3d', password='x')
        self.client = Client()
        self.client.force_login(self.user)

    def test_le_depot_pose_les_attributs_lus_du_fichier_et_un_mime_model(self):
        r = self.client.post(reverse('media_library:api_upload'), {
            'name': 'cube', 'asset_type': 'object3d',
            'file': SimpleUploadedFile('cube.glb', cube_glb(animated=True)),
        })
        self.assertEqual(r.status_code, 200, r.content[:200])
        d = r.json()
        self.assertEqual(d['asset_type'], 'object3d')
        self.assertEqual(d['attributes'], {'format': 'glb', 'geometry': 'mesh', 'polygons': 12,
                                           'size': [1.0, 1.0, 1.0], 'units': 'm', 'scale': 1.0,
                                           'rigged': True, 'animations': ['tourne']})
        self.assertEqual(d['mime_type'], 'model/gltf-binary')

    def test_ce_que_l_utilisateur_saisit_prime_sur_la_sonde(self):
        from wama.media_library.models import UserAsset
        from wama.media_library.services import enrich_asset_from_file
        a = UserAsset(user=self.user, name='c2', asset_type='object3d', attributes={'units': 'cm', 'polygons': 999})
        a.file.save('c2.glb', SimpleUploadedFile('c2.glb', cube_glb()), save=False)
        enrich_asset_from_file(a)
        a.save()
        a.refresh_from_db()
        self.assertEqual(a.attributes['polygons'], 999)         # saisi > lu
        self.assertEqual(a.attributes['units'], 'cm')
        self.assertEqual(a.attributes['format'], 'glb')         # lu, non saisi


class LaNatureDeclareSonTypeInterMondesTest(TestCase):
    def test_object3d_pointe_un_DataType_qui_existe(self):
        from wama.common.app_registry import MEDIA_CATEGORIES
        from wama.common.catalog.data_types import known_types
        from wama.media_library.natures import ASSET_NATURES
        types = known_types()      # accesseur unique (2026-09-16)
        for k, n in ASSET_NATURES.items():
            if n.data_type:
                self.assertIn(n.data_type, types, f'{k} déclare un data_type inconnu du monde Data')
        # ⚠ 2026-09-17 : `object3d` ne déclare PLUS de type de donnée. Un objet 3D est un fichier
        # MÉDIA — sa nature est `3d`. Le `data_type` d'une nature reste réservé à ce qui porte
        # vraiment une donnée du monde Data ; il ne sert jamais à créer un jumeau.
        # ⚠ Le défaut du champ est la chaîne VIDE, pas `None` (mesuré : mon `assertIsNone`
        # échouait sur `''`). Ce qui compte est « cette nature ne déclare AUCUN type de donnée ».
        self.assertFalse(ASSET_NATURES['object3d'].data_type,
                         'un objet 3D est un fichier média : il n’a pas de jumeau côté données')
        self.assertEqual(ASSET_NATURES['object3d'].category, '3d')
        self.assertIn('3d', MEDIA_CATEGORIES)
        self.assertNotIn('object_3d', types, 'le jumeau est revenu dans la taxonomie Data')


class AvatarFromTheSourceTest(TestCase):
    """Importer un avatar depuis la source « Avatars 3D » (2026-09-30) : la ligne du connecteur
    naît sans migration, l'asset est un `object3d`, et son visage est MESURÉ à l'ingest."""

    def setUp(self):
        self.user = get_user_model().objects.create_user('avatar_src', password='x')
        self.client = Client()
        self.client.force_login(self.user)

    def _talking_glb(self):
        return talking_glb()

    def _download(self, url):
        import json
        from unittest.mock import patch
        from wama.media_library.providers.avatars3d import Avatars3dProvider
        with patch.object(Avatars3dProvider, 'download_bytes', return_value=self._talking_glb()):
            return self.client.post(reverse('media_library:api_provider_download'), json.dumps({
                'provider': 'avatars3d', 'provider_id': 'o/r/avatars/mpfb.glb', 'title': 'mpfb',
                'asset_type': 'object3d', 'license': 'CC0', 'author': 'MPFB',
                '_download_url': url}), content_type='application/json')

    def test_the_avatar_lands_as_a_measured_object3d(self):
        from wama.media_library.models import MediaProvider
        self.assertFalse(MediaProvider.objects.filter(slug='avatars3d').exists())
        r = self._download('https://raw.githubusercontent.com/o/r/main/avatars/mpfb.glb')
        self.assertEqual(200, r.status_code, r.content[:300])
        d = r.json()
        self.assertEqual('object3d', d['asset_type'])
        self.assertEqual(('arkit', 'oculus', True),
                         (d['attributes'].get('face_rig'), d['attributes'].get('visemes'),
                          d['attributes'].get('rigged')))
        self.assertTrue(MediaProvider.objects.filter(slug='avatars3d').exists(),
                        'la ligne du connecteur doit naître sans migration de données')

    def test_a_foreign_domain_is_refused(self):
        """Contre-épreuve : la liste blanche DÉCLARÉE par le connecteur tient toujours."""
        r = self._download('https://evil.example.com/mpfb.glb')
        self.assertEqual(403, r.status_code)


class VendoredAvatarIngestTest(TestCase):
    """`ingest_vendored_avatars` (2026-10-21, demande de Fabien) : l'avatar de l'assistant devient
    un `SystemAsset(object3d)` que le moteur TalkingHead de l'avatarizer peut désigner — licence
    lue dans `AVATAR_REPOSITORIES`, visage MESURÉ, fichier COPIÉ (l'original reste servi)."""

    def setUp(self):
        import tempfile
        from pathlib import Path
        self.folder = Path(tempfile.mkdtemp())
        talking = talking_glb()
        (self.folder / 'mpfb.glb').write_bytes(talking)            # déclaré CC0 par le dépôt
        (self.folder / 'undeclared.glb').write_bytes(talking)      # licence inconnue

    def tearDown(self):
        """Le MEDIA_ROOT jetable vaut pour tout le run, pas pour un test : sans ce ménage, le
        fichier versé par un test fait suffixer celui du suivant (mesuré)."""
        import shutil
        from wama.media_library.models import SystemAsset
        for asset in SystemAsset.objects.filter(asset_type='object3d'):
            asset.file.storage.delete(asset.file.name)
        shutil.rmtree(self.folder, ignore_errors=True)

    def _run(self, *args):
        import io
        from django.core.management import call_command
        out = io.StringIO()
        call_command('ingest_vendored_avatars', '--folder', str(self.folder), *args, stdout=out)
        return out.getvalue()

    def test_the_declared_avatar_lands_as_a_credited_talking_head(self):
        from wama.media_library.models import SystemAsset
        self._run('--apply')
        asset = SystemAsset.objects.get(name='mpfb')
        self.assertEqual(('object3d', 'CC0', 'MPFB (MakeHuman) — Blender', 'model/gltf-binary'),
                         (asset.asset_type, asset.license, asset.author, asset.mime_type))
        self.assertEqual('https://raw.githubusercontent.com/met4citizen/TalkingHead/main/avatars/mpfb.glb',
                         asset.source_url)
        self.assertEqual(('arkit', 'oculus'),
                         (asset.attributes.get('face_rig'), asset.attributes.get('visemes')))
        self.assertEqual('media_library/system/object3d/mpfb.glb', asset.file.name)
        self.assertTrue((self.folder / 'mpfb.glb').is_file(), "l'original de l'assistant doit rester")

    def test_an_avatar_without_a_declared_license_is_never_ingested(self):
        from wama.media_library.models import SystemAsset
        out = self._run('--apply')
        self.assertFalse(SystemAsset.objects.filter(name='undeclared').exists())
        self.assertIn('licence non déclarée', out)

    def test_the_plan_writes_nothing_and_a_second_run_changes_nothing(self):
        from wama.media_library.models import SystemAsset
        self._run()
        self.assertFalse(SystemAsset.objects.exists())
        self._run('--apply')
        first = SystemAsset.objects.get(name='mpfb')
        out = self._run('--apply')
        self.assertEqual([first.pk], list(SystemAsset.objects.values_list('pk', flat=True)))
        self.assertIn('déjà en médiathèque', out)

    def test_the_avatarizer_can_name_it(self):
        from wama.avatarizer.system_assets import nameable_avatars
        user = get_user_model().objects.create_user('vendored_avatar', password='x')
        self.assertNotIn('mpfb', nameable_avatars(user))
        self._run('--apply')
        self.assertIn('mpfb', nameable_avatars(user))
