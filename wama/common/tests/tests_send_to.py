"""ENVOYER VERS — la sortie d'une card en entrée d'une autre app (chaînage progressif).

Cadre (Fabien, 2026-09-08) : « la sortie qu'on envoie en entrée d'une autre app […] sans
forcément devoir passer par le studio ».

⚠⚠ CE QUE CES TESTS PROTÈGENT AVANT TOUT : la règle des TROIS conditions. Le menu « Envoyer
vers… » du gestionnaire de fichiers a offert pendant des semaines trois apps que le serveur
REFUSAIT, avec un critère de grille vert au-dessus (`WAMA_VERIFICATION §Geste 14`). Une
destination n'est donc offerte que si un importeur existe, que l'extension est DÉCLARÉE
acceptée, et que l'utilisateur a accès à l'app. *Ce qu'on n'offre pas ne peut pas décevoir.*
"""
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from wama.common.services.send_to import destinations, sorties_de

User = get_user_model()


def _utilisateur(nom, tous_les_roles=True):
    from wama.accounts.permissions import GROUP_PREFIX
    u = User.objects.create_user(nom, password='x')
    if tous_les_roles:
        for role in ('communication', 'recherche', 'ingenierie', 'administratif'):
            g, _ = Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')
            u.groups.add(g)
    return u


class SortiesDeclareesTest(TestCase):
    """`sorties_de` passe par l'ADAPTER de détail — le même accesseur que l'inspecteur."""

    def setUp(self):
        self.u = _utilisateur('envoi_sorties')

    def test_un_element_SANS_sortie_ne_rend_aucun_chemin(self):
        """Une card sans résultat n'a rien à envoyer — et l'entrée de menu ne doit pas paraître."""
        from wama.converter.models import ConversionJob
        job = ConversionJob.objects.create(user=self.u, input_filename='a.png')
        self.assertEqual([], sorties_de('converter', job))

    def test_une_surface_inconnue_rend_une_liste_vide_sans_lever(self):
        self.assertEqual([], sorties_de('pas_une_app', None))

    def test_la_sortie_est_rendue_en_chemin_RELATIF_a_media(self):
        """L'adapter rend des URL (`/media/…`) ; l'endpoint d'import attend un chemin relatif.

        C'est la seule conversion de ce module, et elle doit ÉCARTER ce qui ne relève pas de
        `MEDIA_URL` : un chemin fabriqué autrement ne serait pas importable.
        """
        from wama.common.utils.media_paths import app_media_dir
        from wama.converter.models import ConversionJob
        # ⚠ Le chemin vient de la BRIQUE, plus d'un littéral : ce test écrivait
        # `converter/{uid}/output/…` en dur, donc il serait resté VERT après la bascule au
        # domicile unique (2026-09-12) tout en n'attestant plus la forme réelle.
        attendu = f"{app_media_dir('converter', self.u.id, 'output')}/a.webp"
        job = ConversionJob.objects.create(user=self.u, input_filename='a.png')
        job.output_file.name = attendu
        job.save(update_fields=['output_file'])
        self.assertEqual([attendu], sorties_de('converter', job))

    def test_le_chemin_rendu_est_celui_qu_AUTORISE_la_garde_d_import(self):
        """Le contrat entre les deux endpoints : ce que l'un rend, l'autre doit l'accepter.

        `is_path_allowed` doit accepter la forme que le résolveur rend. Si l'une des deux
        change sans l'autre, l'envoi échoue avec un « Access denied » incompréhensible — c'est
        exactement le genre de couture qu'aucun des deux côtés ne teste tout seul.

        ⚠ Le cas s'est PRODUIT le 2026-09-12 : la bascule au domicile unique a déplacé la
        forme rendue vers `users/<uid>/<app>/…` pendant que la garde n'autorisait encore que
        `<app>/<uid>/…`. Ce test ne l'aurait PAS vu — il fabriquait son chemin à la main, donc
        il testait l'ancienne forme des deux côtés. Il part maintenant de la brique.
        """
        from wama.common.utils.media_paths import app_media_dir
        from wama.converter.models import ConversionJob
        from wama.filemanager.views import is_path_allowed
        job = ConversionJob.objects.create(user=self.u, input_filename='a.png')
        job.output_file.name = f"{app_media_dir('converter', self.u.id, 'output')}/a.webp"
        job.save(update_fields=['output_file'])
        for chemin in sorties_de('converter', job):
            self.assertTrue(is_path_allowed(chemin, self.u),
                            f"{chemin} : rendu par le résolveur, REFUSÉ par la garde d'import")


class DestinationsTest(TestCase):
    """Les TROIS conditions. Chacune a son test, parce que chacune a déjà manqué quelque part."""

    def setUp(self):
        self.u = _utilisateur('envoi_dest')

    def test_aucune_destination_sans_chemin(self):
        self.assertEqual([], destinations(self.u, []))
        self.assertEqual([], destinations(self.u, None))

    def test_une_extension_que_personne_ne_declare_ne_propose_RIEN(self):
        """Une liste vide est une RÉPONSE : l'UI doit la dire, pas ouvrir un menu creux."""
        self.assertEqual([], destinations(self.u, ['converter/1/output/x.zzz']))

    def test_une_image_propose_des_apps_qui_la_DECLARENT(self):
        from wama.common.app_registry import APP_CATALOG
        apps = {d['app'] for d in destinations(self.u, ['converter/1/output/x.png'])}
        self.assertTrue(apps, "aucune app pour un .png : le catalogue ou la dérivation a changé")
        for app in apps:
            exts = {e.lower() for e in (APP_CATALOG.get(app) or {}).get('input_extensions', ())}
            self.assertIn('.png', exts,
                          f"{app} est offerte alors qu'elle ne déclare pas .png")

    def test_une_app_est_offerte_seulement_si_elle_a_un_IMPORTEUR(self):
        """Une app sans importeur (un fichier seul n'y crée rien) n'est offerte que pour JOINDRE le
        fichier à sa card (`attaching_apps`, 2026-12-26) — jamais pour un import que le serveur refuse.
        Seule autre voie : une app sans page qui DÉCLARE recevoir par désignation (2026-11-17),
        livrée par la page, jamais importée."""
        from wama.common.services.send_to import designation_receivers
        from wama.filemanager.views import importer_for
        for d in destinations(self.u, ['converter/1/output/x.png']):
            if d.get('designate'):
                self.assertIn(d['app'], designation_receivers(self.u))
                continue
            if d.get('attach'):
                self.assertIsNone(importer_for(d['app']), f"{d['app']} : importer ET joindre")
                continue
            self.assertIsNotNone(importer_for(d['app']),
                                 f"{d['app']} offerte sans importeur")

    def test_une_app_INACCESSIBLE_n_est_pas_offerte(self):
        """Le menu ne va jamais un cran plus loin que le portier de la page."""
        from wama.accounts.permissions import accessible
        nu = _utilisateur('envoi_sans_role', tous_les_roles=False)
        for d in destinations(nu, ['converter/1/output/x.png']):
            self.assertTrue(accessible(nu, 'app', d['app']),
                            f"{d['app']} offerte à un compte qui n'y a pas accès")
        # …et il en voit MOINS qu'un compte doté de tous les rôles.
        self.assertLessEqual(len(destinations(nu, ['converter/1/output/x.png'])),
                             len(destinations(self.u, ['converter/1/output/x.png'])))

    def test_une_app_qui_ne_prend_QU_UNE_PARTIE_des_fichiers_n_est_pas_offerte(self):
        """Sinon l'envoi serait partiel EN SILENCE : l'utilisateur croirait avoir transmis tout
        son résultat. On exige donc l'inclusion de TOUTES les extensions envoyées."""
        from wama.common.app_registry import APP_CATALOG
        melange = ['converter/1/output/x.png', 'converter/1/output/y.wav']
        for d in destinations(self.u, melange):
            exts = {e.lower() for e in (APP_CATALOG.get(d['app']) or {}).get('input_extensions', ())}
            self.assertTrue({'.png', '.wav'} <= exts,
                            f"{d['app']} offerte pour png+wav sans déclarer les deux")

    def test_chaque_destination_porte_de_quoi_s_afficher(self):
        for d in destinations(self.u, ['converter/1/output/x.png']):
            self.assertTrue(d.get('libelle'), f"{d} sans libellé")
            self.assertTrue(d.get('icone'), f"{d} sans icône")


class EndpointEnvoyerVersTest(TestCase):

    def setUp(self):
        self.u = _utilisateur('envoi_endpoint')
        self.client.force_login(self.u)
        from wama.converter.models import ConversionJob
        from wama.common.utils.media_paths import app_media_dir
        self.job = ConversionJob.objects.create(user=self.u, input_filename='a.png')
        # Jumeau de la fixture du test `sorties_de` plus haut, porté le 12/09 avec la même
        # remarque — celle-ci avait été oubliée (relevé le 2026-09-22).
        self.output_name = f"{app_media_dir('converter', self.u.id, 'output')}/a.png"
        self.job.output_file.name = self.output_name
        self.job.save(update_fields=['output_file'])

    def _url(self, surface='converter', pk=None):
        return reverse('common:api_envoyer_vers', args=[surface, pk or self.job.id])

    def test_le_resolveur_rend_chemins_destinations_et_endpoint(self):
        rep = self.client.get(self._url())
        self.assertEqual(200, rep.status_code, rep.content[:200])
        d = rep.json()
        self.assertEqual([self.output_name], d['chemins'])
        self.assertTrue(d['destinations'])
        # L'endpoint est RENDU : le front n'écrit pas les routes d'une autre app.
        self.assertEqual(reverse('filemanager:api_import'), d['endpoint'])

    def test_un_pk_etranger_rend_404(self):
        from wama.converter.models import ConversionJob
        autre = _utilisateur('envoi_autrui')
        etranger = ConversionJob.objects.create(user=autre, input_filename='b.png')
        self.assertEqual(404, self.client.get(self._url(pk=etranger.id)).status_code)

    def test_surface_inconnue_rend_404(self):
        self.assertEqual(404, self.client.get(self._url(surface='pas_une_app')).status_code)

    def test_le_resolveur_ne_MUTE_rien(self):
        """C'est un GET, et il doit le rester : la lecture ne change pas la file."""
        avant = (self.job.visibility, self.job.output_file.name)
        self.client.get(self._url())
        self.job.refresh_from_db()
        self.assertEqual(avant, (self.job.visibility, self.job.output_file.name))


class CablageFrontTest(TestCase):
    """Le câblage — le comportement, lui, s'atteste au navigateur."""

    def test_la_brique_est_chargee_APRES_le_partage_et_AVANT_le_menu(self):
        """Elle réutilise le lecteur de coordonnées du partage, et le menu ne l'offre que si
        elle existe. Dans le mauvais ordre, l'entrée disparaîtrait sans erreur."""
        import re
        from django.conf import settings
        from pathlib import Path
        base = (Path(settings.BASE_DIR) / 'wama' / 'templates'
                / 'base.html').read_text(encoding='utf-8')

        def position(fichier):
            m = re.search(r'<script[^>]+' + re.escape(fichier), base)
            return m.start() if m else -1

        i_share, i_envoi, i_menu = (position('wama-share.js'), position('wama-send-to.js'),
                                    position('wama-card-menu.js'))
        for nom, i in (('wama-share.js', i_share), ('wama-send-to.js', i_envoi),
                       ('wama-card-menu.js', i_menu)):
            self.assertNotEqual(-1, i, f"{nom} n'est plus chargé par une balise script")
        self.assertLess(i_share, i_envoi)
        self.assertLess(i_envoi, i_menu)

    def test_l_url_de_l_endpoint_d_import_n_est_PAS_ecrite_dans_le_JS(self):
        """Elle est rendue par le résolveur. Une brique commune qui écrit la route d'une autre
        app casse au premier renommage — et personne ne saurait où regarder."""
        from django.conf import settings
        from pathlib import Path
        js = (Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / 'common' / 'js'
              / 'wama-send-to.js').read_text(encoding='utf-8')
        self.assertNotIn('/filemanager/', js)
        self.assertIn('d.endpoint', js)

    def test_staticfiles_sert_la_meme_brique(self):
        from django.conf import settings
        from pathlib import Path
        racine = Path(settings.BASE_DIR)
        for rel in ('common/js/wama-send-to.js', 'common/css/wama-card-menu.css'):
            source = racine / 'wama' / 'common' / 'static' / rel
            servi = racine / 'staticfiles' / rel
            with self.subTest(fichier=rel):
                self.assertTrue(servi.exists())
                self.assertEqual(source.read_text(encoding='utf-8'),
                                 servi.read_text(encoding='utf-8'))


class DestinationsPourUneSelectionTest(TestCase):
    """L'arbre de fichiers passe au MÊME résolveur (2026-09-14). Une SÉLECTION mêlée n'est pas une
    sortie de card : elle est rendue en PARTIEL ANNONCÉ — chaque app dit quels fichiers elle prend."""

    def setUp(self):
        self.u = _utilisateur('envoi_selection')

    def test_en_partiel_chaque_app_dit_QUELS_fichiers_elle_prend(self):
        from wama.common.app_registry import APP_CATALOG
        melange = ['converter/1/output/x.png', 'converter/1/output/y.wav']
        dests = destinations(self.u, melange, partiel=True)
        self.assertTrue(dests, "aucune app pour png+wav, même en partiel")
        for d in dests:
            exts = {e.lower() for e in (APP_CATALOG.get(d['app']) or {}).get('input_extensions', ())}
            self.assertTrue(d['acceptes'], d)
            for chemin in d['acceptes']:
                self.assertIn(chemin, melange)
                self.assertIn('.' + chemin.rsplit('.', 1)[-1], exts,
                              f"{d['app']} annonce {chemin} sans déclarer son extension")

    def test_le_partiel_offre_AU_MOINS_ce_que_le_tout_ou_rien_offre(self):
        melange = ['converter/1/output/x.png', 'converter/1/output/y.wav']
        tout = {d['app'] for d in destinations(self.u, melange)}
        partiel = {d['app'] for d in destinations(self.u, melange, partiel=True)}
        self.assertLessEqual(tout, partiel)

    def test_un_dossier_n_offre_que_des_apps_a_importeur_ET_accessibles(self):
        from wama.accounts.permissions import accessible
        from wama.common.services.send_to import destinations_dossier
        from wama.filemanager.views import importer_for
        nu = _utilisateur('envoi_dossier_sans_role', tous_les_roles=False)
        from wama.common.app_registry import APP_CATALOG
        for compte in (self.u, nu):
            for d in destinations_dossier(compte):
                self.assertIsNotNone(importer_for(d['app']))
                self.assertTrue(accessible(compte, 'app', d['app']), d)
                # Mesuré à la sonde : cam_analyzer / face_analyzer étaient offerts sans rien
                # déclarer — leur import d'un dossier n'aurait jamais rien retenu.
                self.assertTrue((APP_CATALOG.get(d['app']) or {}).get('input_extensions'),
                                f"{d['app']} offerte pour un dossier sans déclarer d'extension")


class EndpointEnvoyerVersCheminsTest(TestCase):
    """`common:api_envoyer_vers_chemins` — l'entrée de l'arbre de fichiers dans le résolveur."""

    def setUp(self):
        from wama.common.utils.media_paths import app_media_dir
        self.u = _utilisateur('envoi_chemins')
        self.client.force_login(self.u)
        self.dossier = app_media_dir('converter', self.u.id, 'output')
        self.url = reverse('common:api_envoyer_vers_chemins')

    def _post(self, corps):
        import json
        return self.client.post(self.url, data=json.dumps(corps), content_type='application/json')

    def test_des_chemins_rendent_destinations_et_endpoint(self):
        rep = self._post({'paths': [f'{self.dossier}/a.png']})
        self.assertEqual(200, rep.status_code, rep.content[:200])
        d = rep.json()
        self.assertTrue(d['destinations'])
        self.assertEqual(reverse('filemanager:api_import'), d['endpoint'])

    def test_un_dossier_rend_ses_destinations(self):
        rep = self._post({'folder': self.dossier})
        self.assertEqual(200, rep.status_code, rep.content[:200])
        self.assertEqual(self.dossier, rep.json()['folder'])
        self.assertTrue(rep.json()['destinations'])

    def test_un_chemin_que_l_IMPORT_refuserait_n_obtient_pas_de_menu(self):
        """La garde de chemin est CELLE de l'import (`is_path_allowed`), pas une copie."""
        from wama.common.utils.media_paths import app_media_dir
        autre = _utilisateur('envoi_chemins_autrui')
        etranger = f"{app_media_dir('converter', autre.id, 'output')}/b.png"
        self.assertEqual(403, self._post({'paths': [etranger]}).status_code)
        self.assertEqual(403, self._post({'folder': app_media_dir('converter', autre.id, 'output')}).status_code)

    def test_sans_chemin_400_et_en_GET_405(self):
        self.assertEqual(400, self._post({}).status_code)
        self.assertEqual(405, self.client.get(self.url).status_code)


class ArbreSansCalculClientTest(TestCase):
    """L'arbre ne DÉRIVE plus ses destinations chez le client : deux dérivations des mêmes
    conditions divergeaient (celle du client ne vérifiait pas l'accès). Garde sur le CODE, sans
    ses commentaires — un commentaire qui cite l'ancien mécanisme ne le rebranche pas."""

    def _code(self, *rel):
        import re
        from django.conf import settings
        from pathlib import Path
        texte = (Path(settings.BASE_DIR).joinpath(*rel)).read_text(encoding='utf-8')
        texte = re.sub(r'/\*.*?\*/', '', texte, flags=re.S)
        texte = re.sub(r'\{%\s*comment\s*%\}.*?\{%\s*endcomment\s*%\}', '', texte, flags=re.S)
        return re.sub(r'(^|[^:\'"\\])//[^\n]*', r'\1', texte)

    def test_filemanager_js_passe_par_le_resolveur_serveur(self):
        code = self._code('wama', 'filemanager', 'static', 'filemanager', 'js', 'filemanager.js')
        for ancien in ('WAMA_FILEMANAGER_IMPORTERS', 'input_extensions', 'buildSendToSubmenu'):
            self.assertNotIn(ancien, code, f"l'arbre recalcule ses destinations : `{ancien}`")
        self.assertIn('WamaSendTo.entreesPourChemins', code)
        self.assertIn('WamaSendTo.entreesPourDossier', code)

    def test_la_liste_client_n_est_plus_publiee(self):
        code = self._code('wama', 'filemanager', 'templates', 'filemanager', 'sidebar.html')
        self.assertNotIn('WAMA_FILEMANAGER_IMPORTERS', code)


class ElementPourCheminTest(TestCase):
    """`item_for_output_path` — l'INVERSE de `sorties_de`, pour l'arbre de fichiers (2026-09-18).

    Les gestes du menu « … » (partager, médiathèque, RAG) sont définis sur un ÉLÉMENT ; un
    fichier de l'arbre ne les obtient qu'en remontant à l'élément dont il est la SORTIE. Ce
    que ces tests tiennent : c'est l'ADAPTER qui confirme (une entrée d'élément n'est pas une
    sortie), le périmètre est celui de l'utilisateur, et l'encodage d'URL ne fait pas rater.
    """

    def setUp(self):
        self.u = _utilisateur('chemin_elem')
        self.autre = _utilisateur('chemin_autre')

    def _job(self, user, sortie='a.webp', entree=''):
        from wama.common.utils.media_paths import app_media_dir
        from wama.converter.models import ConversionJob
        job = ConversionJob.objects.create(user=user, input_filename='a.png')
        if sortie:
            job.output_file.name = f"{app_media_dir('converter', user.id, 'output')}/{sortie}"
        if entree:
            job.input_file.name = f"{app_media_dir('converter', user.id, 'input')}/{entree}"
        job.save()
        return job

    def test_la_sortie_declaree_remonte_a_son_element(self):
        from wama.common.services.send_to import item_for_output_path
        job = self._job(self.u)
        surface, element = item_for_output_path(self.u, job.output_file.name)
        self.assertEqual((surface, element), ('converter', job))

    def test_la_surface_rendue_est_celle_que_porte_une_card(self):
        """Partage, médiathèque et RAG lisent `data-preview-url` : la surface doit être connue
        du registre de PREVIEW avec le MÊME modèle, sinon les gestes tomberaient en 404."""
        from wama.common.services.send_to import item_for_output_path
        from wama.common.utils.preview_registry import PreviewRegistry
        job = self._job(self.u)
        surface, element = item_for_output_path(self.u, job.output_file.name)
        self.assertIs(PreviewRegistry.get_model(surface), type(element))

    def test_une_ENTREE_d_element_n_est_pas_une_sortie(self):
        """Le `FileField` d'entrée référence le chemin, mais l'adapter ne le DÉCLARE pas comme
        résultat : partager « ce fichier » ouvrirait le partage d'un élément dont il n'est pas
        le résultat. C'est la confirmation par `sorties_de` qui l'écarte."""
        from wama.common.services.send_to import item_for_output_path
        job = self._job(self.u, sortie='b.webp', entree='b.png')
        self.assertEqual((None, None), item_for_output_path(self.u, job.input_file.name))
        self.assertEqual(('converter', job), item_for_output_path(self.u, job.output_file.name))

    def test_l_element_d_un_autre_utilisateur_n_est_JAMAIS_rendu(self):
        from wama.common.services.send_to import item_for_output_path
        job = self._job(self.autre)
        self.assertEqual((None, None), item_for_output_path(self.u, job.output_file.name))
        self.assertEqual(('converter', job), item_for_output_path(self.autre, job.output_file.name))

    def test_un_nom_encode_dans_l_URL_se_resout_quand_meme(self):
        """L'adapter rend l'URL d'un `FieldFile` (percent-encodée) ; le chemin de l'arbre est
        brut. `sorties_de` décode donc, pour tous ses lecteurs."""
        from wama.common.services.send_to import item_for_output_path, sorties_de
        job = self._job(self.u, sortie='mon fichier é.webp')
        self.assertIn('%20', job.output_file.url, 'le cas ne teste rien si rien n’est encodé')
        self.assertEqual([job.output_file.name], sorties_de('converter', job))
        self.assertEqual(('converter', job), item_for_output_path(self.u, job.output_file.name))

    def test_les_sorties_en_JSON_de_l_imager_se_resolvent_aussi(self):
        """L'imager ne range pas ses images dans un `FileField` mais dans un JSON de chemins
        ABSOLUS (`generated_images`) : la sélection des candidats passe par le nom de fichier,
        et c'est `output_images` (l'accesseur) qui confirme via l'adapter."""
        from pathlib import Path
        from django.conf import settings
        from wama.common.services.send_to import item_for_output_path
        from wama.common.utils.media_paths import app_media_dir
        from wama.imager.models import ImageGeneration
        rel = f"{app_media_dir('imager', self.u.id, 'output')}/img_test_chemin.png"
        absolu = Path(settings.MEDIA_ROOT) / rel
        absolu.parent.mkdir(parents=True, exist_ok=True)
        absolu.write_bytes(b'\x89PNG')
        try:
            g = ImageGeneration.objects.create(user=self.u, prompt='x', generated_images=[str(absolu)])
            self.assertEqual(('imager', g), item_for_output_path(self.u, rel))
        finally:
            absolu.unlink(missing_ok=True)

    def test_un_chemin_inconnu_ou_un_anonyme_rendent_None_sans_lever(self):
        from django.contrib.auth.models import AnonymousUser
        from wama.common.services.send_to import item_for_output_path
        self.assertEqual((None, None), item_for_output_path(self.u, f'users/{self.u.id}/temp/x.png'))
        self.assertEqual((None, None), item_for_output_path(self.u, ''))
        self.assertEqual((None, None), item_for_output_path(AnonymousUser(), 'users/1/converter/output/a.webp'))


def _surfaces_with_batches():
    """`(surface, modèle d'élément)` de chaque surface à LOT — registre de preview, jumelles de
    bac à sable exclues (leurs tables ne sont pas celles de la base de test). Aucune app nommée :
    une app de plus est couverte sans toucher ce fichier."""
    from wama.common.app_registry import APP_CATALOG
    from wama.common.utils.batch_common import batch_model_for_app
    from wama.common.utils.preview_registry import PreviewRegistry
    found = []
    for surface in PreviewRegistry.list_registered():
        spec = APP_CATALOG.get(surface) or {}
        if spec.get('generated_from') or spec.get('sandbox'):
            continue
        model = PreviewRegistry.get_model(surface)
        if model is not None and batch_model_for_app(surface) is not None:
            found.append((surface, model))
    return found


class BatchSendToContractTest(TestCase):
    """« Envoyer le lot vers… » (2026-10-14) — contrat GÉNÉRIQUE, toutes les surfaces à lot.

    Un lot envoie exactement la somme de ses cards : les sorties de `sorties_de`, élément par
    élément, dans l'ordre des lignes ; les éléments sans sortie sont comptés, jamais envoyés.
    """

    def setUp(self):
        self.u = _utilisateur('batch_send_contract')
        self.client.force_login(self.u)

    def _url(self, surface, pk):
        return reverse('common:api_send_batch_to', args=[surface, pk])

    def test_every_batch_sends_the_outputs_of_its_cards_in_row_order(self):
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        surfaces = _surfaces_with_batches()
        self.assertGreaterEqual(len(surfaces), 10, [s for s, _ in surfaces])
        for surface, model in surfaces:
            with self.subTest(surface=surface):
                batch, elements = _lot_de(model, self.u, 2)
                response = self.client.get(self._url(surface, batch.pk))
                self.assertEqual(200, response.status_code, response.content[:200])
                data = response.json()
                expected = []
                for element in elements:
                    expected += [p for p in sorties_de(surface, element) if p not in expected]
                self.assertEqual(expected, data['chemins'])
                self.assertEqual(2, data['elements'])
                self.assertEqual(sum(not sorties_de(surface, e) for e in elements),
                                 data['without_output'])
                # L'envoi passe par l'import EXISTANT — rendu, jamais écrit dans le JS.
                self.assertEqual(reverse('filemanager:api_import'), data['endpoint'])

    def test_a_batch_of_another_user_is_never_resolved(self):
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        other = _utilisateur('batch_send_other')
        for surface, model in _surfaces_with_batches():
            with self.subTest(surface=surface):
                batch, _ = _lot_de(model, other, 1)
                self.assertEqual(404, self.client.get(self._url(surface, batch.pk)).status_code)

    def test_an_unknown_surface_answers_404(self):
        self.assertEqual(404, self.client.get(self._url('not_an_app', 1)).status_code)


class BatchSendToConverterTest(TestCase):
    """Le cas concret, sur des sorties réelles : ordre, élément sans résultat, partiel annoncé."""

    def setUp(self):
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.common.utils.media_paths import app_media_dir
        from wama.converter.models import ConversionJob
        self.u = _utilisateur('batch_send_converter')
        self.client.force_login(self.u)
        self.batch, jobs = _lot_de(ConversionJob, self.u, 3)
        folder = app_media_dir('converter', self.u.id, 'output')
        # Lignes 0 et 2 rendues, ligne 1 sans résultat ; un .wav pour mêler deux formats.
        for job, name in zip(jobs, ('b.png', '', 'a.wav')):
            job.output_file.name = f'{folder}/{name}' if name else ''
            job.save(update_fields=['output_file'])
        self.expected = [f'{folder}/b.png', f'{folder}/a.wav']

    def _get(self):
        response = self.client.get(reverse('common:api_send_batch_to',
                                           args=['converter', self.batch.pk]))
        self.assertEqual(200, response.status_code, response.content[:200])
        return response.json()

    def test_the_outputs_leave_in_row_order_and_the_missing_one_is_counted(self):
        data = self._get()
        self.assertEqual(self.expected, data['chemins'])
        self.assertEqual((3, 1), (data['elements'], data['without_output']))

    def test_each_destination_says_which_files_it_takes(self):
        from wama.common.app_registry import APP_CATALOG
        data = self._get()
        self.assertTrue(data['destinations'], 'aucune app pour png + wav, même en partiel')
        for destination in data['destinations']:
            accepted = {e.lower() for e in
                        (APP_CATALOG.get(destination['app']) or {}).get('input_extensions', ())}
            self.assertTrue(destination['acceptes'], destination)
            for path in destination['acceptes']:
                self.assertIn(path, self.expected)
                self.assertIn('.' + path.rsplit('.', 1)[-1], accepted, destination)

    def test_every_resolved_path_passes_the_import_guard(self):
        from wama.filemanager.views import is_path_allowed
        for path in self._get()['chemins']:
            self.assertTrue(is_path_allowed(path, self.u), path)

    def test_resolving_changes_nothing(self):
        before = list(self.batch.items.order_by('batch_row_index')
                      .values_list('pk', 'output_file'))
        self._get()
        self.assertEqual(before, list(self.batch.items.order_by('batch_row_index')
                                      .values_list('pk', 'output_file')))


class BatchSentArrivesAsABatchTest(TestCase):
    """Le geste ENTIER, par les deux endpoints réels : résoudre le lot, puis l'envoyer comme le
    fait la brique JS — les fichiers arrivent en UN lot chez la destination (regroupement « par
    arrivée » de l'import), dans l'ordre des lignes du lot source."""

    def setUp(self):
        import shutil
        import tempfile
        from pathlib import Path
        from django.test import override_settings
        media = tempfile.mkdtemp(prefix='wama_batch_send_')
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        setting = override_settings(MEDIA_ROOT=media)
        setting.enable()
        self.addCleanup(setting.disable)
        self.media = Path(media)
        self.u = User.objects.create_user('batch_send_e2e', password='x', is_staff=True,
                                          is_superuser=True)
        self.client.force_login(self.u)

    def test_a_converter_batch_sent_to_the_reader_arrives_as_one_batch(self):
        import io
        import json
        from PIL import Image
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.common.utils.media_paths import app_media_dir
        from wama.converter.models import ConversionJob
        from wama.reader.models import BatchReadingItem, ReadingItem
        batch, jobs = _lot_de(ConversionJob, self.u, 2)
        folder = app_media_dir('converter', self.u.id, 'output')
        for job, name in zip(jobs, ('first.png', 'second.png')):
            buffer = io.BytesIO()
            Image.new('RGB', (8, 8), (20, 120, 200)).save(buffer, format='PNG')
            (self.media / folder).mkdir(parents=True, exist_ok=True)
            (self.media / folder / name).write_bytes(buffer.getvalue())
            job.output_file.name = f'{folder}/{name}'
            job.save(update_fields=['output_file'])

        resolved = self.client.get(reverse('common:api_send_batch_to',
                                           args=['converter', batch.pk])).json()
        reader = next(d for d in resolved['destinations'] if d['app'] == 'reader')
        before = set(BatchReadingItem.objects.filter(user=self.u).values_list('pk', flat=True))
        sent = self.client.post(resolved['endpoint'],
                                json.dumps({'paths': reader['acceptes'], 'app': 'reader'}),
                                content_type='application/json')
        self.assertEqual(200, sent.status_code, sent.content[:300])
        self.assertEqual(2, sent.json()['count'], sent.json())

        new_batches = BatchReadingItem.objects.filter(user=self.u).exclude(pk__in=before)
        self.assertEqual(1, new_batches.count(), 'le lot envoyé est arrivé en plusieurs morceaux')
        names = [link.reading.original_filename
                 for link in new_batches.get().items.select_related('reading').order_by('row_index')]
        self.assertEqual(['first.png', 'second.png'], names)
        # La FILIATION (`ROUTE §10.7.17` marche ③) : chaque card reçue nomme CELLE dont elle a le résultat,
        # et celle-ci dit où il est parti — l'assistant le lit par la même vue.
        from wama import tool_api
        from wama.common.services.lineage import of_card
        for link, job in zip(new_batches.get().items.select_related('reading').order_by('row_index'), jobs):
            (origin,) = tool_api.get_item_detail(self.u, 'reader', link.reading.pk)['lineage']['origins']
            self.assertEqual(('input', 'converter', job.pk),
                             (origin['relation'], origin['surface'], origin['pk']))
            self.assertEqual([('reader', link.reading.pk)],
                             [(row.get('surface'), row.get('pk')) for row in of_card(job, self.u)['issued']],
                             of_card(job, self.u))
        self.assertEqual(2, ReadingItem.objects.filter(user=self.u).count())


class ReceivedCardSendToTest(TestCase):
    """« Envoyer vers » depuis une card REÇUE (2026-10-16). En mode lecture, le destinataire peut
    « voir, télécharger, ENVOYER VERS une autre app, dupliquer » (`WAMA_COLLABORATION §3bis`) :
    le menu offrait le geste, le résolveur ne servait que les cards du compte (404 → sous-menu
    « Indisponible ») et l'import refusait le chemin. Les deux portes suivent désormais la règle
    qui MONTRE la card (`listable_by`), et le fichier est COPIÉ chez le destinataire."""

    def setUp(self):
        import shutil
        import tempfile
        from pathlib import Path
        from django.test import override_settings
        media = tempfile.mkdtemp(prefix='wama_received_send_')
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        setting = override_settings(MEDIA_ROOT=media)
        setting.enable()
        self.addCleanup(setting.disable)
        self.media = Path(media)
        self.owner = _utilisateur('received_send_owner')
        self.bob = _utilisateur('received_send_bob')
        self.stranger = _utilisateur('received_send_stranger')

    def _job_with_output(self, name='shared.png'):
        import io
        from PIL import Image
        from wama.common.utils.media_paths import app_media_dir
        from wama.converter.models import ConversionJob
        folder = app_media_dir('converter', self.owner.id, 'output')
        (self.media / folder).mkdir(parents=True, exist_ok=True)
        buffer = io.BytesIO()
        Image.new('RGB', (8, 8), (90, 20, 200)).save(buffer, format='PNG')
        (self.media / folder / name).write_bytes(buffer.getvalue())
        job = ConversionJob.objects.create(user=self.owner, input_filename='a.png')
        job.output_file.name = f'{folder}/{name}'
        job.save(update_fields=['output_file'])
        return job

    def _share(self, target, nature='element'):
        from wama.common.services.sharing import share_with_person
        from wama.converter.models import ConversionJob
        share_with_person(self.owner, target, ConversionJob, self.bob, nature=nature)

    def test_a_received_card_resolves_its_output_and_its_destinations(self):
        job = self._job_with_output()
        self._share(job)
        self.client.force_login(self.bob)
        data = self.client.get(reverse('common:api_envoyer_vers', args=['converter', job.pk])).json()
        self.assertEqual([job.output_file.name], data['chemins'])
        self.assertTrue(data['destinations'])

    def test_the_output_is_readable_by_the_recipient_only(self):
        from wama.common.utils.media_paths import readable_by
        job = self._job_with_output()
        self._share(job)
        self.assertTrue(readable_by(job.output_file.name, self.bob))
        self.assertFalse(readable_by(job.output_file.name, self.stranger))

    def test_sending_it_gives_the_recipient_his_own_copy(self):
        import json
        from wama.reader.models import ReadingItem
        job = self._job_with_output()
        self._share(job)
        self.client.force_login(self.bob)
        sent = self.client.post(reverse('filemanager:api_import'),
                                json.dumps({'path': job.output_file.name, 'app': 'reader'}),
                                content_type='application/json')
        self.assertEqual(200, sent.status_code, sent.content[:300])
        self.assertTrue(sent.json().get('imported'), sent.json())
        item = ReadingItem.objects.get(pk=sent.json()['id'])
        self.assertEqual(self.bob, item.user)
        self.assertTrue(item.input_file.name.startswith(f'users/{self.bob.id}/'),
                        f"{item.input_file.name} : l'entrée du destinataire doit être SA copie")
        # Et sa FILIATION dit une card d'un autre compte, sans la nommer ; l'expéditeur la voit comptée.
        from wama.common.services.lineage import of_card
        self.assertEqual([{'relation': 'input',
                           'text': "Son entrée est le résultat d'une card d'un autre compte"}],
                         of_card(item, self.bob)['origins'])
        self.assertEqual(([], 1), (of_card(job, self.owner)['issued'], of_card(job, self.owner)['others']))

    def test_a_card_that_is_not_shared_stays_refused_at_both_doors(self):
        import json
        job = self._job_with_output()
        self.client.force_login(self.stranger)
        self.assertEqual(404, self.client.get(
            reverse('common:api_envoyer_vers', args=['converter', job.pk])).status_code)
        refused = self.client.post(reverse('filemanager:api_import'),
                                   json.dumps({'path': job.output_file.name, 'app': 'reader'}),
                                   content_type='application/json').json()
        self.assertFalse(refused.get('imported'))
        self.assertEqual('Access denied', refused.get('error'))

    def test_a_received_batch_sends_the_outputs_its_recipient_sees(self):
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.converter.models import ConversionJob
        batch, jobs = _lot_de(ConversionJob, self.owner, 2)
        for job, name in zip(jobs, ('one.png', 'two.png')):
            source = self._job_with_output(name)
            job.output_file.name = source.output_file.name
            job.save(update_fields=['output_file'])
        self._share(batch, nature='lot')
        self.client.force_login(self.bob)
        data = self.client.get(reverse('common:api_send_batch_to',
                                       args=['converter', batch.pk])).json()
        self.assertEqual(sorted(j.output_file.name for j in jobs), sorted(data['chemins']))
        self.client.force_login(self.stranger)
        self.assertEqual(404, self.client.get(reverse('common:api_send_batch_to',
                                                      args=['converter', batch.pk])).status_code)


class ApiElementPourCheminTest(TestCase):
    """L'endpoint du menu de l'arbre : même garde de chemin que l'import, coordonnées ou nulls."""

    def setUp(self):
        self.u = _utilisateur('chemin_api')
        self.client.force_login(self.u)
        self.url = reverse('common:api_item_for_path')

    def test_sans_chemin_400(self):
        self.assertEqual(self.client.get(self.url).status_code, 400)

    def test_un_chemin_hors_perimetre_est_REFUSE_par_la_garde_d_import(self):
        r = self.client.get(self.url, {'path': 'users/999999/converter/output/x.png'})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.client.get(self.url, {'path': '../settings.py'}).status_code, 403)

    def test_un_fichier_qui_n_est_la_sortie_de_rien_rend_des_nulls(self):
        r = self.client.get(self.url, {'path': f'users/{self.u.id}/temp/x.png'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.json()['surface'], r.json()['pk']), (None, None))

    def test_une_sortie_rend_les_coordonnees_de_sa_card(self):
        from wama.common.utils.media_paths import app_media_dir
        from wama.converter.models import ConversionJob
        job = ConversionJob.objects.create(user=self.u, input_filename='a.png')
        job.output_file.name = f"{app_media_dir('converter', self.u.id, 'output')}/a.webp"
        job.save(update_fields=['output_file'])
        r = self.client.get(self.url, {'path': job.output_file.name})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual((r.json()['surface'], r.json()['pk']), ('converter', job.pk))

    def test_anonyme_refuse(self):
        self.client.logout()
        self.assertIn(self.client.get(self.url, {'path': 'users/1/temp/x.png'}).status_code, (302, 403))


class LateBindingSendToTest(TestCase):
    """« Envoyer vers » depuis une card LATE-BINDING (2026-11-03, Fabien : « tant que le choix
    n'est pas fait, le fichier n'existe pas »). Le transcriber garde un texte ; le menu offre les
    formats de son ⬇, le format choisi est rendu par le même rendu, rangé dans ses sorties, puis
    reçu par l'import de toujours — ici l'Anonymizer, qui le POINTE."""

    def setUp(self):
        import shutil
        import tempfile
        from pathlib import Path
        from django.test import override_settings
        media = tempfile.mkdtemp(prefix='wama_late_send_')
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        setting = override_settings(MEDIA_ROOT=media)
        setting.enable()
        self.addCleanup(setting.disable)
        self.media = Path(media)
        self.u = User.objects.create_user('late_send', password='x', is_staff=True,
                                          is_superuser=True)
        self.client.force_login(self.u)

    def _transcript(self, text='Bonjour, ceci est une transcription.'):
        from wama.transcriber.models import Transcript
        return Transcript.objects.create(user=self.u, text=text, status='SUCCESS')

    def _render(self, url, formats):
        import json
        return self.client.post(url, json.dumps({'formats': formats}),
                                content_type='application/json')

    def test_the_resolver_offers_the_formats_and_their_destinations(self):
        t = self._transcript()
        resolved = self.client.get(reverse('common:api_envoyer_vers',
                                           args=['transcriber', t.pk])).json()
        self.assertEqual([], resolved['chemins'])
        offered = {f['format']: [d['app'] for d in f['destinations']] for f in resolved['formats']}
        self.assertIn('anonymizer', offered.get('pdf', []), offered)
        self.assertIn('txt', offered)

    def test_a_card_without_result_offers_no_format(self):
        from wama.transcriber.models import Transcript
        t = Transcript.objects.create(user=self.u, text='', status='PENDING')
        resolved = self.client.get(reverse('common:api_envoyer_vers',
                                           args=['transcriber', t.pk])).json()
        self.assertEqual([], resolved['formats'])

    def test_the_rendered_pdf_arrives_in_the_anonymizer_pointed(self):
        import json
        from wama.anonymizer.models import Media
        t = self._transcript()
        rendered = self._render(reverse('common:api_send_rendered', args=['transcriber', t.pk]),
                                ['pdf'])
        self.assertEqual(200, rendered.status_code, rendered.content[:300])
        [path] = rendered.json()['chemins']
        self.assertTrue(path.startswith(f'users/{self.u.id}/transcriber/output/'), path)
        self.assertTrue((self.media / path).read_bytes().startswith(b'%PDF'))
        sent = self.client.post(rendered.json()['endpoint'],
                                json.dumps({'paths': [path], 'app': 'anonymizer'}),
                                content_type='application/json')
        self.assertEqual(200, sent.status_code, sent.content[:300])
        self.assertEqual([path], list(Media.objects.filter(user=self.u)
                                      .values_list('file', flat=True)))
        # Aucune colonne du transcript ne porte ce fichier : il dit sa card par son lien, que lisent la
        # card qui le reçoit et la fenêtre « Informations » du fichier (la FILIATION, marche ③).
        from wama.common.services.lineage import of_card, of_file
        (origin,) = of_card(Media.objects.get(user=self.u), self.u)['origins']
        self.assertEqual(('transcriber', t.pk), (origin['surface'], origin['pk']))
        self.assertEqual([t.pk], [row.get('pk') for row in of_file(path, self.u)['origins']])

    def test_the_same_rendering_reuses_its_file_and_a_changed_one_never_overwrites_it(self):
        t = self._transcript()
        url = reverse('common:api_send_rendered', args=['transcriber', t.pk])
        first = self._render(url, ['txt']).json()['chemins']
        self.assertEqual(first, self._render(url, ['txt']).json()['chemins'])
        before = (self.media / first[0]).read_bytes()
        t.text = 'Texte corrigé depuis.'
        t.save(update_fields=['text'])
        second = self._render(url, ['txt']).json()['chemins']
        self.assertNotEqual(first, second)
        self.assertEqual(before, (self.media / first[0]).read_bytes())

    def test_several_formats_at_once_give_one_file_each(self):
        t = self._transcript()
        paths = self._render(reverse('common:api_send_rendered', args=['transcriber', t.pk]),
                             ['pdf', 'txt']).json()['chemins']
        self.assertEqual(['.pdf', '.txt'], [p[p.rindex('.'):] for p in paths])

    def test_a_format_the_card_cannot_render_is_rejected(self):
        t = self._transcript()
        response = self._render(reverse('common:api_send_rendered', args=['transcriber', t.pk]),
                                ['exe'])
        self.assertEqual(400, response.status_code)

    def test_a_late_binding_batch_renders_every_element_with_a_result(self):
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.transcriber.models import Transcript
        batch, items = _lot_de(Transcript, self.u, 3)
        for item, text in zip(items, ('Un.', 'Deux.', '')):
            item.text, item.status = text, ('SUCCESS' if text else 'PENDING')
            item.save(update_fields=['text', 'status'])
        resolved = self.client.get(reverse('common:api_send_batch_to',
                                           args=['transcriber', batch.pk])).json()
        self.assertTrue(resolved['formats'])
        self.assertEqual(1, resolved['without_output'])
        paths = self._render(reverse('common:api_send_batch_rendered',
                                     args=['transcriber', batch.pk]), ['txt']).json()['chemins']
        self.assertEqual(2, len(paths))


class DesignationReceiversTest(TestCase):
    """« Envoyer vers » une app SANS PAGE qui reçoit des fichiers DÉSIGNÉS (2026-11-17, Fabien :
    « l'assistant est devenu une app, et envoyer vers depuis le filemanager ne permet pas de
    l'atteindre »). La règle est DÉCLARÉE (`register_pageless_tool(receives_designations=True)`)
    et lue sans nommer d'app : déclaration, accès, et les chemins que LA règle de la désignation
    admet (`media_paths.check_designation`) — celle du tour qui les reçoit."""

    def setUp(self):
        from pathlib import Path

        from django.conf import settings
        self.u = _utilisateur('envoi_designation')
        self.media = Path(settings.MEDIA_ROOT)

    def _file(self, rel):
        """Un vrai fichier sous le `MEDIA_ROOT` de TEST, effacé par le chemin créé ici."""
        path = self.media / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'x')
        self.addCleanup(path.unlink, missing_ok=True)
        return rel

    @staticmethod
    def _declared():
        from wama.common.app_registry import pageless_tools
        return {t['app'] for t in pageless_tools() if t.get('receives_designations')}

    @staticmethod
    def _designated(dests):
        return {d['app']: d for d in dests if d.get('designate')}

    def test_a_declared_receiver_is_offered_for_any_file_the_account_may_designate(self):
        self.assertTrue(self._declared(), "aucune app sans page ne déclare recevoir par désignation")
        mine = self._file(f'users/{self.u.id}/temp/note.xyz')   # un format qu'aucune app ne déclare
        offered = self._designated(destinations(self.u, [mine]))
        self.assertEqual(self._declared(), set(offered))
        for dest in offered.values():
            self.assertEqual([mine], dest['acceptes'])
            self.assertTrue(dest['libelle'] and dest['icone'], dest)

    def test_what_the_account_may_not_designate_is_not_offered_and_a_mix_is_announced(self):
        mine = self._file(f'users/{self.u.id}/temp/a.png')
        other = self._file('users/999999/temp/b.png')
        self.assertFalse(self._designated(destinations(self.u, [other])))
        self.assertFalse(self._designated(destinations(self.u, [mine, other])))
        partial = self._designated(destinations(self.u, [mine, other], partiel=True))
        self.assertEqual(self._declared(), set(partial))
        self.assertTrue(all(d['acceptes'] == [mine] for d in partial.values()))

    def test_an_account_without_access_is_not_offered_the_receiver(self):
        from unittest import mock
        mine = self._file(f'users/{self.u.id}/temp/a.png')
        with mock.patch('wama.accounts.permissions.accessible', return_value=False):
            self.assertFalse(self._designated(destinations(self.u, [mine])))

    def test_a_folder_and_a_rendered_format_reach_the_receiver(self):
        from wama.common.services.send_to import destinations_dossier, format_destinations
        self._file(f'users/{self.u.id}/temp/sub/a.png')
        folder = f'users/{self.u.id}/temp/sub'
        self.assertEqual(self._declared(), set(self._designated(destinations_dossier(self.u, folder))))
        self.assertFalse(self._designated(destinations_dossier(self.u)))
        formats = format_destinations(self.u, [{'format': 'txt', 'label': 'TXT', 'icon': 'fa-file'}])
        self.assertEqual(self._declared(), set(self._designated(formats[0]['destinations'])))

    def test_the_tree_resolver_offers_the_receiver_for_a_folder(self):
        import json
        self.client.force_login(self.u)
        self._file(f'users/{self.u.id}/temp/sub/a.png')
        data = self.client.post(reverse('common:api_envoyer_vers_chemins'),
                                json.dumps({'folder': f'users/{self.u.id}/temp/sub'}),
                                content_type='application/json').json()
        self.assertEqual(self._declared(), set(self._designated(data['destinations'])))


_V8 = __import__('importlib').util.find_spec('py_mini_racer') is not None
_JS = Path(__file__).resolve().parents[1] / 'static' / 'common' / 'js'


class DesignationDeliveryUnderV8Test(SimpleTestCase):
    """`WamaSendTo` (la SOURCE) livre à une app qui reçoit par désignation l'événement du GLISSER
    (`filemanager:designate`) sur la cible qu'elle déclare, sans rien importer — et ne l'offre pas
    sur une page qui ne porte pas cette cible."""

    PAGE = """
    var window = this, __events = [], __posts = [], __toasts = [], __target = null, __resolved = null;
    function CustomEvent(t, o) { this.type = t; this.detail = (o || {}).detail; }
    var document = { cookie: '', addEventListener: function () {}, dispatchEvent: function () {},
      querySelector: function (sel) {
        return sel === '[data-fm-designate="receiver"]' ? __target : null; } };
    var WamaApp = { toast: function (m, t) { __toasts.push([t, m]); } };
    function fetch(url, init) {
      if (url !== '/common/api/envoyer-vers/chemins/') __posts.push(String(url));
      return Promise.resolve({ ok: true, json: function () { return Promise.resolve(__resolved); } });
    }
    var TARGET = { dispatchEvent: function (e) { __events.push({ type: e.type, detail: e.detail }); } };
    """
    RESOLVED = {'chemins': ['users/1/temp/a.png'], 'endpoint': '/import/',
                'destinations': [
                    {'app': 'reader', 'libelle': 'Reader', 'icone': 'fa-r'},
                    {'app': 'receiver', 'libelle': 'Receiver', 'icone': 'fa-x', 'designate': True,
                     'acceptes': ['users/1/temp/a.png']}]}

    def setUp(self):
        if not _V8:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(self.PAGE)
        self.v8.eval((_JS / 'wama-send-to.js').read_text(encoding='utf-8'))

    def _read(self, expression):
        import json
        return json.loads(self.v8.eval('JSON.stringify(' + expression + ')'))

    def _entries(self, target):
        import json
        self.v8.eval(f'__target = {target}; __resolved = {json.dumps(self.RESOLVED)};'
                     ' var __entries = null; WamaSendTo.entreesPourChemins(["users/1/temp/a.png"])'
                     '.then(function (l) { __entries = l; });')
        return self._read('__entries.map(function (e) { return e.libelle; })')

    def test_the_receiver_gets_the_drag_event_on_its_declared_target_and_nothing_is_imported(self):
        self.assertEqual(['Reader', 'Receiver'], self._entries('TARGET'))
        self.v8.eval('__entries[1].agir();')
        self.assertEqual([{'type': 'filemanager:designate',
                           'detail': {'files': [{'path': 'users/1/temp/a.png', 'name': 'a.png'}]}}],
                         self._read('__events'))
        self.assertEqual([], self._read('__posts'), "une désignation n'importe rien")

    def test_a_page_without_the_target_does_not_offer_the_receiver(self):
        self.assertEqual(['Reader'], self._entries('null'))


class AssistantSectionRevealsWhatItReceivesUnderV8Test(SimpleTestCase):
    """Ce qu'on confie au mini-chat du volet doit SE VOIR : la section de l'assistant écoute
    l'événement en CAPTURE (il ne remonte pas) et rouvre volet, section et accordéon — chacun
    mémorisé comme le geste de l'utilisateur qu'il remplace (`WamaAvatarPanel.reveal`)."""

    PAGE = """
    var window = this, __persisted = [], __panels = [];
    window.addEventListener = function () {}; window.requestIdleCallback = function () {};
    function el() { return { dataset: {}, style: {}, hidden: false, title: '', listeners: {},
      addEventListener: function (t, f, capture) { this.listeners[t + (capture ? ':capture' : '')] = f; },
      querySelector: function () { return { classList: { toggle: function () {} } }; } }; }
    var nodes = { 'assistant-avatar-section': el(), 'assistant-avatar': el(), 'avatar-status': el(),
                  'assistant-body': el(), 'avatar-collapse': el() };
    nodes['assistant-avatar-section'].dataset = { enabled: '0', collapsed: '1', voice: '1',
                                                  settingsUrl: '/settings/' };
    var document = { cookie: '', addEventListener: function () {},
      body: { classList: { contains: function () { return true; } } },
      getElementById: function (id) { return nodes[id] || null; } };
    function fetch(url, init) { __persisted.push(JSON.parse(init.body)); return Promise.resolve({}); }
    var WamaPanels = { isCollapsed: function () { return true; },
                       setCollapsed: function (side, collapsed) { __panels.push([side, collapsed]); } };
    """

    def setUp(self):
        if not _V8:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(self.PAGE)
        self.v8.eval((_JS / 'wama-avatar-panel.js').read_text(encoding='utf-8'))

    def _read(self, expression):
        import json
        return json.loads(self.v8.eval('JSON.stringify(' + expression + ')'))

    def test_a_designation_reveals_the_section_and_remembers_it(self):
        self.v8.eval("nodes['assistant-avatar-section'].listeners['filemanager:designate:capture']();")
        self.assertEqual([['right', False]], self._read('__panels'))
        self.assertEqual([{'avatar': True}, {'avatar_collapsed': False}], self._read('__persisted'))
        self.assertEqual('', self._read("nodes['assistant-avatar-section'].style.display"))
        self.assertFalse(self._read("nodes['assistant-body'].hidden"))


class AFileAloneIsJoinedToTheCardTest(TestCase):
    """An app that creates nothing from a file alone, but whose entry card TAKES it (`attaching_apps`,
    2026-12-26 — a 3D character waits for a sound before it is a video) : offered with the address of its
    page and the file to join. Read on the whole catalogue, no app named."""

    def setUp(self):
        self.u = _utilisateur('envoi_joindre')

    def _own(self, name):
        from django.conf import settings
        rel = f'users/{self.u.pk}/temp/{name}'
        path = Path(settings.MEDIA_ROOT) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'x')
        self.addCleanup(path.unlink, missing_ok=True)
        return rel

    def test_every_app_of_the_catalogue_is_imported_into_or_joined_never_both(self):
        """An announced extension has exactly ONE way when the card has a port for it, none without a port,
        and an extension nobody announces has none. The ports are given here : an app derives some of its
        own from the installed models, which the test base does not hold."""
        from unittest import mock

        from wama.accounts.permissions import accessible
        from wama.common.app_registry import APP_CATALOG, takes_no_input
        from wama.common.services.send_to import attaching_apps
        from wama.filemanager.views import importer_for

        def joined(name, ports):
            with mock.patch('wama.common.app_registry.file_ports_for', return_value=ports):
                return {app for app, _paths in attaching_apps(self.u, [name])}
        apps = {app: spec for app, spec in APP_CATALOG.items() if accessible(self.u, 'app', app)}
        names = {'x.' + ext.lstrip('.') for spec in apps.values() for ext in spec.get('input_extensions') or ()}
        offers = {name: joined(name, [{'id': 'work'}]) for name in names}
        self.assertTrue(any(offers.values()), 'an app takes a file it cannot create from')
        for app, spec in apps.items():
            announced = {'x.' + ext.lstrip('.') for ext in spec.get('input_extensions') or ()}
            with self.subTest(app=app):
                if announced:
                    self.assertEqual(set() if importer_for(app) else announced,
                                     {name for name, offered in offers.items() if app in offered})
                if takes_no_input(spec):
                    self.assertIsNone(importer_for(app), 'nothing is sent to an app without input')
                    self.assertFalse([name for name, offered in offers.items() if app in offered])
        self.assertEqual(set(), set().union(*(joined(name, []) for name in names)), 'no port, no offer')

    def test_the_destination_carries_the_page_and_the_type_of_each_file(self):
        from wama.common.services.send_to import attaching_apps
        rel = self._own('Zoé Martin.wav')
        self.assertTrue(attaching_apps(self.u, [rel]))
        for app, _paths in attaching_apps(self.u, [rel]):
            found = next(d for d in destinations(self.u, [rel]) if d['app'] == app)
            with self.subTest(app=app):
                self.assertEqual([{'path': rel, 'name': 'Zoé Martin.wav', 'type': found['attach']['files'][0]['type']}],
                                 found['attach']['files'])
                self.assertTrue(found['attach']['files'][0]['type'].startswith('audio/'))
                self.assertTrue(found['attach']['url'].startswith('/'))

    def test_the_menu_of_a_card_offers_them_whatever_the_name_of_its_result(self):
        """From the CARD (`api_send_to`), not from a path given by hand : a result named after a person
        (accent, space) was percent-encoded, hence offered to nobody (fresh review, 2026-12-26)."""
        from wama.common.services.send_to import attaching_apps
        from wama.converter.models import ConversionJob
        rel = self._own('Zoé Martin.wav')
        job = ConversionJob.objects.create(user=self.u, input_file=rel, output_file=rel, output_format='wav',
                                           status='DONE')
        self.client.force_login(self.u)
        answer = self.client.get(f'/common/api/envoyer-vers/converter/{job.pk}/').json()
        self.assertEqual([rel], answer['chemins'])
        self.assertEqual({app for app, _p in attaching_apps(self.u, [rel])},
                         {d['app'] for d in answer['destinations'] if d.get('attach')})

    def test_what_the_account_may_not_designate_is_not_offered_for_joining(self):
        from wama.common.services.send_to import attaching_apps
        self.assertTrue(attaching_apps(self.u, ['users/999999/temp/voice.wav']), 'the extension alone would do')
        self.assertFalse([d for d in destinations(self.u, ['users/999999/temp/voice.wav']) if d.get('attach')])


class JoiningUnderV8Test(SimpleTestCase):
    """The two ends of the gesture : `WamaSendTo` leaves the file to the page it opens, `WamaImport` of
    that page gives it to the import way whose port takes it, once."""

    PAGE = """
    var window = this, __store = {}, __gone = [], __toasts = [], __loaded = [];
    var location = { pathname: '/here/', href: 'http://w/here/', assign: function (u) { __gone.push(u); } };
    function URL(u) { this.pathname = u; }
    function setTimeout(f) { f(); }
    function addEventListener(t, f) { if (t === 'load') __loaded.push(f); }
    var sessionStorage = { getItem: function (k) { return __store[k] || null; },
      setItem: function (k, v) { __store[k] = v; }, removeItem: function (k) { delete __store[k]; } };
    function CustomEvent(t, o) { this.type = t; this.detail = (o || {}).detail; }
    var INPUTS = {};
    function input(id, accept) { return { id: id, dataset: {}, files: [], getAttribute: function () { return accept; },
      addEventListener: function () {}, dispatchEvent: function () {} }; }
    INPUTS.sound = input('sound', 'audio/*'); INPUTS.shape = input('shape', '.glb');
    var __joined = [];
    var document = { readyState: 'complete', cookie: '', addEventListener: function () {}, dispatchEvent: function () {},
      getElementById: function (id) { return INPUTS[id] || null; }, querySelector: function () { return null; } };
    var WamaApp = { toast: function (m) { __toasts.push(m); },
      designateInto: function (inp, list) { list.forEach(function (f) { __joined.push([inp.id, f.designation]); }); } };
    var __resolved = null;
    function fetch() { return Promise.resolve({ ok: true, json: function () { return Promise.resolve(__resolved); } }); }
    """
    FILES = [{'path': 'users/1/a.glb', 'name': 'a.glb', 'type': 'model/gltf-binary'}]

    def setUp(self):
        if not _V8:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(self.PAGE)
        for name in ('wama-import.js', 'wama-send-to.js'):
            self.v8.eval((_JS / name).read_text(encoding='utf-8'))
        self.v8.eval("WamaImport({ fileInputId: 'sound', attach: ['sound', 'shape'] });")

    def _read(self, expression):
        import json
        return json.loads(self.v8.eval('JSON.stringify(' + expression + ')'))

    def _send(self, url):
        import json
        resolved = {'chemins': ['users/1/a.glb'], 'endpoint': '/import/', 'destinations': [
            {'app': 'x', 'libelle': 'X', 'acceptes': ['users/1/a.glb'],
             'attach': {'url': url, 'files': self.FILES}}]}
        self.v8.eval(f'__resolved = {json.dumps(resolved)}; WamaSendTo.entreesPourChemins(["users/1/a.glb"])'
                     '.then(function (l) { l[0].agir(); });')

    def test_the_page_of_the_app_opens_with_the_file_joined_to_the_port_that_takes_it(self):
        self._send('/there/')
        self.assertEqual(['/there/'], self._read('__gone'))
        self.assertEqual([], self._read('__joined'))
        self.v8.eval("location.pathname = '/there/'; __loaded.forEach(function (f) { f(); });")
        self.assertEqual([['shape', 'users/1/a.glb']], self._read('__joined'))
        self.v8.eval('__loaded.forEach(function (f) { f(); });')
        self.assertEqual(1, len(self._read('__joined')), 'read once : a reload does not join it again')

    def test_a_page_that_never_opened_leaves_nothing_to_a_later_visit(self):
        self._send('/there/')
        self.v8.eval("location.pathname = '/there/'; var __now = Date.now(); Date.now = function () { return __now + 3600000; };"
                     "__loaded.forEach(function (f) { f(); });")
        self.assertEqual([], self._read('__joined'))

    def test_on_the_page_itself_it_is_joined_at_once(self):
        self._send('/here/')
        self.assertEqual([], self._read('__gone'))
        self.assertEqual([['shape', 'users/1/a.glb']], self._read('__joined'))

    def test_a_file_no_port_takes_is_said(self):
        self.v8.eval("WamaImport.arrive([{path: 'users/1/b.csv', name: 'b.csv'}]);")
        self.assertEqual([], self._read('__joined'))
        self.assertIn('b.csv', ' '.join(self._read('__toasts')))
