"""Le CONTRAT dont dépend la brique d'import commune, tenu app par app (2026-09-07).

Sept apps en place sont câblées sur `WamaImport` (`wama-import.js`). La brique ne connaît pas
les apps : elle POSTE un fichier sous un nom de champ, lit un identifiant dans la réponse, et
c'est TOUT ce qui décide si l'utilisateur voit sa card. Ce contrat vivait jusqu'ici dans le seul
JS de chaque app — et dans les scénarios nocturnes, qui exigent un serveur et un navigateur.

Ces tests le tiennent SANS navigateur, du côté serveur, exactement comme la brique le voit :
  1. la vue d'upload accepte un multipart avec le champ que la brique envoie (`file`, ou
     `files` en mode `multiple`), et répond une forme dont la brique sait extraire un id —
     le lecteur ci-dessous est la transcription Python de `identifiants()` de la brique ;
  2. l'app est bien SUR la brique (critère de grille `import_front` vert sur l'arbre réel),
     et son gabarit charge `wama-import.js` AVANT le script qui l'instancie.

Le (2) est une garde de DÉCONSTRUCTION : une session qui réécrirait une boucle `uploadFile`
dans une app portée, ou qui déplacerait la balise, sortirait ici en rouge — pas seulement au
prochain passage nocturne.

⚠ Pourquoi un utilisateur AVEC rôle : `AppAccessMiddleware` redirige (302) tout compte sans le
rôle de l'app vers l'accueil, AVANT la vue. Un test de vue franchit le portier, il ne le
contourne pas (leçon des tests du synthesizer, 25/08). Les rôles sont ceux de
`DEFAULT_APP_ACCESS` — s'ils changent, ces tests le disent.

⚠ Les témoins sont VALIDES (WAV PCM, PNG 1×1 — helpers de `ui_smoke`) : un faux fichier
mesure son propre témoin, pas l'app (leçon du 28/08).
"""
import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from wama.common.services.ui_smoke import WITNESS_WRITERS

User = get_user_model()

#: Ce que la brique d'import POSTE différemment pour une app — DÉCLARÉ, car rien d'autre ne le
#: dit : le reader dépose en `multiple` (champ `files`), le converter refuse un dépôt sans
#: format de sortie (c'est son `beforeFile`).
UPLOAD_QUIRKS = {
    'reader': {'field': 'files'},
    # Des images réunies sur UNE card font un PDF (`gathered_files`) : un format de sortie d'image ne
    # lui va plus — la vue le refuse en le disant.
    'converter': {'post': {'output_format': 'png'}, 'one_card_post': {'output_format': 'docx'}},
}

#: Un témoin VALIDE par NATURE d'entrée (`input_types` du catalogue). La nature d'abord, pas
#: l'extension : l'enhancer déclare l'audio au niveau de l'app, mais son `upload` ne prend que
#: l'image et la vidéo (l'audio a sa route) — sa PREMIÈRE nature déclarée est la bonne. Le
#: contenu vient des écrivains du harnais (`WITNESS_WRITERS`), jamais réécrit ici.
_WITNESSES = {nature: (ext, (lambda e=ext: WITNESS_WRITERS[e](e)))
              for nature, ext in (('image', '.png'), ('audio', '.wav'),
                                  ('document', '.txt'), ('prompt', '.txt'))}


def _portees():
    """(app, rôles, champ, ext, contenu, POST) de chaque app dont le dépôt CRÉE un élément par la
    brique — DÉRIVÉ (2026-09-26 ; la liste était écrite à la main, 7 apps) : sur la brique
    (critère de grille `import_front`), hors mode ATTACHE (le dépôt joint le fichier à la card
    neuve, il ne crée rien — forme d'entrée DÉDUITE des ports depuis le 2026-10-19, celle que la
    card rend : `input_slots(app).entry`, plus le littéral `depot_cree=False`), rôles lus dans la
    politique d'accès, témoin fabriqué pour la première NATURE déclarée (`input_types`) dont
    l'extension est acceptée."""
    from wama.accounts.permissions import DEFAULT_APP_ACCESS
    from wama.common.app_registry import APP_CATALOG
    from wama.common.services import conformity_checker as cc
    from wama.common.templatetags.wama_actions import input_slots
    out = []
    for app, spec in APP_CATALOG.items():
        if (spec or {}).get('sandbox'):
            continue
        files = cc._AppFiles(app)
        if cc._import_front(files)[0] is not True:
            continue
        if not input_slots(app).entry['work_suffices']:
            continue
        declared = {e.lower() for e in spec.get('input_extensions', ())}
        witness = next((_WITNESSES[n] for n in spec.get('input_types', ())
                        if n in _WITNESSES and _WITNESSES[n][0] in declared), None)
        if witness is None:
            continue
        quirks = UPLOAD_QUIRKS.get(app, {})
        roles = list((DEFAULT_APP_ACCESS.get(app) or {}).get('roles', []))
        out.append((app, roles, quirks.get('field', 'file'), witness[0], witness[1],
                    dict(quirks.get('post', {}))))
    return out


PORTEES = _portees()

# Rejouer UNE app (diagnostic) : CONTRAT_APPS=anonymizer manage.py test wama.common.tests.tests_import_contract
import os as _os
if _os.environ.get('CONTRAT_APPS'):
    _voulues = {a.strip() for a in _os.environ['CONTRAT_APPS'].split(',')}
    PORTEES = [p for p in PORTEES if p[0] in _voulues]


def identifiants(data):
    """Transcription Python de `identifiants()` (wama-import.js) — les formes que la brique lit.

    Scalaire `id` / `job_id` / `pk` ; objet unique `media` ; listes `ids` / `created` / `added` /
    `items` d'objets à id ou de scalaires. Modifier l'un sans l'autre = contrat qui ment.
    """
    def _un(d):
        if not isinstance(d, dict):
            return None
        for k in ('job_id', 'id', 'pk'):
            v = d.get(k)
            if v not in (None, ''):
                return v
        return None
    if not isinstance(data, dict):
        return []
    un = _un(data)
    if un is not None:
        return [un]
    media = data.get('media')
    if isinstance(media, dict) and _un(media) is not None:
        return [_un(media)]
    liste = data.get('ids') or data.get('created') or data.get('added') or data.get('items')
    if not isinstance(liste, list):
        return []
    out = []
    for x in liste:
        v = _un(x) if isinstance(x, dict) else x
        if v not in (None, ''):
            out.append(v)
    return out


class ContratUploadDesAppsPorteesTest(TestCase):
    """(1) — la vue d'upload répond ce que la brique sait lire.

    ⚠ `TestCase` (transaction englobante) À DESSEIN : c'est ce qui a révélé, le 2026-09-07, que
    le `post_save` de `anonymizer.Media` fermait la connexion en plein cycle de requête
    (« the connection is closed ») en réinitialisant les réglages de TOUS les utilisateurs —
    corrigé dans `anonymizer/signals.py`, tenu par `anonymizer/tests.py`. Une vue d'upload qui
    ne survit pas à une transaction englobante a un effet de bord à trouver, pas à contourner.
    """

    def _utilisateur(self, app, roles):
        from wama.accounts.permissions import GROUP_PREFIX
        user = User.objects.create_user(username=f'import_contract_{app}', password='x')
        for role in roles:
            group, _ = Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')
            user.groups.add(group)
        return user

    def test_chaque_app_portee_accepte_le_depot_de_la_brique_et_repond_un_id(self):
        for app, roles, champ, ext, contenu, extra in PORTEES:
            with self.subTest(app=app):
                self.client.force_login(self._utilisateur(app, roles))
                temoin = SimpleUploadedFile(f'wama_temoin_contrat{ext}', contenu(),
                                            content_type='application/octet-stream')
                rep = self.client.post(reverse(f'{app}:upload'), {champ: temoin, **extra})
                self.assertEqual(200, rep.status_code,
                                 f'{app}:upload → {rep.status_code} {rep.content[:200]!r}')
                data = rep.json()
                self.assertFalse(data.get('error'), f'{app} : {data.get("error")}')
                ids = identifiants(data)
                self.assertTrue(ids, f'{app} : aucun identifiant lisible par la brique dans {data!r}'[:400])

    def test_a_deposit_keeps_the_panel_settings_it_posts(self):
        """Contract 3 (`WAMA_VERIFICATION §8`, 2026-09-26): the right panel's settings travel
        with the deposit and land on the new element — a panel setting chosen from the SCHEMA
        (a closed-list model field, posted with a value other than its default)."""
        from wama.common.tests.tests_item_settings_contract import _choice_fields
        from wama.common.utils.param_schema import schema_for_app
        from wama.common.utils.preview_registry import PreviewRegistry
        measured = 0
        for app, roles, champ, ext, contenu, extra in PORTEES:
            model = PreviewRegistry.get_model(app)
            schema = [p for p in schema_for_app(app) if 'panel' in (p.get('contexts') or ())]
            fields = [(n, v) for n, v in _choice_fields(model, schema) if n not in extra]
            if not fields:
                continue
            with self.subTest(app=app):
                name, values = fields[0]
                default = model._meta.get_field(name).get_default()
                target = next(v for v in values if v != default)
                self.client.force_login(self._utilisateur(app, roles))
                temoin = SimpleUploadedFile(f'wama_temoin_contrat{ext}', contenu(),
                                            content_type='application/octet-stream')
                rep = self.client.post(reverse(f'{app}:upload'),
                                       {champ: temoin, name: target, **extra})
                self.assertEqual(200, rep.status_code, rep.content[:200])
                ids = identifiants(rep.json())
                self.assertTrue(ids)
                element = model.objects.get(pk=ids[0])
                self.assertEqual(target, getattr(element, name),
                                 f'{app} : `{name}` posté par le volet non gardé au dépôt')
                # Counterpart: a deposit that posts NOTHING of it gets the default, not the
                # previous deposit's value.
                temoin = SimpleUploadedFile(f'wama_temoin_nu{ext}', contenu(),
                                            content_type='application/octet-stream')
                self.client.force_login(self._utilisateur(f'{app}_bare', roles))
                rep = self.client.post(reverse(f'{app}:upload'), {champ: temoin, **extra})
                element = model.objects.get(pk=identifiants(rep.json())[0])
                self.assertEqual(default, getattr(element, name),
                                 f'{app} : dépôt sans réglage → `{name}` devrait valoir son défaut')
                measured += 1
        self.assertGreaterEqual(measured, 1, 'aucune app mesurée')

    def test_a_file_of_an_extension_the_app_does_not_accept_is_refused(self):
        """The deposit says no to a file the app cannot take (2026-09-26 — it was checked for
        the synthesizer alone). A LOT file the app does not take as work is refused too : the lot
        has its own port and mechanism, a deposit never reads it as a list of paths (2026-12-16 :
        the anonymizer made one media per line of a `.txt`, `.csv` or `.log` — REMOVAL_LEDGER
        R303)."""
        from wama.common.app_registry import accepts_file
        from wama.common.utils.batch_parsers import SUPPORTED_BATCH_EXTENSIONS
        for app, roles, champ, _ext, _contenu, extra in PORTEES:
            names = ['wama_temoin_contrat.xyz'] + [
                f'wama_temoin_lot.{e}' for e in SUPPORTED_BATCH_EXTENSIONS
                if not accepts_file(app, f'x.{e}')]
            self.client.force_login(self._utilisateur(app, roles))
            for name in names:
                with self.subTest(app=app, name=name):
                    temoin = SimpleUploadedFile(name, b'not a media\nmedia/none.mp4\n',
                                                content_type='application/octet-stream')
                    rep = self.client.post(reverse(f'{app}:upload'), {champ: temoin, **extra})
                    self.assertGreaterEqual(rep.status_code, 400,
                                            f'{app} : {name} a été accepté ({rep.content[:150]!r})')

    def test_files_put_on_one_card_make_one_element_or_nothing(self):
        """« Une seule card » (decision of 2026-12-08, made common on 2026-12-28 : `gathered_files`),
        whatever the app : files that go together make ONE element ; files that do not are refused
        with the reason, and leave NOTHING behind — never a card that lost its other files."""
        from wama.common.templatetags.wama_actions import input_slots
        from wama.common.utils.port_fields import card_inputs
        from wama.common.utils.preview_registry import PreviewRegistry
        joined = refused = 0
        for app, roles, champ, ext, contenu, extra in PORTEES:
            with self.subTest(app=app):
                user = self._utilisateur(app, roles)
                self.client.force_login(user)
                held = PreviewRegistry.get_model(app).objects.filter(user=user)
                sets = [found for slot in input_slots(app)
                        for found in (slot.get('gathering') or {}).get('sets') or ()]
                goes = any(ext in found for found in sets)

                def deposit(*names):
                    files = [SimpleUploadedFile(n, contenu(), content_type='application/octet-stream')
                             for n in names]
                    return self.client.post(reverse(f'{app}:upload'),
                                            {champ: files, 'one_card': '1', **extra,
                                             **UPLOAD_QUIRKS.get(app, {}).get('one_card_post', {})})
                rep = deposit(f'wama_temoin_a{ext}', f'wama_temoin_b{ext}')
                if goes:
                    self.assertEqual(200, rep.status_code, rep.content[:300])
                    self.assertEqual(1, held.count(), f'{app} : two files, one card')
                    # A view that keeps the FIRST file only also makes one card : read what it holds.
                    kept = [value for _port, value in card_inputs(held.get()) if hasattr(value, 'path')]
                    self.assertTrue(kept, app)
                    self.assertNotIn(len(contenu()), [Path(v.path).stat().st_size for v in kept],
                                     f'{app} : the card holds one file alone, the other is lost')
                    joined += 1
                else:
                    self.assertGreaterEqual(rep.status_code, 400, rep.content[:300])
                    self.assertEqual(0, held.count(), f'{app} : refused, nothing left')
                    self.assertIn('une card par fichier', rep.json().get('error', ''))
                    refused += 1
                before = held.count()
                rep = deposit(f'wama_temoin_a{ext}', 'wama_temoin_b.zzz')
                self.assertGreaterEqual(rep.status_code, 400, 'files that do not go together')
                self.assertEqual(before, held.count())
        self.assertTrue(joined, 'no app joins its files : the contract would be empty')

    def test_no_app_reads_its_work_files_beside_the_common_gate(self):
        """The switch lives in the common readers (`received_work`, `received_port`, `received_content`) :
        an app that reads a WORK port through `received_inputs` keeps the first file of « une seule card »
        and loses the others in silence (the composer's covers, 2026-12-28). Only a NAMED field that is no
        work port may be read that way (the synthesizer's reference voice) : a literal, or the variable of a
        loop over literals (what the generator writes for the other ports)."""
        import ast
        from wama.common.utils.app_modes import INPUT_TYPES
        root, beside, read = Path(__file__).resolve().parents[3], [], 0
        for world in ('wama', 'wama_lab', 'wama_data'):
            for path in (root / world).glob('*/**/*.py'):
                relative = path.relative_to(root).as_posix()
                if relative.startswith('wama/common/') or 'test' in path.name or '/migrations/' in relative:
                    continue
                source = path.read_text(encoding='utf-8')
                if 'received_inputs' not in source:
                    continue
                nodes = list(ast.walk(ast.parse(source)))
                loops = [({n.id for n in ast.walk(loop.target) if isinstance(n, ast.Name)},
                          [n.value for n in ast.walk(loop.iter) if isinstance(n, ast.Constant)])
                         for loop in nodes if isinstance(loop, ast.For)]
                for node in nodes:
                    if not (isinstance(node, ast.Call) and getattr(node.func, 'id', getattr(
                            node.func, 'attr', '')) == 'received_inputs'):
                        continue
                    read += 1
                    field = next((k.value for k in node.keywords if k.arg == 'field'), None)
                    names = [field.value] if isinstance(field, ast.Constant) else [
                        value for targets, values in loops if getattr(field, 'id', '') in targets for value in values]
                    if not names or any((INPUT_TYPES.get(n) or {}).get('port') == 'travail' for n in names):
                        beside.append(f'{relative}:{node.lineno}')
        self.assertTrue(read, 'nothing read : the guard would be empty')
        self.assertEqual([], beside)

    def test_un_depot_sans_fichier_est_refuse_et_non_pas_avale(self):
        """La brique affiche `data.error` ou `statusText` : la vue doit DIRE le refus, pas 200 vide."""
        for app, roles, champ, _ext, _contenu, extra in PORTEES:
            with self.subTest(app=app):
                self.client.force_login(self._utilisateur(app, roles))
                rep = self.client.post(reverse(f'{app}:upload'), dict(extra))
                self.assertGreaterEqual(rep.status_code, 400, f'{app} : un dépôt vide a été accepté')


class FilesJoinedIntoOneTest(SimpleTestCase):
    """What the join WRITES (`gathered_files.join_files`) : every file is in the result, in the order
    received — read on the result itself, never on the fact that a file came out."""

    def setUp(self):
        import tempfile
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def _sound(self, name, seconds, codec=()):
        import subprocess
        from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe
        path = self.folder / name
        subprocess.run([get_ffmpeg_exe(), '-y', '-loglevel', 'error', '-f', 'lavfi', '-i',
                        f'sine=frequency=440:sample_rate=16000:duration={seconds}', *codec, str(path)],
                       check=True, timeout=60)
        return path

    def _video(self, name, **options):
        from wama.common.utils.ffmpeg_utils import test_pattern_video
        return Path(test_pattern_video(str(self.folder / name), seconds=1, **options))

    def _joined(self, *paths, takes=lambda name: True):
        from wama.common.utils.gathered_files import join_files
        from wama.common.utils.media_paths import ReceivedInput
        files = [ReceivedInput(p.name, SimpleUploadedFile(p.name, p.read_bytes())) for p in paths]
        out = join_files(files, takes)
        self.addCleanup(out.value.close)
        self.assertEqual(paths[0].stem, Path(out.name).stem, 'named after the first')
        return out, out.value.temporary_file_path()

    def test_sounds_of_one_format_follow_each_other_as_they_are(self):
        from wama.common.utils.media_probe import probe_audio
        out, path = self._joined(self._sound('a.wav', 1), self._sound('b.wav', 2))
        self.assertTrue(out.name.endswith('.wav'))
        self.assertAlmostEqual(3, probe_audio(path)['duration'], delta=0.1)

    def test_sounds_of_two_formats_are_written_without_loss_when_the_entry_takes_it(self):
        from wama.common.utils.media_probe import probe_audio
        sounds = self._sound('a.wav', 1), self._sound('b.mp3', 2)
        out, path = self._joined(*sounds)
        self.assertTrue(out.name.endswith('.flac'))
        self.assertAlmostEqual(3, probe_audio(path)['duration'], delta=0.15)
        out, _path = self._joined(*sounds, takes=lambda name: name.endswith('.mp3'))
        self.assertTrue(out.name.endswith('.mp3'), 'the first format the entry takes')

    def test_videos_of_one_format_follow_each_other_with_their_sound(self):
        from wama.common.tests.helpers import media_streams
        _out, path = self._joined(self._video('a.mp4', audio_codec='aac'), self._video('b.mp4', audio_codec='aac'))
        _container, streams = media_streams(path)
        for kind in ('video', 'audio'):
            self.assertAlmostEqual(2, float(streams[kind]['duration']), delta=0.2, msg=kind)

    def test_videos_that_differ_are_refused_with_the_way_out(self):
        from wama.common.utils.gathered_files import GatherRefused
        with self.assertRaises(GatherRefused) as refused:
            self._joined(self._video('a.mp4'), self._video('b.mp4', size='128x96'))
        self.assertIn('Converter', str(refused.exception))

    def test_texts_and_pages_keep_the_order_received(self):
        import fitz
        from PIL import Image
        for name in ('2.txt', '1.txt'):
            (self.folder / name).write_text(f'texte {name}', encoding='utf-8')
        _out, path = self._joined(self.folder / '2.txt', self.folder / '1.txt')
        self.assertEqual('texte 2.txt\n\ntexte 1.txt\n', Path(path).read_text(encoding='utf-8'))
        for name, size in (('wide.png', (80, 40)), ('tall.png', (40, 80))):
            Image.new('RGB', size, 'white').save(self.folder / name)
        out, path = self._joined(self.folder / 'wide.png', self.folder / 'tall.png')
        self.assertTrue(out.name.endswith('.pdf'))
        with fitz.open(path, filetype='pdf') as pdf:
            self.assertEqual([True, False], [page.rect.width > page.rect.height for page in pdf])


class UploadViewsReceiveDesignationsTest(TestCase):
    """Un fichier DÉSIGNÉ (tuile Médiathèque, glisser depuis l'arbre) arrive par la MÊME vue
    d'upload que le dépôt, avec les mêmes champs de volet, et l'élément créé POINTE le fichier —
    aucune copie (plan de la card v4, étape 1, 2026-09-28 ; brique `received_inputs`).

    Les 7 apps « crée » dérivées par `PORTEES` l'ont adoptée le même jour (transcriber d'abord,
    budget d'exemption descendu de 6 à 0 puis retiré). Une app ajoutée au parc entre ici seule."""

    _user_for = ContratUploadDesAppsPorteesTest._utilisateur

    def _designate(self, app, roles, champ, ext, contenu, extra, url_name=None):
        from django.conf import settings
        from wama.common.utils.file_references import direct_references
        from wama.common.utils.media_paths import designation_field
        user = self._user_for(app, roles)
        self.client.force_login(user)
        rel = f'users/{user.id}/temp/wama_temoin_designe_{app}{ext}'
        path = Path(settings.MEDIA_ROOT) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contenu())
        rep = self.client.post(reverse(url_name or f'{app}:upload'),
                               {designation_field(champ): rel, **extra})
        ok = rep.status_code == 200 and not (rep.json() if rep.headers.get('Content-Type', '')
                                            .startswith('application/json') else {}).get('error')
        pointed = ok and bool(identifiants(rep.json())) and bool(direct_references(rel))
        return rep, pointed

    def test_each_app_receives_a_designation_and_points_the_file(self):
        adopted = []
        for app, roles, champ, ext, contenu, extra in PORTEES:
            with self.subTest(app=app):
                rep, pointed = self._designate(app, roles, champ, ext, contenu, extra)
                self.assertTrue(pointed, f'{app}:upload → {rep.status_code} {rep.content[:200]!r}')
                adopted.append(app)
        self.assertTrue(adopted, 'aucune app ne reçoit de désignation : le contrat serait à vide')

    def test_each_domain_upload_route_receives_a_designation_too(self):
        """A domain with its OWN routes (`route_prefix` — the enhancer's audio) has its own upload
        view, and the 2026-09-28 rollout missed it: `audio_upload` read `request.FILES` only, so the
        library tile and the tree drag fell to « Bad Request » on the audio card, v3 and v4 alike.
        Found 2026-09-30 by the `enhancer.tree_drop` gesture, the first to measure that card."""
        from django.urls import NoReverseMatch
        from wama.accounts.permissions import DEFAULT_APP_ACCESS
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.app_modes import get_domains
        measured = 0
        for app, spec in APP_CATALOG.items():
            if (spec or {}).get('sandbox'):
                continue
            for domain in get_domains(app):
                prefix = domain.get('route_prefix')
                witness = next((_WITNESSES[n] for n in domain.get('accepts', ()) if n in _WITNESSES), None)
                if not prefix or witness is None:
                    continue
                try:
                    reverse(f'{app}:{prefix}_upload')
                except NoReverseMatch:
                    continue
                roles = list((DEFAULT_APP_ACCESS.get(app) or {}).get('roles', []))
                with self.subTest(app=app, domain=domain.get('id')):
                    rep, pointed = self._designate(app, roles, 'file', witness[0], witness[1], {},
                                                   url_name=f'{app}:{prefix}_upload')
                    self.assertTrue(pointed, f'{app}:{prefix}_upload → {rep.status_code} {rep.content[:200]!r}')
                    measured += 1
        self.assertGreater(measured, 0, 'no domain upload route measured: the contract would be empty')

    def test_a_designation_the_user_cannot_read_is_refused(self):
        from wama.common.utils.media_paths import designation_field
        for app, roles, champ, ext, contenu, extra in PORTEES:
            with self.subTest(app=app):
                self.client.force_login(self._user_for(app, roles))
                rep = self.client.post(reverse(f'{app}:upload'),
                                       {designation_field(champ): '../../etc/passwd', **extra})
                self.assertGreaterEqual(rep.status_code, 400, rep.content[:200])


class FieldValidatorsFollowTheAppFormatsTest(SimpleTestCase):
    """A file field of a card accepts nothing its app does not declare (`input_extensions`, the
    list the deposit judges — `accepts_file`). 2026-12-16 : the imager's former lot field still
    took `.json`/`.yaml`, the lot syntax retired with its own reader (R299), and two models wrote
    their copy of the declaration (`app_registry.declared_extensions`).

    Out of the contract, each with its own declaration : a port another gesture carries (the
    synthesizer's reference voice, chosen by a setting — `app_ports_carried_elsewhere`, formats
    `VOICE_SAMPLE_EXTENSIONS`) and a field that is no port (`tests_port_fields.NOT_A_PORT`)."""

    def test_no_file_field_of_a_card_takes_a_format_its_app_does_not_list(self):
        from django.core.validators import FileExtensionValidator
        from django.db.models import FileField
        from wama.common.app_registry import (APP_CATALOG, app_ports_carried_elsewhere,
                                              declared_extensions)
        from wama.common.tests.tests_port_fields import NOT_A_PORT
        from wama.common.utils.port_fields import port_field
        from wama.common.utils.preview_registry import PreviewRegistry
        measured = 0
        for app in APP_CATALOG:
            declared = set(declared_extensions(app))
            model = PreviewRegistry.get_model(app)
            if not declared or model is None:
                continue
            elsewhere = {port_field(model, port) for port in app_ports_carried_elsewhere(app)}
            for field in model._meta.get_fields():
                if (not isinstance(field, FileField) or field.name in elsewhere
                        or (app, field.name) in NOT_A_PORT):
                    continue
                for validator in field.validators:
                    if isinstance(validator, FileExtensionValidator):
                        measured += 1
                        with self.subTest(app=app, field=field.name):
                            taken = {e.lower() for e in validator.allowed_extensions or ()}
                            self.assertEqual(set(), taken - declared)
        self.assertGreater(measured, 3, 'the guard read no validator')


class AdoptionDeLaBriqueTest(SimpleTestCase):
    """(2) — l'app EST sur la brique, et son gabarit la charge avant de l'instancier."""

    RACINE = Path(__file__).resolve().parents[2]

    def test_le_critere_import_front_est_vert_pour_chaque_app_portee(self):
        from wama.common.services import conformity_checker as cc
        for app, *_ in PORTEES:
            with self.subTest(app=app):
                etat, preuve = cc._import_front(cc._AppFiles(app))
                self.assertIs(etat, True, f'{app} : {preuve}')

    def test_wama_import_js_est_charge_avant_le_script_qui_l_instancie(self):
        # Depuis le socle JS d'app (`9739b6e5`, ROUTE §11 #25), la brique se charge par
        # `common/_app_scripts.html` et plus par une balise écrite dans chaque gabarit : le test
        # cherchait encore la balise et était ROUGE ×7 depuis (relevé « préexistant » par deux
        # clôtures du 2026-10-06 sans sa cause). Les deux graphies valent ; le socle doit, lui,
        # porter la brique.
        socle = self.RACINE / 'common' / 'templates' / 'common' / '_app_scripts.html'
        self.assertIn('wama-import.js', socle.read_text(encoding='utf-8'),
                      'le socle JS d\'app ne charge plus la voie d\'import')
        for app, *_ in PORTEES:
            with self.subTest(app=app):
                gabarit = self.RACINE / app / 'templates' / app / 'index.html'
                texte = gabarit.read_text(encoding='utf-8')
                positions = [p for p in (texte.find('wama-import.js'),
                                         texte.find('common/_app_scripts.html')) if p > -1]
                pos_brique = min(positions) if positions else -1
                self.assertGreater(pos_brique, -1, f'{app} : wama-import.js absent du gabarit '
                                                   '(ni balise, ni socle `_app_scripts.html`)')
                # Tout script d'app qui instancie WamaImport doit venir APRÈS la brique.
                for m in re.finditer(rf"static_v\s+'{app}/js/([\w.-]+\.js)'", texte):
                    js = self.RACINE / app / 'static' / app / 'js' / m.group(1)
                    if js.exists() and 'WamaImport(' in js.read_text(encoding='utf-8'):
                        self.assertLess(pos_brique, m.start(),
                                        f'{app} : {m.group(1)} instancie WamaImport avant son chargement')


class HarnessWitnessIsValidTest(SimpleTestCase):
    """Le témoin que les scénarios nocturnes déposent sur une zone d'import est un fichier VALIDE
    d'une extension qu'elle accepte (2026-11-06) : `transcriber.processing` déposait 19 octets de
    texte nommés `.mp3` (première extension déclarée) et concluait « chaîne cassée »."""

    def _witness(self, accept):
        from wama.common.services.ui_smoke import _fichier_temoin
        path = _fichier_temoin(accept)
        self.addCleanup(path.unlink, missing_ok=True)
        return path

    def test_an_accepted_extension_the_harness_can_write_is_preferred(self):
        path = self._witness('.mp3,.m4a,.wav,.flac')
        self.assertEqual(path.suffix, '.wav')
        self.assertEqual(path.read_bytes()[:4], b'RIFF')

    def test_the_choice_reads_the_writers_of_the_surfaces(self):
        path = self._witness('.mp3,.abc')
        self.assertEqual(path.suffix, '.abc')
        self.assertIn(b'X:1', path.read_bytes())

    def test_a_mime_family_reads_its_nature_in_the_registry(self):
        from PIL import Image

        from wama.common.app_registry import media_extensions
        path = self._witness('image/*')
        self.assertIn(path.suffix.lstrip('.'), media_extensions()['image'])
        with Image.open(path) as image:
            image.verify()

    def test_a_3d_object_zone_receives_a_real_gltf(self):
        from wama.common.utils.media_probe import probe_media
        path = self._witness('.glb')
        self.assertEqual(path.read_bytes()[:4], b'glTF')
        self.assertEqual(probe_media(str(path))['media_type'], '3d')

    def test_counter_proof_a_zone_with_no_writable_extension_keeps_its_own(self):
        self.assertEqual(self._witness('.pdf,.docx').suffix, '.pdf')

    def test_a_lot_source_is_of_an_extension_the_app_takes(self):
        """Hors domaine de page, la source d'un lot monté (`_source_resolvable`) est d'une extension
        que l'app prend, quand elle en a une dont un témoin s'écrit (2026-11-27 : un `.wav` partait
        chez la jumelle du synthesizer comme texte à dire). Sur TOUT le catalogue."""
        from wama.common.app_registry import APP_CATALOG, accepts_file
        from wama.common.services.ui_smoke import (WITNESS_WRITERS, _accept_declare,
                                                   _lot_source_extension)
        for app in sorted(APP_CATALOG):
            writable = [e for e in _accept_declare(app).split(',') if e in WITNESS_WRITERS]
            if not writable:
                continue
            with self.subTest(app=app):
                ext = _lot_source_extension(app)
                self.assertIn(ext, WITNESS_WRITERS)
                self.assertTrue(accepts_file(app, f'x{ext}'), f'{app} : {ext} non pris')
