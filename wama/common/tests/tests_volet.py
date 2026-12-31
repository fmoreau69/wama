"""Tests du VOLET DROIT DÉCLARATIF (`common/utils/volet.py`, `base.html`, `WAMA_VOLETS.md`).

Ce qui est vérifié est ce qui a été EXIGÉ du chantier, dans cet ordre :

1. **Défaut inchangé ⇒ zéro régression.** Une page qui ne déclare rien garde ses trois
   sections. C'est la contrainte n°1 : les 10 apps ne doivent rien écrire. Deux angles, parce
   qu'ils peuvent casser séparément — le dict par défaut (context processor) et le rendu réel
   des pages d'app.
2. **Une déclaration RETIRE**, et un retrait total enlève l'`<aside>` ET pose la classe qui
   rend sa largeur au corps. Sans le second, on aurait déplacé le décor au lieu de l'ôter.
3. **`tete` garde le volet ouvert** pour une page qui n'a que le bloc libre (accueil/avatar).

⚠ Le piège que ces tests gardent : un dict PARTIEL. `{% if volet.medias %}` sur une clé absente
vaut faux en Django — une déclaration partielle masquerait donc les sections non citées, soit
l'inverse exact du défaut voulu. `volet()` rend toujours un dict complet ; `test_dict_complet`
est là pour qu'on ne « simplifie » pas ça un jour.
"""
from django.contrib.auth import get_user_model
from django.template.loader import render_to_string
from django.test import RequestFactory, TestCase

from wama.common.context_processors import volet_defaut
from wama.common.utils.volet import SECTIONS, VOLET_AUCUN, VOLET_DEFAUT, volet

#: The page key of the journal (`volet.page_key_of`) : a page that is no application, with a side panel.
SIDE_PAGE = 'common-calendar'

MARQUEURS = {
    'medias': 'id="media-section"',
    'parametres': 'id="settings-section"',
    'actions': 'id="actions-section"',
}
#: Contenu que `base.html` rend quand la page NE SURCHARGE PAS le bloc de la section.
#: Une section rendue qui porte encore ce contenu EST le « cadre vide » que le chantier du
#: 2026-08-22 a supprimé — c'est ce couple (section rendue + contenu par défaut) qui se
#: mesure, jamais la présence de la section seule : une page peut légitimement rouvrir une
#: section POUR LA REMPLIR (cf. `PagesDeclarantesTest`).
#: ⚠ Médias (« Aperçu » depuis le 2026-10-28) se reconnaît à son INVITE par défaut, plus à son
#: conteneur d'aperçu (2026-10-18) : ce conteneur est aussi l'hôte de l'inspecteur, qui y montre la
#: card cliquée (journal, calendrier) — masqué tant que rien n'est sélectionné.
#: Une page qui l'héberge dit SA propre invite (`right_panel_media_hint`) ; l'invite de `base.html`
#: (« Sélectionnez un fichier ») n'a de sens que là où un fichier se sélectionne.
DEFAUTS = {
    'medias': "Sélectionnez un fichier<br>pour l'aperçu",
    'parametres': 'Aucun paramètre disponible',
    'actions': '<!-- Actions will be added by apps -->',
}
ASIDE = 'id="wama-right-panel"'
SANS_VOLET = 'class="wama-sans-volet"'


def _rendu(volet_declare=None):
    """Rend `base.html` comme le ferait une vue — processors compris —, pour un compte : un visiteur n'a ni
    gestionnaire de fichiers ni état du serveur (2026-12-27)."""
    requete = RequestFactory().get('/')
    requete.user = get_user_model().objects.get_or_create(username='volet_reader')[0]
    contexte = {} if volet_declare is None else {'volet': volet_declare}
    return render_to_string('base.html', contexte, request=requete)


class ContratTest(TestCase):
    """La déclaration elle-même, avant tout rendu."""

    def test_dict_complet(self):
        # Toute déclaration porte TOUTES les clés, même celles qu'on n'a pas citées.
        d = volet(medias=False)
        for cle in SECTIONS:
            self.assertIn(cle, d, f"clé '{cle}' absente : un dict partiel masquerait "
                                  "les sections non citées (défaut Django : absent == faux)")
        self.assertFalse(d['medias'])
        self.assertTrue(d['parametres'], "un retrait doit être CIBLÉ, pas contagieux")
        self.assertTrue(d['actions'])

    def test_actif_est_derive(self):
        self.assertTrue(volet()['actif'])
        self.assertTrue(volet(tete=True, medias=False, parametres=False, actions=False)['actif'],
                        "le bloc de tête seul doit garder le volet ouvert (accueil/avatar)")
        self.assertFalse(VOLET_AUCUN['actif'])

    def test_defaut_du_processor_est_le_defaut_historique(self):
        self.assertEqual(volet_defaut(None)['volet'], VOLET_DEFAUT)
        self.assertTrue(all(VOLET_DEFAUT[c] for c in ('medias', 'parametres', 'actions')))
        self.assertFalse(VOLET_DEFAUT['tete'], "le bloc de tête n'a jamais été un défaut")


class DefautTest(TestCase):
    """Contrainte n°1 : sans déclaration, RIEN ne change."""

    def test_aucune_declaration_rend_les_trois_sections(self):
        html = _rendu()
        self.assertIn(ASIDE, html)
        for cle, marqueur in MARQUEURS.items():
            self.assertIn(marqueur, html, f"section '{cle}' perdue alors qu'aucune page ne "
                                          "l'a retirée — le défaut a changé")
        self.assertNotIn(SANS_VOLET, html)

    def test_hote_de_l_inspecteur_present_avec_les_medias(self):
        # #info-section n'a pas de déclaration propre : il suit Médias (cf. base.html).
        html = _rendu()
        self.assertIn('id="info-section"', html)
        self.assertIn('id="inspectorInfo"', html)


class DeclarationTest(TestCase):
    """Une déclaration retire — et un retrait total rend sa largeur au corps."""

    def test_retrait_cible(self):
        html = _rendu(volet(medias=False))
        self.assertNotIn(MARQUEURS['medias'], html)
        self.assertIn(MARQUEURS['parametres'], html)
        self.assertIn(MARQUEURS['actions'], html)
        self.assertIn(ASIDE, html, "il reste des sections : le volet doit rester rendu")

    def test_retrait_total(self):
        html = _rendu(VOLET_AUCUN)
        for marqueur in MARQUEURS.values():
            self.assertNotIn(marqueur, html)
        self.assertNotIn(ASIDE, html, "aucune section : l'aside lui-même doit disparaître")
        self.assertIn(SANS_VOLET, html,
                      "sans cette classe, le CSS laisse 360 px de bande morte à droite "
                      "(body > .container-fluid porte margin-right: !important)")

    def test_tete_seule(self):
        html = _rendu(volet(tete=True, medias=False, parametres=False, actions=False))
        self.assertIn(ASIDE, html)
        self.assertNotIn(SANS_VOLET, html)
        for marqueur in MARQUEURS.values():
            self.assertNotIn(marqueur, html)


class PageFrameTest(TestCase):
    """2026-12-24 (`WAMA_VOLETS §3-ter`, step 5): the page declares its whole FRAME — the header, the left
    panel and the footer beside the right one. A hidden part is not rendered, and gives its place back."""

    PARTS = {'header': 'class="top_nav"', 'left': 'id="filemanager-sidebar"', 'footer': 'id="systemStats"'}

    def test_a_hidden_part_is_not_rendered_and_the_others_stay(self):
        from wama.common.utils.volet import FRAME
        self.assertEqual(set(FRAME), set(self.PARTS))
        whole = _rendu()
        self.assertNotIn('data-hides="', whole, 'a page that says nothing keeps the whole frame')
        for hidden in [(part,) for part in FRAME] + [FRAME]:
            html = _rendu(volet(**{part: False for part in hidden}))
            self.assertIn(f'data-hides="{" ".join(hidden)}"', html)
            for part, mark in self.PARTS.items():
                self.assertIn(mark, whole)
                self.assertEqual(part not in hidden, mark in html, f'{part}, {hidden} hidden')

    def test_the_stylesheet_gives_back_the_place_of_every_part(self):
        from django.contrib.staticfiles import finders
        from pathlib import Path

        from wama.common.utils.volet import FRAME
        css = Path(finders.find('common/css/wama-panel-toggle.css')).read_text(encoding='utf-8')
        for part in FRAME:
            self.assertRegex(css, rf'body\[data-hides~="{part}"\](?:,[^{{}}]*)? \{{ --[\w-]+: 0px; \}}')

    def test_a_context_that_says_nothing_shows_the_whole_frame(self):
        """The template read by a process whose Python is older (no `hides` key) loses nothing."""
        older = {k: v for k, v in volet().items() if k != 'hides'}
        html = _rendu(older)
        for part, mark in self.PARTS.items():
            self.assertIn(mark, html, part)

    def test_an_integrated_scene_has_no_frame_and_nothing_to_arrange(self):
        from unittest import mock

        from wama.common import scene_views
        for query, hides in (({}, {'footer'}), ({'embed': '1'}, {'header', 'left', 'footer'})):
            request = RequestFactory().get('/', query)
            with mock.patch.object(scene_views, 'page_context', return_value={}), \
                    mock.patch.object(scene_views, 'render', side_effect=lambda r, t, c: c):
                said = scene_views.render_scene(request, None)['volet']
            self.assertEqual(hides, set(said['hides']))
            self.assertEqual(not query, said['arrangeable'])
            self.assertFalse(said['actif'])


class PagesDeclarantesTest(TestCase):
    """Les pages transversales déclarent — et leur déclaration PREND EFFET sur la page rendue.

    Sans ce test, le mécanisme pourrait être juste et les 17 déclarations inertes (oubli d'un
    `context[...]`, vue qui reconstruit son contexte, gabarit qui n'étend pas `base.html`).
    On mesure donc la PAGE, pas la vue.

    ⚠⚠ CE QUE CE TEST MESURE A CHANGÉ LE 2026-09-09, ET POURQUOI. Il exigeait « aucune de ces
    pages ne rend AUCUN cadre » — l'état exact du 2026-08-22, où les 17 pages déclaraient
    `VOLET_AUCUN`. Le 2026-09-09, sur demande de Fabien, **cinq pages de liste ont RÉCUPÉRÉ un
    volet** pour héberger l'inspecteur de détail (`licenses`, `registres`, `skills`, `backends`,
    `rag` — `tests_inspecteur_registre.py`) : elles déclarent `volet(medias=False,
    actions=False)` et REMPLISSENT la section Paramètres (titre « Détail de l'élément »,
    `_inspector_registre.html`). Le test est donc devenu rouge en décrivant une intention
    volontairement abandonnée — et il l'était contre `registres` la première de sa liste, ce qui
    MASQUAIT les deux autres pages concernées (`licences`, `rag`).

    *Un test qui fige un ÉTAT se périme dès que l'état bouge pour de bonnes raisons ; deux tests
    du même dépôt se contredisaient alors, sans que l'un ni l'autre ait tort.* Il mesure
    désormais l'INVARIANT que le chantier visait vraiment — son titre le disait déjà :
    « 17 pages cessent d'hériter de 54 cadres VIDES ». Une section rendue est licite ; une
    section rendue avec le contenu par défaut de `base.html` ne l'est pas. L'invariant survit
    à ce qu'une page ouvre ou ferme une section, et il couvre les pages qu'aucune liste ne cite.
    """

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model
        # Superutilisateur : plusieurs de ces pages sont réservées à l'administration
        # (matrice d'accès, gestion des utilisateurs). Créé dans la base de TEST, jamais
        # dans la vraie — `TestCase` la détruit à la fin.
        cls.compte = get_user_model().objects.create_superuser(
            username='volet_test', email='volet@test.local', password='x')

    def setUp(self):
        self.client.force_login(self.compte)

    #: (libellé, nom d'URL) — les URLs sont RÉSOLUES, jamais écrites en dur.
    PAGES = [
        ('registres', 'common:registries'),
        ('licences', 'common:licenses_catalog'),
        ('mon RAG', 'common:rag'),
        ('médiathèque', 'media_library:index'),
        ('catalogue de fonctions', 'model_manager:functions_catalog'),
        ('catalogue de librairies', 'model_manager:libraries_catalog'),
        ('profil', 'accounts:profile'),
        # 2026-10-28 : déclarait « aucun volet » depuis le 20/10 dans une méthode que la suivante
        # remplaçait — trois cadres vides, que cette liste ne mesurait pas.
        ('modifier mon compte', 'accounts:user-edit'),
        ('gestion des utilisateurs', 'accounts:user-management'),
        ("matrice d'accès", 'accounts:app-access-matrix'),
        ('connexion', 'accounts:login'),
        # Namespaces IMBRIQUÉS : les apps du Lab sont incluses sous `wama_lab`
        # (wama/urls.py:48 → wama_lab/urls.py). `face_analyzer:index` ne résout pas.
        ('face_analyzer', 'wama_lab:face_analyzer:index'),
        # 2026-10-18 : la card de l'élément cliqué au volet, sans cadre « Aucun paramètre ».
        ('journal', 'common:journal'),
        ('calendrier', 'common:calendar'),
        # 2026-10-20 : le Studio déclare ce qu'il remplit (l'inspecteur du nœud, ses actions).
        ('studio', 'studio:index'),
    ]

    def _pages_rendues(self):
        """(libellé, html) de chaque page atteignable — et l'inventaire de ce qui a échappé.

        Rendu UNE fois pour les deux tests qui suivent : chacun mesure une propriété
        différente du MÊME rendu, et les faire diverger sur deux parcours serait le meilleur
        moyen qu'ils finissent par ne plus parler des mêmes pages.
        """
        from django.urls import NoReverseMatch, reverse

        rendues, introuvables, detournees = [], [], []
        self.heads = set()          # the pages that declare a head block (`volet(tete=True)`)
        for libelle, nom_url in self.PAGES:
            try:
                chemin = reverse(nom_url)
            except NoReverseMatch:
                introuvables.append(f"{libelle} ({nom_url})")
                continue
            reponse = self.client.get(chemin)
            if reponse.status_code != 200:
                detournees.append(f"{libelle} (HTTP {reponse.status_code})")
                continue
            rendues.append((libelle, reponse.content.decode('utf-8', 'replace')))
            if reponse.context['volet']['tete']:
                self.heads.add(libelle)
        self.assertFalse(introuvables, f"URL(s) irrésolvable(s) : {introuvables}")
        # 10 et non 11 : la page de CONNEXION redirige (302) parce que ce test est authentifié —
        # il le faut pour les pages d'administration. Elle est mesurée en VISITEUR plus bas,
        # donc la couverture est complète malgré ce seuil.
        self.assertGreaterEqual(
            len(rendues), 10,
            f"trop peu de pages mesurées ({[l for l, _ in rendues]}) — "
            f"détournées : {detournees}")
        return rendues

    def test_les_pages_declarantes_ne_rendent_aucun_cadre_VIDE(self):
        """L'invariant du chantier : une section rendue est REMPLIE, sinon elle ne l'est pas.

        C'est ce que « 54 cadres vides » désignait. Une page peut rouvrir une section (les 5
        pages de l'inspecteur de registre l'ont fait le 09/09) — à condition de la remplir.
        """
        fautes = []
        for libelle, html in self._pages_rendues():
            for cle, marqueur in MARQUEURS.items():
                if marqueur in html and DEFAUTS[cle] in html:
                    fautes.append(f"{libelle} : section '{cle}' rendue avec le contenu par "
                                  f"défaut de base.html — cadre VIDE hérité")
        self.assertEqual([], fautes, "\n".join(fautes))

    def test_une_page_sans_section_perd_son_aside_et_rend_sa_largeur(self):
        """La cohérence structurelle, pour les pages qui ne gardent AUCUNE section.

        Les deux vont ensemble : sans `wama-sans-volet`, retirer l'aside laisserait 360 px de
        bande morte (le CSS réserve la place sur `body > .container-fluid`, en `!important`).

        Une page qui déclare son bloc de TÊTE garde son volet, à condition de le remplir (la gestion
        des comptes y met la fiche du compte choisi depuis le 2026-11-26).
        """
        vides, heads_only = [], []
        for libelle, html in self._pages_rendues():
            if any(m in html for m in MARQUEURS.values()):
                self.assertNotIn(SANS_VOLET, html,
                                 f"{libelle} : classe « sans volet » posée alors qu'une section "
                                 "est rendue — le panneau serait masqué avec son contenu")
                continue
            if libelle in self.heads:
                heads_only.append(libelle)
                self.assertIn(ASIDE, html, f"{libelle} : le bloc de tête déclaré n'a pas de volet")
                self.assertNotIn(SANS_VOLET, html, f"{libelle} : le bloc de tête est masqué")
                # Its head block, or the tools of the page (2026-12-31, `volet.PANEL_TOOLS`) : the Profile, a document read.
                self.assertRegex(html, r'<div id="right-panel-top">\s*<(?!/div)|<div class="right-panel-section" data-wama-brick=',
                                 f"{libelle} : bloc de tête déclaré et laissé vide")
                continue
            vides.append(libelle)
            self.assertNotIn(ASIDE, html, f"{libelle} : l'aside subsiste alors qu'il est vide")
            self.assertIn(SANS_VOLET, html,
                          f"{libelle} : classe absente → 360 px de bande morte à droite")
        # The accounts page was the fifth empty one ; it carries its head block since 2026-11-26. The media library
        # shows the record of the chosen tile since 2026-12-30, like every list page.
        self.assertGreaterEqual(len(vides + heads_only), 4,
                                f"trop peu de pages au volet entièrement vide ({vides}, {heads_only}) — "
                                "le retrait du 2026-08-22 a-t-il été défait ?")
        self.assertTrue(heads_only, 'no page keeps its head block alone : that branch measures nothing')

    def test_la_page_de_connexion_en_visiteur(self):
        """Mesurée déconnectée : c'est le seul état où elle s'affiche."""
        from django.urls import reverse

        self.client.logout()
        reponse = self.client.get(reverse('accounts:login'))
        self.assertEqual(reponse.status_code, 200)
        html = reponse.content.decode('utf-8', 'replace')
        for cle, marqueur in MARQUEURS.items():
            self.assertNotIn(marqueur, html, f"connexion : cadre '{cle}' toujours rendu")
        self.assertIn(SANS_VOLET, html)

    def test_home_keeps_its_panel_for_the_avatar_and_the_assistant_settings(self):
        from django.urls import reverse

        html = self.client.get(reverse('home')).content.decode('utf-8', 'replace')
        self.assertIn(ASIDE, html, "l'accueil garde son volet : l'avatar y vit (right_panel_top)")
        self.assertNotIn(SANS_VOLET, html)
        # 2026-10-18 (décision de Fabien) : la section « Paramètres » porte les RÉGLAGES de
        # l'assistant, comme le volet d'une app — ils encombraient la carte du chat. Les autres
        # cadres restent retirés.
        self.assertIn(MARQUEURS['parametres'], html)
        self.assertIn('id="ai-settings"', html)
        for cle in ('medias', 'actions'):
            self.assertNotIn(MARQUEURS[cle], html,
                             f"accueil : cadre '{cle}' sous l'avatar — c'est ce que la "
                             "déclaration `tete=True` doit retirer (WAMA_VOLETS §5)")

    def test_the_preview_section_shows_only_what_is_selected(self):
        """2026-10-28, Fabien : « la section Médias n'a plus de sens, c'est la preview qui a pris
        sa place […] une section qui ne charge rien ». It is the PREVIEW (its title says so), and
        no page keeps it shown while nothing is selected: the journal and the calendar did
        (`keepMediaSection: true`), a 258 px frame holding an invitation. Only a page that lodges
        PERMANENT content there declares it (the model manager did until 2026-12-31 : its system resources are a brick
        of its own, `volet.PANEL_TOOLS`)."""
        import re
        from pathlib import Path

        from django.conf import settings
        base = Path(settings.BASE_DIR)
        kept = []
        for root in ('wama', 'wama_lab'):
            for path in (base / root).rglob('*'):
                if path.suffix not in ('.js', '.html') or 'staticfiles' in path.parts:
                    continue
                text = path.read_text(encoding='utf-8', errors='replace')
                if re.search(r'keepMediaSection\s*:\s*true', text):
                    kept.append(str(path.relative_to(base)))
        self.assertEqual([], kept, 'the preview stays shown with nothing selected — an inert frame')
        page = (base / 'wama' / 'templates' / 'base.html').read_text(encoding='utf-8')
        self.assertIn('<i class="fas fa-eye me-1"></i> Aperçu{% endblock %}', page)
        self.assertNotIn('> Médias{% endblock %}', page)

    def test_cam_analyzer_garde_son_panneau_de_travail(self):
        from django.urls import NoReverseMatch, reverse
        try:
            chemin = reverse('wama_lab:cam_analyzer:index')     # namespace imbriqué
        except NoReverseMatch:
            self.skipTest('cam_analyzer non installé')
        reponse = self.client.get(chemin)
        if reponse.status_code != 200:
            self.skipTest(f'cam_analyzer inaccessible (HTTP {reponse.status_code})')
        html = reponse.content.decode('utf-8', 'replace')
        # ⚠ Un masquage automatique DÉTRUIRAIT la mini-carte Leaflet (WAMA_VOLETS §5).
        self.assertIn(ASIDE, html)
        for cle, marqueur in MARQUEURS.items():
            self.assertIn(marqueur, html,
                          f"cam_analyzer : section '{cle}' perdue — son volet est un PANNEAU "
                          "DE TRAVAIL permanent, pas un inspecteur")


class AccountPagesHaveNoDefaultTest(TestCase):
    """Une page du COMPTE n'a pas de volet par défaut (Fabien, 2026-10-20 : « on met les champs
    en fonction du contenu de la page, pas de champ par défaut ») : elle déclare ce qu'elle
    remplit, et sans déclaration elle n'a aucune section (`context_processors.volet_defaut`).

    Mesuré sur TOUTES les pages que le registre déclare (`app_registry.account_pages`), pas sur
    une liste : le jour même, quatre d'entre elles (Partages, Notifications, Formats médias,
    Apps) rendaient encore les trois cadres vides, et aucune liste ne les citait."""

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model
        cls.account = get_user_model().objects.create_superuser(
            username='volet_account_pages', email='volet-pages@test.local', password='x')

    def setUp(self):
        self.client.force_login(self.account)

    def test_no_account_page_renders_an_empty_default_section(self):
        from django.urls import NoReverseMatch, reverse

        from wama.common.app_registry import account_pages
        measured, faults = [], []
        for page in account_pages():
            try:
                path = reverse(page['url_name'])
            except NoReverseMatch:
                continue
            response = self.client.get(path)
            if response.status_code != 200 or 'text/html' not in response.get('Content-Type', ''):
                continue
            html = response.content.decode('utf-8', 'replace')
            measured.append(page['key'])
            faults += [f"{page['key']} : section '{key}' rendue avec le contenu par défaut"
                       for key, marker in MARQUEURS.items()
                       if marker in html and DEFAUTS[key] in html]
        self.assertGreaterEqual(len(measured), 10, f"trop peu de pages mesurées : {measured}")
        self.assertIn('shares', measured)
        self.assertEqual([], faults, "\n".join(faults))

    def test_a_section_the_page_fills_is_rendered(self):
        """L'autre moitié de l'invariant : une section qu'un gabarit de la page REMPLIT
        (`{% block right_panel_… %}` non vide) doit être rendue. Le jour où les pages du compte ont
        perdu leur défaut, le model manager — page du compte « Modèles » — a perdu TOUT son volet
        (ressources, propositions à valider, actions) : il ne déclarait rien, et le premier garde,
        qui ne cherchait que des cadres VIDES, n'avait rien à voir sur une page sans cadre."""
        import re

        from django.urls import NoReverseMatch, reverse

        from wama.common.app_registry import account_pages
        block = re.compile(r'{%\s*block\s+(?:app_)?right_panel_(media|settings|actions)\s*%}'
                           r'(.*?){%\s*endblock', re.S)
        comment = re.compile(r'{%\s*comment\s*%}.*?{%\s*endcomment\s*%}|{#.*?#}', re.S)
        section = {'media': 'medias', 'settings': 'parametres', 'actions': 'actions'}
        checked, faults = [], []
        for page in account_pages():
            try:
                path = reverse(page['url_name'])
            except NoReverseMatch:
                continue
            response = self.client.get(path)
            if response.status_code != 200 or 'text/html' not in response.get('Content-Type', ''):
                continue
            html = response.content.decode('utf-8', 'replace')
            written = set()          # the child comes first : what it writes, even empty, replaces its parent's
            for template in response.templates:
                source = getattr(template, 'source', '') or ''
                if (template.name or '').startswith('common/_') or template.name == 'base.html':
                    continue
                for name, body in block.findall(source):
                    if name in written:
                        continue
                    written.add(name)
                    if not comment.sub('', body).strip():
                        continue
                    checked.append(f"{page['key']}:{name}")
                    if MARQUEURS[section[name]] not in html:
                        faults.append(f"{page['key']} : remplit « {name} » "
                                      f"({template.name}) sans que la section soit rendue")
        self.assertIn('models:settings', checked, "le model manager n'est plus mesuré")
        self.assertEqual([], sorted(set(faults)), "\n".join(sorted(set(faults))))

    def test_an_undeclared_account_page_gets_no_section_and_an_app_page_keeps_its_three(self):
        from django.urls import reverse
        notifications = self.client.get(reverse('common:notifications'))
        self.assertEqual(volet(medias=False, actions=False), notifications.context['volet'], 'what it declares')
        from django.test import RequestFactory
        from django.urls import resolve

        def default(route):
            request = RequestFactory().get(reverse(route))
            request.resolver_match = resolve(request.path_info)
            return volet_defaut(request)['volet']
        # The default itself, read of the ROUTE : every page declares now, none shows it any more (2026-12-31).
        said = {route: default(route) for route in ('accounts:usage-limits', 'imager:index')}
        self.assertEqual({'accounts:usage-limits': VOLET_AUCUN, 'imager:index': VOLET_DEFAUT}, said)
        self.assertEqual(VOLET_DEFAUT, volet_defaut(None)['volet'])


class PagesDAppTest(TestCase):
    """Les apps du CATALOGUE ne déclarent RIEN : leurs pages portent les trois sections.

    C'est la preuve demandée (« les 10 apps doivent rendre à l'identique ») mesurée sur les
    pages RÉELLES et non sur `base.html` seul : une app pourrait déclarer par mégarde, ou un
    gabarit intermédiaire s'intercaler. Les pages qui redirigent (droits) sont comptées et
    signalées plutôt que tues — un test qui saute en silence finit par ne plus rien mesurer.

    ⚠ Le périmètre est `APP_CATALOG`, PAS `discoverable_apps()`. Les deux diffèrent, et la
    différence porte tout le sens du chantier : `media_library`, `model_manager` et `studio`
    exposent aussi un index, mais ce sont des surfaces TRANSVERSALES — la médiathèque figure
    justement parmi les 17 pages au volet vide (WAMA_VOLETS §2) et a vocation à déclarer.
    Les confondre ferait échouer ce test le jour où l'une d'elles déclare, c'est-à-dire au
    moment même où le chantier avance.
    """

    def test_les_apps_du_catalogue_gardent_leurs_sections(self):
        from wama.common.app_registry import APP_CATALOG
        from wama.common.services.ui_smoke import discoverable_apps

        self.client.force_login(get_user_model().objects.create_superuser('volet_apps', password='x'))
        vues, detournees = [], []
        for label, chemin in discoverable_apps():
            if label not in APP_CATALOG:
                continue
            reponse = self.client.get(chemin)
            if reponse.status_code != 200:
                detournees.append(f"{label} (HTTP {reponse.status_code})")
                continue
            html = reponse.content.decode('utf-8', 'replace')
            vues.append(label)
            for cle, marqueur in MARQUEURS.items():
                self.assertIn(marqueur, html,
                              f"{label} : section '{cle}' absente alors que l'app ne déclare "
                              "aucun volet — le défaut ne tient plus")
            self.assertNotIn(SANS_VOLET, html, f"{label} : classe de page sans volet posée à tort")
        self.assertGreaterEqual(len(vues), 10,
                                f"trop peu d'apps réellement mesurées ({vues}) — "
                                f"détournées : {detournees}")


class PanelBricksTest(TestCase):
    """Le volet d'une page en BRIQUES (2026-10-28, `WAMA_VOLETS §3-ter` étape ②) : ses sections
    sont des panneaux de la disposition commune, gardée par compte et par page.

    Ce qui est exigé : le rendu par défaut ne change pas (sans disposition gardée, ni la grille ni
    ses fichiers ne sont servis) ; la déclaration des sections vit au serveur, une fois ; la
    disposition est validée par la règle des surfaces (`clean_layout`), jamais par une seconde ;
    une page qui a SA disposition (une surface) ou qui la fera brique par brique (cam_analyzer)
    ne reçoit pas celle-ci. Les gestes eux-mêmes se jouent au navigateur (`common.panel_layout`)."""

    #: La grille SERVIE — sa balise, pas son adresse : le module la porte aussi en attribut, pour la
    #: charger au premier geste.
    GRID_JS = 'vendors/gridstack-13.3.0/gridstack-all.js"></script>'
    PANEL_JS = 'common/js/wama-panel-layout.js'

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model
        cls.account = get_user_model().objects.create_superuser(
            username='volet_bricks', email='volet-bricks@test.local', password='x')

    def setUp(self):
        from wama.common.utils.user_settings import clear_user_app_settings
        from wama.common.utils.volet import LAYOUT_SETTING
        # Le réglage se lit aussi du CACHE, que l'annulation de la base entre deux tests ne vide pas.
        for page in (SIDE_PAGE, 'transcriber'):
            clear_user_app_settings(self.account, page, [LAYOUT_SETTING])
        self.client.force_login(self.account)

    def _open_page(self):
        from django.urls import reverse
        return self.client.get(reverse(SIDE_PAGE.replace('-', ':')))

    def _post(self, page, payload):
        import json

        from django.urls import reverse
        return self.client.post(reverse('common:panel_layout', args=[page]), json.dumps(payload),
                                content_type='application/json')

    def test_every_declared_section_is_an_element_the_panel_renders(self):
        from pathlib import Path

        from django.conf import settings

        from wama.common.utils.volet import PANEL_SLOTS
        root = Path(settings.BASE_DIR) / 'wama'
        source = ((root / 'templates' / 'base.html').read_text(encoding='utf-8')
                  + (root / 'common' / 'templates' / 'common' / '_assistant_avatar.html')
                  .read_text(encoding='utf-8'))
        self.assertEqual(['assistant', 'top', 'preview', 'info', 'versions', 'history', 'settings', 'actions'],
                         [s.id for s in PANEL_SLOTS], "l'ordre des sections est celui de base.html")
        for slot in PANEL_SLOTS:
            self.assertIn(f'id="{slot.element}"', source, f'{slot.id} : élément absent du volet')
            self.assertEqual(('panel', 0, 1), (slot.zone, slot.x, slot.w), 'la colonne du volet')
        self.assertEqual([0] + [s.y + s.h for s in PANEL_SLOTS[:-1]], [s.y for s in PANEL_SLOTS],
                         'chacune sous la précédente')

    def test_the_card_bricks_of_the_panel_are_the_registry_bricks_of_the_edit_pages(self):
        """Décision 6 du 2026-12-08 (`WAMA_COLLABORATION §7.0bis`) : « Versions » et l'historique des
        gestes au volet, pour la card cliquée — les briques MÊMES des pages d'édition, montées par le
        noyau des surfaces (`volet.card_bricks`), chacune dans un hôte de sa section ; le volet ne
        rend plus les versions lui-même (une seule écriture, la brique)."""
        from pathlib import Path

        from django.conf import settings

        from wama.common.surfaces import BRICKS
        from wama.common.utils.volet import PANEL_SLOTS, card_bricks
        root = Path(settings.BASE_DIR) / 'wama'
        base = (root / 'templates' / 'base.html').read_text(encoding='utf-8')
        found = card_bricks()
        self.assertEqual({'versions': 'card_versions', 'history': 'card_history'}, found)
        for slot_id, brick in found.items():
            self.assertFalse(BRICKS[brick].is_page, f'{brick} : une brique de surface')
            self.assertIn(f'data-card-brick="{slot_id}"', base, f'{slot_id} : aucun hôte dans sa section')
            self.assertIn(brick, {s.brick for s in PANEL_SLOTS if s.id == slot_id})
        inspector = (root / 'common' / 'static' / 'common' / 'js' / 'wama-inspector.js').read_text(encoding='utf-8')
        self.assertNotIn('V.render(', inspector, 'les versions se rendent par leur brique, pas par le volet')
        self.assertIn('WamaSurface.view(', inspector)
        # Relecture du 2026-12-21 : chaque montage reçoit un CORPS NEUF, jamais l'hôte lui-même — sinon
        # les écouteurs d'une brique s'empilent sur l'hôte à chaque card regardée, et un ↶ part aussi
        # vers les cards regardées avant.
        self.assertIn('host.appendChild(body);', inspector)
        self.assertNotIn('body: host }', inspector)

    def test_the_history_brick_holds_the_list_its_steps_and_a_click_on_a_line_nothing_else(self):
        """2026-12-21 (Fabien) : la brique « Historique » porte la liste des gestes, ↶ ↷, « ⋯ » (par 5,
        tout) et le clic sur une ligne — « le fonctionnement habituel des historiques de logiciels
        audiovisuels, rien de plus ». Enregistrer (tout geste part en base), Appliquer (le ▶ de la
        barre de la page), Terminer (la barre) et l'aide (l'en-tête) n'y sont plus."""
        import json
        from pathlib import Path

        from django.conf import settings
        from py_mini_racer import MiniRacer

        rel = Path('common') / 'js' / 'surfaces' / 'brick-card-history.js'
        from wama.common.services.mecanismes_scan import code_only
        source = (Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / rel).read_text(encoding='utf-8')
        code = code_only(str(rel), source)  # l'en-tête dit ce qui en est sorti : le code seul
        for gone in ('data-act="save"', 'data-act="apply"', 'data-act="finish"', 'data-act="help"',
                     'Enregistrer', 'Appliquer', 'openHelp'):
            self.assertNotIn(gone, code, gone)
        kernel = (Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / 'common' / 'js' / 'surfaces'
                  / 'wama-surface.js').read_text(encoding='utf-8')
        # …ils sont dans la BARRE de la page, et l'enregistrement après une pause vaut partout.
        self.assertIn("rerun.dataset.act = 'rerun';", kernel)
        self.assertIn("ending.dataset.act = 'finish';", kernel)
        self.assertIn('if (d && ctx.canEdit && !conflicted) {', kernel)
        self.assertNotIn('surface.autosave', kernel)
        # …et aucune surface ne déclare plus d'interrupteur (le champ est retiré du contrat).
        from dataclasses import fields as declared

        from wama.common.surfaces import Surface
        self.assertNotIn('autosave', {f.name for f in declared(Surface)})
        # Ses `requires` d'abord, comme la page les charge (`UIBrick.scripts`).
        from wama.common.surfaces import BRICKS
        static = Path(settings.BASE_DIR) / 'wama' / 'common' / 'static'
        required = ''.join((static / p).read_text(encoding='utf-8') for p in BRICKS['card_history'].requires)
        self.assertIn('common/js/wama-timeline.js', BRICKS['card_history'].requires)
        engine = MiniRacer()
        engine.eval('var registered = {}; var window = {WamaSurface: {registerBrick: function (k, b) {'
                    ' registered[k] = b; }}};' + required + source)
        said = json.loads(engine.eval('''JSON.stringify((function () {
            var H = window.WamaCardHistory, rows = [{seq: 9, state: 'undone'}, {seq: 7, state: 'done'},
                                                    {seq: 4, state: 'frozen'}];
            return {
                registered: Object.keys(registered), title: registered.card_history.title,
                current: H.currentSeq(rows), none: H.currentSeq([{seq: 2, state: 'undone'}]),
                row: H.entryHtml({seq: 7, state: 'done', target: 't', target_label: 'T', gesture: 'add'}, true, true),
                readOnly: H.entryHtml({seq: 7, state: 'done', target: 't', gesture: 'add'}, false, false),
                few: H.moreEntries({undo: 1, redo: 0}).map(function (e) { return e.payload; }),
                many: H.moreEntries({undo: 8, redo: 2}).map(function (e) { return e.payload; })
            };
        })())'''))
        self.assertEqual((['card_history'], 'Historique'), (said['registered'], said['title']))
        self.assertEqual((7, None), (said['current'], said['none']))
        for mark in ('data-seq="7"', 'role="button"', 'tabindex="0"', 'data-current="1"'):
            self.assertIn(mark, said['row'])
        self.assertNotIn('role="button"', said['readOnly'], 'en lecture, une ligne ne se clique pas')
        self.assertEqual([], said['few'], 'un seul geste : ↶ suffit, « ⋯ » n’a rien à offrir')
        self.assertEqual([{'action': 'undo', 'count': 5}, {'action': 'undo', 'every': True},
                          {'action': 'redo', 'every': True}], said['many'])

    def test_every_section_of_the_panel_follows_its_content_height(self):
        """2026-10-30 (Fabien : « sinon on se retrouve avec du scroll dans toutes les briques ») :
        une section du volet est à la hauteur de son contenu, et le module la monte dans une
        ENVELOPPE, avec sa marge. La règle elle-même est celle de la disposition commune, selon la
        zone où la brique EST (`tests_surfaces.RegistryTest…follows_its_content_height`)."""
        from pathlib import Path

        from django.conf import settings

        script = (Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / self.PANEL_JS).read_text(
            encoding='utf-8')
        self.assertIn("wrap.className = 'wama-panel-body'", script)
        self.assertNotIn("rec.body.classList.add('wama-panel-body')", script)

    def test_the_sections_are_declared_once_on_the_server(self):
        from pathlib import Path

        from django.conf import settings

        from wama.common.utils.volet import PANEL_SLOTS
        script = (Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / self.PANEL_JS).read_text(
            encoding='utf-8')
        copied = [s.element for s in PANEL_SLOTS if s.element in script]
        self.assertEqual([], copied, 'le module lit les sections du serveur, il ne les recopie pas')

    def test_the_default_panel_is_unchanged_until_the_account_arranges_it(self):
        page = self._open_page()
        self.assertContains(page, self.PANEL_JS)
        self.assertContains(page, 'id="wama-panel-layout"')
        self.assertNotContains(page, self.GRID_JS)
        self.assertNotContains(page, 'wama-panel-column')
        config = page.context['panel_layout']()
        self.assertEqual((SIDE_PAGE, False), (config['page'], config['arranged']))

    def test_an_arranged_panel_is_kept_for_this_account_and_this_page(self):
        from django.contrib.auth import get_user_model

        from wama.common.utils.volet import layout_of
        response = self._post(SIDE_PAGE, {'slots': {'settings': {'x': 0, 'y': 0, 'w': 1, 'h': 6,
                                                                'zone': 'panel'}}, 'row_height': 11.5,
                                         'frozen': False, 'docked': {'bottom': [['actions']]}})
        self.assertEqual(200, response.status_code, response.content)
        page = self._open_page()
        self.assertContains(page, self.GRID_JS)          # servie d'emblée : rien ne saute
        config = page.context['panel_layout']()
        self.assertTrue(config['arranged'])
        self.assertEqual({'bottom': [['actions']]}, config['layout']['docked'])
        self.assertEqual({'x': 0, 'y': 0, 'w': 1, 'h': 6, 'zone': 'panel'},
                         config['layout']['slots']['settings'])
        other = get_user_model().objects.create_user(username='volet_other', password='x')
        self.assertFalse(layout_of(other, SIDE_PAGE)['stored'], 'un autre compte garde le sien')
        self.assertFalse(layout_of(self.account, 'transcriber')['stored'], 'une autre page aussi')

    def test_a_frozen_panel_without_gesture_is_the_panel_of_before(self):
        self.assertEqual(200, self._post(SIDE_PAGE, {'slots': None, 'frozen': True}).status_code)
        page = self._open_page()
        self.assertFalse(page.context['panel_layout']()['arranged'])
        self.assertNotContains(page, self.GRID_JS)

    def test_the_rule_of_the_surfaces_validates_the_panel(self):
        too_wide = self._post(SIDE_PAGE, {'slots': {'settings': {'x': 0, 'y': 0, 'w': 2, 'h': 3,
                                                                'zone': 'panel'}}})
        self.assertEqual(400, too_wide.status_code, 'la colonne du volet a une colonne')
        unknown_edge = self._post(SIDE_PAGE, {'docked': {'side': [['actions']]}})
        self.assertEqual(400, unknown_edge.status_code, 'un bord inconnu est refusé')
        dropped = self._post(SIDE_PAGE, {'slots': {'nowhere': {'x': 0, 'y': 0, 'w': 1, 'h': 3,
                                                              'zone': 'panel'}}})
        self.assertEqual(200, dropped.status_code)
        self.assertIsNone(dropped.json()['layout']['slots'], 'une section non déclarée est oubliée')
        self.assertEqual(404, self._post('9-not-a-page', {}).status_code)
        self.client.logout()
        self.assertEqual(403, self._post(SIDE_PAGE, {}).status_code)

    def test_a_removed_brick_is_kept_with_the_layout_and_comes_back_by_default(self):
        """2026-12-01 (`WAMA_VOLETS §3-ter` marche ①, Fabien : « il faut aussi prévoir qu'il puisse
        en supprimer ») — the cross of a panel removes its brick from the page, for this account:
        a list of declared panels kept with the layout (`removed`), by the rule of the surfaces.
        A lone removed panel leaves its edge; a stack head keeps it while the stack shows another
        brick. A layout with a removal alone is arranged (only the grid can park a brick). The
        assistant does the same gesture (`remove_page_brick`), on a page and on a surface, says
        what is removed (`get_page_bricks`), and "Par défaut" brings everything back."""
        from wama.common.utils.volet import layout_of
        from wama.tool_api import (TOOL_REGISTRY, get_page_bricks, remove_page_brick,
                                   reset_page_layout)
        kept = self._post(SIDE_PAGE, {'frozen': False, 'removed': ['settings', 'settings', 'nowhere'],
                                     'docked': {'bottom': [['settings'], ['actions']]}})
        self.assertEqual(200, kept.status_code, kept.content)
        self.assertEqual(['settings'], kept.json()['layout']['removed'], 'declared, once')
        self.assertEqual({'bottom': [['actions']]}, kept.json()['layout']['docked'])
        stacked = self._post(SIDE_PAGE, {'removed': ['settings'], 'docked': {'top': [['settings']]},
                                        'stacks': {'settings': [{'id': 'settings', 'h': 3},
                                                                {'id': 'info', 'h': 3}]}})
        self.assertEqual({'top': [['settings']]}, stacked.json()['layout']['docked'])
        # Toute la brique composée retirée (la forme du 2026-12-21 ; l'ancienne pile ci-dessus est
        # relue de même) : plus rien à épingler, comme le noyau le fait (revérification).
        emptied = self._post(SIDE_PAGE, {'removed': ['settings', 'info'], 'docked': {'top': [['settings']]},
                                        'nests': {'settings': {'rows': [{'brick': 'settings'},
                                                                        {'brick': 'info'}]}}})
        self.assertEqual({}, emptied.json()['layout']['docked'])
        self.assertEqual(400, self._post(SIDE_PAGE, {'removed': 'settings'}).status_code)
        self.assertEqual(200, self._post(SIDE_PAGE, {'frozen': True, 'removed': ['info']}).status_code)
        self.assertTrue(self._open_page().context['panel_layout']()['arranged'])

        self.assertIs(TOOL_REGISTRY['remove_page_brick'], remove_page_brick)
        done = remove_page_brick(self.account, 'transcriber', 'entry_card')
        self.assertEqual(['entry_card'], done.get('removed'), done)
        self.assertEqual(['entry_card'], layout_of(self.account, 'transcriber')['removed'])
        self.assertEqual(['entry_card'], get_page_bricks(self.account, 'transcriber')['removed'])
        self.assertIn('error', remove_page_brick(self.account, 'transcriber', 'no_such_brick'))
        self.assertIn('error', remove_page_brick(self.account, 'pas une page !', 'queue'))
        reset_page_layout(self.account, 'transcriber')
        self.assertEqual([], layout_of(self.account, 'transcriber')['removed'])
        on_surface = remove_page_brick(self.account, 'transcriber.correct', 'media_transport')
        self.assertTrue(on_surface.get('removed'), on_surface)
        self.assertEqual(on_surface['removed'],
                         get_page_bricks(self.account, 'transcriber.correct')['removed'])
        reset_page_layout(self.account, 'transcriber.correct')
        self.assertEqual([], get_page_bricks(self.account, 'transcriber.correct')['removed'])
        # Une disposition gardée devenue ILLISIBLE (une place hors de sa zone) : rien n'est écrit,
        # le refus dit le remède — jamais une exception jusqu'à l'outil (revérification).
        from wama.common.surface_views import _layout_setting
        from wama.common.surfaces import surface
        from wama.common.utils.user_settings import get_user_app_setting, save_user_app_settings
        found = surface('transcriber', 'correct')
        broken = {'slots': {found.slots[0].id: {'x': 0, 'y': 0, 'w': 99, 'h': 3}}}
        save_user_app_settings(self.account, 'transcriber', {_layout_setting(found): broken})
        refused = remove_page_brick(self.account, 'transcriber.correct', found.slots[0].brick)
        self.assertIn('illisible', refused.get('error', ''), refused)
        self.assertEqual(broken, get_user_app_setting(self.account, 'transcriber',
                                                      _layout_setting(found)))
        reset_page_layout(self.account, 'transcriber.correct')

    def test_the_assistant_arranges_any_page_by_the_gestures_of_the_page(self):
        """2026-12-23 (`WAMA_VOLETS §3-ter`, Fabien : the gestures of the layout given to the assistant)
        — on EVERY app page, on the journal and on every declared surface, `arrange_page_brick` plays
        the page's own gestures (`wama-layout.js`, run without a screen) on the account's layout :
        kept by the common write, valid as it is, the padlock left as it was, and undone by "Par
        défaut". What cannot take place says what it needs and writes nothing."""
        import re

        from wama.common.app_registry import APP_CATALOG
        from wama.common.surfaces import SURFACES, brick_limits, load_all, nest_ids
        from wama.common.utils.volet import _arranged_slots, declared_nests, is_arranged, layout_changes, layout_home
        from wama.tool_api import TOOL_REGISTRY, arrange_page_brick, get_page_bricks, reset_page_layout
        self.assertIs(TOOL_REGISTRY['arrange_page_brick'], arrange_page_brick)
        load_all()
        played, inserted = 0, set()
        for page in [SIDE_PAGE, 'common-rag', *APP_CATALOG, *SURFACES]:
            home = layout_home(page, self.account)
            free = [s.id for s in _arranged_slots(home, home['layout']())
                    if 'movable' not in brick_limits(getattr(s, 'brick', '') or getattr(s, 'kind', ''))]
            if len(free) < 2:
                continue
            played += 1
            a, b = free[0], free[1]
            with self.subTest(page=page):
                def play(gesture, brick, **how):
                    done = arrange_page_brick(self.account, page, gesture, brick, **how)
                    self.assertNotIn('error', done, (gesture, brick, how))
                    return ' '.join(done['arrangement'].values())
                # Between two bricks one under the other, in the centre as in the panel (2026-12-23).
                for zone, text in get_page_bricks(self.account, page)['arrangement'].items():
                    row = re.fullmatch(r'rows\(([^()]+)\)', text)
                    x, y, z = (row.group(1).split(',') + ['', '', ''])[:3] if row else ('', '', '')
                    if z and {x, y, z} <= set(free):
                        self.assertIn(f'rows({y},{x},{z}', play('insert', x, target=f'{y},{z}'))
                        reset_page_layout(self.account, page)
                        inserted.add(zone)
                self.assertIn(f'nest(columns({a},{b}))', play('nest', a, target=b, side='left'))
                self.assertIn(f'nest(columns({b},{a}))', play('shift', a, index=1))
                self.assertEqual({b, *declared_nests(home['declaration'])}, set(home['layout']()['nests']), 'the head is the first')
                self.assertTrue(home['layout']()['frozen'], 'the padlock stays as it was')
                # A group takes a name, above its bricks side by side too, and gives it back (2026-12-29).
                groups = lambda: [g for g in get_page_bricks(self.account, page)['groups'] if a in g['bricks']]    # noqa: E731
                self.assertIn(f'nest(columns({b},{a}))', play('rename', a, title='My  group'))
                self.assertEqual([{'name': 'My group', 'bricks': [b, a]}], groups())
                self.assertIn('My group', str(layout_changes(home['declaration'], home['layout']())))
                self.assertIn('nom doit changer', arrange_page_brick(self.account, page, 'rename', a, title='My group')['error'])
                play('rename', f'{a},{b}', title='Renamed')
                self.assertIn(f'nest(columns({b},{a}))', play('rename', a, title=''))
                self.assertEqual([], groups())
                self.assertNotRegex(play('unnest', a), rf'nest\((?:rows|columns)\([^()]*\b({a}|{b})\b')
                self.assertIn(f'tabs({b},{a})', play('superpose', a, target=b))
                self.assertEqual(b, (play('showTab', b), home['layout']()['tabs'][b]['active'])[1])
                self.assertIn(f'tabs({a},{b})', play('reorderTab', a, index=0))
                self.assertNotIn('tabs(', play('leaveTab', a))
                self.assertNotIn(a, arrange_page_brick(self.account, page, 'pin', a, side='bottom')
                                 ['arrangement']['centre'].split('(')[-1].rstrip(')').split(','))
                self.assertEqual({'bottom': [[a]]}, home['layout']()['docked'])
                play('pin', a)
                self.assertEqual({}, home['layout']()['docked'])
                play('collapse', f'{a},{b}')
                self.assertEqual({a, b}, {panel['id'] for panel in get_page_bricks(self.account, page)['panels']
                                          if panel.get('collapsed')})
                play('expand', a)
                self.assertEqual({b: True}, home['layout']()['collapsed'])
                self.assertIn('repliée', arrange_page_brick(self.account, page, 'expand', a).get('error', ''))
                refused = arrange_page_brick(self.account, page, 'unnest', a)
                self.assertIn('composition', refused.get('error', ''), refused)
                self.assertTrue(is_arranged(home['layout']()))
                # A SIDE PANEL goes to another edge of the page and back (2026-12-24, step 4.3) : on
                # every page too, its bricks kept, the panel that was there keeping its place (2026-12-25 : they
                # stand side by side, or one is a tab of the other — like any pinned brick, no swap).
                bricks = lambda: sorted(re.findall(r'[^(),]+(?=[,)])', ' '.join(             # noqa: E731
                    get_page_bricks(self.account, page)['arrangement'].values())))
                held = bricks()
                edges = lambda: {side['id']: side['edge'] for side in                 # noqa: E731
                                 get_page_bricks(self.account, page)['side_panels']}
                play('pin', 'right_panel', side='bottom')
                self.assertEqual({'left_panel': 'left', 'right_panel': 'bottom'}, edges())
                self.assertEqual(held, bricks())
                play('pin', 'left_panel', side='bottom')
                self.assertEqual({'left_panel': 'bottom', 'right_panel': 'bottom'}, edges())
                self.assertEqual({'left_panel': {'edge': 'bottom', 'inner': True}, 'right_panel': {'edge': 'bottom'}},
                                 home['layout']()['side_panels'], 'against the other, on the side of the centre')
                self.assertIn("à côté de l'autre volet", str(layout_changes(home['declaration'], home['layout']())))
                play('pin', 'left_panel', side='bottom', target='right_panel')
                self.assertEqual({'right_panel'}, {p for p, own in home['layout']()['side_panels'].items() if own.get('inner')})
                play('pin', 'left_panel', side='bottom', target='right_panel', index=0)
                self.assertEqual(held, bricks())
                tabs = lambda: {side['id']: side.get('tab_of') for side in               # noqa: E731
                                get_page_bricks(self.account, page)['side_panels']}
                play('superpose', 'left_panel', target='right_panel')
                self.assertEqual({'left_panel': 'right_panel', 'right_panel': None}, tabs())
                self.assertEqual({'left_panel': 'bottom', 'right_panel': 'bottom'}, edges(), 'its tab stands where it stands')
                self.assertEqual('left_panel', home['layout']()['side_panels']['right_panel']['front'])
                self.assertIn('en onglet du volet droit', str(layout_changes(home['declaration'], home['layout']())))
                play('showTab', 'right_panel')
                for refused in (('pin', 'right_panel', {'side': 'left_panel'}), ('superpose', 'left_panel', {'target': 'left_panel'}),
                                ('resize', 'left_panel', {'width': 300})):
                    self.assertIn('error', arrange_page_brick(self.account, page, *refused[:2], **refused[2]), refused)
                play('pin', 'left_panel')
                self.assertEqual({'left_panel': 'left', 'right_panel': 'bottom'}, edges())
                self.assertEqual({'left_panel': None, 'right_panel': None}, tabs())
                play('pin', 'right_panel')
                self.assertEqual({}, home['layout']()['side_panels'])
                self.assertEqual(sorted(brick for brick in held if not brick.endswith('_panel')), bricks())
                self.assertIn('bord', arrange_page_brick(self.account, page, 'pin', 'right_panel', side='right')
                              .get('error', ''))
                reset_page_layout(self.account, page)
                self.assertFalse(is_arranged(home['layout']()))
        self.assertGreater(played, len(APP_CATALOG))
        self.assertEqual({'centre', 'panel'}, inserted)
        # The left panel starts composed (« Mes fichiers », 2026-12-28) : its daughters take the gestures of any part,
        # and so does the block, under the first of them.
        (head, node), = declared_nests(layout_home(SIDE_PAGE, self.account)['declaration']).items()
        one, two, *_rest = nest_ids(node)
        left = lambda gesture, brick, **how: arrange_page_brick(                               # noqa: E731
            self.account, SIDE_PAGE, gesture, brick, **how)['arrangement']['left']
        self.assertIn(f'nest(rows({two},{one},', left('shift', one, index=1))
        self.assertRegex(left('unnest', one), rf'(?<!\(){one}|\({one},nest|,{one},')
        # Taken out then put back anywhere among its sisters, it makes the mother whole again : same name (2026-12-29).
        mine = lambda: get_page_bricks(self.account, SIDE_PAGE)['groups']                       # noqa: E731
        self.assertEqual([len(nest_ids(node)) - 1], [len(group['bricks']) for group in mine()])
        self.assertIn('déjà son nom', arrange_page_brick(self.account, SIDE_PAGE, 'rename', two, title='Else')['error'])
        for brick in nest_ids(node)[2:]:
            left('unnest', brick)
        self.assertEqual([], mine(), 'one brick left is no longer the mother')
        for brick in (one, *nest_ids(node)[2:]):
            left('nest', brick, target=two, side='bottom')
        (whole,), (kept,) = mine(), layout_home(SIDE_PAGE, self.account)['layout']()['nests'].values()
        self.assertEqual((sorted(nest_ids(node)), node['name']), (sorted(whole['bricks']), kept['name']))
        reset_page_layout(self.account, SIDE_PAGE)
        self.assertIn(','.join(nest_ids(node)), get_page_bricks(self.account, SIDE_PAGE)['arrangement']['left'], 'regrouped')

    def test_a_page_lets_its_bricks_be_arranged_up_to_the_level_it_says(self):
        """Fabien, 2026-12-24 (`WAMA_VOLETS §3-ter`) : nothing, resize, move, all — declared by the page
        (`Surface.arranging`, the app's `arranging` in `APP_CATALOG`), « all » by default. The level is served
        with the layout and never kept with it ; every WRITER holds it — the page's save, the assistant's
        gestures, « Ajouter » and « Retirer » — and a page that lets nothing be done shows everyone the default.
        A layout kept BEFORE the page said its level is held the same way when it is read."""
        import dataclasses
        from unittest import mock

        from wama.common import app_registry
        from wama.common.surfaces import ARRANGE_LEVELS, SURFACES, load_all
        from wama.common.utils import volet
        load_all()
        app = next(iter(app_registry.APP_CATALOG))
        surface = next(iter(SURFACES))
        request = type('Request', (), {'user': self.account})()

        def declaring(page, level):
            if page in SURFACES:
                return mock.patch.dict(SURFACES, {page: dataclasses.replace(SURFACES[page], arranging=level)})
            return mock.patch.dict(app_registry.APP_CATALOG[page], {'arranging': level})

        def said(answer):
            return str(answer.get('error', ''))

        held = ('ne laisse que', 'ne se modifie pas')
        for page in (app, surface):
            with self.subTest(page=page):
                home = volet.layout_home(page, self.account)
                brick = next(s.id for s in home['declaration'].slots if s.zone == 'grid')
                volet.reset_layout(self.account, page)        # the settings are cached : another test's would stay
                self.addCleanup(volet.reset_layout, self.account, page)
                volet.arrange_brick(self.account, page, 'resize', brick, rows=30)
                asked = {'keep': {**home['layout'](), 'frozen': False}}
                volet.reset_layout(self.account, page)
                asked['fold'] = {**home['layout'](), 'frozen': False, 'collapsed': {brick: True}}
                asked['drop'] = {**home['layout'](), 'frozen': False, 'removed': [brick]}
                allowed, read = {}, {}
                for level in ARRANGE_LEVELS:
                    volet.reset_layout(self.account, page)
                    with declaring(page, level):
                        here, saved = volet.layout_home(page, self.account), []
                        for what, kept in asked.items():
                            volet.reset_layout(self.account, page)
                            try:
                                volet.keep_layout(self.account, here, kept)
                                saved.append(what)            # written : the reader alone would hide it
                                self.assertTrue(here['layout']()['stored'], (level, what))
                                self.assertNotIn('arranging', here['layout'](), 'served, never kept')
                            except ValueError as refusal:
                                self.assertTrue(any(w in str(refusal) for w in held), refusal)
                        volet.reset_layout(self.account, page)
                        answers = {
                            'resize': volet.arrange_brick(self.account, page, 'resize', brick, rows=30),
                            'pin': volet.arrange_brick(self.account, page, 'pin', brick, side='bottom'),
                            'remove': volet.remove_brick(self.account, page, brick),
                            'add': volet.add_brick(self.account, page, 'no_such_brick')}
                        allowed[level] = saved + [
                            gesture for gesture, answer in answers.items() if not any(w in said(answer) for w in held)]
                        self.assertEqual(level != 'all', all(row['reason'] and any(w in row['reason'] for w in held)
                                                             for row in volet.palette(page, self.account)['bricks']))
                    for what, kept in asked.items():
                        volet.keep_layout(self.account, home, kept)             # kept while the page let everything
                        with declaring(page, level):
                            if volet.layout_home(page, self.account)['layout']()['stored']:
                                read.setdefault(level, []).append(what)
                self.assertEqual({'none': [], 'resize': ['keep', 'resize'], 'move': ['keep', 'fold', 'resize', 'pin'],
                                  'all': ['keep', 'fold', 'drop', 'resize', 'pin', 'remove', 'add']}, allowed)
                self.assertEqual({'resize': ['keep'], 'move': ['keep', 'fold'], 'all': ['keep', 'fold', 'drop']}, read)
                volet.keep_layout(self.account, home, home['default']())       # rien ne reste au compte
                with declaring(page, 'none'):
                    self.assertFalse(volet.layout_home(page, self.account)['layout']()['stored'], 'the default, for all')
        for level, locked in (('all', 'resize'), ('move', 'resize'), ('none', 'none')):
            with declaring(app, level), mock.patch.object(volet, 'page_key', return_value=app):
                self.assertEqual({'locked': locked, 'open': level}, volet.layout_config(request)['layout']['arranging'])

    def test_the_assistant_names_a_brick_as_the_page_does_and_sizes_it(self):
        """A gesture is asked by the ids `get_page_bricks` gives, or by a registry key the page shows
        once : several copies are listed back. A width is a share of the page, a height is set by
        hand and forgotten when nothing is said ; an unknown page, brick or gesture is refused."""
        from wama.common.utils.volet import layout_of
        from wama.tool_api import arrange_page_brick, get_page_bricks, reset_page_layout
        said = get_page_bricks(self.account, 'transcriber')
        self.assertIn('queue', [panel['id'] for panel in said['panels']])
        self.assertEqual('rows(entry_card,global_progress,toolbar,queue)', said['arrangement']['centre'])
        play = lambda *args, **how: arrange_page_brick(self.account, *args, **how)    # noqa: E731
        kept = lambda: layout_of(self.account, 'transcriber')['slots']                # noqa: E731
        self.assertEqual('rows(queue,entry_card,global_progress,toolbar)',
                         play('transcriber', 'move', 'queue', target='entry_card', side='top')['arrangement']['centre'])
        play('transcriber', 'resize', 'queue', width=0.5, rows=30)
        self.assertEqual((24, 30, True), tuple(kept()['queue'].get(k) for k in ('w', 'h', 'sized')))
        play('transcriber', 'resize', 'queue')
        self.assertNotIn('sized', kept()['queue'])
        # PINNED, it keeps the bounds of the screen : a section of the panel has one column, a band at least a title.
        for side, brick, how, place in (('left', 'settings', {'width': 0.5}, ('w', 1)), ('bottom', 'queue', {'rows': 1}, ('h', 4)),
                                        ('bottom', 'queue', {'rows': 20}, ('h', 20))):
            self.assertNotIn('error', play('transcriber', 'pin', brick, side=side))
            self.assertNotIn('error', play('transcriber', 'resize', brick, **how), (side, brick, how))
            self.assertEqual(place[1], kept().get(brick, {'w': 1})[place[0]], (side, brick, how))
        reset_page_layout(self.account, 'transcriber')
        play('transcriber', 'move', 'queue', target='entry_card', side='top')
        # A SIDE PANEL is resized the same way, in pixels (2026-12-23), and by nothing else.
        self.assertNotIn('error', play('transcriber', 'resize', 'right_panel', width=480))
        sides = lambda: {side['id']: side.get('width') for side in                    # noqa: E731
                         get_page_bricks(self.account, 'transcriber')['side_panels']}
        self.assertEqual({'left_panel': None, 'right_panel': 480}, sides())
        self.assertIn('right_panel', play('transcriber', 'move', 'right_panel')['error'])
        self.assertNotIn('error', play('transcriber', 'move', 'item_preview', zone='panel', side='top'))
        self.assertEqual(480, sides()['right_panel'], 'another gesture keeps it')
        self.assertNotIn('error', play('transcriber', 'resize', 'right_panel'))
        self.assertIsNone(sides()['right_panel'], 'the width of the page again')
        # Lying at the bottom : its sections side by side in their order ; a height, then ; upright again,
        # one under the other.
        column = get_page_bricks(self.account, 'transcriber')['arrangement']['panel']
        self.assertTrue(column.startswith('rows('), column)
        down = play('transcriber', 'pin', 'right_panel', side='bottom')['arrangement']['panel']
        self.assertEqual(column.replace('rows(', 'columns(', 1), down)
        self.assertNotIn('error', play('transcriber', 'resize', 'right_panel', width=260))
        self.assertEqual({'right_panel': {'height': 260, 'edge': 'bottom'}},
                         layout_of(self.account, 'transcriber')['side_panels'])
        lead = down[len('columns('):].split(',')[0]
        # A share of the page, like in the centre : the section it touches gives what it takes.
        follower = down[len('columns('):].split(',')[1]
        both = kept()[lead]['w'] + kept()[follower]['w']
        play('transcriber', 'resize', lead, width=0.2)
        self.assertEqual((10, both - 10), (kept()[lead]['w'], kept()[follower]['w']))
        self.assertEqual(column, play('transcriber', 'pin', 'right_panel')['arrangement']['panel'])
        self.assertEqual({'right_panel': {'height': 260}}, layout_of(self.account, 'transcriber')['side_panels'])
        play('transcriber', 'resize', 'right_panel')
        # Side by side at mid-width, then a panel of the right column between the two.
        play('transcriber', 'move', 'item_preview', zone='centre')
        self.assertEqual('grid', kept()['preview']['zone'])
        self.assertNotIn('error', play('transcriber', 'move', 'item_preview', zone='panel'))
        self.assertEqual('panel', kept()['preview']['zone'])
        for args, how, word in ((('transcriber', 'nest', 'queue'), {}, 'target'),
                                (('transcriber', 'nest', 'no_such_brick'), {'target': 'queue'}, 'no_such_brick'),
                                (('transcriber', 'fly', 'queue'), {}, 'fly'),
                                (('transcriber', 'insert', 'info'), {'target': 'queue'}, 'voisines'),
                                (('transcriber', 'pin', 'queue'), {'side': 'middle'}, 'side'),
                                (('pas une page !', 'move', 'queue'), {}, 'inconnue')):
            before = kept()
            self.assertIn(word, play(*args, **how).get('error', ''), args)
            self.assertEqual(before, kept())
        self.assertIn('queue-image', play('imager', 'pin', 'queue', side='bottom')['error'])
        reset_page_layout(self.account, 'transcriber')

    def test_the_palette_shows_the_whole_registry_and_places_what_the_page_can_carry(self):
        """2026-12-05 (`WAMA_VOLETS §3-ter`, steps ② and ③, Fabien: « il faut commencer par la palette
        des briques tirées depuis le registre des briques ») — on EVERY declared surface and on an
        app page: each brick of the registry but itself, once, either placeable or with the reason that keeps
        it out ; what is placeable gets options from the declaration alone and loads no script the
        page already has. Adding is kept as a KEY, an added brick is taken off like any other, and
        the assistant does the same gesture."""
        from django.urls import reverse

        from wama.common.surface_views import page_scripts
        from wama.common.surfaces import (ADDED_PREFIX, BRICKS, SURFACES, clean_layout,
                                          declared_layout, load_all)
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.volet import declaration
        from wama.tool_api import (TOOL_REGISTRY, add_page_brick, get_page_bricks,
                                   remove_page_brick, reset_page_layout)
        load_all()
        loaded, placeable = page_scripts(), {}
        app_page = sorted(APP_CATALOG)[0]                   # any app page: none gets a brick added
        page_brick = next(k for k, b in BRICKS.items() if b.is_page)
        for page in [app_page, *SURFACES]:
            served = self.client.get(reverse('common:brick_palette', args=[page]))
            self.assertEqual(200, served.status_code, page)
            rows = served.json()['bricks']
            self.assertEqual(sorted(set(BRICKS) - {'brick_palette'}), sorted(row['key'] for row in rows), page)
            for row in rows:
                self.assertNotEqual(bool(row['reason']), bool(row['add']), (page, row['key']))
                if not row['add']:
                    continue
                placeable.setdefault(page, row['key'])
                slot = row['add']['slot']
                self.assertTrue(slot['added'] and slot['id'] == ADDED_PREFIX + row['key'], slot)
                self.assertLessEqual(set(slot['options']), {'role'}, 'from the declaration, no other')
                for path in loaded:
                    self.assertFalse([s for s in row['add']['scripts'] if path in s], (page, path))
        self.assertNotIn(app_page, placeable, 'an app page gets its bricks from its template')
        # A brick that lists the kept versions is never offered where none are kept: every text page
        # without it, its app said to keep nothing (today they all keep theirs, and declare it).
        from dataclasses import replace
        from unittest import mock
        with mock.patch('wama.common.services.revisions.keeps_outputs', return_value=False):
            judged = [(found.id, brick.key, without.fit(brick.key)[1])
                      for brick in BRICKS.values() if brick.fits_kept
                      for found in SURFACES.values() if found.text_value and not found.read_only
                      for without in [replace(found, slots=tuple(
                          s for s in found.slots if s.brick != brick.key))]]
        self.assertTrue(judged, 'no text page to judge')
        self.assertEqual([], [row for row in judged if not row[2]])
        self.assertTrue(placeable, 'no surface can carry any brick it does not declare')
        # A brick that needs only a time axis (the metronome, 2026-12-06): placeable on every page
        # whose bricks load one, never on another.
        timed = [(found.id, brick.key, found.timed(), found.fit(brick.key)[1])
                 for brick in BRICKS.values() if brick.fits_axis
                 for found in SURFACES.values() if not any(s.brick == brick.key for s in found.slots)]
        self.assertTrue([row for row in timed if row[2]] and [row for row in timed if not row[2]], timed)
        self.assertEqual([], [row for row in timed if row[2] == bool(row[3])], 'timed ⇔ placeable')
        self.assertEqual(404, self.client.get(reverse('common:brick_palette', args=['9-no'])).status_code)

        # One surface that can carry a brick: the gesture from end to end.
        page, key = next(iter(placeable.items()))
        found = SURFACES[page]
        slot_id = ADDED_PREFIX + key
        declared_row = max(s.y + s.h for s in found.slots if s.zone == 'grid')
        kept = clean_layout(found, {'added': [key, key, page_brick, 'no_such_brick', found.slots[0].brick, 3],
                                    'slots': {slot_id: {'x': 0, 'y': declared_row, 'w': 6, 'h': 3}},
                                    'docked': {'bottom': [[slot_id]]}})
        self.assertEqual([key], kept['added'], 'what the page can carry, once')
        self.assertIn(slot_id, kept['slots'])
        self.assertEqual({'bottom': [[slot_id]]}, kept['docked'])
        gone = clean_layout(found, {**kept, 'removed': [slot_id]})
        self.assertEqual(([], []), (gone['added'], gone['removed']), 'taken off, it is not added any more')
        self.assertIsNone(gone['slots'])
        with self.assertRaises(ValueError):
            clean_layout(found, {'added': key})
        self.assertEqual([], clean_layout(declaration(app_page), {'added': [key]})['added'])
        self.assertEqual(set(kept) | {'stored'}, set(declared_layout()))
        composed = found.with_added([key])
        self.assertEqual(slot_id, composed.slots[-1].id)
        self.assertGreaterEqual(composed.slots[-1].y, declared_row, 'under the declared bricks')
        self.assertLessEqual(set(BRICKS[key].scripts()), set(composed.scripts()))
        self.assertIs(found, found.with_added([]))

        # The assistant: the same rule, the same reasons.
        self.assertIs(TOOL_REGISTRY['add_page_brick'], add_page_brick)
        self.assertIn(key, [b['key'] for b in get_page_bricks(self.account, page)['addable']])
        self.assertEqual([slot_id], add_page_brick(self.account, page, key).get('placed'))
        self.assertIn(key, [b['key'] for b in get_page_bricks(self.account, page)['bricks']])
        self.assertIn('error', add_page_brick(self.account, page, key), 'already there')
        self.assertIn('error', add_page_brick(self.account, page, page_brick))
        self.assertIn('error', add_page_brick(self.account, app_page, key))
        self.assertEqual([slot_id], remove_page_brick(self.account, page, key).get('removed'))
        self.assertNotIn(key, [b['key'] for b in get_page_bricks(self.account, page)['bricks']])
        reset_page_layout(self.account, page)
        # A REMOVED brick comes back, the others stay off.
        first, second = [s.id for s in declaration(app_page).slots][:2]
        remove_page_brick(self.account, app_page, first)
        remove_page_brick(self.account, app_page, second)
        self.assertEqual([first], add_page_brick(self.account, app_page, first).get('placed'))
        self.assertEqual([second], get_page_bricks(self.account, app_page)['removed'])
        reset_page_layout(self.account, app_page)

    def _placeable(self):
        """`(page, brick)` — the first surface that can carry a brick it does not have."""
        from wama.common.surfaces import BRICKS, SURFACES, load_all
        load_all()
        return next((page, key) for page, found in SURFACES.items() for key in BRICKS
                    if not found.fit(key)[1])

    def test_an_account_lists_the_pages_it_arranged_and_puts_them_back(self):
        """2026-12-05 (`WAMA_VOLETS §3-ter` step ⑤) — the pages an account has arranged, read where
        their layouts are kept: what it added and removed there, named by the registry; one page
        or all of them put back, from the bricks page and by the assistant. Another account's
        layouts are never listed nor touched."""
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        from wama.common.app_registry import APP_CATALOG
        from wama.common.surfaces import BRICKS, SURFACES
        from wama.common.utils.volet import arranged_pages, declaration, layout_of
        from wama.tool_api import (TOOL_REGISTRY, add_page_brick, list_page_layouts,
                                   remove_page_brick, reset_all_page_layouts)
        self.assertEqual([], arranged_pages(self.account))
        page, key = self._placeable()
        app_page = sorted(APP_CATALOG)[0]
        first = declaration(app_page).slots[0]
        add_page_brick(self.account, page, key)
        remove_page_brick(self.account, app_page, first.id)
        other = get_user_model().objects.create_user('arranged-other', password='x')
        remove_page_brick(other, app_page, first.id)
        rows = {row['page']: row for row in arranged_pages(self.account)}
        self.assertEqual({page, app_page}, set(rows))
        self.assertEqual(([BRICKS[key].name], []), (rows[page]['added'], rows[page]['removed']))
        self.assertEqual('surface', rows[page]['kind'])
        self.assertIn(SURFACES[page].label, rows[page]['label'])
        self.assertEqual(1, len(rows[app_page]['removed']))
        self.assertEqual(reverse(APP_CATALOG[app_page]['url_name']), rows[app_page]['url'])
        self.assertIs(TOOL_REGISTRY['list_page_layouts'], list_page_layouts)
        self.assertEqual({page, app_page}, {p['page'] for p in list_page_layouts(self.account)['pages']})

        # One page, « Agencements » in Mon atelier (2026-12-06: « Mes pages » and « Interfaces »
        # merged), not the bricks registry, common to everyone; the two former pages are gone.
        shown = self.client.get(reverse('common:page_layouts_catalog')).content.decode()
        for listed in (page, app_page):
            self.assertIn(f'data-page="{listed}" data-tile="arranged"', shown)
        self.assertNotIn('data-tile="arranged"', self.client.get(
            reverse('common:ui_bricks_catalog')).content.decode())
        from django.urls import NoReverseMatch
        for gone in ('common:my_pages', 'common:interfaces_catalog', 'common:interface_propose'):
            with self.assertRaises(NoReverseMatch):
                reverse(gone)
        back = self.client.post(reverse('common:brick_layouts_reset'), {'page': app_page})
        self.assertEqual(302, back.status_code)
        self.assertEqual([], layout_of(self.account, app_page)['removed'])
        self.assertEqual([page], [row['page'] for row in arranged_pages(self.account)])
        self.assertEqual(404, self.client.post(reverse('common:brick_layouts_reset'),
                                               {'page': '9-no'}).status_code)
        self.assertIs(TOOL_REGISTRY['reset_all_page_layouts'], reset_all_page_layouts)
        self.assertEqual([page], reset_all_page_layouts(self.account)['pages'])
        self.assertEqual([], arranged_pages(self.account))
        self.assertIn('Aucun agencement', self.client.get(reverse('common:page_layouts_catalog')).content.decode())
        self.client.post(reverse('common:brick_layouts_reset'), {'all': '1'})
        self.assertEqual([app_page], [row['page'] for row in arranged_pages(other)], 'not touched')

    def test_a_page_is_listed_by_what_its_layout_changes(self):
        """2026-12-06 (Fabien: see what was changed) — a layout kept with nothing changed is not an
        arranged page; a kept one says what it changes, brick by brick: moved, resized, pinned to an
        edge, stacked, left unlocked; and the page's sheet in the panel reads them as facets."""
        from django.urls import reverse

        from wama.common.surfaces import BRICKS, SURFACES, load_all
        from wama.common.utils.user_settings import save_user_app_settings
        from wama.common.utils.volet import arranged_pages, layout_home
        load_all()
        surface = next(s for s in SURFACES.values()
                       if sum(1 for slot in s.slots if slot.zone == 'grid') >= 4)
        page = f'{surface.app}.{surface.key}'
        home = layout_home(page, self.account)
        save_user_app_settings(self.account, home['app'], {home['setting']: {'slots': None,
                                                                             'frozen': True}})
        self.assertEqual([], arranged_pages(self.account), 'kept, but nothing changed')

        grid = sorted((slot for slot in surface.slots if slot.zone == 'grid'),
                      key=lambda slot: (slot.y, slot.x))
        mover, sized, pinned, under = grid[:4]
        places = {slot.id: {'x': slot.x, 'y': slot.y, 'w': slot.w, 'h': slot.h, 'zone': 'grid'}
                  for slot in grid}
        # The first one goes below all the others: its ORDER changes, the others only move up.
        bottom = max(slot.y + slot.h for slot in grid)
        places[mover.id].update(x=0, y=bottom, h=1)
        places[sized.id]['h'] = sized.h + 1
        save_user_app_settings(self.account, home['app'], {home['setting']: {
            'slots': places, 'columns': 48, 'frozen': False, 'docked': {'bottom': [[pinned.id]]},
            'stacks': {sized.id: [{'id': sized.id, 'h': 2}, {'id': under.id, 'h': 2}]}}})
        row, = arranged_pages(self.account)
        changes = {c['key']: c['names'] for c in row['changes']}

        def name(slot):
            return BRICKS[slot.brick].name
        self.assertIn(name(sized), changes['resized'])
        self.assertEqual([name(mover)], changes['moved'], 'only the one whose order changed')
        self.assertEqual([f'{name(pinned)} en bas'], changes['docked'])
        # kept as an OLD pile in the base : read as a composed brick, said « Imbriquées »
        self.assertEqual([f'{name(sized)} + {name(under)}'], changes['nested'])
        self.assertIn('unlocked', changes)
        # Its SHAPE is what counts, not its bricks (revérification du 2026-12-21): against a base
        # that composes the same two one under the other, side by side is a change, and undoing
        # the base's composition is said too.
        from wama.common.utils.volet import layout_changes
        rows = {'rows': [{'brick': sized.id, 'size': 1}, {'brick': under.id, 'size': 1}]}
        columns = {'columns': [{'brick': sized.id, 'size': 1}, {'brick': under.id, 'size': 1}]}
        base = {'slots': None, 'nests': {sized.id: rows}}
        said = {c['key']: c['names'] for c in layout_changes(
            surface, {'slots': None, 'nests': {sized.id: columns}}, base)}
        self.assertEqual({'nested': [f'{name(sized)} + {name(under)}']}, said)
        self.assertEqual([], layout_changes(surface, {'slots': None, 'nests': {sized.id: rows}}, base))
        said = {c['key']: c['names'] for c in layout_changes(surface, {'slots': None, 'nests': {}}, base)}
        self.assertEqual({'unnested': [f'{name(sized)} + {name(under)}']}, said)
        shown = self.client.get(reverse('common:page_layouts_catalog')).content.decode()
        self.assertIn('data-f-redimensionnées="', shown)
        self.assertIn('data-f-épinglées="', shown)

    def test_a_proposed_layout_becomes_the_default_once_an_administrator_validates_it(self):
        """2026-12-06 (Fabien: by PAGE, any account proposes, an administrator validates — named
        « agencement » the same day, `WAMA_VOLETS §3-ter`) — the layout an account gave a page is
        proposed through
        the common promotion route; validated, it is the page's default for whoever has not arranged
        it, never over a page someone arranged, and « Par défaut » brings it back."""
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        from wama.accounts.permissions import set_account_tier
        from wama.common.services.access_requests import pending_promotion
        from wama.common.services.page_layouts import cards, mine, promote
        from wama.common.utils.volet import arranged_pages, layout_home, reset_layout
        from wama.tool_api import (TOOL_REGISTRY, add_page_brick, propose_page_layout,
                                   remove_page_brick)
        users = get_user_model().objects
        author, other, arranger, admin = (users.create_user(f'iface-{n}', password='x')
                                          for n in ('author', 'other', 'arranger', 'admin'))
        set_account_tier(admin, 'admin')
        page, key = self._placeable()
        add_page_brick(author, page, key)
        first = layout_home(page, arranger)['declaration'].slots[0]
        remove_page_brick(arranger, page, first.id)

        self.client.force_login(other)
        self.client.post(reverse('common:page_layout_propose'), {'page': page})
        self.assertIsNone(mine(other, page), 'nothing arranged, nothing to propose')
        self.assertIs(TOOL_REGISTRY['propose_page_layout'], propose_page_layout)
        self.assertIn('error', propose_page_layout(other, page))
        self.client.force_login(author)
        self.assertEqual(302, self.client.post(reverse('common:page_layout_propose'),
                                               {'page': page}).status_code)
        row = mine(author, page)
        self.assertEqual((author.pk, [key]), (row.owner_id, row.layout['added']))
        self.assertIsNotNone(pending_promotion(row))
        tile, = [t for t in cards(author) if t['page'] == page]
        self.assertEqual(('arranged', row.pk, True), (tile['tile'], tile['pk'], tile['promotion_pending']),
                         'ONE tile: the arranged page and the row drawn from it')
        self.assertEqual([], layout_home(page, other)['layout']()['added'], 'not before validation')
        self.assertEqual(404, self.client.post(reverse('common:page_layout_propose'),
                                               {'page': '9-no'}).status_code)

        promote(admin, row.pk)
        row.refresh_from_db()
        self.assertIsNone(row.owner_id)
        given = layout_home(page, other)['layout']()
        self.assertEqual(([key], False, row.pk), (given['added'], given['stored'], given['validated']))
        kept = layout_home(page, arranger)['layout']()
        self.assertEqual(([], [first.id]), (kept['added'], kept['removed']), 'never overwritten')
        self.assertEqual([], arranged_pages(author), 'its layout IS the default now')
        reset_layout(arranger, page)
        self.assertEqual([key], layout_home(page, arranger)['layout']()['added'])
        self.assertEqual([], layout_home(SIDE_PAGE, other)['layout']()['added'],
                         'one page, not its neighbours')

    def test_the_layouts_page_shows_what_is_validated_and_warns_who_arranged_the_page(self):
        """2026-12-06 — the agencements are a family of Mon atelier: an administrator sees, on
        their page, the one asked of them and what it changes; validated through the request, the
        accounts whose own layout of the page comes first are WARNED, and a layout that changes
        nothing (the padlock opened and closed) lets the new default through. The padlock banner
        proposes in JSON, staying on the page. Shared, an agencement is ADOPTED by who receives it
        (Fabien, 2026-12-06), what it replaces said first; a newer validated one serves, the older
        is said replaced."""
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        from wama.accounts.permissions import set_account_tier
        from wama.common.models import Notification
        from wama.common.services.access_requests import answer_promotion, pending_promotion
        from wama.common.services.page_layouts import cards, mine
        from wama.common.surfaces import BRICKS
        from wama.common.utils.user_settings import save_user_app_settings
        from wama.common.utils.volet import layout_home
        from wama.tool_api import (TOOL_REGISTRY, add_page_brick, adopt_page_layout,
                                   list_page_layouts, remove_page_brick, share_page_layout)
        users = get_user_model().objects
        author, member, arranger, idle, admin = (
            users.create_user(f'iface2-{n}', password='x')
            for n in ('author', 'member', 'arranger', 'idle', 'admin'))
        set_account_tier(admin, 'admin')
        page, key = self._placeable()
        add_page_brick(author, page, key)
        home = layout_home(page, arranger)
        remove_page_brick(arranger, page, home['declaration'].slots[0].id)
        save_user_app_settings(idle, home['app'], {home['setting']: {'slots': None, 'frozen': True}})

        propose = reverse('common:page_layout_propose')
        self.client.force_login(member)
        answer = self.client.post(propose, {'page': page}, HTTP_ACCEPT='application/json')
        self.assertEqual(400, answer.status_code)
        self.assertIn('error', answer.json())
        self.assertIn(propose.encode(), self._open_page().content, 'the banner gets its route')
        self.client.force_login(author)
        answer = self.client.post(propose, {'page': page}, HTTP_ACCEPT='application/json')
        self.assertTrue(answer.json()['ok'])
        row = mine(author, page)

        catalog = reverse('common:page_layouts_catalog')
        manage = reverse('common:registry_gestures', args=['page_layouts'])
        marker = f'data-pk="{row.pk}" data-page="{page}"'.encode()
        self.client.force_login(member)
        self.assertNotIn(marker, self.client.get(catalog).content, 'a private one stays private')
        self.client.force_login(author)
        self.assertEqual(403, self.client.post(manage, {'action': 'promote', 'pk': row.pk},
                                               content_type='application/json').status_code)
        self.client.force_login(admin)
        served = self.client.get(catalog).content.decode()
        self.assertIn(marker.decode(), served)
        start = served.index(marker.decode())
        self.assertIn(f'data-f-ajoutées="{BRICKS[key].name}"', served[start - 300:start + 900])
        self.assertIn('data-owned-gesture="promote"', served)   # le geste commun (2026-12-08)

        answer_promotion(admin, pending_promotion(row), True)
        row.refresh_from_db()
        self.assertIsNone(row.owner_id)
        warned = set(Notification.objects.filter(kind='page_layout_validated')
                     .values_list('recipient__username', flat=True))
        self.assertEqual({arranger.username}, warned)
        given = layout_home(page, idle)['layout']()
        self.assertEqual((row.pk, [key]), (given.get('validated'), given['added']),
                         'a layout that changes nothing lets the default through')
        self.assertTrue(layout_home(page, arranger)['layout']()['stored'])

        # Shared, then ADOPTED: the page of who receives it takes it, what it replaces said first.
        removed_by_arranger = layout_home(page, arranger)['layout']()['removed']
        from wama.common.services.sharing import scope_choices
        self.assertIs(TOOL_REGISTRY['share_page_layout'], share_page_layout)
        self.assertIsNone(mine(arranger, page), 'no row until the page leaves the account')
        wide = next(o['value'] for o in scope_choices(arranger) if o['value'] != 'private')
        self.assertNotIn('error', share_page_layout(arranger, page, wide))
        own = mine(arranger, page)
        self.assertEqual(removed_by_arranger, own.layout['removed'], 'what the page shows is shared')
        # The page shares through the COMMON modal (D1, 2026-12-07): its row is first drawn from what
        # the page shows (`prepare_share`), then the modal opens on it.
        self.client.force_login(arranger)
        served = self.client.get(catalog).content.decode()
        self.assertIn(f'data-share-prepare="{manage}" data-share-key="{page}"', served)
        drawn = self.client.post(manage, {'action': 'prepare_share', 'key': page},
                                 content_type='application/json')
        self.assertEqual(own.pk, drawn.json()['pk'])
        self.assertEqual(200, self.client.get(reverse('common:api_partage',
                                                      args=['page_layouts', 'element', own.pk])).status_code)
        tiles = {t['tile']: t for t in cards(member) if t['page'] == page}
        self.assertEqual({'shared', 'system'}, set(tiles))
        self.assertEqual(('Partagé avec moi', True), (tiles['shared']['group'], tiles['shared']['can_adopt']))
        self.assertTrue(tiles['system']['serving'], 'the validated one serves as the default')
        self.assertIs(TOOL_REGISTRY['adopt_page_layout'], adopt_page_layout)
        self.assertIn(own.pk, [a['layout'] for a in list_page_layouts(member)['layouts']])
        self.client.force_login(member)
        answer = self.client.post(reverse('common:page_layout_adopt'), {'pk': own.pk},
                                  HTTP_ACCEPT='application/json')
        self.assertTrue(answer.json()['ok'])
        given = layout_home(page, member)['layout']()
        self.assertEqual((removed_by_arranger, own.pk, False),
                         (given['removed'], given.get('chosen'), given.get('stored', False)))
        shared_tile = next(t for t in cards(member) if t['tile'] == 'shared')
        self.assertEqual((True, False), (shared_tile['chosen'], shared_tile['can_adopt']),
                         'a CHOICE, never a copy into the page (2026-12-08)')
        # The choice FOLLOWS its source: changed, it changes for the member ; gone, the page takes
        # back its default (WAMA_COLLABORATION §4.8, « un choix suit sa source »).
        own.layout = dict(own.layout, removed=[])
        own.save(update_fields=['layout'])
        self.assertEqual([], layout_home(page, member)['layout']()['removed'])
        from wama.common.services.page_layouts import delete as delete_layout
        delete_layout(arranger, own.pk)
        self.assertIsNone(layout_home(page, member)['layout']().get('chosen'))
        self.client.force_login(idle)
        self.assertEqual(404, self.client.post(reverse('common:page_layout_adopt'), {'pk': row.pk + 999},
                                               HTTP_ACCEPT='application/json').status_code)
        # A newer validated agencement serves; the older one is said REPLACED, never « Par défaut ».
        from wama.common.services.page_layouts import promote, propose
        newer, _grant = propose(arranger, page)
        promote(admin, newer.pk)
        system = {t['pk']: t for t in cards(idle) if t['tile'] == 'system' and t['page'] == page}
        self.assertEqual((True, False), (system[newer.pk]['serving'], system[row.pk]['serving']))
        self.assertTrue(system[row.pk]['replaced'])
        # « Adopter » the default of a page the account has not arranged would change nothing.
        offered = {t['pk']: t['can_adopt'] for t in cards(admin) if t['tile'] == 'system'
                   and t['page'] == page}
        self.assertEqual({newer.pk: False, row.pk: True}, offered)
        remove_page_brick(idle, page, layout_home(page, idle)['declaration'].slots[-1].id)
        self.assertTrue(next(t for t in cards(idle) if t['pk'] == newer.pk)['can_adopt'],
                        'over a page arranged otherwise, the default is adopted')

    def test_the_layout_validated_last_serves_and_the_padlock_banner_reaches_it(self):
        """2026-12-06 (revérification, a reviewer with a fresh context) — the default is the
        agencement validated LAST (the promotion dates the row), not the one proposed last; a family
        hook that fails does not undo a validation; the default itself is never proposed; a layout
        saved without changing the default is not kept; « Par défaut » of the padlock banner reaches
        a validated agencement (`reset_to`, the reset answering JSON)."""
        import json
        from unittest import mock

        from django.contrib.auth import get_user_model
        from django.urls import reverse

        from wama.accounts.permissions import set_account_tier
        from wama.common.services.page_layouts import mine, promote, propose
        from wama.common.utils.volet import layout_home, reset_to
        from wama.tool_api import add_page_brick, remove_page_brick
        users = get_user_model().objects
        first, second, plain, admin = (users.create_user(f'iface3-{n}', password='x')
                                       for n in ('first', 'second', 'plain', 'admin'))
        set_account_tier(admin, 'admin')
        page, key = self._placeable()
        declared = layout_home(page)['declaration']
        add_page_brick(first, page, key)
        propose(first, page)
        remove_page_brick(second, page, declared.slots[0].id)
        propose(second, page)
        one, two = mine(first, page), mine(second, page)
        with mock.patch('wama.common.services.page_layouts.after_promotion',
                        side_effect=RuntimeError('probe')):
            promote(admin, two.pk)
        two.refresh_from_db()
        self.assertIsNone(two.owner_id, 'a failing hook does not undo the validation')
        promote(admin, one.pk)
        self.assertEqual(one.pk, layout_home(page, plain)['layout']().get('validated'),
                         'validated last, served — whatever the order of the proposals')

        save = reverse('common:surface_layout', args=page.split('.', 1))
        served = {k: v for k, v in layout_home(page, plain)['layout']().items()
                  if k not in ('stored', 'validated')}
        self.client.force_login(plain)
        self.client.post(save, json.dumps({**served, 'frozen': False}),
                         content_type='application/json')
        self.assertTrue(layout_home(page, plain)['layout']()['stored'], 'an open padlock is kept')
        answer = self.client.post(reverse('common:page_layout_propose'), {'page': page},
                                  HTTP_ACCEPT='application/json')
        self.assertEqual(400, answer.status_code, 'the default itself is not proposed')
        self.assertIsNone(mine(plain, page))
        self.client.post(save, json.dumps({**served, 'frozen': True}),
                         content_type='application/json')
        self.assertFalse(layout_home(page, plain)['layout']()['stored'],
                         'frozen again without a change: the account follows the default')

        self.assertIsNone(reset_to(SIDE_PAGE, layout_home(SIDE_PAGE)['declaration'],
                                   layout_home(SIDE_PAGE, plain)['layout']()))
        kept = layout_home(page, second)['layout']()
        self.assertTrue(kept['stored'])
        self.assertIsNotNone(reset_to(page, declared, kept))
        self.client.force_login(second)
        answer = self.client.post(reverse('common:brick_layouts_reset'), {'page': page},
                                  HTTP_ACCEPT='application/json')
        self.assertEqual({'ok': True}, answer.json())
        self.assertEqual(one.pk, layout_home(page, second)['layout']().get('validated'))

    def test_the_keys_of_an_account_are_judged_with_the_bricks_it_added(self):
        """2026-12-05 (step ⑤, the rest of the revérification) — a key the account gives to an
        action, on a page where it ADDED a brick: adding judges the account's keys (`Surface.fit`),
        and a key set AFTER the brick was added is reported on that page (`account_conflicts`).
        No brick of the registry that a page can receive takes a page key today (the timeline's
        is tied to an option an added slot never has): a probe brick, registered for the test,
        takes one."""
        from unittest import mock

        from wama.common.surfaces import BRICKS, SURFACES, Shortcut, UIBrick, load_all
        from wama.common.utils.user_keys import account_conflicts, save_user_keys, user_keymap
        from wama.tool_api import add_page_brick
        load_all()
        probe = UIBrick(key='probe_keys', name='Sonde', description='Une action à une touche.',
                        fits_edits=True, size=(6, 2),
                        shortcuts=(Shortcut(('KeyJ',), 'sonder', scope='page', names=('probe',)),))
        with mock.patch.dict(BRICKS, {probe.key: probe}):
            case = next(((page, found, sorted(taken)[0]) for page, found in SURFACES.items()
                         if not found.fit(probe.key)[1]
                         for taken in [{k for s in found.slots if s.brick in BRICKS
                                        for sc in found.shortcuts_of(s.brick)
                                        if sc.scope == 'page' and not sc.follows and not sc.option
                                        for k in sc.keys} - {'KeyJ'}] if taken), None)
            self.assertTrue(case, 'no page that edits and takes a page key')
            page, found, clash = case
            mine = {probe.key: {'probe': [clash]}}
            self.assertIn('touche', found.fit(probe.key, (), mine)[1])
            self.assertEqual([f'added-{probe.key}'], add_page_brick(self.account, page, probe.key).get('placed'))
            self.assertEqual([], save_user_keys(self.account, probe.key, {'probe': [clash]}))
            keys = user_keymap(self.account)
            self.assertEqual(mine, keys)
            said = [p for p in account_conflicts(keys, self.account).get(probe.key, {}).get(clash, [])
                    if found.label in p]
            self.assertTrue(said, account_conflicts(keys, self.account))
            self.assertFalse(account_conflicts(keys).get(probe.key),
                             'without the account, the page is read as it declares itself')

    def test_the_palette_sorts_the_bricks_from_the_registry_and_the_page(self):
        """`WamaBrickPalette.groups` in V8, on the SERVED file: no list of its own."""
        import json
        from pathlib import Path

        from django.conf import settings
        from py_mini_racer import MiniRacer
        engine = MiniRacer()
        engine.eval('var window = {};' + (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                                          / 'wama-brick-palette.js').read_text(encoding='utf-8'))
        got = json.loads(engine.eval("""(function () {
            var add = function (key) { return { slot: { id: 'added-' + key, w: 6, h: 4 } }; };
            var rows = [{ key: 'a', name: 'A', add: null, reason: 'here' },
                        { key: 'b', name: 'B', add: null, reason: 'here' },
                        { key: 'c', name: 'C', add: add('c'), reason: '' },
                        { key: 'd', name: 'D', add: add('d'), reason: '' },
                        { key: 'e', name: 'E', add: add('e'), reason: '' },
                        { key: 'f', name: 'F', add: null, reason: 'why not' }];
            var onPage = [{ id: 'one', brick: 'a', title: 'A one' }, { id: 'two', brick: 'a', title: 'A two', removed: true },
                          { id: 'x', brick: 'b', title: 'B', removed: true }, { id: 'top', brick: '', title: 'Head' },
                          { id: 'added-d', brick: 'd', title: 'D', added: true },
                          { id: 'added-e', brick: 'e', title: 'E', added: true, removed: true }];
            var g = window.WamaBrickPalette.groups(rows, onPage), out = {};
            Object.keys(g).forEach(function (k) { out[k] = g[k].map(function (i) { return i.id || i.name; }); });
            return JSON.stringify(out);
        })()"""))
        self.assertEqual({'back': ['two', 'x'], 'add': ['added-c', 'added-e'],
                          'here': ['one', 'top', 'added-d'], 'not': ['F']}, got)

    def test_every_page_has_its_own_key_and_every_name_of_a_page_finds_it(self):
        """2026-12-30 (porting of the pages, step 1) — the key was the namespace of the route : every page
        under `/common/` shared ONE layout, so arranging the licences would have arranged the skills. One key
        per page, on every page the menus open : an application keeps its name (its kept layouts are still its
        own), and the key the assistant knows a page by (`open_page`, where the account is) finds the same
        page. A name no page answers to keeps nothing."""
        from django.urls import resolve

        from wama.common.app_registry import APP_CATALOG
        from wama.common.services.navigation import navigable_pages
        from wama.common.utils.volet import page_key, page_key_of, page_named, view_of
        from wama.tool_api import arrange_page_brick, get_page_bricks
        request, seen = RequestFactory().get('/'), {}
        for page in navigable_pages(self.account):
            if page['menu'] == 'home':
                continue                            # presentations and reports : outside the frame of WAMA
            with self.subTest(page=page['key']):
                request.resolver_match = match = resolve(page['url'])
                key = page_key(request)
                self.assertTrue(key, 'a page without a key keeps no layout')
                self.assertEqual(key, page_named(page['key']))
                self.assertEqual(key, page_named(key))
                self.assertEqual(match.view_name, view_of(key))
                self.assertIn(seen.setdefault(key, match.view_name), (match.view_name,), 'one key, one page')
        self.assertGreater(len(seen), 40)
        self.assertLessEqual({*APP_CATALOG, 'cam_analyzer', 'model_manager', SIDE_PAGE}, set(seen))
        self.assertEqual('home', page_key_of('home'))
        for nobody in ('', 'common', 'common-', 'common-nowhere', 'nowhere', 'scene:nowhere', '9-no'):
            self.assertEqual('', page_named(nobody), nobody)
            self.assertIn('error', get_page_bricks(self.account, nobody), nobody)
            self.assertIn('error', arrange_page_brick(self.account, nobody, 'collapse', 'settings'), nobody)
        self.assertEqual(404, self._post('common', {}).status_code)

    def test_two_pages_of_one_namespace_are_arranged_apart(self):
        from django.urls import reverse

        from wama.common.models import PageLayout
        from wama.common.services.page_layouts import adopt, cards
        from wama.common.utils.volet import choice_of, layout_home, layout_of, page_identity
        from wama.tool_api import remove_page_brick, reset_page_layout, share_page_layout
        self.assertEqual(['settings'], remove_page_brick(self.account, 'licenses', 'settings')['removed'])
        self.assertEqual(['settings'], layout_of(self.account, 'common-licenses_catalog')['removed'])
        for sister in ('common-skills_catalog', SIDE_PAGE):
            self.assertFalse(layout_of(self.account, sister)['stored'], sister)
        # « Agencements » names the page as the menu does, and opens it.
        tile, = [t for t in cards(self.account) if t['page'] == 'common-licenses_catalog']
        self.assertEqual(('Licences', 'Page commune', 'WAMA', reverse('common:licenses_catalog')),
                         (tile['label'], tile['nature'], tile['app_label'], tile['url']))
        shown = self.client.get(reverse('common:page_layouts_catalog')).content.decode()
        self.assertIn('data-f-nature="Page commune"', shown)
        natures = {page: page_identity(layout_home(page))['nature']
                   for page in ('transcriber', 'transcriber.correct', 'cam_analyzer', 'common-scene')}
        self.assertEqual({'transcriber': "Page d'app", 'transcriber.correct': "Page d'édition",
                          'cam_analyzer': "Page d'app", 'common-scene': 'Page commune'}, natures)
        self.assertEqual('Constellation', page_identity(layout_home('common-scene'))['label'])
        # Shared, chosen, reset by the name the assistant knows : kept under the key of the page, else the page
        # would never show the one, nor leave the other.
        shared = share_page_layout(self.account, 'licenses', 'private')['layout']
        self.assertEqual('common-licenses_catalog', PageLayout.objects.get(pk=shared).page)
        adopt(self.account, shared)
        self.assertEqual(shared, choice_of(self.account, layout_home('licenses')))
        reset_page_layout(self.account, 'licenses')
        self.assertIsNone(choice_of(self.account, layout_home('licenses')))
        self.assertFalse(layout_of(self.account, 'common-licenses_catalog')['stored'])

    def test_a_page_with_its_own_layout_does_not_get_this_one(self):
        from django.urls import NoReverseMatch, reverse
        self.assertFalse(volet(arrangeable=False)['arrangeable'])
        self.assertTrue(volet()['arrangeable'] and VOLET_DEFAUT['arrangeable'])
        try:
            path = reverse('wama_lab:cam_analyzer:index')
        except NoReverseMatch:
            self.skipTest('cam_analyzer non installé')
        page = self.client.get(path)
        if page.status_code != 200:
            self.skipTest(f'cam_analyzer inaccessible (HTTP {page.status_code})')
        self.assertFalse(page.context['volet']['arrangeable'])
        self.assertNotContains(page, self.PANEL_JS)

    def test_the_panel_module_and_the_layout_parse_under_v8(self):
        from pathlib import Path

        from django.conf import settings
        from py_mini_racer import MiniRacer
        served = Path(settings.BASE_DIR) / 'staticfiles'
        for path in (self.PANEL_JS, 'common/js/wama-brick-layout.js', 'common/js/wama-brick-palette.js'):
            MiniRacer().eval('(function(){' + (served / path).read_text(encoding='utf-8') + '})')

    def test_a_withdrawn_panel_stays_in_the_document_and_comes_back_at_its_rank(self):
        from pathlib import Path

        from django.conf import settings
        engine = (Path(settings.BASE_DIR) / 'staticfiles' / 'common' / 'js'
                  / 'wama-brick-layout.js').read_text(encoding='utf-8')
        self.assertIn('setShown: setShown', engine)
        # Garé, jamais détaché : l'inspecteur le retrouve par `getElementById` pour le remontrer.
        self.assertIn('parking.appendChild(el);', engine)
        self.assertIn('at.y = backAt(key, place);', engine)
        # Le volet seul : la grille du centre est facultative, la colonne suffit.
        self.assertIn('var grid = root ? global.GridStack.init(', engine)
        self.assertIn('opts.frameHost ||', engine)

    def test_a_panel_opens_in_another_window_and_keeps_working(self):
        """Un panneau DANS UNE AUTRE FENÊTRE (2026-10-28, `WAMA_DATA_WORLD §8.2 ⑤`) : déplacé, pas
        recréé ; les gestes faits dans la fenêtre rejoués sur la page, sauf une frappe de champ ; la
        page retrouve par son identifiant ce qui est parti ; fermée, la fenêtre le rend à sa place.
        Les gestes eux-mêmes : `common.panel_layout` (fenêtre ouverte, relais, retour au rang)."""
        from pathlib import Path

        from django.conf import settings
        served = Path(settings.BASE_DIR) / 'staticfiles' / 'common'
        engine = (served / 'js' / 'wama-brick-layout.js').read_text(encoding='utf-8')
        sheet = (served / 'css' / 'wama-surface.css').read_text(encoding='utf-8')
        # Le menu de l'épingle et les fenêtres sont communs à tout moteur (`WamaLayout.edges`,
        # `WamaLayout.windows`, 2026-12-15) : le moteur ne fait que sortir le panneau et l'y remettre.
        common = (served / 'js' / 'wama-layout.js').read_text(encoding='utf-8')
        self.assertIn("libelle: 'Dans une autre fenêtre'", common)
        # Une brique ou un VOLET (2026-12-25) : le même gestionnaire, deux tenues.
        self.assertIn('openWindow: openWindowGesture,', engine)
        self.assertEqual(engine.count('Layout.windows('), 2)
        self.assertIn('elementOf: containerEl, labelOf: labelOf, lift: lift, bringBack: bringBack,', engine)
        for gone in ('function popup(', 'function relay(', 'document.getElementById = function',
                     'Object.keys(windows)'):
            self.assertNotIn(gone, engine, 'une seule maison pour les fenêtres')
        # Ni rappel ni appel d'une fonction du moteur qui n'existe plus (vécu : `forEach(closeWindow)`
        # restait dans « Disposition par défaut ») : seules les clés de l'objet rendu les nomment.
        import re
        self.assertEqual([], re.findall(r"[^.\w'](?:open|close)Window\b(?!:)", engine))
        self.assertIn('windows.closeAll();', engine)
        self.assertIn('away: windows.keys().concat(sideWindows.keys()),', engine)
        self.assertIn('doc.body.appendChild(el);', common, 'déplacé, jamais recréé')
        # Une frappe que garde l'élément qui a le focus lui reste : la règle du clavier commun.
        self.assertIn("global.WamaKeys.focusKeeps(e.target, e)) return;", common)
        self.assertIn('document.body.dispatchEvent(new Kind(type, e));', common)
        self.assertIn('document.getElementById = function (id)', common)
        # Le trajet de la fenêtre est UN geste (`popup().carry`) : poser l'élément, relayer ses gestes, le reprendre à la fermeture.
        self.assertIn("opened.carry(el, function () { close(key); });", common)
        self.assertIn("win.addEventListener('pagehide', onClose);", common)
        palette = (served / 'js' / 'wama-brick-palette.js').read_text(encoding='utf-8')
        # Depuis le 2026-12-25 la palette est une brique : sa fenêtre est celle de toute brique.
        self.assertNotIn('popup(', palette)
        self.assertNotIn('wama-palette-docked', palette)
        self.assertIn('if (!host.docked(key) && w.place) host.bringBack(key, w.place);', common)
        # La fenêtre a l'allure de WAMA : la barre, le panneau qui l'occupe, ses menus de page absents.
        for rule in ('body.wama-panel-window {', '.wama-window-bar {',
                     'body.wama-panel-window .wama-brick-dock'):
            self.assertIn(rule, sheet)


class CentreBricksTest(TestCase):
    """Le CENTRE d'une page d'app en briques (2026-10-28, `WAMA_VOLETS §3-ter` étape ④) : la card
    d'entrée, la progression, la barre de la file et la file sont des briques de la même
    disposition que le volet, gardée par compte et par page.

    Ce qui est exigé : les briques se déclarent au serveur, un jeu par domaine pour une app à
    onglets ; les pièces COMMUNES les marquent, donc toute page qui rend la file les a, sans rien
    écrire ; une marque ne désigne jamais qu'un emplacement déclaré ; la carte du Studio et une
    barre montrée hors d'une file ne sont pas des briques ; la règle des surfaces valide aussi
    leurs places. Les gestes : `common.centre_layout`."""

    KINDS = ['entry_card', 'global_progress', 'toolbar', 'queue']

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model
        cls.account = get_user_model().objects.create_superuser(
            username='centre_bricks', email='centre-bricks@test.local', password='x')

    def setUp(self):
        from wama.common.utils.user_settings import clear_user_app_settings
        from wama.common.utils.volet import LAYOUT_SETTING
        clear_user_app_settings(self.account, 'describer', [LAYOUT_SETTING])
        self.client.force_login(self.account)

    @staticmethod
    def _apps():
        """Les apps en place qui ont une page d'index (les jumelles du bac à sable mises à part)."""
        from django.apps import apps
        from django.urls import NoReverseMatch, reverse
        out = []
        for cfg in apps.get_app_configs():
            if not cfg.name.startswith('wama.') or cfg.label.rsplit('_', 1)[-1].isdigit():
                continue
            try:
                out.append((cfg.label, reverse(f'{cfg.label}:index')))
            except NoReverseMatch:
                continue
        return out

    def test_the_centre_of_a_page_contains_what_the_page_says(self):
        """2026-12-30 (porting of the pages, step 1) — every page was given the four bricks of a queue. The
        central zone CONTAINS what the page declares : a queue page its queue, a page of the menu what its
        entry says (`register_account_page(centre=…)`), any other nothing. And every page of the menus, opened,
        marks only bricks it declares, and marks each of them, in the order it says : a mark without a slot is not
        arranged, a slot without a mark is a brick the assistant would move without it being there, and the engine
        without a screen stacks them in the declared order.

        2026-12-30 (step 2) — and a CATALOGUE leaves no part out (Fabien, 2026-12-26 : « une brique par partie ») :
        what a page draws beside its bricks falls under their grid as soon as it is arranged."""
        import re

        from django.urls import reverse
        from lxml import html as parser

        from wama.common.app_registry import APP_CATALOG, account_pages, register_account_page
        from wama.common.utils.volet import (CATALOG_BRICKS, CENTRE_BRICKS, QUEUE_BRICKS, catalog_bricks,
                                             centre_kinds, left_slots, page_key_of, tool_slots)
        self.assertEqual(self.KINDS, list(QUEUE_BRICKS))
        for app in APP_CATALOG:
            self.assertEqual(QUEUE_BRICKS, centre_kinds(app), app)
        for page in ('', 'cam_analyzer', 'common-scene', 'nowhere'):
            self.assertEqual((), centre_kinds(page), page)
        for wrong in ({'centre': ('item_preview',)}, {'panel': ('catalog_grid',)}, {'centre': ('api_token',)}):
            with self.assertRaises(ValueError):
                register_account_page('probe', section='mine', label='x', icon='x', access='account', url_name='x', **wrong)
        mark, left = re.compile(r'data-wama-brick="(\w+)"'), {slot.kind for slot in left_slots()}
        opened, declaring, catalogues, tools = 0, 0, 0, 0
        for page in account_pages():
            key = page_key_of(page['url_name'])
            if key in APP_CATALOG:
                continue
            with self.subTest(page=key):
                self.assertEqual(page['centre'], centre_kinds(key))
                self.assertLessEqual(set(page['centre']), {kind for kind, _h in CENTRE_BRICKS})
                response = self.client.get(reverse(page['url_name']))
                self.assertEqual(200, response.status_code)
                text = response.content.decode()
                # What its right panel adds under the element (2026-12-31) is marked as what its centre contains is.
                self.assertEqual([*page['centre'], *(slot.kind for slot in tool_slots(key))],
                                 [kind for kind in mark.findall(text) if kind not in left])
                tools += len(page['panel'])
                opened += 1
                declaring += bool(page['centre'])
                if 'catalog_grid' in page['centre']:
                    # 2026-12-30 (step 3), Fabien : the pages of lists and registries follow ONE form, only the
                    # source of the data changes — the common template, its parts in its order, one bar, one grid.
                    self.assertIn('common/catalog_page.html', [t.name for t in response.templates])
                    more = [kind for kind in page['centre'] if kind not in CATALOG_BRICKS]
                    self.assertEqual(catalog_bricks(*more), page['centre'])
                    wrap = parser.fromstring(text).xpath('//div[contains(@class, "wama-cat-wrap")]')
                    self.assertEqual(1, len(wrap))
                    beside = [part.get('id') or part.get('class') or part.tag for part in wrap[0]
                              if isinstance(part.tag, str) and not part.get('data-wama-brick')]
                    self.assertEqual([], beside, 'a part of the page that is no brick')
                    self.assertEqual(1, text.count('class="wama-filter-empty"'), 'a search that finds nothing says so')
                    catalogues += 1
        self.assertGreater(opened, 30)
        self.assertGreater(tools, 5)
        self.assertGreaterEqual(catalogues, 32, 'the catalogues ported by steps 2 and 3')
        self.assertGreaterEqual(declaring, 1, 'a page that declares its centre : else nothing is measured')

    def _ways_in(self):
        """`{route: (what to open, who opens it)}` — one real element for every page a menu does not list."""
        import json
        import tempfile
        from pathlib import Path
        from unittest import mock

        from django.contrib.auth import get_user_model
        from wama.accounts.role_requests import request_role
        from wama.common.models import Conversation, ObjectGrant, Project, PromptSkill
        from wama.common.services import binders
        plain = get_user_model().objects.create_user('opened_plain', password='x')
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        (Path(root.name) / 'codegen_a.json').write_text(json.dumps(
            {'role': 'codegen', 'status': 'PENDING_HUMAN_VALIDATION', 'app': 'probe_01', 'code': 'x = 1'}), encoding='utf-8')
        found = {'account': plain, 'tiles': [], 'count': 0, 'reserved': 0, 'waiting': 0}
        for patch in (mock.patch('wama.common.services.backend_proposals.outputs_dir', return_value=Path(root.name)),
                      mock.patch('wama.accounts.closure_review.board', return_value=found)):
            patch.start()
            self.addCleanup(patch.stop)
        skill = PromptSkill.objects.create(owner=plain, name='opened')
        asked = ObjectGrant.objects.create(object_type=PromptSkill._meta.label, object_id=skill.pk, beneficiary=plain,
                                           granted_by=plain, level=ObjectGrant.LEVEL_SYSTEM,
                                           state=ObjectGrant.STATE_REQUESTED)
        return {
            'home': [], 'common:doc_read': ['roadmap'], 'common:role_output': ['codegen_a.json'],
            'common:discussion_read': [Conversation.objects.create(user=self.account, title='opened').pk],
            'common:project': [Project.objects.create(name='Opened', code='opened').pk],
            'common:access_request': [asked.pk],
            'common:binder': [binders.create(self.account, 'Opened').pk],
            'common:scene': ['licenses'],
            'accounts:user-page': [plain.pk], 'accounts:user-edit': [],
            'accounts:app-access-page': [request_role(plain, 'recherche').pk],
            'accounts:account-review': [plain.pk], 'accounts:user-constellation': [],
        }

    def test_a_page_no_menu_lists_is_made_of_bricks_too(self):
        """2026-12-30 (step ④) — the pages one OPENS from another one (a document, a binder, a request, the review of
        an account), the home page and the scenes declare what their central zone contains like a page of the menus :
        every one is opened here on a real element, marks what it declares and nothing else, in the order it says ;
        nothing of it stays beside its bricks ; and it says where it comes from. A route that joins the
        declaration without a way in fails here."""
        import re

        from django.contrib.auth import get_user_model
        from django.test import Client
        from django.urls import reverse
        from lxml import html as parser

        from wama.common.app_registry import account_page_of, account_pages, opened_pages, register_opened_page
        from wama.common.utils.volet import centre_kinds, left_slots, page_bricks, page_key_of, tool_slots
        ways, left = self._ways_in(), {slot.kind for slot in left_slots()}
        self.assertEqual({page['url_name'] for page in opened_pages()}, set(ways))
        self.assertEqual(set(), {page['url_name'] for page in opened_pages()} & {p['url_name'] for p in account_pages()})
        with self.assertRaises(ValueError):
            register_opened_page('probe', label='x', access='account', centre=('item_preview',))
        with self.assertRaises(ValueError):
            register_opened_page('probe', label='x', access='everybody')
        member, visitor = Client(), Client()
        member.force_login(get_user_model().objects.get(username='opened_plain'))
        for page in opened_pages():
            route = page['url_name']
            with self.subTest(page=route):
                response = self.client.get(reverse(route, args=ways[route]))
                self.assertEqual(200, response.status_code)
                # What it says it requires is what its view requires (a view may refuse an element besides : 404).
                turned_away = [who.get(reverse(route, args=ways[route])).status_code in (302, 403) for who in (visitor, member)]
                self.assertEqual({'public': [False, False], 'account': [True, False], 'admin': [True, True]}[page['access']], turned_away)
                text = response.content.decode()
                shown = [k for k in re.findall(r'data-wama-brick="(\w+)"', text) if k not in left]
                # A sheet with nothing to say is not drawn (a binder that stands for no project).
                bare = {'common:binder': {'record_sheet'}}.get(route, set())
                key = page_key_of(route)
                self.assertEqual([*(k for k in page['centre'] if k not in bare), *(s.kind for s in tool_slots(key))], shown)
                self.assertEqual(page['centre'], centre_kinds(key))
                self.assertLessEqual(set(page['centre']), {b['key'] for b in page_bricks(key)['bricks']})
                self.assertEqual(key, response.context['panel_layout']()['page'])
                document = parser.fromstring(text)
                for wrap in document.xpath('//div[contains(@class, "wama-cat-wrap") or contains(@class, "wama-home")]'):
                    self.assertEqual([], [part.get('id') or part.get('class') or part.tag for part in wrap
                                          if isinstance(part.tag, str) and not part.get('data-wama-brick')])
                if page['parent'] and 'catalog_header' in page['centre']:
                    origin = account_page_of(page['parent'])
                    self.assertEqual(reverse(origin['url_name']),
                                     document.xpath('//nav[contains(@class, "wama-cat-trail")]//a/@href')[0])

    def test_a_part_reserved_to_some_accounts_is_not_marked_for_the_others(self):
        """2026-12-30 — the form that adds an MCP server is there for an administrator only : the page of
        another account marks everything else it declares, and the common pieces mark nothing on a page that does
        not declare them (the Profile carries the same opacity setting). What the assistant says and moves for an
        account is what that account's page marks : it offered the form to all of them."""
        import re

        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from wama.common.app_registry import account_page_of, account_pages, register_account_page
        from wama.common.utils.volet import (add_brick, arrange_brick, arrangement, centre_kinds, layout_home,
                                             page_bricks, page_key_of, remove_brick, tool_slots)
        plain = get_user_model().objects.create_user('volet_plain', password='x')
        opened = {}
        for account in (self.account, plain):
            self.client.force_login(account)
            for page in [p for p in account_pages() if p['centre'] or p['panel']]:
                key, shown = page_key_of(page['url_name']), []
                with self.subTest(page=key, account=account.username):
                    response = self.client.get(reverse(page['url_name']))
                    if response.status_code != 200:             # a page this account may not open
                        continue
                    opened[account.username] = opened.get(account.username, 0) + 1
                    text = response.content.decode()
                    declared = [*page['centre'], *(slot.kind for slot in tool_slots(key))]
                    shown = [k for k in declared if f'data-wama-brick="{k}"' in text]
                    self.assertEqual([*centre_kinds(key, account), *(s.kind for s in tool_slots(key, account))], shown)
                    self.assertEqual(account == plain and bool(page['brick_access']), len(shown) < len(declared))
                    told = [b['key'] for b in page_bricks(key, account)['bricks']]
                    self.assertEqual(shown, [k for k in declared if k in told])
                    panels = [p['id'] for p in arrangement(key, account)['panels']]
                    self.assertEqual(shown, [k for k in declared if k in panels])
        self.assertGreaterEqual(min(opened[self.account.username], opened[plain.username]), 15)
        self.assertIn('error', arrange_brick(plain, 'sources', 'move', 'catalog_addition', 'toolbar', side='bottom'))
        self.assertNotIn('error', arrange_brick(plain, 'sources', 'move', 'toolbar', 'catalog_header', side='top'))
        for gesture in (remove_brick, add_brick):
            self.assertIn('error', gesture(plain, 'sources', 'catalog_addition'))
        # A layout an administrator made, with the form in a titled group, read by the other account.
        home = layout_home('sources', self.account)
        made = arrange_brick(self.account, 'sources', 'nest', 'catalog_addition', 'toolbar', side='left')
        self.assertIn('catalog_addition', made['arrangement']['centre'])
        given = home['layout']()
        self.assertTrue(given['nests'])
        from wama.common.utils.user_settings import save_user_app_settings
        save_user_app_settings(plain, home['app'], {home['setting']: given})
        said = {**page_bricks('sources', plain), **arrangement('sources', plain)}
        self.assertNotIn('catalog_addition', str(said))
        self.assertIn('toolbar', said['arrangement']['centre'])
        self.assertNotIn('error', arrange_brick(plain, 'sources', 'move', 'toolbar', 'catalog_header', side='top'))
        for wrong in ({'toolbar': 'admin'}, {'catalog_grid': 'everyone'}):
            with self.assertRaises(ValueError):
                register_account_page('probe', section='mine', label='x', icon='x', access='account', url_name='x',
                                      centre=('catalog_grid',), brick_access=wrong)
        self.client.force_login(plain)
        found = lambda name: re.findall(r'data-wama-brick="(catalog_\w+|toolbar|brick_opacity)"',        # noqa: E731
                                        self.client.get(reverse(name)).content.decode())
        declared = account_page_of('common:sources_catalog')['centre']
        self.assertIn('catalog_addition', declared)
        self.assertEqual([kind for kind in declared if kind != 'catalog_addition'], found('common:sources_catalog'))
        self.assertIn('brick_opacity', found('common:page_layouts_catalog'))
        # The Profile carries the setting of the Layouts page, and is not that page.
        self.assertEqual(['catalog_header'], found('accounts:profile'))

    def test_the_grid_of_a_catalogue_is_written_once(self):
        """2026-12-30 — twenty-four templates copied the attributes of that container ; the piece holds them
        (`common/_catalog_grid.html`), so that marking it marks every page."""
        from pathlib import Path

        from django.conf import settings
        # The host of the detail quotes a container in its comment ; the results of cam_analyzer are a list of its
        # own, filled by its script, that borrows the look of the tiles.
        spared = {'_catalog_grid.html', '_inspector_registre.html'}
        by_hand = [page.relative_to(settings.BASE_DIR).as_posix()
                   for world in ('wama', 'wama_data', 'wama_lab')
                   for page in Path(settings.BASE_DIR, world).rglob('templates/**/*.html')
                   if page.name not in spared and 'cam_analyzer' not in page.parts
                   and 'class="wama-cat-grid' in page.read_text(encoding='utf-8')]
        self.assertEqual([], by_hand)

    def test_the_centre_bricks_are_declared_once_per_domain(self):
        from wama.common.app_registry import APP_CATALOG
        from wama.common.surfaces import BRICKS, GRID_COLUMNS
        from wama.common.utils.app_modes import APP_MODES, get_domains, has_domain_tabs
        from wama.common.utils.volet import PANEL_SLOTS, centre_slots, declaration
        self.assertEqual(self.KINDS, [s.id for s in centre_slots('describer')])
        for slot in centre_slots('describer'):
            self.assertTrue(BRICKS[slot.kind].is_page, f'{slot.kind} : une brique de page du registre')
            self.assertEqual(BRICKS[slot.kind].name, slot.title, 'son nom vient du registre, une fois')
        self.assertEqual(list(PANEL_SLOTS), list(declaration('describer').slots[:len(PANEL_SLOTS)]),
                         'le volet, puis le centre')
        tabbed = [app for app in APP_MODES if has_domain_tabs(app)]
        self.assertTrue(tabbed, 'au moins une app à onglets de domaine')
        for app in set(APP_MODES) & set(APP_CATALOG):
            slots = centre_slots(app)
            domains = [d['id'] for d in get_domains(app)] if app in tabbed else ['']
            self.assertEqual([f'{k}-{d}' if d else k for d in domains for k in self.KINDS],
                             [s.id for s in slots], app)
            for slot in slots:
                self.assertEqual(('grid', 0, GRID_COLUMNS), (slot.zone, slot.x, slot.w), slot.id)
                self.assertEqual(slot.kind != 'queue', slot.fit, f'{slot.id} : à la hauteur de son contenu')

    def test_every_zone_of_a_page_is_a_mother_brick_that_contains_what_it_carries(self):
        """2026-12-24 (`WAMA_VOLETS §3-ter`, step 4.5 ; Fabien, 2026-12-21 : « les briques mères sont les
        volets et la zone centrale »). One mother brick per zone of the layout, and none contains a brick its
        zone does not carry, nor misses one — the list is READ from the slots, never written twice. The central
        zone contains what a page may declare there (2026-12-30) : a page carries a part of it, in its order,
        and every one of its bricks is a brick of the registry with a starting height."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.surfaces import BRICKS, MOTHER_BRICKS, SIDE_ZONES
        from wama.common.utils.volet import CENTRE_BRICKS, PANEL_TOOLS, _why_not, centre_kinds, declaration
        self.assertEqual({'grid', *SIDE_ZONES}, set(MOTHER_BRICKS))
        self.assertEqual(tuple(kind for kind, _h in CENTRE_BRICKS), BRICKS[MOTHER_BRICKS['grid']].contains)
        for kind, _h in CENTRE_BRICKS:
            self.assertTrue(BRICKS[kind].is_page, kind)
        for page in APP_CATALOG:
            for zone, mother in MOTHER_BRICKS.items():
                # An OPTIONAL tab of a side panel (`dock`, the palette) is beside what the panel contains.
                carried = dict.fromkeys(s.brick or s.kind for s in declaration(page).slots
                                        if s.zone == zone and not getattr(s, 'dock', ''))
                carried.pop('', None)                    # the head block, each page's own
                # A mother INSIDE a zone (« Mes fichiers », 2026-12-28) is carried by its daughters.
                # What the right panel MAY carry besides (2026-12-31) is there on the pages that declare it.
                contains = [k for k in BRICKS[mother].contains if k not in PANEL_TOOLS and (zone != 'grid' or k in centre_kinds(page))]
                parts = [key for part in contains for key in ((part,) if part in carried else BRICKS[part].contains or (part,))]
                self.assertEqual(parts, list(carried), f'{page} : {zone}')
                self.assertTrue(BRICKS[mother].is_page)
                self.assertIn('Toujours là', _why_not(None, mother), 'nothing to add')
        self.assertLessEqual(set(PANEL_TOOLS), set(BRICKS[MOTHER_BRICKS['panel']].contains))

    def test_the_page_s_own_tools_stand_under_the_element_in_one_mother_brick(self):
        """2026-12-31 (Fabien : « "Détail de l'élément" est censé être pour un élément de la liste, pas la brique de
        gestion des modèles »). The panel of a list says the element first, under the common heading, on every page ;
        what manages the page comes under it, a brick per part, titled by the registry — together under ONE title when
        they have a mother, one frame. Arranging the page starts from that composition."""
        from django.urls import reverse
        from lxml import html as parser

        from wama.common.app_registry import account_pages
        from wama.common.surfaces import BRICKS, nest_ids
        from wama.common.utils.volet import declared_nests, layout_home, page_key_of, tool_slots
        sheets, mothers = 0, 0
        for page in account_pages():
            key = page_key_of(page['url_name'])
            if not page['panel'] and 'catalog_grid' not in page['centre']:
                continue
            with self.subTest(page=key):
                panel = parser.fromstring(self.client.get(reverse(page['url_name'])).content.decode()).get_element_by_id('wama-right-panel')
                said = lambda el: ' '.join(el.xpath('string(./*[contains(@class, "right-panel-section-title")])').split())  # noqa: E731
                order = [el.get('id') or el.get('data-wama-brick') or el.get('class')
                         for el in panel.xpath('.//*[@id="settings-section" or @id="actions-section" or @data-wama-brick]')]
                # An activity of the journal is a card : its record is the common « Infos », beside its preview.
                if 'catalog_grid' in page['centre'] and key != 'common-journal':
                    self.assertEqual("Détail de l'élément", said(panel.get_element_by_id('settings-section')))
                    self.assertEqual('settings-section', order[0])
                    sheets += 1
                tools = [slot.kind for slot in tool_slots(key)]
                marked = {el.get('data-wama-brick'): el for el in panel.xpath('.//*[@data-wama-brick]')}
                self.assertEqual(tools, list(marked))
                for kind, el in marked.items():
                    self.assertTrue(said(el).startswith(BRICKS[kind].name), (kind, said(el)))
                for mother in [k for k in page['panel'] if BRICKS[k].contains]:
                    (box,) = {marked[kind].getparent() for kind in BRICKS[mother].contains}
                    self.assertEqual(BRICKS[mother].name, said(box))
                    self.assertIn('is-mother', box.get('class'))
                    nests = declared_nests(layout_home(key, self.account)['declaration'])
                    self.assertIn((mother, list(BRICKS[mother].contains)), [(n['name'], nest_ids(n)) for n in nests.values()])
                    mothers += 1
        self.assertGreater(sheets, 25)
        self.assertGreater(mothers, 0)

    def test_the_left_panel_is_the_explorer_brick_and_every_piece_is_in_one_of_its_bricks(self):
        """2026-12-24 (`WAMA_VOLETS §3-ter`, step 4.4 ; Fabien, 2026-12-17 : each section of the explorer
        is a brick « à part entière »). The slots are what the composed brick CONTAINS, on every page — a MOTHER
        brick inside it is its daughters, and one named composition (2026-12-28, « Mes fichiers ») ; every
        piece the page renders in the explorer carries one of their marks — a section left out would stay
        behind when the panel is arranged — and what scrolls is declared."""
        import re

        from wama.common.surfaces import BRICKS, EXPLORER_BRICK, nest_ids
        from wama.common.utils.volet import declaration, declared_nests, left_slots
        slots = left_slots()
        parts = BRICKS[EXPLORER_BRICK].contains
        mothers = [key for key in parts if BRICKS[key].contains]
        sections = [key for part in parts for key in BRICKS[part].contains or (part,)]
        self.assertTrue(mothers, 'no mother brick: nothing below would measure one')
        self.assertEqual({BRICKS[key].contains[0]: (key, list(BRICKS[key].contains)) for key in mothers},
                         {head: (node['name'], nest_ids(node)) for head, node in declared_nests(declaration(SIDE_PAGE)).items()})
        # … and beside them, as a TAB of the panel, the palette of the bricks (2026-12-25).
        self.assertEqual((*sections, 'brick_palette'), tuple(s.id for s in slots))
        self.assertEqual({'brick_palette': 'left_panel'}, {s.id: s.dock for s in slots if s.dock})
        self.assertEqual({'left'}, {s.zone for s in slots})
        self.assertEqual([BRICKS[s.id].name for s in slots], [s.title for s in slots])
        self.assertEqual([0] + [s.y + s.h for s in slots[:-1]], [s.y for s in slots], 'one under the other')
        for page in (*(app for app, _path in self._apps()), SIDE_PAGE):
            self.assertEqual(list(slots), [s for s in declaration(page).slots if s.zone == 'left'], page)
        html = self.client.get(next(path for _app, path in self._apps())).content.decode()
        bar = html[html.index('id="filemanager-sidebar"'):html.index('id="wama-right-panel"')]
        self.assertIn('data-wama-panel-body', bar)
        self.assertEqual({s.kind for s in slots}, set(re.findall(r'data-wama-brick="(\w+)"', bar)))
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(bar[bar.index('>') + 1:], 'html.parser')
        # (The deposit is a WINDOW since 2026-12-28, opened by the « + » of « Temporaires » : no piece of the panel.)
        for hook in ('#filemanager-dropzone', '#fmFetchUrlForm'):
            self.assertEqual(['fmDepositModal'], [el.find_parent(class_='modal')['id'] for el in soup.select(hook)], hook)
        pieces = soup.select('[data-fm-section], [data-wama-adds="folder"], [data-wama-binders]')
        self.assertGreaterEqual(len(pieces), 6, pieces)
        for piece in pieces:
            self.assertTrue(piece.get('data-wama-brick') or piece.find_parent(attrs={'data-wama-brick': True}), piece)
        # Not arranged yet, the panel already reads as its bricks (2026-12-26): the pieces of one brick are
        # together, in the order of the bricks, and a section is titled by the name of its brick.
        shown = [re.findall(r'data-wama-brick="(\w+)"', part) for part in bar.split('class="wama-brick-part')[1:]]
        self.assertEqual([list(BRICKS[key].contains) or [key] for key in parts],
                         [list(dict.fromkeys(key for key in part if key != 'brick_palette')) for part in shown])
        # A mother says her name above her daughters, on the title the engine will take (`explorerBricks.motherTitle`).
        self.assertEqual([(key, BRICKS[key].name) for key in mothers],
                         [(el['data-wama-mother'], el.get_text().strip()) for el in soup.select('[data-wama-mother]')])
        from wama.filemanager.views import build_file_tree
        titles = [root['text'] for root in build_file_tree(self.account)]
        written = soup.select('.wama-explorer-section:not(.wama-explorer-mother)')
        titles += [title.get_text() for title in written]
        self.assertCountEqual([BRICKS[key].name for key in sections], [t.strip() for t in titles])
        # What a title offers beside the fold is DECLARED by its brick (2026-12-27, Fabien : « tout ce qui diverge
        # entre ces différentes briques ») : one « + », one icon to its page, on every section alike, and nowhere else.
        # The « + » of « Applications » asks for an access: it is there while something is left to ask (2026-12-28).
        # What each adds, and whether this account may, is declared once (`common/additions.py`, 2026-12-29).
        from wama.common.additions import offered
        may = {row['key']: row['label'] for row in offered(self.account)}
        kept = lambda key: ' · '.join(may[add] for add in BRICKS[key].adds if add in may)   # noqa: E731
        for key in sections:
            brick, offers = BRICKS[key], soup.select(f'[data-wama-brick="{key}"] > .wama-title-actions > *')
            self.assertEqual([said for said in (kept(key), *brick.page[1:]) if said], [o['title'] for o in offers], key)
            self.assertTrue(all(o['title'] == o['aria-label'] for o in offers), key)
            for link in (o['href'] for o in offers if o.name == 'a'):
                self.assertEqual(200, self.client.get(link).status_code, link)
        # … and its icon wears the colour the MENU gives that page, read where the menu declares it (Fabien, same day) —
        # a brick without a page says its own tone, one no page of its sisters wears.
        worn = {name.strip(): style for name, style in
                [(root['text'], root['a_attr']['style']) for root in build_file_tree(self.account)]
                + [(title.get_text(), title.select_one('.jstree-anchor')['style']) for title in written]}
        colors = {BRICKS[key].name: BRICKS[key].color for key in sections}
        self.assertEqual({name: f'--wama-app-color: {color};' for name, color in colors.items()}, worn)
        self.assertTrue(all(colors.values()) and len(set(colors.values())) == len(colors), colors)

    def test_the_look_of_a_brick_while_locked_is_one_setting_of_the_account(self):
        """2026-12-26 (Fabien: « un cadre léger partout », and « un réglage pour le modifier manuellement »):
        one percentage, on `<html>` of every page before its first paint; the same control in the Profile and
        on the Agencements page, and the tool of the assistant. The sheet draws both states of a locked brick
        from it — mounted or not — and the gestures are played in the browser (`common.page_controls`)."""
        import re
        from pathlib import Path

        from django.conf import settings
        from django.urls import reverse
        from wama.common.utils.volet import DEFAULT_OPACITY, brick_opacity
        from wama.tool_api import TOOL_REGISTRY
        route, tool = reverse('common:brick_opacity'), TOOL_REGISTRY['set_brick_opacity']
        shown = lambda path: re.search(r'<html[^>]*--wama-account-opacity: (\d+)%', self.client.get(path).content.decode())[1]  # noqa: E731
        paths = [path for _app, path in self._apps()][:2] + [reverse('common:page_layouts_catalog'), reverse('accounts:profile')]
        self.assertEqual({str(DEFAULT_OPACITY)}, {shown(path) for path in paths})
        self.assertEqual({'ok': True, 'opacity': 0}, self.client.post(route, {'opacity': '0'}).json())
        self.assertEqual({'0'}, {shown(path) for path in paths}, 'zero is a choice, not an absence')
        for path in paths[2:]:
            self.assertIn(f'data-wama-brick-opacity="{route}"', self.client.get(path).content.decode(), path)
        for wrong in ('-1', '101', 'nan', 'x'):
            self.assertEqual(400, self.client.post(route, {'opacity': wrong}).status_code, wrong)
            self.assertIn('error', tool(self.account, wrong), wrong)
        self.assertEqual(0, brick_opacity(self.account))
        self.assertEqual(60, tool(self.account, 60)['opacity'])
        self.assertEqual(60, brick_opacity(self.account))
        self.assertEqual(DEFAULT_OPACITY, self.client.post(route, {'opacity': ''}).json()['opacity'])
        self.assertIn('error', tool(None, 20))
        self.assertEqual(DEFAULT_OPACITY, brick_opacity(None))
        sheets = Path(settings.BASE_DIR, 'staticfiles', 'common', 'css')
        for sheet in ('wama-brick-rest.css', 'wama-surface.css'):
            text = (sheets / sheet).read_text(encoding='utf-8')
            self.assertTrue('var(--wama-brick-edge' in text and 'var(--wama-brick-ground' in text, sheet)

    def test_a_brick_has_its_own_opacity_declared_or_given_by_the_arrangement(self):
        """2026-12-31 (Fabien : « permettre une surcharge par brique UI dans son agencement […] qui s'applique à toutes
        les sous-briques. Et opacité à 0 par défaut sur les pages de catalogues ») : what the arrangement gives, else
        what the brick DECLARES, else the setting of the account. Only what differs is kept ; the mother gives it to
        each of her daughters. The page (mounted or not), the engine without a screen, the history and the assistant
        read the same value."""
        from wama.common.surfaces import BRICKS, clean_layout
        from wama.common.utils.volet import (CATALOG_BRICKS, _arranged_slots, arrangement, declared_opacity_css,
                                             is_arranged, layout_changes, layout_home, layout_mark)
        from wama.tool_api import arrange_page_brick, reset_page_layout, set_brick_opacity
        own_frame = {*CATALOG_BRICKS, 'entry_card'} | {key for key in BRICKS if key.startswith('profile_')}
        self.assertEqual({0}, {BRICKS[key].opacity for key in own_frame})
        self.assertIsNone(BRICKS['queue'].opacity, 'the queue follows the account')
        css = declared_opacity_css()
        for key in own_frame:
            self.assertIn(f'[data-wama-brick={key}]', css)
        page = self._apps()[0][0]
        home = layout_home(page, self.account)
        slots = {s.id: s for s in _arranged_slots(home, home['layout']())}
        entry, queue = (next(i for i, s in slots.items() if s.kind == kind) for kind in ('entry_card', 'queue'))
        self.assertEqual([0, None], [slots[i].to_dict().get('opacity') for i in (entry, queue)])
        mark = layout_mark(home['layout']())
        give = lambda brick, *said: set_brick_opacity(self.account, *said, page=page, brick=brick)    # noqa: E731
        self.assertNotIn('error', give(f'{entry},{queue}', 60))
        kept = home['layout']()
        self.assertEqual({entry: 60, queue: 60}, kept['opacity'])
        self.assertTrue(is_arranged(kept), 'only the mounted page knows how to draw it')
        self.assertNotEqual(mark, layout_mark(kept))
        said = {e['key']: e['names'] for e in layout_changes(home['declaration'], kept)}['opacity']
        self.assertEqual(2, len(said))
        self.assertTrue(all(line.endswith(' : 60 %') for line in said), said)
        shown = {p['id']: p.get('opacity') for p in arrangement(page, self.account)['panels']}
        self.assertEqual((60, 60), (shown[entry], shown[queue]))
        # Its own value again is not kept ; the same value twice is no gesture ; a wrong one neither.
        self.assertNotIn('error', give(entry, 0))
        self.assertEqual({queue: 60}, home['layout']()['opacity'])
        self.assertIn('error', give(entry, 0))
        self.assertIn('error', give(queue, 101))
        self.assertIn('error', give('', 20))
        self.assertIn('set_brick_opacity', arrange_page_brick(self.account, page, 'setOpacity', queue)['error'])
        self.assertNotIn('error', give(queue))
        self.assertEqual({}, home['layout']()['opacity'])
        self.assertEqual(mark, layout_mark(home['layout']()))
        self.assertNotIn('error', give(queue, 75))
        self.assertNotIn('error', reset_page_layout(self.account, page))
        self.assertEqual({}, home['layout']()['opacity'])
        for wrong in ({queue: 101}, {queue: '20'}, {queue: True}, [queue]):
            with self.assertRaises(ValueError):
                clean_layout(home['declaration'], {'slots': None, 'opacity': wrong})
        self.assertEqual({}, clean_layout(home['declaration'], {'slots': None, 'opacity': {'nowhere': 20}})['opacity'])

    def test_the_sections_of_a_brick_are_put_in_order_by_the_arrangement(self):
        """2026-12-31 (Fabien : « les sections doivent être des sous-briques […] pour permettre leur réorganisation ») : a
        brick DECLARES that it is made of sections, the arrangement keeps their order, and the page (mounted or not), the
        engine without a screen, the history and the assistant say the same. A key the page does not show now is kept."""
        from wama.common.surfaces import BRICKS, MAX_SECTIONS, clean_layout
        from wama.common.utils.volet import _arranged_slots, arrangement, is_arranged, layout_changes, layout_home, layout_mark
        from wama.tool_api import arrange_page_brick, reset_page_layout
        self.assertEqual({'item_details', 'settings_panel', 'item_settings'},
                         {key for key, brick in BRICKS.items() if brick.sections})
        read = lambda page: arrangement(page, self.account)['panels']                                        # noqa: E731
        page, panel = next((page, p) for page, _label in self._apps() for p in read(page) if len(p.get('sections') or []) > 2)
        home = layout_home(page, self.account)
        slots = {s.id: s for s in _arranged_slots(home, home['layout']())}
        self.assertTrue(slots[panel['id']].to_dict()['sections'])
        plain = next(i for i, s in slots.items() if s.kind == 'queue')
        self.assertNotIn('sections', slots[plain].to_dict())
        mark, keys = layout_mark(home['layout']()), [s['key'] for s in panel['sections']]
        self.assertTrue(all(s['name'] for s in panel['sections']))
        put = lambda brick, *said: arrange_page_brick(self.account, page, 'orderSections', brick, sections=','.join(said))    # noqa: E731
        self.assertNotIn('error', put(panel['id'], keys[2], keys[0]))
        kept = home['layout']()
        self.assertEqual({panel['id']: [keys[2], keys[0]]}, kept['sections'])
        self.assertTrue(is_arranged(kept), 'only the mounted page knows how to order them')
        self.assertNotEqual(mark, layout_mark(kept))
        self.assertIn('sections', {e['key'] for e in layout_changes(home['declaration'], kept)})
        # The two said change places between them ; the one in the middle, not named, stays.
        shown = next([s['key'] for s in p['sections']] for p in read(page) if p['id'] == panel['id'])
        self.assertEqual([keys[2], keys[1], keys[0], *keys[3:]], shown)
        self.assertIn('error', put(panel['id'], keys[2], keys[0]), 'the same order twice is no gesture')
        self.assertIn('error', put(plain, *keys[:2]), 'a brick without sections has no order')
        self.assertNotIn('error', put(panel['id']))
        self.assertEqual({}, home['layout']()['sections'])
        self.assertEqual(mark, layout_mark(home['layout']()))
        self.assertNotIn('error', put(panel['id'], keys[1], keys[0]))
        self.assertNotIn('error', reset_page_layout(self.account, page))
        self.assertEqual({}, home['layout']()['sections'])
        clean = lambda said: clean_layout(home['declaration'], {'slots': None, 'sections': said})['sections']                 # noqa: E731
        for wrong in ({panel['id']: 'a'}, {panel['id']: ['<b>']}, {panel['id']: [1]}, [panel['id']]):
            with self.assertRaises(ValueError):
                clean(wrong)
        self.assertEqual({}, clean({'nowhere': ['a'], plain: ['a'], panel['id']: []}))
        self.assertEqual(['later', 'a'], clean({panel['id']: ['later', 'a', 'later']})[panel['id']])
        self.assertEqual(MAX_SECTIONS, len(clean({panel['id']: [f'k{n}' for n in range(200)]})[panel['id']]))

    def test_the_sections_keep_their_places_and_the_common_renderers_name_them(self):
        """Played in V8 on the SERVED files : `sectionOrder` moves only what is said, among the places it held ; a group of
        settings with a title, a step and a part of a sheet carry the key the arrangement keeps, a group without a title
        does not."""
        import json
        from pathlib import Path

        from django.conf import settings
        from py_mini_racer import MiniRacer
        served = Path(settings.BASE_DIR) / 'staticfiles/common/js'
        v8 = MiniRacer()
        v8.eval("var window = {}; var location = {pathname: '/x/'};")
        for name in ('wama-layout.js', 'wama-inspector-autofill.js'):
            v8.eval((served / name).read_text(encoding='utf-8'))
        order = lambda keys, said: json.loads(v8.eval(                                                        # noqa: E731
            f'JSON.stringify(window.WamaLayout.sectionOrder({json.dumps(keys)}, {json.dumps(said)}))'))
        self.assertEqual(['c', 'b', 'a'], order(['a', 'b', 'c'], ['c', 'a']))
        self.assertEqual(['a', 'b', 'c'], order(['a', 'b', 'c'], []))
        self.assertEqual(['a', 'new', 'b'], order(['a', 'new', 'b'], ['gone', 'a', 'b']))
        self.assertEqual(['a', 'a', 'b'], sorted(order(['a', 'b', 'a'], ['b', 'a'])))
        html = v8.eval("""window.WamaDetails.renderSections({d: 'Un texte'}, [{section: 'Accès & clé', code: 'd'}])""")
        self.assertIn('data-wama-section="acces-cle" open', html)
        self.assertNotIn('data-wama-section', v8.eval("window.WamaDetails.renderSections({d: 'Un texte'}, [{code: 'd'}])"))
        params = (served / 'wama-params.js').read_text(encoding='utf-8')
        self.assertIn("(meta.title ? ' data-wama-section=", params)
        self.assertIn('data-wama-section="_process_', params)

    def test_a_brick_is_a_tab_of_a_side_panel_and_the_palette_starts_there(self):
        """2026-12-25 (Fabien : the palette « une vraie brique, en onglet avec l'explorateur par défaut et
        déplaçable ») : `docked` under the name of a side panel, played by the engine without a screen, as on
        the page. A panel put there opens ; what the page declares there is not kept ; the open tab is a state of
        reading (it says no change of the arrangement), forgotten with the panel that leaves."""
        from wama.common.utils.layout_engine import play
        from wama.common.utils.volet import _arranged_slots, layout_changes, layout_home, layout_mark
        from wama.common.surfaces import clean_layout
        from wama.tool_api import arrange_page_brick
        home = layout_home(SIDE_PAGE, self.account)
        slots = _arranged_slots(home, home['layout']())
        said = lambda: play([s.to_dict() for s in slots], home['layout']())['said']            # noqa: E731
        do = lambda gesture, brick, **how: arrange_page_brick(self.account, SIDE_PAGE, gesture, brick, **how)  # noqa: E731
        self.assertEqual('brick_palette', said()['left_panel'], 'where the page puts it')
        self.assertNotIn('error', do('pin', 'assistant', side='left_panel'))
        kept = home['layout']()
        self.assertEqual({'left_panel': [['brick_palette', 'assistant']]}, kept['docked'])
        self.assertEqual({'left_panel': {'front': 'assistant'}}, kept['side_panels'])
        self.assertEqual('brick_palette | assistant', said()['left_panel'])
        self.assertIn('en onglet du volet gauche', str(layout_changes(home['declaration'], kept)))
        mark = layout_mark({**kept, 'stored': True})
        self.assertNotIn('error', do('showTab', 'left_panel'))
        read = home['layout']()
        self.assertEqual({}, read['side_panels'])
        self.assertEqual(mark, layout_mark({**read, 'stored': True}), 'reading a tab moves nothing')
        self.assertNotIn('error', do('showTab', 'assistant'))
        self.assertIn('error', do('showTab', 'assistant'), 'already open')
        self.assertIn('error', do('resize', 'assistant', rows=20), 'it fills the panel')
        self.assertIn('error', do('move', 'assistant', side='left_panel', zone='centre'), 'an edge is for a pin')
        # (A width kept too : a page where nothing is arranged any more forgets everything, the tab with it.)
        self.assertNotIn('error', do('resize', 'left_panel', width=400))
        self.assertNotIn('error', do('pin', 'assistant', side=''))
        kept = home['layout']()
        self.assertEqual(({}, {'left_panel': {'width': 400}}), (kept['docked'], kept['side_panels']),
                         'back where the page declares it, the open tab forgotten with it')

        clean = lambda **said: clean_layout(home['declaration'], {'columns': 48, 'row_height': 11.5, **said})  # noqa: E731
        away = clean(docked={'left_panel': [['brick_palette']]}, removed=['brick_palette'])
        self.assertEqual((['brick_palette'], {}), (away['removed'], away['docked']), 'taken off, it keeps its home')
        self.assertEqual({}, clean(side_panels={'left_panel': {'front': 'gone'}})['side_panels'])
        with self.assertRaises(ValueError):
            clean(docked={'middle_panel': [['assistant']]})
        again = play([s.to_dict() for s in slots], clean(docked={'bottom': [['brick_palette']]}))['said']
        self.assertEqual('brick_palette', again['bottom'])
        self.assertNotIn('left_panel', again, 'put elsewhere, it stays there')

    def test_every_page_with_the_explorer_arranges_it_edit_pages_and_pages_without_a_right_panel(self):
        """2026-12-24 (`WAMA_VOLETS §3-ter`, step 5). An edit page declares ITS bricks only ; what arranges it
        (`surfaces.page_slots`) adds the left panel's, under ids no surface takes, and a gesture there is kept.
        A page without a right panel gets the layout too — only `arrangeable=False` says no."""
        from wama.common.surfaces import SURFACES, clean_layout, load_all, page_slots
        from wama.common.utils.volet import declaration, left_slots, origin_changes, layout_home
        load_all()
        left = left_slots()
        self.assertEqual(declaration('describer').slots, page_slots(declaration('describer')), 'nothing twice')
        self.assertTrue(SURFACES)
        for page, surface in SURFACES.items():
            with self.subTest(page):
                self.assertEqual((*surface.slots, *left), page_slots(surface))
                ids = [s.id for s in page_slots(surface)]
                self.assertEqual(len(ids), len(set(ids)), 'an id of the surface hides one of the explorer')
        first, last = left[0], left[-1]
        kept = clean_layout(surface, {'columns': 48, 'row_height': 11.5, 'frozen': True, 'slots': {
            last.id: {'x': 0, 'y': 0, 'w': 1, 'h': 4, 'zone': 'left'},
            first.id: {'x': 0, 'y': 90, 'w': 1, 'h': 4, 'zone': 'left'}}})
        self.assertEqual({first.id, last.id}, set(kept['slots']))
        self.assertEqual(['moved'], [c['key'] for c in origin_changes(layout_home(page), kept)])
        for name, declared in (('no right panel', VOLET_AUCUN), ('own layout', volet(arrangeable=False))):
            request = RequestFactory().get('/')
            request.user = self.account
            html = render_to_string('base.html', {'volet': declared, 'panel_layout': {'page': 'common', 'slots': []}},
                                    request=request)
            self.assertEqual(declared['arrangeable'], 'js/wama-panel-layout.js' in html, name)

    def test_every_app_page_marks_its_centre_bricks_with_declared_slots(self):
        import re

        from wama.common.utils.app_modes import get_domains, has_domain_tabs
        from wama.common.utils.volet import left_slots
        mark = re.compile(r'data-wama-brick="(\w+)"(?:\s+data-wama-brick-domain="([\w-]+)")?')
        seen = 0
        for app, path in self._apps():
            response = self.client.get(path)
            if response.status_code != 200:
                continue
            html = response.content.decode()
            if 'data-wama-queue' not in html:
                continue
            seen += 1
            # Celles du volet gauche ont leur garde (`…every_piece_is_in_one_of_its_bricks`).
            left = [slot.kind for slot in left_slots()]
            marks = [m for m in mark.findall(html) if m[0] not in left]
            kinds = {kind for kind, _ in marks}
            self.assertTrue({'entry_card', 'toolbar', 'queue'} <= kinds, f'{app} : {sorted(kinds)}')
            domains = {d['id'] for d in get_domains(app)} if has_domain_tabs(app) else None
            for kind, domain in marks:
                self.assertIn(kind, self.KINDS, app)
                if domains is not None and domain:
                    self.assertIn(domain, domains, f'{app} : {kind}-{domain} non déclaré')
        self.assertGreaterEqual(seen, 5, "les pages d'apps qui rendent la file commune")

    def test_the_studio_card_and_a_toolbar_outside_a_queue_are_not_bricks(self):
        from pathlib import Path

        from django.conf import settings
        templates = Path(settings.BASE_DIR) / 'wama' / 'common' / 'templates' / 'common'
        card = (templates / '_new_item_card_v4.html').read_text(encoding='utf-8')
        bar = (templates / '_toolbar.html').read_text(encoding='utf-8')
        queue = (templates / '_queue.html').read_text(encoding='utf-8')
        self.assertIn('{% if not compose_only and not inside_brick %}data-wama-brick="entry_card"', card)
        self.assertIn('{% if centre_brick %}data-wama-brick="toolbar"', bar)
        self.assertIn('centre_brick=True', queue)
        self.assertIn('data-wama-brick="queue"', queue)

    def test_a_centre_brick_and_a_panel_section_in_the_grid_are_kept(self):
        import json

        from django.urls import reverse

        from wama.common.utils.volet import layout_of
        payload = {'slots': {'queue': {'x': 0, 'y': 0, 'w': 12, 'h': 8, 'zone': 'grid'},
                             'settings': {'x': 8, 'y': 0, 'w': 4, 'h': 4, 'zone': 'grid'},
                             'queue-audio': {'x': 0, 'y': 9, 'w': 12, 'h': 4, 'zone': 'grid'}},
                   'frozen': True}
        response = self.client.post(reverse('common:panel_layout', args=['describer']),
                                    json.dumps(payload), content_type='application/json')
        self.assertEqual(200, response.status_code, response.content)
        kept = layout_of(self.account, 'describer')['slots']
        self.assertEqual({'queue', 'settings'}, set(kept), "un domaine que l'app n'a pas est oublié")
        self.assertEqual('grid', kept['settings']['zone'], 'une section du volet posée au centre')
        wide = self.client.post(reverse('common:panel_layout', args=['describer']),
                                json.dumps({'slots': {'queue': {'x': 2, 'y': 0, 'w': 12, 'h': 8,
                                                                'zone': 'grid'}}}),
                                content_type='application/json')
        self.assertEqual(400, wide.status_code, 'une place qui dépasse la grille du centre')

    def test_an_open_page_never_overwrites_what_was_arranged_elsewhere(self):
        """2026-12-24 — a page sends its WHOLE layout : open while another tab, or the assistant, arranges the
        same page, its next gesture would erase that without a word. It sends back the mark of what it read ; the
        server refuses, writes nothing and says so. Every page, app or surface, and the cards of a queue ; a
        page of before the mark still saves. Left in the middle of two gestures (2026-12-31), a page sends the second
        before it reads the mark the first gives back : its own writing is not someone else's, and the first, if it
        arrives last, does not win."""
        import json

        from django.urls import reverse

        from wama.common.surfaces import SURFACES, load_all
        from wama.common.utils import volet
        load_all()
        for page in ('describer', next(iter(SURFACES)), 'card'):
            with self.subTest(page=page):
                self.addCleanup(volet.reset_layout, self.account, page)
                url = (reverse('common:surface_layout', args=page.split('.', 1)) if '.' in page
                       else reverse('common:panel_layout', args=[page]))
                send = lambda payload: self.client.post(url, json.dumps(payload), content_type='application/json').json()  # noqa: E731
                home = volet.layout_home(page, self.account)
                bricks = [s.id for s in home['declaration'].slots][-2:]
                fold = lambda *ids: {**home['layout'](), 'collapsed': {i: True for i in ids}}                 # noqa: E731
                opened = volet.layout_mark(home['layout']())
                first = send({**fold(bricks[0]), 'mark': opened})
                self.assertTrue(first['ok'], first)
                self.assertTrue(send({**fold(*bricks), 'mark': first['mark']})['ok'], 'its own gestures follow one another')
                late = send({**fold(bricks[1]), 'mark': opened})
                self.assertIn('ailleurs', late['error'])
                self.assertEqual(set(bricks), set(home['layout']()['collapsed']), 'nothing is written')
                self.assertTrue(send(fold(bricks[1]))['ok'], 'a page served before the mark')

                def leaving(order, *ids):
                    return self.client.post(url, json.dumps({**fold(*ids), 'mark': read}), content_type='application/json',
                                            HTTP_X_WAMA_ORDER=order).json()
                read = volet.layout_mark(home['layout']())
                self.assertTrue(leaving('pageaaaa.1', bricks[0])['ok'])
                self.assertTrue(leaving('pageaaaa.3', *bricks)['ok'], 'the second gesture of the same page')
                self.assertTrue(leaving('pageaaaa.2', bricks[0])['superseded'])
                self.assertEqual(set(bricks), set(home['layout']()['collapsed']))
                self.assertIn('ailleurs', leaving('pagebbbb.1', bricks[1])['error'], 'another page')
                self.assertTrue(send({**fold(bricks[0]), 'mark': volet.layout_mark(home['layout']())})['ok'])
                self.assertIn('ailleurs', leaving('pageaaaa.4', *bricks)['error'], 'arranged elsewhere since')

    def test_the_centre_is_mounted_by_the_panel_module_on_the_common_engine(self):
        """Le module du volet monte aussi le centre (une seule disposition par page) ; la barre
        garde sa file une fois séparée d'elle ; un titre part avec le bloc qu'il introduit ; un
        onglet masqué retire ses briques ; une brique `fit` suit son contenu ; la visionneuse
        navigue dans SA file, sortie de son onglet."""
        from pathlib import Path

        from django.conf import settings
        served = Path(settings.BASE_DIR) / 'staticfiles' / 'common'
        module = (served / 'js' / 'wama-panel-layout.js').read_text(encoding='utf-8')
        engine = (served / 'js' / 'wama-brick-layout.js').read_text(encoding='utf-8')
        viewer = (served / 'js' / 'media-preview.js').read_text(encoding='utf-8')
        sheet = (served / 'css' / 'wama-surface.css').read_text(encoding='utf-8')
        self.assertIn("b.el.setAttribute('data-cible-dans', '#' + next.id);", module)
        self.assertIn('if (headings[rec.slot.id]) wrap.appendChild(headings[rec.slot.id]);', module)
        self.assertIn("(!pane || pane.classList.contains('active'))", module)
        self.assertIn('root: grid, panelRoot: column, leftRoot: left && left.root, page: grid || column || left.root', module)
        # Une brique `fit` suit son contenu — mesuré sur TOUS les enfants de son corps (2026-10-31 ;
        # gridstack, `resizeToContent`, n'en lisait que le premier).
        # (`node.el` : la section MONTRÉE d'un groupe d'onglets mesure, son panneau se règle — 2026-12-21)
        self.assertIn('try { node.grid.update(node.el, { h: rows }); } finally { resetting = was; }',
                      engine)
        self.assertIn('Array.prototype.forEach.call(body.children', engine)
        self.assertIn("card.closest('[data-wama-queue]') || card.closest('.tab-pane')", viewer)
        self.assertIn('.wama-centre-grid.is-frozen > .grid-stack-item > .grid-stack-item-content', sheet)


class PageControlsTest(TestCase):
    """2026-10-29 (décision de Fabien : « une barre de page ») — ce qui vaut pour TOUTE la page vit
    dans l'en-tête, jamais dans une brique : le cadenas de la disposition (montré quand la page en
    offre une, `offerLayout`) et l'aide de la page (touche « ? »), qui liste les raccourcis des
    briques de CETTE page, lus au registre. Le cadenas du titre du volet et les boutons de la
    brique Actions d'une surface y ont déménagé. Les gestes se jouent au navigateur
    (`common.panel_layout`, `common.surface_layout`)."""

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model
        cls.account = get_user_model().objects.create_superuser(
            username='page_controls', email='page-controls@test.local', password='x')

    @staticmethod
    def _js(rel):
        from pathlib import Path

        from django.conf import settings
        return (Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / rel).read_text(encoding='utf-8')

    def test_every_page_brick_with_shortcuts_says_how_it_is_found_on_the_page(self):
        from wama.common.surfaces import BRICKS, MOTHER_BRICKS, keys_of
        from wama.common.utils.volet import page_controls_config, page_groups
        groups = {g['brick']: g for g in page_controls_config()['shortcuts']}
        # Ses touches comprennent celles qu'elle HÉRITE (2026-12-08 : l'aperçu contient le transport).
        # Celles d'une brique MÈRE sont celles de ses filles, chacune à sa ligne (2026-12-24).
        mothers = set(MOTHER_BRICKS.values())
        self.assertFalse(mothers & {key for _where, keys in page_groups() for key in keys})
        with_keys = {b.key for b in BRICKS.values() if (b.is_page or b.also_at) and keys_of(b)} - mothers
        self.assertIn('item_preview', with_keys)
        self.assertEqual(with_keys, set(groups), 'une brique de page à raccourcis, introuvable sur la page')
        self.assertEqual('#actions-section', groups['inspector_panel']['present'])
        self.assertEqual('[data-wama-brick="queue"]', groups['queue']['present'])
        self.assertEqual('always', groups['media_viewer']['present'])
        self.assertEqual(BRICKS['queue'].name, groups['queue']['title'])
        self.assertIn('Ctrl+A', [s['label'] for s in groups['queue']['items']])

    def test_the_header_carries_the_controls_and_the_page_serves_its_bricks(self):
        from django.urls import reverse
        self.client.force_login(self.account)
        page = self.client.get(reverse('common:journal'))
        html = page.content.decode()
        for marker in ('id="wamaLayoutToggle"', 'id="wamaPageHelpToggle"', 'id="wama-page-controls"',
                       'common/css/wama-page-controls.css'):
            self.assertIn(marker, html)
        # Le module est chargé APRÈS le clavier commun (« ? ») et AVANT le volet qui s'y déclare.
        at = html.index('common/js/wama-page-controls.js')
        self.assertLess(html.index('common/js/wama-keys.js'), at)
        self.assertLess(at, html.index('common/js/wama-panel-layout.js'))
        # The menu of the panels button (2026-12-27) : what it offers is what the module knows how to do.
        import re
        self.assertEqual(['full-screen', 'reset'], re.findall(r'data-page-display="([\w-]+)"', html))

    def test_the_default_layout_is_asked_only_when_the_account_keeps_one_and_needs_no_padlock(self):
        """2026-12-27 (Fabien : « ça évite de devoir passer par le cadenas ») : played in V8 on the served module
        and on the common engine rule. Nothing kept : the panels unfold, no question, nothing is reset. A kept
        layout : a question first, and « Annuler » forgets nothing. A page nobody arranges stays closed to it."""
        import json

        from py_mini_racer import MiniRacer
        ctx = MiniRacer()
        ctx.eval("""var window = globalThis, items = {}, log = [], sure = false, mark = '';
            function item(n) { return items[n] = { dataset: { pageDisplay: n }, addEventListener: function (t, h) { this.go = h; } }; }
            var both = [item('full-screen'), item('reset')], classes = {};
            var document = { readyState: 'complete', documentElement: {}, addEventListener: function () {}, dispatchEvent: function () {},
                getElementById: function () { return null; }, querySelector: function () { return null; },
                createElement: function () { return { setAttribute: function () {}, addEventListener: function () {}, dataset: {},
                    classList: { add: function () {} }, querySelector: function () { return null; }, querySelectorAll: function () { return []; } }; },
                querySelectorAll: function (s) { return s === '[data-page-display]' ? both : []; },
                body: { appendChild: function () {}, classList: { contains: function (c) { return !!classes[c]; },
                    toggle: function (c, on) { classes[c] = on; } } } };
            function setTimeout() {} function Event() {} function CustomEvent() {} window.addEventListener = window.dispatchEvent = function () {};
            window.innerWidth = 1500;
            window.WamaPanels = { isNarrow: function () { return false; }, setAll: function (v) { log.push('panels ' + v); } };
            window.WamaApp = { ask: function () { log.push('ask'); return Promise.resolve({ ok: sure }); } };""")
        ctx.eval(self._js('common/js/wama-page-controls.js'))
        ctx.eval("WamaPageControls.offerLayout({ frozen: function () { return true; }, reset: function () { log.push('reset'); },"
                 " layout: function () { return { kept: function () { return { mark: mark }; } }; } });")
        seen = []
        for state in ("mark = ''", "mark = 'a1'", "sure = true"):
            ctx.eval(f"log = []; {state}; items.reset.go();")
            seen.append(json.loads(ctx.eval('JSON.stringify(log)')))
        self.assertEqual([['panels false'], ['ask'], ['ask', 'panels false', 'reset']], seen)
        ctx.eval("items['full-screen'].go();")
        self.assertTrue(ctx.eval("classes['wama-full-screen']"))
        ctx.eval('WamaPageControls.setFullScreen(false);')
        self.assertFalse(ctx.eval("classes['wama-full-screen']"))
        ctx.eval(self._js('common/js/wama-layout.js'))
        ctx.eval("var may = function (arranging, gesture) { return WamaLayout.may({ frozen: true, arranging: arranging }, gesture); };")
        self.assertEqual([True, False, False], [ctx.eval(f'may({said})') for said in (
            "null, 'reset'", "null, 'move'", "{ locked: 'none', open: 'none' }, 'reset'")])

    def test_the_panel_and_the_surface_offer_their_layout_to_the_page(self):
        panel = self._js('common/js/wama-panel-layout.js')
        kernel = self._js('common/js/surfaces/wama-surface.js')
        actions = self._js('common/js/surfaces/brick-card-history.js')
        controls = self._js('common/js/wama-page-controls.js')
        self.assertIn('global.WamaPageControls.offerLayout({', panel)
        self.assertNotIn('wama-panel-tools', panel, 'plus de cadenas dans le titre du volet')
        self.assertIn('controls.offerLayout({', kernel)
        # 2026-12-21 (Fabien : « Les raccourcis et l'aide n'ont rien à y faire ») : the history brick
        # no longer links to the help — the header carries it.
        self.assertNotIn('openHelp', actions)
        self.assertNotIn('data-act="help"', actions)
        self.assertIn("global.WamaKeys.register({ owner: 'page_controls', scope: 'page'", controls)
        self.assertIn('if (e.key !== helpKeyName', controls)
        # La touche de l'aide est DÉCLARÉE au registre, jamais écrite dans le module.
        from wama.common.surfaces import PAGE_HELP_SHORTCUT
        from wama.common.utils.volet import page_controls_config
        self.assertEqual(PAGE_HELP_SHORTCUT.to_dict(), page_controls_config()['help_shortcut'])
        self.assertNotIn("'?'", controls)
        self.assertNotIn('<kbd>?</kbd>', controls)
        # Les gestes de disposition sont lus du SERVEUR (`surfaces.LAYOUT_HELP`), jamais réécrits.
        self.assertIn('config.layout_help', controls)
        self.assertNotIn('Glissez un panneau', controls)

    def test_the_layout_texts_live_on_the_server_once(self):
        """Les gestes et la phrase du cadenas : une source (`surfaces`), servie à la page et lue par
        l'assistant — le JS de la disposition ne les porte plus."""
        from wama.common.surfaces import LAYOUT_CONTROLS, LAYOUT_HELP
        from wama.common.utils.volet import page_controls_config
        config = page_controls_config()
        self.assertEqual((LAYOUT_HELP, LAYOUT_CONTROLS), (config['layout_help'], config['layout_controls']))
        # What the page says when the padlock opens is SHORT (2026-12-25, Fabien : the whole text covered
        # the page), and sends to the help, which keeps every gesture.
        from wama.common.surfaces import LAYOUT_HINT
        self.assertEqual(LAYOUT_HINT, config['layout_hint'])
        self.assertLess(len(LAYOUT_HINT), 160)
        self.assertIn('aide de la page', LAYOUT_HINT)
        for rel in ('common/js/wama-brick-layout.js', 'common/js/wama-page-controls.js',
                    'common/js/wama-panel-layout.js', 'common/js/surfaces/wama-surface.js'):
            code = self._js(rel)
            self.assertNotIn('Glissez un panneau', code, rel)
            self.assertNotIn('layout.help', code, rel)

    def test_the_first_visit_hint_is_shown_once_per_account(self):
        from django.test import RequestFactory
        from django.urls import reverse

        from wama.common.utils.user_settings import clear_user_app_settings
        from wama.common.utils.volet import HINT_APP, HINT_SETTING, page_controls_config
        clear_user_app_settings(self.account, HINT_APP, [HINT_SETTING])
        request = RequestFactory().get('/')
        request.user = self.account
        self.assertEqual({'seen': False, 'url': reverse('common:page_hint')},
                         page_controls_config(request)['hint'])
        self.client.force_login(self.account)
        self.assertEqual(200, self.client.post(reverse('common:page_hint')).status_code)
        self.assertTrue(page_controls_config(request)['hint']['seen'])
        self.assertNotIn('hint', page_controls_config(), 'sans compte, pas de bulle')
        controls = self._js('common/js/wama-page-controls.js')
        self.assertIn('if (hinted || !hintCfg || hintCfg.seen || !layoutProvider || isOpen()) return;', controls)

    def test_a_button_says_its_key_from_the_registry_not_from_its_brick(self):
        """L'infobulle d'un bouton qu'une touche actionne dit la touche du REGISTRE
        (`Shortcut.targets`) ; les briques ne l'écrivent plus à la main."""
        import re

        from wama.common.surfaces import BRICKS
        targets = {(b.key, t['selector'], t['label']) for b in BRICKS.values() for s in b.shortcuts
                   for t in s.to_dict()['targets']}
        self.assertIn(('media_transport', '[data-transport="play"]', 'Espace'), targets)
        self.assertIn(('image_boxes', '.wama-image-tools [data-tool="add"]', 'N'), targets)
        self.assertIn(('media_timeline', '[data-lane-tool="copy"]', 'Alt+C'), targets)
        for _brick, selector, _label in targets:
            # Le sélecteur nomme un attribut ou une classe que le code de la page pose vraiment.
            marks = re.findall(r'data-[\w-]+="([\w-]+)"|\.([\w-]+)', selector)
            self.assertTrue(marks, selector)
        # Toute CHAÎNE du code (une infobulle passe aussi en argument : `button('play', …, titre)`),
        # commentaires exclus (`mecanismes_scan.code_only`).
        from wama.common.services.mecanismes_scan import code_only
        hand_written = re.compile(r"['\"`][^'\"`\n]*(\(Échap\)|\(Espace\)|\(Ctrl\+|\(Alt\+|Alt\+L|\(←\)|\(→\)"
                                  r"|\(N\)|\(F\)|\(C\)|\(Début\))")
        for rel in ('common/js/surfaces/brick-image-boxes.js', 'common/js/surfaces/brick-card-history.js',
                    'common/js/surfaces/brick-segment-list.js', 'common/js/wama-transport.js',
                    'common/js/wama-timeline.js', 'common/js/media-preview.js'):
            found = hand_written.search(code_only(rel, self._js(rel)))
            self.assertIsNone(found, f'{rel} : une touche écrite à la main ({found and found.group(0)})')
        controls = self._js('common/js/wama-page-controls.js')
        self.assertIn("document.addEventListener('pointerover', annotate, true);", controls)
        # A SURFACE brick a script of the base page also mounts elsewhere (the timeline, in the time zone of a
        # card, 2026-12-30) : the page is served its keys, else its buttons would have lost theirs for good.
        from wama.common.utils.volet import page_controls_config
        served = {g['brick']: g for g in page_controls_config()['shortcuts']}
        elsewhere = [b for b in BRICKS.values() if b.also_at]
        self.assertTrue(elsewhere)
        for brick in elsewhere:
            self.assertFalse(brick.is_page, brick.key)
            self.assertEqual(brick.also_at, served[brick.key]['present'])
            named = {t['selector'] for row in served[brick.key]['items'] for t in row['targets']}
            self.assertLessEqual({'[data-timeline="card-copy"]', '[data-lane-tool="paste"]'}, named)

    def test_the_assistant_describes_a_page_and_resets_its_layout(self):
        from wama.common.utils.user_settings import get_user_app_setting, save_user_app_settings
        from wama.common.utils.volet import LAYOUT_SETTING
        from wama.tool_api import TOOL_REGISTRY, get_page_bricks, reset_page_layout
        self.assertIs(TOOL_REGISTRY['get_page_bricks'], get_page_bricks)
        found = get_page_bricks(self.account, 'transcriber')
        keys = {b['key']: b for b in found['bricks']}
        self.assertTrue({'queue', 'toolbar', 'inspector_panel', 'media_viewer'} <= set(keys))
        self.assertIn('Ctrl+A', [s['keys'] for s in keys['queue']['shortcuts']])
        self.assertIn('Glissez un panneau', found['gestures'])
        surface = get_page_bricks(self.account, 'transcriber.correct')
        self.assertEqual('surface', surface['kind'])
        self.assertIn('media_transport', [b['key'] for b in surface['bricks']])
        self.assertIn('error', get_page_bricks(self.account, 'pas une page !'))
        save_user_app_settings(self.account, 'transcriber', {LAYOUT_SETTING: {'frozen': False}})
        self.assertIn('message', reset_page_layout(self.account, 'transcriber'))
        self.assertIsNone(get_user_app_setting(self.account, 'transcriber', LAYOUT_SETTING))
        self.assertIn('error', reset_page_layout(self.account, 'pas une page !'))

    def test_the_assistant_says_the_keys_the_page_resolves_and_sets_them_for_the_account(self):
        """2026-11-15 (reverification) — the assistant listed the DEFAULT keys : wrong on a page
        that keeps its own by a preset (the correction page : ← / → a jump), and blind to what
        the account set. It reads the resolved keys now, like the page help ; and the gesture of
        the bricks page has its tool (`set_brick_keys`), same validation, same clash report."""
        from wama.tool_api import TOOL_REGISTRY, get_page_bricks, set_brick_keys

        def transport(page):
            brick = next(b for b in get_page_bricks(self.account, page)['bricks']
                         if b['key'] == 'media_transport')
            return {name: s['keys'] for s in brick['shortcuts'] for name in s['names']}

        self.assertIn('←', transport('transcriber.correct')['jump_back'], 'the preset of the page')
        self.assertIs(TOOL_REGISTRY['set_brick_keys'], set_brick_keys)
        done = set_brick_keys(self.account, 'media_transport', 'toggle', ['KeyP'])
        self.assertEqual(({'toggle': ['KeyP']}, []), (done['keys'], done['conflicts']))
        self.assertEqual('P', transport('transcriber.correct')['toggle'])
        clash = set_brick_keys(self.account, 'media_transport', 'toggle', ['KeyC'])
        self.assertTrue(clash['conflicts'], 'C is the tool of the timeline on that page')
        self.assertIn('error', set_brick_keys(self.account, 'media_transport', 'fly', ['KeyF']))
        self.assertIn('error', set_brick_keys(self.account, 'no_such_brick', 'toggle', ['KeyP']))
        self.assertEqual({}, set_brick_keys(self.account, 'media_transport')['keys'])
        self.assertEqual('Espace', transport('transcriber.correct')['toggle'])

    def test_the_overlay_layers_an_account_shows_are_kept_served_with_the_page_and_set_by_the_assistant(self):
        """2026-12-19 (`utils/overlay_layers.py`) — what an overlay draws is the ACCOUNT's choice,
        like its keys: posted by the buttons of any overlay, served with the page controls to every
        drawing, settable by the assistant. Only what differs from a layer's default is kept."""
        import json
        from types import SimpleNamespace

        from django.urls import reverse

        from wama.common.utils.overlay_layers import user_layers
        from wama.common.utils.volet import page_controls_config
        from wama.tool_api import TOOL_REGISTRY, set_overlay_layers
        request = SimpleNamespace(user=self.account)
        served = page_controls_config(request)['overlay']
        self.assertEqual(({}, True, False), (served['set'], served['on']['labels'], served['on']['track']))
        self.assertEqual(reverse('common:overlay_layers'), served['save_url'])
        self.assertIn('labels', served['bricks']['media_viewer'])
        self.client.force_login(self.account)
        post = lambda body: self.client.post(reverse('common:overlay_layers'), json.dumps(body),  # noqa: E731
                                             content_type='application/json')
        done = post({'layers': {'labels': False, 'track': True, 'boxes': True}})
        self.assertEqual(200, done.status_code)
        self.assertEqual({'labels': False, 'track': True}, user_layers(self.account),
                         'a layer set to its default is not kept')
        self.assertEqual(400, post({'layers': {'no_such_layer': True}}).status_code)
        self.assertEqual(400, post({'layers': {'labels': 'yes'}}).status_code)
        self.assertFalse(page_controls_config(request)['overlay']['on']['labels'])
        self.assertIs(TOOL_REGISTRY['set_overlay_layers'], set_overlay_layers)
        shown = {row['key']: row['shown'] for row in set_overlay_layers(self.account, {'labels': None})['layers']}
        self.assertEqual((True, True), (shown['labels'], shown['track']))
        self.assertIn('error', set_overlay_layers(self.account, {'labels': 3}))
        anonymous = page_controls_config(SimpleNamespace(user=None))['overlay']
        self.assertEqual('', anonymous['save_url'], "a visitor's choice lasts the page only")

        # 2026-12-26 — a FAMILY of objects (`model_coverage.OBJECT_FAMILIES`) departs from a layer's
        # choice, kept apart ({famille: {couche: bool}}) ; null gives the layer back to the layer's
        # choice ; the families and the table that files a label under one are served.
        from wama.common.services.model_coverage import object_family
        from wama.common.utils.overlay_layers import user_family_layers
        self.assertEqual(['face', 'license_plate', 'two_wheel', None],
                         [object_family(c) for c in ('human face', 'License_Plate', 'Motorcycle', 'tv')])
        self.assertEqual(['four_wheel', 'two_wheel', 'person', 'animal', 'face', 'license_plate', 'road_marking'],
                         [f['key'] for f in served['families']])
        self.assertEqual(('license_plate', 'four_wheel', {}),
                         (served['class_family']['plate'], served['class_family']['truck'], served['family_set']))
        done = post({'layers': {'confidence': False, 'labels': True}, 'family': 'person'})
        self.assertEqual(({'person': {'confidence': False, 'labels': True}}, {'track': True}),
                         (done.json()['family_set'], user_layers(self.account)),
                         "a family's choice does not touch the layer's")
        self.assertEqual(400, post({'layers': {'labels': True}, 'family': 'no_such_family'}).status_code)
        post({'layers': {'labels': None}, 'family': 'person'})
        self.assertEqual({'person': {'confidence': False}}, user_family_layers(self.account))
        served = page_controls_config(request)['overlay']
        self.assertEqual({'person': {'confidence': False}}, served['family_set'])
        said = set_overlay_layers(self.account, {'confidence': None}, family='person')
        self.assertEqual(({}, 'Personnes'), ({f['key']: f['own'] for f in said['families']}['person'],
                                             {f['key']: f['label'] for f in said['families']}['person']))
        self.assertEqual({}, user_family_layers(self.account), 'nothing left : nothing kept')
        self.assertIn('error', set_overlay_layers(self.account, {'labels': True}, family='nope'))

    def test_every_section_of_the_panel_is_a_page_brick_of_the_registry(self):
        """2026-10-29 (« finir la mise en briques, notamment de l'inspecteur ») : chaque section du
        volet porte sa brique du registre — sauf le bloc de tête, propre à chaque page — et
        l'assistant les nomme toutes."""
        from wama.common.surfaces import BRICKS
        from wama.common.utils.volet import (PANEL_SLOTS, always_there, card_bricks, centre_kinds, left_slots,
                                             page_bricks)
        bricks = {slot.id: slot.brick for slot in PANEL_SLOTS}
        self.assertEqual({'assistant': 'assistant_panel', 'top': '', 'preview': 'item_preview',
                          'info': 'item_details', 'versions': 'card_versions',
                          'history': 'card_history', 'settings': 'settings_panel',
                          'actions': 'inspector_panel'}, bricks)
        # Une brique de PAGE, sauf celles que le volet monte pour la card regardée (décision 6 du
        # 2026-12-08) : les briques de surface des versions et de l'historique (`card_bricks`).
        for key in set(filter(None, bricks.values())) - set(card_bricks().values()):
            self.assertTrue(BRICKS[key].is_page, key)
        named = {b['key'] for b in page_bricks(SIDE_PAGE)['bricks']}
        # …et celles que la page de base charge partout (la visionneuse ; le menu de card depuis le
        # 2026-12-08, déclaré au registre).
        everywhere = {k for k, b in BRICKS.items() if always_there(b)}
        self.assertTrue({'media_viewer', 'card_menu'} <= everywhere)
        # …et celles du volet gauche, sur toute page elles aussi (2026-12-24).
        left = {slot.brick for slot in left_slots()}
        self.assertEqual(set(filter(None, bricks.values())) | left | everywhere | set(centre_kinds(SIDE_PAGE)), named)

    def test_the_served_copies_match_the_sources(self):
        from pathlib import Path

        from django.conf import settings
        root = Path(settings.BASE_DIR)
        for rel in ('js/wama-page-controls.js', 'css/wama-page-controls.css', 'js/wama-panel-layout.js',
                    'js/wama-brick-palette.js', 'js/wama-layout.js',
                    'js/surfaces/brick-card-history.js', 'js/surfaces/wama-surface.js',
                    'js/wama-brick-layout.js'):
            served = root / 'staticfiles' / 'common' / rel
            if not served.exists():
                self.skipTest('pas de copie servie dans cet arbre')
            self.assertEqual((root / 'wama' / 'common' / 'static' / 'common' / rel).read_bytes(),
                             served.read_bytes(), rel)


class AppPagesTest(TestCase):
    """2026-11-15 (Fabien : « la distinction entre la page file d'attente d'une app, la preview, la
    page d'édition ») — the card of an app on the applications page says its PAGES, read from what
    it registers : its queue and domains, then its edit pages, each with what it is kept for, its
    bricks and its key preset. Generic : every app of the catalog, every registered surface ; the
    viewer is no page of an app (a brick of every page, set on the bricks page)."""

    def test_every_edit_page_is_listed_under_its_app_with_its_bricks_and_its_keys(self):
        from wama.common.app_registry import APP_CATALOG
        from wama.common.surfaces import BRICKS, SURFACES, load_all
        from wama.common.utils.app_modes import get_domains
        from wama.common.utils.volet import app_pages
        load_all()
        self.assertTrue(any(s.app in APP_CATALOG for s in SURFACES.values()))
        with_keys = 0
        for app in APP_CATALOG:
            pages = app_pages(app)
            own = [s for s in SURFACES.values() if s.app == app]
            with self.subTest(app=app):
                self.assertEqual([s.id for s in own], [p['id'] for p in pages['edit']])
                self.assertEqual(len(get_domains(app)), len(pages['domains']))
                for surface, page in zip(own, pages['edit']):
                    self.assertEqual({BRICKS[s.brick].name for s in surface.slots}, set(page['bricks']))
                    self.assertNotIn(BRICKS['media_viewer'].name, page['bricks'])
                    self.assertEqual(sorted(BRICKS[b].name for b in surface.keymap()),
                                     sorted(k['brick'] for k in page['keys']))
                    self.assertEqual(bool(surface.only), bool(page['reserved']))
                    with_keys += len(page['keys'])
        self.assertTrue(with_keys, 'at least one edit page keeps its keys by a preset')
        # What a preset shows is the keys AS THE PAGE READS THEM, not the defaults.
        correct = next(p for app in APP_CATALOG for p in app_pages(app)['edit']
                       if SURFACES[p['id']].keymap())
        self.assertTrue(all(' — ' in line for k in correct['keys'] for line in k['shortcuts']))

    def test_the_applications_page_serves_them_and_its_card_draws_a_row_per_page(self):
        import json
        import re

        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from py_mini_racer import MiniRacer
        self.client.force_login(get_user_model().objects.create_user('app-pages', password='x'))
        page = self.client.get(reverse('common:apps_catalog')).content.decode('utf-8', 'replace')
        data = json.loads(re.search(r'<script id="apps-data" type="application/json">(.*?)</script>',
                                    page, re.S).group(1))
        self.assertTrue(all('pages' in item for item in data))
        self.assertIn('rowsFrom: function (a)', page)
        self.assertIn(reverse('common:ui_bricks_catalog'), page, 'the keys are set on the bricks page')
        # The generic « rows computed from the data » of the detail renderer, played in V8.
        v8 = MiniRacer()
        from pathlib import Path

        from django.contrib.staticfiles import finders
        v8.eval('var window = {}; var document = {createElement: function () { return {}; }};'
                + Path(finders.find('common/js/wama-inspector-autofill.js')).read_text(encoding='utf-8'))
        html = v8.eval('''window.WamaDetails.renderSections({list: [{n: "A", b: ["x", "y"]}, {n: "B", b: []}]},
            [{section: "Pages", rowsFrom: function (d) { return d.list.map(function (p) {
                return {k: p.n, v: p.b}; }); }},
             {section: "Rien", rowsFrom: function () { return []; }}])''')
        self.assertIn('Pages', html)
        self.assertIn('x, y', html)
        self.assertNotIn('>B<', html, 'an empty row is not drawn')
        self.assertNotIn('Rien', html, 'a section without a row is not drawn')
        # A declared description is read aloud by the common voice (2026-12-06).
        self.assertEqual('<p class="wai-desc" data-wama-listen="text">Un texte</p>', v8.eval(
            'window.WamaDetails.renderSections({d: "Un texte"}, [{description: "d"}])'))
