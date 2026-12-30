"""Manipulation DIRECTE de la file (CARD_DESIGN §3bis) — invariants du drag&drop.

Trois familles :
  1. le JUMELAGE `nature_of` ↔ `group_key` (analyse AST, jamais grep) ;
  2. le refus de fusion entre natures incompatibles (comportement, en base) ;
  3. l'ordre manuel de la file (`queue_index` + tri `manual`).
"""

import ast
import re
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import RequestFactory, SimpleTestCase, TestCase

RACINE = Path(settings.BASE_DIR)

FABRIQUES = {'make_queue_manipulation_views', 'make_queue_manipulation_views_direct',
             '_make_qm'}


def _jumelles():
    """Labels des jumelles de BAC À SABLE (`converter_01`…), lus à leur registre.

    ⚠ EXEMPTÉES des invariants ci-dessous, et c'est un choix argumenté, pas un contournement.
    Leur `views.py` n'est pas écrit à la main : c'est la SORTIE FIGÉE d'une exécution passée du
    générateur. L'auditer reviendrait à mesurer la dernière régénération, pas le générateur —
    et à rendre rouge, à chaque évolution du codegen, un fichier que personne n'a le devoir de
    tenir à jour entre deux `app_sandbox`.

    Le générateur, lui, EST vérifié : `CodegenJumelleTest` ci-dessous lit le gabarit à la
    source. C'est là que l'invariant doit tenir — les jumelles l'hériteront à leur prochaine
    régénération. *Exempter l'artefact et tester la fabrique, jamais l'inverse.*
    """
    import json
    fichier = RACINE / 'wama' / 'sandbox_apps.json'
    if not fichier.exists():
        return set()
    try:
        return {e['label'] for e in json.loads(fichier.read_text(encoding='utf-8'))
                if e.get('label')}
    except (ValueError, KeyError):
        return set()


def _queue_piece_source():
    """La FILE commune (2026-10-20) : les pages d'app et le générateur l'incluent, et c'est elle
    qui pose le conteneur, ses attributs de manipulation et l'entrée commune."""
    return (RACINE / 'wama' / 'common' / 'templates' / 'common'
            / '_queue.html').read_text(encoding='utf-8')


def _apps_de_file():
    """Les `views.py` des apps du monde MÉDIA qui déclarent une file (hors jumelles)."""
    jumelles = _jumelles()
    for chemin in sorted((RACINE / 'wama').glob('*/views.py')):
        if chemin.parent.name not in jumelles:
            yield chemin.parent.name, chemin


def _kwarg(appel: ast.Call, nom: str):
    for kw in appel.keywords:
        if kw.arg == nom:
            return kw.value
    return None


def _appels(arbre):
    return [n for n in ast.walk(arbre) if isinstance(n, ast.Call)]


class JumelageNatureGroupKeyTest(TestCase):
    """⚠⚠ LE test de ce chantier (remarque de Fabien, 2026-09-04).

    La question « ces deux cards peuvent-elles fusionner en lot ? » avait DÉJÀ une réponse
    dans le dépôt : `group_into_batches_by_nature(nature_of=…)`, qui décide à l'import de ce
    qui va ensemble. Le drag&drop repose la même question après coup. S'il y répond avec sa
    propre règle, les deux chemins divergent — l'import refuse de mélanger image et vidéo
    pendant que le glisser-déposer l'autorise, dans la même app.

    Ce test interdit la divergence PAR CONSTRUCTION : la fonction passée en `nature_of` doit
    être exactement celle passée en `group_key`. C'est aussi ce qui force à la NOMMER — une
    lambda inline ne se partage pas, et c'est sous cette forme qu'elle vivait dans 3 apps.

    Analyse AST et non grep : un grep compte des occurrences d'un motif, il ne dit pas quel
    argument d'quel appel les porte (leçon « un relevé par motif NE CONCLUT PAS »).

    ⚠ 2026-10-17 — la forme ci-dessus est DEVENUE SANS OBJET : depuis le 2026-10-16 aucune app
    n'appelle plus `nature_of=` (l'arrivée est la fabrique, `consolidate_arrival`, qui lit
    `group_key` pour ses deux gestes). L'ancien corps passait donc sur RIEN — chaque app tombait
    dans son « mono-nature : rien à défendre ». La divergence import/drag&drop est désormais
    impossible par construction ; ce qui reste à tenir est sa cousine, celle qui a cassé l'imager :
    une app qui FIGE une nature sur le lot (`batch_extra`) doit ranger par elle (`group_key`), et
    aucune app ne regroupe plus à côté de sa fabrique.
    """

    def test_an_app_that_sets_a_nature_on_the_batch_groups_by_it(self):
        problems, factories = [], 0
        for app, path in _apps_de_file():
            calls = _appels(ast.parse(path.read_text(encoding='utf-8')))
            for call in calls:
                name = (call.func.id if isinstance(call.func, ast.Name)
                        else getattr(call.func, 'attr', None))
                if name == 'group_into_batches_by_nature' or _kwarg(call, 'nature_of') is not None:
                    problems.append(f"{app} : regroupement écrit à côté de la fabrique "
                                    f"(`{ast.unparse(call)[:60]}…`) — `consolidate_arrival`")
                if name not in FABRIQUES:
                    continue
                factories += 1
                if _kwarg(call, 'batch_extra') is not None and _kwarg(call, 'group_key') is None:
                    problems.append(f"{app} : `batch_extra` fige une nature sur le lot sans "
                                    f"`group_key` — une arrivée mêlée forme UN lot à la nature "
                                    f"du premier élément (le défaut de l'imager, 2026-10-16)")
        self.assertGreaterEqual(factories, 10, 'la relève des fabriques ne voit plus les apps')
        self.assertEqual([], problems, '\n'.join(problems))


class CodegenJumelleTest(TestCase):
    """Une app GÉNÉRÉE naît-elle avec le geste — et avec la garde de compatibilité ?

    C'est ici que l'invariant tient pour les jumelles (cf. `_jumelles()`) : on lit le GABARIT,
    pas son produit figé. Sans ce test, toute app générée après le 2026-09-04 naîtrait avec une
    file inerte — et l'inertie est MUETTE (`_app_scripts.html` documente le cas de
    converter_01, qui n'a chargé aucun script d'app pendant des semaines sans une seule erreur
    console).
    """

    def test_le_gabarit_emet_les_cinq_endpoints_et_la_nature_partagee(self):
        from wama.common.manifests.codegen import urls_gen, views_gen

        source_urls = Path(urls_gen.__file__).read_text(encoding='utf-8')
        for route in ('reorder', 'reorder_queue', 'merge', 'move_to_batch',
                      'remove_from_batch', 'consolidate'):
            self.assertIn(f"'{route}':", source_urls,
                          f"route `{route}` absente du gabarit d'urls généré")

        source_vues = Path(views_gen.__file__).read_text(encoding='utf-8')
        for cle in ("_qm['reorder_queue']", "_qm['merge']"):
            self.assertIn(cle, source_vues, f"{cle} non exporté par le gabarit de vues")
        # La nature EST partagée : émise comme fonction nommée, lue par la fabrique, qui sert les
        # deux gestes — l'import (`consolidate_arrival`, 2026-10-16) et le glisser-déposer.
        self.assertIn('def _nature_de_lot(', source_vues)
        self.assertIn('group_key=_nature_de_lot', source_vues)
        self.assertIn('consolidate_arrival(', source_vues)
        self.assertNotIn('nature_of=lambda o:', source_vues,
                         "une lambda inline ne se partage pas — cf. `_jumelles()`")

    def test_le_gabarit_de_file_pose_les_attributs_de_manipulation(self):
        from wama.common.manifests.codegen import templates_gen

        source = Path(templates_gen.__file__).read_text(encoding='utf-8')
        # Depuis le 2026-10-20 le générateur inclut la FILE commune, qui pose les attributs.
        self.assertIn("include 'common/_queue.html'", source,
                      "le générateur n'inclut plus la file commune")
        self.assertIn('queue_dnd_attrs', _queue_piece_source(),
                      "le conteneur de la file commune ne déclare pas ses URLs → file inerte, "
                      "et l'inertie ne lève aucune erreur")

    def test_le_gabarit_ENROBE_ses_entrees_unitaires(self):
        """Une carte simple doit porter `data-entry-batch-id`, sinon l'ordre la SAUTE.

        ⚠ DÉFAUT CORRIGÉ le 2026-09-09, trouvé sur le converter puis retrouvé DANS LA FABRIQUE.
        `batchIdOf` (brique de manipulation directe) nomme une entrée par `data-batch-id` (lot déplié) ou
        `data-entry-batch-id` (carte unitaire) ; `reorder_queue` fait ensuite
        `entries(queue).map(batchIdOf).filter(Boolean)`. Une carte nue rend `null`, donc le
        `filter` l'ÉCARTE : réordonner la file n'envoyait au serveur que ses LOTS, et l'ordre
        revenait au rechargement suivant. Rien ne levait — le geste marchait à moitié.

        *On corrige la fabrique, pas seulement l'artefact* : sans ce test, toute app générée
        après coup aurait réintroduit le défaut sans qu'on le sache.
        """
        from wama.common.manifests.codegen import templates_gen

        source = Path(templates_gen.__file__).read_text(encoding='utf-8')
        # Le chemin depuis le 2026-10-20 : générateur → file commune → entrée commune.
        self.assertIn("include 'common/_queue.html'", source)
        self.assertIn("include 'common/_queue_entry.html'", _queue_piece_source())
        entry = (RACINE / 'wama' / 'common' / 'templates' / 'common'
                 / '_queue_entry.html').read_text(encoding='utf-8')
        self.assertIn('wama-queue-entry', entry,
                      "le gabarit généré rend ses cartes unitaires SANS enrobage d'entrée")
        self.assertIn('data-entry-batch-id', entry,
                      "l'enrobage généré ne porte pas l'id de lot : `reorder_queue` sautera "
                      "les entrées unitaires, en silence")

    def test_aucune_file_du_parc_ne_rend_une_carte_unitaire_NUE(self):
        """Le même invariant, côté apps ÉCRITES À LA MAIN.

        Le converter était le seul à rendre sa carte simple nue (mesuré ce jour) : il ne passe
        pas par `common/_queue_entry.html`, la brique qui pose l'enrobage pour les autres. On
        exige donc l'un OU l'autre — la brique, ou l'enrobage écrit — et jamais rien.
        """
        manquants = []
        seen = 0
        jumelles = _jumelles()
        for gabarit in sorted((RACINE / 'wama').glob('*/templates/*/index.html')):
            if gabarit.parts[-4] in jumelles:
                continue                       # gabarit GÉNÉRÉ — cf. `_jumelles()`
            texte = gabarit.read_text(encoding='utf-8')
            # La FILE commune (2026-10-20) passe par l'entrée commune : elle compte comme elle.
            if 'class="wama-queue-' not in texte and "'common/_queue.html'" not in texte:
                continue                       # pas de file dans cette page
            seen += 1
            if ('_queue_entry.html' in texte) or ('data-entry-batch-id' in texte) \
                    or ("'common/_queue.html'" in texte):
                continue
            manquants.append(str(gabarit.relative_to(RACINE)))
        # Garde anti-vide : sans elle, un motif qui ne trouve plus aucune file rend ce test vert.
        self.assertGreaterEqual(seen, 10, f"seulement {seen} page(s) de file relevée(s)")
        self.assertEqual([], manquants,
                         "files rendant des entrées unitaires sans id de lot (l'ordre les "
                         "sautera) :\n" + "\n".join(manquants))

    def test_la_page_RENDUE_du_converter_porte_l_id_de_lot_sur_sa_carte_simple(self):
        """La mesure qui compte : la PAGE, pas le texte du gabarit.

        Les deux tests ci-dessus lisent des fichiers — ils attestent qu'un attribut est ÉCRIT,
        pas qu'il est RENDU (une condition de gabarit, un `{% if %}` mal placé, et il
        disparaîtrait sans qu'aucun des deux ne bouge). Celui-ci crée un batch-of-1 réel et lit
        le HTML servi.
        """
        from django.contrib.auth.models import Group, User
        from wama.accounts.permissions import GROUP_PREFIX
        from wama.converter.models import ConversionBatch, ConversionJob

        u = User.objects.create_user('converter_ordre', password='x')
        for role in ('communication', 'recherche', 'ingenierie', 'administratif'):
            g, _ = Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')
            u.groups.add(g)
        self.client.force_login(u)

        lot = ConversionBatch.objects.create(user=u, total=1)
        ConversionJob.objects.create(user=u, input_filename='temoin_ordre.png', batch=lot)

        rep = self.client.get('/converter/')
        self.assertEqual(200, rep.status_code)
        html = rep.content.decode('utf-8', 'replace')
        self.assertIn(f'data-entry-batch-id="{lot.id}"', html,
                      "la carte simple du converter est rendue SANS son id de lot : "
                      "`reorder_queue` la sautera en silence")
        # …et l'enrobage ne doit pas changer la disposition : `display:contents`, comme la brique.
        self.assertIn('class="wama-queue-entry" style="display:contents"', html)


class RefusDeFusionTest(TestCase):
    """Le refus est-il RÉELLEMENT appliqué — pas seulement déclaré ?

    ⚠ Un test qui ne vérifierait que le câblage (le kwarg est passé) attesterait une ADOPTION,
    jamais un FONCTIONNEMENT (`WAMA_VERIFICATION §1`). On exerce donc la vue.
    """

    def setUp(self):
        self.user = User.objects.create_user('dnd_refus', 'dnd@test.local', 'x')
        self.rf = RequestFactory()

    def _requete(self, donnees):
        r = self.rf.post('/', donnees)
        r.user = self.user
        return r

    def test_deplacer_dans_un_lot_de_nature_differente_est_refuse(self):
        from wama.converter.models import ConversionBatch, ConversionJob
        from wama.converter.views import move_to_batch

        lot_image = ConversionBatch.objects.create(user=self.user, total=1, media_type='image')
        ConversionJob.objects.create(user=self.user, media_type='image', batch=lot_image,
                                     batch_row_index=0)
        video = ConversionJob.objects.create(user=self.user, media_type='video')

        rep = move_to_batch(self._requete({'batch_id': lot_image.id}), pk=video.id)

        self.assertEqual(409, rep.status_code)
        video.refresh_from_db()
        self.assertIsNone(video.batch, "la vidéo ne doit PAS avoir rejoint le lot d'images")

    def test_deplacer_dans_un_lot_de_meme_nature_est_accepte(self):
        from wama.converter.models import ConversionBatch, ConversionJob
        from wama.converter.views import move_to_batch

        lot = ConversionBatch.objects.create(user=self.user, total=1, media_type='image')
        ConversionJob.objects.create(user=self.user, media_type='image', batch=lot,
                                     batch_row_index=0)
        autre = ConversionJob.objects.create(user=self.user, media_type='image')

        rep = move_to_batch(self._requete({'batch_id': lot.id}), pk=autre.id)

        self.assertEqual(200, rep.status_code)
        autre.refresh_from_db()
        self.assertEqual(lot.id, autre.batch_id)

    def test_fusionner_des_natures_differentes_est_refuse(self):
        """`merge` REFUSE — c'est le geste du drag&drop, on a visé une card précise."""
        from wama.converter.models import ConversionJob
        from wama.converter.views import merge

        img = ConversionJob.objects.create(user=self.user, media_type='image')
        vid = ConversionJob.objects.create(user=self.user, media_type='video')

        r = self.rf.post('/', {'ids': [str(img.id), str(vid.id)]})
        r.user = self.user
        rep = merge(r)

        self.assertEqual(409, rep.status_code)
        img.refresh_from_db(); vid.refresh_from_db()
        self.assertTrue(img.batch_id is None or img.batch_id != vid.batch_id)

    def test_consolidate_lui_RANGE_par_nature_au_lieu_de_refuser(self):
        """Le pendant du test ci-dessus, et la raison d'être des deux noms.

        `consolidate` est le chemin d'IMPORT : on vient de déposer un dossier mélangé, on veut
        qu'il se range — deux lots, pas un refus. Router le drag&drop dessus (ce que faisait
        mon premier jet) rendait « succès » après n'avoir rien fait de visible."""
        from wama.converter.models import ConversionJob
        from wama.converter.views import consolidate

        img = ConversionJob.objects.create(user=self.user, media_type='image')
        vid = ConversionJob.objects.create(user=self.user, media_type='video')

        # `ids` : depuis le 2026-10-16 le `consolidate` du converter est celui de la fabrique
        # (son champ historique `job_ids` est parti avec la version locale).
        r = self.rf.post('/', {'ids': [str(img.id), str(vid.id)]})
        r.user = self.user
        rep = consolidate(r)

        self.assertEqual(200, rep.status_code)
        img.refresh_from_db(); vid.refresh_from_db()
        self.assertIsNotNone(img.batch_id)
        self.assertIsNotNone(vid.batch_id)
        self.assertNotEqual(img.batch_id, vid.batch_id,
                            "l'import RANGE par nature : deux lots, jamais un lot mixte")


class LecteurDIdsSurMultipartTest(TestCase):
    """Les `consolidate` PROPRES aux apps survivent-ils à un FormData dont le flux est CONSOMMÉ ?

    La forme EXACTE de la panne du 2026-09-07 : la brique d'import commune poste la
    consolidation en multipart ; le middleware CSRF lit `request.POST` sur tout POST (flux
    consommé) ; la vue lit ensuite `request.body` → `RawPostDataException`, que son
    `except (ValueError, TypeError)` ne rattrape pas → 500 → le lot de 2 fichiers ne se forme
    plus. Trois apps portées le même soir, trois fois le même 500 — la garde vivait dans la
    fabrique commune (22/08) sans ses jumeaux.

    ⚠ Le client de test n'applique pas le middleware CSRF : sans le `r.POST` explicite
    ci-dessous, `request.body` reste lisible et ces tests seraient verts sur le code cassé.
    """

    #: (app, vue) — les vues `consolidate` qu'écrivaient des apps. Depuis le 2026-10-16 elles
    #: viennent TOUTES de la fabrique (`ArrivalIsDeclaredOnceTest` le garde) et lisent toutes
    #: `ids` : la liste reste, comme épreuve du lecteur sur le geste réel de chaque app.
    VUES = [
        ('converter', 'consolidate'),
        ('describer', 'consolidate'),
        ('synthesizer', 'consolidate'),
        ('enhancer', 'consolidate'),
        ('enhancer', 'audio_consolidate'),
        ('anonymizer', 'consolidate'),
    ]

    def setUp(self):
        self.user = User.objects.create_user('dnd_multipart', 'mp@test.local', 'x')
        self.rf = RequestFactory()

    def _formdata_consomme(self, champ):
        r = self.rf.post('/', {champ: ['1', '2']})      # multipart : le défaut de RequestFactory
        r.user = self.user
        _ = r.POST                                       # ce que fait le middleware CSRF
        return r

    def test_la_premisse_tient_le_flux_consomme_rend_request_body_illisible(self):
        from django.http import RawPostDataException
        r = self._formdata_consomme('ids')
        with self.assertRaises(RawPostDataException):
            _ = r.body

    def test_le_lecteur_commun_lit_les_ids_d_un_formdata_consomme(self):
        from wama.common.utils.queue_manipulation import ids_from_request
        self.assertEqual([1, 2], ids_from_request(self._formdata_consomme('ids')))

    def test_chaque_consolidate_d_app_repond_sur_un_formdata_consomme(self):
        """Ids inconnus → réponse « rien à consolider », jamais un 500 : c'est le lecteur qu'on éprouve."""
        import importlib
        for app, nom in self.VUES:
            with self.subTest(app=app, vue=nom):
                vue = getattr(importlib.import_module(f'wama.{app}.views'), nom)
                rep = vue(self._formdata_consomme('ids'))
                self.assertEqual(200, rep.status_code)

    def test_aucun_consolidate_d_app_ne_lit_request_body(self):
        """Garde mécanique : la prochaine vue qui recopie l'ancien `try/except` sort ici en rouge."""
        import importlib
        import inspect
        for app, nom in self.VUES:
            with self.subTest(app=app, vue=nom):
                vue = getattr(importlib.import_module(f'wama.{app}.views'), nom)
                # CODE seul : le commentaire qui explique POURQUOI on ne lit pas `request.body`
                # le cite forcément — un garde qu'un commentaire fait tomber devine au lieu de
                # mesurer (même leçon que `find_code` dans la grille, 19/08).
                code = '\n'.join(l for l in inspect.getsource(inspect.unwrap(vue)).splitlines()
                                 if not l.strip().startswith('#'))
                self.assertNotIn('request.body', code)
                self.assertIn('ids_from_request', code)


class OrdreManuelDeFileTest(TestCase):
    """`reorder_queue` + le tri `manual` — l'ordre de niveau supérieur, qui n'existait pas."""

    def setUp(self):
        self.user = User.objects.create_user('dnd_ordre', 'dnd2@test.local', 'x')
        self.rf = RequestFactory()

    def _lots(self, n):
        from wama.transcriber.models import BatchTranscript
        return [BatchTranscript.objects.create(user=self.user, total=1) for _ in range(n)]

    def test_reorder_queue_ecrit_1_a_N_et_jamais_0(self):
        from wama.transcriber.views import reorder_queue

        a, b, c = self._lots(3)
        r = self.rf.post('/', {'order': f'{c.id},{a.id},{b.id}'})
        r.user = self.user
        reorder_queue(r)

        a.refresh_from_db(); b.refresh_from_db(); c.refresh_from_db()
        self.assertEqual([1, 2, 3], [c.queue_index, a.queue_index, b.queue_index])
        # Le 0 est RÉSERVÉ à « jamais ordonné » : l'écrire ici replacerait silencieusement
        # une entrée classée dans le paquet des non-classées.
        self.assertNotIn(0, [a.queue_index, b.queue_index, c.queue_index])

    def test_un_id_etranger_n_empeche_pas_le_classement_des_autres(self):
        from wama.transcriber.views import reorder_queue

        a, b = self._lots(2)
        autre = User.objects.create_user('dnd_autre', 'x@test.local', 'x')
        from wama.transcriber.models import BatchTranscript
        pas_a_moi = BatchTranscript.objects.create(user=autre, total=1)

        r = self.rf.post('/', {'order': f'{a.id},{pas_a_moi.id},{b.id}'})
        r.user = self.user
        rep = reorder_queue(r)

        self.assertEqual(200, rep.status_code)
        a.refresh_from_db(); b.refresh_from_db(); pas_a_moi.refresh_from_db()
        self.assertEqual(1, a.queue_index)
        self.assertEqual(3, b.queue_index)
        self.assertEqual(0, pas_a_moi.queue_index, "un lot d'un autre utilisateur reste intact")

    def test_le_tri_manuel_met_les_non_classes_en_tete_par_recence(self):
        """La sémantique du 0 — celle qui fait qu'un import récent ne se noie pas."""
        from datetime import timedelta

        from django.utils import timezone

        from wama.common.utils.queue_view import apply_queue_sort_filter

        maintenant = timezone.now()

        class _Faux:
            def __init__(self, i, qi, minutes):
                self.id, self.queue_index = i, qi
                self.created_at = maintenant - timedelta(minutes=minutes)
                self.total = 1

        entrees = [
            {'obj': _Faux(1, 2, 60), 'items': [], 'success_count': 0,
             'running_count': 0, 'failure_count': 0},
            {'obj': _Faux(2, 1, 50), 'items': [], 'success_count': 0,
             'running_count': 0, 'failure_count': 0},
            {'obj': _Faux(3, 0, 5), 'items': [], 'success_count': 0,     # nouvel arrivant
             'running_count': 0, 'failure_count': 0},
            {'obj': _Faux(4, 0, 40), 'items': [], 'success_count': 0,    # jamais classé, plus vieux
             'running_count': 0, 'failure_count': 0},
        ]
        r = self.rf.get('/', {'sort': 'manual'})
        r.session = {}
        tries, q_sort, _ = apply_queue_sort_filter(r, entrees, name_of=lambda b: '')

        self.assertEqual('manual', q_sort)
        self.assertEqual([3, 4, 2, 1], [e['obj'].id for e in tries],
                         "non classés d'abord (du plus récent au plus ancien), puis 1..N")

    def test_le_tri_manuel_ne_tombe_pas_sur_un_lot_sans_le_mixin(self):
        """Le tri est persisté en SESSION et suit l'utilisateur d'app en app : il doit
        survivre à une file dont le batch n'a pas `queue_index`."""
        from datetime import timedelta

        from django.utils import timezone

        from wama.common.utils.queue_view import apply_queue_sort_filter

        class _SansMixin:
            id, total = 1, 1
            created_at = timezone.now() - timedelta(minutes=1)

        entrees = [{'obj': _SansMixin(), 'items': [], 'success_count': 0,
                    'running_count': 0, 'failure_count': 0}]
        r = self.rf.get('/', {'sort': 'manual'})
        r.session = {}
        tries, _, _ = apply_queue_sort_filter(r, entrees, name_of=lambda b: '')
        self.assertEqual(1, len(tries))


class ReorderInsideALotTest(TestCase):
    """The `reorder` view of BOTH factories orders the rows of a lot through ONE brick
    (`batch_common.set_batch_order`, 2026-11-08) — the gesture the Reader also uses to line up the
    pages of a score."""

    def setUp(self):
        self.user = User.objects.create_user('dnd_rows', 'rows@test.local', 'x')
        self.rf = RequestFactory()

    def _post(self, view, batch, ids):
        request = self.rf.post('/', {'batch_id': batch.id, 'order': ','.join(map(str, ids))})
        request.user = self.user
        return view(request)

    def test_a_linked_lot_takes_the_given_order(self):
        from wama.common.utils.batch_common import batch_elements
        from wama.transcriber.models import BatchTranscript, BatchTranscriptItem, Transcript
        from wama.transcriber.views import reorder
        batch = BatchTranscript.objects.create(user=self.user, total=3)
        works = [Transcript.objects.create(user=self.user) for _ in range(3)]
        for row, work in enumerate(works):
            BatchTranscriptItem.objects.create(batch=batch, transcript=work, row_index=row)
        self._post(reorder, batch, [works[2].id, works[0].id, works[1].id])
        self.assertEqual([works[2].id, works[0].id, works[1].id],
                         [e.id for e in batch_elements(batch, Transcript)])

    def test_a_direct_lot_takes_the_given_order(self):
        from wama.common.utils.batch_common import batch_elements
        from wama.converter.models import ConversionBatch, ConversionJob
        from wama.converter.views import reorder
        batch = ConversionBatch.objects.create(user=self.user, total=2, media_type='image')
        a, b = (ConversionJob.objects.create(user=self.user, media_type='image', batch=batch,
                                             batch_row_index=row) for row in range(2))
        self._post(reorder, batch, [b.id, a.id])
        self.assertEqual([b.id, a.id], [e.id for e in batch_elements(batch, ConversionJob)])


class TheAssistantDoesTheQueueGesturesTest(TestCase):
    """Les gestes de la FILE du menu de la card ont leur outil (2026-12-01, `WAMA_HARNESS §9` T2) :
    chacun poste LA vue de la fabrique `queue_manipulation` de l'app, et dit son refus tel que la
    vue le dit. La garde d'app (`_refus_app`) est mesurée par les gardes de l'API ; on l'ouvre ici
    pour exercer la vue."""

    def setUp(self):
        from unittest import mock
        self.user = User.objects.create_user('dnd_tools', 'tools@test.local', 'x')
        patcher = mock.patch('wama.tool_api._refus_app', return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _jobs(self, natures, batch=None):
        from wama.converter.models import ConversionJob
        return [ConversionJob.objects.create(user=self.user, media_type=n, batch=batch,
                                             batch_row_index=row if batch else 0)
                for row, n in enumerate(natures)]

    def test_move_remove_and_merge_reach_the_views_and_say_why_they_decline(self):
        from wama import tool_api as T
        from wama.converter.models import ConversionBatch
        lot = ConversionBatch.objects.create(user=self.user, total=2, media_type='image')
        first, second = self._jobs(['image', 'image'], batch=lot)
        image, video = self._jobs(['image', 'video'])
        self.assertTrue(T.move_item_to_batch(self.user, 'converter', image.id, lot.id)['moved'])
        image.refresh_from_db()
        self.assertEqual(lot.id, image.batch_id)
        refused = T.move_item_to_batch(self.user, 'converter', video.id, lot.id)
        self.assertIn('nature différente', refused.get('error', ''), refused)
        self.assertTrue(T.remove_item_from_batch(self.user, 'converter', first.id)['removed'])
        first.refresh_from_db()
        self.assertNotEqual(lot.id, first.batch_id)
        alone = T.remove_item_from_batch(self.user, 'converter', first.id)
        self.assertEqual((False, 'déjà isolé'), (alone['removed'], alone.get('reason')))
        merged = T.merge_items_into_batch(self.user, 'converter', [first.id, second.id])
        first.refresh_from_db(); second.refresh_from_db()
        self.assertEqual((True, merged['batch_id']), (merged['merged'], first.batch_id))
        self.assertEqual(first.batch_id, second.batch_id)
        self.assertIn('nature différente',
                      T.merge_items_into_batch(self.user, 'converter',
                                               f'{first.id},{video.id}').get('error', ''))
        self.assertIn('au moins deux', T.merge_items_into_batch(self.user, 'converter',
                                                                [first.id])['error'])

    def test_the_two_orders_reach_their_views(self):
        from wama import tool_api as T
        from wama.common.utils.batch_common import batch_elements
        from wama.converter.models import ConversionBatch, ConversionJob
        lot = ConversionBatch.objects.create(user=self.user, total=2, media_type='image')
        a, b = self._jobs(['image', 'image'], batch=lot)
        listed = {row['id']: row['batch_id']
                  for row in T.list_my_items(self.user, app='converter')['items']}
        self.assertEqual({a.id: lot.id, b.id: lot.id}, listed,
                         'les ids de lot que ces outils prennent, `list_my_items` les rend')
        self.assertTrue(T.reorder_batch_items(self.user, 'converter', lot.id, [b.id, a.id])
                        ['reordered'])
        self.assertEqual([b.id, a.id], [e.id for e in batch_elements(lot, ConversionJob)])
        other = ConversionBatch.objects.create(user=self.user, total=1, media_type='image')
        self.assertEqual(2, T.reorder_my_queue(self.user, 'converter',
                                               [other.id, lot.id])['count'])
        lot.refresh_from_db(); other.refresh_from_db()
        self.assertEqual([1, 2], [other.queue_index, lot.queue_index])
        self.assertIn('error', T.reorder_my_queue(self.user, 'converter', ['x']))

    def test_the_result_ports_post_the_card_menu_route(self):
        """La référence d'un élément ou d'un lot, le résultat existant d'un élément, leur retrait :
        la route du menu (`_RESULT_GESTURES`), celle que le créateur emprunte pour une card neuve."""
        from unittest import mock

        from wama import tool_api as T
        posted = []

        def view(user, route, args, data=None, **kw):
            posted.append((route, list(args), sorted(data)))
            return 200, {'ok': True, 'removed': 1}
        with mock.patch.object(T, '_route_view', side_effect=view):
            self.assertTrue(T.set_item_result_file(self.user, 'transcriber', 'reference_result',
                                                   batch_id=4, remove=True)['done'])
            T.set_item_result_file(self.user, 'transcriber', 'work_result', pk=7, remove=True)
        self.assertEqual([('common:api_result_reference', ['transcriber', 'lot', 4], ['action']),
                          ('common:api_result_import', ['transcriber', 7], ['action'])], posted)
        self.assertIn('UN élément', T.set_item_result_file(self.user, 'transcriber', 'work_result',
                                                          batch_id=4)['error'])
        self.assertIn('OU', T.set_item_result_file(self.user, 'transcriber')['error'])
        self.assertIn('path', T.set_item_result_file(self.user, 'transcriber', pk=7,
                                                     path='/etc/passwd')['error'])


class ExpositionDesUrlsTest(TestCase):
    """La brique JS ne peut agir que sur ce que le gabarit lui DÉCLARE."""

    def test_les_12_files_declarent_leurs_urls_de_manipulation(self):
        """`{% queue_dnd_attrs %}` doit être posé sur CHAQUE conteneur de file.

        Sans lui la file est inerte, et c'est une inertie MUETTE : rien ne plante quand rien
        n'est monté (le défaut exact que `_app_scripts.html` documente pour converter_01).
        """
        manquants = []
        total = 0
        jumelles = _jumelles()
        for gabarit in sorted((RACINE / 'wama').glob('*/templates/*/index.html')):
            if gabarit.parts[-4] in jumelles:
                continue        # gabarit GÉNÉRÉ — cf. `_jumelles()`
            texte = gabarit.read_text(encoding='utf-8')
            # ⚠ Motif RESSERRÉ le 2026-09-09. Il comptait `class="wama-queue-`, qui attrape
            # aussi `wama-queue-ENTRY` — l'enrobage d'une entrée unitaire, pas une file. Les
            # neuf autres apps passent par `common/_queue_entry.html` (fichier séparé), donc
            # leur `index.html` n'avait jamais contenu ce mot : le piège dormait jusqu'à ce que
            # le converter écrive son enrobage à la main. Le conteneur, lui, est TOUJOURS
            # `class="wama-queue-{{ card_layout … }}"`.
            # *Un motif qui vaut pour neuf cas sur dix n'est pas une mesure, c'est une chance.*
            # La FILE commune (2026-10-20) pose les attributs elle-même : une inclusion = une
            # file déclarée — à condition que la pièce les pose, vérifié ci-dessous.
            pieces = texte.count("'common/_queue.html'")
            files = texte.count('class="wama-queue-{{') + pieces
            if not files:
                continue
            total += files
            poses = texte.count('queue_dnd_attrs') + pieces
            if poses < files:
                manquants.append(
                    f"{gabarit.relative_to(RACINE)} : {files} file(s), "
                    f"{poses} `queue_dnd_attrs`")
        self.assertIn('queue_dnd_attrs', _queue_piece_source())
        self.assertGreaterEqual(total, 12, f"seulement {total} file(s) relevée(s)")
        self.assertEqual([], manquants, "\n".join(manquants))

    def test_le_tag_n_emet_que_les_routes_qui_existent(self):
        from wama.common.templatetags.wama_actions import queue_dnd_attrs

        rendu = str(queue_dnd_attrs('transcriber'))
        for attendu in ('data-wama-dnd="transcriber"', 'data-dnd-reorder-url',
                        'data-dnd-reorder-queue-url', 'data-dnd-move-url',
                        'data-dnd-remove-url', 'data-dnd-merge-url'):
            self.assertIn(attendu, rendu)

        # Une app sans aucune de ces routes n'émet RIEN — donc la brique ne monte pas, et
        # aucun geste ne part dans le vide.
        self.assertEqual('', str(queue_dnd_attrs('filemanager')))

    def test_le_domaine_choisit_la_bonne_famille_de_routes(self):
        """L'enhancer a DEUX files sur la même page : la file audio doit recevoir les routes
        `audio_*`, sinon un glisser-déposer dans l'audio écrirait dans la file image/vidéo."""
        from wama.common.templatetags.wama_actions import queue_dnd_attrs

        audio = str(queue_dnd_attrs('enhancer', 'audio'))
        self.assertIn('/audio/reorder/', audio)
        self.assertIn('/audio/move-to-batch/', audio)

        media = str(queue_dnd_attrs('enhancer', 'image_video'))
        self.assertNotIn('/audio/', media)


class MenuContextuelDeCardTest(TestCase):
    """La brique `wama-card-menu.js` — menu au clic droit + débordement « … ».

    Un `.js` ne casse jamais à la compilation, il casse dans le navigateur : la SEULE attestation
    de son comportement est le smoke (fait le 2026-09-08 — proxy à un seul clic, sous-menu des
    lots d'accueil, sélection multiple). Ce que ces tests tiennent, c'est le CÂBLAGE — ce qu'un
    smoke ne rejouera pas tout seul si quelqu'un défait l'inclusion.
    """

    def _base(self):
        return (RACINE / 'wama' / 'templates' / 'base.html').read_text(encoding='utf-8')

    def test_la_brique_est_montee_globalement_et_APRES_le_glisser_deposer(self):
        """L'ordre n'est pas cosmétique : le menu LIT la sélection du drag&drop.

        `WamaQueueDnd` doit exister quand `wama-card-menu.js` s'exécute, sinon le clic droit sur
        une card sélectionnée n'agirait que sur elle — la sélection multiple serait perdue en
        silence, sans qu'aucune erreur ne paraisse.
        """
        base = self._base()
        i_dnd = base.find('wama-queue-dnd.js')
        i_menu = base.find('wama-card-menu.js')
        self.assertNotEqual(-1, i_menu, "`wama-card-menu.js` n'est plus chargé par base.html")
        self.assertNotEqual(-1, i_dnd, "`wama-queue-dnd.js` n'est plus chargé par base.html")
        self.assertLess(i_dnd, i_menu,
                        "le menu est chargé AVANT la brique de sélection : la sélection "
                        "multiple serait perdue")
        self.assertIn('wama-card-menu.css', base, "la feuille du menu n'est plus chargée")

    def test_le_seuil_nominal_est_de_six_boutons(self):
        """Décision de Fabien (2026-09-08) : « le nombre nominal est de 6 (avec le bouton
        édition), au-delà on utilise les "..." ». Un seuil qui dérive change l'apparence de
        toutes les cards du parc sans que personne ne l'ait demandé."""
        js = (RACINE / 'wama' / 'common' / 'static' / 'common' / 'js'
              / 'wama-card-menu.js').read_text(encoding='utf-8')
        self.assertIn('var NOMINAL = 6;', js)

    def test_la_brique_ne_se_relit_pas_elle_meme(self):
        """Le bouton « … » vit dans la rangée qu'il relit — il DOIT s'en exclure.

        Défaut mesuré à la 1ʳᵉ sonde : le clic droit offrait une entrée « Plus d'actions » qui
        n'aurait fait qu'ouvrir un menu depuis un menu.
        """
        js = (RACINE / 'wama' / 'common' / 'static' / 'common' / 'js'
              / 'wama-card-menu.js').read_text(encoding='utf-8')
        self.assertIn("classList.contains('wama-cm-plus')", js)

    def _code_de_la_brique(self):
        """Le JS de la brique SANS ses commentaires : un commentaire ne câble rien."""
        js = (RACINE / 'wama' / 'common' / 'static' / 'common' / 'js'
              / 'wama-card-menu.js').read_text(encoding='utf-8')
        js = re.sub(r'/\*.*?\*/', '', js, flags=re.S)
        return re.sub(r'(^|[^:\'"\\])//[^\n]*', r'\1', js)

    def test_un_defilement_programmatique_ne_referme_pas_le_menu(self):
        """Mesuré le 2026-09-14 (pile d'appels du retrait) : un clic droit dans l'arbre de fichiers
        met le FOCUS sur l'ancre, son conteneur défile de lui-même, et l'écouteur `scroll`
        refermait le menu 7 ms après son ouverture — « aucun menu » pour l'utilisateur. Seul un
        geste de l'UTILISATEUR hors du menu le referme (bouton enfoncé, molette, glissé tactile)."""
        code = self._code_de_la_brique()
        self.assertNotRegex(code, r"addEventListener\(\s*'scroll'",
                            "la brique se referme encore sur n'importe quel défilement")
        for geste in ('mousedown', 'wheel', 'touchmove'):
            with self.subTest(geste=geste):
                self.assertIn(f"'{geste}'", code)

    def test_un_sous_menu_s_ouvre_en_cascade_sans_fermer_son_parent(self):
        """Retour de Fabien (2026-09-14) : le sous-menu s'ouvrait au CLIC et REMPLAÇAIT son parent
        (`ouvrir()` commence par tout fermer). Il s'ouvre désormais à côté, au survol et au clic,
        par `ouvrirSous` — qui ne referme que les niveaux au-delà du sien."""
        code = self._code_de_la_brique()
        self.assertIn("addEventListener('mouseenter'", code, "plus d'ouverture au survol")
        corps_ouvrir_sous = code[code.index('function ouvrirSous('):code.index('function remplir(')]
        self.assertNotIn('fermer()', corps_ouvrir_sous,
                         "ouvrir un sous-menu referme tout — le parent disparaît de nouveau")
        self.assertIn('fermerDepuis(niveau)', corps_ouvrir_sous)

    def test_staticfiles_sert_la_meme_brique(self):
        """`staticfiles/` est le dossier SERVI : un correctif non resynchronisé est invisible."""
        for rel in ('common/js/wama-card-menu.js', 'common/css/wama-card-menu.css'):
            source = RACINE / 'wama' / 'common' / 'static' / rel
            servi = RACINE / 'staticfiles' / rel
            with self.subTest(fichier=rel):
                self.assertTrue(servi.exists(), f"{rel} absent de staticfiles/")
                self.assertEqual(source.read_text(encoding='utf-8'),
                                 servi.read_text(encoding='utf-8'),
                                 f"{rel} : staticfiles/ diverge de la source")


class NavigationAuClavierTest(TestCase):
    """Les menus WAMA se parcourent au CLAVIER (demande de Fabien, 2026-09-14) : le menu
    contextuel commun ET le sous-menu « Bac à sable ». Le COMPORTEMENT s'atteste au navigateur ;
    ceci tient le CÂBLAGE, qu'une réécriture pourrait retirer sans qu'aucune erreur ne paraisse."""

    def test_le_menu_contextuel_se_parcourt_aux_fleches(self):
        js = (RACINE / 'wama' / 'common' / 'static' / 'common' / 'js'
              / 'wama-card-menu.js').read_text(encoding='utf-8')
        # ⚠ Écouté sur le document en bulle, chaque ↓ changeait la card sélectionnée par l'inspecteur
        # derrière le menu, et Entrée était ANNULÉE par lui (audit 14/09) — d'où une capture sur
        # `window`. Depuis le 2026-10-29, le menu est une COUCHE du clavier commun : ouvert et le
        # focus dedans, il SEUL reçoit les frappes (`KeyDispatcherTest` pour la règle).
        self.assertIn("scope: 'layer', open: menuAuClavier,", js)
        self.assertNotIn("addEventListener('keydown', clavier", js)
        # Les touches elles-mêmes sont DÉCLARÉES au registre depuis le 2026-12-08 (brique
        # `card_menu`) : leur table est tenue égale à la déclaration par la garde générique
        # (`tests_surfaces.EveryKeyTableFollowsTheRegistryTest`), plus recopiée ici.
        self.assertIn("WamaKeys.action(ev, 'card_menu', CARD_MENU_KEYS)", js)
        self.assertIn('el.tabIndex = -1', js, "le menu n'est plus focalisable à l'ouverture")

    def test_le_sous_menu_bac_a_sable_se_parcourt_aux_fleches(self):
        header = (RACINE / 'wama' / 'templates' / 'includes' / 'header.html').read_text(encoding='utf-8')
        for fragment in ("'ArrowRight'", "case 'ArrowDown'", "case 'ArrowLeft'", 'ev.detail === 0'):
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, header)
        # Mesuré le 2026-09-14 : écouté sur le sous-menu, ↓ était intercepté par Bootstrap (qui
        # capture sur le document) et le focus sortait vers « Applications ». Depuis le 2026-12-30 le
        # sous-menu s'inscrit EN AVANCE au clavier commun : l'écoute en capture sur `window`, qui
        # passe avant lui, et la limite au focus dedans y vivent une fois, tenues par
        # `KeyDispatcherTest.test_a_menu_of_the_header_is_heard_ahead_and_only_with_the_focus_inside_it`.
        self.assertIn('window.WamaKeys.ahead(sous, function (ev) {', header)
        self.assertNotIn("sous.addEventListener('keydown'", header)


class MenuApplicationsEnCascadeTest(TestCase):
    """Le groupe « Bac à sable » du menu « Applications » est un SOUS-MENU EN CASCADE.

    Retour de Fabien (2026-09-14) : l'accordéon `.collapse` refermait le menu au clic — il fallait
    rouvrir « Applications » pour voir le groupe déplié. Même famille de défaut que le sous-menu
    du menu contextuel, même réponse : un sous-menu À CÔTÉ, au survol ou au clic.
    """

    def _header(self):
        return (RACINE / 'wama' / 'templates' / 'includes' / 'header.html').read_text(encoding='utf-8')

    def test_le_sous_menu_n_est_plus_un_accordeon(self):
        header = self._header()
        self.assertNotIn('data-bs-toggle="collapse"', header,
                         "un accordéon est revenu dans l'en-tête : il referme le menu au clic")
        self.assertIn('data-wama-nav-sous', header)
        self.assertIn('wama-nav-sous-menu', header)

    def test_le_clic_sur_le_declencheur_ne_remonte_pas_au_document(self):
        """Bootstrap referme ses menus sur un clic qui atteint le document : c'est exactement ce
        qui refermait « Applications » quand on cliquait « Bac à sable »."""
        # Cherché DANS le gestionnaire de clic : la chaîne existe aussi dans les écouteurs clavier,
        # donc un `assertIn` sur tout l'en-tête restait vert sans elle (garde vacuée, audit 14/09).
        self.assertRegex(self._header(), r"(?s)declencheur\.addEventListener\('click', function \(ev\) \{"
                                         r"[^}]*?ev\.stopPropagation\(\)")

    def test_le_sous_menu_echappe_au_rognage_du_menu_qui_defile(self):
        """Le menu « Applications » défile (`overflow-y: auto`) : un sous-menu laissé DEDANS y
        serait rogné. Il est posé sous `<body>` et positionné en `fixed`."""
        self.assertIn('document.body.appendChild(sous)', self._header())
        base = (RACINE / 'wama' / 'templates' / 'base.html').read_text(encoding='utf-8')
        self.assertRegex(base, r'\.dropdown-menu\.wama-nav-sous-menu\s*\{[^}]*position:\s*fixed')


def _urls_de_manipulation_par_file():
    """Rend (etiquette, gabarit_url) pour CHAQUE file du parc et chaque route à pk.

    Enrôlé sur `get_domains()` — le tag lui-même dérive du domaine, donc l'énumération suit
    la même déclaration que la production. Un domaine ajouté entre au contrôle tout seul.
    """
    import re
    from wama.common.templatetags.wama_actions import queue_dnd_attrs
    from wama.common.utils.app_modes import APP_MODES, get_domains

    for app in sorted(APP_MODES):
        domaines = [d.get('id') for d in get_domains(app)] or [None]
        for dom in domaines:
            rendu = str(queue_dnd_attrs(app, dom) if dom else queue_dnd_attrs(app))
            for cle in ('data-dnd-remove-url', 'data-dnd-move-url'):
                m = re.search(cle + r'="([^"]+)"', rendu)
                if m:
                    yield f"{app}/{dom or '-'} {cle}", m.group(1)


class SubstitutionDuPkTest(TestCase):
    """Le gabarit d'URL à pk doit être SUBSTITUABLE par la règle que le JS applique.

    ⚠ DÉFAUT VÉCU (2026-09-08, signalé par Fabien : « pour un batch de 2 éléments, si j'essaie
    de sortir 1 élément […] rien ne change »). `wama-queue-dnd.js:withPk` et le jumeau inline de
    `wama-inspector.js:_multiSortir` remplaçaient le pk par l'expression `\\/0\\/?$` — donc
    UNIQUEMENT en fin d'URL. Onze files du parc ont le pk final
    (`/transcriber/remove-from-batch/0/`) et passaient ; l'imager déclare
    `/imager/queue/0/remove-from-batch/` — pk au MILIEU — et l'URL repartait INCHANGÉE : 404 sur
    pk=0, puis rechargement muet.

    Ce test ne relit pas l'expression : il APPLIQUE la substitution aux gabarits réellement
    émis et vérifie que Django résout le pk attendu. Une 13ᵉ file de forme encore différente
    échouera ici sans que personne ait à y penser.
    """

    PK = 42

    def test_chaque_gabarit_d_url_a_pk_se_substitue_et_resout(self):
        from django.urls import Resolver404, resolve

        # LA règle commune (`WamaApp.getUrl`) : le SEGMENT `/0/`, où qu'il soit.
        def substituer(gabarit):
            return gabarit.replace('/0/', f'/{self.PK}/')

        defauts = []
        vus = 0
        for etiquette, gabarit in _urls_de_manipulation_par_file():
            vus += 1
            url = substituer(gabarit)
            if '/0/' in url:
                defauts.append(f"{etiquette} : {gabarit} — le pk n'a pas été substitué")
                continue
            try:
                match = resolve(url)
            except Resolver404:
                defauts.append(f"{etiquette} : {url} ne résout pas")
                continue
            if match.kwargs.get('pk') != self.PK:
                defauts.append(f"{etiquette} : {url} résout sur pk={match.kwargs.get('pk')!r}")
        self.assertEqual([], defauts, "\n".join(defauts))
        # Sans ce garde, un `_urls_de_manipulation_par_file()` qui ne rend RIEN (déclaration
        # renommée) rendrait le test vert sur du vide — le défaut mesuré deux fois en août.
        self.assertGreaterEqual(vus, 20, f"seulement {vus} gabarit(s) d'URL relevé(s)")

    def test_aucune_brique_commune_ne_reecrit_la_substitution_de_pk(self):
        """La substitution vit dans `WamaApp.getUrl` et NULLE PART ailleurs.

        Le motif ancré en fin d'URL (`/0/?$`) est interdit : c'est lui qui a produit le défaut,
        et il vivait en DEUX exemplaires. *Une garde se pose avec ses jumeaux.*
        """
        interdits = []
        js = RACINE / 'wama' / 'common' / 'static' / 'common' / 'js'
        for fichier in sorted(js.glob('*.js')):
            for n, ligne in enumerate(fichier.read_text(encoding='utf-8').splitlines(), 1):
                nu = ligne.strip()
                if nu.startswith('//') or nu.startswith('*'):
                    continue                      # commentaire : il DOCUMENTE le défaut
                if r'\/0\/?$' in ligne or '/0/?$' in ligne:
                    interdits.append(f"{fichier.name}:{n} — {nu[:90]}")
        self.assertEqual([], interdits, "\n".join(interdits))

        # …et les deux briques qui substituent un pk DÉLÉGUENT à la brique commune. Interdire
        # le mauvais motif ne suffit pas : rien n'empêcherait d'en écrire un troisième, juste
        # celui-là. C'est la délégation qui est l'invariant.
        for nom in ('wama-queue-dnd.js', 'wama-inspector.js'):
            texte = (js / nom).read_text(encoding='utf-8')
            self.assertIn('WamaApp.getUrl', texte,
                          f"{nom} substitue un pk sans passer par WamaApp.getUrl")


# ── La brique de menu EXÉCUTÉE sous V8 (2026-09-18) ──────────────────────────────────────
#
# Un `.js` ne casse pas à la compilation, il casse dans le navigateur — mais le venv porte
# `py_mini_racer` (V8), et cette brique ne touche au DOM qu'à travers `document`/`window` :
# un faux DOM minimal suffit à la CHARGER et à appeler ses constructeurs d'entrées. C'est
# l'attestation que la lecture du fichier ne donne pas : les entrées existent, dans cet ordre,
# avec ces libellés, et le partage appelle bien la modale commune avec les coordonnées.

_DOM_FACTICE = """
var window = globalThis;
window.addEventListener = function () {}; window.innerWidth = 1200; window.innerHeight = 800;
var document = {
  readyState: 'complete', cookie: '', activeElement: null,
  body: { appendChild: function () {} },
  addEventListener: function () {}, querySelectorAll: function () { return []; },
  querySelector: function () { return null; }, contains: function () { return false; },
};
var __fetch = [];
var __reponse = { ok: true, surface: 'converter', pk: 7 };
var fetch = function (url) {
  __fetch.push(String(url));
  return Promise.resolve({ ok: true, json: function () { return Promise.resolve(__reponse); } });
};
var __ouverts = [];
var WamaShare = {
  ouvrir: function (surface, pk, nom, nature) { __ouverts.push([surface, pk, nom, nature]); },
  coordonnees: function (card) { return (card && card.__co) || null; },
  coordonneesDuLot: function () { return null; },
};
var WamaSendTo = { coordonnees: function (card) { return WamaShare.coordonnees(card); },
                   entrees: function () { return Promise.resolve([]); } };
var __file = { dataset: {}, querySelectorAll: function () { return []; } };
var carteFactice = function (co) { return {
  __co: co, dataset: { id: String(co.pk) }, textContent: ' ma card ',
  classList: { contains: function () { return false; } },
  closest: function (sel) { return sel === '[data-wama-dnd]' ? __file : null; },
  querySelector: function () { return null; },
}; };
"""


def brique_menu_sous_v8(prelude=''):
    """Un contexte V8 où `wama-card-menu.js` (la SOURCE) est chargée sur le faux DOM.
    Rend `None` si `py_mini_racer` n'est pas installé dans ce venv."""
    try:
        from py_mini_racer import MiniRacer
    except ImportError:
        return None
    ctx = MiniRacer()
    ctx.eval(_DOM_FACTICE + prelude)
    ctx.eval((RACINE / 'wama' / 'common' / 'static' / 'common' / 'js'
              / 'wama-card-menu.js').read_text(encoding='utf-8'))
    return ctx


def json_v8(ctx, expression):
    """Une valeur JS lue en Python par `JSON.stringify` (les tableaux V8 ne se lisent pas tels quels)."""
    import json
    return json.loads(ctx.eval('JSON.stringify(' + expression + ')'))


LIBELLES = "map(function (e) { return e.libelle; })"


class MenuDeCardSousV8Test(TestCase):
    """Les gestes d'ÉLÉMENT du menu « … » sont UNE liste, servie à la card ET à l'arbre."""

    def setUp(self):
        self.ctx = brique_menu_sous_v8()
        if self.ctx is None:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')

    def test_le_menu_d_une_card_garde_ses_quatre_gestes_dans_l_ordre(self):
        """Contre-épreuve de l'extraction du 18/09 : rien n'a bougé pour la card — « Filiation » s'y est
        ajoutée le 2026-12-26 (`ROUTE §10.7.17`, marche ③), sur la card seule."""
        vus = json_v8(self.ctx, "(function () { var c = carteFactice({surface: 'converter', pk: '7'});"
                                "return WamaCardMenu.entreesCompletes(c, [c])." + LIBELLES + "; })()")
        self.assertEqual(vus, ['Partager…', 'Envoyer vers…', 'Ajouter à la médiathèque…',
                               'Ajouter au RAG', 'Filiation'])

    def test_les_gestes_d_element_sont_les_MEMES_pour_des_coordonnees_nues(self):
        """Ce que l'arbre consomme : par coordonnées, sans card — même liste moins « Envoyer
        vers… », que l'arbre possède déjà par chemin."""
        vus = json_v8(self.ctx, "WamaCardMenu.entreesPourElement({surface: 'converter', pk: '7'}, 'x.png')."
                                + LIBELLES)
        self.assertEqual(vus, ['Partager…', 'Ajouter à la médiathèque…', 'Ajouter au RAG'])

    def test_partager_ouvre_la_modale_commune_avec_les_coordonnees(self):
        self.ctx.eval("WamaCardMenu.entreesPourElement({surface: 'converter', pk: '7'}, 'x.png')[0].agir()")
        self.ctx.eval("(function () { var c = carteFactice({surface: 'imager', pk: '3'});"
                      "WamaCardMenu.entreesCompletes(c, [c])[0].agir(); })()")
        self.assertEqual(json_v8(self.ctx, '__ouverts'),
                         [['converter', '7', 'x.png', 'element'], ['imager', '3', 'ma card', 'element']])

    def test_sans_la_brique_de_partage_l_entree_disparait_sans_casser(self):
        self.ctx.eval('WamaShare = undefined')   # `delete` ne retire pas un `var` : non configurable
        self.assertEqual(json_v8(self.ctx, "WamaCardMenu.entreesPourElement({surface: 'converter', pk: '7'}, 'x')."
                                           + LIBELLES),
                         ['Ajouter à la médiathèque…', 'Ajouter au RAG'])

    def test_par_chemin_le_serveur_est_interroge_puis_les_entrees_sont_celles_de_l_element(self):
        """`entreesPourChemin` : UN appel au résolveur (URL encodée), puis la même liste. V8 vide
        ses microtâches en fin d'`eval` : la promesse est résolue quand on relit `__vus`."""
        self.ctx.eval("var __vus = null; WamaCardMenu.entreesPourChemin('users/1/converter/output/x y.png', 'x y.png')"
                      ".then(function (l) { __vus = l." + LIBELLES + "; })")
        self.assertEqual(json_v8(self.ctx, '__vus'),
                         ['Partager…', 'Ajouter à la médiathèque…', 'Ajouter au RAG'])
        self.assertEqual(json_v8(self.ctx, '__fetch'),
                         ['/common/api/element-pour-chemin/?path=users%2F1%2Fconverter%2Foutput%2Fx%20y.png'])

    def test_a_file_that_is_the_output_of_nothing_offers_adding_the_file_to_the_rag(self):
        """2026-10-14 (Fabien : « ajouter des fichiers au RAG depuis le filemanager ») : un fichier
        qui n'est la sortie d'aucun élément n'a plus une liste VIDE — il a le geste du FICHIER.
        Jusque-là, seule une sortie d'élément pouvait entrer au RAG depuis l'arbre."""
        self.ctx.eval("__reponse = { ok: true, surface: null, pk: null };"
                      "var __vus = null; WamaCardMenu.entreesPourChemin('users/1/reader/input/x.pdf', 'x.pdf')"
                      ".then(function (l) { __vus = l." + LIBELLES + "; })")
        self.assertEqual(json_v8(self.ctx, '__vus'), ['Ajouter au RAG'])
        self.assertEqual(len(json_v8(self.ctx, '__fetch')), 1, 'une entrée d\'app peut être une sortie')

    def test_a_temporary_or_connected_file_offers_the_rag_without_asking_the_server(self):
        """Un dépôt temporaire ou un dossier connecté n'est la sortie de rien : la brique ne
        l'interroge pas (la règle vivait dans l'arbre, elle vit dans la brique depuis le 14/10)."""
        for path in ('users/1/temp/notes.md', 'users/1/temp', 'mounts/4/rapport.docx'):
            self.ctx.eval("__fetch = []; var __vus = null; WamaCardMenu.entreesPourChemin('"
                          + path + "', 'n').then(function (l) { __vus = l." + LIBELLES + "; })")
            self.assertEqual(json_v8(self.ctx, '__vus'), ['Ajouter au RAG'], path)
            self.assertEqual(json_v8(self.ctx, '__fetch'), [], path)

    def test_a_refusing_server_still_offers_the_file_gesture_without_throwing(self):
        self.ctx.eval("fetch = function () { return Promise.resolve({ ok: false, json: function () { throw new Error('x'); } }); };"
                      "var __vus = null; WamaCardMenu.entreesPourChemin('users/2/converter/output/x.png', 'x.png')"
                      ".then(function (l) { __vus = l." + LIBELLES + "; })")
        self.assertEqual(json_v8(self.ctx, '__vus'), ['Ajouter au RAG'])

    def test_a_selection_of_files_gets_one_rag_entry_and_one_file_its_element_gestures(self):
        """`entreesPourChemins` — ce que l'arbre appelle pour sa SÉLECTION : un fichier seul a les
        gestes de son élément (inchangé), N fichiers « Ajouter N fichiers au RAG », sans requête."""
        self.ctx.eval("var __un = null; WamaCardMenu.entreesPourChemins(['users/1/converter/output/x.png'], 'x')"
                      ".then(function (l) { __un = l." + LIBELLES + "; })")
        self.assertEqual(json_v8(self.ctx, '__un'),
                         ['Partager…', 'Ajouter à la médiathèque…', 'Ajouter au RAG'])
        self.ctx.eval("__fetch = []; var __n = null;"
                      "WamaCardMenu.entreesPourChemins(['users/1/temp/a.md', 'mounts/2/b.pdf', ''], 'x')"
                      ".then(function (l) { __n = l." + LIBELLES + "; })")
        self.assertEqual(json_v8(self.ctx, '__n'), ['Ajouter 2 fichiers au RAG'])
        self.assertEqual(json_v8(self.ctx, '__fetch'), [])

    def test_la_copie_SERVIE_de_la_brique_est_la_source(self):
        src = RACINE / 'wama' / 'common' / 'static' / 'common' / 'js' / 'wama-card-menu.js'
        self.assertEqual(src.read_bytes(), (RACINE / 'staticfiles' / 'common' / 'js'
                                            / 'wama-card-menu.js').read_bytes())

    def test_une_entree_differee_a_la_racine_est_lancee_au_rendu(self):
        """Le contrat de `{chargement: true, charger}` au niveau du menu : `remplir` lance
        `charger` — tenu sur le CODE (le rendu lui-même exige un vrai DOM : scénario nocturne
        `common.tree_item_menu`)."""
        js = (RACINE / 'wama' / 'common' / 'static' / 'common' / 'js'
              / 'wama-card-menu.js').read_text(encoding='utf-8')
        self.assertIn('function chargerDifferee(', js)
        self.assertIn("e.chargement && typeof e.charger === 'function'", js)
        self.assertIn('entreesPourChemin: entreesPourChemin', js)


class RegistryCardMenuUnderV8Test(SimpleTestCase):
    """Une tuile de REGISTRE reçoit le menu de la card de file (2026-12-08, `CARD_DESIGN §4bis`) :
    ses seules actions de rangée (`.btn-group-actions`), montées par la déclaration que la page
    porte déjà pour le volet (`data-wama-inspecte`). Exécuté sous V8 ; l'ouverture du menu
    elle-même exige un vrai DOM (vue au navigateur)."""

    PRELUDE = """
    var button = function (title, classes, aria, text) { return {
      className: classes || 'btn btn-sm btn-outline-secondary', disabled: false,
      textContent: text === undefined ? title : text,
      querySelector: function () { return null; },
      getAttribute: function (k) { return k === 'title' ? title : (k === 'aria-label' ? (aria || null) : null); },
      classList: { contains: function () { return false; } },
    }; };
    var tile = function (buttons) {
      var row = buttons ? { querySelectorAll: function () { return buttons; },
                            querySelector: function () { return null; } } : null;
      return { dataset: { id: 'k' }, textContent: 'tile',
               classList: { contains: function () { return false; } },
               closest: function () { return null; },          // hors de toute file
               querySelector: function (sel) { return sel === '.btn-group-actions' ? row : null; } };
    };
    var __listeners = {};
    var container = function (inQueue) { return {
      dataset: { wamaInspecte: '.wama-cat-card' },
      closest: function (sel) { return (inQueue && sel === '[data-wama-dnd]') ? this : null; },
      contains: function () { return true; },
      querySelectorAll: function () { return []; },
      addEventListener: function (type, f) { __listeners[type] = f; },
    }; };
    var rightClick = function (target) {
      var ev = { prevented: false, clientX: 1, clientY: 1, target: target,
                 preventDefault: function () { this.prevented = true; } };
      __listeners.contextmenu(ev);
      return ev.prevented;
    };
    """

    def setUp(self):
        self.ctx = brique_menu_sous_v8(self.PRELUDE)
        if self.ctx is None:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')

    def test_a_registry_tile_offers_its_own_row_actions_and_nothing_from_a_queue(self):
        seen = json_v8(self.ctx, "WamaCardMenu.registryEntries(tile([button('Partager…'), "
                                 "button('Copier'), button('Supprimer', 'btn btn-outline-danger')]))"
                                 ".map(function (e) { return [e.libelle, e.danger]; })")
        self.assertEqual(seen, [['Partager…', False], ['Copier', False], ['Supprimer', True]])
        # Contre-épreuve : la même tuile, vue par le menu complet d'une card, n'y gagne rien —
        # les actions transverses (envoyer vers, médiathèque, RAG) sont celles d'une FILE.
        self.assertEqual(json_v8(self.ctx, "WamaCardMenu.entreesCompletes(tile([button('Copier')]), [])"
                                           ".map(function (e) { return e.libelle; })"), ['Copier'])

    def test_a_button_is_named_by_what_it_shows_not_by_its_tooltip(self):
        """Le menu dit le NOM du bouton : son `aria-label` (« Actualiser » d'un registre, dont
        l'infobulle est la description du registre), sinon le texte qu'il montre (« Adopter »,
        « Partager… » — leurs infobulles sont des phrases, revérification du 2026-12-08), sinon son
        infobulle : une card de file ne montre qu'une icône."""
        seen = json_v8(self.ctx, "WamaCardMenu.registryEntries(tile(["
                                 "button('Les modèles du catalogue, lus au disque…', null, 'Actualiser'), "
                                 "button('Votre page prend cet agencement', null, null, ' Adopter '), "
                                 "button('Portée (unité, projet, public) ou personne nommée', null, null, 'Partager…'), "
                                 "button('Télécharger', null, null, '')]))"
                                 ".map(function (e) { return e.libelle; })")
        self.assertEqual(seen, ['Actualiser', 'Adopter', 'Partager…', 'Télécharger'])

    def test_a_tile_without_actions_keeps_the_browser_menu(self):
        self.ctx.eval("WamaCardMenu.mountRegistry(container(false))")
        self.assertFalse(self.ctx.eval(
            "rightClick({ closest: function (sel) { return sel === '.wama-cat-card' ? tile(null) : null; } })"))
        # …et un clic droit dans un champ de saisie reste celui du navigateur (copier, coller).
        self.assertFalse(self.ctx.eval(
            "rightClick({ closest: function (sel) { return sel.indexOf('textarea') >= 0 ? {} : null; } })"))

    def test_a_queue_that_is_also_inspected_keeps_its_queue_mount(self):
        self.ctx.eval("WamaCardMenu.mountRegistry(container(true))")
        self.assertEqual(json_v8(self.ctx, "Object.keys(__listeners)"), [])


class RegistryRowContractTest(SimpleTestCase):
    """Une page qui déclare des tuiles de registre (`data-wama-inspecte=".wama-cat-card"`) pose leur
    rangée de gestes par la classe commune (`.wama-cat-actions.btn-group-actions`), jamais par une
    copie locale : le menu et le volet ne lisent que la classe commune. « Mes partages » était resté
    hors du portage du 2026-12-08 (`.share-gestes`), vu à la revérification."""

    LOCAL_ROW = re.compile(r'\.[a-z]+-gestes\s*\{')

    def test_no_registry_page_keeps_a_local_row_rule(self):
        root = Path(__file__).resolve().parents[3]
        # 2026-12-30 : the attribute is written by the common grid, a page asks for it (`inspecte=True`).
        tiles = re.compile(r'data-wama-inspecte="\.wama-cat-card"|_catalog_grid\.html\'[^%]*\binspecte=True'
                           r"|\{% extends 'common/(?:catalog_page|registry_entries)\.html'")
        pages = [path for base in ('wama', 'wama_lab', 'wama_data')
                 for path in (root / base).rglob('*.html')
                 if tiles.search(path.read_text(encoding='utf-8', errors='replace'))]
        self.assertGreater(len(pages), 10, 'the registry pages are found')
        local = [f'{path.relative_to(root).as_posix()} : {m.group(0)}' for path in pages
                 for m in self.LOCAL_ROW.finditer(path.read_text(encoding='utf-8', errors='replace'))]
        self.assertEqual([], local)
        self.assertTrue(self.LOCAL_ROW.search('  .share-gestes { display: flex; }'), 'counter-proof')


class RagGestureUnderV8Test(TestCase):
    """« Ajouter au RAG ▸ » — un sous-menu des NIVEAUX (2026-12-08, Fabien : « On ne peut choisir
    aucune option comme le niveau auquel on veut l'ajouter ») : les niveaux LUS à l'adresse du niveau
    (`/common/api/rag/niveau/`, GET, le document désigné comme à l'ajout), celui du document COCHÉ,
    puis un POST au MÊME endpoint d'ajout pour un élément (`app`/`pk`) et pour un ou plusieurs
    FICHIERS (`path`, un POST par fichier, en série), le niveau choisi joint. Le bouton « Niveau »
    d'un document de « Mon RAG » lit la même liste et poste à l'adresse du niveau. Sous V8."""

    PRELUDE = """
    var __posts = [], __toasts = [], __gets = [], __events = [];
    var FormData = function () { this.d = {}; };
    FormData.prototype.append = function (k, v) { this.d[k] = String(v); };
    var CustomEvent = function (name, init) { this.type = name; this.detail = init && init.detail; };
    var __rag = function (champs) {
      return champs.path && champs.path.indexOf('.png') > 0
        ? { ok: false, status: 400, body: { erreur: 'pas un document texte', fragments: 0 } }
        : { ok: true, status: 200, body: { fragments: 2, niveau: 'unit', etat: 'indexé' } };
    };
    var LEVELS = { levels: [{ value: 'private', label: 'Privé' }, { value: 'unit:4', label: 'Unité — LESCOT' }],
                   current: 'private' };
    fetch = function (url, init) {
      if (init && init.method === 'POST') {
        __posts.push({ url: String(url), champs: init.body.d });
        var r = __rag(init.body.d);
        return Promise.resolve({ ok: r.ok, status: r.status, json: function () { return Promise.resolve(r.body); } });
      }
      if (String(url).indexOf('/common/api/rag/niveau/') === 0) {
        __gets.push(String(url));
        return Promise.resolve({ ok: true, json: function () { return Promise.resolve(LEVELS); } });
      }
      return Promise.resolve({ ok: true, json: function () { return Promise.resolve({ ok: true, surface: null, pk: null }); } });
    };
    var WamaApp = { toast: function (m, t) { __toasts.push([t, m]); } };
    var __levels = null;
    function __open(entry) {
      return entry.charger().then(function (l) { __levels = l; return l; });
    }
    """

    def setUp(self):
        self.ctx = brique_menu_sous_v8(self.PRELUDE)
        if self.ctx is None:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')
        self.ctx.eval("document.dispatchEvent = function (e) { __events.push([e.type, e.detail]); };")

    def _levels(self):
        return json_v8(self.ctx, "__levels.map(function (e) { return [e.libelle, e.icone]; })")

    def test_the_element_gesture_reads_the_levels_and_posts_app_pk_and_the_chosen_level(self):
        self.ctx.eval("__open(WamaCardMenu.entreesPourElement({surface: 'reader', pk: '9'}, 'n')[2])")
        self.assertEqual(json_v8(self.ctx, '__gets'), ['/common/api/rag/niveau/?app=reader&pk=9'])
        # Le niveau ACTUEL du document est coché ; aucun POST avant le choix.
        self.assertEqual(self._levels(), [['Privé', 'fas fa-check wama-cm-coche'],
                                          ['Unité — LESCOT', 'fas fa-layer-group']])
        self.assertEqual(json_v8(self.ctx, '__posts'), [])
        self.ctx.eval('__levels[1].agir()')
        self.assertEqual(json_v8(self.ctx, '__posts'),
                         [{'url': '/common/api/rag/ajouter/',
                           'champs': {'app': 'reader', 'pk': '9', 'niveau': 'unit:4'}}])

    def test_the_file_gesture_posts_the_path_and_the_level_to_the_same_endpoint(self):
        self.ctx.eval("WamaCardMenu.entreesPourChemin('users/1/temp/notes.md', 'n')"
                      ".then(function (l) { return __open(l[0]); })"
                      ".then(function (l) { l[0].agir(); })")
        self.assertEqual(json_v8(self.ctx, '__gets'),
                         ['/common/api/rag/niveau/?path=users%2F1%2Ftemp%2Fnotes.md'])
        self.assertEqual(json_v8(self.ctx, '__posts'),
                         [{'url': '/common/api/rag/ajouter/',
                           'champs': {'path': 'users/1/temp/notes.md', 'niveau': 'private'}}])
        self.assertEqual(json_v8(self.ctx, '__toasts')[0][0], 'ok')

    def test_several_files_are_posted_one_by_one_at_the_level_and_refusals_are_named(self):
        self.ctx.eval("WamaCardMenu.entreesPourChemins(['users/1/temp/a.md', 'users/1/temp/b.png',"
                      " 'users/1/temp/c.txt'], 'n').then(function (l) { return __open(l[0]); })"
                      ".then(function (l) { l[1].agir(); })")
        # Plusieurs fichiers n'ont pas UN niveau courant : la liste est lue sans désignation.
        self.assertEqual(json_v8(self.ctx, '__gets'), ['/common/api/rag/niveau/'])
        self.assertEqual([(p['champs']['path'], p['champs']['niveau']) for p in json_v8(self.ctx, '__posts')],
                         [('users/1/temp/a.md', 'unit:4'), ('users/1/temp/b.png', 'unit:4'),
                          ('users/1/temp/c.txt', 'unit:4')])
        toasts = json_v8(self.ctx, '__toasts')
        self.assertEqual(toasts[0], ['ok', '2 fichiers au RAG · 4 fragments · en attente de vectorisation'])
        self.assertEqual(toasts[1], ['error', 'RAG — non ajouté : b.png : pas un document texte'])

    def test_the_level_button_of_a_document_reads_the_same_list_and_posts_to_the_level_address(self):
        """La ligne de « Mon RAG » : son bouton `[data-wama-rag-level]`, relu par le menu des
        registres au clic droit, devient le MÊME sous-menu (pas un clic relayé) ; un choix poste à
        l'adresse du niveau, et la page l'apprend (`wama:rag-level`) pour se relire."""
        self.ctx.eval("""var __button = { classList: { contains: function () { return false; } },
                          hasAttribute: function (n) { return n === 'data-wama-rag-level'; },
                          getAttribute: function (n) { return n === 'data-wama-rag-level' ? 'file:1:abc' : null; } };
                         var __tile = { querySelector: function (s) {
                           return s === '.btn-group-actions' ? { querySelectorAll: function () { return [__button]; } } : null; } };""")
        entries = json_v8(self.ctx, "WamaCardMenu.registryEntries(__tile).map(function (e) {"
                                    " return [e.libelle, !!e.sous]; })")
        self.assertEqual(entries, [['Niveau', True]])
        self.ctx.eval("__open(WamaCardMenu.registryEntries(__tile)[0]).then(function (l) { l[1].agir(); })")
        self.assertEqual(json_v8(self.ctx, '__gets'), ['/common/api/rag/niveau/?source_id=file%3A1%3Aabc'])
        self.assertEqual(json_v8(self.ctx, '__posts'),
                         [{'url': '/common/api/rag/niveau/', 'champs': {'source_id': 'file:1:abc', 'niveau': 'unit:4'}}])
        self.assertEqual(json_v8(self.ctx, '__events'), [['wama:rag-level', {'source_id': 'file:1:abc'}]])


class SousMenuMediathequeSousV8Test(TestCase):
    """Le sous-menu « Ajouter à la médiathèque… » POSTE ce que le serveur décrit (`choices`) —
    un rôle (early) ou un format (late) — et retire par la même clé. Exécuté sous V8 avec un
    faux `fetch`/`FormData` : c'est le contrat entre la brique et la route commune."""

    PRELUDE = """
    var __posts = [];
    var FormData = function () { this.d = {}; };
    FormData.prototype.append = function (k, v) { this.d[k] = String(v); };
    var __reponseGET = null;
    fetch = function (url, init) {
      if (init && init.method === 'POST') { __posts.push({ url: String(url), champs: init.body.d });
        return Promise.resolve({ ok: true, json: function () { return Promise.resolve({ success: true, name: 'x' }); } }); }
      return Promise.resolve({ ok: true, json: function () { return Promise.resolve(__reponseGET); } });
    };
    window.confirm = function () { return true; };
    """

    def setUp(self):
        self.ctx = brique_menu_sous_v8(self.PRELUDE)
        if self.ctx is None:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')

    def _sous_menu(self, reponse):
        import json
        self.ctx.eval('__reponseGET = ' + json.dumps(reponse) + ';'
                      "var __sous = null; WamaCardMenu.entreesPourElement({surface: 's', pk: '1'}, 'n')"
                      "[1].charger().then(function (l) { __sous = l; });")
        return json_v8(self.ctx, "__sous.map(function (e) { return [e.libelle, e.icone]; })")

    def test_un_format_late_binding_est_poste_comme_document_avec_son_format(self):
        vus = self._sous_menu({'candidates': ['pdf'], 'labels': {'pdf': 'Document · PDF'},
                               'choices': {'pdf': {'asset_type': 'document', 'format': 'pdf'}},
                               'in_library': {}})
        self.assertEqual(vus, [['Document · PDF', 'fas fa-plus']])
        self.ctx.eval('__sous[0].agir()')
        self.assertEqual(json_v8(self.ctx, '__posts[0].champs'),
                         {'asset_type': 'document', 'output_format': 'pdf'})

    def test_une_cle_deja_rangee_porte_la_coche_et_son_clic_retire_par_la_meme_cle(self):
        vus = self._sous_menu({'candidates': ['txt', 'pdf'],
                               'labels': {'txt': 'Document · TXT', 'pdf': 'Document · PDF'},
                               'choices': {'txt': {'asset_type': 'document', 'format': 'txt'},
                                           'pdf': {'asset_type': 'document', 'format': 'pdf'}},
                               'in_library': {'pdf': {'asset_id': 3, 'name': 'r (PDF)'}}})
        self.assertEqual(vus, [['Document · TXT', 'fas fa-plus'], ['Document · PDF', 'fas fa-check wama-cm-coche']])
        self.ctx.eval('__sous[1].agir()')
        self.assertEqual(json_v8(self.ctx, '__posts[0].champs'),
                         {'asset_type': 'document', 'output_format': 'pdf', 'action': 'remove'})

    def test_un_role_early_binding_est_poste_sans_format(self):
        self._sous_menu({'candidates': ['audio_music'], 'labels': {'audio_music': 'Musique'},
                         'choices': {'audio_music': {'asset_type': 'audio_music', 'format': ''}},
                         'in_library': {}})
        self.ctx.eval('__sous[0].agir()')
        self.assertEqual(json_v8(self.ctx, '__posts[0].champs'),
                         {'asset_type': 'audio_music', 'output_format': ''})

    def test_un_serveur_sans_choices_est_lu_comme_des_roles(self):
        """Le contrat d'avant le 18/09 (`candidates` + `labels` seuls) reste compris."""
        self._sous_menu({'candidates': ['image'], 'labels': {'image': 'Image'}, 'in_library': {}})
        self.ctx.eval('__sous[0].agir()')
        self.assertEqual(json_v8(self.ctx, '__posts[0].champs'),
                         {'asset_type': 'image', 'output_format': ''})


# ── La case de sélection et le survol des cards (2026-10-16, demande de Fabien) ──────────────
#
# Le comportement se mesure au navigateur : le geste nocturne `<app>.queue_dnd` coche deux cases
# dans chaque app de file. Ici, la FORME qui le rend possible et qui ne doit pas dériver.

COMMON_STATIC = RACINE / 'wama' / 'common' / 'static' / 'common'


def _common(rel):
    return (COMMON_STATIC / rel).read_text(encoding='utf-8')


class SelectionBoxTest(TestCase):

    def test_the_box_is_a_projection_of_the_one_selection(self):
        # Aucun état à elle : elle se recoche à chaque annonce de sélection et à chaque ré-armement
        # (le rendu serveur remplace des cards entières, cf. `stateOf`).
        js = _common('js/wama-queue-dnd.js')
        self.assertIn('function syncBoxes(queue)', js)
        self.assertIn("boxFor(c).setAttribute('aria-checked', on ? 'true' : 'false');", js)
        self.assertRegex(js, r'function announce\(queue\) \{\s+syncBoxes\(queue\);')
        self.assertRegex(js, r'reproject\(queue\);\s+syncBoxes\(queue\);')

    def test_ticking_the_box_adds_like_a_ctrl_click_and_nothing_else_runs(self):
        js = _common('js/wama-queue-dnd.js')
        self.assertIn('handleSelectionClick(queue, card, { ctrlKey: true, metaKey: false, shiftKey: ev.shiftKey });', js)
        # L'écouteur de sélection unique vit sur la MÊME file : seule l'arrêt IMMÉDIAT le retient.
        self.assertIn('ev.stopImmediatePropagation();', js)

    def test_the_box_shows_by_the_common_reveal_convention(self):
        js, css = _common('js/wama-queue-dnd.js'), _common('css/wama-queue-dnd.css')
        self.assertIn("box.className = BOX + ' wama-reveal';", js)
        self.assertIn("card.classList.add('wama-reveal-host');", js)
        # Toujours visible quand la card est cochée ou qu'une sélection est en cours.
        self.assertIn('.wama-dnd-selected .wama-select-box,\n.wama-dnd-has-selection .wama-select-box { opacity: 1; }', css)
        # Au doigt : au plancher d'une case (WCAG 2.5.8).
        self.assertIn('.wama-select-box { width: var(--wama-touch-min); height: var(--wama-touch-min);',
                      _common('css/wama-touch.css'))

    def test_the_nightly_gesture_ticks_two_boxes(self):
        smoke = (RACINE / 'wama' / 'common' / 'services' / 'ui_smoke.py').read_text(encoding='utf-8')
        self.assertIn('constats.append("deux cases cochées → 2")', smoke)

    def test_the_nightly_inspector_gesture_never_clicks_the_box(self):
        """Ticking the box is ANOTHER gesture (multiple selection) : the inspector selects nothing.
        The instrument that measures the inspector (`check_app_inspector_actions`, its `CIBLE`)
        avoids what the inspector's delegation ignores AND the box (2026-11-18 : shown on hover, the
        box was its first target — « Actions panel EMPTY » on every page, the app being sound)."""
        smoke = (RACINE / 'wama' / 'common' / 'services' / 'ui_smoke.py').read_text(encoding='utf-8')
        ignored = re.search(r"CIBLE = \"\"\"\(portee\) => \{\s+const IGNORE = '([^']+)'", smoke).group(1)
        ignored = {s.strip() for s in ignored.split(',')}
        inspector = re.search(r"if \(e\.target\.closest\('([^']+)'\)\) return;",
                              _common('js/wama-inspector.js')).group(1)
        box = re.search(r"const BOX = '([\w-]+)';", _common('js/wama-queue-dnd.js')).group(1)
        expected = {s.strip() for s in inspector.split(',')} | {f'.{box}'}
        self.assertEqual(set(), expected - ignored)

    def test_the_served_copies_are_the_sources(self):
        for rel in ('js/wama-queue-dnd.js', 'css/wama-queue-dnd.css', 'css/wama-inspector.css',
                    'css/app_modern.css', 'css/wama-touch.css'):
            self.assertEqual(_common(rel), (RACINE / 'staticfiles' / 'common' / rel).read_text(encoding='utf-8'),
                             f'staticfiles/common/{rel} differs from its source — resync')


#: Une RÈGLE de survol qui change l'ASPECT d'une card de file (fond, bordure, ombre, contour) :
#: la classe commune, ou celles que les apps posent sur la même racine (`synthesis-card`,
#: `job-card`, `reader-card`, `journal-card`). Le nom exact (`.wama-card-preview` est un autre
#: élément), une vraie règle (`{` : pas un commentaire), et pas un simple curseur.
CARD_HOVER = re.compile(r'\.(?:wama-card|synthesis-card|job-card|reader-card|journal-card)(?![\w-])'
                        r'[^{,\n]*:hover[^{\n]*\{[^}]*\b(?:background|border|box-shadow|outline)')


class CardHoverIsCommonTest(TestCase):
    """UN survol pour toutes les cards de file — il y en avait trois, dont une ombre invisible."""

    def test_the_common_hover_lives_in_one_place(self):
        css = _common('css/wama-inspector.css')
        self.assertIn('.wama-card:not(.is-batch):not(.wama-dnd-selected):not(.wcv3-family-hl):hover {', css)

    def test_no_app_writes_its_own_card_hover(self):
        allowed = COMMON_STATIC / 'css' / 'wama-inspector.css'     # le commun, et le lot qui a le sien
        offenders = []
        for root in ('wama', 'wama_lab', 'wama_data'):
            for path in (RACINE / root).rglob('*'):
                if path.suffix not in ('.css', '.html') or not path.is_file() or path == allowed:
                    continue
                parts = path.relative_to(RACINE).parts
                if 'vendors' in parts or 'staticfiles' in parts or any(re.search(r'_\d+$', p) for p in parts):
                    continue
                # Le fichier ENTIER, pas ligne à ligne : une règle s'écrit souvent sur plusieurs
                # lignes (`.synthesis-card:hover {` puis la déclaration) — la contre-épreuve du
                # 2026-10-16 a montré la lecture par ligne aveugle à l'ombre qu'elle devait voir.
                text = path.read_text(encoding='utf-8', errors='ignore')
                for m in CARD_HOVER.finditer(text):
                    n = text.count('\n', 0, m.start()) + 1
                    offenders.append(f'{path.relative_to(RACINE)}:{n}: {m.group(0).splitlines()[0][:90]}')
        self.assertEqual(offenders, [], 'the hover of a queue card is the common rule (wama-inspector.css):\n'
                                        + '\n'.join(offenders))

    def test_the_guard_sees_a_local_card_hover(self):
        self.assertTrue(CARD_HOVER.search('.synthesis-card:hover { box-shadow: 0 4px 8px #000; }'))
        # La forme d'avant le 2026-10-16, sur PLUSIEURS lignes (`app_modern.css`).
        self.assertTrue(CARD_HOVER.search('.synthesis-card:hover {\n    box-shadow: 0 4px 8px rgba(0,0,0,0.3);\n}'))
        self.assertTrue(CARD_HOVER.search('    .job-card:hover { border-color: #444c5a; }'))
        self.assertFalse(CARD_HOVER.search('.asset-card:hover { border-color: #4a4a7a; }'))
        self.assertFalse(CARD_HOVER.search('.wama-card-preview:hover { background-color: #000; }'))
        self.assertFalse(CARD_HOVER.search('[data-wama-dnd] .wama-card[draggable="true"]:hover { cursor: grab; }'))
        self.assertFalse(CARD_HOVER.search('/* (`.wama-card:hover`, 2026-10-16) — l\'ombre */'))


# ── « Envoyer le lot vers… » (2026-10-14) ─────────────────────────────────────────────────────
#
# La card MÈRE d'un lot avait le partage, le transfert, la programmation, la référence — pas
# l'envoi vers une autre app, que seules les cards d'élément portaient. Le menu ET le
# constructeur de sous-menu (`wama-send-to.js`) sont exécutés ici sous V8.

_MOTHER_CARD = """
var __batchAsked = [];
var __received = null;
var motherCard = {
  dataset: {}, textContent: ' mon lot ',
  classList: { contains: function (c) { return c === 'is-batch'; } },
  closest: function (sel) {
    if (sel === '[data-wama-dnd]') return __file;
    if (sel === '[data-received-from]') return __received;
    return null;
  },
  querySelector: function () { return null; },
};
WamaShare.coordonneesDuLot = function (card) {
  return card === motherCard ? { surface: 'converter', pk: '9', nature: 'lot' } : null;
};
WamaSendTo.entriesForBatch = function (card) {
  __batchAsked.push(card === motherCard); return Promise.resolve([]);
};
"""

MOTHER_LABELS = "WamaCardMenu.entreesCompletes(motherCard, [motherCard])." + LIBELLES


class BatchSendToMenuUnderV8Test(TestCase):

    def setUp(self):
        self.ctx = brique_menu_sous_v8(_MOTHER_CARD)
        if self.ctx is None:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')

    def test_the_mother_card_offers_sending_the_batch_where_a_card_offers_sending_itself(self):
        self.assertEqual(json_v8(self.ctx, MOTHER_LABELS),
                         ['Partager le lot…', 'Renommer le lot…', 'Envoyer le lot vers…'])

    def test_a_received_batch_is_not_offered_to_be_renamed(self):
        """Nommer un lot est une écriture (`common:api_batch_label`, `editable_or_404`) : un lot
        seulement REÇU ne l'offre pas (2026-10-19, identité du lot)."""
        self.ctx.eval("__received = { classList: { contains: function () { return true; } },"
                      " getAttribute: function () { return null; } };")
        self.assertNotIn('Renommer le lot…', json_v8(self.ctx, MOTHER_LABELS))

    def test_the_submenu_is_built_by_the_send_to_brick_for_this_card(self):
        self.ctx.eval("var __entry = WamaCardMenu.entreesCompletes(motherCard, [motherCard])"
                      ".filter(function (e) { return e.libelle === 'Envoyer le lot vers…'; })[0];"
                      "__entry.charger();")
        self.assertEqual(json_v8(self.ctx, '__batchAsked'), [True])
        self.assertEqual(json_v8(self.ctx, '__entry.sous'), [{'chargement': True}])
        self.assertTrue(json_v8(self.ctx, '__entry.videLibelle'))

    def test_a_received_batch_is_offered_to_be_sent_too(self):
        """Mode lecture (`WAMA_COLLABORATION §3bis`) : le destinataire peut « envoyer vers une
        autre app » — le résolveur sert ce que le compte VOIT (2026-10-16)."""
        self.ctx.eval("__received = { classList: { contains: function () { return true; } },"
                      " getAttribute: function () { return null; } };")
        self.assertIn('Envoyer le lot vers…', json_v8(self.ctx, MOTHER_LABELS))

    def test_an_element_card_keeps_its_own_entry_and_never_the_batch_one(self):
        vus = json_v8(self.ctx, "(function () { var c = carteFactice({surface: 'converter', pk: '7'});"
                                "return WamaCardMenu.entreesCompletes(c, [c])." + LIBELLES + "; })()")
        self.assertIn('Envoyer vers…', vus)
        self.assertNotIn('Envoyer le lot vers…', vus)

    def test_without_the_batch_resolver_the_entry_disappears_without_breaking(self):
        self.ctx.eval('WamaSendTo.entriesForBatch = undefined')
        self.assertEqual(json_v8(self.ctx, MOTHER_LABELS), ['Partager le lot…', 'Renommer le lot…'])


class BatchSendToEntriesUnderV8Test(TestCase):
    """`WamaSendTo.entriesForBatch` (la SOURCE `wama-send-to.js`) : une requête au résolveur du
    lot, un libellé qui annonce le partiel, les éléments sans résultat DITS, et l'envoi des
    seuls fichiers que l'app prend — vers l'endpoint RENDU."""

    PRELUDE = """
    var __posts = [], __toasts = [];
    var __resolved = null;
    var CustomEvent = function (name, init) { this.type = name; this.detail = init && init.detail; };
    document.dispatchEvent = function () {};
    var WamaApp = { toast: function (m, t) { __toasts.push([t, m]); } };
    fetch = function (url, init) {
      if (init && init.method === 'POST') {
        __posts.push({ url: String(url), body: JSON.parse(init.body) });
        return Promise.resolve({ ok: true, json: function () {
          return Promise.resolve({ imported: true, count: 1, results: [{ id: 1 }], errors: [] }); } });
      }
      __fetch.push(String(url));
      return Promise.resolve({ ok: true, json: function () { return Promise.resolve(__resolved); } });
    };
    WamaShare.coordonneesDuLot = function () { return { surface: 'converter', pk: '9', nature: 'lot' }; };
    """

    def setUp(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')
        self.ctx = MiniRacer()
        self.ctx.eval(_DOM_FACTICE + self.PRELUDE)
        self.ctx.eval((RACINE / 'wama' / 'common' / 'static' / 'common' / 'js'
                       / 'wama-send-to.js').read_text(encoding='utf-8'))

    def _entries(self, resolved):
        import json
        self.ctx.eval('__resolved = ' + json.dumps(resolved) + ';'
                      'var __entries = null; WamaSendTo.entriesForBatch({})'
                      '.then(function (l) { __entries = l; });')
        return json_v8(self.ctx, '__entries')

    RESOLVED = {'chemins': ['o/a.png', 'o/b.wav'], 'endpoint': '/import-endpoint/',
                'elements': 3, 'without_output': 1,
                'destinations': [
                    {'app': 'reader', 'libelle': 'Reader', 'icone': 'fa-r', 'acceptes': ['o/a.png']},
                    {'app': 'converter', 'libelle': 'Converter', 'icone': 'fa-c',
                     'acceptes': ['o/a.png', 'o/b.wav']}]}

    def test_the_batch_resolver_is_asked_once(self):
        self._entries(self.RESOLVED)
        self.assertEqual(json_v8(self.ctx, '__fetch'), ['/common/api/envoyer-vers/converter/lot/9/'])

    def test_a_partial_destination_says_how_many_files_it_takes_and_the_missing_results_are_said(self):
        entries = self._entries(self.RESOLVED)
        self.assertEqual([e.get('libelle') for e in entries],
                         ['Reader (1/2 fichiers)', 'Converter', None,
                          '1 élément sans résultat — non envoyé'])
        self.assertTrue(entries[2].get('separateur'))
        self.assertTrue(entries[3].get('vide'))

    def test_sending_posts_only_the_accepted_files_to_the_rendered_endpoint(self):
        self._entries(self.RESOLVED)
        self.ctx.eval('__entries[0].agir()')
        self.assertEqual(json_v8(self.ctx, '__posts'),
                         [{'url': '/import-endpoint/', 'body': {'paths': ['o/a.png'], 'app': 'reader'}}])

    def test_a_batch_without_any_result_says_so(self):
        entries = self._entries({'chemins': [], 'destinations': [], 'endpoint': '/x/',
                                 'elements': 2, 'without_output': 2})
        self.assertEqual(entries, [{'vide': True, 'libelle': 'Aucun résultat dans ce lot pour l’instant'}])

    def test_no_destination_leaves_the_list_empty_for_the_menu_to_say(self):
        """Le menu affiche alors son `videLibelle` — pas une ligne « sans résultat » orpheline."""
        self.assertEqual(self._entries({'chemins': ['o/a.zzz'], 'destinations': [], 'endpoint': '/x/',
                                        'elements': 2, 'without_output': 1}), [])
