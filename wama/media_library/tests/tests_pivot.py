"""Le PIVOT d'une nature, appliqué à l'AJOUT (2026-09-30).

`natures.Nature.pivot` était déclaré depuis A′ sans aucun consommateur. Conséquence mesurée : le
bouton « Enregistrer ma voix » du synthesizer produit un `recorded_voice.webm` que le serveur
refusait (« Format non supporté ») depuis février. Désormais une nature déclare `to_pivot` —
ce qu'elle admet À CONDITION de le convertir — et `add_file_to_library` range le fichier dans
son pivot.
"""
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from wama.media_library.natures import ASSET_NATURES, natures_as_json


def _ffmpeg():
    try:
        from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe
        return get_ffmpeg_exe()
    except Exception:
        return shutil.which('ffmpeg')


def _webm_bytes(seconds=1):
    """Un vrai fichier webm/opus — ce que produit `MediaRecorder` dans un navigateur."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / 'rec.webm'
        subprocess.run([_ffmpeg(), '-nostdin', '-y', '-f', 'lavfi', '-i',
                        f'sine=frequency=220:duration={seconds}', '-c:a', 'libopus', str(out)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
        return out.read_bytes()


class PivotDeclarationTest(TestCase):
    def test_spoken_natures_accept_a_browser_recording_through_their_pivot(self):
        for key in ('voice', 'speech'):
            nature = ASSET_NATURES[key]
            self.assertEqual(nature.pivot, 'wav')
            self.assertIn('webm', nature.to_pivot, key)
            self.assertNotIn('webm', nature.extensions, f'{key} ne STOCKE jamais du webm')

    def test_the_add_gesture_advertises_what_it_converts(self):
        self.assertIn('webm', natures_as_json()['voice']['extensions'])

    def test_a_nature_without_to_pivot_is_unchanged(self):
        self.assertEqual(natures_as_json()['audio_music']['extensions'],
                         list(ASSET_NATURES['audio_music'].extensions))


def _map(color, size=(16, 8), mode='RGB'):
    from io import BytesIO

    from PIL import Image
    out = BytesIO()
    Image.new(mode, size, color).save(out, 'PNG')
    return out.getvalue()


def _archive(files) -> bytes:
    from io import BytesIO
    from zipfile import ZipFile
    out = BytesIO()
    with ZipFile(out, 'w') as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return out.getvalue()


class AMaterialIsStoredAsOneFileTest(TestCase):
    """2026-12-28 — a material is published as an archive of images named by convention; the library keeps ONE
    `.glb` that states it (`common/utils/material3d`)."""

    def setUp(self):
        self.user = get_user_model().objects.create_user('material_user', password='x')

    def _add(self, files=None, name='Bois.zip', data=None, **said):
        from wama.media_library.services import add_file_to_library
        return add_file_to_library(self.user, 'material', uploaded=SimpleUploadedFile(
            name, data if data is not None else _archive(files)), **said)

    def _document(self, path):
        """(the glTF document, its images decoded) — read by hand: the format, not our writer."""
        import json
        import struct
        from io import BytesIO

        from PIL import Image
        raw = Path(path).read_bytes()
        magic, version, length = struct.unpack('<4sII', raw[:12])
        self.assertEqual((b'glTF', 2, len(raw)), (magic, version, length))
        size = struct.unpack('<I', raw[12:16])[0]
        document, blob = json.loads(raw[20:20 + size]), raw[28 + size:]
        images = {}
        for image in document['images']:
            view = document['bufferViews'][image['bufferView']]
            images[image['name']] = Image.open(BytesIO(blob[view['byteOffset']:][:view['byteLength']]))
        return document, images

    def test_the_maps_of_two_publishers_give_the_same_material(self):
        ambient = self._add({'Wood049_1K-PNG_Color.png': _map((200, 100, 50)),
                             'Wood049_1K-PNG_NormalGL.png': _map((128, 200, 255)),
                             'Wood049_1K-PNG_NormalDX.png': _map((128, 55, 255)),
                             'Wood049_1K-PNG_Roughness.png': _map(90, mode='L'),
                             'Wood049_1K-PNG_AmbientOcclusion.png': _map(240, mode='L'),
                             'Wood049_1K-PNG_Displacement.png': _map(30, mode='L'),
                             'Wood049.png': _map((1, 2, 3)), 'readme.txt': b'x'}, attributes={'tile_size': '2,5'})
        haven = self._add({'textures/brick_wall_diff_1k.png': _map((200, 100, 50)),
                           'textures/brick_wall_nor_dx_1k.png': _map((128, 55, 255)),
                           'textures/brick_wall_arm_1k.png': _map((240, 90, 7))}, name='Brique.zip')
        self.assertTrue(ambient.file.name.endswith('.glb'), ambient.file.name)
        self.assertEqual({'maps': ['color', 'normal', 'roughness', 'occlusion', 'height'],
                          'definition': '16 × 8', 'tile_size': 2.5}, ambient.attributes)
        self.assertEqual(['color', 'normal', 'roughness', 'metalness', 'occlusion'], haven.attributes['maps'])
        for asset, metal in ((ambient, 255), (haven, 7)):
            document, images = self._document(asset.file.path)
            with self.subTest(asset=asset.name):
                self.assertEqual((128, 200, 255), images['normal'].convert('RGB').getpixel((3, 3)),
                                 'DirectX normals are turned over')
                self.assertEqual((240, 90, metal),
                                 images['occlusion-roughness-metalness'].convert('RGB').getpixel((3, 3)))
                surface = document['materials'][0]['pbrMetallicRoughness']
                self.assertEqual(1.0 if asset is haven else 0.0, surface['metallicFactor'],
                                 'a material that says nothing about metal is not metal')

    def test_the_sphere_that_wears_it_opens_in_an_independent_reader(self):
        import numpy as np
        import trimesh
        asset = self._add({'a_color.png': _map((9, 9, 9))})
        mesh = trimesh.load(asset.file.path, force='mesh')
        np.testing.assert_allclose([[-0.5] * 3, [0.5] * 3], mesh.bounds, atol=1e-6)
        self.assertGreater(float((mesh.face_normals * mesh.triangles_center).sum(1).min()), 0,
                           'its faces look outwards')

    def test_what_is_not_a_material_is_refused_with_its_reason(self):
        from wama.common.services.ui_smoke_matching import witness_glb
        from wama.media_library.services import LibraryAddRefused
        cases = {'not a zip': ({'data': b'nothing'}, 'illisible'),
                 'no colour': ({'files': {'a_normal.png': _map((1, 1, 1))}}, 'couleur'),
                 'a colour WAMA cannot read': ({'files': {'a_diff_1k.exr': b'x'}}, 'a_diff_1k.exr'),
                 'a broken image': ({'files': {'a_color.png': b'x'}}, 'a_color.png'),
                 'too many files': ({'files': {f'{i}.txt': b'' for i in range(201)}}, '201'),
                 'an object': ({'name': 'cube.glb', 'data': witness_glb()}, "n'est pas un fichier")}
        for label, (given, said) in cases.items():
            with self.subTest(case=label), self.assertRaises(LibraryAddRefused) as refused:
                self._add(**{'files': None, **given})
            self.assertIn(said, str(refused.exception), label)

    def test_a_stored_material_is_added_again_as_it_is(self):
        first = self._add({'a_color.png': _map((9, 9, 9))})
        again = self._add(name='copie.glb', data=Path(first.file.path).read_bytes())
        self.assertEqual(first.attributes, again.attributes)

    def test_an_archive_bigger_than_its_bound_is_stopped_while_read(self):
        from unittest import mock

        from wama.common.utils import material3d
        from wama.media_library.services import LibraryAddRefused
        with mock.patch.object(material3d, 'MOST_BYTES', 10), self.assertRaises(LibraryAddRefused):
            self._add({'a_color.png': _map((9, 9, 9))})


@skipUnless(_ffmpeg(), 'ffmpeg absent')
class RecordedVoiceIsStoredAsWavTest(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('pivot_user', password='x')

    def test_add_file_to_library_converts_webm_to_wav(self):
        from wama.media_library.services import add_file_to_library
        asset = add_file_to_library(self.user, 'voice', name='Recorded',
                                    uploaded=SimpleUploadedFile('recorded_voice.webm', _webm_bytes()))
        self.assertTrue(asset.file.name.endswith('.wav'), asset.file.name)
        with open(asset.file.path, 'rb') as fh:
            self.assertEqual(fh.read(4), b'RIFF')
        self.assertAlmostEqual(asset.duration or 0, 1.0, delta=0.3)

    def test_a_converted_file_of_the_user_space_keeps_its_origin(self):
        """Lineage (2026-12-26, `ROUTE §10.7.17`): converted to the pivot or moved as is, an asset made
        from a file of the user's space says which one; a file straight from the browser has none."""
        from django.test import override_settings
        from wama.common.models import LineageLink
        from wama.media_library.services import add_file_to_library

        def origins(asset):
            return list(LineageLink.objects.filter(derived_object_type='UserAsset',
                                                   derived_object_id=str(asset.pk))
                        .values_list('source_path', 'gesture'))
        with tempfile.TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            rel = f'users/{self.user.pk}/temp/said.webm'
            source = Path(media) / rel
            source.parent.mkdir(parents=True)
            source.write_bytes(_webm_bytes())
            asset = add_file_to_library(self.user, 'voice', name='Said', source=source)
            self.assertTrue(asset.file.name.endswith('.wav'), asset.file.name)
            self.assertEqual([(rel, 'library.add_file')], origins(asset))
            sent = add_file_to_library(self.user, 'voice', name='Sent',
                                       uploaded=SimpleUploadedFile('sent.webm', _webm_bytes()))
            self.assertEqual([], origins(sent))

    def test_an_unreadable_recording_is_refused_with_a_message(self):
        from wama.media_library.services import LibraryAddRefused, add_file_to_library
        with self.assertRaises(LibraryAddRefused):
            add_file_to_library(self.user, 'voice', name='Broken',
                                uploaded=SimpleUploadedFile('broken.webm', b'not audio'))

    def test_the_add_card_route_accepts_a_recording_with_its_name(self):
        """Le geste RÉEL : ce que poste la card d'ajout commune (`library-add.js`) — page
        médiathèque ET fenêtre commune — quand on enregistre au micro puis nomme la voix."""
        from django.urls import reverse
        from wama.media_library.models import UserAsset
        self.client.force_login(self.user)
        response = self.client.post(reverse('media_library:api_upload'), {
            'asset_type': 'voice', 'name': 'My recording',
            'file': SimpleUploadedFile('Enregistrement 2026-09-30.webm', _webm_bytes(),
                                       content_type='audio/webm'),
        })
        self.assertEqual(response.status_code, 200, response.content)
        asset = UserAsset.objects.get(pk=response.json()['id'])
        self.assertEqual((asset.asset_type, asset.name), ('voice', 'My recording'))
        self.assertTrue(asset.file.name.endswith('.wav'))

    def test_the_synthesizer_has_no_voice_route_of_its_own_any_more(self):
        """R89 : la voix s'ajoute par la médiathèque ; la route propre à l'app a disparu."""
        from django.urls import NoReverseMatch, reverse
        for name in ('list_custom_voices', 'upload_custom_voice', 'delete_custom_voice'):
            with self.assertRaises(NoReverseMatch, msg=name):
                reverse(f'synthesizer:{name}')
