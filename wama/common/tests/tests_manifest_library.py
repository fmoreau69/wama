"""Kind `library` — l'extraction mécanique et sa projection tiennent ce qu'elles promettent.

POURQUOI CE FICHIER (2026-09-07) : le premier semis MÉCANIQUE de 12 moteurs (« un moteur est
une librairie », décision Fabien) a fait échouer la projection au 6ᵉ manifeste — `DataError`,
`value too long for type character varying(128)`. Quatre paquets (`kokoro`, `python-doctr`,
`sam3`, `suno-bark`) mettent le TEXTE INTÉGRAL de leur licence (1 à 11 Ko) dans le champ
`License` des métadonnées, et l'extracteur le recopiait dans `identity.license` — un champ
que le registre projette dans un IDENTIFIANT de 128 caractères. Aucun test ne tenait ce kind.

Ce qui est tenu ici :
  • `licence_courte` rend un IDENTIFIANT ou None — jamais un texte (l'ordre déclaré →
    déduit : expression PEP 639, champ court, classifieur Trove, rien) ;
  • le validateur REFUSE un manifeste dont la licence est un texte — l'export l'aurait
    refusé au lieu de l'écrire ;
  • invariant de CORPUS : aucun manifeste `library` du dépôt ne porte un texte de licence.
"""
import json
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase

import sys
from unittest import skipUnless

from wama.common.manifests.builtin.library import (
    AUTHOR_MAX, LICENCE_MAX, author_name, licence_courte, validate_library_body,
)


class _Meta:
    """Stub des métadonnées `importlib.metadata` : `get` + `get_all`, rien d'autre."""

    def __init__(self, **champs):
        self._c = champs

    def get(self, cle, defaut=None):
        v = self._c.get(cle)
        return v if isinstance(v, str) else defaut

    def get_all(self, cle):
        v = self._c.get(cle)
        return list(v) if isinstance(v, (list, tuple)) else None


TEXTE_APACHE = "Apache License\nVersion 2.0, January 2004\n" + ("x" * 11000)


class LicenceCourteTest(SimpleTestCase):

    def test_l_expression_PEP_639_gagne_sur_tout(self):
        m = _Meta(**{'License-Expression': 'MIT', 'License': TEXTE_APACHE,
                     'Classifier': ['License :: OSI Approved :: Apache Software License']})
        self.assertEqual(licence_courte(m), 'MIT')

    def test_un_champ_License_court_est_un_identifiant(self):
        self.assertEqual(licence_courte(_Meta(License='AGPL-3.0')), 'AGPL-3.0')

    def test_un_TEXTE_de_licence_n_est_jamais_rendu__le_classifieur_prend_le_relais(self):
        """Le défaut vécu : kokoro / python-doctr / sam3 — texte de 7 à 11 Ko, classifieur propre."""
        m = _Meta(License=TEXTE_APACHE,
                  Classifier=['Programming Language :: Python :: 3',
                              'License :: OSI Approved :: Apache Software License'])
        self.assertEqual(licence_courte(m), 'Apache Software License')

    def test_un_texte_sans_classifieur_rend_None__une_licence_inconnue_se_dit(self):
        """`suno-bark` : 1 061 caractères de texte, aucun classifieur → None, pas un texte."""
        self.assertIsNone(licence_courte(_Meta(License='x' * 1061)))

    def test_un_champ_court_mais_multiligne_est_un_texte(self):
        self.assertIsNone(licence_courte(_Meta(License='MIT License\nCopyright (c) 2024')))

    def test_rien_rend_None(self):
        self.assertIsNone(licence_courte(_Meta()))

    def test_jamais_plus_long_que_le_registre(self):
        m = _Meta(**{'License-Expression': 'A' * 500})
        self.assertLessEqual(len(licence_courte(m)), LICENCE_MAX)


class ValidateurLibraryTest(SimpleTestCase):

    def _body(self, licence):
        return {'identity': {'version': '1.0', 'license': licence},
                'install': {'pip': 'x==1.0'}}

    def test_une_licence_texte_est_REFUSEE(self):
        errs = validate_library_body(self._body(TEXTE_APACHE))
        self.assertTrue(any('TEXTE' in e for e in errs), errs)

    def test_une_licence_identifiant_passe(self):
        self.assertEqual(validate_library_body(self._body('MIT')), [])

    def test_une_licence_absente_passe(self):
        self.assertEqual(validate_library_body(self._body(None)), [])

    def test_what_validating_accepts_is_said_to_the_administrator(self):
        """2026-12-24 (Fabien, validating onnx2torch-py313 : « je n'ai rien eu à accepter ») : the
        human decisions a library proposal carries are shown by the queue (`proposals.plan`,
        `ManifestKind.accepts`) — an ordinary install shows none."""
        from wama.common.manifests.kinds import get_kind
        accepts = get_kind('library').accepts
        self.assertEqual([], accepts({'body': self._body('MIT')}))
        said = accepts({
            'requires': [{'kind': 'library', 'key': 'beartype'}, {'kind': 'model', 'key': 'm'}],
            'body': {**self._body('MIT'),
                     'install': {'pip': 'x==1.0', 'environments': {'audio_sep': 'x==1.0'}},
                     'constraints': {'no_deps': True, 'unmet_requirements': ['onnx-weekly'],
                                     'pip': ['numpy==2.3.5'], 'build_isolation': False}}})
        for expected in ('onnx-weekly', 'no_deps', 'numpy==2.3.5', '--no-build-isolation',
                         '« audio_sep »', 'requises : beartype'):
            self.assertTrue(any(expected in line for line in said), (expected, said))
        self.assertFalse(any(line.endswith(', m') for line in said), said)
        # 2026-12-29 (Fabien : « je ne valide rien tant qu'on n'est pas sûr de là où ça s'installe ») :
        # each place with its version, and whether validating leads to a NEW environment.
        from wama.common.tests.helpers import fake_environments
        with fake_environments(('main', 'linux', {}), ('side', 'linux', {})):
            places = accepts({'body': {**self._body('MIT'), 'install': {'pip': 'x==1.0', 'environments': {
                'main': 'x==1.0', 'side': 'x==2.0', 'brand_new': 'x==3.0'}}}})
        for expected, line in zip(('x==1.0 dans l\'environnement principal « main »',
                                   '« side » : il existe déjà', '« brand_new » : il n\'existe pas encore'),
                                  places, strict=True):
            self.assertIn(expected, line)


class CorpusLibraryTest(SimpleTestCase):
    """Invariant sur les FICHIERS du dépôt : ce que l'export a écrit doit se projeter."""

    def test_aucun_manifeste_library_ne_porte_un_texte_de_licence(self):
        dossier = Path(settings.BASE_DIR) / 'manifests' / 'libraries'
        fautifs = []
        for f in sorted(dossier.glob('*.json')):
            m = json.loads(f.read_text(encoding='utf-8'))
            lic = ((m.get('body') or {}).get('identity') or {}).get('license')
            if lic and (len(str(lic)) > LICENCE_MAX or '\n' in str(lic)):
                fautifs.append(f'{f.name} ({len(str(lic))} car.)')
        self.assertEqual(fautifs, [], 'manifeste(s) library à licence-TEXTE — ré-exporter '
                                      'depuis venv_linux après le correctif de l’extracteur')

    def test_no_library_manifest_carries_an_author_longer_than_the_registry(self):
        folder = Path(settings.BASE_DIR) / 'manifests' / 'libraries'
        offenders = []
        for f in sorted(folder.glob('*.json')):
            m = json.loads(f.read_text(encoding='utf-8'))
            author = ((m.get('body') or {}).get('identity') or {}).get('author')
            if author and len(str(author)) > AUTHOR_MAX:
                offenders.append(f'{f.name} ({len(str(author))} car.)')
        self.assertEqual(offenders, [], 'ré-exporter depuis venv_linux (`author_name` le borne)')


# Douze « Nom <adresse> », la forme qu'a `pydantic` (513 caractères) : seul `Author-email` rempli.
_MANY_AUTHORS = ', '.join(f'Contributor Number{i} <contributor{i}@example.org>' for i in range(12))


class AuthorNameTest(SimpleTestCase):
    """L'auteur tient dans le registre (`Library.author`, 200) sans rien inventer (2026-11-06)."""

    def test_a_declared_author_that_fits_is_kept_as_declared(self):
        self.assertEqual('Jane Doe <jane@example.org>',
                         author_name(_Meta(**{'Author-email': 'Jane Doe <jane@example.org>'})))
        self.assertEqual('GGML', author_name(_Meta(Author='GGML', **{'Author-email': 'x <x@y.z>'})))

    def test_too_long_keeps_whole_names_without_addresses_and_marks_the_cut(self):
        author = author_name(_Meta(**{'Author-email': _MANY_AUTHORS}))
        self.assertLessEqual(len(author), AUTHOR_MAX)
        self.assertNotIn('@', author)
        self.assertTrue(author.startswith('Contributor Number0, Contributor Number1'), author)
        self.assertTrue(author.endswith(' …'), author)

    def test_nothing_declared_gives_none(self):
        self.assertIsNone(author_name(_Meta()))

    def test_the_validator_rejects_an_author_too_long_for_the_registry(self):
        body = {'identity': {'version': '1.0', 'author': 'x' * (AUTHOR_MAX + 1)},
                'install': {'pip': 'x==1.0'}}
        self.assertTrue(any('author' in e for e in validate_library_body(body)))


class EveryImportedLibraryIsSeededTest(SimpleTestCase):
    """Décision de Fabien (2026-11-06) : « si des librairies sont utilisées dans les applications
    de WAMA, elles doivent être dans le registre des librairies ». Ce qui est tenu ici :
      • la mesure lit les TROIS mondes et ignore le code tiers vendorisé (ses imports sont ses
        dépendances) ;
      • rien ne reste à semer (`library_index.unseeded()`) ;
      • un import sans distribution installée est DÉCLARÉ ici, avec sa raison — la liste ne fait
        que descendre (un module résolu ou retiré la fait rougir : retirer sa ligne).
    Les deux derniers lisent le venv : le corpus `library` s'extrait de venv_linux, le runtime."""

    UNRESOLVED = {
        'django_redis': "chemin Redis de la console, paquet absent des deux venvs (`mecanismes.py`, "
                        "mécanisme `console`) — mort",
        'locate_anything_worker': "script de WAMA (`scripts/`), chargé par le backend — pas une "
                                  "librairie",
        'pylsl': "librairie du poste d'acquisition : `wama_data/relay_lsl.py` y est copié, le serveur ne l'importe pas",
        'relay': "module de WAMA (`wama_data/relay.py`), copié sur le poste à côté du branchement qui l'importe",
        'role_utils': "module de WAMA (`wama-dev-ai/`, dossier jamais importé par son nom), mis sur le chemin "
                      "par `tests_dev_ai_task_role`",
        'rtmaps': "paquet Python que RTMaps installe avec lui sur le poste (`wama_data/relay_rtmaps.py`)",
        # `pypdf` en est sorti le 2026-12-01 : le repli mort de `media_probe` est retiré, avec PyPDF2.
        # `rosbags` en est sorti le 2026-11-06 : installé par la route (décision de Fabien).
    }

    def test_the_scan_reads_the_three_worlds_and_skips_the_vendored_engines(self):
        from wama.common.services.library_index import RACINES, code_files
        self.assertEqual({'wama', 'wama_lab', 'wama_data'}, set(RACINES))
        vendor = Path(settings.BACKEND_VENDOR_DIR)
        files = list(code_files())
        self.assertFalse([f for f in files if f.is_relative_to(vendor)])
        self.assertTrue(any(f.is_relative_to(Path(settings.BASE_DIR) / 'wama_data') for f in files))
        # The sandbox TWINS are copies of their source (2026-12-01) : never scanned.
        from wama.common.sandbox import sandbox_labels
        twins = [Path(settings.BASE_DIR) / 'wama' / label for label in sandbox_labels()]
        self.assertFalse([f for f in files for twin in twins if f.is_relative_to(twin)])

    @skipUnless(sys.platform.startswith('linux'), 'le corpus library s’extrait de venv_linux')
    def test_every_distribution_the_code_imports_is_in_the_registry(self):
        from wama.common.services.library_index import unseeded
        self.assertEqual([], unseeded(), 'semer par la route : manifest_export --kind library <clé>')

    @skipUnless(sys.platform.startswith('linux'), 'le corpus library s’extrait de venv_linux')
    def test_the_imports_without_a_distribution_are_the_declared_ones(self):
        from wama.common.services.library_index import non_resolus
        self.assertEqual(sorted(self.UNRESOLVED), non_resolus())


class JambeBackendsDesRequiresTest(TestCase):
    """La 2ᵉ jambe du `requires` d'app : modèle → backend résolu → paquets déclarés → librairies.

    POURQUOI (2026-09-07) : depuis que les backends vivent au substrat, la jambe « le dossier de
    l'app importe » ne voit plus torch/diffusers/soundfile — les 8 manifestes d'apps à backends
    perdaient leurs librairies au premier export. La dépendance suit le lien DÉCLARÉ, pas
    l'emplacement d'un fichier. Sème ses cas (la base de test est vide) ; ne dépend d'aucune
    distribution installée dans CE venv : `PIP_PACKAGES` nomme des distributions directement.
    """

    def _semer(self, cle, moteur):
        from wama.model_manager.models import AIModel
        return AIModel.objects.create(          # même semis que tests_backend_inventory
            model_key=cle, name=cle, model_type='image', source=cle.split(':')[0],
            is_available=True, is_downloaded=True,
            composition={'runtime': {'engine': moteur}})

    def test_un_modele_resolu_apporte_les_distributions_de_son_backend(self):
        """`deepface` : un seul backend le pilote, `PIP_PACKAGES = ['deepface', 'tf-keras>=2.21']`
        — `deepface` est semé au corpus, `tf-keras` ne l'est pas : seule la semée est citée."""
        from wama.common.services.library_index import librairies_des_backends, semees
        self.assertIn('deepface', semees(), 'le cas suppose deepface semé au corpus')
        self._semer('face_analyzer:deepface-age', 'deepface')
        libs = librairies_des_backends(['face_analyzer:deepface-age'])
        self.assertIn('deepface', libs)
        self.assertNotIn('tf-keras', libs, 'une distribution NON semée ne se cite pas')

    def test_un_modele_sans_backend_n_apporte_rien(self):
        from wama.common.services.library_index import librairies_des_backends
        self._semer('x:sans-moteur', '')
        self.assertEqual(librairies_des_backends(['x:sans-moteur', 'x:inexistant']), [])

    def test_le_socle_plateforme_reste_exclu(self):
        """`diffusers` déclare `REQUIRED_PACKAGES = ['torch', 'diffusers', 'numpy']` : numpy est
        du SOCLE — jamais cité, même semé (même règle que la 1ʳᵉ jambe)."""
        from wama.common.services.library_index import librairies_des_backends, platform_libraries
        self._semer('imager:qwen-image-2', 'diffusers')
        libs = librairies_des_backends(['imager:qwen-image-2'])
        self.assertIn('numpy', platform_libraries())
        self.assertFalse(set(libs) & platform_libraries(), libs)


class ModelLibrariesSinglePathTest(TestCase):
    """Modèle → librairies : UNE dérivation (`library_index.model_libraries`), que lisent le
    manifeste de modèle et la jambe backends d'une app (2026-11-06).

    Le manifeste de modèle avait SA lecture : le premier backend du moteur, et les noms de
    `pip_install_spec` pris pour des distributions. Mesuré ce jour-là : 124 manifestes de modèle
    sur 627 ne requéraient pas ce que la jambe d'app leur trouvait — `reader:doctr` sans
    `python-doctr`, pyannote sans `pyannote-audio`, les modèles `loaded_by` sans rien.
    """

    def test_a_pip_specifier_names_its_distribution(self):
        """`pyannote.audio>=3.3.1` : la lecture coupée au seul `==` gardait la contrainte."""
        from wama.common.services.library_index import seeded_libraries
        self.assertEqual(['pyannote-audio'],
                         seeded_libraries(distributions=['pyannote.audio>=3.3.1']))

    def test_an_import_name_is_read_through_the_installed_distribution(self):
        """`doctr` est un nom d'IMPORT ; la librairie semée est `python-doctr`. Contre-épreuve :
        lu comme un nom de distribution, il ne désigne rien."""
        from wama.common.services.library_index import seeded_libraries
        self.assertEqual(['python-doctr'], seeded_libraries(modules=['doctr']))
        self.assertEqual([], seeded_libraries(distributions=['doctr']))

    def test_the_engine_reads_the_distribution_the_venv_installs_for_it(self):
        """`onnxruntime` est AUSSI semé (la version processeur) : le requérir pousserait à
        l'installer à côté de la version GPU, qu'elle masque (patch n° 10). Le moteur se lit
        donc d'abord comme un nom d'import."""
        from wama.common.services.library_index import engine_libraries, semees
        self.assertIn('onnxruntime', semees(), 'le cas suppose les deux semées')
        self.assertEqual(['onnxruntime-gpu'], engine_libraries('onnxruntime'))
        self.assertEqual(['faster-whisper'], engine_libraries('faster-whisper'))
        self.assertEqual([], engine_libraries('moteur-fantome'))

    def test_a_backend_requires_what_its_install_contract_names(self):
        """`DoctrBackend` ne déclare que `REQUIRED_PACKAGES = ['doctr']` : la librairie se lit
        par son nom d'import (le manifeste de `reader:doctr` sortait sans elle)."""
        # La classe NOMMÉE : depuis le 2026-11-07 `doctr` a deux backends (le lecteur et le
        # classifieur d'orientation), et le moteur seul ne désigne plus l'un d'eux.
        from wama.common.backends.doctr_backend import DocTRBackend
        from wama.common.services.library_index import executor_libraries
        self.assertEqual(['python-doctr'], executor_libraries(DocTRBackend))

    def _row(self, key, runtime):
        from wama.model_manager.models import AIModel
        return AIModel.objects.create(model_key=key, name=key, model_type='vision',
                                      source=key.split(':')[0], is_available=True,
                                      is_downloaded=True, composition={'runtime': runtime})

    def test_the_app_leg_contains_the_model_leg(self):
        from wama.common.services.library_index import librairies_des_backends, model_libraries
        row = self._row('reader:doctr', {'engine': 'doctr'})
        model = model_libraries(row)
        self.assertEqual(['python-doctr'], model)
        self.assertTrue(set(model) <= set(librairies_des_backends(['reader:doctr'])))

    def test_a_loader_brings_its_engine_not_every_import_of_its_module(self):
        """Le banc importe aussi ultralytics et transformers pour d'AUTRES mesures que LPIPS :
        la jambe d'app ne mesure pas le module d'un `loaded_by`, elle prend son moteur."""
        from wama.common.services.library_index import librairies_des_backends
        self._row('pytorch_download:lpips-alexnet',
                  {'engine': 'lpips', 'loaded_by': 'wama.model_manager.services.bench'})
        self.assertEqual(['lpips'], librairies_des_backends(['pytorch_download:lpips-alexnet']))


class LibraryRoleTest(TestCase):
    """2026-11-16 (décision de Fabien), six rôles depuis le 2026-11-17 (`LIBRARY_ROLES`) : le rôle
    d'une librairie est une étiquette de lecture DÉCLARÉE à son manifeste (`identity.role`), gardée par l'extraction et
    projetée au registre ; il ne se calcule pas (un moteur isolé ne se voit pas d'ici)."""

    @staticmethod
    def _manifest(role=None):
        identity = {'version': '1.0', **({'role': role} if role else {})}
        return {'manifest_kind': 'library', 'key': 'role-probe', 'name': 'role-probe',
                'body': {'identity': identity, 'install': {'pip': 'role-probe==1.0'}}}

    def test_a_role_outside_the_vocabulary_is_an_error(self):
        from wama.common.manifests.builtin import library
        self.assertEqual([], library.validate_library_body(self._manifest('engine')['body']))
        self.assertEqual([], library.validate_library_body(self._manifest()['body']))
        errors = library.validate_library_body(self._manifest('moteur')['body'])
        self.assertTrue(any('identity.role' in e for e in errors), errors)

    def test_the_projection_writes_the_role_and_an_absent_role_stays_empty(self):
        from wama.common.manifests.builtin import library
        from wama.common.models import Library
        library.write_back_library(self._manifest('engine'), apply=True)
        self.assertEqual('engine', Library.objects.get(key='role-probe').role)
        library.write_back_library(self._manifest(), apply=True)
        self.assertEqual('', Library.objects.get(key='role-probe').role)

    def test_the_extraction_keeps_the_role_the_corpus_states(self):
        """Les métadonnées d'un paquet ne disent pas son rôle : sans cette reprise, la prochaine
        extraction l'effacerait. Sans rôle déclaré, la clé est ABSENTE (le corpus ne périme pas)."""
        from unittest import mock

        from wama.common.manifests.builtin import library
        from wama.common.services import library_index
        stated = {'source': {'type': 'extract'}, 'body': {'identity': {'role': 'platform'}, 'install': {'pip': 'x'}}}
        # Le monde se mesure sur tout le code (une minute et demie) : hors de ce test.
        world = mock.patch.object(library_index, 'measured_world', lambda dist: 'transverse')
        world.start()
        self.addCleanup(world.stop)
        with mock.patch.object(library, 'corpus_manifest', lambda key: stated):
            self.assertEqual('platform', library.extract_library('django')['body']['identity']['role'])
        silent = {'source': {'type': 'extract'}, 'body': {'identity': {'role': 'nonsense'}, 'install': {'pip': 'x'}}}
        with mock.patch.object(library, 'corpus_manifest', lambda key: silent):
            self.assertNotIn('role', library.extract_library('django')['body']['identity'])
        # 2026-12-16 : a library the corpus does not know yet keeps the role its validated manifest
        # gave the registry — the first extraction, at « Valider », lost it (clearvoice's four).
        from wama.common.models import Library
        Library.objects.update_or_create(key='django', defaults={'role': 'processing'})
        with mock.patch.object(library, 'corpus_manifest', lambda key: None):
            self.assertEqual('processing',
                             library.extract_library('django')['body']['identity']['role'])
        with mock.patch.object(library, 'corpus_manifest', lambda key: stated):
            self.assertEqual('platform', library.extract_library('django')['body']['identity']['role'],
                             'what the corpus states comes first')
        with mock.patch.object(library, 'corpus_manifest', lambda key: silent):
            self.assertNotIn('role', library.extract_library('django')['body']['identity'],
                             'a library the corpus knows without a role does not take it back from the registry')

    def test_every_library_of_the_corpus_states_a_role_of_the_vocabulary(self):
        """Un rôle se déclare à la naissance d'une librairie (2026-11-17, « que ce fonctionnement
        soit pérenne ») : une librairie semée sans rôle rougit ici — la déclarer, jamais la laisser."""
        from wama.common.manifests.builtin.library import LIBRARY_ROLES
        from wama.common.manifests.corpus import corpus_manifests
        read = 0
        for path, manifest in corpus_manifests('library'):
            read += 1
            role = ((manifest.get('body') or {}).get('identity') or {}).get('role')
            self.assertIn(role, LIBRARY_ROLES, f'{path.name} : identity.role à déclarer')
        self.assertTrue(read, 'corpus vide : la garde ne mesurerait rien')

    def test_an_app_library_serves_one_world(self):
        """Une librairie de PLUSIEURS mondes n'est pas une librairie d'app (concile, 2026-11-17) : son
        monde mesuré, écrit dans l'enveloppe par l'extraction, dit laquelle — jamais transverse."""
        from wama.common.manifests.corpus import corpus_manifests
        apps = 0
        for path, manifest in corpus_manifests('library'):
            if ((manifest.get('body') or {}).get('identity') or {}).get('role') == 'app':
                apps += 1
                self.assertIn(manifest.get('world'), ('media', 'data', 'lab'), path.name)
        self.assertTrue(apps, 'aucune librairie app : la garde ne mesurerait rien')


class LibraryEnvironmentsManifestTest(TestCase):
    """Multi-venv (decision of Fabien, 2026-12-06): a library DECLARES the environments it must live
    in (`install.environments`), the projection writes them to the registry, and validating it adds
    an environment WAMA does not know yet to `scripts/wama_services.sh` — the route writes it, never
    a hand. The dry run only says so. Fake declaration (`helpers.fake_environments`)."""

    @staticmethod
    def _manifest(environments):
        return {'manifest_kind': 'library', 'key': 'env-probe', 'name': 'env-probe',
                'body': {'identity': {'version': '2.0'},
                         'install': {'pip': 'env-probe==2.0', 'environments': environments}}}

    def test_the_form_of_the_environments_is_checked(self):
        from wama.common.manifests.builtin import library
        body = self._manifest({'flux': 'env-probe==2.0'})['body']
        self.assertEqual([], library.validate_library_body(body))
        for wrong in ({}, {'Flux-3': 'env-probe==2.0'}, {'flux': 'other-lib==2.0'}, {'flux': ''}):
            self.assertTrue(library.validate_library_body(self._manifest(wrong)['body']), wrong)
        vendored = {'identity': {'version': '1'}, 'install': {
            'vendor': {'repo': 'a/b', 'commit': '0' * 40}, 'environments': {'flux': 'x==1'}}}
        self.assertTrue(any('vendorisée' in e for e in library.validate_library_body(vendored)))

    def test_validating_adds_a_new_environment_and_the_dry_run_writes_nothing(self):
        from wama.common.manifests.builtin import library
        from wama.common.models import Library
        from wama.common.tests.helpers import fake_environments
        from wama.common.utils import service_supervision as supervision
        manifest = self._manifest({'flux': 'env-probe==2.0'})
        with fake_environments(('main', 'linux', {})) as root:
            script = root / 'scripts' / 'wama_services.sh'
            before = script.read_text(encoding='utf-8')
            plan = library.write_back_library(manifest)
            self.assertEqual(['flux'], plan['would_add_environments'])
            self.assertEqual(before, script.read_text(encoding='utf-8'))
            done = library.write_back_library(manifest, apply=True)
            self.assertEqual(['flux'], done['added_environments'])
            self.assertEqual(['main', 'flux'], list(supervision.declared_environments()))
            again = library.write_back_library(manifest, apply=True)
            self.assertNotIn('added_environments', again)
        lib = Library.objects.get(key='env-probe')
        self.assertEqual({'flux': 'env-probe==2.0'}, lib.targets())
        self.assertFalse(lib.is_allowed, 'the projection never allows')

    def test_a_library_without_environments_targets_the_reference_alone(self):
        """Counter-proof: nothing declared, nothing written — the reference at `install.pip`."""
        from wama.common.manifests.builtin import library
        from wama.common.models import Library
        from wama.common.tests.helpers import fake_environments
        manifest = self._manifest({})
        manifest['body']['install'].pop('environments')
        with fake_environments(('main', 'linux', {})) as root:
            before = (root / 'scripts' / 'wama_services.sh').read_text(encoding='utf-8')
            library.write_back_library(manifest, apply=True)
            self.assertEqual(before, (root / 'scripts' / 'wama_services.sh').read_text(encoding='utf-8'))
            self.assertEqual({'main': 'env-probe==2.0'}, Library.objects.get(key='env-probe').targets())

    def test_a_library_lives_in_the_reference_unless_it_lives_elsewhere_only(self):
        """`home_environment`: the venv that installing, removing and the page aim at when nothing
        names another — the same one for the three gestures."""
        from wama.common.models import Library
        from wama.common.tests.helpers import fake_environments
        with fake_environments(('main', 'linux', {}), ('flux', 'missing', {})):
            rows = [Library(key='x', pip_spec='x==1', environment_specs=specs) for specs in
                    ({}, {'flux': 'x==1'}, {'flux': 'x==2'}, {'flux': 'x==1', 'main': 'x==1'})]
            homes, targets = [r.home_environment() for r in rows], [r.targets() for r in rows]
        self.assertEqual(['main', 'flux', 'main', 'main'], homes)
        # 2026-12-29 : `install.pip` at a version no declared environment has speaks of the reference —
        # transformers and seven others, carried by both venvs, were no longer followed there.
        self.assertEqual({'main': 'x==1', 'flux': 'x==2'}, targets[2])
        self.assertEqual({'flux': 'x==1'}, targets[1], 'a library that lives elsewhere only')

    def test_what_the_route_measured_is_written_and_a_new_environment_names_only_itself(self):
        """`write_settled_install`: constraints that fit the reference, else the measured
        environment. For a NEW one the other versions of its stack are NOT constraints of this
        library (a constraint holds for all its environments and asks for nothing, 2026-12-07):
        each is its own library's declaration (`companion_manifests`). A refused stack writes
        nothing."""
        from wama.common.manifests.builtin.library import write_settled_install
        fits = write_settled_install(self._manifest({}),
                                     {'constraints': {'pip': ['shared-lib==1.0']}})
        new = write_settled_install(self._manifest({}), {'environment': {
            'environment': 'probe_lib', 'new': True, 'companions': ['shared-lib==3.0']}})
        existing = write_settled_install(self._manifest({}), {'environment': {
            'environment': 'side', 'new': False}})
        refused = write_settled_install(self._manifest({}), {'environment': {
            'environment': 'probe_lib', 'new': True, 'refusal': 'no stack'}})
        nothing = write_settled_install(self._manifest({}), {'constraints': {}})
        self.assertEqual({'pip': ['shared-lib==1.0']}, fits['body']['constraints'])
        self.assertEqual({}, fits['body']['install']['environments'])
        self.assertEqual({'probe_lib': 'env-probe==2.0'}, new['body']['install']['environments'])
        self.assertNotIn('constraints', new['body'])
        self.assertEqual({'side': 'env-probe==2.0'}, existing['body']['install']['environments'])
        self.assertNotIn('constraints', existing['body'])
        self.assertEqual(['authored'] * 3, [m['source']['type'] for m in (fits, new, existing)])
        self.assertNotIn('source', nothing)
        self.assertNotIn('source', refused)
        # 2026-12-24 (`settle_brought_first`) : what it brings, posed first, is its `requires` —
        # each one its own library, added once, after what the manifest already required.
        brought = self._manifest({})
        brought['requires'] = [{'key': 'dacvae', 'kind': 'library'}]
        brought = write_settled_install(brought, {
            'constraints': {'no_deps': True, 'unmet_requirements': ['shared-lib']},
            'requires': ['New_Lib==2.0', 'dacvae==1.0']})
        self.assertEqual([{'key': 'dacvae', 'kind': 'library'}, {'key': 'new-lib', 'kind': 'library'}],
                         brought['requires'])
        self.assertNotIn('requires', fits, 'nothing brought, nothing required')

    def test_each_other_library_of_a_new_stack_is_proposed_declared_there(self):
        """`companion_manifests`: the corpus manifest of each companion, declared in the new
        environment at the measured version under its own pip name ; a distribution with neither a
        corpus manifest nor a package in the reference is SAID, never invented."""
        from unittest.mock import patch
        from wama.common.manifests.builtin import library
        corpus = {'manifest_kind': 'library', 'key': 'huggingface_hub', 'body': {
            'install': {'pip': 'huggingface_hub==0.36.2'}}, 'source': {'type': 'extracted'}}
        settled = {'environment': {'environment': 'flux', 'new': True, 'companions': [
            'huggingface-hub==1.33.0', 'new-dist==2.0', 'ghost-dist==1.0']}}
        # 2026-12-28 : a package installed nowhere is declared from what PyPI publishes of THAT
        # version — four of the eleven of a measured stack were only said, and the build refused them.
        published = {'name': 'new-dist', 'version': '2.0', 'info': {
            'license_expression': 'MIT', 'summary': 'New', 'requires_python': '>=3.10',
            'project_urls': {'Source': 'https://example.org/new'},
            'requires_dist': ['idna>=3', "extra-lib; extra == 'all'"]}}
        with self._corpus({'huggingface_hub': corpus}), \
                patch.object(library, 'extract_library', return_value=None), \
                patch('wama.common.services.library_index.published_release',
                      side_effect=lambda dist, version='': published if (dist, version)
                      == ('new-dist', '2.0') else None):
            manifests, notes = library.companion_manifests(settled)
        self.assertEqual([{'flux': 'huggingface_hub==1.33.0'}, {'flux': 'new-dist==2.0'}],
                         [m['body']['install']['environments'] for m in manifests])
        new = manifests[1]
        self.assertEqual([], library.validate_library_body(new['body']))
        self.assertEqual(['engine', 'engine'], [m['body']['identity']['role'] for m in manifests],
                         'the corpus takes no library without a role')
        self.assertEqual(('MIT', 'https://example.org/new', ['idna'], '>=3.10'),
                         (new['body']['identity']['license'], new['body']['identity']['repository'],
                          new['body']['dependencies'], new['body']['install']['requires_python']))
        self.assertEqual('huggingface_hub==0.36.2', manifests[0]['body']['install']['pip'],
                         'the reference keeps its own version')
        self.assertEqual('authored', manifests[0]['source']['type'])
        self.assertEqual(1, len(notes))
        self.assertIn('ghost-dist==1.0', notes[0])
        # The environment takes the very version the reference has : both are declared, or it would read
        # as living there only (2026-12-29).
        same = {'environment': {'environment': 'flux', 'companions': ['huggingface-hub==0.36.2']}}
        # ... and one that lives THERE only moves whole : `install.pip` follows, or the reference would
        # read as carrying it.
        alone = {**corpus, 'body': {'install': {'pip': 'huggingface_hub==0.30.0',
                                                'environments': {'flux': 'huggingface_hub==0.30.0'}}}}
        with self._corpus({'huggingface_hub': alone}):
            moved = library.companion_manifests(same)[0][0]['body']['install']
        self.assertEqual({'pip': 'huggingface_hub==0.36.2',
                          'environments': {'flux': 'huggingface_hub==0.36.2'}}, moved)
        with self._corpus({'huggingface_hub': corpus}):
            both = library.companion_manifests(same)[0][0]['body']['install']['environments']
        self.assertEqual({'main': 'huggingface_hub==0.36.2', 'flux': 'huggingface_hub==0.36.2'}, both)
        # 2026-12-24 : what a library brings into the REFERENCE is absent there — nothing to
        # extract ; each one is said with the version to propose, unless the corpus declares it.
        brought = {'constraints': {'no_deps': True},
                   'requires': ['huggingface-hub==0.36.2', 'ghost-dist==1.0', 'other-dist==2.0']}
        with self._corpus({'huggingface_hub': corpus}), \
                patch.object(library, 'extract_library', return_value=None):
            manifests, notes = library.companion_manifests(brought)
        self.assertEqual([], manifests)
        self.assertEqual(2, len(notes), notes)
        self.assertIn('--dist ghost-dist --version 1.0', notes[0])
        self.assertIn('other-dist==2.0', notes[1])

    def test_a_version_apart_is_added_without_losing_the_other_ones(self):
        """`apart_manifests` (2026-12-28) : the version of a library WAMA already carries goes to an
        environment of its own ; the versions declared elsewhere stay, its stack comes beside. A
        refused stack proposes nothing and says why. Then `library_updates.apart_state` reads where
        that version stands : proposed, declared there, installed."""
        from unittest.mock import patch
        from wama.common.manifests.builtin import library
        from wama.common.manifests.proposals import (pending, propose, propose_stack,
                                                      stack_origin)
        from wama.common.models import Library
        from wama.model_manager.services import library_updates, model_installer
        corpus = self._manifest({'side': 'env-probe==2.5'})
        answer = {'environment': 'probe_2', 'new': True, 'note': 'measured',
                  'companions': ['shared-lib==3.0']}
        shared = {'manifest_kind': 'library', 'key': 'shared-lib', 'name': 'shared-lib',
                  'body': {'install': {'pip': 'shared-lib==1.0'}}}
        with self._corpus({corpus['key']: corpus, 'shared-lib': shared}), \
                patch.object(model_installer, 'environment_answer', return_value=answer):
            manifests, notes = library.apart_manifests('env-probe==3.0')
        self.assertEqual([{'side': 'env-probe==2.5', 'probe_2': 'env-probe==3.0'},
                          {'probe_2': 'shared-lib==3.0'}],
                         [m['body']['install']['environments'] for m in manifests])
        self.assertEqual(corpus['body']['install']['pip'], manifests[0]['body']['install']['pip'])
        self.assertEqual(['measured'], notes)
        with patch.object(model_installer, 'environment_answer',
                          return_value={**answer, 'refusal': 'no stack', 'note': 'why'}):
            self.assertEqual(([], ['why']), library.apart_manifests('env-probe==3.0'))
        with self._corpus({corpus['key']: corpus}), patch.object(library, 'extract_library', return_value=None), \
                patch.object(library, 'published_manifest', return_value=None), \
                patch.object(model_installer, 'environment_answer', return_value=answer):
            held, notes = library.apart_manifests('env-probe==3.0')
        self.assertEqual([], held, 'the build would refuse the package nothing declares')
        self.assertIn('shared-lib==3.0', notes[-1])

        # Measured again elsewhere, the stack no longer carries `shared-lib` : its proposal leaves the
        # queue, the ones of another library's stack stay (2026-12-29).
        key = manifests[0]['key']
        propose(manifests[1], origin=stack_origin('out.json', key))
        propose({**shared, 'key': 'other-lib', 'name': 'other-lib', 'body': {'install': {'pip': 'other-lib==1.0'}}},
                origin=stack_origin('out.json', 'another'))
        proposed, dropped = propose_stack([manifests[0], manifests[1]], 'again.json')
        self.assertEqual(([key, 'shared-lib'], []), ([o.key for o in proposed], dropped))
        self.assertEqual(['shared-lib'], propose_stack([manifests[0]], 'elsewhere.json')[1])
        next(o for o in pending('library') if o.key == key).delete()
        self.assertEqual(['other-lib'], [o.key for o in pending('library')])

        lib = Library.objects.create(
            key=key, name=key, pip_spec='env-probe==2.0', environment_specs={'side': 'env-probe==2.5'},
            extra_info={library_updates.RELEASE_CLASSES_KEY: {'3.0': {'NewForTask': True}}})
        state = lambda *names: library_updates.apart_state(key, names)  # noqa: E731
        self.assertEqual(('', '', ''), state('NewForTask'))
        propose(manifests[0], origin='probe')
        self.assertEqual(('proposed', 'probe_2', '3.0'), state('NewForTask'))
        self.assertEqual(('', '', ''), state('AnotherClass'))
        lib.environment_specs = manifests[0]['body']['install']['environments']
        lib.save()
        self.assertEqual(('declared', 'probe_2', '3.0'), state('NewForTask'))
        lib.installed_versions = {'probe_2': '3.0'}
        lib.save()
        self.assertEqual(('', '', ''), state('NewForTask'))

    def test_a_validated_library_not_installed_yet_resolves_for_the_one_that_requires_it(self):
        """`ingest.resolve_requires` → `corpus.system_manifest(validated=True)` (2026-12-24): what
        an administrator validated is read at the store until its package is installed —
        audio-separator was refused at validation, its companions validated the same night had no
        manifest (neither corpus nor package). A pending proposal is not validated: it stays
        dangling. And the EXTRACTION still finds nothing: the corpus export must not write what no
        installed package confirms (fresh reviewer, same day — the first version read the store
        inside `extract_library`)."""
        from unittest.mock import patch
        from django.contrib.auth import get_user_model
        from django.utils import timezone
        from wama.common.manifests.builtin.library import extract_library
        from wama.common.manifests.ingest import ingest, promote, resolve_requires
        companion = self._manifest({})
        companion['body']['install'].pop('environments')
        companion['source'] = {'type': 'proposal', 'ref': 'probe'}
        parent = {'manifest_kind': 'library', 'key': 'parent-probe', 'name': 'parent-probe',
                  'requires': [{'kind': 'library', 'key': 'env-probe'}],
                  'body': {'identity': {'version': '1.0'}, 'install': {'pip': 'parent-probe==1.0'}}}
        with self._corpus({}), patch('wama.common.services.library_index.environment_distribution',
                                     return_value=None):
            row = ingest(companion, strict=False)
            row.promotion_requested_at = timezone.now()
            row.save(update_fields=['promotion_requested_at'])
            self.assertEqual(['library:env-probe'], resolve_requires(parent)[1],
                             'a pending proposal is not what an administrator validated')
            promote(row, by=get_user_model().objects.create_user('validator-probe'))
            resolved, dangling = resolve_requires(parent)
            self.assertIsNone(extract_library('env-probe'))
        self.assertEqual([], dangling)
        self.assertEqual('env-probe==2.0', resolved[0]['body']['install']['pip'])
        self.assertNotIn('promoted_by', resolved[0]['source'], 'the corpus is public: no account')

    @staticmethod
    def _corpus(manifests):
        """A throwaway library corpus holding `manifests` (`{stem: manifest}`)."""
        import contextlib
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from wama.common.services.library_index import platform_libraries

        @contextlib.contextmanager
        def context():
            # The platform is read from the corpus and kept (`lru_cache`): read inside this
            # throwaway corpus, it stayed EMPTY for the tests that ran next (measured 2026-12-09,
            # `JambeBackendsDesRequiresTest` failing in a suite, green alone).
            platform_libraries.cache_clear()
            try:
                with tempfile.TemporaryDirectory() as folder:
                    for stem, manifest in manifests.items():
                        (Path(folder) / f'{stem}.json').write_text(json.dumps(manifest), encoding='utf-8')
                    with patch('wama.common.manifests.corpus.corpus_folder',
                               return_value=Path(folder)):
                        yield
            finally:
                platform_libraries.cache_clear()
        return context()


class PlatformFromManifestsTest(SimpleTestCase):
    """Le SOCLE (strate 1, exclu de tout `requires`) se lit aux manifestes qui déclarent
    `platform` — il n'y a plus de liste écrite dans le code (2026-11-17)."""

    def test_the_platform_is_what_the_manifests_state(self):
        import json
        import tempfile

        from django.test import override_settings

        from wama.common.services import library_index
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root) / 'manifests' / 'libraries'
            folder.mkdir(parents=True)
            for key, role in (('Some_Base', 'platform'), ('some-engine', 'engine'), ('silent', None)):
                identity = {'version': '1', **({'role': role} if role else {})}
                (folder / f'{key}.json').write_text(json.dumps({'key': key, 'body': {'identity': identity}}),
                                                    encoding='utf-8')
            library_index.platform_libraries.cache_clear()
            self.addCleanup(library_index.platform_libraries.cache_clear)
            with override_settings(BASE_DIR=Path(root)):
                self.assertEqual(frozenset({'some-base'}), library_index.platform_libraries())


class LibraryWorldTest(TestCase):
    """Le MONDE d'une librairie se MESURE (2026-11-17) : le monde du code servi qui l'importe — un
    usage, que la frontière du kind interdit de déclarer (SPEC §7.1)."""

    def test_one_world_alone_is_the_world_otherwise_transverse(self):
        from unittest import mock

        from wama.common.services import library_index
        served = {'only_lab': {'lab'}, 'lab_and_substrate': {'lab', 'transverse'},
                  'two_worlds': {'media', 'lab'}}
        modules = {'Only_Lab': {'only_lab'}, 'lab-and-substrate': {'lab_and_substrate'},
                   'two-worlds': {'two_worlds'}}
        with mock.patch.object(library_index, '_served_module_worlds', lambda: served), \
                mock.patch.object(library_index, 'distribution_modules', lambda dist: modules.get(dist, ())):
            self.assertEqual('lab', library_index.measured_world('Only_Lab'))
            self.assertEqual('transverse', library_index.measured_world('lab-and-substrate'))
            self.assertEqual('transverse', library_index.measured_world('two-worlds'))
            self.assertEqual('transverse', library_index.measured_world('never-imported'))

    def test_a_distribution_gives_its_import_names_without_reading_every_distribution(self):
        """Le monde d'UNE librairie se lit aux noms d'import de CETTE distribution — pas à la table
        de toutes (`_distributions`, 71 s dans un processus neuf), que le geste « Valider » payait."""
        from unittest import mock

        from wama.common.services import library_index
        with mock.patch.object(library_index, '_distributions', side_effect=AssertionError('table complète lue')):
            self.assertIn('yaml', library_index.distribution_modules('PyYAML'))
            self.assertIn('PIL', library_index.distribution_modules('pillow'))
            self.assertEqual(frozenset(), library_index.distribution_modules('no-such-distribution-wama'))

    def test_the_modules_an_archive_would_install_and_those_already_there_are_read(self):
        """2026-12-24 (`onnx-weekly` beside `onnx`) : what a brought package would install is read
        in its PUBLISHED archive — a wheel by its `top_level.txt` or its top names, a source by its
        packages and root modules — and a module already importable from an environment is found
        whatever distribution laid it ; another name is not."""
        import io
        import tarfile
        import tempfile
        import zipfile

        from wama.common.services import library_index
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services.model_installer import archive_modules
        with tempfile.TemporaryDirectory() as folder:
            declared = Path(folder) / 'fork_lib-1.0-py3-none-any.whl'
            with zipfile.ZipFile(declared, 'w') as wheel:
                wheel.writestr('onnx/__init__.py', '')
                wheel.writestr('fork_lib-1.0.dist-info/top_level.txt', 'onnx\n')
            named = Path(folder) / 'plain_lib-1.0-py3-none-any.whl'
            with zipfile.ZipFile(named, 'w') as wheel:
                wheel.writestr('plain/__init__.py', '')
                wheel.writestr('single.py', '')
                wheel.writestr('plain_lib-1.0.dist-info/METADATA', '')
            source = Path(folder) / 'src_lib-1.0.tar.gz'
            with tarfile.open(source, 'w:gz') as archive:
                for name in ('src_lib-1.0/setup.py', 'src_lib-1.0/src/srclib/__init__.py',
                             'src_lib-1.0/tool.py', 'src_lib-1.0/srclib/data/x.py'):
                    info = tarfile.TarInfo(name)
                    archive.addfile(info, io.BytesIO(b''))
            self.assertEqual(frozenset({'onnx'}), archive_modules(declared))
            self.assertEqual(frozenset({'plain', 'single'}), archive_modules(named))
            self.assertEqual(frozenset({'srclib', 'tool'}), archive_modules(source))
        with fake_environments(('main', 'linux', {}), ('other', 'linux', {})) as root:
            site = root / 'venvs' / 'other' / 'lib' / 'python3.12' / 'site-packages'
            (site / 'onnx').mkdir()
            (site / 'six.py').write_text('')
            self.assertTrue(library_index.module_present('onnx', 'other'))
            self.assertTrue(library_index.module_present('six', 'other'))
            self.assertFalse(library_index.module_present('onnx_weekly', 'other'))
            self.assertFalse(library_index.module_present('onnx', 'main'))

    def test_a_file_has_the_world_its_app_states_and_a_test_has_none(self):
        from wama.common.app_registry import APP_CATALOG, app_world
        from wama.common.services.library_index import _served_file_world
        base = Path(settings.BASE_DIR)
        app = next(a for a in APP_CATALOG if app_world(a) and (base / 'wama' / a).is_dir())
        self.assertEqual(app_world(app), _served_file_world(base / 'wama' / app / 'views.py', base))
        self.assertIsNone(_served_file_world(base / 'wama' / app / 'tests' / 'tests_x.py', base))
        self.assertEqual('transverse', _served_file_world(base / 'wama' / 'common' / 'registries.py', base))

    def test_the_projection_writes_the_world_and_defaults_to_transverse(self):
        from wama.common.manifests.builtin import library
        from wama.common.models import Library
        manifest = {'manifest_kind': 'library', 'key': 'world-probe', 'name': 'world-probe', 'world': 'lab',
                    'body': {'identity': {'version': '1'}, 'install': {'pip': 'world-probe==1'}}}
        library.write_back_library(manifest, apply=True)
        self.assertEqual('lab', Library.objects.get(key='world-probe').world)
        library.write_back_library({**manifest, 'world': None}, apply=True)
        self.assertEqual('transverse', Library.objects.get(key='world-probe').world)
