"""Cohérence d'une app GÉNÉRÉE — ce que les gabarits ÉMETTENT × ce que les fichiers COPIÉS
consomment, et les juges qui refusent une jumelle incohérente.

POURQUOI CE FICHIER (2026-09-03, constats écran Fabien sur `describer_01` : « je ne peux pas
importer depuis filemanager », « aucun bouton d'action ne fonctionne », « pas de preview, pas
de réglages » — demande explicite : *« qu'une nouvelle génération ne redécouvre pas les mêmes
problèmes »*).

Les trois défauts du jour avaient la même forme — **une jumelle qui REND (HTTP 200) et qui ne
FONCTIONNE PAS** — et aucun contrôle ne les voyait : `manifest_roundtrip` mesure la
projetabilité, la grille l'adoption, le smoke de substitution ne demandait qu'un 200 sur une
file VIDE. Chaque test ci-dessous tient la CLASSE du défaut, jamais son exemplaire :

  1. `params_gen` n'exposait que `PARAMS_JSON` ; le `models.py` COPIÉ importe `PARAMS` dans une
     property → ImportError **au rendu de chaque card** (file « vide », page 200) ;
  2. templates GÉNÉRÉS × views COPIÉES = paire incohérente (l'index généré inclut la card
     générique, les vues copiées rendent l'autre partial) → boutons morts ;
  3. le corps composé de `tasks_gen` doit rendre les DEUX saveurs (fichier / texte) sans
     accolade doublée dans ses f-strings.

⚠ Ne pas remplacer ces assertions par des `assertIn('PARAMS', src)` : une sous-chaîne dit que
le gabarit a écrit quelque chose, pas que le paquet RÉSOUT. Le juge d'imports travaille par AST
et couvre les imports PARESSEUX — c'est précisément là que vivait le défaut `PARAMS`, et un
simple `import_module` du paquet ne l'aurait jamais levé.
"""
import ast
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase

from wama.common.management.commands import app_sandbox as cmd_sandbox
from wama.common.manifests.codegen.params_gen import render_params
from wama.common.manifests.codegen.tasks_gen import render_tasks


def _manifeste(routes=None, result=None, nature=None, schemas=None):
    """Manifeste MINIMAL portant de quoi composer — écrit à la main (jamais extrait) : ces
    tests jugent les GABARITS, pas l'état de l'arbre."""
    return {
        'key': 'appfictive',
        'name': 'App Fictive',
        'body': {
            'params': {'primary': 'PARAMS_JSON',
                       'schemas': schemas or {'PARAMS_JSON': [{'name': 'quality', 'type': 'range'}]}},
            'processing': {
                'item_model': 'ItemFictif',
                'tasks': [{'function': 'traiter_item', 'task_name': None, 'lifecycle': True}],
                'model_spec': {'item': {'params_fields': ['quality', 'output_format']}},
                **({'backend_routes': routes} if routes else {}),
                **({'backend_result': result} if result else {}),
                **({'backend_nature_field': nature} if nature else {}),
            },
        },
    }


class SymbolesPublicsDuParamsGenereTest(SimpleTestCase):
    """Défaut n°1 : le généré doit exposer les DEUX graphies du schéma."""

    def test_chaque_schema_JSON_expose_aussi_sa_graphie_courte(self):
        src, _ = render_params(_manifeste(schemas={
            'PARAMS_JSON': [{'name': 'a'}], 'AUDIO_PARAMS_JSON': [{'name': 'b'}]}))
        espace = {}
        exec(compile(src, '<params_gen>', 'exec'), espace)     # noqa: S102 — c'est le sujet
        self.assertIn('PARAMS', espace, "le models COPIÉ importe la graphie courte")
        self.assertIn('AUDIO_PARAMS', espace, 'la règle vaut pour TOUS les schémas, pas le premier')
        self.assertIs(espace['PARAMS'], espace['PARAMS_JSON'],
                      'alias, jamais une seconde liste qui pourrait diverger')

    def test_un_schema_deja_court_ne_produit_pas_d_alias_absurde(self):
        src, _ = render_params(_manifeste(schemas={'PARAMS': [{'name': 'a'}]}))
        self.assertNotIn('PARAMS = PARAMS', src)


class ParamsRenderedAsLiteralsTest(SimpleTestCase):
    """A live-extracted schema carries the model's own objects: a `TextChoices` member rendered
    by its `repr` (`ReadingItem.Backend.AUTO`) — NameError on import, twin page 404
    (reader_01, 2026-10-07)."""

    def test_a_choices_member_is_written_as_its_value(self):
        from django.db import models

        class Backend(models.TextChoices):
            AUTO = 'auto', 'Auto'

        src, _ = render_params(_manifeste(schemas={'PARAMS_JSON': [
            {'name': 'backend', 'default': Backend.AUTO, 'contexts': ('item', 'panel')}]}))
        space = {}
        exec(compile(src, '<params_gen>', 'exec'), space)     # noqa: S102 — c'est le sujet
        param = space['PARAMS_JSON'][0]
        self.assertEqual(param['default'], 'auto')
        self.assertIs(type(param['default']), str)
        self.assertEqual(param['contexts'], ('item', 'panel'), 'tuples stay tuples')

    def test_a_value_that_is_no_literal_is_named_at_generation(self):
        # Counter-check: an arbitrary object is refused HERE, not by a NameError at import.
        with self.assertRaisesRegex(ValueError, 'non littérale'):
            render_params(_manifeste(schemas={'PARAMS_JSON': [{'name': 'a', 'default': object()}]}))

    def test_the_generated_params_carry_no_storage_key_like_the_real_apps(self):
        """Since 2026-11-12 the storage key of a panel setting is derived by the common brick
        (`<domain>.<name>`, `param_schema.setting_key`): a real `params.py` declares none, so the
        generated one does not either — a generated app keeps its panel exactly as its source."""
        from wama.common.manifests.ingest import extract
        from wama.describer import params as real
        src, _ = render_params(extract('app', 'describer'))
        space = {}
        exec(compile(src, '<params_gen>', 'exec'), space)     # noqa: S102 — c'est le sujet
        for name in ('user_setting_key', 'USER_SETTINGS_DEFAULTS'):
            self.assertNotIn(name, space)
            self.assertFalse(hasattr(real, name), f'the real app declares {name} again')
        # Counter-check: the schema itself is still generated.
        self.assertEqual(real.PARAMS_JSON, space['PARAMS_JSON'])


class CorpsComposeDesDeuxSaveursTest(SimpleTestCase):
    """Défaut n°3 : les deux saveurs (`RESULT.kind`) se composent, et compilent."""

    ROUTES_TEXTE = {'image': 'backends.image_backend.decrire'}
    ROUTES_FICHIER = {'image': 'backends.image_backend.convertir'}

    def test_la_saveur_TEXTE_persiste_le_retour_dans_la_colonne_declaree(self):
        src, _ = render_tasks(_manifeste(
            routes=self.ROUTES_TEXTE, nature='detected_type',
            result={'kind': 'text', 'field': 'result_text'}))
        ast.parse(src)
        self.assertIn("'result_text': texte", src)
        self.assertIn('partial_callback', src, "l'aperçu PENDANT fait partie du contrat texte")
        self.assertNotIn('output_file', src, 'la saveur texte ne range aucun fichier')

    def test_la_saveur_FICHIER_reste_celle_du_pilote_quand_RESULT_est_absent(self):
        src, _ = render_tasks(_manifeste(routes=self.ROUTES_FICHIER, nature='media_type'))
        ast.parse(src)
        self.assertIn('output_file', src)
        self.assertNotIn('partial_callback', src)

    def test_aucune_accolade_doublee_dans_les_f_strings_des_deux_saveurs(self):
        # Le message d'erreur perdait sa valeur (« nature {nature!r} » rendu littéralement) —
        # défaut hérité du pilote, latent chez converter_01 car jamais déclenché. Depuis le
        # 2026-10-05 ce message vit dans la porte commune (`route_for_nature`, gardée par
        # `tests_route_for_nature`) ; les f-strings qui RESTENT dans le corps sont celles de la
        # console, qui nomment la fonction et la nature.
        for result in ({'kind': 'text', 'field': 'result_text'}, None):
            src, _ = render_tasks(_manifeste(routes=self.ROUTES_TEXTE, nature='detected_type',
                                             result=result))
            self.assertIn('({fonc})', src)
            self.assertNotIn('{{fonc', src)
            self.assertNotIn('{{nature', src)

    def test_sans_routes_le_TROU_reste_marque_plutot_qu_invente(self):
        src, _ = render_tasks(_manifeste())
        self.assertIn('NotImplementedError', src)

    def test_une_saveur_texte_sans_colonne_declaree_ne_compose_PAS(self):
        # Déclaration incomplète → trou marqué, jamais un corps qui écrirait n'importe où.
        src, _ = render_tasks(_manifeste(routes=self.ROUTES_TEXTE, nature='detected_type',
                                         result={'kind': 'text'}))
        self.assertIn('NotImplementedError', src)


class JugeDeCoherenceDuPaquetTest(SimpleTestCase):
    """Défaut n°1, généralisé : tout `from .x import Y` intra-paquet doit RÉSOUDRE.

    Le paquet est FABRIQUÉ en temporaire (jamais l'arbre courant : un test qui lit l'arbre
    mesure l'arbre — leçon du même jour sur `sandbox_apps.json`, gitignoré).
    """

    def _paquet(self, racine, params_src, models_src):
        p = Path(racine) / 'jumelle_00'
        p.mkdir()
        (p / '__init__.py').write_text('', encoding='utf-8')
        (p / 'params.py').write_text(params_src, encoding='utf-8')
        (p / 'models.py').write_text(models_src, encoding='utf-8')
        return p

    #: L'import vit dans une PROPERTY — la forme exacte du défaut `gear_data` du 03/09.
    MODELS_PARESSEUX = (
        'class Item:\n'
        '    @property\n'
        '    def gear_data(self):\n'
        '        from .params import PARAMS\n'
        '        return PARAMS\n'
    )

    def test_un_symbole_importe_ABSENT_de_sa_cible_est_nomme(self):
        with TemporaryDirectory() as d:
            self._paquet(d, 'PARAMS_JSON = [1]\n', self.MODELS_PARESSEUX)
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)):
                manquants = cmd_sandbox._imports_intra_paquet_non_resolus('jumelle_00')
        self.assertEqual(len(manquants), 1, 'un défaut, un signalement')
        self.assertIn('models.py', manquants[0])
        self.assertIn('PARAMS', manquants[0])
        self.assertIn('params', manquants[0], 'le message nomme la CIBLE, pas seulement le manque')

    def test_l_alias_de_compatibilite_suffit_a_faire_taire_le_juge(self):
        with TemporaryDirectory() as d:
            self._paquet(d, 'PARAMS_JSON = [1]\nPARAMS = PARAMS_JSON\n', self.MODELS_PARESSEUX)
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)):
                self.assertEqual(cmd_sandbox._imports_intra_paquet_non_resolus('jumelle_00'), [])

    def test_un_import_EXTERNE_au_paquet_n_est_jamais_reproche(self):
        with TemporaryDirectory() as d:
            self._paquet(d, 'PARAMS_JSON = [1]\n',
                         'from django.db import models\n'
                         'from wama.common.utils.card_gear import gear_data\n')
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)):
                self.assertEqual(cmd_sandbox._imports_intra_paquet_non_resolus('jumelle_00'), [])

    def test_un_symbole_RE_EXPORTE_par_import_compte_comme_expose(self):
        # `from .backends import get_blip` puis `from .models import get_blip` ailleurs :
        # une ré-exportation est une exposition légitime, pas un manque.
        with TemporaryDirectory() as d:
            p = self._paquet(d, 'PARAMS_JSON = [1]\n', 'from .params import PARAMS_JSON\n')
            (p / 'views.py').write_text('from .models import PARAMS_JSON\n', encoding='utf-8')
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)):
                self.assertEqual(cmd_sandbox._imports_intra_paquet_non_resolus('jumelle_00'), [])

    def test_a_name_set_inside_a_module_level_try_is_exposed(self):
        # `MODELS_ROOT` of the anonymizer lives in a `try/except ImportError` (2026-10-07).
        with TemporaryDirectory() as d:
            p = self._paquet(d, 'try:\n    import x\n    ROOT = 1\nexcept ImportError:\n'
                                '    ROOT = 2\n', 'from .params import ROOT\n')
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)):
                self.assertEqual(cmd_sandbox._imports_intra_paquet_non_resolus('jumelle_00'), [])
            # Counter-check: a name local to a FUNCTION is not exposed by the module.
            (p / 'params.py').write_text('def f():\n    ROOT = 1\n', encoding='utf-8')
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)):
                self.assertEqual(len(cmd_sandbox._imports_intra_paquet_non_resolus('jumelle_00')), 1)

    def test_importing_a_submodule_of_the_package_is_resolved(self):
        with TemporaryDirectory() as d:
            p = self._paquet(d, 'PARAMS_JSON = [1]\n', 'from wama.jumelle_00 import params\n')
            (p / 'tests.py').write_text('from . import models\n', encoding='utf-8')
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)):
                self.assertEqual(cmd_sandbox._imports_intra_paquet_non_resolus('jumelle_00'), [])
                # Counter-check: an absent name is still reported.
                (p / 'views.py').write_text('from wama.jumelle_00 import nothing\n', encoding='utf-8')
                self.assertEqual(len(cmd_sandbox._imports_intra_paquet_non_resolus('jumelle_00')), 1)


class RegistryWritesRereadTest(SimpleTestCase):
    """Chaque écriture du registre relit ce qu'il contient À L'INSTANT (2026-10-07 : un
    `remove` qui réécrivait la liste chargée à son début a effacé deux jumelles créées
    pendant son `migrate zero` par une autre chaîne)."""

    def _store(self, entries):
        store = {'entries': [dict(e) for e in entries]}
        return (store,
                patch.object(cmd_sandbox, 'load_registry',
                             side_effect=lambda: [dict(e) for e in store['entries']]),
                patch.object(cmd_sandbox, 'save_registry',
                             side_effect=lambda out: store.update(entries=list(out))))

    def test_removing_a_twin_keeps_one_registered_meanwhile(self):
        store, load, save = self._store([{'label': 'describer_01'}])
        with load, save:
            # Une autre chaîne enregistre sa jumelle PENDANT le retrait…
            cmd_sandbox._save_entry({'label': 'reader_01'})
            cmd_sandbox._drop_entry('describer_01')
        self.assertEqual([e['label'] for e in store['entries']], ['reader_01'])

    def test_saving_an_entry_replaces_only_that_entry(self):
        # Contre-épreuve : la mise à jour d'une entrée ne touche pas les autres.
        store, load, save = self._store([{'label': 'a_01', 'stage': 'x'}, {'label': 'b_01'}])
        with load, save:
            cmd_sandbox._save_entry({'label': 'a_01', 'stage': 'y'})
        self.assertEqual(store['entries'], [{'label': 'a_01', 'stage': 'y'}, {'label': 'b_01'}])


class LostModelMembersJudgeTest(SimpleTestCase):
    """La glu d'un modèle (properties, méthodes, constantes de classe) n'est pas dans la
    facette `data` : un `models` GÉNÉRÉ la perd. Mesuré sur `converter_02` le 2026-10-07 —
    smokes verts, `tasks.py` copié lisant `job.options` : AttributeError au premier lancement.
    Paquet FABRIQUÉ en temporaire, comme le juge des imports."""

    COPIED = (
        'from django.db import models\n'
        'class Job(models.Model):\n'
        '    quality = models.IntegerField(null=True)\n'
        '    CROSS = ("upscale",)\n'
        '    @property\n'
        '    def options(self):\n'
        '        return {"quality": self.quality}\n'
        '    def __str__(self):\n'
        '        return "job"\n'
    )
    GENERATED = (
        'from django.db import models\n'
        'class Job(models.Model):\n'
        '    quality = models.IntegerField(null=True)\n'
    )

    def _package(self, root, reader_src, generated=GENERATED, template=''):
        p = Path(root) / 'jumelle_00'
        p.mkdir()
        (p / 'models.py.temoin').write_text(self.COPIED, encoding='utf-8')
        (p / 'models.py').write_text(generated, encoding='utf-8')
        (p / 'tasks.py').write_text(reader_src, encoding='utf-8')
        if template:
            (p / 'templates').mkdir()
            (p / 'templates' / 'card.html').write_text(template, encoding='utf-8')
        return p

    def _judge(self, *args, **kwargs):
        with TemporaryDirectory() as d:
            self._package(d, *args, **kwargs)
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)):
                return cmd_sandbox._lost_model_members_read('jumelle_00')

    def test_a_lost_member_still_read_is_named_with_its_line(self):
        found = self._judge('def run(job):\n    x = 1\n    return job.options, job.CROSS\n')
        self.assertEqual(found, ['tasks.py:3 .CROSS', 'tasks.py:3 .options'])

    def test_a_member_nobody_reads_is_not_reproached(self):
        # Perdre une glu que plus rien ne lit est exactement ce qu'une régénération doit pouvoir faire.
        self.assertEqual(self._judge('def run(job):\n    return job.quality\n'), [])

    def test_a_member_the_views_set_by_name_is_not_lost(self):
        # Les vues générées posent `options` sur l'élément (`_set_unless_property`) : il existe.
        src = ('def ctx(item):\n    _set_unless_property(item, "options", {})\n'
               '    return item.options\n')
        self.assertEqual(self._judge(src), [])

    def test_a_member_still_held_by_another_generated_class_is_not_reproached(self):
        # Le receveur n'est pas typé : un nom encore porté ailleurs ne lève pas.
        generated = self.GENERATED + ('class Profile(models.Model):\n'
                                      '    options = models.JSONField(default=dict)\n')
        self.assertEqual(self._judge('def run(p):\n    return p.options\n', generated=generated), [])

    RENDERS_CARD = 'def card(r):\n    return render(r, "jumelle_00/card.html")\n'

    def test_a_template_reads_it_inside_its_tags_only(self):
        # Le JS inline (`select.options`) n'est pas une lecture de modèle.
        tpl = '<script>s.options.length</script>\n{{ elem.options }}\n'
        self.assertEqual(self._judge(self.RENDERS_CARD, template=tpl),
                         ['templates/card.html:2 .options'])

    def test_a_copied_template_nothing_renders_any_more_is_not_a_reader(self):
        # Contre-épreuve : vues et index générés ne citent plus l'ancienne card copiée.
        self.assertEqual(self._judge('x = 1\n', template='{{ elem.options }}\n'), [])


class TwinRelatedNamesTest(SimpleTestCase):
    """A twin's relations to EXTERNAL models (User…) get suffixed accessors, or they clash with
    the source's (E304/E305). `related_query_name` clashes like `related_name`: enhancer_01
    failed its system check from creation on (2026-10-07)."""

    SRC = ("class Batch(models.Model):\n    pass\n"
           "class Settings(models.Model):\n"
           "    user = models.OneToOneField(User, on_delete=models.CASCADE,\n"
           "        related_name='app_settings', related_query_name='app_settings')\n"
           "    batch = models.ForeignKey(Batch, on_delete=models.CASCADE, related_name='items')\n")

    def test_both_reverse_names_of_an_external_relation_are_suffixed(self):
        out = cmd_sandbox._patch_related_names(self.SRC, 'app_01')
        self.assertIn("related_name='app_settings_app_01'", out)
        self.assertIn("related_query_name='app_settings_app_01'", out)

    def test_an_internal_relation_keeps_its_accessor(self):
        # Counter-check: the app's own code reads `batch.items`.
        self.assertIn("related_name='items'", cmd_sandbox._patch_related_names(self.SRC, 'app_01'))


class CopiedOriginalTestsMeasureConvergenceTest(SimpleTestCase):
    """The original app's own tests, copied into its twin, MEASURE convergence (decision of
    2026-10-07): they do not judge a substitution, and the full suite leaves them out — only
    `app_sandbox converge <twin>` runs them, against the twin."""

    def test_what_a_test_module_is(self):
        from wama.common.sandbox import is_test_module
        for parts in (['tests.py'], ['tests_task.py'], ['test_x.py'], ['tests', 'a.py']):
            self.assertTrue(is_test_module(parts), parts)
        for parts in (['tasks.py'], ['testing.py'], ['utils', 'tests_helper.txt'], []):
            self.assertFalse(is_test_module(parts), parts)

    def test_a_copied_test_does_not_judge_a_substitution(self):
        with TemporaryDirectory() as d:
            p = Path(d) / 'jumelle_00'
            p.mkdir()
            (p / 'tasks.py').write_text('def run():\n    pass\n', encoding='utf-8')
            (p / 'tests_task.py').write_text('from .tasks import _convert\n', encoding='utf-8')
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)):
                self.assertEqual(cmd_sandbox._imports_intra_paquet_non_resolus('jumelle_00'), [])
                # Counter-check: the same import from RUNTIME code is still reported.
                (p / 'views.py').write_text('from .tasks import _convert\n', encoding='utf-8')
                self.assertEqual(len(cmd_sandbox._imports_intra_paquet_non_resolus('jumelle_00')), 1)

    def _suite(self, *modules):
        import unittest
        cases = [type('T', (unittest.TestCase,), {'test_a': lambda self: None, '__module__': m})
                 for m in modules]
        return unittest.TestSuite(unittest.TestSuite([c('test_a')]) for c in cases)

    def _modules(self, suite):
        out = []
        for t in suite:
            out += self._modules(t) if hasattr(t, '_tests') else [type(t).__module__]
        return out

    def test_the_full_discovery_leaves_the_copied_tests_out(self):
        from wama.common.runners import prune_copied_twin_tests
        suite = self._suite('wama.reader_01.tests', 'wama.reader_01.tests_x',
                            'wama.reader.tests', 'wama.common.tests.tests_queue_delete_contract')
        self.assertEqual(prune_copied_twin_tests(suite, [], twins=['reader_01']), 2)
        # The ORIGINAL's tests and the generic contracts (which loop on twins) stay.
        self.assertEqual(self._modules(suite),
                         ['wama.reader.tests', 'wama.common.tests.tests_queue_delete_contract'])

    def test_aiming_at_the_twin_runs_its_copied_tests(self):
        from wama.common.runners import prune_copied_twin_tests
        for label in ('wama.reader_01', 'wama/reader_01', 'wama.reader_01.tests.T.test_a'):
            with self.subTest(label=label):
                suite = self._suite('wama.reader_01.tests')
                self.assertEqual(prune_copied_twin_tests(suite, [label], twins=['reader_01']), 0)
                self.assertEqual(self._modules(suite), ['wama.reader_01.tests'])

    def test_the_test_run_is_read_from_its_ran_line(self):
        parse = cmd_sandbox.parse_test_run
        self.assertEqual(parse('Ran 12 tests in 3.4s\n\nFAILED (failures=1, errors=2, skipped=3)'),
                         {'ran': 12, 'failures': 1, 'errors': 2, 'skipped': 3})
        self.assertEqual(parse('Ran 5 tests in 1s\n\nOK (skipped=1)'),
                         {'ran': 5, 'failures': 0, 'errors': 0, 'skipped': 1})
        # `manage.py test` exits 0 having run NOTHING: no « Ran » line, no measure.
        self.assertIsNone(parse('Found 0 test(s).\nSystem check identified no issues')['ran'])


class UnroutedTwinDoesNotTakeThePageDownTest(TestCase):
    """A twin whose `urls.py` cannot import is left out of the routing (`sandbox_urlpatterns`, so
    that it does not kill the GLOBAL routing) — but it stays in the catalogue. `/common/apps/`
    reversed its `url_name` again in the template: `NoReverseMatch`, the page down for everyone
    (avatarizer_01, half-written by an interrupted substitution, 2026-10-07)."""

    def test_the_catalogue_page_renders_and_says_the_app_is_unavailable(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from wama.common import app_registry
        user = get_user_model().objects.create_user('unrouted_twin', password='x')
        self.client.force_login(user)
        ghost = {**next(iter(app_registry.APP_CATALOG.values())),
                 'label': 'Ghost', 'url_name': 'ghost_01:index'}
        with patch.dict(app_registry.APP_CATALOG, {'ghost_01': ghost}):
            response = self.client.get(reverse('common:apps_catalog'))
        self.assertEqual(200, response.status_code)
        self.assertContains(response, 'Ghost indisponible')

    def test_leaving_a_twin_out_of_the_routing_is_logged(self):
        # avatarizer_01 vanished from the menu for five days without a single log line
        # (2026-10-12) : the routing may skip a broken twin, never silently.
        from wama.common import sandbox
        with patch.object(sandbox, 'sandbox_labels', return_value=['ghost_01']), \
                self.assertLogs('wama.sandbox', level='WARNING') as logs:
            self.assertEqual([], sandbox.sandbox_urlpatterns())
        self.assertIn('ghost_01', logs.output[0])


class RegistryReadAtBootIsNeverSilentTest(SimpleTestCase):
    """The server reads the twins' registry once, when it starts. On 2026-11-02 it started while
    the registry held two foreign lines: no twin routed, none in the catalogue, not a log line.
    A registry is now replaced in one step, and a bad one is said."""

    def setUp(self):
        from wama.common import sandbox
        self.sandbox = sandbox
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'sandbox_apps.json'
        for p in (patch.object(sandbox, 'REGISTRY_PATH', self.path),
                  patch.dict(sandbox._REGISTRY_CACHE, {'stamp': None, 'data': []})):
            p.start()
            self.addCleanup(p.stop)

    def test_an_unreadable_registry_is_said_not_taken_for_an_empty_one(self):
        self.path.write_text('[{"label": "conv', encoding='utf-8')
        with self.assertLogs('wama.sandbox', level='WARNING') as logs:
            self.assertEqual([], self.sandbox.load_registry())
        self.assertIn('illisible', logs.output[0])

    def test_no_registry_at_all_means_no_twin_and_says_nothing(self):
        # Counterpart: a fresh clone has no registry — that is not an incident.
        with self.assertNoLogs('wama.sandbox', level='WARNING'):
            self.assertEqual([], self.sandbox.load_registry())

    def test_a_registry_line_without_its_package_is_said_when_the_server_starts(self):
        self.path.write_text('[{"label": "ghost_01"}]', encoding='utf-8')
        with self.assertLogs('wama.sandbox', level='WARNING') as logs:
            self.assertEqual([], self.sandbox.sandbox_installed_apps())
        self.assertIn('ghost_01', logs.output[0])

    def test_the_registry_is_replaced_in_one_step(self):
        import os
        with patch.object(self.sandbox.os, 'replace', wraps=os.replace) as replace:
            self.sandbox.save_registry([{'label': 'reader_01'}])
        replace.assert_called_once()
        self.assertEqual(self.path, Path(replace.call_args.args[1]))
        self.assertEqual([{'label': 'reader_01'}], self.sandbox.load_registry())
        self.assertEqual(['sandbox_apps.json'], [p.name for p in self.path.parent.iterdir()])


class JudgesAreSilentOnSoundPackagesTest(SimpleTestCase):
    """A judge must say NOTHING about a sound package — and the ten real apps are sound by
    definition (they run). Two false positives of the import judge refused EVERY target of
    anonymizer_01 on its intact copy (2026-10-07) ; measured on the real packages here, the
    next one shows up in the suite instead of in the middle of a twin fleet."""

    APPS = ('anonymizer', 'avatarizer', 'composer', 'converter', 'describer', 'enhancer',
            'imager', 'reader', 'synthesizer', 'transcriber')

    def test_the_import_judge_finds_nothing_in_a_real_app(self):
        for app in self.APPS:
            with self.subTest(app=app):
                self.assertEqual(cmd_sandbox._imports_intra_paquet_non_resolus(app), [])

    def test_the_declared_path_judge_finds_nothing_in_a_real_app(self):
        # Mesuré à son écriture : deux NOMS de tâche Celery (synthesizer, transcriber) étaient pris
        # pour des chemins.
        for app in self.APPS:
            with self.subTest(app=app):
                self.assertEqual(cmd_sandbox._declared_paths_unresolved(app), [])


class CoupleViewsTemplatesTest(SimpleTestCase):
    """Défaut n°2 : substituer les templates SANS les views produit une paire incohérente —
    page 200, boutons morts. Le refus est nommé, et il précède toute génération."""

    def _commande(self, substitue):
        c = cmd_sandbox.Command()
        entree = {'label': 'jumelle_00', 'generated_from': 'converter', 'substituted': substitue}
        return c, [entree]

    def test_templates_sans_views_est_REFUSE(self):
        c, registre = self._commande({})
        with patch.object(cmd_sandbox, 'load_registry', return_value=registre):
            with self.assertRaises(CommandError) as cm:
                c._substitute('jumelle_00', 'templates')
        self.assertIn('views', str(cm.exception).lower())

    def test_templates_apres_un_views_REVERTE_est_aussi_refuse(self):
        c, registre = self._commande({'views': {'verdict': 'revert'}})
        with patch.object(cmd_sandbox, 'load_registry', return_value=registre):
            with self.assertRaises(CommandError):
                c._substitute('jumelle_00', 'templates')

    def test_une_autre_cible_n_est_PAS_soumise_au_couple(self):
        """La règle borne exactement le couple mesuré ; elle ne gêne aucune autre cible.

        ⚠ L'extraction est NEUTRALISÉE : sans ça, ce test lançait une VRAIE substitution
        (fichiers écrits sous `wama/jumelle_00/`, sous-process `manage.py check`) — un test
        qui modifie le dépôt pour prouver une garde est pire que pas de test. Le refus
        d'extraction prouve qu'on a dépassé la garde de couple sans rien écrire.
        """
        c, registre = self._commande({})
        with patch.object(cmd_sandbox, 'load_registry', return_value=registre), \
             patch('wama.common.manifests.ingest.extract', return_value=None):
            with self.assertRaises(CommandError) as cm:
                c._substitute('jumelle_00', 'params')
        message = str(cm.exception).lower()
        self.assertIn('extraction', message, 'la garde de couple a bien été franchie')
        self.assertNotIn('couple', message)

    def test_views_and_templates_substituted_together_pass_the_couple_guard(self):
        """`urls+views+templates` (2026-09-24): a route renamed at the source breaks each file
        alone; together they are one substitution, and the couple guard must let it through.
        Extraction neutralised, as above: nothing is written."""
        c, registre = self._commande({})
        with patch.object(cmd_sandbox, 'load_registry', return_value=registre), \
             patch('wama.common.manifests.ingest.extract', return_value=None):
            with self.assertRaises(CommandError) as cm:
                c._substitute('jumelle_00', 'urls+views+templates')
        self.assertIn('extraction', str(cm.exception).lower())

    def test_an_unknown_target_in_a_combination_is_refused_before_anything(self):
        c, registre = self._commande({})
        with patch.object(cmd_sandbox, 'load_registry', return_value=registre):
            with self.assertRaises(CommandError) as cm:
                c._substitute('jumelle_00', 'urls+bogus')
        self.assertIn('inconnue', str(cm.exception).lower())


class RegistryEntrySaveTest(SimpleTestCase):
    """Défaut n°4 (2026-09-22) : deux substitutions parallèles sur deux jumelles se sont
    écrasées, chacune réécrivant la liste ENTIÈRE chargée à son début. On n'écrit que
    l'entrée mesurée, sur le registre relu à l'instant."""

    def test_saving_one_entry_keeps_what_another_chain_wrote_meanwhile(self):
        mine = {'label': 'a_01', 'generated_from': 'a', 'substituted': {'views': {'verdict': 'ok'}}}
        theirs = {'label': 'b_01', 'generated_from': 'b', 'substituted': {'params': {'verdict': 'ok'}}}
        on_disk = [{'label': 'a_01', 'generated_from': 'a', 'substituted': {}}, theirs]
        written = []
        with patch.object(cmd_sandbox, 'load_registry', return_value=on_disk), \
             patch.object(cmd_sandbox, 'save_registry', side_effect=written.append):
            cmd_sandbox._save_entry(mine)
        self.assertEqual(written, [[mine, theirs]])

    def test_an_unknown_label_is_appended(self):
        written = []
        with patch.object(cmd_sandbox, 'load_registry', return_value=[]), \
             patch.object(cmd_sandbox, 'save_registry', side_effect=written.append):
            cmd_sandbox._save_entry({'label': 'c_01'})
        self.assertEqual(written, [[{'label': 'c_01'}]])


class SupersededTaskModuleTest(SimpleTestCase):
    """Défaut n°3 (2026-09-22, `describer_01`) : le `tasks.py` GÉNÉRÉ laissait à côté la copie
    du module de tâches RÉEL (`workers.py`, autodécouvert par Celery au même titre) — même
    tâche enregistrée deux fois, et un import mort vers les vues copiées qui faisait refuser
    la substitution de `views` pour un module que plus rien n'appelait."""

    def test_the_manifest_names_the_copied_task_module_the_generated_one_replaces(self):
        manifest = {'body': {'processing': {'tasks': [
            {'file': 'workers.py', 'function': 'describe_content'},
            {'file': 'workers.py', 'function': 'other'},
            {'file': 'tasks.py', 'function': 'kept'},
        ]}}}
        from wama.common.manifests.codegen.tasks_gen import superseded_task_files
        self.assertEqual(superseded_task_files(manifest, 'tasks.py'), ['workers.py'])
        self.assertEqual(superseded_task_files({'body': {}}, 'tasks.py'), [])

    def test_retiring_keeps_a_witness_once(self):
        with TemporaryDirectory() as d:
            p = Path(d) / 'jumelle_00'
            p.mkdir()
            (p / 'workers.py').write_text('COPIE = 1\n', encoding='utf-8')
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)):
                self.assertEqual(cmd_sandbox._withdraw_modules('jumelle_00', ['workers.py', 'absent.py']),
                                 ['workers.py'])
                self.assertFalse((p / 'workers.py').exists())
                self.assertEqual((p / 'workers.py.temoin').read_text(encoding='utf-8'), 'COPIE = 1\n')
                # Un second retrait ne réécrit pas le témoin (préservé UNE fois, comme les cibles).
                (p / 'workers.py').write_text('AUTRE = 2\n', encoding='utf-8')
                cmd_sandbox._withdraw_modules('jumelle_00', ['workers.py'])
                self.assertEqual((p / 'workers.py.temoin').read_text(encoding='utf-8'), 'COPIE = 1\n')
                # Ce qu'un échec ramène n'est pas ce témoin mais le fichier d'avant :
                # `FailedSubstitutionGivesBackWhatHeldTest`.


def _render_stub_tasks(manifest):
    return '"""[manifest-gen] tasks.py"""\n', 'stub'


class NewFileSubstitutionTest(SimpleTestCase):
    """A target with NO copied file (no witness) — `tasks.py` of an app that keeps its tasks in
    `workers.py`. `temoin.exists()` on None raised AFTER writing: generated file in place,
    copied module withdrawn, no verdict, no revert (describer_01, 2026-10-07). Nothing real
    runs: extraction, renderer and sub-processes are neutralised, the package is temporary."""

    def test_a_brand_new_file_gets_a_verdict(self):
        import subprocess
        saved = []
        ok = subprocess.CompletedProcess([], 0, 'No changes detected', '')
        with TemporaryDirectory() as d:
            (Path(d) / 'jumelle_00' / 'migrations').mkdir(parents=True)
            entry = {'label': 'jumelle_00', 'generated_from': 'appfictive', 'substituted': {}}
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)), \
                 patch.object(cmd_sandbox, 'load_registry', return_value=[entry]), \
                 patch.object(cmd_sandbox, '_save_entry', side_effect=saved.append), \
                 patch.object(cmd_sandbox, '_manage', return_value=ok), \
                 patch.object(cmd_sandbox, '_judge', return_value=ok), \
                 patch.dict(cmd_sandbox._SUBSTITUTABLE,
                            {'tasks': ('tasks.py', __name__, '_render_stub_tasks')}), \
                 patch('wama.common.manifests.ingest.extract',
                       return_value={'key': 'appfictive', 'body': {}}):
                cmd = cmd_sandbox.Command()
                cmd.stdout = cmd.stderr = __import__('io').StringIO()
                cmd._substitute('jumelle_00', 'tasks')
            self.assertTrue((Path(d) / 'jumelle_00' / 'tasks.py').exists())
        self.assertEqual(saved[-1]['substituted']['tasks']['verdict'], 'ok')


def _render_stub_index(manifest):
    return {'index.html': "{% extends 'appfictive/base.html' %}\n"}, 'stub'


def _render_stub_base(manifest):
    return {'base.html': "{% extends 'common/app_modern_base.html' %}\n"}, 'stub'


class TemplatesBringTheirBaseWhenTheSourceHasNoneTest(SimpleTestCase):
    """The generated index extends `<label>/base.html`. A source without its own base (the
    avatarizer extends the common one) left the twin with `TemplateDoesNotExist` on every render
    (avatarizer_01, 2026-10-20): the templates then bring `base` along — never over a COPIED one."""

    def _substitute(self, with_copied_base):
        import io
        import subprocess
        saved = []
        ok = subprocess.CompletedProcess([], 0, '200', '')
        with TemporaryDirectory() as d:
            tpl = Path(d) / 'jumelle_00' / 'templates' / 'jumelle_00'
            tpl.mkdir(parents=True)
            (Path(d) / 'jumelle_00' / 'migrations').mkdir()
            if with_copied_base:
                (tpl / 'base.html').write_text('COPIED', encoding='utf-8')
            entry = {'label': 'jumelle_00', 'generated_from': 'appfictive', 'stage': 'S1',
                     'substituted': {'views': {'verdict': 'ok'}}}
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)), \
                 patch.object(cmd_sandbox, 'load_registry', return_value=[entry]), \
                 patch.object(cmd_sandbox, '_save_entry', side_effect=saved.append), \
                 patch.object(cmd_sandbox, '_judge', return_value=ok), \
                 patch.dict(cmd_sandbox._SUBSTITUTABLE,
                            {'templates': ('templates/', __name__, '_render_stub_index'),
                             'base': ('templates/', __name__, '_render_stub_base')}), \
                 patch('wama.common.manifests.ingest.extract',
                       return_value={'key': 'appfictive', 'body': {}}):
                cmd = cmd_sandbox.Command()
                cmd.stdout = cmd.stderr = io.StringIO()
                cmd._substitute('jumelle_00', 'templates')
            return (tpl / 'base.html').read_text(encoding='utf-8'), saved[-1]['substituted']

    def test_a_source_without_base_gets_the_generated_one(self):
        base, substituted = self._substitute(with_copied_base=False)
        self.assertIn('app_modern_base', base)
        self.assertEqual('ok', substituted['base']['verdict'])

    def test_a_copied_base_is_never_replaced_unasked(self):
        base, substituted = self._substitute(with_copied_base=True)
        self.assertEqual('COPIED', base)
        self.assertNotIn('base', substituted)


class DeclaredPathsJudgeTest(SimpleTestCase):
    """A function DECLARED by string (`WAMA_INGEST['derive']`, `ProcessSpec.eta`,
    `FunctionSpec.impl`) must resolve in the twin — nothing imports it, it only raises at first
    use. Lived on `converter_01` (2026-10-18): generated `tasks` held while the `derive` its model
    declares was gone; only the full suite saw it."""

    MODELS = ("class Item:\n"
              "    WAMA_INGEST = {'source': 'source_url', 'target': 'input_file',\n"
              "                   'derive': 'wama.jumelle_00.tasks._derive'}\n")

    def _package(self, root, tasks_src, extra=''):
        p = Path(root) / 'jumelle_00'
        p.mkdir()
        (p / '__init__.py').write_text('', encoding='utf-8')
        (p / 'models.py').write_text(self.MODELS + extra, encoding='utf-8')
        (p / 'tasks.py').write_text(tasks_src, encoding='utf-8')
        return p

    def test_a_declared_function_absent_from_its_module_is_named_with_its_line(self):
        with TemporaryDirectory() as d:
            self._package(d, 'def other():\n    pass\n')
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)):
                found = cmd_sandbox._declared_paths_unresolved('jumelle_00')
        self.assertEqual(["models.py:3 'wama.jumelle_00.tasks._derive'"], found)

    def test_both_path_forms_resolve_when_the_function_is_there(self):
        with TemporaryDirectory() as d:
            self._package(d, 'def _derive(inst, path, fname):\n    return []\n'
                             'def run_eta(item):\n    return None\n',
                          "ETA = 'jumelle_00.tasks:run_eta'\n")
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)):
                self.assertEqual([], cmd_sandbox._declared_paths_unresolved('jumelle_00'))
                # Counter-check: the `module:attribute` form is judged too.
                (Path(d) / 'jumelle_00' / 'tasks.py').write_text(
                    'def _derive(inst, path, fname):\n    return []\n', encoding='utf-8')
                self.assertEqual(["models.py:4 'jumelle_00.tasks:run_eta'"],
                                 cmd_sandbox._declared_paths_unresolved('jumelle_00'))

    def test_what_only_looks_like_a_path_is_not_reproached(self):
        with TemporaryDirectory() as d:
            self._package(
                d, "from celery import shared_task\n"
                   "def _derive(inst, path, fname):\n    return []\n"
                   "@shared_task(name='wama.jumelle_00.refresh_refs')\n"
                   "def refresh():\n    pass\n",
                # A catalogue key, a sentence citing a path, a task NAME cited elsewhere.
                "KEY = 'jumelle_00.convert'\n"
                "HELP = 'voir wama.jumelle_00.tasks.absent'\n"
                "SENT = 'wama.jumelle_00.refresh_refs'\n")
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)):
                self.assertEqual([], cmd_sandbox._declared_paths_unresolved('jumelle_00'))

    def test_a_substitution_that_loses_a_declared_function_goes_back_to_the_witness(self):
        import io
        import subprocess
        saved = []
        ok = subprocess.CompletedProcess([], 0, 'No changes detected', '')
        copied = 'def _derive(inst, path, fname):\n    return []\n'
        with TemporaryDirectory() as d:
            p = self._package(d, copied)
            (p / 'migrations').mkdir()
            entry = {'label': 'jumelle_00', 'generated_from': 'appfictive', 'substituted': {},
                     'stage': 'S1'}
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)), \
                 patch.object(cmd_sandbox, 'load_registry', return_value=[entry]), \
                 patch.object(cmd_sandbox, '_save_entry', side_effect=saved.append), \
                 patch.object(cmd_sandbox, '_manage', return_value=ok), \
                 patch.object(cmd_sandbox, '_judge', return_value=ok), \
                 patch.dict(cmd_sandbox._SUBSTITUTABLE,
                            {'tasks': ('tasks.py', __name__, '_render_stub_tasks')}), \
                 patch('wama.common.manifests.ingest.extract',
                       return_value={'key': 'appfictive', 'body': {}}):
                cmd = cmd_sandbox.Command()
                cmd.stdout = cmd.stderr = io.StringIO()
                cmd._substitute('jumelle_00', 'tasks')
            self.assertEqual(copied, (p / 'tasks.py').read_text(encoding='utf-8'))
        verdict = saved[-1]['substituted']['tasks']
        self.assertEqual('revert', verdict['verdict'])
        self.assertTrue(any('_derive' in line for line in verdict['details']), verdict['details'])


class FailedSubstitutionGivesBackWhatHeldTest(SimpleTestCase):
    """A substitution that fails gives each file back as it was JUST BEFORE it — never the
    `.temoin`, the copy of the day the twin was created. Measured on 2026-11-28: the witnesses of
    four twins passed a keyword the common code had dropped since, and going back to them left the
    twin failing at import; a file generated and holding was thrown away with it. The witness stays
    the reference of the diff, and where an explicit `revert` goes. Nothing real runs: extraction,
    renderers and sub-processes are neutralised, the package is temporary."""

    HELD = '"""[manifest-gen] the generated file that held"""\n'

    def _package(self, root, files):
        p = Path(root) / 'jumelle_00'
        (p / 'migrations').mkdir(parents=True)
        (p / 'templates' / 'jumelle_00').mkdir(parents=True)
        for name, text in files.items():
            (p / name).write_text(text, encoding='utf-8')
        return p

    def _play(self, root, target, substituted, judge_code=1, manifest=None):
        import io
        import subprocess
        saved = []
        ok = subprocess.CompletedProcess([], 0, 'No changes detected', '')
        judged = subprocess.CompletedProcess([], judge_code, 'JUDGE-STAGE check\nJUDGE-STAGE page\n500\n', '')
        entry = {'label': 'jumelle_00', 'generated_from': 'appfictive', 'stage': 'S1',
                 'substituted': substituted}
        with patch.object(cmd_sandbox, 'WAMA_DIR', Path(root)), \
             patch.object(cmd_sandbox, 'load_registry', return_value=[entry]), \
             patch.object(cmd_sandbox, '_save_entry', side_effect=saved.append), \
             patch.object(cmd_sandbox, '_manage', return_value=ok), \
             patch.object(cmd_sandbox, '_judge', return_value=judged), \
             patch.dict(cmd_sandbox._SUBSTITUTABLE,
                        {'tasks': ('tasks.py', __name__, '_render_stub_tasks'),
                         'templates': ('templates/', __name__, '_render_stub_index')}), \
             patch('wama.common.manifests.ingest.extract',
                   return_value=manifest or {'key': 'appfictive', 'body': {}}):
            cmd = cmd_sandbox.Command()
            cmd.stdout = cmd.stderr = io.StringIO()
            cmd._substitute('jumelle_00', target)
        return saved[-1]['substituted']

    def test_a_failed_regeneration_gives_back_the_generated_file_that_held(self):
        with TemporaryDirectory() as d:
            p = self._package(d, {'tasks.py': self.HELD, 'tasks.py.temoin': 'STALE_COPY = 1\n'})
            record = self._play(d, 'tasks', {'tasks': {'verdict': 'ok', 'at': 'earlier'}})['tasks']
            self.assertEqual(self.HELD, (p / 'tasks.py').read_text(encoding='utf-8'))
            self.assertEqual('STALE_COPY = 1\n', (p / 'tasks.py.temoin').read_text(encoding='utf-8'))
        # The registry follows the disk: the file is still the generated one that held, and the
        # attempt that failed is kept beside it.
        self.assertEqual(('ok', 'earlier'), (record['verdict'], record['at']))
        self.assertEqual('revert', record['last_attempt']['verdict'])
        # Counter-check: the same attempt, holding, replaces the file and keeps no failed attempt.
        with TemporaryDirectory() as d:
            p = self._package(d, {'tasks.py': self.HELD, 'tasks.py.temoin': 'STALE_COPY = 1\n'})
            record = self._play(d, 'tasks', {'tasks': {'verdict': 'ok', 'at': 'earlier',
                                                       'last_attempt': {'verdict': 'revert'}}},
                                judge_code=0)['tasks']
            self.assertEqual(_render_stub_tasks({})[0], (p / 'tasks.py').read_text(encoding='utf-8'))
        self.assertEqual('ok', record['verdict'])
        self.assertNotIn('last_attempt', record)

    def test_a_copy_edited_since_its_witness_is_given_back_edited(self):
        with TemporaryDirectory() as d:
            p = self._package(d, {'tasks.py': 'EDITED = 2\n', 'tasks.py.temoin': 'COPIED = 1\n'})
            record = self._play(d, 'tasks', {})['tasks']
            self.assertEqual('EDITED = 2\n', (p / 'tasks.py').read_text(encoding='utf-8'))
        self.assertEqual('revert', record['verdict'])
        self.assertNotIn('last_attempt', record)

    def test_a_withdrawn_task_module_comes_back_as_it_was(self):
        manifest = {'key': 'appfictive', 'body': {'processing': {'tasks': [
            {'file': 'workers.py', 'function': 'run'}]}}}
        with TemporaryDirectory() as d:
            p = self._package(d, {'workers.py': 'EDITED = 2\n', 'workers.py.temoin': 'COPIED = 1\n'})
            self._play(d, 'tasks', {}, manifest=manifest)
            self.assertEqual('EDITED = 2\n', (p / 'workers.py').read_text(encoding='utf-8'))
            self.assertFalse((p / 'tasks.py').exists(), 'a file that was not there is removed')

    def test_templates_that_fail_leave_a_generated_couple_as_it_held(self):
        views = '"""[manifest-gen] views"""\n'
        index = 'templates/jumelle_00/index.html'
        with TemporaryDirectory() as d:
            p = self._package(d, {'views.py': views, 'views.py.temoin': 'COPIED_VIEWS = 1\n',
                                  'templates/jumelle_00/base.html': 'COPIED',
                                  index: self.HELD, index + '.temoin': 'STALE'})
            substituted = self._play(d, 'templates', {'views': {'verdict': 'ok'},
                                                      'templates': {'verdict': 'ok'}})
            self.assertEqual(self.HELD, (p / index).read_text(encoding='utf-8'))
            self.assertEqual(views, (p / 'views.py').read_text(encoding='utf-8'))
        self.assertEqual('ok', substituted['views']['verdict'])
        # Counter-check: templates that never held are COPIES again — generated views cannot serve
        # them (card in 500, composer_01, 2026-09-22), so the views go back with them.
        with TemporaryDirectory() as d:
            p = self._package(d, {'views.py': views, 'views.py.temoin': 'COPIED_VIEWS = 1\n',
                                  'templates/jumelle_00/base.html': 'COPIED', index: 'COPIED INDEX'})
            substituted = self._play(d, 'templates', {'views': {'verdict': 'ok'}})
            self.assertEqual('COPIED INDEX', (p / index).read_text(encoding='utf-8'))
            self.assertEqual('COPIED_VIEWS = 1\n', (p / 'views.py').read_text(encoding='utf-8'))
        self.assertEqual('reverted-couple', substituted['views']['verdict'])


class RemovalLeavesNothingInTheTestDatabaseTest(SimpleTestCase):
    """`remove` undoes the twin in the test database kept by `--keepdb`, CHECKS that nothing of it
    is left there, and does so before touching anything else. Measured on 2026-11-28: the test
    database carried the three tables of `converter_01` without their migration recorded —
    `migrate zero` answered 0 and removed nothing, the twin was recreated, and every suite of every
    session failed at mount (`relation … already exists`)."""

    def _clear(self, readings):
        """The `manage.py` calls of the test-database step, given the successive readings of what
        that database still carries of the twin (`None`: no such database)."""
        import io
        import subprocess
        readings = list(readings)
        with TemporaryDirectory() as d:
            migrations = Path(d) / 'jumelle_00' / 'migrations'
            migrations.mkdir(parents=True)
            for name in ('__init__.py', '0002_more.py', '0001_initial.py'):
                (migrations / name).write_text('', encoding='utf-8')
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)), \
                 patch.object(cmd_sandbox, '_test_database_name', return_value='test_base'), \
                 patch.object(cmd_sandbox, '_test_database_leftovers',
                              side_effect=lambda label: readings.pop(0)), \
                 patch.object(cmd_sandbox, '_manage',
                              return_value=subprocess.CompletedProcess([], 0, '', '')) as manage:
                cmd = cmd_sandbox.Command()
                cmd.stdout = cmd.stderr = io.StringIO()
                cmd._clear_test_database('jumelle_00')
        self.assertTrue(all(call.kwargs.get('env') == {'WAMA_DB_NAME': 'test_base'}
                            for call in manage.call_args_list), 'every call aims at the TEST database')
        return [' '.join(call.args[0][2:]) for call in manage.call_args_list]

    def test_the_step_plays_what_the_test_database_needs_and_no_more(self):
        table, name = ['jumelle_00_item'], ['0001_initial']
        for case, readings, played in (
                ('no such database', [None], []),
                ('nothing of the twin', [([], [])], []),
                ('applied as usual', [(table, name), ([], [])], ['zero --skip-checks']),
                ('tables without their migration recorded', [(table, []), ([], [])],
                 ['0001_initial --fake --skip-checks', 'zero --skip-checks']),
                ('the record goes, the tables stay', [(table, name), (table, []), ([], [])],
                 ['zero --skip-checks', '0001_initial --fake --skip-checks', 'zero --skip-checks'])):
            with self.subTest(case=case):
                self.assertEqual(played, self._clear(readings))

    def test_leftovers_that_stay_stop_the_removal_and_are_named(self):
        with self.assertRaises(CommandError) as raised:
            self._clear([(['jumelle_00_item'], []), (['jumelle_00_item'], [])])
        self.assertIn('jumelle_00_item', str(raised.exception))
        self.assertIn('test_base', str(raised.exception))

    def _remove(self, clear_effect=None, real_leftovers=([], [])):
        import io
        import subprocess
        with TemporaryDirectory() as d:
            migrations = Path(d) / 'jumelle_00' / 'migrations'
            migrations.mkdir(parents=True)
            (migrations / '0001_initial.py').write_text('', encoding='utf-8')
            with patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)), \
                 patch.object(cmd_sandbox, 'load_registry', return_value=[{'label': 'jumelle_00'}]), \
                 patch.object(cmd_sandbox.Command, '_clear_test_database',
                              side_effect=clear_effect) as clear, \
                 patch.object(cmd_sandbox, '_twin_leftovers', return_value=real_leftovers), \
                 patch.object(cmd_sandbox, '_drop_entry') as drop, \
                 patch.object(cmd_sandbox, '_manage',
                              return_value=subprocess.CompletedProcess([], 0, '', '')) as manage:
                cmd = cmd_sandbox.Command()
                cmd.stdout = cmd.stderr = io.StringIO()
                with self.assertRaises(CommandError) as raised:
                    cmd._remove('jumelle_00')
            self.assertTrue(migrations.exists(), 'the package is still there')
        drop.assert_not_called()
        return str(raised.exception), clear, manage

    def test_the_test_database_is_cleared_before_anything_else_is_touched(self):
        _message, clear, manage = self._remove(clear_effect=CommandError('leftovers'))
        clear.assert_called_once_with('jumelle_00')
        manage.assert_not_called()

    def test_tables_left_in_the_real_database_stop_the_removal_too(self):
        message, _clear, manage = self._remove(real_leftovers=(['jumelle_00_item'], []))
        self.assertEqual(1, manage.call_count)
        self.assertIn('jumelle_00_item', message)

    def test_once_removed_the_closed_account_it_held_back_sets_off_again(self):
        import io
        with TemporaryDirectory() as d, patch.object(cmd_sandbox, 'WAMA_DIR', Path(d)), \
                patch.object(cmd_sandbox, 'BASE_DIR', Path(d)), \
                patch.object(cmd_sandbox, 'load_registry', return_value=[{'label': 'jumelle_00'}]), \
                patch.object(cmd_sandbox, 'app_contributors', return_value=['someone']), \
                patch.object(cmd_sandbox, '_drop_entry') as drop, \
                patch('wama.accounts.closure.resume') as resume:
            cmd = cmd_sandbox.Command()
            cmd.stdout = cmd.stderr = io.StringIO()
            with patch('wama.common.models.ItemRevision.objects.filter') as rows:
                rows.return_value.delete.return_value = (0, {})
                cmd._remove('jumelle_00')
        drop.assert_called_once_with('jumelle_00')
        resume.assert_called_once_with(['someone'])


class TwinLeftoversTest(TestCase):
    """What a database still carries of ONE twin: its tables and its recorded migrations."""

    def test_the_tables_and_recorded_migrations_of_one_twin_are_named(self):
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute('CREATE TABLE "zz_99_item" (id integer)')
            cursor.execute('CREATE TABLE "zz_990_other" (id integer)')
            cursor.execute("INSERT INTO django_migrations (app, name, applied) "
                           "VALUES ('zz_99', '0001_initial', now())")
        self.assertEqual((['zz_99_item'], ['0001_initial']),
                         cmd_sandbox._twin_leftovers(connection, 'zz_99'))
        self.assertEqual((['zz_990_other'], []), cmd_sandbox._twin_leftovers(connection, 'zz_990'))
        self.assertEqual(([], []), cmd_sandbox._twin_leftovers(connection, 'zz_98'))

    def test_the_other_database_is_read_through_a_connection_of_its_own(self):
        """The connection apart is OPENED for real here — mocked everywhere else, it was built on
        `django.db.connection`, a relay and not a connection, and raised at first use (found by
        playing it, 2026-11-29). An existing database answers; one that does not exist is `None`."""
        from django.db import connection
        with patch.object(cmd_sandbox, '_test_database_name',
                          return_value=connection.settings_dict['NAME']):
            self.assertEqual(([], []), cmd_sandbox._test_database_leftovers('zz_98'))
        with patch.object(cmd_sandbox, '_test_database_name',
                          return_value='wama_no_such_database_zz'):
            self.assertIsNone(cmd_sandbox._test_database_leftovers('zz_98'))


class ColumnsLeaveInTwoStepsTest(TestCase):
    """2026-12-04: a substitution of `models` played a `RemoveField` under the running processes, and the
    page of the twin answered 500 until the next restart. A removed field leaves its column behind."""

    GENERATED = """from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = []
    operations = [
        migrations.RemoveField(
            model_name='item',
            name='shown',
        ),
        migrations.AddField(model_name='item', name='note', field=models.TextField(null=True)),
    ]
"""

    def _written(self, source):
        """`(the operations class, the retired fields)` of a migration rewritten as the tool does."""
        with TemporaryDirectory() as folder:
            path = Path(folder) / '0002_x.py'
            path.write_text(source, encoding='utf-8')
            retired = cmd_sandbox._detach_in_two_steps('zz_97', [path])
            module, source = {}, path.read_text(encoding='utf-8')
        exec(compile(source, '0002_x.py', 'exec'), module)
        return module['Migration']('0002_x', 'zz_97'), retired, source

    def _play(self, migration, state, back=False):
        from django.db import connection
        with connection.schema_editor() as editor:
            return (migration.unapply if back else migration.apply)(state, editor)

    def _columns(self):
        from django.db import connection
        with connection.cursor() as cursor:
            return sorted(c.name for c in connection.introspection.get_table_description(cursor, 'zz_97_item'))

    def test_the_former_code_and_the_new_one_both_read_and_write_the_table(self):
        from django.db import IntegrityError, connection, migrations, models, transaction
        from django.db.migrations.state import ProjectState

        from wama.common.utils.column_retirement import DropRetiredColumns
        initial = migrations.Migration('0001_initial', 'zz_97')
        initial.operations = [migrations.CreateModel('Item', [
            ('id', models.AutoField(primary_key=True)), ('shown', models.BooleanField(default=True))])]
        start = self._play(initial, ProjectState())
        former = start.apps.get_model('zz_97', 'Item')
        second, retired, _source = self._written(self.GENERATED)
        self.assertEqual(['shown'], retired)
        state = self._play(second, start.clone())
        new = state.apps.get_model('zz_97', 'Item')
        self.assertNotIn('shown', [f.name for f in new._meta.fields])
        new.objects.create()
        self.assertEqual([None, False], [former.objects.get(pk=1).shown,
                                         former.objects.create(shown=False).shown])

        # The field comes back to the model before its column was dropped.
        back, _retired, source = self._written(
            self.GENERATED.replace('RemoveField(', 'AddField(').replace("name='shown',",
                                                                        "name='shown', field=models.BooleanField(default=True),")
            .replace("name='note'", "name='other'"))
        self.assertEqual((1, 1), (source.count('RestoreField('), source.count('migrations.AddField(')))
        again = self._play(back, state.clone())
        self.assertEqual([True, False], list(again.apps.get_model('zz_97', 'Item').objects.order_by('pk')
                                             .values_list('shown', flat=True)))
        with self.assertRaises(IntegrityError), transaction.atomic(), connection.cursor() as cursor:
            cursor.execute('INSERT INTO zz_97_item (shown) VALUES (NULL)')
        self._play(back, state.clone(), back=True)
        # … or comes back as another kind of field: the column follows, its values converted.
        with transaction.atomic():
            typed, _retired, _source = self._written(
                self.GENERATED.replace('RemoveField(', 'AddField(').replace(
                    "name='shown',", "name='shown', field=models.CharField(max_length=8, default='x'),")
                .replace("name='note'", "name='other'"))
            other = self._play(typed, state.clone()).apps.get_model('zz_97', 'Item')
            self.assertEqual(['true', 'false'], list(other.objects.order_by('pk').values_list('shown', flat=True)))
            other.objects.create(shown='a word')
            transaction.set_rollback(True)

        # Dropped after the restart — and everything can be undone: a twin is removed backwards.
        dropped = migrations.Migration('0003_drop', 'zz_97')
        dropped.operations = [DropRetiredColumns('item', {'shown': models.BooleanField(default=True)})]
        with self.assertRaises(ValueError):                      # a column a model still declares
            self._play(dropped, start.clone())
        self._play(dropped, state.clone())
        self.assertEqual(['id', 'note'], self._columns())
        self._play(dropped, state.clone(), back=True)
        self._play(second, start.clone(), back=True)
        self.assertEqual(['id', 'shown'], self._columns())
        self._play(initial, ProjectState(), back=True)
        self.assertNotIn('zz_97_item', connection.introspection.table_names())

    def test_a_foreign_key_column_is_dropped_and_given_back(self):
        """A retired FOREIGN KEY names its target as a string (`'auth.User'`) : the operation resolves
        it in the migration state (seen on 2026-12-09, `common/0067`, the first key retired)."""
        from django.db import connection, migrations, models
        from django.db.migrations.state import ProjectState

        from wama.common.utils.column_retirement import DetachField, DropRetiredColumns
        key = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
        base = ProjectState.from_apps(__import__('django.apps', fromlist=['apps']).apps)
        initial = migrations.Migration('0001_initial', 'zz_97')
        initial.operations = [migrations.CreateModel('Item', [
            ('id', models.AutoField(primary_key=True)), ('owner', key.clone())])]
        start = self._play(initial, base.clone())
        detached = migrations.Migration('0002_detach', 'zz_97')
        detached.operations = [DetachField(model_name='item', name='owner')]
        state = self._play(detached, start.clone())
        dropped = migrations.Migration('0003_drop', 'zz_97')
        dropped.operations = [DropRetiredColumns('item', {'owner': key.clone()})]
        self._play(dropped, state.clone())
        self.assertEqual(['id'], self._columns())
        self._play(dropped, state.clone(), back=True)
        self.assertEqual(['id', 'owner_id'], self._columns())
        self._play(detached, start.clone(), back=True)
        self._play(initial, base.clone(), back=True)
        self.assertNotIn('zz_97_item', connection.introspection.table_names())

    def test_a_migration_that_removes_nothing_is_left_as_it_is(self):
        source = self.GENERATED.replace('RemoveField(', 'AlterField(').replace(
            "name='shown',", "name='shown', field=models.BooleanField(default=True),")
        self.assertEqual(([], source), self._written(source)[1:])


class DeclaredGlueHolesTest(SimpleTestCase):
    """The generated `tasks.py` carries a marked GLUE HOLE for every function another declaration
    names by string in the app's task module — the ingest `derive`, each process `eta` and
    `result` — and the declarations the generators write follow it when the source kept its tasks
    in `workers.py`, which the generated file replaces."""

    @staticmethod
    def _functions(src):
        return {n.name: ast.get_source_segment(src, n) for n in ast.parse(src).body
                if isinstance(n, ast.FunctionDef)}

    def test_each_declared_function_is_a_marked_hole(self):
        from wama.common.manifests.ingest import extract
        src, reason = render_tasks(extract('app', 'converter'))
        self.assertIsNotNone(src, reason)
        functions = self._functions(src)
        for name in ('_derive_media_type', 'convert_eta', 'enhance_eta'):
            with self.subTest(name=name):
                self.assertIn(name, functions)
                self.assertIn('TROU DE GLU', functions[name])
                self.assertIn('NotImplementedError', functions[name])
        self.assertIn('(inst, path, fname)', functions['_derive_media_type'])
        # The hole is the one the `glue` gesture fills, by name.
        filled = cmd_sandbox.replace_glue_hole(
            src, '_derive_media_type', 'def _derive_media_type(inst, path, fname):\n    return []\n')
        self.assertNotIn('TROU DE GLU', self._functions(filled)['_derive_media_type'])

    def test_each_hole_points_to_the_caller_whose_docstring_is_its_contract(self):
        # The contract is not copied into the hole: it lives with its caller. A pointer that no
        # longer resolves would send the glue writer nowhere.
        from pydoc import locate         # a dotted path down to a method, unlike import_string
        from wama.common.manifests.codegen.tasks_gen import _DECLARED_GLUE
        from wama.common.manifests.ingest import extract
        src, _ = render_tasks(extract('app', 'converter'))
        functions = self._functions(src)
        for role, (_, _, caller) in _DECLARED_GLUE.items():
            with self.subTest(role=role):
                self.assertTrue(callable(locate(caller)), caller)
                self.assertTrue((locate(caller).__doc__ or '').strip())
        self.assertIn('source_ingest.ensure_local_input', functions['_derive_media_type'])
        self.assertIn('process_runs.process_eta', functions['convert_eta'])

    def test_a_manifest_declaring_nothing_gets_no_extra_function(self):
        src, _ = render_tasks(_manifeste())
        self.assertEqual({'traiter_item', '_process_traiter_item'}, set(self._functions(src)))

    def test_a_declaration_into_workers_follows_the_generated_tasks(self):
        from wama.common.manifests.codegen.function_specs_gen import render_function_specs
        from wama.common.manifests.codegen.models_gen import render_models
        from wama.common.manifests.ingest import extract
        manifest = extract('app', 'describer')
        self.assertIn('_derive_detected_type', self._functions(render_tasks(manifest)[0]))
        models, _ = render_models(manifest)
        self.assertIn("'wama.describer.tasks._derive_detected_type'", models)
        specs, _ = render_function_specs(manifest)
        self.assertIn("eta='describer.tasks:transcribe_eta'", specs)
        self.assertNotIn('describer.workers', models + specs)
        # Counter-check: a declaration into another module is left as it is.
        from wama.common.manifests.codegen.tasks_gen import generated_task_path
        self.assertEqual('describer.function_specs:transcript_text',
                         generated_task_path(manifest, 'describer.function_specs:transcript_text'))


class TwinGridReadsWhatIsInjectedTest(SimpleTestCase):
    """La grille doit noter une jumelle sur ce qu'elle EST, pas sur ce que le contrôle lit.

    MESURÉ le 2026-09-26 (question de Fabien : faire entrer le bac à sable dans la grille pour
    qu'un modérateur puisse juger une app candidate). `describer_01` sortait à **75 %** contre
    **99 %** pour sa source ; sur ses 20 rouges, QUATRE étaient FAUX — le contrôle lisait le
    TEXTE d'un registre pendant que le bac à sable injecte la jumelle dans ce même registre au
    RUNTIME (`inject_sandbox_catalog`, `inject_sandbox_access`, `get_app_modes`).
    *Une grille qui reproche une déclaration qu'on a ment au modérateur qui la lit.*

    ⚠ ET LA CONTRE-ÉPREUVE COMPTE AUTANT : le repli ne doit PAS s'étendre à ce que le bac à
    sable ne sert pas. Décision de Fabien du 2026-10-06 (« oui, injecter ») : la découverte des
    modèles est désormais servie (la jumelle lit le catalogue de sa source — repli légitime) ;
    `TRIAD_SPECS` et `GENERIC_APPS` sont INJECTÉS pour de vrai, leurs critères lisent
    l'EXÉCUTION, sans repli. L'outil de création `add_to_<app>` ne l'était pas (rouge mérité)
    jusqu'au 2026-10-29 : il est désormais DÉRIVÉ et servi (`_register_twin_creators`), et son
    critère le lit au registre des outils — toujours sans repli sur la source.
    """

    #: Les fonctions de contrôle qui ne doivent PAS emprunter la déclaration de la source : elles
    #: lisent l'exécution (registres injectés) ou un outil qui n'est pas servi à la jumelle.
    SANS_REPLI = ('_tool_api_triad', '_tool_api_item_id', '_triad_specs', '_studio_params')

    def test_a_twin_inherits_the_declaration_of_its_source(self):
        from wama.common.services import conformity_checker as checker
        with patch('wama.common.sandbox.twin_source', return_value='describer'):
            self.assertEqual('describer', checker._declaring_app('describer_01'))

    def test_a_normal_app_answers_for_itself(self):
        from wama.common.services import conformity_checker as checker
        self.assertEqual('describer', checker._declaring_app('describer'))

    def test_the_fallback_stays_out_of_the_registries_the_sandbox_does_not_inject(self):
        """Contre-épreuve de PÉRIMÈTRE : un repli qui déborde ferait verdir un critère sur une
        chose que la jumelle n'expose pas — le contraire du service rendu au modérateur."""
        import re
        from pathlib import Path

        from wama.common.services import conformity_checker as checker
        source = Path(checker.__file__).read_text(encoding='utf-8')
        for name in self.SANS_REPLI:
            body = re.search(rf"^def {name}\b.*?(?=^def |\Z)", source, re.S | re.M)
            self.assertIsNotNone(body, f'{name} introuvable')
            self.assertNotIn('_declaring_app', body.group(0),
                             f"{name} lit un registre que le bac à sable n'injecte pas : "
                             f"le repli y ferait dire à la grille une chose fausse")

    def test_the_four_criteria_that_do_inherit_say_so_in_their_message(self):
        """Le modérateur doit voir que la déclaration est HÉRITÉE, pas propre à la jumelle."""
        import re
        from pathlib import Path

        from wama.common.services import conformity_checker as checker
        source = Path(checker.__file__).read_text(encoding='utf-8')
        for name in ('_catalog_entry', '_access_policy', '_model_discovery', '_model_caps_canonical'):
            body = re.search(rf"^def {name}\b.*?(?=^def |\Z)", source, re.S | re.M).group(0)
            self.assertIn('_declaring_app', body, name)
            self.assertIn('hérité de', body, f'{name} : le message doit dire que c\'est hérité')

    def test_an_app_born_from_a_manifest_is_read_on_what_the_sandbox_serves_it(self):
        """Une app NÉE D'UN MANIFESTE n'a pas de source dont lire le texte : sa fiche et son accès
        sont calculés à sa naissance et INJECTÉS au démarrage. Mesuré le 2026-11-06 :
        `catalog_entry`, `filemanager_import` et `access_policy` étaient rouges sur le Writer et le
        Translator, qui les ont. Contre-épreuve : une jumelle garde la lecture de sa source, et une
        fiche servie incomplète est dite."""
        from wama.common.services import conformity_checker as checker
        born = {'label': 'Writer ⚠ BAC À SABLE', 'sandbox': True, 'generated_from': '',
                'from_manifest': 'manifests/app_drafts/writer.json',
                'input_types': ['document'], 'output_types': ['document'],
                'input_extensions': ['.pdf']}
        twin = {'label': 'Describer ⚠ BAC À SABLE', 'sandbox': True, 'generated_from': 'describer'}
        catalog = {'writer_99': born, 'describer_99': twin,
                   'writer_98': {**born, 'input_extensions': []}}
        access = {'writer_99': {'roles': ['ingenierie'], 'min_tier': 'developpeur'}}
        f = checker._AppFiles('writer_99')
        with patch('wama.common.app_registry.APP_CATALOG', catalog), \
             patch('wama.accounts.permissions.DEFAULT_APP_ACCESS', access):
            self.assertIs(checker._born_catalog_entry('describer_99'), None, 'a twin has a source')
            self.assertIs(checker._catalog_entry(f)[0], True)
            self.assertIs(checker._access_policy(f)[0], True)
            self.assertIs(checker._filemanager_import(f)[0], True)
            state, why = checker._catalog_entry(checker._AppFiles('writer_98'))
            self.assertEqual('partial', state)
            self.assertIn('input_extensions', why)
            self.assertIs(checker._access_policy(checker._AppFiles('writer_98'))[0], False)

    def test_the_creator_of_an_app_born_from_a_manifest_is_read_where_it_is_served(self):
        """`add_to_<app>` d'une app née d'un manifeste — de TOUTE app depuis le 2026-11-26 — est
        DÉRIVÉ de la vue de dépôt de sa card (`tool_api._card_creator`) : ni `def` de niveau module,
        ni `__wrapped__`. Le critère lit ce qui est servi ; contre-épreuve : un outil quelconque qui
        ne rend pas `item_id` reste rouge."""
        from wama import tool_api
        from wama.common.services import conformity_checker as checker
        born = tool_api._card_creator('writer_99')

        def other(user, **kwargs):
            return {'id': 1}

        for fn, expected in ((born, True), (other, False)):
            with self.subTest(expected=expected), \
                 patch.dict(tool_api.TOOL_REGISTRY, {'add_to_writer_99': fn}):
                self.assertIs(checker._tool_api_item_id(checker._AppFiles('writer_99'))[0], expected)


class TwinRegistriesInjectedTest(SimpleTestCase):
    """`sandbox.inject_sandbox_registry` (décision de Fabien, 2026-10-06) : une jumelle reçoit la
    déclaration de sa source, chemins re-ciblés sur SON paquet — et seulement ce qui peut tourner."""

    def _inject(self, registry, *, labels=None, runnable=None, files=('tasks.py',),
                resolves=lambda dotted: True, source='converter'):
        from wama.common import sandbox
        twin = f'{source}_01'
        labels = (twin,) if labels is None else labels
        entries = [{'label': twin, 'generated_from': source}]

        def exists(path):
            return Path(path).name in files and twin in str(path)
        with patch.object(sandbox, 'load_registry', return_value=entries), \
                patch.object(sandbox, 'sandbox_labels', return_value=list(labels)), \
                patch.object(sandbox, 'resolves', resolves), \
                patch.object(sandbox.Path, 'exists', lambda self: exists(self)):
            sandbox.inject_sandbox_registry(registry, runnable=runnable)
        return registry

    def test_a_path_the_twin_does_not_define_keeps_the_declaration_out(self):
        """The triad names launch functions of the app's VIEWS (2026-10-12) : a twin whose views
        were regenerated may lack them — injected anyway, the tool would raise on its first call
        and the grid would count it green."""
        reg = self._inject({'converter': {'model': 'wama.converter.models.Job',
                                          'task_for': 'wama.converter.views._task_for'}},
                           resolves=lambda dotted: not dotted.endswith('._task_for'))
        self.assertNotIn('converter_01', reg)

    def test_resolves_reads_the_disk_without_importing(self):
        from wama.common import sandbox
        self.assertTrue(sandbox.resolves('wama.common.sandbox'))                 # a module
        self.assertTrue(sandbox.resolves('wama.common.sandbox.resolves'))        # a function
        self.assertTrue(sandbox.resolves('wama.common.sandbox.REGISTRY_PATH'))   # an assignment
        self.assertTrue(sandbox.resolves('wama.common.sandbox.Path'))            # an import
        self.assertFalse(sandbox.resolves('wama.common.sandbox.no_such_name'))
        self.assertFalse(sandbox.resolves('wama.no_such_package.views._task_for'))

    def test_a_twin_gets_its_source_declaration_retargeted_on_its_own_package(self):
        reg = self._inject({'converter': {'model': 'wama.converter.models.Job',
                                          'task': 'wama.converter.tasks.convert',
                                          'status_fields': {'id': 'id'}}})
        self.assertEqual('wama.converter_01.models.Job', reg['converter_01']['model'])
        self.assertEqual('wama.converter_01.tasks.convert', reg['converter_01']['task'])
        self.assertEqual({'id': 'id'}, reg['converter_01']['status_fields'], 'non-paths untouched')
        self.assertEqual('wama.converter.models.Job', reg['converter']['model'], 'source untouched')

    def test_a_twin_gets_the_entries_of_its_source_domain_surfaces(self):
        """A domain with its own element model has its own KEY (`enhancer.audio`) : the twin
        carries the same models, so it gets that entry too, under its own key (2026-11-25 —
        `enhancer_01`'s audio had neither start nor status at the assistant). The pairs are read
        from the domains the SOURCE declares (D1, 2026-12-14) : an app without such a domain has
        none — it was a pair per route prefix of the whole park, whatever the app."""
        from wama.common.sandbox import surface_pairs
        self.assertEqual([('enhancer.audio', 'enhancer_01.audio')],
                         surface_pairs('enhancer', 'enhancer_01'))
        self.assertEqual([], surface_pairs('converter', 'converter_01'))
        source, twin = surface_pairs('enhancer', 'enhancer_01')[0]
        reg = self._inject({'enhancer': {'model': 'wama.enhancer.models.Enhancement'},
                            source: {'model': 'wama.enhancer.models.AudioEnhancement'}},
                           source='enhancer')
        self.assertEqual('wama.enhancer_01.models.AudioEnhancement', reg[twin]['model'])
        self.assertEqual('wama.enhancer.models.AudioEnhancement', reg[source]['model'],
                         'source untouched')
        kept_out = self._inject({'enhancer': {'model': 'wama.enhancer.models.Enhancement'},
                                 source: {'model': 'wama.enhancer.models.AudioEnhancement'}},
                                resolves=lambda dotted: not dotted.endswith('.AudioEnhancement'),
                                source='enhancer')
        self.assertNotIn(twin, kept_out, 'what the twin does not define is not injected')

    def test_a_workers_module_follows_the_generated_tasks(self):
        """The generated `tasks.py` REPLACES `workers.py` in a twin (`app_sandbox substitute`)."""
        reg = self._inject({'converter': {'task': 'wama.converter.workers.convert'}})
        self.assertEqual('wama.converter_01.tasks.convert', reg['converter_01']['task'])
        kept = self._inject({'converter': {'task': 'wama.converter.workers.convert'}},
                            files=('workers.py', 'tasks.py'))
        self.assertEqual('wama.converter_01.workers.convert', kept['converter_01']['task'])

    def test_what_cannot_run_is_not_injected(self):
        reg = self._inject({'converter': {'params_module': 'wama.converter.params'}},
                           runnable=lambda label: False)
        self.assertNotIn('converter_01', reg)

    def test_a_twin_without_a_package_is_not_injected(self):
        self.assertNotIn('converter_01', self._inject({'converter': {}}, labels=()))

    def test_the_catalogue_of_a_twin_is_the_catalogue_of_its_source(self):
        from wama.common import sandbox
        with patch.object(sandbox, 'twin_source', return_value='describer'):
            self.assertEqual('describer', sandbox.declaring_app('describer_01'))
        self.assertEqual('describer', sandbox.declaring_app('describer'))

    def test_the_models_of_a_twin_are_those_of_its_source(self):
        """A copied module asks by the label of the TWIN : `transcriber_01` had no engine left the
        day its manager derived them from the models of the app (2026-12-03)."""
        from wama.common import sandbox
        from wama.common.utils.model_declarations import declarations
        source = declarations('transcriber')
        self.assertTrue(source, 'vacuous: the source has no model')
        with patch.object(sandbox, 'twin_source', return_value='transcriber'):
            self.assertIs(source, declarations('transcriber_99'))
        self.assertEqual({}, declarations('transcriber_99'), 'the counter-proof: no such twin')


class TwinStaticFollowsItsSourceTest(SimpleTestCase):
    """No `substitute` target covered `static/` (no JS template) : a twin's JS stayed the copy of
    its creation day — `reader_01` still intercepted the double-click its source had handed to the
    common viewer (2026-10-12). `substitute static` copies it again, the creation's gesture."""

    def test_only_the_static_folder_is_copied_again_with_the_twin_renaming(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            (root / 'app' / 'static' / 'app' / 'js').mkdir(parents=True)
            (root / 'app' / 'static' / 'app' / 'js' / 'index.js').write_text(
                "fetch('/app/text/' + id);", encoding='utf-8')
            (root / 'app' / 'views.py').write_text("x = 'app'\n", encoding='utf-8')
            with patch.object(cmd_sandbox, 'WAMA_DIR', root):
                written = cmd_sandbox._copy_package('app', 'app_01', only='static')
            self.assertEqual([root / 'app_01' / 'static' / 'app_01' / 'js' / 'index.js'], written)
            self.assertIn("'/app/text/'", written[0].read_text(encoding='utf-8'),
                          'the URL path is not a quoted app path : left as written')
            self.assertFalse((root / 'app_01' / 'views.py').exists(), 'nothing outside static/')
            self.assertFalse((root / 'app_01' / 'migrations').exists(), 'no package scaffolding')

    def test_a_twin_born_from_a_manifest_has_no_static_to_follow(self):
        registry = [{'label': 'writer_01', 'generated_from': '', 'from_manifest': 'x.json'}]
        with patch.object(cmd_sandbox, 'load_registry', return_value=registry):
            with self.assertRaisesRegex(CommandError, 'manifeste'):
                cmd_sandbox.Command()._resync_static('writer_01')

    def test_only_the_test_modules_are_copied_again_with_the_twin_renaming(self):
        """The copied tests are the ORACLE of convergence (2026-11-27) : they follow their source,
        like the static — `synthesizer_01` still imported a tool its source had removed."""
        with TemporaryDirectory() as d:
            root = Path(d)
            (root / 'app' / 'static' / 'app').mkdir(parents=True)
            (root / 'app' / 'static' / 'app' / 'index.js').write_text('x', encoding='utf-8')
            (root / 'app' / 'views.py').write_text("x = 'app'\n", encoding='utf-8')
            (root / 'app' / 'tests_creation.py').write_text(
                "from wama.app.views import x\n", encoding='utf-8')
            with patch.object(cmd_sandbox, 'WAMA_DIR', root):
                written = cmd_sandbox._copy_package('app', 'app_01', only='tests')
            self.assertEqual([root / 'app_01' / 'tests_creation.py'], written)
            self.assertIn('wama.app_01.views', written[0].read_text(encoding='utf-8'))
            self.assertFalse((root / 'app_01' / 'views.py').exists(), 'nothing but the tests')
            self.assertFalse((root / 'app_01' / 'static').exists(), 'nothing but the tests')

    def test_a_twin_born_from_a_manifest_has_no_tests_to_follow(self):
        registry = [{'label': 'writer_01', 'generated_from': '', 'from_manifest': 'x.json'}]
        with patch.object(cmd_sandbox, 'load_registry', return_value=registry):
            with self.assertRaisesRegex(CommandError, 'manifeste'):
                cmd_sandbox.Command()._resync_tests('writer_01')

    def test_the_copied_utils_follow_their_source_and_a_retired_copy_goes(self):
        """2026-12-01 : `imager_01/utils/model_config.py` kept the copy of its creation day —
        `get_model_defaults`, retired from the source (`R261`). `substitute utils` copies the
        folder again ; a copy whose source is gone is removed, nothing outside `utils/` moves."""
        with TemporaryDirectory() as d:
            root = Path(d)
            (root / 'app' / 'utils').mkdir(parents=True)
            (root / 'app' / 'utils' / 'model_config.py').write_text(
                "from wama.app.models import X\n", encoding='utf-8')
            (root / 'app_01' / 'utils').mkdir(parents=True)
            (root / 'app_01' / 'utils' / 'retired.py').write_text('old = 1\n', encoding='utf-8')
            (root / 'app_01' / 'views.py').write_text('kept = 1\n', encoding='utf-8')
            registry = [{'label': 'app_01', 'generated_from': 'app'}]
            with patch.object(cmd_sandbox, 'WAMA_DIR', root), \
                    patch.object(cmd_sandbox, 'load_registry', return_value=registry):
                _entry, src, written, orphans = cmd_sandbox.Command()._follow_source(
                    'app_01', 'utils', 'son utils/')
            self.assertEqual(('app', [root / 'app_01' / 'utils' / 'retired.py']), (src, orphans))
            self.assertEqual({root / 'app_01' / 'utils' / 'model_config.py'}, written)
            self.assertIn('wama.app_01.models', next(iter(written)).read_text(encoding='utf-8'))
            self.assertFalse((root / 'app_01' / 'utils' / 'retired.py').exists())
            self.assertEqual('kept = 1\n', (root / 'app_01' / 'views.py').read_text(encoding='utf-8'))

    def test_a_utils_copy_that_breaks_the_twin_gives_back_the_one_before(self):
        """The copied `utils/` is Python the twin imports at start : judged by `manage.py check`
        like a substitution, the copy before given back when it breaks (2026-12-01)."""
        from types import SimpleNamespace
        with TemporaryDirectory() as d:
            root = Path(d)
            (root / 'app' / 'utils').mkdir(parents=True)
            (root / 'app' / 'utils' / 'model_config.py').write_text('new = 2\n', encoding='utf-8')
            (root / 'app' / 'utils' / 'added.py').write_text('added = 1\n', encoding='utf-8')
            (root / 'app_01' / 'utils').mkdir(parents=True)
            (root / 'app_01' / 'utils' / 'model_config.py').write_text('old = 1\n', encoding='utf-8')
            registry = [{'label': 'app_01', 'generated_from': 'app'}]
            saved = []
            with patch.object(cmd_sandbox, 'WAMA_DIR', root), \
                    patch.object(cmd_sandbox, 'load_registry', return_value=registry), \
                    patch.object(cmd_sandbox, '_save_entry', side_effect=saved.append), \
                    patch.object(cmd_sandbox, '_manage',
                                 return_value=SimpleNamespace(returncode=1, stdout='', stderr='boom')):
                with self.assertRaisesRegex(CommandError, 'rendu'):
                    cmd_sandbox.Command()._resync_copied('app_01', 'utils')
            self.assertEqual('old = 1\n', (root / 'app_01' / 'utils' / 'model_config.py')
                             .read_text(encoding='utf-8'))
            self.assertFalse((root / 'app_01' / 'utils' / 'added.py').exists())
            self.assertEqual('revert', saved[-1]['substituted']['utils']['verdict'])


class CopiedGlueFollowsItsSourceTest(SimpleTestCase):
    """2026-12-03 : `enhancer_01/backends/audio_backend.py` and its nightly scenario kept the copy
    of before the audio restoration went through the model, and held two transition names alive.
    The copied glue of a twin is ONE table (`COPIED_GLUE`), one body — a folder or a single file."""

    def test_every_copied_part_follows_its_source_a_folder_or_a_file(self):
        from types import SimpleNamespace
        for part, (name, _what) in cmd_sandbox.COPIED_GLUE.items():
            with self.subTest(part=part), TemporaryDirectory() as d:
                root = Path(d)
                source = root / 'app' / name
                twin = root / 'app_01' / name
                if name.endswith('.py'):
                    (root / 'app').mkdir(parents=True)
                    (root / 'app_01').mkdir(parents=True)
                    source.write_text("from wama.app.models import X\n", encoding='utf-8')
                    twin.write_text('old = 1\n', encoding='utf-8')
                    fresh = twin
                else:
                    source.mkdir(parents=True)
                    twin.mkdir(parents=True)
                    (source / 'route.py').write_text("from wama.app.models import X\n",
                                                     encoding='utf-8')
                    (twin / 'retired.py').write_text('old = 1\n', encoding='utf-8')
                    fresh = twin / 'route.py'
                (root / 'app_01' / 'views.py').write_text('kept = 1\n', encoding='utf-8')
                saved = []
                with patch.object(cmd_sandbox, 'WAMA_DIR', root), \
                        patch.object(cmd_sandbox, 'load_registry',
                                     return_value=[{'label': 'app_01', 'generated_from': 'app'}]), \
                        patch.object(cmd_sandbox, '_save_entry', side_effect=saved.append), \
                        patch.object(cmd_sandbox, '_manage',
                                     return_value=SimpleNamespace(returncode=0, stdout='', stderr='')):
                    command = cmd_sandbox.Command()
                    command.stdout = SimpleNamespace(write=lambda *a, **k: None)
                    command._resync_copied('app_01', part)
                self.assertIn('wama.app_01.models', fresh.read_text(encoding='utf-8'))
                self.assertFalse((twin / 'retired.py').exists() if twin.is_dir() else False)
                self.assertEqual('kept = 1\n',
                                 (root / 'app_01' / 'views.py').read_text(encoding='utf-8'))
                self.assertEqual('ok', saved[-1]['substituted'][part]['verdict'])


class DeadCopiedCardsTest(SimpleTestCase):
    """Generated templates that hold left the COPIED cards on disk, included by nothing — they
    misled any reading of the code (2026-10-12). They go to a witness ; the rest stays."""

    def test_only_a_copied_card_nothing_names_is_dead(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            tpl = root / 'x_01' / 'templates' / 'x_01'
            tpl.mkdir(parents=True)
            (tpl / 'index.html').write_text(
                "{# manifest-gen #}{% include 'x_01/_generic_card.html' %}", encoding='utf-8')
            (tpl / '_generic_card.html').write_text('{# manifest-gen #}<div></div>', encoding='utf-8')
            (tpl / '_item_card.html').write_text('<div>old copy</div>', encoding='utf-8')
            (tpl / '_meta.html').write_text('<span></span>', encoding='utf-8')
            # The COPIED index, kept as a witness, still includes the old card.
            (tpl / 'index.html.temoin').write_text("{% include 'x_01/_item_card.html' %}",
                                                   encoding='utf-8')
            (root / 'x_01' / 'views.py').write_text(
                "render(request, 'x_01/_meta.html')\n", encoding='utf-8')
            # Mentions that serve nothing : a comment, a COPIED test (left out of the suite).
            (root / 'x_01' / 'static').mkdir()
            (root / 'x_01' / 'static' / 'x.js').write_text(
                '// the class changed in `_item_card.html` too', encoding='utf-8')
            (root / 'x_01' / 'tests.py').write_text(
                "TEMPLATE = 'x_01/_item_card.html'\n", encoding='utf-8')
            with patch.object(cmd_sandbox, 'WAMA_DIR', root):
                dead = cmd_sandbox._dead_copied_templates('x_01')
        # A witness, a comment, a copied test name nothing that is served.
        self.assertEqual(['templates/x_01/_item_card.html'], dead)


class BornAppSubstitutionTest(SimpleTestCase):
    """An app born from a manifest is substituted from THAT manifest (2026-10-12 : writer_01 kept
    a card the generator had fixed, and only `remove` + `create` — data lost — regenerated it)."""

    def test_without_its_origin_manifest_it_is_refused(self):
        registry = [{'label': 'ghost_01', 'generated_from': ''}]
        with patch.object(cmd_sandbox, 'load_registry', return_value=registry):
            with self.assertRaisesRegex(CommandError, 'manifeste'):
                cmd_sandbox.Command()._substitute('ghost_01', 'templates')

    def test_its_templates_need_no_views_substitution_first(self):
        """Its views were generated at birth : the views↔templates couple already holds."""
        registry = [{'label': 'ghost_01', 'generated_from': '', 'from_manifest': 'x.json'}]
        with patch.object(cmd_sandbox, 'load_registry', return_value=registry), \
                patch.object(cmd_sandbox, '_born_manifest',
                             side_effect=CommandError('manifest read')) as born:
            with self.assertRaisesRegex(CommandError, 'manifest read'):
                cmd_sandbox.Command()._substitute('ghost_01', 'templates')
        born.assert_called_once()


class TwinRenameCarriesTheSurfacesTest(SimpleTestCase):
    """A twin is a renamed copy: the surfaces its domains derive from the app key
    (`app_modes.surface_name`) are renamed with it. Kept, the twin registered under its SOURCE's
    surface and, in one process, took the place of the real domain (2026-11-17)."""

    def test_every_declared_surface_follows_the_twin_name(self):
        from wama.common.management.commands.app_sandbox import _rename_text
        from wama.common.utils.app_modes import APP_MODES, domain_surface, surface_name
        seen = 0
        for app, decl in sorted(APP_MODES.items()):
            for domain in decl.get('domains', []):
                prefix = domain.get('route_prefix')
                if not prefix:
                    continue
                source = domain_surface(app, domain['id'])
                twin = surface_name(f'{app}_01', prefix)
                for q in ("'", '"'):
                    with self.subTest(app=app, surface=source, quote=q):
                        self.assertEqual(f'x({q}{twin}{q}, {q}{app}_01{q})',
                                         _rename_text(f'x({q}{source}{q}, {q}{app}{q})',
                                                      app, f'{app}_01'))
                seen += 1
        self.assertGreater(seen, 0, 'no domain of the park declares a route prefix')

    def test_a_name_built_on_a_domain_key_follows_and_a_longer_app_name_is_left_alone(self):
        """Since `app.domaine` (D1, 2026-12-14) a name built on a domain key (its progress key)
        STARTS with the app : it follows the twin like the key itself. A longer identifier that
        merely begins with the app's name is another name, left alone."""
        from wama.common.management.commands.app_sandbox import _rename_text
        from wama.common.utils.app_modes import APP_MODES, domain_surface
        seen = 0
        for app, decl in sorted(APP_MODES.items()):
            for domain in decl.get('domains', []):
                if domain.get('route_prefix'):
                    key = domain_surface(app, domain['id'])
                    self.assertEqual(f"'{app}_01.{domain['id']}_progress_'",
                                     _rename_text(f"'{key}_progress_'", app, f'{app}_01'))
                    self.assertEqual(f"'{app}x_progress_'",
                                     _rename_text(f"'{app}x_progress_'", app, f'{app}_01'))
                    seen += 1
        self.assertGreater(seen, 0)


class ABornTwinIsNotACopyTest(SimpleTestCase):
    """`twins_with_copied_views` sets aside of the generic contracts the twins whose views are a frozen
    copy. An app BORN from a manifest has none : its views come from the generator (2026-12-26 — the first
    one never regenerated escaped every contract)."""

    def test_only_a_copied_twin_with_no_generated_views_is_set_aside(self):
        from wama.common import sandbox
        registry = [{'label': 'copied_01'},
                    {'label': 'failed_01', 'substituted': {'views': {'verdict': 'revert'}}},
                    {'label': 'made_01', 'substituted': {'views': {'verdict': 'ok'}}},
                    {'label': 'born_01', 'from_manifest': 'manifests/app_drafts/x.json'},
                    {'label': 'born_02', 'from_manifest': 'manifests/app_drafts/y.json',
                     'substituted': {'views': {'verdict': 'revert'}}}]
        with patch.object(sandbox, 'load_registry', return_value=registry):
            self.assertEqual({'copied_01', 'failed_01'}, sandbox.twins_with_copied_views())
