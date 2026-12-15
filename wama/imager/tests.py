"""Imager — le LOT a un DOMAINE (2026-09-08, décision Fabien : lots vidéo, dont depuis le studio).

`handle_file2img` écrivait `txt2img` et `domain='image'` en dur : un fichier de prompts déposé
sur la card VIDÉO ne pouvait exister. Le domaine est désormais DÉCLARÉ par l'appelant ; ces
tests tiennent les deux faces : vidéo → `txt2vid` dans un lot vidéo avec ses réglages, et
l'ABSENCE de déclaration → image, comme avant (aucun appelant existant ne change de sens).
"""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from wama.imager.models import GenerationBatch, ImageGeneration

User = get_user_model()

#: Les lignes du témoin de lot, en ASCII : un PDF témoin les écrit avec la police de base.
LOT_LINES = ['un phare dans la brume', 'une foret la nuit']


def _prompt_file(name: str, lines=LOT_LINES) -> bytes:
    """Le même lot de prompts dans le format que dit l'extension de `name` — un format du mécanisme
    commun des lots (`batch_parsers.SUPPORTED_BATCH_EXTENSIONS`)."""
    import io
    ext = name.rsplit('.', 1)[-1].lower()
    if ext == 'docx':
        from docx import Document
        document, buffer = Document(), io.BytesIO()
        for line in lines:
            document.add_paragraph(line)
        document.save(buffer)
        return buffer.getvalue()
    if ext == 'pdf':
        import fitz
        pdf = fitz.open()
        page = pdf.new_page()
        for row, line in enumerate(lines):
            page.insert_text((72, 72 + 24 * row), line, fontsize=12)
        data = pdf.tobytes()
        pdf.close()
        return data
    if ext == 'csv':
        return ('prompt;seed\n' + ''.join(f'{line};{row}\n' for row, line in enumerate(lines))
                ).encode('utf-8')
    if ext == 'md':
        return ('# Consignes\n' + ''.join(f'{line}\n' for line in lines)).encode('utf-8')
    return ''.join(f'{line}\n' for line in lines).encode('utf-8')


def _lot_prompts(lot) -> list:
    from wama.imager.models import GenerationBatchItem
    return list(GenerationBatchItem.objects.filter(batch=lot).order_by('row_index')
                .values_list('generation__prompt', flat=True))


#: Chaque format qu'un lot peut avoir : la déclaration du mécanisme commun, lue (2026-12-15 : l'imager
#: y ajoutait JSON et YAML, retirés — `REMOVAL_LEDGER R299`).
from wama.common.utils.batch_parsers import SUPPORTED_BATCH_EXTENSIONS  # noqa: E402
PROMPT_FILE_NAMES = tuple(f'prompts.{ext}' for ext in SUPPORTED_BATCH_EXTENSIONS)


class LotImagerMixin:
    """Un utilisateur autorisé + la fabrique de lot par import — partagés par les deux familles.

    ⚠ Mixin et non classe de base HÉRITÉE d'un `TestCase` : hériter d'une classe de tests fait
    REJOUER ses tests dans chaque sous-classe (deux fois la même mesure, deux fois le coût).
    """

    def setUp(self):
        from wama.accounts.permissions import GROUP_PREFIX
        self.user = User.objects.create_user('imager_lot', password='x')
        group, _ = Group.objects.get_or_create(name=f'{GROUP_PREFIX}communication')
        self.user.groups.add(group)
        self.client.force_login(self.user)

    def _lot(self, **post):
        temoin = SimpleUploadedFile('wama_temoin_lot.txt', b'un phare dans la brume\nune foret\n',
                                    content_type='text/plain')
        rep = self.client.post(reverse('imager:import_batch'), {'batch_file': temoin, **post})
        self.assertEqual(200, rep.status_code, rep.content[:200])
        return GenerationBatch.objects.get(id=rep.json()['batch_id'])


class LotParDomaineTest(LotImagerMixin, TestCase):

    def test_un_lot_declare_video_cree_des_txt2vid_dans_un_lot_video(self):
        lot = self._lot(domain='video', video_duration='4', video_fps='24', video_resolution='720p')
        self.assertEqual('video', lot.domain)
        gens = list(ImageGeneration.objects.filter(user=self.user).order_by('id'))
        self.assertEqual(2, len(gens))
        self.assertTrue(all(g.generation_mode == 'txt2vid' and g.is_video_generation for g in gens))
        self.assertEqual((4.0, 24, '720p'),
                         (gens[0].video_duration, gens[0].video_fps, gens[0].video_resolution))

    def test_sans_domaine_declare_le_lot_reste_image_comme_avant(self):
        lot = self._lot()
        self.assertEqual('image', lot.domain)
        self.assertTrue(all(g.generation_mode == 'txt2img'
                            for g in ImageGeneration.objects.filter(user=self.user)))

    def test_every_lot_format_dropped_on_the_card_gives_its_lines(self):
        """The card's lot tab reads every lot format by the common lot reader
        (`extract_batch_file_text`) : the prompt parser opened any file as raw text, and a `.docx`
        or a `.pdf` gave its bytes as prompts (2026-12-15)."""
        for name in PROMPT_FILE_NAMES:
            with self.subTest(name=name):
                upload = SimpleUploadedFile(name, _prompt_file(name))
                rep = self.client.post(reverse('imager:import_batch'), {'batch_file': upload})
                self.assertEqual(200, rep.status_code, rep.content[:300])
                lot = GenerationBatch.objects.get(id=rep.json()['batch_id'])
                self.assertEqual(LOT_LINES, _lot_prompts(lot))


class SortieDeLotTest(LotImagerMixin, TestCase):
    """Sortir UN élément d'un lot de 2 doit rendre DEUX cards unitaires.

    ⚠ DÉFAUT VÉCU (2026-09-08, signalé par Fabien : « pour un batch de 2 éléments, si j'essaie
    de sortir 1 élément, on devrait retrouver 2 cards unitaires. Et là rien ne change »).

    La vue était SAINE : le défaut vivait dans l'URL que le front construisait. Les deux briques
    JS substituaient le pk avec une expression ancrée en FIN d'URL (`/0/?$`) ; l'imager est la
    seule app du parc dont la route porte le pk au MILIEU
    (`/imager/queue/0/remove-from-batch/`), donc le gabarit repartait tel quel → 404 sur pk=0,
    puis `location.reload()`. Écran identique, aucun message.

    Ce test emprunte le CHEMIN DU NAVIGATEUR : il prend l'URL que le templatetag ÉMET et la
    substitue comme `WamaApp.getUrl` le fait. C'est la couture que ni le nocturne `queue_dnd`
    (aucun POST, par conception) ni `tests_queue_dnd` (endpoints via `reverse()`, donc pk déjà
    juste) ne pouvaient tenir — chacun déclarait sa moitié, et le défaut vivait entre les deux.
    """

    def _url_comme_le_front(self, pk):
        """L'URL de sortie de lot telle que la page la déclare, pk substitué comme en JS."""
        import re
        from wama.common.templatetags.wama_actions import queue_dnd_attrs
        rendu = str(queue_dnd_attrs('imager', 'image'))
        m = re.search(r'data-dnd-remove-url="([^"]+)"', rendu)
        self.assertIsNotNone(m, "la file n'expose pas `data-dnd-remove-url`")
        return m.group(1).replace('/0/', f'/{pk}/')

    def test_sortir_une_generation_d_un_lot_de_deux_rend_deux_lots_de_un(self):
        lot = self._lot()
        gens = list(ImageGeneration.objects.filter(user=self.user).order_by('id'))
        self.assertEqual(2, len(gens))
        self.assertEqual(2, lot.total)

        url = self._url_comme_le_front(gens[0].id)
        rep = self.client.post(url)
        self.assertEqual(200, rep.status_code,
                         f"{url} → {rep.status_code} (pk non substitué ? route déplacée ?)")
        self.assertTrue(rep.json().get('unwrapped'), rep.content[:200])

        lots = list(GenerationBatch.objects.filter(user=self.user).order_by('id'))
        self.assertEqual(2, len(lots), "la sortie n'a pas créé de second lot")
        self.assertEqual([1, 1], [b.total for b in lots])
        # `batch_extra` de l'imager : le lot né de la sortie doit rester dans SON onglet.
        self.assertEqual(['image', 'image'], [b.domain for b in lots])

    def test_sortir_le_dernier_element_est_refuse_sans_rien_casser(self):
        """Un lot de 1 est DÉJÀ isolé : la vue le dit au lieu de créer un lot vide."""
        self._lot()
        gens = list(ImageGeneration.objects.filter(user=self.user).order_by('id'))
        self.client.post(self._url_comme_le_front(gens[0].id))

        rep = self.client.post(self._url_comme_le_front(gens[1].id))
        self.assertEqual(200, rep.status_code)
        self.assertFalse(rep.json().get('unwrapped'))
        self.assertEqual('déjà isolé', rep.json().get('reason'))
        self.assertEqual(2, GenerationBatch.objects.filter(user=self.user).count())


class EnvoyerVersImagerCreeUnLotTest(LotImagerMixin, TestCase):
    """La TROISIÈME porte d'entrée du lot — « Envoyer vers Imager » depuis le gestionnaire.

    Elle ne créait pas de lot : elle posait un `ImageGeneration` PLACEHOLDER en `file2img`,
    portant le fichier dans le champ `prompt_file`, avec la promesse écrite en commentaire que
    « le batch sera créé quand l'utilisateur ouvrira l'Imager ». Personne ne le créait — mesuré
    au portage du 2026-09-10 : **0 génération avec `prompt_file` rempli** en base. L'utilisateur
    envoyait un .txt et récupérait une card fantôme « Batch from X (pending) ».

    Depuis, les trois portes (card historique, barre de détection commune, gestionnaire de
    fichiers) partagent le même cœur `creer_lot_de_prompts`. Le lot est un GESTE commun, pas
    une implémentation par point d'entrée.
    """

    def _envoyer(self, contenu=b'un phare dans la brume\nune foret la nuit\n', nom='wama_temoin_envoi.txt'):
        import tempfile
        from pathlib import Path

        from wama.filemanager.views import import_to_imager

        dossier = Path(tempfile.mkdtemp())
        source = dossier / nom
        source.write_bytes(contenu)
        return import_to_imager(source, self.user)

    def test_envoyer_un_fichier_de_prompts_cree_un_VRAI_lot(self):
        res = self._envoyer()
        self.assertTrue(res.get('imported'))
        self.assertIn('batch_id', res,
                      'la voie « Envoyer vers » ne rend pas de lot : le placeholder est revenu')
        self.assertEqual(2, res['count'])

        lot = GenerationBatch.objects.get(id=res['batch_id'])
        self.assertEqual(2, lot.total)
        gens = list(ImageGeneration.objects.filter(user=self.user).order_by('id'))
        self.assertEqual(2, len(gens))
        self.assertEqual(['un phare dans la brume', 'une foret la nuit'],
                         [g.prompt for g in gens])

    def test_every_lot_format_sent_makes_a_lot_of_its_lines_in_the_domain_it_says(self):
        """« Envoyer vers » takes every lot format the menu offers, reads it by the common lot
        reader, and SAYS the domain of the lot it made — the one the common rule names
        (`app_modes.sent_file_domain`) : the import refused `.md`, `.csv`, `.pdf` and `.docx`, and
        announced no domain (2026-12-15)."""
        from wama.common.utils.app_modes import sent_file_domain
        for name in PROMPT_FILE_NAMES:
            with self.subTest(name=name):
                res = self._envoyer(contenu=_prompt_file(name), nom=name)
                lot = GenerationBatch.objects.get(id=res['batch_id'])
                self.assertEqual(LOT_LINES, _lot_prompts(lot))
                self.assertEqual(lot.domain, res.get('domain'), 'the import says what it made')
                self.assertEqual('image', lot.domain)
                self.assertEqual(lot.domain, sent_file_domain('imager', name))

    def test_aucune_card_FANTOME_ne_subsiste(self):
        """Le défaut se voyait à l'écran, pas dans une exception : une card « (pending) »
        qui n'était le travail de personne. On tient donc l'ABSENCE du placeholder."""
        self._envoyer()
        fantomes = ImageGeneration.objects.filter(user=self.user, generation_mode='file2img')
        self.assertEqual(0, fantomes.count(),
                         'un item `file2img` placeholder a été recréé')
        self.assertEqual(0,
                         ImageGeneration.objects.filter(user=self.user)
                         .exclude(prompt_file='').exclude(prompt_file=None).count(),
                         'le champ `prompt_file` est réalimenté : le lot vit sur le BATCH')

    def test_un_fichier_sans_prompt_exploitable_est_REFUSE_sans_rien_creer(self):
        with self.assertRaises(ValueError):
            self._envoyer(contenu=b'\n\n\n')
        self.assertEqual(0, ImageGeneration.objects.filter(user=self.user).count())
        self.assertEqual(0, GenerationBatch.objects.filter(user=self.user).count())


class LotDePromptsRespecteLaJUMELLETest(TestCase):
    """`creer_lot_de_prompts` doit créer dans l'app CIBLE, jamais dans l'app réelle.

    Régression introduite puis rattrapée le 2026-09-10, en extrayant le cœur de
    `handle_file2img` : la version extraite importait `ImageGeneration`/`GenerationBatch` en
    dur depuis `wama.imager.models`. Appelée pour `imager_01`, elle créait donc le lot dans
    l'imager RÉEL. Le code d'origine résolvait par `django_apps.get_model(app_label, …)`
    précisément pour ça — l'extraction avait perdu ce contrat en route.

    ⚠ Le symptôme est le pire qui soit : la requête répond **200**, et rien n'apparaît. Aucun
    test unitaire de l'app réelle ne pouvait le voir (elle, elle recevait bien son lot) ; c'est
    le scénario nocturne de la JUMELLE qui l'a attrapé — « requête acceptée (200) mais AUCUN
    élément n'apparaît dans imager_01 ». D'où cette garde, qui rend le contrat mesurable sans
    passer par le navigateur.
    """

    def _fichier(self):
        import tempfile
        from pathlib import Path
        d = Path(tempfile.mkdtemp())
        f = d / 'wama_temoin_jumelle.txt'
        f.write_bytes(b'un phare\nune foret\n')
        return f

    def test_le_lot_est_cree_dans_l_app_CIBLE(self):
        from django.apps import apps as django_apps
        from django.contrib.auth import get_user_model
        from wama.imager.views import creer_lot_de_prompts

        try:
            Jumelle = django_apps.get_model('imager_01', 'ImageGeneration')
        except LookupError:
            self.skipTest('jumelle imager_01 non installée sur cet arbre')

        from wama.imager.models import ImageGeneration as Reelle
        user = get_user_model().objects.create_user('lot_jumelle', password='x')
        avant_reel = Reelle.objects.count()

        batch, gens = creer_lot_de_prompts(self._fichier(), 'wama_temoin_jumelle.txt', user,
                                           app_label='imager_01')
        self.assertIsNotNone(batch)
        self.assertEqual(2, len(gens))
        self.assertTrue(all(isinstance(g, Jumelle) for g in gens),
                        'les éléments ont été créés dans l’app RÉELLE au lieu de la jumelle')
        self.assertEqual(avant_reel, Reelle.objects.count(),
                         'l’app réelle a été polluée par un import destiné à la jumelle')

    def test_le_defaut_reste_l_app_reelle(self):
        from django.contrib.auth import get_user_model
        from wama.imager.models import ImageGeneration
        from wama.imager.views import creer_lot_de_prompts

        user = get_user_model().objects.create_user('lot_reel', password='x')
        batch, gens = creer_lot_de_prompts(self._fichier(), 'wama_temoin_jumelle.txt', user)
        self.assertIsNotNone(batch)
        self.assertTrue(all(isinstance(g, ImageGeneration) for g in gens))


class ImageAttacheeAUnInputQuiEXISTETest(TestCase):
    """Le JS de la card ne doit pas SUPPOSER quel input d'image la card rend.

    Depuis que les ports viennent des modèles, l'imager ne déclare plus `reference_image`
    (aucun de ses 12 modèles ne le réclame) mais `work_image`. La card v4 rend donc UN volet
    fichier, servi par `file_input_id` ; `reference_input_id` n'y existe plus. Le JS attachait
    le fichier déposé à `d.refInputId` en dur : sur la v4, **il visait un élément ABSENT et le
    dépôt n'allait nulle part, sans une seule erreur**.

    Mesuré au navigateur le 2026-09-11 — imager (v3) rendait `imgRefInput` + `imgFileInput`,
    imager_01 (v4) `imgFileInput` seul.

    ⚠ Un `.js` ne casse pas à la compilation, il casse dans le navigateur : ce test tient donc
    le CONTRAT en texte. ⚠⚠ La phrase « aucun vérificateur de syntaxe JS n'est installé ici »
    qui figurait ici est FAUSSE depuis le 2026-09-17 (mesure) : `node` est bien absent, mais le
    venv porte `py_mini_racer` (V8) et `esprima`. La validité d'un `.js` s'atteste donc hors
    navigateur — parse du fichier SERVI par **V8**, et exécution si la brique ne touche pas au
    DOM. ⚠ `esprima` seul ne suffit pas : il s'arrête à ES2017 (mesuré le 18/09 sur du chaînage
    optionnel). Recette : skill `renommage-api` §4bis.
    """

    def _js(self, chemin):
        from pathlib import Path
        import wama
        return (Path(wama.__file__).parent.parent / chemin).read_text(encoding='utf-8')

    def test_l_input_d_image_est_RESOLU_avec_un_repli_jamais_suppose(self):
        js = self._js('wama/imager/static/imager/js/input_card.js')
        i = js.index('const refInput =')
        bloc = js[i:i + 220]
        self.assertIn('d.fileInputId', bloc,
                      "`refInput` ne se replie plus sur le port de travail : sur une card qui "
                      "ne rend pas d'input de référence, le dépôt ira nulle part EN SILENCE")
        self.assertIn('refInputId', js[i:i + 320],
                      'l’id résolu doit être exposé — les consommateurs (attache, appariement) '
                      'ne doivent plus lire `d.refInputId` directement')

    def test_l_attache_et_l_appariement_lisent_l_id_RESOLU(self):
        js = self._js('wama/imager/static/imager/js/input_card.js')
        self.assertIn('attach:      [refInputId],', js,
                      'l’attache vise encore l’id DÉCLARÉ au lieu de l’id résolu')
        self.assertNotIn('attach:      [d.refInputId],', js)
        self.assertIn('inputId: refInputId,', js,
                      'le slot d’appariement vise encore l’id déclaré')

    # `test_la_copie_SERVIE_est_le_meme_fichier` RETIRÉ le 2026-09-26 : tenu pour TOUT fichier de
    # toute app par `common/tests_served_assets_contract` (WAMA_VERIFICATION §8).


class DeclaredCompositionTest(TestCase):
    """L'anatomie déclarée des modèles imager (2026-09-19, chantier VRAM décision A).

    Ces déclarations ne servent pas qu'à décrire : elles décident de ce que
    `model_installer.components_for_spec` PÈSE et de ce que `patterns_from_composition` TIRE.
    Une déclaration fausse n'échoue donc pas bruyamment — elle rend deux chiffres plausibles et
    faux. D'où ces gardes, toutes HORS RÉSEAU : le relevé sur les vraies cartes HF vit dans les
    commentaires de `model_config`, il ne peut pas tourner dans une suite de tests.
    """

    def _declared(self):
        from wama.imager.utils.model_config import IMAGER_MODELS
        return {mid: cfg['composition'] for mid, cfg in IMAGER_MODELS.items()
                if cfg.get('composition')}

    # `test_every_declaration_passes_the_manifest_schema` RETIRÉ le 2026-09-26 : la validité au
    # schéma des manifestes est tenue pour TOUTES les apps par
    # `common/tests_model_anatomy.DeclaredCompositionsAreValidTest` (WAMA_VERIFICATION §8).
    # Restent ici les règles propres aux compositions IMAGER (ancrage des motifs).

    def test_a_pattern_names_its_own_role_and_excludes_the_variants(self):
        """Un motif doit être ANCRÉ sur le dossier de son rôle : `vae/*` suffirait à faire
        entrer les 44 Go du pipeline dupliqué sous `vae/` de LTX-distilled, et un `*` nu
        ramasserait les copies `.fp16`, `.bf16`, `.non_ema` et OpenVINO."""
        for mid, composition in self._declared().items():
            for comp in composition['components']:
                pattern, role = comp['pattern'], comp['role']
                self.assertTrue(pattern.startswith(role + '/'),
                                f"{mid}/{role} : le motif ne commence pas par son rôle")
                self.assertTrue(pattern.endswith('.safetensors'),
                                f"{mid}/{role} : seul le format safetensors est déclaré")
                # ⚠ `.fp16`/`.bf16` NE SONT PLUS interdits ici (2026-09-20) : cette assertion
                # disait « une précision marquée est une COPIE », et la MESURE l'a réfutée —
                # SDXL n'a QUE ses fichiers `.fp16` sur ce disque, et c'est eux que le backend
                # demande (`diffusers_backend.py:304`, `variant="fp16"` dès que le dtype est
                # float16). Un marqueur de précision désigne une copie quand la forme pleine
                # coexiste, et LE modèle quand elle est seule — un motif ne permet pas de le
                # savoir, seul le disque le dit. Ce qui reste interdit ne dépend, lui, d'aucun
                # état : les poids d'ENTRAÎNEMENT et ceux d'un AUTRE moteur ne sont jamais le
                # modèle que WAMA charge.
                for marker in ('non_ema', 'openvino', 'flax', 'onnx', 'msgpack'):
                    self.assertNotIn(marker, pattern,
                                     f"{mid}/{role} : {marker} n'est pas un composant chargé")

    def test_the_discovery_carries_the_declaration_to_the_catalog(self):
        """Le trou fermé le 19/09 : la déclaration existait, la découverte ne la transmettait
        pas — `ModelInfo` naissait sans `composition`, donc les composants n'atteignaient jamais
        le catalogue. Une déclaration que personne ne transporte ne décide de rien."""
        from wama.model_manager.services.model_registry import ModelRegistry
        registry = ModelRegistry()
        registry._discover_imager_models()
        carried = {key: info.composition for key, info in registry._models.items()
                  if (info.composition or {}).get('components')}
        self.assertGreaterEqual(len(carried), 12,
                                "la découverte imager ne transporte pas les compositions")
        fastwan = carried.get('imager:fastwan-2.2-ti2v-5b') or {}
        self.assertEqual({c['role'] for c in fastwan.get('components', [])},
                         {'transformer', 'text_encoder', 'vae'})

    def test_every_model_is_installable_by_the_route_where_the_imager_reads_it(self):
        """2026-10-18 : sans `install_dir`, une ligne absente ne s'installait qu'AU CHARGEMENT, à
        côté du catalogue (`spec_for_catalog_row` rendait None). L'emplacement déclaré est le
        dossier que l'imager passe en `cache_dir=` — et celui où le pilote `hf` installe."""
        from pathlib import Path
        from types import SimpleNamespace
        from wama.imager.utils.model_config import get_model_info
        from wama.model_manager.services.model_installer import pull_hf_model, spec_for_catalog_row
        from wama.model_manager.services.model_registry import ModelRegistry
        registry = ModelRegistry()
        registry._models = {}
        registry._discover_imager_models()
        for key, info in registry._models.items():
            with self.subTest(key=key):
                # The fields `spec_for_catalog_row` reads on a real catalogue row — `name` and
                # `platform_ref` too, since its YOLO form (629868810) reads them.
                row = SimpleNamespace(model_key=key, name=info.name, platform_ref=info.platform_ref,
                                      hf_repo=info.hf_repo, extra_info=info.extra_info,
                                      composition=info.composition)
                spec = spec_for_catalog_row(row)
                self.assertEqual('hf', (spec or {}).get('kind'), f'{key} : pas installable par la route')
                target = pull_hf_model(spec['ref'], spec['category'], spec.get('family'),
                                       dry_run=True)['target']
                self.assertEqual(Path(get_model_info(key.split(':', 1)[1])['cache_dir']).resolve(),
                                 Path(target).resolve())

    def test_an_adapter_is_installed_where_the_backend_reads_it_not_beside_its_backbone(self):
        """2026-10-19 : the logo LoRA declared the FLUX folder — its BACKBONE's. The catalogue
        detected it there and the route would have installed it there, while the backend reads it
        under `logo` (and pulled it at load). The backbone has its own row, asked for by
        `model_readiness` (`AnAdapterBringsItsBackboneTest`)."""
        from pathlib import Path
        from unittest import mock
        from wama.common.backends.diffusers_backend import DiffusersBackend
        from wama.imager.utils.model_config import IMAGER_MODELS, get_model_info
        adapters = [n for n, c in IMAGER_MODELS.items() if c.get('model_type') == 'lora']
        self.assertTrue(adapters, 'no adapter left : the case proves nothing')
        for name in adapters:
            with self.subTest(name=name):
                pipe = mock.MagicMock()
                DiffusersBackend._apply_flux_lora(
                    None, pipe, IMAGER_MODELS[name]['platform_ref'].partition(':')[2], 0.8)
                self.assertEqual(Path(get_model_info(name)['cache_dir']).resolve(),
                                 Path(pipe.load_lora_weights.call_args.kwargs['cache_dir']).resolve())

    def test_an_adapter_declares_nothing_rather_than_a_misleading_weight(self):
        """La LoRA logo ne pèse que 0,04 Go de fichier, mais son empreinte est celle de sa
        dorsale FLUX.1-dev. Declarer sa composition ferait répondre « 0,04 Go » — exact sur les
        fichiers, faux sur l'empreinte. Mieux vaut indéterminable qu'un chiffre trompeur."""
        from wama.imager.utils.model_config import IMAGER_MODELS
        lora = IMAGER_MODELS['flux-lora-logo-design']
        self.assertEqual(lora.get('model_type'), 'lora')
        self.assertNotIn('composition', lora,
                         "une composition ici ferait passer 0,04 Go pour l'empreinte du modèle")
        self.assertTrue(lora.get('base_model'), "la dorsale doit rester déclarée")


class VideoSettingsTakenIntoAccountTest(LotImagerMixin, TestCase):
    """Every video setting is either APPLIED or SAID to be ignored (2026-09-23, Fabien:
    « 15 s demandées, 5 obtenues » and output settings offering mp3 for a video)."""

    def test_output_format_posted_at_deposit_reaches_a_video_generation(self):
        rep = self.client.post(reverse('imager:create'), {
            'generation_mode': 'txt2vid', 'prompt': 'a lighthouse', 'model': 'auto',
            'output_format': 'webm', 'output_quality': 'web'})
        self.assertEqual(200, rep.status_code, rep.content[:200])
        gen = ImageGeneration.objects.get(id=rep.json()['generation_id'])
        self.assertEqual(('webm', 'web'), (gen.output_format, gen.output_quality))

    def test_the_add_view_returns_the_common_id(self):
        """`id`, the contract of an add view: `addToQueue` groups a lot by it (2026-11-03)."""
        rep = self.client.post(reverse('imager:create'), {'generation_mode': 'txt2vid', 'prompt': 'a lighthouse'})
        self.assertEqual(rep.json()['generation_id'], rep.json()['id'])

    def test_an_image_format_posted_for_a_video_is_turned_down_by_its_name(self):
        """It was ignored in silence until 2026-12-04 (Fabien : an unreadable value is SAID)."""
        rep = self.client.post(reverse('imager:create'), {
            'generation_mode': 'txt2vid', 'prompt': 'a lighthouse', 'output_format': 'webp'})
        self.assertEqual(400, rep.status_code, rep.content[:200])
        self.assertIn('webp', rep.json()['error'])
        self.assertFalse(ImageGeneration.objects.filter(prompt='a lighthouse').exists())

    def test_each_domain_offers_its_own_formats_and_never_an_audio_one(self):
        from wama.imager.params import IMAGE_PARAMS, VIDEO_PARAMS

        def formats(params):
            return {c[0] for p in params if p.name == 'output_format' for c in p.choices}
        self.assertTrue({'mp4', 'webm'} <= formats(VIDEO_PARAMS))
        self.assertFalse({'mp3', 'wav', 'ogg'} & formats(VIDEO_PARAMS))
        self.assertIn('webp', formats(IMAGE_PARAMS))
        self.assertNotIn('mp4', formats(IMAGE_PARAMS))

    def test_quality_shows_only_with_a_chosen_format(self):
        from wama.imager.params import VIDEO_PARAMS
        quality = next(p for p in VIDEO_PARAMS if p.name == 'output_quality')
        self.assertEqual('output_format', quality.show_if['field'])
        self.assertNotIn('original', quality.show_if['in'])

    def test_the_console_says_the_effective_duration_and_what_the_model_ignores(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        from wama.imager import tasks
        gen = ImageGeneration.objects.create(
            user=self.user, generation_mode='txt2vid', prompt='p', model='fastwan-2.2-ti2v-5b',
            video_duration=15, video_fps=16, video_resolution='480p', steps=30, guidance_scale=5)
        backend = SimpleNamespace(MODEL_PROFILES={'fastwan-2.2-ti2v-5b': {
            'dmd_timesteps': (1000, 757, 522), 'guidance_scale': 1.0}})
        w, h = gen.get_video_resolution()
        params = SimpleNamespace(num_frames=121, width=w, height=h)
        with patch.object(tasks, '_console') as console:
            tasks._report_effective_video_settings(1, gen, backend, params, 24)
        said = ' '.join(c.args[1] for c in console.call_args_list)
        self.assertIn('5.0 s au lieu des 15 s', said)
        self.assertIn('24 i/s imposés', said)
        self.assertIn('Résolution native', said)
        self.assertIn('prompt négatif sans effet', said)


class VideoNativeLimitsTest(TestCase):
    """Native video limits come from the model DECLARATION, for the screen AND the task
    (2026-09-23, Fabien: « les paramètres tirent leurs infos des capacités des modèles »)."""

    def _caps(self, model_id):
        from wama.common.utils.model_capabilities import (derive_inputs_from_tasks,
                                                          video_caps_from_declaration)
        from wama.common.utils.model_declarations import declaration
        decl = declaration('imager', model_id)
        tokens = derive_inputs_from_tasks(decl.get('tasks', ''), is_video=True)['tokens']
        return video_caps_from_declaration(decl, tokens)

    def test_fastwan_is_native_up_to_5s_then_extended_by_segments(self):
        caps = self._caps('fastwan-2.2-ti2v-5b')
        self.assertEqual((24, 121, 'segments'),
                         (caps['fps'], caps['max_frames'], caps['duration_extension']))
        self.assertAlmostEqual(caps['max_duration_s'], 5.04, places=2)
        self.assertEqual('1280x704', caps['native_resolution'])

    def test_cogvideox_native_rate_is_8_fps_for_49_frames(self):
        """The declaration said 24 fps while the task imposed 8 — the model card says 8."""
        caps = self._caps('cogvideox-5b-i2v')
        self.assertEqual((8, 49), (caps['fps'], caps['max_frames']))
        self.assertEqual('segments', caps['duration_extension'], 'image-to-video can chain')

    def test_a_text_to_video_only_model_is_bounded(self):
        caps = self._caps('mochi-1-preview')
        self.assertEqual(84, caps['max_frames'])
        self.assertNotIn('duration_extension', caps)

    def test_the_catalog_receives_the_limits(self):
        from wama.model_manager.services.model_registry import ModelRegistry
        registry = ModelRegistry()
        registry._models = {}
        registry._discover_imager_models()
        caps = registry._models['imager:fastwan-2.2-ti2v-5b'].capabilities
        self.assertEqual(('segments', 121), (caps['duration_extension'], caps['max_frames']))

    def test_the_duration_slider_reads_the_model_capability(self):
        from wama.imager.params import VIDEO_PARAMS_JSON
        by_name = {p['name']: p for p in VIDEO_PARAMS_JSON}
        self.assertEqual('max_duration_s', by_name['video_duration']['cap_from']['capability'])
        self.assertEqual('fixed', by_name['video_fps']['cap_from']['mode'])


class SegmentExtensionTest(TestCase):
    """Beyond one pass, the video is PROLONGED by image→video segments, each starting from the
    last frame of the previous one; the repeated first frame is dropped at each joint."""

    def test_segment_count_accounts_for_the_shared_frame(self):
        from wama.imager.tasks import _segment_count
        self.assertEqual(1, _segment_count(121, 121))
        self.assertEqual(2, _segment_count(241, 121))   # 121 + 120 new
        self.assertEqual(3, _segment_count(361, 121))   # 15 s at 24 fps
        self.assertEqual(4, _segment_count(362, 121))

    def test_frames_are_chained_from_the_last_frame_and_trimmed(self):
        import os
        import tempfile
        from dataclasses import dataclass
        from types import SimpleNamespace

        import numpy as np
        from wama.imager.tasks import _extend_by_segments

        @dataclass
        class Params:
            num_frames: int = 5
            reference_image: str = None
            generation_mode: str = 'txt2vid'
            seed: int = None

        calls = []

        def run(params, callback):
            from PIL import Image
            calls.append((params.generation_mode, params.seed,
                          np.asarray(Image.open(params.reference_image))[0, 0, 0]))
            start = len(calls) * 10
            return SimpleNamespace(success=True, error=None, video_frames=[
                np.full((2, 2, 3), (start + i) / 255.0) for i in range(5)])

        first = [np.full((2, 2, 3), i / 255.0) for i in range(5)]
        with tempfile.TemporaryDirectory() as tmp:
            frames = _extend_by_segments(run, Params(), first, 12, 7, tmp)
            self.assertEqual([], os.listdir(tmp), 'start frames are cleaned up')
        self.assertEqual(12, len(frames))
        self.assertEqual([('img2vid', 8, 4), ('img2vid', 9, 14)], calls,
                         'each segment starts from the LAST frame, with a fresh seed')

    def test_a_failed_segment_keeps_what_was_made(self):
        import tempfile
        from dataclasses import dataclass
        from types import SimpleNamespace

        from wama.imager.tasks import _extend_by_segments

        @dataclass
        class Params:
            num_frames: int = 3
            reference_image: str = None

        from PIL import Image
        first = [Image.new('RGB', (2, 2)) for _ in range(3)]
        with tempfile.TemporaryDirectory() as tmp:
            frames = _extend_by_segments(
                lambda p, c: SimpleNamespace(success=False, error='boom', video_frames=[]),
                Params(), first, 9, None, tmp)
        self.assertEqual(3, len(frames))


class RelocatedImageListTest(LotImagerMixin, TestCase):
    """The imager's 4-image preview was lost (2026-09-23): the move to the user home relocated
    the files but not `generated_images`, a JSON list of ABSOLUTE paths that the migration did
    not read. The list now follows its files, through the path-list declaration of retention."""

    def test_a_moved_image_list_is_realigned_and_keeps_its_absolute_form(self):
        import tempfile
        from pathlib import Path

        from django.test import override_settings
        from wama.common.management.commands.migrate_media_to_user_home import realign_path_lists
        with tempfile.TemporaryDirectory() as tmp, override_settings(MEDIA_ROOT=tmp):
            root = Path(tmp)
            uid = self.user.id
            moved = root / 'users' / str(uid) / 'imager' / 'output' / 'image'
            moved.mkdir(parents=True)
            old = [str(root / 'imager' / str(uid) / 'output' / 'image' / f'gen_{i}.png')
                   for i in range(4)]
            for i in range(4):
                (moved / f'gen_{i}.png').write_bytes(b'png')
            gen = ImageGeneration.objects.create(user=self.user, prompt='p', num_images=4,
                                                 generated_images=old)
            self.assertEqual(1, realign_path_lists(root, apply=False, filtre='imager'))
            gen.refresh_from_db()
            self.assertEqual(old, gen.generated_images, 'the plan writes nothing')
            realign_path_lists(root, apply=True, filtre='imager')
            gen.refresh_from_db()
            self.assertEqual([(moved / f'gen_{i}.png').as_posix() for i in range(4)],
                             gen.generated_images)
            self.assertEqual(0, realign_path_lists(root, apply=False, filtre='imager'),
                             'a second pass finds nothing left to do')


class ContinuationTest(TestCase):
    """LTX continues a video from its LAST FRAMES (2026-09-23): the chained segments of FastWan
    started from a single image and showed their joints (Fabien, 15 s generation)."""

    def test_ltx_continues_while_fastwan_only_restarts_from_an_image(self):
        caps = VideoNativeLimitsTest._caps(None, 'ltx-video-13b-0.9.8-distilled')
        self.assertEqual(('continuation', 25),
                         (caps['duration_extension'], caps['continuation_frames']))
        self.assertEqual('segments',
                         VideoNativeLimitsTest._caps(None, 'fastwan-2.2-ti2v-5b')['duration_extension'])

    def test_segment_count_with_a_continuation_overlap(self):
        from wama.imager.tasks import _segment_count
        self.assertEqual(2, _segment_count(257 + 232, 257, 25))   # 257 then 232 fresh frames
        self.assertEqual(3, _segment_count(257 + 233, 257, 25))

    def test_the_next_segment_receives_the_last_frames_and_drops_them_at_the_joint(self):
        import tempfile
        from dataclasses import dataclass
        from types import SimpleNamespace

        from PIL import Image
        from wama.imager.tasks import _extend_by_segments

        @dataclass
        class Params:
            num_frames: int = 9
            reference_image: str = None
            reference_frames: list = None

        seen = []

        def run(params, callback):
            seen.append([f.getpixel((0, 0))[0] for f in params.reference_frames])
            return SimpleNamespace(success=True, error=None, video_frames=[
                Image.new('RGB', (2, 2), (100 + i, 0, 0)) for i in range(9)])

        first = [Image.new('RGB', (2, 2), (i, 0, 0)) for i in range(9)]
        with tempfile.TemporaryDirectory() as tmp:
            frames = _extend_by_segments(run, Params(), first, 15, None, tmp, overlap=3)
        self.assertEqual([[6, 7, 8]], seen, 'the 3 LAST frames condition the next pass')
        self.assertEqual([0, 1, 2, 3, 4, 5, 6, 7, 8, 103, 104, 105, 106, 107, 108],
                         [f.getpixel((0, 0))[0] for f in frames], 'the 3 repeated frames are dropped')


class RecommendedSamplingTest(TestCase):
    """A distilled model is SAID to need few steps and no free guidance (LTX #275 ran at 30
    steps / guidance 15, doubling the compute and degrading the image)."""

    def test_the_catalog_receives_the_recommended_sampling(self):
        from wama.model_manager.services.model_registry import ModelRegistry
        registry = ModelRegistry()
        registry._models = {}
        registry._discover_imager_models()
        caps = registry._models['imager:ltx-video-13b-0.9.8-distilled'].capabilities
        self.assertEqual((8, 1.0), (caps['recommended_steps'], caps['recommended_guidance']))

    def test_the_steps_and_guidance_fields_recall_it(self):
        from wama.imager.params import IMAGE_PARAMS_JSON, VIDEO_PARAMS_JSON
        for schema in (IMAGE_PARAMS_JSON, VIDEO_PARAMS_JSON):
            by_name = {p['name']: p for p in schema}
            self.assertEqual('recommended_steps', by_name['steps']['cap_from']['capability'])
            self.assertEqual('recommended_guidance',
                             by_name['guidance_scale']['cap_from']['capability'])


class InputCardReadsThePanelTest(TestCase):
    """Le MODÈLE et le PROMPT NÉGATIF sont des réglages du VOLET (2026-09-28, CARD_DESIGN §11.11
    Étape 3 (c)). La card d'entrée de l'imager les portait aussi — un select de modèle en double
    de celui du volet, un prompt négatif que le volet n'avait pas — dans une zone d'extension
    (`extra_zone_template`, une des 4 que §11.8 demande d'absorber). Elle n'en a plus aucune."""

    def _read(self, relative):
        from pathlib import Path
        import wama
        return (Path(wama.__file__).parent.parent / relative).read_text(encoding='utf-8')

    def test_the_card_binds_to_the_panel_select_declared_by_the_schema(self):
        import re
        from wama.imager.params import IMAGE_PARAMS_JSON, VIDEO_PARAMS_JSON
        declared = [next(p for p in schema if p['name'] == 'model')['dom_id']['panel']
                    for schema in (IMAGE_PARAMS_JSON, VIDEO_PARAMS_JSON)]
        bound = re.findall(r"selectId: '([\w-]+)'", self._read('wama/imager/static/imager/js/input_card.js'))
        self.assertEqual(declared, bound,
                         'la card ne se lie pas au select de modèle que le schéma rend au volet')

    def test_the_negative_prompt_has_a_panel_surface_in_both_domains(self):
        from wama.imager.params import IMAGE_PARAMS_JSON, VIDEO_PARAMS_JSON
        ids = [next(p for p in schema if p['name'] == 'negative_prompt')['dom_id'].get('panel')
               for schema in (IMAGE_PARAMS_JSON, VIDEO_PARAMS_JSON)]
        self.assertTrue(all(ids), 'le prompt négatif n’a plus de domicile au volet')
        self.assertNotEqual(ids[0], ids[1], 'un id de volet est aussi la clé du réglage stocké')

    def test_the_card_script_runs_after_the_panel_is_rendered(self):
        """input_card.js se lie au select du volet, que index.js rend : l'ORDRE est porteur."""
        page = self._read('wama/imager/templates/imager/index.html')
        self.assertLess(page.index("static_v 'imager/js/index.js'"),
                        page.index("static_v 'imager/js/input_card.js'"))

    def test_the_card_has_no_extension_zone_any_more(self):
        from pathlib import Path
        import wama
        page = self._read('wama/imager/templates/imager/index.html')
        self.assertFalse('extra_zone_template=' in page,
                         'une card de l’imager inclut de nouveau une zone d’extension')
        templates = Path(wama.__file__).parent / 'imager' / 'templates' / 'imager'
        self.assertFalse((templates / '_model_zone.html').exists())
        js = self._read('wama/imager/static/imager/js/input_card.js')
        for gone in ('ModelSelect', 'NegativePrompt', 'batchFile'):
            self.assertNotIn(gone, js, f'{gone} : la card relit un champ qu’elle ne rend plus')


class CatalogKeyModelTest(TestCase):
    """The imager stores CATALOGUE KEYS (route F4b, 2026-09-29): a model installed from the
    model manager (`huggingface:…`) is choosable and launchable without a line of imager code."""

    def setUp(self):
        self.user = User.objects.create_user('imager_catalog_keys', password='x')

    def _gen(self, model, **kw):
        return ImageGeneration.objects.create(user=self.user, prompt='p', model=model, **kw)

    def test_a_bare_id_is_written_as_an_imager_key_and_a_key_is_kept(self):
        self.assertEqual('imager:hunyuan-image-2.1', self._gen('hunyuan-image-2.1').model)
        self.assertEqual('huggingface:Org/Img', self._gen('huggingface:Org/Img').model)
        self.assertEqual('auto', self._gen('auto').model)

    def test_the_migration_rekeys_bare_rows_and_reverses_exactly(self):
        import importlib
        from django.apps import apps
        migration = importlib.import_module('wama.imager.migrations.0023_model_catalog_keys')
        bare, auto, foreign = self._gen('x'), self._gen('auto'), self._gen('huggingface:Org/Img')
        ImageGeneration.objects.filter(pk=bare.pk).update(model='sdxl')   # a row from before
        migration.to_catalog_keys(apps, None)
        values = dict(ImageGeneration.objects.filter(user=self.user).values_list('pk', 'model'))
        self.assertEqual({bare.pk: 'imager:sdxl', auto.pk: 'auto',
                          foreign.pk: 'huggingface:Org/Img'}, values)
        migration.to_bare_ids(apps, None)
        values = dict(ImageGeneration.objects.filter(user=self.user).values_list('pk', 'model'))
        self.assertEqual({bare.pk: 'sdxl', auto.pk: 'auto',
                          foreign.pk: 'huggingface:Org/Img'}, values,
                         'the reverse strips only the key the migration added')

    def test_the_default_of_a_new_generation_is_auto(self):
        self.assertEqual('auto', ImageGeneration._meta.get_field('model').default)


class LaunchDispatchTest(TestCase):
    """The class DERIVES from the model's declared engine, the instance comes from the COMMON door
    (`backend_instance_for_key`) — the app holds no registry of engines. What the launch does with
    each outcome."""

    def _dispatch(self, model_key, resolved):
        from unittest.mock import patch
        from wama.imager import tasks
        with patch('wama.common.backends.manager.backend_for_key', return_value=resolved):
            return tasks._image_backend_for(model_key)

    @staticmethod
    def _engine(name, available=True):
        from wama.common.backends.image_generation_base import ImageGenerationBackend

        def load(self, model_name=None):
            self._loaded = True
            return True

        def unload(self):
            self._loaded = False
        return type(name, (ImageGenerationBackend,), {
            'is_available': classmethod(lambda cls: available), 'load': load, 'unload': unload,
            'generate': lambda self, params, progress_callback=None: None})

    def test_an_unresolved_model_stops_and_says_so_whatever_its_source(self):
        """An unresolved « imager: » model went to a « default » engine until 2026-12-03."""
        for key in ('huggingface:Org/Img', 'imager:sdxl'):
            with self.subTest(key=key):
                backend, error = self._dispatch(key, None)
                self.assertIsNone(backend)
                self.assertIn(key, error)

    def test_the_instance_is_shared_between_tasks_and_carries_the_key(self):
        engine = self._engine('SharedEngine')
        first, error = self._dispatch('imager:sdxl', engine)
        self.assertIsNone(error)
        again, _ = self._dispatch('huggingface:Org/Img', engine)
        self.assertIs(first, again, 'the pipeline stays warm between tasks')
        self.assertEqual('huggingface:Org/Img', again.catalogue_key)

    def test_an_unavailable_engine_is_named_in_the_error(self):
        backend, error = self._dispatch('huggingface:Org/Img', self._engine('AbsentEngine', False))
        self.assertIsNone(backend)
        self.assertIn('AbsentEngine', error)

    def test_one_generator_is_resident_the_one_that_serves(self):
        """The common door keeps every class loaded ; an offloading engine holds 12 to 40 GB of the
        MACHINE's memory, which the governor of the card does not measure."""
        from wama.imager import tasks
        first, _ = self._dispatch('imager:a', self._engine('FirstEngine'))
        first.load('a')
        tasks._release_other_generators(self._dispatch('imager:a', type(first))[0])
        self.assertTrue(first.is_loaded, 'the same engine keeps its model from one task to the next')
        second, _ = self._dispatch('imager:b', self._engine('SecondEngine'))
        self.assertTrue(first.is_loaded, 'choosing an engine frees nothing : its model may be waited for')
        tasks._release_other_generators(second)
        self.assertFalse(first.is_loaded, 'another engine takes the place')
        self.assertIsNot(first, second)


class AutoModelReturnsKeysTest(TestCase):
    """« auto » is drawn in the SAME set as the select — every source, no `source='imager'`
    anchor — so what it returns is a full catalogue key."""

    def _resolve(self, stored, drawn, mode='txt2img'):
        from types import SimpleNamespace
        from unittest.mock import patch
        from wama.imager.utils import auto_model
        gen = SimpleNamespace(model=stored, generation_mode=mode)
        with patch.object(auto_model, 'resolve_model_choice', return_value=drawn) as draw:
            return auto_model.resolve_auto_model(gen), draw.call_args

    def test_a_draw_is_returned_as_a_key(self):
        self.assertEqual('imager:sdxl', self._resolve('auto', 'sdxl')[0])
        self.assertEqual('huggingface:Org/Img', self._resolve('auto', 'huggingface:Org/Img')[0])

    def test_the_draw_is_bounded_by_capability_never_by_source(self):
        _, call = self._resolve('auto', 'imager:sdxl', mode='txt2vid')
        self.assertNotIn('source', call.kwargs['spec'])
        self.assertEqual('video', call.kwargs['spec']['modality'])
        self.assertTrue(call.kwargs['fallback'].startswith('imager:'))

    def test_a_bare_stored_value_is_requested_as_its_key(self):
        _, call = self._resolve('sdxl', 'imager:sdxl')
        self.assertEqual('imager:sdxl', call.args[0])


class ModelChipTest(TestCase):
    """The card names the model by its catalogue LABEL (a schema chip), never the raw key."""

    def test_the_card_chip_resolves_the_stored_key(self):
        from wama.common.utils import card_chips
        from wama.imager.params import IMAGE_PARAMS_JSON
        from wama.model_manager.models import AIModel
        AIModel.objects.create(
            model_key='imager:chip-witness', name='Témoin de chip', model_type='diffusion',
            source='imager', vram_gb=1.0, is_available=True, is_downloaded=True,
            is_proposed=False, capabilities={'task': 'text-to-image'})
        card_chips._CATALOGUE_MEMO.clear()
        user = User.objects.create_user('imager_chip', password='x')
        gen = ImageGeneration.objects.create(user=user, prompt='p', model='chip-witness')
        labels = [c['label'] for c in card_chips.chips_for(gen, IMAGE_PARAMS_JSON)]
        self.assertIn('Témoin de chip', labels)
        self.assertNotIn('imager:chip-witness', labels)


class ResolutionFromCapabilitiesTest(TestCase):
    """The sizes the imager offers DERIVE from the model's catalogue capabilities (2026-09-30),
    whatever its source — Supra2-IMG (fixed 256) was offered 896×512 by an app-local table."""

    def _model(self, key, **caps):
        from wama.model_manager.models import AIModel
        return AIModel.objects.create(
            model_key=key, name=key, model_type='diffusion', source=key.split(':')[0],
            vram_gb=1.0, is_available=True, is_downloaded=True, is_proposed=False,
            capabilities={'task': 'text-to-image', **caps})

    def test_a_declaration_translates_into_canonical_bounds(self):
        from wama.common.utils.model_capabilities import (resolution_bounds,
                                                          resolution_caps_from_declaration)
        caps = resolution_caps_from_declaration(
            {'resolution': '1024x1024', 'min_resolution': 512, 'max_resolution': 2048})
        self.assertEqual({'native_resolution': '1024x1024', 'min_resolution': 512,
                          'max_resolution': 2048}, caps)
        self.assertEqual({'max_resolution': 2048}, resolution_caps_from_declaration({'resolution': 2048}),
                         'an integer is a MAXIMUM side, never a default')
        fixed = resolution_bounds({'native_resolution': '256x256', 'min_resolution': 256,
                                   'max_resolution': 256})
        self.assertTrue(fixed['fixed'])
        self.assertEqual((256, 256), fixed['native'])

    def test_every_image_declaration_reaches_the_catalogue_bounds(self):
        from wama.common.utils.model_capabilities import resolution_caps_from_declaration
        from wama.imager.utils.model_config import IMAGER_MODELS
        for model_id, decl in IMAGER_MODELS.items():
            if decl.get('type') != 'image':
                continue
            with self.subTest(model=model_id):
                caps = resolution_caps_from_declaration(decl)
                self.assertIn('native_resolution', caps)
                self.assertLessEqual(caps['min_resolution'], caps['max_resolution'])

    def test_a_fixed_size_model_is_offered_its_size_only(self):
        from wama.imager.models import get_model_resolution_config, get_recommended_resolutions
        self._model('huggingface:Org/Fixed', native_resolution='256x256',
                    min_resolution=256, max_resolution=256)
        config = get_model_resolution_config('huggingface:Org/Fixed')
        self.assertEqual(('256x256', True), (config['default'], config['fixed']))
        self.assertEqual(['256x256'], [r['key'] for r in get_recommended_resolutions(
            'huggingface:Org/Fixed')])

    def test_each_declaration_says_what_the_engine_that_renders_it_applies(self):
        """Steps, guidance and size bounds were copied by hand from the engine tables, and the
        copies had drifted (revérification of 2026-12-01) : qwen-image-edit declared 50 steps (40 at
        its engine), flux-1-dev a smallest side of 256 that `diffusers_backend` raised to 512 at
        render. The engine is the one the declaration's `pipeline` routes to."""
        from wama.common.backends.diffusers_backend import DiffusersBackend
        from wama.common.backends.flux2_klein_backend import SUPPORTED_MODELS as FLUX2
        from wama.common.backends.qwen_image_backend import SUPPORTED_MODELS as QWEN
        from wama.imager.utils.model_config import IMAGER_MODELS
        tables = {'qwen_image': QWEN, 'flux2_klein': FLUX2}
        names = {'default_steps': ('default_steps',),
                 'default_guidance_scale': ('default_guidance_scale', 'default_true_cfg'),
                 'min_resolution': ('min_resolution',), 'max_resolution': ('max_resolution',)}
        checked = 0
        for model_id, decl in IMAGER_MODELS.items():
            engine = tables.get(decl.get('pipeline'), DiffusersBackend.SUPPORTED_MODELS)
            if model_id not in engine:
                continue
            for key, at_engine in names.items():
                for name in at_engine:
                    if name in engine[model_id]:
                        with self.subTest(model=model_id, fact=key):
                            self.assertEqual(engine[model_id][name], decl.get(key))
                            checked += 1
        self.assertGreaterEqual(checked, 15, 'the engines of the imager were all read')

    def test_a_provenance_reads_the_row_it_designates(self):
        """The select may hold a provenance (`huggingface:org/name`, written by the assistant) :
        the endpoint reads the row it designates, as the common size route and the birth do
        (`resolve_catalog_key`, revérification of 2026-12-01)."""
        from wama.imager.models import get_model_resolution_config
        row = self._model('imager:provenance-fixed', native_resolution='256x256',
                          min_resolution=256, max_resolution=256)
        row.platform_ref = 'huggingface:Org/Provenance-Fixed'
        row.save(update_fields=['platform_ref'])
        self.assertTrue(get_model_resolution_config('huggingface:Org/Provenance-Fixed')['fixed'])

    def test_a_bounded_model_gets_its_native_size_first_then_what_fits(self):
        from wama.imager.models import get_recommended_resolutions
        self._model('imager:bounded', native_resolution='1024x1024',
                    min_resolution=512, max_resolution=1536)
        keys = [r['key'] for r in get_recommended_resolutions('imager:bounded')]
        self.assertEqual('1024x1024', keys[0])
        self.assertIn('1344x768', keys)
        self.assertNotIn('2048x2048', keys, 'beyond the declared maximum')

    def test_a_model_without_bounds_keeps_the_historical_default(self):
        from wama.common.utils.model_capabilities import DEFAULT_SIZE_BOUNDS
        from wama.imager.models import get_model_resolution_config
        config = get_model_resolution_config('huggingface:Org/Unknown')
        self.assertEqual((DEFAULT_SIZE_BOUNDS['min'], DEFAULT_SIZE_BOUNDS['max'],
                          '512x512'), (config['min_size'], config['max_size'], config['default']))

    def test_the_endpoint_says_fixed_and_reads_the_recommended_sampling(self):
        self._model('huggingface:Org/Fixed', native_resolution='256x256', min_resolution=256,
                    max_resolution=256, recommended_steps=12, recommended_guidance=3.0)
        from wama.accounts.permissions import GROUP_PREFIX
        user = User.objects.create_user('imager_resolutions', password='x')
        user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}communication')[0])
        self.client.force_login(user)
        rep = self.client.get(reverse('imager:api_model_resolutions'),
                              {'model': 'huggingface:Org/Fixed'})
        self.assertEqual(200, rep.status_code, rep.content[:200])
        data = rep.json()
        self.assertEqual((['256x256'], True, 12, 3.0),
                         (data['recommended'], data['fixed'], data['default_steps'],
                          data['default_guidance_scale']))


class GenerationBornByTheCommonCascadeTest(TestCase):
    """The imager's own rules on top of the common cascade (`views.new_generation_settings`,
    2026-10-18): the steps and guidance are LEFT to the model (2026-12-03) and read at launch, an
    empty posted seed stays random even when a seed was remembered, and a video is born with the
    VIDEO schema's defaults (each video mode used to write its own: 50 steps, guidance 5). The
    rule itself is the common one (`tests_birth_settings`,
    `TheChosenModelAtBirthAndAtLaunchTest`) ; here, the imager's view and its two domains."""

    def setUp(self):
        self.user = get_user_model().objects.create_user('imager_birth', password='x')

    def test_both_domains_leave_steps_and_guidance_to_the_model_drawn(self):
        """Fabien, 2026-12-03 : « Vide = celui du modèle ». Born empty in both domains, read at launch
        by catalogue key on the model « auto » drew, handed to the engine under ITS names ; nothing
        recommended : the engine's own values play (Mochi : 50 steps, not the 30 of the schema)."""
        from wama.common.backends.image_generation_base import GenerationParams
        from wama.common.backends.mochi_backend import MochiBackend
        from wama.imager import tasks, views
        from wama.imager.models import ImageGeneration
        from wama.model_manager.models import AIModel
        AIModel.objects.create(
            model_key='imager:birth-distilled', name='birth-distilled', model_type='diffusion',
            source='imager', vram_gb=1.0, is_available=True, is_downloaded=True, is_proposed=False,
            capabilities={'task': 'text-to-image', 'recommended_steps': 8,
                          'recommended_guidance': 1.5})
        for mode in ('txt2img', 'txt2vid'):
            with self.subTest(mode=mode):
                born = views.new_generation_settings(self.user, mode, {'model': 'auto', 'steps': ''})
                self.assertEqual((None, None), (born.get('steps'), born.get('guidance_scale')))
        item = ImageGeneration.objects.create(user=self.user, prompt='x', model='auto')
        drawn = tasks._model_tuning(item, 'imager:birth-distilled')
        self.assertEqual({'num_inference_steps': 8, 'guidance_scale': 1.5},
                         tasks._tuning_kwargs(drawn, steps='num_inference_steps'))
        item.steps = 20
        self.assertEqual({'steps': 20, 'guidance_scale': 1.5}, tasks._model_tuning(item, 'imager:birth-distilled'))
        item.steps = None
        silent = tasks._model_tuning(item, 'imager:unknown')
        self.assertEqual({}, silent)
        self.assertEqual(30, GenerationParams(prompt='x', **tasks._tuning_kwargs(silent)).steps)
        self.assertEqual(50, MochiBackend.PARAMS(
            prompt='x', **tasks._tuning_kwargs(silent, steps='num_inference_steps')).num_inference_steps)

    def test_a_prompt_file_may_leave_an_option_empty(self):
        """`"steps": null` (the very value of the column since 2026-12-03) made the WHOLE file fail ;
        empty is « not given », like the empty cell of a CSV. Read as a LINE of the common lot
        mechanism (`parse_batch_lines`), the form the imager reads since 2026-12-15."""
        from wama.common.utils.batch_parsers import judged_line_settings, parse_batch_lines
        from wama.imager.params import IMAGE_PARAMS_JSON

        def read(options):
            return judged_line_settings({'line_num': 1, 'prompt': 'a', 'options': options},
                                        IMAGE_PARAMS_JSON, [])
        for empty in (None, ''):
            with self.subTest(empty=empty):
                self.assertEqual({'num_images': 2}, read(
                    {'steps': empty, 'guidance_scale': empty, 'width': empty,
                     'seed': empty, 'model': empty, 'num_images': 2}))
        self.assertEqual({'steps': '40', 'guidance_scale': 4}, read({'steps': '40', 'cfg': 4}))
        (line,), _ = parse_batch_lines('prompt;steps;cfg;seed\na;40;4;\n')
        self.assertEqual({'steps': '40', 'guidance_scale': '4'},
                         judged_line_settings(line, IMAGE_PARAMS_JSON, []))

    def test_the_estimate_counts_the_steps_of_the_model_when_they_are_left_to_it(self):
        from wama.imager.models import ImageGeneration
        from wama.imager.tasks import imager_eta_key_size
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='imager:eta-distilled', name='eta-distilled', source='imager',
                               model_type='diffusion', capabilities={'recommended_steps': 4})
        sizes = [imager_eta_key_size(ImageGeneration(model=model, steps=steps, num_images=2))[1]
                 for model, steps in (('imager:eta-distilled', None), ('imager:eta-distilled', 20), ('auto', None))]
        self.assertEqual([8, 40, 60], sizes)

    def test_an_empty_seed_stays_random_even_with_a_remembered_one(self):
        from wama.common.utils.user_settings import save_panel_settings
        from wama.imager import views
        from wama.imager.params import IMAGE_PARAMS
        save_panel_settings(self.user, 'imager', IMAGE_PARAMS, {'seed': '42'})
        self.assertEqual(42, views.new_generation_settings(self.user, 'txt2img', {})['seed'])
        self.assertIsNone(views.new_generation_settings(self.user, 'txt2img', {'seed': ''}).get('seed'))

    def test_a_video_is_born_with_the_video_schema(self):
        from wama.imager import views
        from wama.imager.params import VIDEO_PARAMS_JSON
        declared = {p['name']: p.get('default') for p in VIDEO_PARAMS_JSON}
        born = views.new_generation_settings(self.user, 'txt2vid', {})
        for name in ('video_duration', 'video_fps', 'video_resolution'):
            self.assertEqual(declared[name], born[name], name)


class OutputFollowsTheReferenceRatioTest(TestCase):
    """Guided by an image (img2img, style), the output keeps the INPUT's ratio and the card's size
    sets its longest side (2026-11-02). Cards #47 and #58: a 1024×768 photo came out stretched to
    896×512 and 512×512, and Compare set it against an image of another ratio (Fabien)."""

    def setUp(self):
        self.user = User.objects.create_user('imager_ratio', password='x')

    def _model(self, key, **caps):
        from wama.model_manager.models import AIModel
        return AIModel.objects.create(
            model_key=key, name=key, model_type='diffusion', source=key.split(':')[0],
            vram_gb=1.0, is_available=True, is_downloaded=True, is_proposed=False,
            capabilities={'task': 'image-to-image', **caps})

    def _reference(self, size):
        import tempfile
        from PIL import Image
        handle = tempfile.NamedTemporaryFile(suffix='.png', delete=False)
        handle.close()
        Image.new('RGB', size, 'gray').save(handle.name)
        self.addCleanup(__import__('os').remove, handle.name)
        return handle.name

    def test_the_common_rule_keeps_the_ratio_and_bounds_the_longest_side(self):
        from wama.common.backends.image_generation_base import size_following_reference
        self.assertEqual((896, 672), size_following_reference((1024, 768), (896, 512)))
        self.assertEqual((384, 512), size_following_reference((768, 1024), (512, 512)))
        self.assertEqual((1536, 1152), size_following_reference(
            (4000, 3000), (2048, 2048), max_side=1536), 'the declared maximum wins')
        self.assertEqual((256, 256), size_following_reference(
            (1024, 768), (896, 512), fixed_size=(256, 256)), 'a fixed size is kept')
        for size in size_following_reference((1000, 333), (1024, 1024)):
            self.assertEqual(0, size % 16, 'a multiple the engines accept')

    def test_the_minimum_bounds_the_shortest_side_as_the_canonical_vocabulary_says(self):
        """`min_resolution` is the SMALLEST side accepted (`CANONICAL_CAPABILITIES`), not the
        longest: the 2026-11-02 rule applied it to the longest one (found 2026-11-04)."""
        from wama.common.backends.image_generation_base import size_following_reference
        self.assertEqual((1024, 512), size_following_reference(
            (1600, 800), (640, 320), min_side=512, max_side=2048), 'short side raised to 512')
        self.assertEqual((1024, 384), size_following_reference(
            (1600, 600), (1024, 384), min_side=512, max_side=1024),
            'too elongated to hold both bounds: the maximum wins, the ratio is kept')

    def test_a_text_launch_is_bounded_without_losing_its_ratio(self):
        """FLUX and HunyuanImage bounded each side alone: 1920×1080 with a 1024 maximum came out
        1024×1024 (2026-11-04)."""
        from wama.common.backends.image_generation_base import bounded_size
        self.assertEqual((1024, 576), bounded_size((1920, 1080), min_side=512, max_side=1024))
        self.assertEqual((2048, 1152), bounded_size((2048, 1152), min_side=1024, max_side=2048))
        self.assertEqual((1824, 1024), bounded_size((1024, 576), min_side=1024, max_side=2048))

    def test_the_text_paths_of_the_diffusers_engine_use_the_common_bounds(self):
        """The two text→image branches that bounded side by side (FLUX, HunyuanImage) now call
        the common rule — a third per-side clamp would come back unseen without this guard."""
        import inspect
        from wama.common.backends import diffusers_backend
        source = inspect.getsource(diffusers_backend)
        self.assertEqual(2, source.count('bounded_size((width, height)'))
        self.assertNotIn('max(min_size, min(max_size', source)

    def test_an_image_to_video_input_is_cropped_never_stretched(self):
        """CogVideoX (720×480 native) and LTX stretched the input image to the video size;
        Fabien chose the image rule, a centred crop (2026-11-04). Wan already sizes the video
        on the input ratio."""
        import inspect
        from wama.common.backends import cogvideox_backend, ltx_video_backend
        for module in (cogvideox_backend, ltx_video_backend):
            source = inspect.getsource(module)
            self.assertIn('fit_reference(Image.open(', source, module.__name__)
            self.assertNotIn('image.resize((params.width, params.height))', source)
            self.assertNotIn('img.resize((width, height))', source)

    def test_fitting_the_reference_never_stretches_it(self):
        from PIL import Image
        from wama.common.backends.image_generation_base import fit_reference
        source = Image.new('RGB', (1024, 768))
        source.paste((255, 0, 0), (0, 0, 256, 768))           # a red band, the left quarter
        fitted = fit_reference(source, (512, 512))           # a square: cropped, not squeezed
        self.assertEqual((512, 512), fitted.size)
        red = sum(1 for x in range(512) if fitted.getpixel((x, 256))[0] > 128)
        # Cropped to the centre square (x 128→896), the band keeps 128 of 768 px → ~85 at 512 ;
        # squeezed, it would keep its quarter → 128.
        self.assertAlmostEqual(85, red, delta=3)

    def test_a_guided_launch_receives_the_input_ratio_and_a_text_launch_the_card_size(self):
        from unittest import mock
        from wama.imager import tasks
        self._model('imager:ratio-model', native_resolution='1024x1024', min_resolution=256,
                    max_resolution=1024)
        ref = self._reference((1024, 768))
        guided = ImageGeneration(user=self.user, prompt='p', generation_mode='img2img',
                                 width=896, height=512)
        text = ImageGeneration(user=self.user, prompt='p', generation_mode='txt2img',
                               width=896, height=512)
        with mock.patch.object(tasks, '_console'):
            self.assertEqual((896, 672), tasks._output_size(guided, 'imager:ratio-model', ref, 0))
            self.assertEqual((896, 512), tasks._output_size(text, 'imager:ratio-model', ref, 0))

    def test_the_settings_offer_the_input_size_first(self):
        from wama.imager.models import get_recommended_resolutions
        self._model('imager:ratio-model', native_resolution='1024x1024', min_resolution=256,
                    max_resolution=1024)
        first = get_recommended_resolutions('imager:ratio-model', (1600, 1200))[0]
        self.assertEqual(('1024x768', True), (first['key'], first['reference']))
        self.assertNotIn('reference', get_recommended_resolutions('imager:ratio-model')[0])


class ProvenanceIsReadAsItsCatalogueKeyTest(TestCase):
    """A card holding a model's PROVENANCE (`huggingface:black-forest-labs/FLUX.1-dev`) instead of
    its catalogue key (`imager:flux-1-dev`) — written by the assistant, generation #1163 — failed
    with « aucun backend résolu » (2026-11-02)."""

    def setUp(self):
        from wama.model_manager.models import AIModel
        self.user = User.objects.create_user('imager_provenance', password='x')
        AIModel.objects.create(model_key='imager:flux-like', name='flux-like',
                               model_type='diffusion', source='imager', is_proposed=False,
                               platform_ref='huggingface:org/FLUX-like')

    def test_a_provenance_is_stored_as_the_key_of_its_row(self):
        gen = ImageGeneration.objects.create(user=self.user, prompt='p',
                                             model='huggingface:org/FLUX-like')
        self.assertEqual('imager:flux-like', gen.model)

    def test_a_row_written_before_is_resolved_at_launch(self):
        from wama.common.utils.model_keys import resolve_catalog_key
        self.assertEqual('imager:flux-like',
                         resolve_catalog_key('huggingface:org/FLUX-like', 'imager'))
        self.assertEqual('huggingface:Org/Unknown',
                         resolve_catalog_key('huggingface:Org/Unknown', 'imager'),
                         'an unknown key is left as it is')
        self.assertEqual('auto', resolve_catalog_key('auto', 'imager'))


class TheModeIsDerivedFromWhatIsGivenTest(TestCase):
    """The `generation_mode` of a generation is DERIVED from what is given (the card's rule, held
    in the view alone since 2026-11-26 : `_derived_mode`) — every gesture, the
    tool derived from the card included, which posts only its domain's mode (`txt2vid`). A mode
    already refined (img2img, describe2img, file2img…) stays the posted one."""

    def _mode(self, posted, data, files=False):
        from django.test import RequestFactory
        from wama.imager.views import _derived_mode
        if files:
            data = {**data, 'work_image__designated': 'users/1/temp/a.png'}
        return _derived_mode(RequestFactory().post('/imager/create/', data), None, posted)

    def test_each_way_in(self):
        self.assertEqual('txt2img', self._mode('txt2img', {'prompt': 'a cat'}))
        self.assertEqual('img2img', self._mode('txt2img', {'prompt': 'a cat'}, files=True))
        self.assertEqual('describe2img', self._mode('txt2img', {}, files=True))
        self.assertEqual('img2img', self._mode('txt2img', {'source_url': 'https://x.org/a.png'}))
        self.assertEqual('txt2vid', self._mode('txt2vid', {'prompt': 'a cat'}))
        self.assertEqual('img2vid', self._mode('txt2vid', {'prompt': 'a cat'}, files=True))
        # Counter-check : a refined mode is the one posted.
        self.assertEqual('style2img', self._mode('style2img', {'prompt': 'a cat'}, files=True))

    def test_the_card_posts_its_domain_and_the_view_derives_the_birth_mode(self):
        """Since 2026-11-27 the card posts its DOMAIN, no mode (its copy of the rule, `deriveMode`,
        is retired) : the birth mode is read from the declaration (`app_modes.domain_birth_field`,
        `_domain_birth_mode`) — the video domain is `txt2vid`, the default domain and an unknown one
        `txt2img` ; the batch core reads the same."""
        from wama.imager.views import _domain_birth_mode
        self.assertEqual('txt2vid', _domain_birth_mode('imager', 'video'))
        self.assertEqual('txt2img', _domain_birth_mode('imager', 'image'))
        self.assertEqual('txt2img', _domain_birth_mode('imager', 'nowhere'))
        self.assertEqual('txt2img', _domain_birth_mode('imager', None))
        self.assertEqual('img2vid', self._mode(_domain_birth_mode('imager', 'video'), {'prompt': 'a cat'},
                                               files=True))
