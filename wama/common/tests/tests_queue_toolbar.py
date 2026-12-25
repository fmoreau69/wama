"""Barre d'outils COMMUNE de la file (`common/_queue_toolbar.html`) — invariants de SURFACE.

Le tri et le filtre eux-mêmes sont tenus par `tests_queue_sort.py` (la brique
`apply_queue_sort_filter`). Ici on tient la barre en tant qu'objet rendu : où elle se place,
et ce qu'elle offre.

POURQUOI CE FICHIER (2026-09-08, signalé par Fabien : « dans l'Imager Image et Vidéo, la barre
tri/filtrage/actions se retrouve à côté des cards en mode mosaïque au lieu d'être au-dessus »).

La barre doit être incluse AVANT le conteneur `.wama-queue-*`, jamais dedans. En mosaïque ce
conteneur passe en `display:grid` : une barre incluse à l'intérieur devient une CELLULE de la
grille. Mesuré au navigateur ce jour, sur `/imager/` : 592 px de large en mode ligne, **290 px
en mosaïque** — soit exactement une colonne, à côté de la première card.

Le défaut n'existait QUE dans l'imager (ses deux files) et sa jumelle : les 11 autres files du
parc, et le générateur (`templates_gen.py`), placent la barre avant le conteneur. Rien ne le
disait — d'où ce contrôle, qui mesure l'IMBRICATION RÉELLE (profondeur de `<div>`) et non
l'ordre des lignes : une barre écrite plus haut dans le fichier peut très bien être imbriquée
plus profond.
"""
import json
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase

RACINE = Path(settings.BASE_DIR)

RE_OUVRE = re.compile(r'<div\b', re.I)
RE_FERME = re.compile(r'</div\s*>', re.I)
RE_COMMENTAIRE_LIGNE = re.compile(r'\{%\s*comment\s*%\}.*?\{%\s*endcomment\s*%\}', re.S)


def _jumelles():
    """Labels des jumelles de bac à sable — gabarits GÉNÉRÉS, exemptés.

    Même argument que `tests_queue_dnd._jumelles` : on teste la fabrique, pas son artefact.
    Le générateur est tenu par `test_le_generateur_place_la_barre_avant_le_conteneur`.
    """
    fichier = RACINE / 'wama' / 'sandbox_apps.json'
    if not fichier.exists():
        return set()
    try:
        return {e['label'] for e in json.loads(fichier.read_text(encoding='utf-8'))
                if e.get('label')}
    except (ValueError, KeyError):
        return set()


def barres_imbriquees_dans_une_file(texte: str):
    """Lignes des `include` de barre qui tombent DANS un conteneur `.wama-queue-*`.

    On suit la profondeur de `<div>` en ignorant les `<div>` qui n'apparaissent que dans un
    commentaire `{% comment %}…{% endcomment %}` d'une seule ligne (les gabarits du parc en
    contiennent, et les compter décalerait la profondeur).
    """
    profondeur = 0
    ouverts = []            # (ligne_du_conteneur, profondeur_avant_son_ouverture)
    coupables = []
    for n, ligne in enumerate(texte.splitlines(), 1):
        nu = RE_COMMENTAIRE_LIGNE.sub('', ligne)
        est_file = 'class="wama-queue-' in nu
        if 'include' in nu and '_queue_toolbar.html' in nu and ouverts:
            coupables.append((n, ouverts[-1][0]))
        ouvre = len(RE_OUVRE.findall(nu))
        if est_file and ouvre:
            ouverts.append((n, profondeur))
        profondeur += ouvre - len(RE_FERME.findall(nu))
        while ouverts and profondeur <= ouverts[-1][1]:
            ouverts.pop()
    return coupables


class PlacementDeLaBarreTest(SimpleTestCase):
    """La barre est AU-DESSUS de la file, dans les deux dispositions."""

    def test_aucune_barre_de_file_n_est_imbriquee_dans_son_conteneur(self):
        jumelles = _jumelles()
        defauts = []
        vus = 0
        gabarits = sorted((RACINE / 'wama').glob('*/templates/*/index.html'))
        gabarits += sorted((RACINE / 'wama_lab').glob('*/templates/*/index.html'))
        # La FILE commune (2026-10-20) porte la barre des pages qui l'incluent : elle est
        # mesurée comme elles, et chaque page qui l'inclut compte comme une page à barre.
        piece = RACINE / 'wama' / 'common' / 'templates' / 'common' / '_queue.html'
        for gabarit in gabarits + [piece]:
            if gabarit != piece and gabarit.parts[-4] in jumelles:
                continue
            texte = gabarit.read_text(encoding='utf-8')
            if '_queue_toolbar.html' not in texte and "'common/_queue.html'" not in texte:
                continue
            vus += gabarit != piece
            for ligne, conteneur in barres_imbriquees_dans_une_file(texte):
                defauts.append(
                    f"{gabarit.relative_to(RACINE)}:{ligne} — barre incluse DANS le conteneur "
                    f"de file ouvert l.{conteneur} : en mosaïque elle devient une cellule de "
                    f"la grille, à côté des cards")
        self.assertEqual([], defauts, "\n".join(defauts))
        # Garde anti-vide : un glob qui ne trouve plus rien rendrait ce test vert sans mesurer.
        self.assertGreaterEqual(vus, 10, f"seulement {vus} gabarit(s) à barre relevé(s)")

    def test_le_detecteur_voit_le_defaut_qu_il_est_cense_voir(self):
        """CONTRE-ÉPREUVE — sans elle, le test ci-dessus pourrait être vert par impuissance.

        On rejoue la forme EXACTE que l'imager portait avant le correctif du 2026-09-08.
        """
        fautif = (
            '<div class="row">\n'
            '  <div class="col-12">\n'
            '    <div id="q" class="wama-queue-list" data-wama-dnd="x">\n'
            "      {% include 'common/_queue_toolbar.html' with q_sort=q_sort %}\n"
            '    </div>\n'
            '  </div>\n'
            '</div>\n')
        self.assertEqual([(4, 3)], barres_imbriquees_dans_une_file(fautif))

        correct = (
            "{% include 'common/_queue_toolbar.html' with q_sort=q_sort %}\n"
            '<div id="q" class="wama-queue-list" data-wama-dnd="x">\n'
            '</div>\n')
        self.assertEqual([], barres_imbriquees_dans_une_file(correct))

    def test_le_generateur_place_la_barre_avant_le_conteneur(self):
        """La chaîne de génération ne doit pas semer le défaut dans les apps futures.

        Elle était déjà juste (`templates_gen.py` émet la barre puis le conteneur) — c'est
        justement ce qui a permis d'attribuer le défaut au gabarit écrit à la main de l'imager
        plutôt qu'à la brique. On l'ancre pour que ça reste vrai.
        """
        source = (RACINE / 'wama' / 'common' / 'manifests' / 'codegen'
                  / 'templates_gen.py').read_text(encoding='utf-8')
        # Depuis le 2026-10-20 le générateur inclut la FILE commune : c'est elle qui place.
        self.assertIn("include 'common/_queue.html'", source,
                      "le générateur n'inclut plus la file commune")
        source = (RACINE / 'wama' / 'common' / 'templates' / 'common'
                  / '_queue.html').read_text(encoding='utf-8')
        source = RE_COMMENTAIRE_LIGNE.sub('', source)
        barre = source.find("_queue_toolbar.html")
        conteneur = source.find('class="wama-queue-')
        self.assertNotEqual(-1, barre, "le générateur n'émet plus de barre d'outils de file")
        self.assertNotEqual(-1, conteneur, "le générateur n'émet plus de conteneur de file")
        self.assertLess(barre, conteneur,
                        "le générateur émettrait la barre DANS le conteneur de file")


class RegistreDOutilsTest(SimpleTestCase):
    """La barre GÉNÉRALE : un registre d'outils, des profils (`common/toolbar.py`).

    Demande de Fabien (2026-09-08) : une barre commune offrant l'UNION des outils, que les
    surfaces tirent « de façon globale, pas par app ». Ces tests tiennent les trois promesses
    qui rendent l'union vraie : chaque outil RENDIT quelque chose, chaque profil ne tire que des
    outils connus, et les deux barres historiques DÉLÈGUENT au lieu de recopier.
    """

    def test_chaque_outil_du_registre_a_son_partial(self):
        from django.template.loader import get_template
        from django.template import TemplateDoesNotExist
        from wama.common.toolbar import OUTILS

        manquants = []
        for cle, outil in sorted(OUTILS.items()):
            try:
                get_template(outil.partial)
            except TemplateDoesNotExist:
                manquants.append(f"{cle} → {outil.partial}")
        self.assertEqual([], manquants, "\n".join(manquants))

    def test_chaque_profil_ne_tire_que_des_outils_connus(self):
        from wama.common.toolbar import PROFILS, outils_du_profil

        for profil in PROFILS:
            outils = outils_du_profil(profil)          # lève si une clé est inconnue
            self.assertTrue(outils, f"profil {profil!r} sans aucun outil")

    def test_aucun_outil_orphelin(self):
        """Un outil qu'aucun profil ne tire est du markup MORT — il ne se voit nulle part."""
        from wama.common.toolbar import OUTILS, PROFILS

        tires = {cle for p in PROFILS.values() for cle in p['outils']}
        orphelins = sorted(set(OUTILS) - tires)
        self.assertEqual([], orphelins,
                         f"outils déclarés mais tirés par aucun profil : {orphelins}")

    def test_un_profil_inconnu_leve_au_lieu_de_rendre_une_barre_plausible(self):
        from wama.common.toolbar import outils_du_profil

        with self.assertRaises(KeyError):
            outils_du_profil('registres')              # au pluriel : la faute de frappe typique

    def test_les_douze_files_offrent_la_recherche(self):
        """L'outil demandé le 2026-09-08. Une clé au registre, et les douze files l'ont.

        Ancré ici parce que c'est exactement le genre d'ajout qu'un futur remaniement de profil
        retirerait sans que rien ne le dise : la barre continuerait de rendre, en silence.
        """
        from wama.common.toolbar import PROFILS

        self.assertIn('recherche', PROFILS['file']['outils'])
        self.assertIn('recherche', PROFILS['registre']['outils'],
                      "la recherche des registres était le point de départ — elle doit rester")

    def test_un_libelle_repliable_a_TOUJOURS_son_title(self):
        """Le repli en icônes et l'infobulle se posent ENSEMBLE, jamais l'un sans l'autre.

        La barre de file replie ses libellés d'action sous 1160 px de conteneur
        (`wama-filter-bar.css`, container query) pour tenir sur une ligne volets ouverts —
        mesuré : les trois libellés pèsent 432 px, le reste de la barre 724, et la
        configuration la plus courante n'offre que ~888 px. Un libellé masqué sans `title`
        laisserait un bouton MUET : l'utilisateur verrait une icône sans savoir ce qu'elle fait,
        et rien ne planterait.

        Mesuré le 2026-09-08 sur les 12 barres du parc : 36 boutons d'action, 36 libellés
        repliables, 0 muet. Ce test est ce qui garde ce 0.
        """
        from django.template.loader import render_to_string

        rendu = render_to_string('common/_queue_actions.html', {
            'start_id': 'x-start', 'clear_id': 'x-clear', 'download_id': 'x-dl',
            'show_download': True,
        })
        libelles = rendu.count('class="wama-btn-label"')
        titres = rendu.count('title="')
        self.assertGreaterEqual(libelles, 3, "les trois actions globales doivent être enrobées")
        self.assertGreaterEqual(titres, libelles,
                                f"{libelles} libellé(s) repliable(s) pour seulement {titres} "
                                f"title — un bouton deviendra muet au repli")

        # La brique commune du ⬇ enrobe aussi son libellé : sans ça, l'app qui passe par elle
        # (`app` + `download_url`) garderait un libellé non repliable et casserait la ligne.
        dl = (RACINE / 'wama' / 'common' / 'templates' / 'common'
              / '_download_button.html').read_text(encoding='utf-8')
        self.assertNotIn('{% if label %} {{ label }}{% endif %}', dl,
                         "une branche de `_download_button.html` rend son libellé sans enrobage")
        self.assertEqual(4, dl.count('class="wama-btn-label"'),
                         "les 4 branches de `_download_button.html` doivent enrober leur libellé")

    def test_les_deux_barres_historiques_DELEGUENT_a_la_barre_generale(self):
        """`_queue_toolbar.html` et `_filter_bar.html` restent des FAÇADES.

        C'est ce qui garantit que les 27 pages appelantes n'ont rien à changer. Si quelqu'un
        y recopie du markup, l'union est défaite sans qu'aucune page ne casse — donc sans que
        personne ne le voie. D'où une assertion sur la délégation elle-même.
        """
        base = RACINE / 'wama' / 'common' / 'templates' / 'common'
        for fichier, profil in (('_queue_toolbar.html', 'file'),
                                ('_filter_bar.html', 'registre')):
            texte = (base / fichier).read_text(encoding='utf-8')
            self.assertIn(f"include 'common/_toolbar.html' with profil='{profil}'", texte,
                          f"{fichier} ne délègue plus à la barre générale")
            # …et ne rend rien par elle-même : hors commentaire, la délégation est SEULE.
            hors_commentaire = re.sub(r'\{%\s*comment\s*%\}.*?\{%\s*endcomment\s*%\}', '',
                                      texte, flags=re.S).strip()
            self.assertEqual(1, hors_commentaire.count('{%'),
                             f"{fichier} contient autre chose que la délégation :\n{hors_commentaire}")


class RegistryLayoutTest(TestCase):
    """Les tuiles de REGISTRE prennent la disposition Ligne / Mosaïque des files (décision de Fabien
    du 2026-12-08, CARD_DESIGN §4bis) : le même outil et le même geste, une préférence à part, et
    seul le DÉFAUT diffère — la mosaïque, l'affichage des registres jusqu'ici. Partager
    `card_layout` aurait fait passer en ligne les registres de presque tous les comptes."""



    def test_the_registry_bar_offers_the_layout_tool_bound_to_its_own_preference(self):
        from django.template.loader import render_to_string
        from wama.common.toolbar import PROFILS

        self.assertIn('disposition', PROFILS['registre']['outils'])
        registry = render_to_string('common/_filter_bar.html', {'cible': '.wama-cat-card'})
        queue = render_to_string('common/_queue_toolbar.html', {})
        self.assertIn('data-layout-pref="registry_layout" hidden', registry,
                      'born hidden: the script shows it only over tiles (a table has nothing to lay out)')
        self.assertIn('data-layout-pref="card_layout"', queue)
        self.assertNotIn('registry_layout', queue)

    def test_the_two_preferences_are_saved_apart_with_their_own_default(self):
        from django.contrib.auth import get_user_model
        from django.test import Client
        from django.urls import reverse
        from wama.accounts.models import UserProfile

        user = get_user_model().objects.create_user('registry_layout_profile', password='x')
        profile, _ = UserProfile.objects.get_or_create(user=user)
        self.assertEqual(('list', 'grid'), (profile.card_layout, profile.registry_layout))
        client = Client()
        client.force_login(user)
        page = client.get(reverse('common:themes_catalog')).content.decode()
        self.assertIn('data-registry-layout="grid"', page)
        answer = client.post('/accounts/profile/layout/', json.dumps({'registry_layout': 'list'}),
                             content_type='application/json')
        self.assertEqual(200, answer.status_code)
        profile.refresh_from_db()
        self.assertEqual(('list', 'list'), (profile.card_layout, profile.registry_layout))
        self.assertIn('data-registry-layout="list"', client.get(reverse('common:themes_catalog')).content.decode())
        self.assertEqual(400, client.post('/accounts/profile/layout/', json.dumps({'registry_layout': 'x'}),
                                          content_type='application/json').status_code)

    def test_the_common_sheet_lays_out_the_tiles_from_the_body_preference(self):
        css = (RACINE / 'wama' / 'common' / 'static' / 'common' / 'css' / 'wama-catalog.css').read_text(encoding='utf-8')
        # Only where the page carries the tool : a tile page without a toolbar keeps its mosaic.
        self.assertIn('body[data-registry-layout="list"]:has([data-layout-pref="registry_layout"]) '
                      '.wama-cat-grid { grid-template-columns: 1fr; }', css)
        js = (RACINE / 'wama' / 'common' / 'static' / 'common' / 'js' / 'wama-queue.js').read_text(encoding='utf-8')
        self.assertIn("document.body.dataset.registryLayout = layout", js)

    #: A fake page for `wama-queue.js` under V8 : toolbars (`[data-layout-pref]` groups), queues
    #: and registry tiles, a body, and the posts sent to the profile.
    LAYOUT_V8 = """
    var posts = [];
    function classes(initial) {
      var set = initial.slice();
      return { contains: function (c) { return set.indexOf(c) >= 0; },
               toggle: function (c, on) { var i = set.indexOf(c); if (on && i < 0) set.push(c);
                                          if (!on && i >= 0) set.splice(i, 1); },
               list: set };
    }
    function button(layout) {
      var b = { dataset: { layout: layout }, classList: classes([]), clicks: [] };
      b.addEventListener = function (type, f) { b.clicks.push(f); };
      b.click = function () { b.clicks.forEach(function (f) { f(); }); };
      return b;
    }
    function toolbar(pref, hidden) {
      var buttons = [button('list'), button('grid')];
      return { dataset: { layoutPref: pref }, hidden: !!hidden, buttons: buttons,
               querySelectorAll: function () { return buttons; } };
    }
    function queue(layout) { return { classList: classes(['wama-queue-' + layout]) }; }
    var page = { toolbars: [], queues: [], tiles: false, statusTools: [] };
    function statusTool(sort, ticked) {
      function node(extra) { extra.on = {}; extra.addEventListener = function (t, f) { extra.on[t] = f; }; return extra; }
      var names = { draft: 'Brouillon', running: 'En cours', failure: 'Échec' };
      var tool = node({ dataset: { sort: sort }, label: { dataset: { all: 'Tous les statuts' } }, all: node({}) });
      tool.boxes = Object.keys(names).map(function (k) {
        return node({ value: k, checked: ticked.indexOf(k) >= 0, parentNode: { textContent: ' ' + names[k] + ' ' } }); });
      tool.querySelectorAll = function () { return tool.boxes; };
      tool.querySelector = function (s) { return s === '.wama-status-label' ? tool.label : tool.all; };
      tool.tick = function (i, on) { tool.boxes[i].checked = on; tool.boxes[i].on.change(); };
      return tool;
    }
    var document = { cookie: 'csrftoken=t', readyState: 'loading', addEventListener: function () {},
      body: { dataset: { registryLayout: 'grid' } },
      querySelector: function (s) { return s === '.wama-cat-grid' && page.tiles ? {} : null; },
      querySelectorAll: function (s) {
        if (s === '[data-layout-pref]') return page.toolbars;
        if (s === '.wama-queue-list, .wama-queue-grid') return page.queues;
        if (s === '.wama-status-filter') return page.statusTools;
        return [];
      } };
    var window = { location: { href: 'http://t/' } };
    var fetch = function (url, init) { posts.push(JSON.parse(init.body)); return { catch: function () {} }; };
    function active(t) { return t.buttons.filter(function (b) { return b.classList.contains('active'); })
                                         .map(function (b) { return b.dataset.layout; }); }
    """

    def _layout_page(self, script):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv')
        v8 = MiniRacer()
        v8.eval(self.LAYOUT_V8)
        v8.eval((RACINE / 'wama' / 'common' / 'static' / 'common' / 'js' / 'wama-queue.js').read_text(encoding='utf-8'))
        v8.eval(script + '; window.WamaQueue.initLayoutToggle();')
        return v8

    def test_two_queue_toolbars_stay_one_set_of_buttons(self):
        """A page with two queues has two toolbars (enhancer, imager) : a click in one re-lays out
        both queues AND marks the other toolbar — one set per preference, like before 2026-12-08."""
        v8 = self._layout_page("var a = toolbar('card_layout'), b = toolbar('card_layout');"
                               "page.toolbars = [a, b]; page.queues = [queue('list'), queue('list')]")
        self.assertEqual(['list'], list(v8.eval('active(b)')))
        v8.eval("a.buttons[1].click()")
        self.assertEqual(['grid'], list(v8.eval('active(b)')), 'the other toolbar follows')
        self.assertEqual(['grid', 'grid'], list(v8.eval(
            "page.queues.map(function (q) { return q.classList.contains('wama-queue-grid') ? 'grid' : 'list'; })")))
        self.assertEqual([{'card_layout': 'grid'}], list(v8.eval('posts')))

    def test_the_registry_tool_shows_only_over_tiles_and_lays_out_the_body(self):
        v8 = self._layout_page("var r = toolbar('registry_layout', true); page.toolbars = [r]")
        self.assertTrue(v8.eval('r.hidden'), 'a registry as a table keeps the tool hidden')
        v8 = self._layout_page("var r = toolbar('registry_layout', true); page.toolbars = [r]; page.tiles = true")
        self.assertFalse(v8.eval('r.hidden'))
        self.assertEqual(['grid'], list(v8.eval('active(r)')), 'the mosaic by default')
        v8.eval('r.buttons[0].click()')
        self.assertEqual('list', v8.eval('document.body.dataset.registryLayout'))
        self.assertEqual([{'registry_layout': 'list'}], list(v8.eval('posts')))

    def test_the_status_menu_applies_the_whole_choice_once_when_it_closes(self):
        """2026-12-25 : several statuses at once. One reload for the choice, none when it did not
        change, and the button names what is shown."""
        def page(ticked):
            v8 = self._layout_page(f"var t = statusTool('name', {json.dumps(ticked)});"
                                   "page.statusTools = [t]; window.location.search = ''")
            v8.eval('window.WamaQueue.initStatusFilter()')
            return v8
        v8 = page(['running'])
        self.assertEqual('En cours', v8.eval('t.label.textContent'))
        v8.eval("t.on['hidden.bs.dropdown']()")
        self.assertEqual('', v8.eval('window.location.search'), 'closed unchanged : no reload')
        v8.eval('t.tick(2, true)')
        self.assertEqual('En cours, Échec', v8.eval('t.label.textContent'))
        self.assertEqual('', v8.eval('window.location.search'), 'the menu is still open')
        v8.eval("t.on['hidden.bs.dropdown']()")
        self.assertEqual('?sort=name&filter=running,failure', v8.eval('window.location.search'))
        v8 = page(['running', 'failure'])
        v8.eval('t.all.on.click()')
        self.assertEqual('?sort=name&filter=all', v8.eval('window.location.search'))
        self.assertEqual('Tous les statuts', v8.eval('t.label.textContent'))


class PileNeighboursTest(TestCase):
    """The pile keeps N READABLE neighbours on each side of the card in front, 0 to 3, 2 by default
    (2026-12-09, decision of Fabien) — a user setting, not a profile field (`common.UserAppSetting`,
    no migration), chosen in a small menu of the pile button ; the card in front is capped to the
    height of the screen that leaves them in view."""

    def _v8(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv')
        v8 = MiniRacer()
        v8.eval(RegistryLayoutTest.LAYOUT_V8)
        v8.eval((RACINE / 'wama' / 'common' / 'static' / 'common' / 'js' / 'wama-queue.js').read_text(encoding='utf-8'))
        return v8

    def test_a_card_is_readable_while_it_is_among_the_chosen_neighbours(self):
        v8 = self._v8()
        levels = lambda n: list(v8.eval(f'[0, 1, 2, 3, 4].map(function (d) {{ return window.WamaQueue.stackLevel(d, {n}); }})'))
        self.assertEqual([0, 1, 2, 3, 3], levels(2), 'the default is the pile as it was')
        self.assertEqual([0, 3, 3, 3, 3], levels(0), 'none readable : lamellae only')
        self.assertEqual([0, 1, 3, 3, 3], levels(1))
        self.assertEqual([0, 1, 2, 2, 3], levels(3))
        self.assertEqual([1, 0, 3, 1, 1], list(v8.eval(
            "['x', '0', '3', '7', null].map(function (v) { return window.WamaQueue.stackNeighbours(v, [0, 1, 2, 3], 1); })")),
            'a value outside the declared choices keeps the current one')
        js = (RACINE / 'wama' / 'common' / 'static' / 'common' / 'js' / 'wama-queue.js').read_text(encoding='utf-8')
        for copy in ('n <= 3', 'neighbours: 2', '|| 0.35', '|| 0.6'):
            self.assertNotIn(copy, js, 'the choices, the default and the law are declared once, not copied in the script')

    def test_the_card_in_front_gets_the_screen_left_by_its_neighbours(self):
        v8 = self._v8()
        self.assertEqual(900 - 84 - 2 * 40, v8.eval('window.WamaQueue.stackRoom(900, 84, 80, 160)'))
        self.assertEqual(160, v8.eval('window.WamaQueue.stackRoom(300, 84, 200, 160)'), 'never below the floor')
        css = (RACINE / 'wama' / 'common' / 'static' / 'common' / 'css' / 'wama-inspector.css').read_text(encoding='utf-8')
        self.assertIn('max-height: var(--wama-pile-room, none);', css)

    def test_a_card_shows_a_share_of_its_own_height_that_shrinks_with_distance(self):
        """2026-12-10, Fabien : « un ratio sur la hauteur de chaque card en fonction de sa distance à
        la card focus, jamais de valeur fixe » ; « les cards se superposent à l'infini sans jamais
        d'espace entre elles »."""
        v8 = self._v8()
        strip = lambda h, d, name='null', readable='false': v8.eval(
            f'window.WamaQueue.stackStrip({h}, {d}, {{share: .5, decay: .6}}, {name}, {readable})')
        self.assertEqual(100, strip(100, 0), 'the card in front is whole')
        self.assertEqual([50, 30], [round(strip(100, 1)), round(strip(100, 2))])
        self.assertEqual(2 * strip(100, 2), strip(200, 2), 'a share of ITS height, never a fixed value')
        far = [strip(100, d) for d in range(1, 14)]
        self.assertTrue(all(a > b for a, b in zip(far, far[1:]) if b > 1), 'it shrinks with distance')
        self.assertGreaterEqual(min(far), 1, 'and never vanishes : the pile goes on')
        name = '{top: 20, bottom: 70}'
        self.assertEqual(70, strip(100, 2, name, 'true'), 'a readable neighbour shows its whole name')
        self.assertEqual(20, strip(100, 1, name, 'false'), 'beyond, only what comes before its name')
        css = (RACINE / 'wama' / 'common' / 'static' / 'common' / 'css' / 'wama-inspector.css').read_text(encoding='utf-8')
        for ratio in ('share', 'decay'):        # the law the JS reads is declared by the sheet
            self.assertIn(f'--wama-pile-{ratio}:', css)
        self.assertIn('max-height: var(--wama-pile-strip, none);', css)
        self.assertNotIn('--wama-pile-near', css, 'no fixed height left')

    def test_the_pile_is_scaled_to_the_screen_and_shows_fewer_readable_neighbours_only_when_names_do_not_fit(self):
        import json

        v8 = self._v8()
        card = lambda d: f'{{height: 500, dist: {d}, name: {{top: 20, bottom: 60}}}}'
        items = '[' + ', '.join([card(2), card(1), '{height: 400, dist: 0, name: null}', card(1), card(2), card(3)]) + ']'
        plan = lambda avail: json.loads(v8.eval(
            f'JSON.stringify(window.WamaQueue.stackPlan({items}, 2, {{share: .35, decay: .6}}, {avail}))'))
        around = lambda p: sum(s for s, d in zip(p['strips'], (2, 1, 0, 1, 2, 3)) if 0 < d <= p['neighbours'] + 1)
        wide = plan(5000)
        self.assertEqual((2, 1), (wide['neighbours'], wide['scale']), 'room to spare : the law as it is')
        mid = plan(400)
        self.assertEqual(2, mid['neighbours'])
        self.assertLess(mid['scale'], 1, 'scaled to the screen…')
        self.assertLessEqual(around(mid), 400, '…so that its neighbours stay in view')
        self.assertTrue(all(mid['strips'][i] >= 60 for i in (0, 1, 3, 4)), 'a readable neighbour keeps its name')
        self.assertEqual(1, plan(150)['neighbours'], 'fewer readable ones only when their names do not fit')

    def test_the_choice_is_saved_as_a_user_setting_and_offered_by_the_pile_button(self):
        from django.contrib.auth import get_user_model
        from django.template.loader import render_to_string
        from django.test import Client
        from django.urls import reverse
        from wama.accounts.models import UserProfile
        from wama.common.models import UserAppSetting

        user = get_user_model().objects.create_user('pile_neighbours_profile', password='x')
        profile, _ = UserProfile.objects.get_or_create(user=user)
        self.assertEqual(2, profile.pile_neighbours())
        client = Client()
        client.force_login(user)
        self.assertEqual(2, client.get(reverse('common:themes_catalog')).context['pile_neighbours'])
        answer = client.post('/accounts/profile/layout/', json.dumps({'pile_neighbours': 0}),
                             content_type='application/json')
        self.assertEqual((200, 0), (answer.status_code, answer.json()['pile_neighbours']))
        self.assertEqual(0, UserAppSetting.objects.get(user=user, app='common', name='pile_neighbours').value)
        self.assertEqual(0, client.get(reverse('common:themes_catalog')).context['pile_neighbours'])
        profile.refresh_from_db()
        self.assertFalse(profile.card_stacked, 'the pile itself is untouched')
        for wrong in (4, -1, '2', True, None):
            self.assertEqual(400, client.post('/accounts/profile/layout/', json.dumps({'pile_neighbours': wrong}),
                                              content_type='application/json').status_code, wrong)
        menu = render_to_string('common/toolbar/_pile.html',
                                {'pile_neighbours': 1, 'pile_neighbour_choices': UserProfile.PILE_NEIGHBOURS})
        self.assertIn('data-neighbours="1"', menu)
        self.assertEqual(['0', '1', '2', '3'], re.findall(r'wama-stack-neighbours-opt" data-value="(\d)"', menu))
        self.assertIn('wama-stack-btn', menu)

    def test_the_browser_verdict_names_what_is_wrong(self):
        """The rule the nightly gesture `common.keyboard_owners` applies to the pile it sees."""
        from wama.common.services.ui_smoke_layout import pile_neighbours_fault
        good = {'levels': [3, 2, 1, 0, 1, 2, 3], 'at': 3, 'neighbours': 2, 'shownNeighbours': 2,
                'room': 500, 'focus': 300, 'view': 900}
        self.assertTrue(pile_neighbours_fault(good, 'x')[0])
        none = dict(good, shownNeighbours=0)
        self.assertIn('crans', pile_neighbours_fault(none, 'x', expected=0)[1])
        self.assertTrue(pile_neighbours_fault(dict(none, levels=[3, 3, 3, 0, 3, 3, 3]), 'x', expected=0)[0])
        # 2026-12-10 : fewer readable neighbours than chosen, on a low screen only.
        fewer = dict(good, shownNeighbours=1, levels=[3, 3, 1, 0, 1, 3, 3])
        self.assertIn('pour 2 choisie', pile_neighbours_fault(fewer, 'x')[1])
        self.assertTrue(pile_neighbours_fault(fewer, 'x', small_screen=True)[0])
        # …and never a space between two cards.
        self.assertIn('espace', pile_neighbours_fault(dict(good, gaps=['1→2 : 24 px']), 'x')[1])
        self.assertIn('prend 600 px', pile_neighbours_fault(dict(good, focus=600), 'x')[1])
        self.assertIn('aucune place', pile_neighbours_fault(dict(good, room=None), 'x')[1])
        # 2026-12-09 : the process row of a v3 card took the lamella, the name went out of it.
        self.assertIn('nom sort', pile_neighbours_fault(dict(good, unnamed=['12']), 'x')[1])
        self.assertIn('ne dit pas combien', pile_neighbours_fault(dict(good, shownNeighbours=None), 'x')[1])
        # …and the room counted the window, not the box the queue scrolls in (under the fixed footer).
        self.assertIn('hors de la partie visible', pile_neighbours_fault(dict(good, hidden=['12']), 'x')[1])
        self.assertIn('aucune card', pile_neighbours_fault(None, 'x')[1])
