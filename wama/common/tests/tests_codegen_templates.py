"""Tests du GABARIT DE TEMPLATE généré (`codegen/templates_gen.py`) — marche S2bis.

Ce qui est vérifié ici est ce qui a rendu la jumelle `converter_01` VISUELLEMENT complète et
FONCTIONNELLEMENT inerte : des boutons rendus dont rien n'écoutait le clic, et un select de
format qui s'annonçait « non déclaré ». Les deux défauts ont la même forme — une facette
disponible que le gabarit ne relie à rien — et aucun contrôle mécanique ne les voyait :
`manifest_roundtrip` mesure la PROJETABILITÉ, la grille l'ADOPTION, et un écran mort passe les
deux (`WAMA_VERIFICATION §1`).

⚠ Ne pas remplacer ces assertions par des `assertIn('start_url', src)`. Une sous-chaîne dit que
le gabarit a ÉCRIT quelque chose, pas qu'il a écrit quelque chose de JUSTE : la première version
du câblage passait des variables de template au partial sans les définir, ce qui rend
exactement la même barre inerte — avec la sous-chaîne présente.
"""
import re

from django.template.loader import render_to_string
from django.test import SimpleTestCase
from django.urls import NoReverseMatch, reverse

from wama.common.manifests.codegen.templates_gen import render_index

SOURCE = 'converter'

#: Clés `options_source` qu'AUCUN des deux registres communs ne résout aujourd'hui — donc pour
#: lesquelles le resolver généré affiche son avertissement nommé, à dessein. Cette liste doit
#: DÉCROÎTRE : y ajouter une clé est une décision, pas un réflexe (résorber = déclarer la source
#: au registre commun de `wama-params.js`, jamais écrire un resolver dans une app).
#: `avatar_gallery` en est sortie le 2026-10-12 : endpoint `avatarizer:api_avatar_gallery`.
#: `backends` en est sortie le 2026-10-31 : plus aucun schéma ne la déclare (les sélecteurs de
#: moteur passent par `options_source="catalog"`, route F4b) — liste VIDE.
SOURCES_NON_RESOLUES = set()

_JS = 'wama/common/static/common/js/'


def _manifeste(app):
    from wama.common.manifests.ingest import extract
    return extract('app', app)


def _lire(chemin):
    import wama
    from pathlib import Path
    racine = Path(wama.__file__).parent.parent
    return (racine / chemin).read_text(encoding='utf-8')


def _include_queue(src):
    """Les arguments de `{% include 'common/_queue.html' … %}` du template généré — la FILE
    commune (2026-10-20), qui inclut la barre et lui passe les URLs qu'elle DÉRIVE."""
    for m in re.finditer(r'\{%\s*include\s+\'common/_queue\.html\'(.*?)%\}', src, re.S):
        return dict(re.findall(r"(\w+)='([^']*)'", m.group(1)))
    return None


def _variables_url(src):
    """Les variables posées par `{% url '<app>:<route>' as <var> %}` → nom de route."""
    return {m.group(2): m.group(1)
            for m in re.finditer(r"\{%\s*url\s+'[\w_]+:([\w_]+)'\s+as\s+([\w_]+)\s*%\}", src)}


class BarreDeFileGenereeTest(SimpleTestCase):
    """Les 3 actions globales de la file : rendues ET reliées à une route qui existe."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        manifest = _manifeste(SOURCE)
        cls.src, cls.raison = render_index(manifest) if manifest else (None, 'manifeste absent')
        if isinstance(cls.src, dict):
            cls.src = cls.src.get('index.html')

    def setUp(self):
        if not self.src:
            self.skipTest(f'index non généré pour {SOURCE} : {self.raison}')

    def test_les_trois_actions_de_file_recoivent_une_url_et_pas_seulement_un_id(self):
        # Un `id` seul est ce qui a produit trois boutons inertes : le partial le rend, l'app
        # est censée l'écouter, et un gabarit n'écrit pas de handler. Depuis le 2026-10-20 le
        # générateur inclut la FILE commune, qui passe à la barre les URLs qu'elle dérive.
        inc = _include_queue(self.src)
        self.assertIsNotNone(inc, "le gabarit n'inclut plus la file commune")
        self.assertEqual(SOURCE, inc.get('app'), "la file ne sait pas de quelle app lire les routes")
        piece = _lire('wama/common/templates/common/_queue.html')
        for arg in ('start_url=q.start_url', 'clear_url=q.clear_url', 'download_url=q.download_url'):
            self.assertIn(arg, piece, f'{arg} absent de la barre → bouton inerte (ou ⬇ désactivé)')

    def test_chaque_url_passee_est_DEFINIE_avant_l_include(self):
        # Le défaut que la sous-chaîne ne voit pas : une URL passée VIDE → le partial n'émet pas
        # l'attribut → bouton inerte, sans rien de visible au diff. On RENDS donc la file telle
        # que la page générée l'inclut, et on exige les trois attributs remplis.
        inc = _include_queue(self.src)
        html = render_to_string('common/_queue.html', {
            **inc, 'batches': [], 'q_sort': 'recent', 'q_filter': 'all'})
        qid = inc['queue_id']
        for attr in ('data-queue-start-url', 'data-queue-clear-url'):
            self.assertRegex(html, rf'{attr}="/{SOURCE}/[^"]+"', f'{attr} vide ou absent')
        self.assertRegex(html, rf'id="{qid}-download-all"', 'le ⬇ de file a perdu son id')
        self.assertIn(f'/{SOURCE}/download', html, 'le ⬇ de file sans URL (désactivé à vie)')

    def test_les_routes_citees_existent_reellement(self):
        # Un nom de route supposé produit un POST 404 muet (leçon `stop` vs `cancel`).
        for var, route in _variables_url(self.src).items():
            try:
                reverse(f'{SOURCE}:{route}')
            except NoReverseMatch:
                self.fail(f'route {SOURCE}:{route} citée par le gabarit mais introuvable')

    def test_la_brique_commune_ecoute_les_deux_attributs_emis(self):
        # L'autre moitié du contrat : le partial pose `data-queue-*-url`, `queue-actions.js`
        # doit les écouter. Deux fichiers, un seul comportement — c'est là que les câblages
        # meurent (support ≠ adoption).
        js = _lire(_JS + 'queue-actions.js')
        for attr in ('data-queue-start-url', 'data-queue-clear-url'):
            self.assertIn(f"queueAction('{attr}'", js,
                          f'{attr} émis par le partial mais pas écouté par la brique')


class PartialActionsDeFileTest(SimpleTestCase):
    """Le partial commun — les 10 apps en place ne doivent RIEN changer."""

    def _rendu(self, **ctx):
        base = {'start_id': 'aStart', 'clear_id': 'aClear',
                'download_id': 'aDl', 'show_download': True}
        base.update(ctx)
        return render_to_string('common/_queue_actions.html', base)

    def test_sans_url_le_markup_est_INCHANGE(self):
        # Rétro-compatibilité : une app qui garde son handler par id ne doit pas voir la brique
        # commune poster une seconde fois. Pas d'URL → pas d'attribut → la brique ignore.
        html = self._rendu()
        self.assertNotIn('data-queue-start-url', html)
        self.assertNotIn('data-queue-clear-url', html)

    def test_avec_url_les_boutons_portent_leur_route(self):
        html = self._rendu(start_url='/converter_01/start-all/',
                           clear_url='/converter_01/clear-all/')
        self.assertIn('data-queue-start-url="/converter_01/start-all/"', html)
        self.assertIn('data-queue-clear-url="/converter_01/clear-all/"', html)

    def test_les_urls_TRAVERSENT_la_barre_d_outils_jusqu_aux_boutons(self):
        # Le chemin RÉEL : la page inclut `_queue_toolbar.html`, qui ré-inclut les actions. Un
        # `{% include … with … only %}` posé un jour dans la barre couperait le passage sans
        # qu'aucun des tests ci-dessus ne bouge — les boutons redeviendraient inertes.
        html = render_to_string('common/_queue_toolbar.html', {
            'q_sort': 'recent', 'q_filter': 'all', 'start_id': 'aStart', 'clear_id': 'aClear',
            'download_id': 'aDl', 'show_download': True,
            'start_url': '/converter_01/start-all/', 'clear_url': '/converter_01/clear-all/',
            'download_url': '/converter_01/download-all/'})
        self.assertIn('data-queue-start-url="/converter_01/start-all/"', html)
        self.assertIn('data-queue-clear-url="/converter_01/clear-all/"', html)
        self.assertIn('href="/converter_01/download-all/"', html)

    def test_le_telechargement_reste_desactive_tant_qu_aucune_url_n_est_donnee(self):
        # `show_download=True` sans `download_url` rend un bouton DÉSACTIVÉ — c'est le partial
        # qui le décide, pas un bug d'app : c'est ce qui rendait ⬇ mort sur la jumelle.
        self.assertIn('disabled', self._rendu())
        self.assertIn('href="/converter_01/download-all/"',
                      self._rendu(download_url='/converter_01/download-all/'))


class ParitEDesEtagesDeFileTest(SimpleTestCase):
    """LOT et FILE partagent UN algorithme — l'étage du bas ne peut pas être le plus pauvre.

    Écrit après le balayage exhaustif du 2026-08-29 : la première version de l'étage FILE était
    une COPIE de l'étage LOT amputée de `body` et de `followUp`. Rien ne l'aurait signalé — les
    deux fonctions marchaient — sauf le jour où le synthesizer (qui PORTE ses réglages dans le
    POST) ou le describer (qui insère et polle au lieu de recharger) aurait dû migrer : ils
    n'auraient pas pu, et auraient gardé leur handler. Une brique au contrat plus pauvre que le
    code qu'elle remplace ne résorbe rien, et ça ne se voit qu'à la migration suivante.
    """

    def setUp(self):
        self.js = _lire(_JS + 'queue-actions.js')

    def test_les_deux_etages_passent_par_le_meme_algorithme(self):
        self.assertIn('function groupAction(', self.js,
                      "l'algorithme commun aux deux étages n'existe plus — la copie est revenue")
        for etage in ('function batchAction(', 'function queueAction('):
            i = self.js.index(etage)
            corps = self.js[i:i + 600]
            self.assertIn('groupAction(', corps,
                          f'{etage} ré-implémente le POST au lieu de déléguer')

    def test_le_demarrage_de_FILE_offre_corps_ET_suite_comme_celui_de_LOT(self):
        # Les deux hooks du ▶ de lot, au ▶ de file. Sans eux : 4 apps sur 10 non portables
        # (synthesizer porte des réglages ; describer/transcriber/enhancer pollent).
        i = self.js.index("queueAction('data-queue-start-url'")
        corps = self.js[i:i + 700]
        self.assertIn('body:', corps, 'le ▶ de file ne sait pas porter de réglages')
        self.assertIn('followUp:', corps, 'le ▶ de file impose le rechargement à toutes les apps')

    def test_un_corps_FormData_traverse_le_POST_sans_etre_serialise(self):
        # Le point d'extension ne vaut que si ce qu'une app y met ARRIVE. `JSON.stringify` d'un
        # FormData vaut « {} » : le synthesizer (seul à porter un FICHIER, `voice_reference`)
        # serait parti à vide, sans erreur. Et un corps JSON laisse `request.POST` vide côté
        # Django, or sa vue ne lit que `request.POST`.
        i = self.js.index('function post(')
        corps = self.js[i:i + 700]
        self.assertIn('instanceof FormData', corps,
                      'post() sérialise tout — un corps multipart partirait VIDE et MUET')
        # Et le Content-Type ne doit PAS être posé à la main sur du multipart (la frontière
        # est générée par le navigateur ; l'écrire casse le parsing Django).
        avant = corps[:corps.index('instanceof FormData')]
        self.assertNotIn("'Content-Type': 'application/json'", avant,
                         'Content-Type posé avant le test FormData → multipart cassé')

    def test_les_hooks_de_file_sont_EXPORTES(self):
        # Un hook non exporté est un hook qui n'existe pas : `WamaQueueActions` est la seule
        # surface qu'une app touche.
        for nom in ('onQueueStarted', 'onQueueStartBody'):
            self.assertIn(f'{nom}: {nom}', self.js, f'{nom} déclaré mais absent de WamaQueueActions')


class SourcesDOptionsTest(SimpleTestCase):
    """`options_source` : une clé déclarée au schéma doit résoudre par un registre COMMUN."""

    def test_formats_est_resolu_par_le_registre_commun_et_non_annonce_manquant(self):
        # Le défaut vécu : le resolver généré affichait « ⚠ options « formats » non déclarées »
        # alors que la table était sur toutes les pages. Vérifié ici de bout en bout — la page
        # pose la donnée, le registre la lit, le moteur l'expose.
        self.assertIn('window.WAMA_OUTPUT_FORMATS = {{ converter_output_formats_json|script_json }}',
                      _lire('wama/templates/base.html'))
        params = _lire(_JS + 'wama-params.js')
        self.assertIn('WAMA_OUTPUT_FORMATS', params)
        self.assertIn('resolvePageOptions: resolvePageOptions', params)

    def test_le_MOTEUR_resout_seul_et_aucune_app_generee_ne_reecrit_de_resolver(self):
        # Convergence P1 (2026-09-01) : la résolution a QUITTÉ les apps pour le moteur.
        # `render` installe un resolver par défaut adossé au registre commun ; le gabarit
        # d'app n'en émet donc plus AUCUN — en émettre un recréerait, dans chaque app
        # générée, le chemin parallèle que le converter portait TROIS fois.
        params = _lire(_JS + 'wama-params.js')
        # `ctx` depuis le 2026-10-18 : la surface du rendu (une modale de LOT lit « vide » comme
        # « ne pas toucher », le reste comme « Automatique »).
        self.assertIn('|| function (p) { return resolvePageOptions(p, values, ctx); }', params,
                      'le moteur n’installe plus de resolver par défaut : les selects à '
                      'options_source redeviendraient vides sans resolver d’app')
        manifest = _manifeste(SOURCE)
        src, raison = render_index(manifest) if manifest else (None, 'manifeste absent')
        if isinstance(src, dict):
            src = src.get('index.html')
        if not src:
            self.skipTest(f'index non généré : {raison}')
        self.assertNotIn('optionsResolver', src,
                         'le gabarit réécrit un resolver que le moteur porte désormais')

    def test_une_cle_qui_ne_resout_nulle_part_le_DIT_au_lieu_de_rendre_un_select_vide(self):
        # La garde vivait dans le resolver ÉMIS (donc pour la seule app générée) ; portée au
        # moteur le 2026-09-01, elle couvre les 10 apps écrites à la main. Un select vide ne
        # dit pas s'il l'est par absence d'options ou par défaut de câblage — le warn le dit.
        params = _lire(_JS + 'wama-params.js')
        self.assertIn('_avertirSourcesNonResolues', params)
        self.assertIn("aucune source ne la résout", params)
        # …et jamais pour une clé à ENDPOINT async (elle se peuple après le rendu).
        i = params.index('function _avertirSourcesNonResolues')
        self.assertIn('OPTION_SOURCES[p.options_source]', params[i:i + 400])

    def test_toute_cle_declaree_par_une_app_resout_quelque_part_ou_est_ASSUMEE(self):
        # Garde de COUVERTURE : une nouvelle clé apparue dans un schéma d'app doit être
        # rattachée à un registre commun, ou inscrite ici comme trou assumé. Sans ce test, une
        # clé non résolue ne se voit qu'à l'écran, sur un select vide.
        from django.apps import apps as django_apps
        connues = set(SOURCES_NON_RESOLUES)
        params = _lire(_JS + 'wama-params.js')

        # Les DEUX familles de registres communs, lues telles qu'elles s'écrivent :
        #   • ASYNC  `OPTION_SOURCES`      — `voices: '/common/api/voices/'` (une URL) ;
        #   • SYNCHRO `PAGE_OPTION_SOURCES` — `formats: function (values) {…}`.
        # ⚠ Ce test ne connaissait que la seconde, et rattrapait la première par un littéral
        # `{'voices'}` inscrit parmi les clés « connues ». Il donnait donc le bon résultat pour
        # la mauvaise raison : au 2ᵉ endpoint (`catalog`, route F4b) il a accusé une clé
        # parfaitement résolue. *Une exception écrite en dur masque la règle qu'elle imite* —
        # on lit maintenant le registre, et le cas particulier disparaît.
        asynchrones = set(re.findall(r"^\s*(\w+):\s*'[^']+',", params, re.M))
        synchrones = set(re.findall(r'^\s*(\w+):\s*function', params, re.M))
        resolues = asynchrones | synchrones

        vues = set()
        for cfg in django_apps.get_app_configs():
            module = f'{cfg.name}.params'
            try:
                mod = __import__(module, fromlist=['*'])
            except Exception:
                continue
            for obj in vars(mod).values():
                for p in (obj if isinstance(obj, (list, tuple)) else ()):
                    cle = getattr(p, 'options_source', None)
                    if cle:
                        vues.add(cle)
        for cle in sorted(vues - connues):
            self.assertIn(cle, resolues,
                          f"options_source « {cle} » ne résout par aucun registre commun — "
                          f"la déclarer dans OPTION_SOURCES (endpoint) ou PAGE_OPTION_SOURCES "
                          f"(donnée de page), ou l'assumer explicitement")


class EmissionsDuGabaritTest(SimpleTestCase):
    """Les émissions ajoutées au fil du chantier converter_01 (30-31/08) — chacune est née
    d'un échec ou d'un skip MESURÉ du harnais nocturne ; ces tests empêchent leur retour
    sans dépendre de l'existence d'une jumelle locale."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        src, raison = render_index(_manifeste(SOURCE))
        cls.src = src if not isinstance(src, dict) else src.get('index.html')
        cls.card = '' if not isinstance(src, dict) else (src.get('_generic_card.html') or '')
        cls.raison = raison

    def setUp(self):
        if not self.src:
            self.skipTest(f'index non généré : {self.raison}')

    def test_la_card_generee_est_une_card_v3_complete(self):
        # Recadrage Fabien 30/08 : la card squelette (instrument de mesure d'écart) a servi,
        # l'écart est fermé — la card émise porte les 5 sections et les contrats communs.
        for marqueur in ('wcv3-head', 'wcv3-sec--input', 'wcv3-sec--settings',
                         'wcv3-sec--output', 'wcv3-sec--state', 'wcv3-sec--actions',
                         'wcv3-bar', '_cycle_button.html', '_card_chips.html',
                         'duplicate-btn', 'delete-btn', 'settings-btn',
                         'unified_preview', 'elem.gear_data.items',
                         # La bande des PROCESS (P5, 5.2) : rendue vide sous deux process.
                         '_card_processes.html', 'elem.shown_state|default:elem.status'):
            self.assertIn(marqueur, self.card, f'card générée sans {marqueur}')

    def test_the_process_strip_gets_the_settings_route_for_its_checkboxes(self):
        """2026-10-26 : without `settings_url`, an OPTIONAL process has no checkbox on the card
        (the composer's « Partition de sortie » was only reachable in the settings) — the real
        transcriber, describer and reader cards passed it, the generated card did not."""
        self.assertRegex(self.card,
                         r"\{% url 'converter:update_settings' elem\.id as url_settings %\}\s*"
                         r"\{% include 'common/_card_processes\.html' with [^%]*"
                         r"settings_url=url_settings %\}")

    def test_l_import_de_dossier_est_offert(self):
        # Skip mesuré 30/08 : « folder_input_id non déclaré sur la card d'entrée commune ».
        self.assertIn("folder_input_id=", self.src)
        # Le CÂBLAGE de l'input dossier est porté par la brique depuis le 05/09 : le gabarit
        # le DÉCLARE (`folderInputId`) au lieu d'écrire lui-même l'écouteur WamaFolderImport
        # — un câblage écrit dans le gabarit généré n'existait pour aucune app hors générateur.
        self.assertIn("folderInputId:", self.src, 'affordance sans câblage = input mort')

    def test_le_volet_actions_de_l_inspecteur_est_emis(self):
        # Skip mesuré 30/08 : « pas de volet #inspectorActions sur cette page ».
        self.assertIn("_inspector_actions.html", self.src)

    def test_la_card_mere_recoit_les_actions_communes_quand_les_routes_existent(self):
        # Échec mesuré 30/08 : « la card mère n'émet pas [del, dup, start] ». Depuis le
        # 2026-10-20 la page générée inclut la FILE commune, qui donne l'opt-in à toute card
        # mère ; le discriminant — une route de lot absente n'émet AUCUNE URL, jamais un lien
        # mort — est tenu par la card mère et RENDU par `tests_queue_piece`.
        self.assertIn("include 'common/_queue.html'", self.src)
        self.assertIn('actions_communes=True', _lire('wama/common/templates/common/_queue.html'))

    def test_les_data_param_couvrent_tout_le_schema(self):
        # Constat Fabien 31/08 : la modale enregistrait 3 champs sur 20 et le volet était
        # vide — la card doit porter un data-* pour CHAQUE champ du schéma (les valeurs
        # hors-colonnes sont aplaties par _decorer, idiome params_storage dérivé).
        # ⚠ Graphie = LE CONTRAT du parc depuis le 02/09 (`card_gear` : champ à TIRETS →
        # dataset.camelCase). L'ancien `data-param-<champ>` était un vocabulaire PRIVÉ du
        # générateur : son propre ouvreur le relisait, mais le cardSettings dérivé (volet)
        # et sharedGearValues (modale de lot) cherchaient la graphie du contrat et ne
        # trouvaient RIEN — deux moitiés d'une paire qui ne se parlaient plus.
        # Depuis le 2026-10-31 ces data-* ne sont plus ÉCRITS à la génération : le bouton ⚙ les
        # porte par la brique `card_gear` (`elem.gear_data`, propriété du modèle généré — tout le
        # schéma de contexte item, en graphie du contrat), et l'ouvreur les lit par le lecteur
        # commun `WamaInspector.gearValues` — comme dans les dix apps.
        from wama.common.manifests.codegen.models_gen import render_models
        models_src, _raison = render_models(_manifeste(SOURCE))
        self.assertIn('def gear_data(self):', models_src or '')
        self.assertIn('from wama.common.utils.card_gear import gear_data', models_src or '')
        self.assertIn('{% for k, v in elem.gear_data.items %}data-{{ k }}', self.card)
        self.assertIn('WamaInspector.gearValues(card,', self.src)
        self.assertNotIn('data-param-', self.card,
                         'le vocabulaire privé data-param-* ne doit pas revenir')


class SlotDeReferenceGenereTest(SimpleTestCase):
    """Le slot de référence de la card générée : DÉRIVÉ du port `reference` du manifeste.

    §S2bis.6 (b) : `inputs[]` ne se déclarait que sur un MODE, or 6 apps sur 10 n'ont pas de
    switch — leur typage par slot vivait en littéral dans 2 gabarits d'app, et une app générée
    naissait avec UN slot unique (le sélecteur du slot « image de travail » aurait proposé
    `.docx` dès la 2ᵉ app portée). Depuis le 2026-08-30 un domaine sans switch déclare ses
    `inputs`, `studio_node_ports` en dérive le port, et le gabarit lit LE PORT.
    Baseline mesurée : `show_reference` était absent du gabarit sur HEAD (0 occurrence).
    """

    def _rendu(self, manifest):
        src, raison = render_index(manifest)
        if isinstance(src, dict):
            src = src.get('index.html')
        if not src:
            self.skipTest(f'index non généré : {raison}')
        return src

    def _include_card(self, src):
        # ⚠ Cibler la BALISE D'INCLUSION, pas une mention du nom (2026-09-04) : la brique a
        # une v4 (`_new_item_card_v4.html`, CARD_DESIGN §11.11) et un commentaire de gabarit
        # qui la cite passait AVANT la vraie ligne — le test mesurait alors une phrase de
        # prose. Le préfixe `{% include 'common/_new_item_card` couvre les deux versions et
        # ne peut matcher qu'une inclusion.
        for ligne in src.splitlines():
            if "{% include 'common/_new_item_card" in ligne:
                return ligne
        self.fail('le gabarit ne rend plus la card d\'entrée commune')

    def _reference_natures(self, inc):
        """Natures proposées par le slot de référence — `audio/*` ou `.mp3,.wav…` selon que
        l'app déclare ou non les formats de la nature (`accept_for_types`, 2026-09-29)."""
        from wama.common.app_registry import category_of_path
        m = re.search(r"reference_accept='([^']*)'", inc)
        self.assertIsNotNone(m, 'aucun reference_accept émis')
        return {t[:-2] if t.endswith('/*') else category_of_path('x' + t)
                for t in filter(None, m.group(1).split(','))}

    def test_un_port_reference_declare_rend_le_slot_type(self):
        # Manifeste MUTÉ (pas l'état du jour du converter) : c'est ce qui distingue « dérivé »
        # de « écrit en dur avec la bonne valeur » (même recette que le vocabulaire d'entrée).
        from copy import deepcopy
        manifest = deepcopy(_manifeste(SOURCE))
        ports = (manifest.get('body') or {}).get('ports') or {}
        ports.setdefault('inputs', []).append(
            {'id': 'reference_voice', 'label': 'Voix de référence', 'group': 'reference',
             'types': ['audio'], 'multi': False})
        src = self._rendu(manifest)
        inc = self._include_card(src)
        self.assertIn('show_reference=True', inc)
        self.assertEqual({'audio'}, self._reference_natures(inc),
                      'le slot doit être typé par les catégories du PORT')
        self.assertIn("reference_label='Voix de référence'", inc)
        self.assertIn('slot de référence RENDU', src,
                      "le câblage d'attache non généré doit être un TROU NOMMÉ, pas un silence")

    def test_sans_port_reference_aucun_slot_ne_se_rend(self):
        # Le converter n'a qu'une entrée de travail : un slot de référence y serait un mensonge
        # d'écran, symétrique du menu de formats sur une app `early`.
        inc = self._include_card(self._rendu(_manifeste(SOURCE)))
        self.assertNotIn('show_reference', inc)

    def test_a_prompt_first_app_with_optional_cover_ports_stays_in_attach_mode(self):
        """Trou nommé le 2026-10-03 (décision B de Fabien), FERMÉ le 2026-10-19 : la mélodie du
        composer n'est plus une RÉFÉRENCE mais le morceau à reprendre (cover), un port de TRAVAIL
        facultatif déclaré par les MODÈLES (`work_audio`, `work_score`). Une app à consigne d'abord
        (prompt exigé par tous ses modèles) reste en mode ATTACHE avec des ports de travail
        FACULTATIFS : la facette `ports` porte désormais l'obligation de chaque port, et la forme
        d'entrée s'en déduit (`views_gen.card_entry` → `app_registry.entry_form`). Jusque-là
        `prompt_entry` décidait « attache = aucun port de travail » et la jumelle du composer
        aurait CRÉÉ un élément au dépôt d'un fichier (test en `expectedFailure` du 03/10)."""
        from copy import deepcopy
        manifest = deepcopy(_manifeste('composer'))
        manifest['body'].setdefault('ports', {})['inputs'] = [
            {'id': 'prompt', 'label': 'Prompt', 'group': 'prompt', 'types': ['prompt'],
             'multi': False, 'required': True, 'one_of': []},
            {'id': 'work_audio', 'label': 'Audio de travail', 'group': 'travail',
             'types': ['audio'], 'multi': True, 'required': False, 'one_of': []},
            {'id': 'work_score', 'label': 'Partition de travail', 'group': 'travail',
             'types': ['score'], 'multi': False, 'required': False, 'one_of': []}]
        src = self._rendu(manifest)
        self.assertIn("primary_btn_id='composerAddBtn'", self._include_card(src))
        call = GeneratedEntryFormTest.import_call(src)
        self.assertIn("attach:         'card'", call, 'le dépôt JOINT le fichier au port')
        self.assertNotIn('uploadUrl', call, 'un dépôt ne crée rien sur une card attache')

    def test_le_slot_travail_est_retreci_aux_categories_du_port(self):
        """Moitié TRAVAIL de §S2bis.6 (b), débloquée par le retrait de l'homonyme `text`.

        Manifeste MUTÉ (port travail réduit à `image`) : l'accept généré ne doit plus offrir
        `.mp3`, mais doit GARDER les formats de fichier de LOT (le même input les reçoit,
        détection structurelle). Sur le converter réel (5 catégories), l'accept est inchangé.
        """
        from copy import deepcopy
        manifest = deepcopy(_manifeste(SOURCE))
        ports = (manifest.get('body') or {}).get('ports') or {}
        for p in ports.get('inputs') or []:
            if p.get('group') == 'travail':
                p['types'] = ['image']
        src = self._rendu(manifest)
        m = re.search(r"file_accept='([^']*)'", self._include_card(src))
        self.assertIsNotNone(m)
        jetons = m.group(1).split(',')
        self.assertIn('.jpg', jetons)
        self.assertNotIn('.mp3', jetons, 'le slot image ne doit plus offrir de l’audio')
        self.assertIn('.txt', jetons, 'les formats de LOT restent acceptés (détection)')

    def test_sur_le_converter_reel_l_accept_reste_l_union_complete(self):
        # 5 catégories au port travail → rien à rétrécir : les 60 extensions déclarées passent.
        m = re.search(r"file_accept='([^']*)'", self._include_card(self._rendu(_manifeste(SOURCE))))
        jetons = m.group(1).split(',')
        self.assertIn('.zip', jetons)
        self.assertIn('.mp3', jetons)
        self.assertGreater(len(jetons), 50)

    def test_plusieurs_ports_reference_le_surplus_est_NOMME(self):
        # La card commune n'a qu'un slot de référence : le 2ᵉ port ne se rend pas, mais il ne
        # doit JAMAIS disparaître en silence (jamais d'omission silencieuse).
        from copy import deepcopy
        manifest = deepcopy(_manifeste(SOURCE))
        ports = (manifest.get('body') or {}).get('ports') or {}
        ports.setdefault('inputs', []).extend([
            {'id': 'reference_image', 'label': 'Image de référence (style)',
             'group': 'reference', 'types': ['image'], 'multi': False},
            {'id': 'reference_voice', 'label': 'Voix de référence', 'group': 'reference',
             'types': ['audio'], 'multi': False},
        ])
        src = self._rendu(manifest)
        inc = self._include_card(src)
        self.assertEqual({'image'}, self._reference_natures(inc), 'le PREMIER port déclaré se rend')
        self.assertIn('port de référence supplémentaire NON rendu : `reference_voice`', src)


class GeneratedEntryFormTest(SimpleTestCase):
    """La FORME D'ENTRÉE de la card générée, déduite de l'obligation des ports du manifeste
    (2026-10-19, décision de Fabien « par port » — `views_gen.card_entry`, `app_registry.entry_form`).

    Trois formes, celles des dix pages réelles : DÉPÔT (le fichier suffit, il crée l'élément),
    ATTACHE (rien ne suffit seul, ou seule la consigne : le fichier se joint, « Ajouter » crée) et
    MIXTE (la consigne et le fichier suffisent chacun — synthesizer, Translator). Le gabarit n'émet
    plus `depot_cree` ni `show_prompt` : la card déduit la sienne des mêmes ports (`input_slots`).
    Manifestes MUTÉS : seule l'obligation change d'un test à l'autre — c'est elle qui décide."""

    @staticmethod
    def import_call(src):
        """L'appel `WamaImport({...})` du gabarit généré."""
        start = src.index('window._import = WamaImport(')
        return src[start:src.index('});', start)]

    def _rendered(self, prompt, work):
        from copy import deepcopy
        manifest = deepcopy(_manifeste('composer'))
        manifest['body'].setdefault('ports', {})['inputs'] = [
            dict({'id': 'prompt', 'label': 'Prompt', 'group': 'prompt', 'types': ['prompt'],
                  'multi': False}, **prompt),
            dict({'id': 'work_file', 'label': 'Fichier de travail', 'group': 'travail',
                  'types': ['document'], 'multi': True}, **work)]
        src, raison = render_index(manifest)
        src = src.get('index.html') if isinstance(src, dict) else src
        if not src:
            self.skipTest(f'index non généré : {raison}')
        include = next(line for line in src.splitlines()
                       if "{% include 'common/_new_item_card" in line)
        return src, include

    def test_a_work_file_that_suffices_alone_makes_the_drop_create(self):
        src, include = self._rendered({'required': False, 'one_of': []},
                                      {'required': True, 'one_of': []})
        self.assertIn('uploadUrl', self.import_call(src))
        self.assertNotIn('AddBtn', include, 'sans consigne à joindre, pas de bouton « Ajouter »')
        self.assertIn("folder_input_id='composerFolderInput'", include)

    def test_a_prompt_or_a_work_file_makes_the_mixed_form(self):
        """Le synthesizer et le Translator : la consigne seule OU le fichier seul crée l'élément."""
        src, include = self._rendered({'required': True, 'one_of': []},
                                      {'required': False, 'one_of': ['prompt']})
        self.assertIn('uploadUrl', self.import_call(src), 'le dépôt crée')
        self.assertIn("primary_btn_id='composerAddBtn'", include, 'la consigne crée aussi')
        self.assertIn('WamaApp.addToQueue', src)

    def test_the_card_include_never_writes_the_entry_form_by_hand(self):
        """Contre-épreuve de forme : quelle que soit l'obligation, l'inclusion ne fixe ni
        `depot_cree` ni `show_prompt` — la card les déduit des mêmes ports."""
        for prompt, work in (({'required': True}, {'required': False}),
                             ({'required': False}, {'required': True})):
            with self.subTest(prompt=prompt, work=work):
                _src, include = self._rendered(prompt, work)
                self.assertNotIn('depot_cree', include)
                self.assertNotIn('show_prompt', include)


class VoletParametresGenereTest(SimpleTestCase):
    """L'hôte PARAMÈTRES du volet : UN SEUL, rendu au chargement, montré à la sélection.

    Défaut mesuré le 2026-08-31 (constat Fabien, capture) : l'émission de la veille passait
    comme `panelContainer` un second hôte (`ItemParams`) qu'AUCUN rendu ne remplissait — la
    section PARAMÈTRES restait vide à la sélection pendant que la modale, elle, s'affichait.
    La convention MESURÉE sur l'app réelle (converter/index.html) est : un hôte `d-none`
    rendu du même schéma que la modale (context 'panel'), basculé par la sélection."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        src, raison = render_index(_manifeste(SOURCE))
        cls.src = src if not isinstance(src, dict) else src.get('index.html')
        cls.raison = raison

    def setUp(self):
        if not self.src:
            self.skipTest(f'index non généré : {self.raison}')

    def test_un_seul_hote_rendu_et_pointe_par_panelContainer(self):
        self.assertNotIn('ItemParams', self.src,
                         "l'hôte fantôme (jamais rendu) ne doit pas réapparaître")
        # Le rendu au chargement vise l'hôte, et panelContainer pointe sur LE MÊME nœud (ph).
        self.assertIn("var ph = document.getElementById('converterPanelParams')", self.src)
        self.assertIn("WamaParams.render(ph,", self.src)
        self.assertIn("{ context: 'panel', values: PANEL_DEFAULTS", self.src)
        self.assertIn('panelContainer: ph,', self.src)

    def test_l_hote_montre_les_defauts_de_file_hors_selection(self):
        # Constat Fabien 31/08 (« les paramètres par défaut ne s'affichent pas ; au F5 je
        # retombe sur le template générique ») : l'hôte est VISIBLE au chargement avec les
        # DÉFAUTS des prochains dépôts (mêmes valeurs que la cascade serveur), la sélection
        # y applique la card, lot et désélection RÉ-APPLIQUENT les défauts.
        self.assertRegex(self.src, r'class="wama-params" id="converterPanelParams"')
        self.assertNotIn('wama-params d-none', self.src,
                         "l'hôte ne doit plus naître masqué — les défauts de file se voient")
        self.assertIn('Défauts des prochains dépôts', self.src)
        self.assertIn('var PANEL_DEFAULTS = {{ panel_defaults|default:', self.src)
        self.assertIn('WamaParams.apply(ph, PANEL_DEFAULTS)', self.src)
        idx_batch = self.src.index('renderBatchActions')
        self.assertIn('showPanelParams(false);', self.src[idx_batch:idx_batch + 300])
        self.assertIn('onDeselect: function () { showPanelParams(false); }', self.src)

    def test_les_valeurs_courantes_traversent_jusqu_au_moteur(self):
        # Ce qui reste à vérifier après la convergence P1 : le gabarit ne résout plus les
        # options lui-même, mais il doit PASSER ce dont le registre commun a besoin — les
        # valeurs. Volet : les défauts de file ; modale d'item : les valeurs de la card.
        # (Sans elles, `formats` ne saurait pas borner la liste à la nature de l'élément.)
        self.assertIn("{ context: 'panel', values: PANEL_DEFAULTS }", self.src)
        self.assertIn('values: v,', self.src)

    def test_les_cards_running_sont_pollees_par_la_brique_commune(self):
        # Audit 31/08 : la jumelle n'avait AUCUNE boucle — une card RUNNING n'avançait
        # jamais sans recharger la page. Poller commun + remplacement par le partial
        # serveur (card_html, source unique du markup), gaté par les DEUX routes.
        self.assertIn('new WamaApp.Poller({', self.src)
        # `status` et non `progress` : le converter est le seul du parc à ce nom (cadrage
        # A0) — le gating passe par resolve_route + l'alias, jamais par le nom canonique
        # en dur (c'est ce nom en dur qui avait rendu `poll: False` en silence).
        self.assertIn("urlTemplate: \"{% url 'converter:status' 0 %}\"", self.src)
        self.assertIn("{% url 'converter:card_html' 0 %}", self.src)
        self.assertIn("WamaApp.fetchCard(_cardUrl, id)", self.src)
        # En vol = l'ensemble du serveur : le suivi s'arrêtait à « en attente de ressources ».
        self.assertIn("if (!open) _poller.stop(id);", self.src)

    def test_la_card_non_terminee_montre_la_preview_de_sa_source(self):
        # Demande Fabien 31/08 (« la preview n'apparaît pas dans les cards, uniquement dans
        # le volet droit ») : la card en attente montre sa SOURCE. Depuis le 2026-11-18 (Fabien :
        # « à partir du moment où on a une entrée, on devrait avoir accès à la preview »), c'est
        # l'hôte COMMUN des cards (`common/_card_preview.html`), monté par l'afficheur de faces —
        # l'Entrée tant que l'élément n'est pas fini, Pendant, la Sortie : plus de `?side=` écrit
        # par la card (la garde générique de toutes les cards : `tests_card_pending_face`).
        src, _ = render_index(_manifeste(SOURCE))
        card = (src or {}).get('_generic_card.html') or ''
        if not card:
            self.skipTest('card non générée')
        self.assertIn("{% include 'common/_card_preview.html' with surface=", card,
                      'la card en attente doit montrer sa SOURCE, par l’hôte commun')
        self.assertNotIn('data-card-preview=', card, 'aucun hôte écrit à la main')
        # ⚠ `elem` et non `item` depuis le 2026-09-09 (la card générée lit l'élément sous le
        # nom commun de `_queue_entry.html`). Laisser `item.id` ici aurait gardé un test VERT
        # incapable d'échouer : il aurait cherché une chaîne que le générateur ne peut plus
        # produire. Une garde écrite sur une graphie meurt avec elle, en silence.
        self.assertNotIn('<div id="preview-row-{{ elem.id }}"></div>', card,
                         'le placeholder MORT (jamais hydraté) ne doit pas revenir')

    def test_la_card_mere_affiche_les_reglages_communs_des_filles(self):
        # Mécanisme DU PARC (« déjà acté et en place, juste à câbler » — Fabien 31/08) :
        # slot meta_template de _batch_card.html, pilote transcriber (modèle/langue/
        # diarisation calculés « valeur si partagée par toutes les filles »). La jumelle ne
        # passait pas le slot. Ici : chips GÉNÉRÉS du schéma sur les valeurs partagées.
        src, _ = render_index(_manifeste(SOURCE))
        idx = (src or {}).get('index.html') or ''
        # Depuis la promotion au COMMUN (31/08) : le générateur n'émet plus de partial
        # d'app — il passe le partial commun, comme n'importe quelle app portée.
        self.assertIn("meta_template='common/_batch_meta_chips.html'", idx,
                      'le slot méta de la card mère doit viser le partial COMMUN')
        self.assertNotIn('_batch_meta.html', str(sorted((src or {}).keys())),
                         'un partial de méta par app généré = duplication du commun')

    def test_la_brique_des_communs_de_mere_applique_la_regle_du_pilote(self):
        # « Valeur si partagée par toutes les filles, sinon rien » (transcriber) — sur TOUT
        # champ chip=True du schéma, divergence OMISE, assiette `values_of` pour les JSON.
        from wama.common.utils.card_chips import common_chips_for_items
        params = [{'name': 'quality', 'type': 'range', 'chip': True, 'label': 'Qualité'},
                  {'name': 'output_format', 'type': 'select', 'chip': True,
                   'section': 'output', 'label': 'Format'}]
        class _I:
            def __init__(self, q, f): self.quality, self.output_format = q, f
        memes = [_I(85, 'webp'), _I(85, 'webp')]
        divergent = [_I(85, 'webp'), _I(60, 'webp')]
        cc = common_chips_for_items(memes, params)
        self.assertEqual([c['label'] for c in cc.get('settings') or []], ['Qualité 85'])
        self.assertEqual([c['label'] for c in cc.get('output') or []], ['webp'])
        cc2 = common_chips_for_items(divergent, params)
        self.assertNotIn('settings', cc2, 'une valeur divergente ne produit AUCUN chip')
        self.assertEqual(common_chips_for_items([], params), {})

    def test_le_gear_de_lot_recoit_son_ouvreur(self):
        # La brique commune tient le clic du ⚙ de card MÈRE et attend un ouvreur déclaré
        # (`onBatchSettings`) ; sans émission le clic n'aboutissait qu'à un console.warn —
        # « la modale du batch ne s'affiche pas » (constat Fabien 31/08). Contexte 'batch' :
        # seuls les params le déclarant se rendent (préréglage qualité, format).
        self.assertIn('WamaQueueActions.onBatchSettings(function (bid)', self.src)
        self.assertIn('WamaParams.batchSettingsModal({', self.src)
        self.assertIn('urlFor(U.batch_update, bid)', self.src)
        self.assertIn("batch_update:", self.src, 'la route de lot doit entrer dans U')


class CardGearPolymorpheTest(SimpleTestCase):
    """`card_gear.gear_data` accepte objets Param ET dicts (schema_to_dicts / manifeste).

    Défaut mesuré le 2026-08-31 : `_decorer` généré (views_gen) lui passait `PARAMS_JSON`
    (des dicts) ; `getattr` sur dict rendait None → chaque param sauté au filtre de contexte
    → `{}` SANS LEVER. Le ⚙ de la jumelle ne portait que `data-id`, le volet n'avait donc
    aucune valeur à appliquer. La brique sœur `card_chips` consommait déjà les dicts : deux
    contrats pour deux briques jumelles était le défaut de fond."""

    class _Objet:
        pass

    def _instance(self):
        o = self._Objet()
        o.output_format = 'jpg'
        o.quality = 85
        o.flip_h = True
        return o

    def test_les_dicts_du_manifeste_produisent_les_memes_data_que_les_objets_Param(self):
        from wama.common.utils.card_gear import gear_data
        from wama.common.utils.param_schema import Param, schema_to_dicts
        params = [
            Param(name='output_format', type='select', contexts=('item', 'panel')),
            Param(name='quality', type='range', contexts=('item',)),
            Param(name='flip_h', type='toggle', contexts=('item',)),
            Param(name='quality_preset', type='select', contexts=('batch',)),  # PAS 'item'
        ]
        attendu = {'output-format': 'jpg', 'quality': 85, 'flip-h': 'true'}
        self.assertEqual(gear_data(self._instance(), params), attendu)
        self.assertEqual(gear_data(self._instance(), schema_to_dicts(params)), attendu,
                         'les dicts (PARAMS_JSON, chemin des vues GÉNÉRÉES) doivent produire '
                         'les mêmes data-* que les objets — le {} silencieux était le défaut')

    def test_un_param_item_sans_valeur_emet_une_chaine_vide(self):
        # Contrat : TOUS les params 'item' sont émis ('' si absents) — un changement de
        # sélection ne laisse pas les valeurs de la card précédente dans le volet.
        from wama.common.utils.card_gear import gear_data
        params = [{'name': 'fps', 'type': 'number', 'contexts': ['item']}]
        self.assertEqual(gear_data(self._Objet(), params), {'fps': ''})

    def test_a_composed_value_is_written_as_json(self):
        """2026-12-03 : a list went out as Python writes it (`['face']`), which the panel cannot read
        back — the first list setting shown by a panel."""
        import json

        from wama.common.utils.card_gear import gear_data
        card = self._Objet()
        card.classes, card.levels = ['face', 'é'], {'voice': 0.5}
        params = [{'name': n, 'type': t, 'contexts': ['item']}
                  for n, t in (('classes', 'multiselect'), ('levels', 'mapping'))]
        out = gear_data(card, params)
        self.assertEqual((['face', 'é'], {'voice': 0.5}),
                         (json.loads(out['classes']), json.loads(out['levels'])))

    def test_chips_lisent_le_conteneur_json_via_values_comme_gear_data(self):
        # Brique JUMELLE de gear_data, même contrat `values` : les réglages d'un converter
        # vivent dans options/cross_app_options, pas en colonnes — sans `values`, chipper un
        # champ hors-colonne rendait silencieusement RIEN (getattr → None → filtré ; mesuré
        # 31/08 sur le converter réel en chippant quality/upscale).
        from wama.common.utils.card_chips import chips_by_section
        params = [
            {'name': 'quality', 'type': 'range', 'chip': True, 'label': 'Qualité'},
            {'name': 'upscale', 'type': 'select', 'chip': True, 'label': 'Upscaling',
             'choices': [['', 'Aucun'], ['x2', '×2']]},
            {'name': 'output_format', 'type': 'select', 'chip': True, 'section': 'output',
             'label': 'Format'},
        ]
        obj = self._Objet()
        obj.output_format = 'webp'          # colonne : getattr suffit
        obj.flip_h = 'false'                # chaîne du JSON — ne doit produire AUCUN chip
        params.append({'name': 'flip_h', 'type': 'toggle', 'chip': True,
                       'label': 'Miroir horizontal', 'chip_label': 'Miroir H'})
        params.append({'name': 'fps', 'type': 'number', 'chip': True,
                       'label': 'Images/s (FPS)', 'chip_label': 'fps'})
        params.append({'name': 'engine', 'type': 'select', 'chip': True, 'label': 'Moteur',
                       'option_groups': [['IA', [['esr', 'Real-ESRGAN']]]]})
        sections = chips_by_section(
            obj, params, values={'quality': 85, 'upscale': 'x2', 'fps': 24, 'engine': 'esr'})
        # Règle issue de l'audit du 31/08 (« résoudre mieux, pas préfixer plus ») :
        # NOMBRE → libellé préfixé (« Qualité 85 ») ou UNITÉ suffixée (chip_label court
        # minuscule = unité, idiome imager : « 24 fps », pas « fps 24 ») ; option résolue —
        # y compris via option_groups, le trou enhancer — → son libellé seul ; select/text
        # NON résolu → valeur NUE (le préfixe donnait « Format de sortie mp4 » en SORTIE) ;
        # 'false' (chaîne) → rien.
        self.assertEqual([c['label'] for c in sections.get('settings') or []],
                         ['Qualité 85', '×2', '24 fps', 'Real-ESRGAN'])
        self.assertEqual([c['label'] for c in sections.get('output') or []], ['webp'])


class DefautsApplicablesTest(SimpleTestCase):
    """`applicable_defaults` : la couche BASSE de la cascade du dépôt (défauts ← user_settings
    ← POST). Un élément frais sans elle n'a AUCUNE valeur — section RÉGLAGES de card vide et
    volet aux champs blancs jusqu'au premier passage par la modale (constat Fabien 31/08)."""

    SCHEMA = [
        {'name': 'media_type', 'type': 'hidden', 'contexts': ['item']},
        {'name': 'quality', 'type': 'range', 'default': 85, 'contexts': ['item', 'panel'],
         'show_if': {'field': 'media_type', 'equals': 'image'}},
        {'name': 'gif_fps', 'type': 'number', 'default': 12, 'contexts': ['item'],
         'show_if': {'field': 'media_type', 'equals': 'video'}},
        {'name': 'rotation', 'type': 'select', 'contexts': ['item'],
         'show_if': {'field': 'media_type', 'in': ['image', 'video']}},   # sans default
        {'name': 'quality_preset', 'type': 'select', 'default': 'web', 'contexts': ['batch']},
    ]

    def test_seuls_les_defauts_de_la_famille_visible_s_appliquent(self):
        from wama.common.utils.param_schema import applicable_defaults
        self.assertEqual(applicable_defaults(self.SCHEMA, {'media_type': 'image'}),
                         {'quality': 85},
                         "gif_fps (famille vidéo) ne doit PAS se poser sur une image — l'app "
                         "réelle ne poste que les champs VISIBLES de sa zone de composition")
        self.assertEqual(applicable_defaults(self.SCHEMA, {'media_type': 'video'}),
                         {'gif_fps': 12})

    def test_un_contexte_batch_ou_un_default_absent_ne_produisent_rien(self):
        from wama.common.utils.param_schema import applicable_defaults
        defauts = applicable_defaults(self.SCHEMA, {'media_type': 'image'})
        self.assertNotIn('quality_preset', defauts, "contexte 'batch' : pas un réglage d'item")
        self.assertNotIn('rotation', defauts, 'visible mais sans default : rien à poser')

    def test_la_cascade_complete_defauts_preset_posees(self):
        # LA cascade (ROADMAP §23.2bis) : défauts du schéma ← preset ← réglages POSÉS.
        from wama.common.utils.param_schema import effective_settings
        # (a) rien de posé, pas de preset → le défaut du schéma s'applique
        self.assertEqual(effective_settings(self.SCHEMA, contexte={'media_type': 'image'}),
                         {'quality': 85})
        # (b) un preset ÉCRASE le défaut — c'est tout l'objet d'un préréglage
        self.assertEqual(
            effective_settings(self.SCHEMA, preset={'quality': 80},
                               contexte={'media_type': 'image'}),
            {'quality': 80})
        # (c) un réglage POSÉ écrase le preset — l'utilisateur a le dernier mot
        self.assertEqual(
            effective_settings(self.SCHEMA, posees={'quality': 95}, preset={'quality': 80},
                               contexte={'media_type': 'image'}),
            {'quality': 95})
        # (d) le show_if tient : le preset d'une AUTRE famille n'entre pas
        eff = effective_settings(self.SCHEMA, preset={'gif_fps': 24},
                                 contexte={'media_type': 'image'})
        self.assertEqual(eff, {'quality': 85, 'gif_fps': 24},
                         'un preset explicite passe (il est fourni par l’app pour CE média)')

    def test_une_valeur_vide_ne_compte_pas_comme_posee_mais_zero_et_False_si(self):
        # ⚠ C'est CE point qui rend un preset possible : « non réglé » doit être
        # distinguable. `''`/None = silence ; `0` et `False` sont des CHOIX (« 0 = inchangé »,
        # un interrupteur décoché) — même convention que la vue d'upload du converter.
        from wama.common.utils.param_schema import effective_settings
        self.assertEqual(
            effective_settings(self.SCHEMA, posees={'quality': ''}, preset={'quality': 80},
                               contexte={'media_type': 'image'})['quality'], 80)
        self.assertEqual(
            effective_settings(self.SCHEMA, posees={'quality': 0}, preset={'quality': 80},
                               contexte={'media_type': 'image'})['quality'], 0)

    def test_le_vocabulaire_show_if_est_celui_du_moteur_js(self):
        # wama-params.js::met — {field, in|equals} + legacy « nom de champ » = truthy.
        from wama.common.utils.param_schema import _show_if_met
        self.assertTrue(_show_if_met({'field': 'x', 'in': ['a', 'b']}, {'x': 'a'}))
        self.assertFalse(_show_if_met({'field': 'x', 'equals': 'a'}, {'x': 'b'}))
        self.assertTrue(_show_if_met('flag', {'flag': 'true'}))
        self.assertFalse(_show_if_met('flag', {'flag': 'false'}))
        self.assertTrue(_show_if_met(None, {}))


class ParamsGenereTest(SimpleTestCase):
    """Cible `params` d'app_sandbox substitute : params.py suit le MANIFESTE, pas une copie.

    La jumelle mesurée le 31/08 tournait sur une copie de params.py d'AVANT le 18/08 : sans
    le contexte 'panel', le rendu du volet filtrait tout (0 champ, en silence) alors que le
    manifeste était à jour. Un fichier que les vues générées consomment doit être
    substituable comme elles."""

    def test_le_fichier_genere_compile_et_porte_le_schema_du_manifeste(self):
        from wama.common.manifests.codegen.params_gen import render_params
        manifest = _manifeste(SOURCE)
        if not manifest:
            self.skipTest('manifeste converter absent')
        src, raison = render_params(manifest)
        self.assertIsNotNone(src, raison)
        self.assertIn('[manifest-gen app:converter]', src[:600],
                      'le fichier doit être MARQUÉ (write_back ne régénère que le marqué)')
        ns = {}
        exec(compile(src, '<test>', 'exec'), ns)   # le littéral s'évalue sans le dépôt autour
        schema = ns.get('PARAMS_JSON') or []
        self.assertTrue(schema, 'PARAMS_JSON attendu (primary du manifeste converter)')
        avec_panel = [p['name'] for p in schema if 'panel' in (p.get('contexts') or [])]
        self.assertIn('output_format', avec_panel,
                      "le contexte 'panel' du manifeste doit traverser — son absence était "
                      'le volet vide de converter_01')

    def test_la_cible_params_est_substituable(self):
        from wama.common.management.commands.app_sandbox import _SUBSTITUTABLE
        self.assertIn('params', _SUBSTITUTABLE)
        self.assertEqual(_SUBSTITUTABLE['params'][0], 'params.py')

    def test_write_back_et_substitute_partagent_le_meme_constructeur(self):
        # Zéro duplication : builtin/app.py (_write_params_file) délègue à render_params_source.
        import inspect
        from wama.common.manifests.builtin import app as builtin_app
        src = inspect.getsource(builtin_app._write_params_file)
        self.assertIn('render_params_source', src)


class GeneratedCardOpensItsEntryTest(SimpleTestCase):
    """The generated card opens its ENTRY by the common gesture, always — the Entry face of the
    unified preview decides what it shows (the work file, else the prompt). Until 2026-10-13 the
    link hung on `elem.input_file`, a supposed field name : no generated card opened its entry
    (the Writer's prompt never showed)."""

    @staticmethod
    def _card(source_text=None):
        import copy
        manifest = copy.deepcopy(_manifeste(SOURCE))      # l'extraction est mise en cache
        if source_text:
            spec = manifest['body'].setdefault('inspector', {}).setdefault('detail_spec', {})
            spec['source_text'] = source_text
        src, reason = render_index(manifest)
        return (src or {}).get('_generic_card.html') or '', reason

    def test_the_entry_link_does_not_hang_on_a_supposed_field(self):
        card, reason = self._card()
        if not card:
            self.skipTest(f'card non générée : {reason}')
        self.assertNotIn('elem.input_file %', card)
        self.assertIn('preview-media-link', card)

    def test_an_app_with_a_prompt_entry_labels_it_with_the_prompt(self):
        card, reason = self._card(source_text='prompt')
        if not card:
            self.skipTest(f'card non générée : {reason}')
        self.assertIn('elem.input_filename|default:elem.prompt|default:elem.id', card)
        plain, _ = self._card()
        self.assertNotIn('elem.prompt', plain.split('wcv3-in-name', 1)[-1].split('</span>', 1)[0],
                         'no prompt label without a declared prompt')


class GeneratedTemplatesCompileTest(SimpleTestCase):
    """Every template the generator writes for the park COMPILES. Django reads a tag even inside a
    JS comment : a `{% url %}` quoted in a comment of the attach form (2026-11-03) made every
    attach-form twin fall at the smoke (`'url' takes at least one argument`), measured on the
    recreation of 2026-11-06 — synthesizer, composer, imager, avatarizer. No test compiled the
    rendered sources : the substitution's smoke was the first reader. The park is DERIVED — the
    catalogue's sources and the drafts of the apps born from a manifest — never named here."""

    def test_every_generated_template_compiles(self):
        import json
        from pathlib import Path

        from django.conf import settings
        from django.template import TemplateSyntaxError, engines

        from wama.common import app_registry
        from wama.common.manifests.codegen.templates_gen import render_base
        # Le parc : les sources du catalogue (jumelles) et les apps NÉES d'un manifeste (drafts).
        manifests = {a: _manifeste(a) for a, s in sorted(app_registry.APP_CATALOG.items())
                     if not s.get('sandbox')}
        for draft in sorted((Path(settings.BASE_DIR) / 'manifests' / 'app_drafts').glob('*.json')):
            manifests[f'draft:{draft.stem}'] = json.loads(draft.read_text(encoding='utf-8'))
        engine = engines['django']
        compiled = 0
        for app, manifest in manifests.items():
            if not manifest:
                continue
            for render in (render_index, render_base):
                files, _ = render(manifest)
                for name, src in (files or {}).items():
                    with self.subTest(app=app, template=name):
                        try:
                            engine.from_string(src)
                        except TemplateSyntaxError as exc:
                            self.fail(f'{app}/{name} does not compile : {exc}')
                    compiled += 1
        self.assertGreaterEqual(compiled, len(manifests), 'the park templates were not rendered')


class GeneratedInputMatchTest(SimpleTestCase):
    """L'appariement entrée ↔ modèle d'une app GÉNÉRÉE (2026-11-06) : la vue d'index lit
    `input_match.card_match` — la lecture que sert la modale d'entrée du Studio —, le gabarit charge
    la brique et appelle `WamaInputMatch.init` avec la ligne d'état que la card rend. Avant, aucune
    page générée ne grisait un modèle incompatible (`input_match_ui` rouge sur cinq jumelles)."""

    APP = 'reader'

    def test_the_index_view_passes_the_card_match_read_by_the_studio(self):
        from wama.common.manifests.codegen.views_gen import render_views
        src, reason = render_views(_manifeste(self.APP))
        if not src:
            self.skipTest(f'vues non générées : {reason}')
        self.assertIn('card_match(', src)
        self.assertIn("'input_match': input_match", src)

    def test_the_template_wires_the_brick_on_the_status_line_the_card_renders(self):
        files, reason = render_index(_manifeste(self.APP))
        index = (files or {}).get('index.html') or ''
        if not index:
            self.skipTest(f'gabarit non généré : {reason}')
        self.assertIn("with with_input_match=True", index)
        # La brique qui câble l'appariement lu par le serveur — la même que la modale du Studio.
        self.assertIn('WamaInputMatch.fromCardMatch(', index)
        self.assertNotIn('WamaInputSlots.filePorts', index, 'the wiring lives in the brick, once')
        self.assertIn('input_match|default', index)
        # La ligne d'état que la card rend est celle que le script lit — un seul id, deux lecteurs.
        status = re.search(r"match_status_id='(\w+)'", index)
        self.assertIsNotNone(status, "la card ne rend pas de ligne d'état d'appariement")
        self.assertIn(f"statusId: '{status.group(1)}'", index)


def _park_manifests():
    """The park the generator serves: the catalogue's sources and the apps born from a manifest."""
    import json
    from pathlib import Path

    from django.conf import settings

    from wama.common import app_registry
    manifests = {a: _manifeste(a) for a, s in sorted(app_registry.APP_CATALOG.items())
                 if not s.get('sandbox')}
    for draft in sorted((Path(settings.BASE_DIR) / 'manifests' / 'app_drafts').glob('*.json')):
        manifests[f'draft:{draft.stem}'] = json.loads(draft.read_text(encoding='utf-8'))
    return {a: m for a, m in manifests.items() if m}


class GeneratedPageByDomainTest(SimpleTestCase):
    """`ROUTE §11 #42` ⑦ b (2026-11-15): a generated page has ONE queue, or one PER DOMAIN when
    several domains share its element model (`views_gen.page_domains`, read by the view and by the
    template). The shape is the one of the real pages — a pane `data-domain`, a settings host
    `data-domain-settings`, an entry card, a bar and a queue of its own, its ⚙ openers declared for
    it. The park is derived, no app is named."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from wama.common.manifests.codegen.views_gen import page_domains, render_views
        cls.pages = []
        for app, manifest in _park_manifests().items():
            files, _ = render_index(manifest)
            index = (files or {}).get('index.html')
            if index:
                cls.pages.append((manifest.get('key'), page_domains(manifest.get('body') or {}),
                                  index, render_views(manifest)[0] or ''))

    def test_the_park_holds_both_kinds_of_pages(self):
        self.assertTrue([p for p in self.pages if p[1]], 'no page with several domains')
        self.assertTrue([p for p in self.pages if not p[1]], 'no page with one queue')

    def test_no_placeholder_of_the_generator_reaches_a_page(self):
        for app, _doms, index, _views in self.pages:
            with self.subTest(app=app):
                self.assertNotIn('\x00', index)

    def test_a_page_with_one_queue_keeps_its_ids_and_names_no_domain(self):
        for app, doms, index, views in self.pages:
            if doms or 'element_pages.' in index:
                continue
            with self.subTest(app=app):
                self.assertIn(f"queue_id='{app}Queue' batches=batches_list", index)
                self.assertNotIn('data-domain', index)
                self.assertNotIn('batches_by_domain', views)

    def test_every_shared_domain_has_its_pane_its_host_its_queue_and_its_wiring(self):
        for app, doms, index, views in self.pages:
            markup, _, script = index.partition('{% block app_scripts %}')
            for dom in [d['id'] for d in doms]:
                pid = f'{app}_{dom}'
                with self.subTest(app=app, domain=dom):
                    self.assertEqual(1, markup.count(f'data-domain="{dom}"'))
                    # Its pane is NAMED: a gesture shows the domain of a card by the id of its pane.
                    self.assertIn(f'id="{pid}Tab" role="tabpanel" data-domain="{dom}"', markup)
                    self.assertEqual(1, markup.count(f'data-domain-settings="{dom}"'))
                    self.assertIn(f"card_domain='{dom}' card_id='{pid}NewItem'", markup)
                    self.assertIn(f"domain='{dom}' queue_id='{pid}Queue' "
                                  f"batches=domain_batches.{dom} ", markup)
                    # An id the script reads is an id the markup writes — for THIS domain.
                    read = set(re.findall(r"'(%s[A-Za-z]+)'" % re.escape(pid), script))
                    self.assertTrue({f'{pid}Queue', f'{pid}PanelParams', f'{pid}DropZone'} <= read)
                    for name in sorted(read - {f'{pid}Batch'}):
                        self.assertIn(name, markup, f'{name} is read and never written')
                    self.assertIn(f'domain_pages.{dom}.params_json|script_json', script)
                    # The input ↔ model matching of its card is the one read for THIS domain.
                    self.assertIn(f"var MATCH = {{{{ domain_pages.{dom}.input_match|default:", script)
                    # Its wiring lives in a scope of its own: a shared one PARSES (`var` twice,
                    # a function declared twice) and the last domain would win every name.
                    opened = script.split(f'// ── Domaine `{dom}` ──\n', 1)[-1]
                    self.assertTrue(opened.startswith('    (function () {\n'), opened[:40])
                    # A ⚙ opener (card, batch) is declared once per domain, FOR that domain.
                    openers = len(re.findall(r'WamaQueueActions\.on(?:Batch)?Settings\(', script))
                    self.assertEqual(0, openers % len(doms))
                    self.assertEqual(openers // len(doms),
                                     script.count("}, { domain: '%s' });" % dom))
            if doms:
                with self.subTest(app=app):
                    self.assertIn("{% include 'common/_domain_tabs.html' with app='" + app, markup)
                    self.assertIn('with_modes=True', script)
                    self.assertEqual(1, script.count('window._batchImport = WamaBatchImport('))
                    self.assertEqual(len(doms) - 1, script.count('idBase:'))
                    # The view: the common brick ranges the batches, each card reads ITS schema.
                    self.assertIn(f"batches_by_domain('{app}', batches_list)", views)
                    self.assertIn("'domain_batches': domain_batches", views)
                    self.assertIn('element_schema(item)', views)
                    self.assertIn("'input_match': _domain_match(dom)", views)
                    self.assertIn(".get('inputs') or [], domain=dom))", views)
                    self.assertNotIn('{{ input_match|', script)

    def test_the_element_of_a_domain_with_its_own_routes_is_generated_like_the_real_app(self):
        """`ROUTE §11 #42` reste ii (2026-11-16): a domain that declares a route prefix has its own
        element. The generator renders it as the real app does — its routes under its prefix by the
        common factories (no 501 stub), its task on ITS model under ITS surface, its registries under
        its surface."""
        import ast

        from wama.common.manifests.codegen import apps_gen, tasks_gen, views_gen
        from wama.common.utils.app_modes import surface_name
        seen = 0
        for app, manifest in sorted(_park_manifests().items()):
            body = manifest.get('body') or {}
            elements = views_gen.element_bodies(body, manifest.get('key'))[1:]
            if not elements:
                continue
            views, why = views_gen.render_views(manifest)
            tasks, _ = tasks_gen.render_tasks(manifest)
            apps, _ = apps_gen.render_apps(manifest)
            self.assertTrue(views and tasks and apps, why)
            defined = {n.name if hasattr(n, 'name') else t.id
                       for n in ast.parse(views).body
                       for t in (n.targets if isinstance(n, ast.Assign) else [n])
                       if isinstance(n, (ast.FunctionDef, ast.ClassDef))
                       or isinstance(t, ast.Name)}
            skeleton = set()
            for call in ast.walk(ast.parse(tasks)):
                if isinstance(call, ast.Call) and getattr(call.func, 'id', '') == 'run_item_task':
                    kw = {k.arg: k.value for k in call.keywords}
                    skeleton.add((getattr(kw.get('app_id'), 'value', None),
                                  getattr(kw.get('model'), 'id', None)))
            for surface, prefix, own in elements:
                key = manifest.get('key')
                model = own['processing']['item_model']
                with self.subTest(app=app, surface=surface):
                    self.assertEqual(surface_name(key, prefix), surface)
                    routes = [f'{prefix}_{e}' for e in own['processing']['endpoints']]
                    self.assertTrue(routes)
                    self.assertFalse([r for r in routes if r not in defined],
                                     'a route of the element has no view')
                    stubbed = [r for r in routes if re.search(
                        rf'^def {r}\(request.*\n.*status=501', views, re.M)]
                    self.assertFalse(stubbed, 'a route of the element is a 501 stub')
                    self.assertIn(f"app_id='{surface}'", views)
                    self.assertIn((surface, model), skeleton)
                    self.assertIn(f"register_app_detail_spec('{surface}', {model}", apps)
                    # The page: a pane of ITS domain, fed by ITS context, its routes, its card.
                    files, why = render_index(manifest)
                    self.assertTrue(files, why)
                    dom = own['modes']['domains'][0]['id']
                    index, card = files['index.html'], files.get(f'_generic_{prefix}_card.html', '')
                    markup, _, script = index.partition('{% block app_scripts %}')
                    self.assertEqual(1, markup.count(f'data-domain="{dom}"'))
                    self.assertEqual(1, markup.count(f'data-domain-settings="{dom}"'))
                    self.assertIn(f'batches=element_pages.{prefix}.batches_list', markup)
                    self.assertIn(f"card_template='{key}/_generic_{prefix}_card.html'", markup)
                    self.assertIn(f"url '{key}:{prefix}_batch_create'", index,
                                  re.findall(r"url '[^']*(?:upload|batch_create)[^']*'", index))
                    self.assertIn(f"url 'common:unified_preview' '{surface}' elem.id", card)
                    self.assertNotIn(f"unified_preview' '{key}'", card)
                    self.assertIn(f"'{prefix}': {prefix}__page(request)", views)
                    # …and the page view hands it to the template the pane reads.
                    self.assertIn("'element_pages': _element_pages(request),", views)
                    self.assertIn(f'// ── Domaine `{dom}` ──\n    (function () {{\n', script)
                    seen += 1
            with self.subTest(app=app):
                self.assertIn((manifest.get('key'), body['processing']['item_model']), skeleton)
        self.assertGreater(seen, 0, 'no domain of the park has an element of its own')

    def test_the_output_process_is_rendered_with_the_nature_of_each_element(self):
        """The COMMON « Sortie » process (`pipeline_decl.COMMON_PROCESSES`) is rendered, not left as
        a hole, when its arguments are in the manifest (2026-11-17): the element's result field, the
        nature of ITS domains — a constant when they accept one, else its declared nature column —
        and the app that runs it. Park-wide: every element of an app whose pipeline has the step."""
        from wama.common.manifests.codegen import tasks_gen, views_gen
        from wama.common.manifests.codegen.pipeline_decl import declared_pipeline, process_specs
        seen = 0
        for app, manifest in sorted(_park_manifests().items()):
            pipeline, _ = declared_pipeline(manifest.get('key') or '')
            steps = [s['key'] for s in process_specs(pipeline)] if pipeline else []
            if 'output' not in steps:
                continue
            tasks, _ = tasks_gen.render_tasks(manifest)
            for _surface, _prefix, body in views_gen.element_bodies(manifest['body'], manifest['key']):
                out_file = views_gen._donnees({'key': '', 'body': body}).get('out_file')
                natures = list(dict.fromkeys(
                    t for d in (body.get('modes') or {}).get('domains') or []
                    if not d.get('route_prefix') for t in d.get('accepts') or []))
                for task in (t['function'] for t in body['processing'].get('tasks') or []
                             if t.get('lifecycle')):
                    marker = f'def _process_{task}_output(item, ctx):'
                    if marker not in tasks:      # pipeline non rendu par élément (l'imager)
                        continue
                    glue = tasks.split(marker, 1)[-1].split('\ndef ')[0]
                    with self.subTest(app=app, task=task):
                        if not out_file or not natures:
                            self.assertIn('NotImplementedError', glue)
                            continue
                        expected = (repr(natures[0]) if len(natures) == 1
                                    else f"(lambda item: getattr(item, ")
                        self.assertIn(f"return output_step({out_file!r}, domain={expected}", glue)
                        self.assertIn('app_id=ctx.app_id)(item, ctx)', glue)
                        seen += 1
        self.assertGreater(seen, 1, 'no element of the park renders its output glue')
        # The nature is that of the element's OWN domains: a domain with routes of its own belongs
        # to another element, and must not turn a one-nature element into a nature read per item.
        from wama.common.manifests.codegen.pipeline_decl import COMMON_PROCESSES
        body = {'modes': {'domains': [{'id': 'main', 'accepts': ['image']},
                                      {'id': 'other', 'accepts': ['audio'], 'route_prefix': 'x'}]},
                'processing': {}, 'data': {'models': []}}
        call = tasks_gen._common_glue_call(COMMON_PROCESSES['output'], {}, {'outputs': ['out']}, body)
        self.assertEqual("output_step('out', domain='image', app_id=ctx.app_id)", call[2])

    def test_the_script_of_every_generated_page_parses(self):
        """Django tags neutralised, the page script is PARSED by V8 (never run): one scope per
        domain, so the same names live once in each."""
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent')
        ctx = MiniRacer()
        for app, _doms, index, _views in self.pages:
            script = index.partition('{% block app_scripts %}')[2]
            bodies = re.findall(r'<script>(.*?)</script>', script, re.S)
            self.assertTrue(bodies)
            for body in bodies:
                body = re.sub(r'\{%\s*comment\s*%\}.*?\{%\s*endcomment\s*%\}', '', body, flags=re.S)
                body = re.sub(r'\{%.*?%\}', '', body, flags=re.S)
                body = re.sub(r'\{\{.*?\}\}', 'null', body, flags=re.S)
                with self.subTest(app=app):
                    ctx.eval('(function(){' + body + '\n})')

    def test_an_element_is_born_and_set_with_the_schema_of_its_domain(self):
        """The WRITE side: the generated birth functions are EXECUTED. Whatever tells the domain of
        an element (the detected nature, or what the deposit posts — the field the detail spec
        looks at), the common cascade receives the schema and the panel memory of THAT domain; the
        ⚙ of an element and of a batch read the schema of the element among all the app's names."""
        import ast
        from unittest import mock

        from wama.common.utils import user_settings
        from wama.common.utils.app_modes import (domain_schema, domain_schema_name,
                                                 element_domain_or_first)
        from wama.common.utils.detail_registry import DetailRegistry
        born = 0
        for app, doms, _index, views in self.pages:
            if not doms:
                continue
            registered = DetailRegistry.get(app)
            model, form = registered['model'], registered['spec']['params_schema']
            functions = {n.name: ast.get_source_segment(views, n) for n in ast.parse(views).body
                         if isinstance(n, ast.FunctionDef)}
            space = {model.__name__: model, '_OPTIONS_FIELD': None}
            exec('\n\n'.join(functions[n] for n in
                             ('_birth_domain', '_element_settings', '_deposit_settings')), space)
            by_schema = {domain_schema_name(app, d['id']): d['id'] for d in doms}
            for value, schema_name in sorted((form.get('map') or {}).items()):
                expected = by_schema[schema_name]
                for how in ({'nature': value, 'post': None}, {'nature': '', 'post': {form['field']: value}}):
                    told = space['_birth_domain'](**how)
                    if told != expected:      # this app does not tell the domain that way
                        self.assertEqual(element_domain_or_first(model()), told)
                        continue
                    with self.subTest(app=app, domain=expected, how=sorted(how)), \
                            mock.patch.object(user_settings, 'new_element_settings',
                                              return_value={}) as cascade, \
                            mock.patch.object(user_settings, 'save_panel_settings') as memory:
                        space['_deposit_settings'](None, how['nature'], how['post'])
                        self.assertEqual(domain_schema(app, expected), cascade.call_args.args[2])
                        self.assertEqual(expected, cascade.call_args.kwargs['domain'])
                        self.assertEqual(domain_schema(app, expected), memory.call_args.args[2])
                        self.assertEqual(expected, memory.call_args.kwargs['domain'])
                        born += 1
            with self.subTest(app=app):
                self.assertIn('schema=_element_schema,', views)
                self.assertIn(f"_app_schemas('{app}')", views)
        self.assertGreater(born, 1, 'no birth was measured on a second domain')
