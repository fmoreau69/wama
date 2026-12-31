"""INSPECTEUR DE REGISTRE — le détail d'un élément dans le volet, sur les pages de liste.

Demande de Fabien (2026-09-08) : « certaines pages de registres ou listes comme les licences
n'utilisent pas l'inspecteur contextuel pour permettre d'avoir accès au détail des informations
de chaque élément ».

⚠ MON RELEVÉ DE LA VEILLE ÉTAIT FAUX, et la correction est instructive : j'avais annoncé
« journal, apps, backends, external_sources l'ont » en comptant les MENTIONS de
`wama-inspector` dans le gabarit (lien CSS, commentaire). Mesuré le 2026-09-09 sur les
MONTAGES (`WamaInspector.init`) : `backends` n'en avait aucun. Le périmètre réel était de CINQ
pages, pas quatre. *Une mesure par motif oriente, elle ne conclut pas.*

CE QUE CES TESTS TIENNENT — le câblage, en trois maillons qui ne se déduisent pas l'un de
l'autre, et dont chacun a manqué au premier essai :
  1. le VOLET existe (les 4 pages déclaraient `VOLET_AUCUN` : aucun panneau du tout) ;
  2. l'élément porte `data-id` (contrat de SÉLECTION de l'inspecteur — sans lui la surbrillance
     s'applique et le panneau reste vide, mesuré) ;
  3. la FEUILLE de `WamaDetails` est chargée globalement (sinon les lignes clé/valeur se rendent
     COLLÉES : « Registremodel », mesuré au navigateur).
Le comportement, lui, s'atteste au navigateur — un `.js` ne casse que là.
"""
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase

RACINE = Path(settings.BASE_DIR)
COMMUN = RACINE / 'wama' / 'common' / 'templates' / 'common'

#: Les pages qui ont gagné l'inspecteur de registre le 2026-09-09, et le sélecteur déclaré.
PAGES = {
    'licenses.html': ('.wama-cat-card',),
    'registres.html': ('.wama-cat-card',),
    'skills.html': ('.wama-cat-card',),
    'backends.html': ('.wama-cat-card',),
    'rag.html': ('.wama-cat-card',),
    # 2026-10-16 : la page des briques UI naît avec son volet de détail.
    'ui_bricks.html': ('.wama-cat-card',),
    # 2026-12-25 : la page des langues naît avec son volet de détail.
    'languages.html': ('.wama-cat-card',),
}


def _templates():
    """Les gabarits des trois mondes, jumelles du bac à sable exclues (copies de leur source)."""
    import re
    twin = re.compile(r'/[a-z]+_\d\d/')
    for root in ('wama', 'wama_lab', 'wama_data'):
        for page in sorted((RACINE / root).rglob('templates/**/*.html')):
            if not twin.search(page.as_posix()):
                yield page


#: The pieces that carry the attribute without being a page : the host (its comment quotes it), the grid.
PIECES = ('_inspector_registre.html', '_catalog_grid.html', 'catalog_page.html')


def _source(page):
    """The template as its page writes it, the common GRID rendered in place (2026-12-30) : the container a page
    declares is an attribute of that piece (`inspecte=True`), no longer written by hand in every template. And with it
    the page it EXTENDS (`catalog_page.html`, 2026-12-30) : what the common form gives, the page has."""
    import re

    from django.template import Context, Template
    text = page.read_text(encoding='utf-8')
    parent = re.search(r"\{% extends 'common/([\w/]+\.html)' %\}", text)
    if parent:
        given = _source(COMMUN / parent.group(1))
        for block, own in re.findall(r"\{% block (\w+) %\}(.*?)\{% endblock %\}", text, flags=re.S):
            if 'block.super' in own:                       # the page ADDS to its parent there, it keeps what it gives
                continue
            given = re.sub(r"\{% block " + block + r" %\}.*?\{% endblock %\}", '', given, flags=re.S)
        text += given
    return re.sub(r"\{% include 'common/_catalog_grid\.html'[^%]*%\}",
                  lambda tag: Template(tag.group(0)).render(Context()), text)


def _registry_pages():
    """Les PAGES qui incluent l'hôte du détail (le partiel lui-même exclu)."""
    return [p for p in _templates() if p.name not in PIECES and "_inspector_registre.html" in _source(p)]


class CablageDeLInspecteurDeRegistreTest(SimpleTestCase):

    def _lire(self, nom):
        return _source(COMMUN / nom)

    def test_chaque_page_declare_son_conteneur_et_son_hote(self):
        manques = []
        for nom, selecteurs in PAGES.items():
            src = self._lire(nom)
            if 'data-wama-inspecte' not in src:
                manques.append(f"{nom} : aucun conteneur `data-wama-inspecte`")
            if "_inspector_registre.html" not in src:
                manques.append(f"{nom} : l'hôte du détail n'est pas inclus")
            for sel in selecteurs:
                if f'data-wama-inspecte="{sel}"' not in src:
                    manques.append(f"{nom} : sélecteur {sel!r} non déclaré")
        self.assertEqual([], manques, "\n".join(manques))

    def test_aucune_page_ne_monte_l_inspecteur_DEUX_fois(self):
        """Auto-montage ET `init` manuel sur la même page monteraient deux inspecteurs sur le
        même conteneur : deux sélections concurrentes, dont une seule rendrait."""
        doubles = []
        for nom in sorted(p.name for p in COMMUN.glob('*.html')):
            src = self._lire(nom)
            if 'data-wama-inspecte' in src and 'WamaInspector.init' in src:
                doubles.append(nom)
        self.assertEqual([], doubles, f"pages à double montage : {doubles}")

    def test_les_elements_portent_data_id(self):
        """⚠ Contrat de SÉLECTION : `wama-inspector.js` ne sélectionne que sur `data-id`
        (`if (card && card.dataset.id)`). Sans lui, le clic pose la surbrillance et le panneau
        reste sur son texte d'invite — mesuré au navigateur avant correction."""
        manques = []
        for nom in PAGES:
            src = self._lire(nom)
            if 'data-id=' not in src:
                manques.append(f"{nom} : aucun `data-id` — la sélection ne peut pas aboutir")
        self.assertEqual([], manques, "\n".join(manques))

    def test_la_feuille_de_WamaDetails_est_GLOBALE(self):
        """Une brique globale et une feuille par page finissent par diverger.

        `WamaDetails` est chargé par `base.html` depuis toujours ; sa feuille l'était par TROIS
        pages seulement. Les cinq nouvelles rendaient donc des lignes clé/valeur collées.
        """
        base = (RACINE / 'wama' / 'templates' / 'base.html').read_text(encoding='utf-8')
        self.assertIn('wama-inspector-autofill.css', base,
                      "la feuille de `WamaDetails` n'est plus chargée globalement")

    def test_les_quatre_pages_ont_RECUPERE_un_volet(self):
        """Elles déclaraient `VOLET_AUCUN` (retrait délibéré du 2026-08-22, qui supprimait 51
        cadres vides). On ne rouvre que ce qu'on REMPLIT : `medias=False, actions=False`."""
        vues = (RACINE / 'wama' / 'common' / 'views.py').read_text(encoding='utf-8')
        for vue in ('licenses_catalog_view', 'registres_view', 'skills_catalog_view', 'rag_view',
                    'ui_bricks_view'):
            i = vues.find(f'def {vue}(')
            self.assertNotEqual(-1, i, f"vue {vue} introuvable")
            corps = vues[i:vues.find('\ndef ', i + 1)]
            with self.subTest(vue=vue):
                self.assertIn('volet(medias=False, actions=False)', corps,
                              f"{vue} ne déclare pas le volet réduit attendu")
                self.assertNotIn('VOLET_AUCUN', corps,
                                 f"{vue} déclare encore VOLET_AUCUN : pas de volet, donc pas "
                                 f"d'hôte pour le détail")

    def test_le_deriveur_ne_fabrique_pas_de_libelles_depuis_des_classes_CSS(self):
        """Un repli qui nommerait ses lignes d'après `.rag-niveau` afficherait « Rag niveau » :
        l'implémentation fuirait dans l'interface. Le repli rend un RÉSUMÉ, pas une fiche."""
        js = (RACINE / 'wama' / 'common' / 'static' / 'common' / 'js'
              / 'wama-inspector.js').read_text(encoding='utf-8')
        self.assertIn('donnees.resume', js)
        self.assertIn('autoInitRegistres', js)
        # L'hôte est déclaré comme hôte d'ACTIONS : c'est ce qui fait courir `fillActions`.
        self.assertIn("ids: { actions: 'inspectorRegistreDetail' }", js)

    def test_every_page_hosting_the_detail_names_its_container_and_ids(self):
        """GÉNÉRIQUE (2026-11-07) : toute page des trois mondes qui inclut l'hôte du détail
        déclare son conteneur `data-wama-inspecte` et des `data-id` — sinon le volet reste sur
        son invite. La liste `PAGES` ci-dessus n'a pas vu `memories.html`, qui incluait l'hôte
        depuis le 2026-09-09 sans aucun conteneur : un souvenir cliqué ne montrait rien."""
        missing = []
        for page in _registry_pages():
            src = _source(page)
            rel = page.relative_to(RACINE).as_posix()
            if 'data-wama-inspecte' not in src:
                missing.append(f"{rel} : hôte inclus, aucun conteneur `data-wama-inspecte`")
            if 'data-id=' not in src and not self._drawn_with_ids(page):
                missing.append(f"{rel} : aucun `data-id` — la sélection ne peut pas aboutir")
        self.assertEqual([], missing, "\n".join(missing))

    @staticmethod
    def _drawn_with_ids(page):
        """The media library (2026-12-30) : its elements are drawn by the page's own script, which gives them their id."""
        import re
        own = page.parents[2] / 'static'
        scripts = [own / name for name in re.findall(r"static_v? '([\w/.-]+\.js)'", page.read_text(encoding='utf-8'))]
        return any(re.search(r"data-id=\"\$\{|dataset\.id\s*=[^=]", script.read_text(encoding='utf-8')) for script in scripts if script.exists())

    def test_every_page_declaring_a_container_includes_the_host(self):
        """L'inverse : un conteneur sans hôte pose la surbrillance et ne montre rien."""
        sources = {p: _source(p) for p in _templates()}
        hosts = lambda text: '_inspector_registre.html' in text                                  # noqa: E731
        orphans = []
        for page, text in sources.items():
            if page.name in PIECES or 'data-wama-inspecte=' not in text or hosts(text):
                continue
            # A piece (`_supervision.html`) holds the container of the PAGES that include it : theirs is the host.
            around = [t for t in sources.values() if f"/{page.name}'" in t] if page.name.startswith('_') else []
            if not around or not all(map(hosts, around)):
                orphans.append(page.relative_to(RACINE).as_posix())
        self.assertEqual([], orphans)

    def test_staticfiles_sert_la_meme_brique(self):
        for rel in ('common/js/wama-inspector.js', 'common/css/wama-inspector-autofill.css'):
            source = RACINE / 'wama' / 'common' / 'static' / rel
            servi = RACINE / 'staticfiles' / rel
            with self.subTest(fichier=rel):
                self.assertTrue(servi.exists(), f"{rel} absent de staticfiles/")
                self.assertEqual(source.read_text(encoding='utf-8'),
                                 servi.read_text(encoding='utf-8'),
                                 f"{rel} : staticfiles/ diverge de la source")


class ServedRegistryPagesTest(TestCase):
    """La PAGE servie porte le volet, l'hôte du détail et le conteneur (2026-11-07) — les
    catalogues des librairies et des fonctions, qui déclaraient `VOLET_AUCUN` depuis le
    2026-08-22, et les souvenirs, dont l'hôte n'avait aucun conteneur."""

    # Les LIBRAIRIES en sont sorties le 2026-11-08 : leur fiche n'est plus DÉRIVÉE de la tuile,
    # elle est DÉCLARÉE (schéma de `library-catalog.js`, gestes compris — `WAMA_VOLETS §2` point 2),
    # comme les sources externes ; la page servie est gardée par `tests_library_actions`.
    PAGES = ('model_manager:functions_catalog', 'common:memories')

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model
        cls.account = get_user_model().objects.create_superuser(
            username='registry_inspector', email='registry@test.local', password='x')

    def setUp(self):
        self.client.force_login(self.account)

    def test_the_served_page_hosts_the_detail_of_the_clicked_element(self):
        from django.urls import reverse
        for name in self.PAGES:
            with self.subTest(page=name):
                html = self.client.get(reverse(name)).content.decode()
                self.assertIn('id="wama-right-panel"', html, 'aucun volet rendu')
                self.assertIn('id="inspectorRegistreDetail"', html, "hôte du détail absent")
                self.assertIn('data-wama-inspecte=', html, 'aucun conteneur inspecté')
