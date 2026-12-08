"""
Le PLAN d'une card (2026-12-08, `WAMA_QUALITE §10.12.1`) : les réglages FACTEURS, déclarés sur les
deux moitiés (`Param.factor`, `ProcessSpec.factors`) et lus par `services/variation_plan`, sur
TOUTES les apps. Aucun module existant ne gardait ce contrat : il naît ici.
"""
import types
from unittest import mock

from django.test import SimpleTestCase

from wama.common.services import process_pipeline
from wama.common.services.process_pipeline import AppPipeline, ProcessSpec
from wama.common.utils.param_schema import Param, _pget, declared_param_schemas


def _schema(app):
    return [p for schema in ((declared_param_schemas(app) or {}).get('schemas') or {}).values()
            for p in schema]


class FactorReadsBothHalvesTest(SimpleTestCase):
    """La règle, sur une app fictive : un facteur exige le schéma ET un process, dans le domaine de
    la card, dans l'ordre du schéma."""

    def _factors(self, specs, params, item=None):
        from wama.common.services import variation_plan
        from wama.common.utils import app_modes
        # Un process ne se réserve qu'à un domaine que l'app DÉCLARE (`AppPipeline.__init__`).
        with mock.patch.object(app_modes, 'get_domains',
                               return_value=[{'id': 'document'}, {'id': 'score'}]):
            pipeline = AppPipeline('fictive', specs, label='fictive')
        schemas = {'schemas': {'item': params}}
        with mock.patch.object(process_pipeline, 'app_pipeline', return_value=pipeline), \
                mock.patch('wama.common.utils.param_schema.declared_param_schemas',
                           return_value=schemas):
            return variation_plan.factors(item or 'fictive')

    def test_a_factor_is_declared_by_the_schema_and_accepted_by_a_process(self):
        params = [Param('engine', 'select', factor=True), Param('dpi', 'number', factor=True),
                  Param('title', 'text')]
        specs = [ProcessSpec('read', factors=('dpi', 'engine'))]
        self.assertEqual(('engine', 'dpi'), self._factors(specs, params), 'the order of the schema')

    def test_one_half_alone_offers_no_plan(self):
        # Contre-épreuves : le schéma seul, puis le process seul.
        self.assertEqual((), self._factors([ProcessSpec('read')],
                                           [Param('engine', 'select', factor=True)]))
        self.assertEqual((), self._factors([ProcessSpec('read', factors=('engine',))],
                                           [Param('engine', 'select')]))
        # Un process qui accepte un AUTRE facteur n'en fait pas un de celui-ci.
        self.assertEqual(('dpi',), self._factors(
            [ProcessSpec('read', factors=('dpi',))],
            [Param('engine', 'select', factor=True), Param('dpi', 'number', factor=True)]))

    def test_a_card_counts_only_the_processes_of_its_domain(self):
        from wama.common.utils import app_modes
        specs = [ProcessSpec('read', factors=('engine',), domains=('document',))]
        params = [Param('engine', 'select', factor=True)]
        card = types.SimpleNamespace(_meta=types.SimpleNamespace(app_label='fictive'))
        with mock.patch.object(app_modes, 'element_domain_or_first', return_value='document'):
            self.assertEqual(('engine',), self._factors(specs, params, card))
        with mock.patch.object(app_modes, 'element_domain_or_first', return_value='score'):
            self.assertEqual((), self._factors(specs, params, card))
        self.assertEqual(('engine',), self._factors(specs, params), 'an app: every domain')


class FactorsAreDeclaredOnEveryAppTest(SimpleTestCase):
    """Les déclarations RÉELLES, pour toute app (aucun nom d'app ici)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        process_pipeline._load_declarations()

    def test_every_accepted_factor_is_declared_a_factor_by_the_schema(self):
        for app, pipeline in sorted(process_pipeline.APP_PIPELINES.items()):
            declared = {_pget(p, 'name') for p in _schema(app) if _pget(p, 'factor')}
            for spec in pipeline.specs:
                for name in spec.factors or ():
                    with self.subTest(app=app, process=spec.key, setting=name):
                        self.assertIn(name, declared, 'accepted by a process, not a factor of '
                                                      'the schema')

    def test_a_factor_of_the_schema_is_accepted_by_some_process(self):
        # Sinon la déclaration est morte : le schéma promet un plan qu'aucun process ne joue.
        from wama.common.services.variation_plan import factors
        for app in sorted(process_pipeline.APP_PIPELINES):
            for p in _schema(app):
                if _pget(p, 'factor'):
                    with self.subTest(app=app, setting=_pget(p, 'name')):
                        self.assertIn(_pget(p, 'name'), factors(app))

    def test_a_factor_changes_the_measured_result_and_shows_on_the_card(self):
        # UNE déclaration avec l'évaluation : un facteur est un réglage qui fait deux
        # CONFIGURATIONS (`EvaluationSpec.config_params`) ou le choix du modèle (un select du
        # catalogue) ; et il est une PUCE de la card (`chip`), celle qui nomme une configuration
        # (`card_chips.varying_chips_for_items`).
        from wama.common.services.result_evaluation import evaluation_spec
        for app in sorted(process_pipeline.APP_PIPELINES):
            schema = _schema(app)
            spec = evaluation_spec(app)
            measured = set(spec.config_params) if spec else set()
            measured |= {_pget(p, 'name') for p in schema if _pget(p, 'options_source') == 'catalog'}
            for p in schema:
                if not _pget(p, 'factor'):
                    continue
                with self.subTest(app=app, setting=_pget(p, 'name')):
                    self.assertTrue(_pget(p, 'chip'), 'a factor names the configuration on the card')
                    if spec:
                        self.assertIn(_pget(p, 'name'), measured)

    def test_the_declaration_is_exported_only_when_set(self):
        for app, pipeline in sorted(process_pipeline.APP_PIPELINES.items()):
            nodes = {n['id']: n for n in pipeline.graph()['nodes']}
            for spec in pipeline.specs:
                process = (nodes.get(spec.key) or {}).get('process') or {}
                with self.subTest(app=app, process=spec.key):
                    if spec.factors:
                        self.assertEqual(list(spec.factors), process['factors'])
                    else:
                        self.assertNotIn('factors', process)

    def test_an_added_process_carries_no_factor(self):
        self.assertIn('factors', process_pipeline._NOT_ADDABLE)
