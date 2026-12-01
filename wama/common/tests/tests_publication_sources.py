"""The publication databases (ROADMAP §33, step M1) — one contract, tested once over every connector.

The samples below are trimmed from the REAL answers of each database, read on 2026-12-01 behind the
university proxy. The network is never touched: `requests.get` is patched.
"""
from __future__ import annotations

import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.test import SimpleTestCase, TestCase

from wama.common import external_sources
from wama.common.publications import registry
from wama.common.publications.base import Publication, PublicationSourceUnavailable, normalize_doi

CROSSREF = {'message': {'items': [{
    'DOI': '10.22215/ETD/2015-11206',
    'title': ['An Eye-Tracking Evaluation of Driver Distraction and Road Signs'],
    'author': [{'given': 'Stephanie', 'family': 'Hurtado', 'ORCID': ''}],
    'issued': {'date-parts': [[2015, 6]]}, 'container-title': [],
    'abstract': '<jats:p>Signs <jats:italic>distract</jats:italic> drivers.</jats:p>',
    'is-referenced-by-count': 0, 'type': 'dissertation',
    'URL': 'https://doi.org/10.22215/etd/2015-11206'}]}}

OPENALEX = {'results': [{
    'id': 'https://openalex.org/W3083705752', 'doi': 'https://doi.org/10.16910/jemr.12.3.5',
    'display_name': 'Eye tracking use in researching driver distraction',
    'publication_year': 2019,
    'authorships': [{'author': {'display_name': 'Tina Cvahte',
                                'orcid': 'https://orcid.org/0000-0003-0493-900X'}}],
    'primary_location': {'landing_page_url': 'https://doi.org/10.16910/jemr.12.3.5', 'pdf_url': None,
                         'source': {'display_name': 'Journal of Eye Movement Research'}},
    'abstract_inverted_index': {'factors': [1], 'Many': [0], 'affect': [2]},
    'cited_by_count': 64, 'open_access': {'oa_url': 'https://doi.org/10.16910/jemr.12.3.5'},
    'type': 'article', 'language': 'en',
    'ids': {'openalex': 'https://openalex.org/W3083705752', 'doi': 'https://doi.org/10.16910/jemr.12.3.5'}}]}

HAL = {'response': {'numFound': 1, 'docs': [{
    'docid': '1599853', 'title_s': ['Four Eyes See More Than Two: Shared Gaze in the Car'],
    'abstract_s': ['Purposeful collaboration of driver and front-seat passenger.'],
    'authFullName_s': ['Sandra Trösterer', 'Magdalena Gärtner'], 'language_s': ['en'],
    'halId_s': 'hal-01599853', 'uri_s': 'https://inria.hal.science/hal-01599853v1',
    'docType_s': 'COMM', 'doiId_s': '10.1007/978-3-319-22668-2_26', 'producedDateY_i': 2015,
    'fileMain_s': 'https://inria.hal.science/hal-01599853/document'}]}}

ARXIV = """<?xml version='1.0' encoding='UTF-8'?>
<feed xmlns:arxiv="http://arxiv.org/schemas/atom" xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2403.03312v2</id>
    <title>Beyond the Dashboard: Investigating Distracted
      Driver Communication Preferences for ADAS</title>
    <link href="https://arxiv.org/abs/2403.03312v2" rel="alternate" type="text/html"/>
    <link href="https://arxiv.org/pdf/2403.03312v2" rel="related" type="application/pdf" title="pdf"/>
    <summary>Distracted driving is a major cause of road fatalities.</summary>
    <published>2024-03-05T20:32:10Z</published>
    <author><name>Aamir Hasan</name></author>
    <author><name>Katherine Driggs-Campbell</name></author>
  </entry>
</feed>"""

SAMPLES = {'crossref': CROSSREF, 'openalex': OPENALEX, 'hal': HAL, 'arxiv': ARXIV}

#: Declared databases that have no connector YET — a list that can only shrink (`AGENTS.md`,
#: « un écart non tranché se LISTE ») : each one gets its connector in step M1 or M2.
DECLARED_GAPS = {'semantic_scholar', 'europe_pmc', 'opencitations'}


class _Answer:
    def __init__(self, body, status=200):
        self.status_code, self.headers = status, {}
        self._body = body

    def json(self):
        if isinstance(self._body, str):
            raise ValueError('not JSON')
        return self._body

    @property
    def text(self):
        return self._body if isinstance(self._body, str) else json.dumps(self._body)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f'HTTP {self.status_code}')


def _search(slug, answer=None, **kwargs):
    """`slug`'s connector run on its sample; returns (publications, params sent)."""
    connector = registry._CONNECTORS[slug](**kwargs)
    with mock.patch('requests.get', return_value=answer or _Answer(SAMPLES[slug])) as get, \
            mock.patch('wama.common.services.source_quota.wait_for_room', return_value=True):
        found = connector.search('driver distraction', 5, year_from=2010, year_to=2024)
    return found, get.call_args.kwargs.get('params') or {}


class ContractTest(SimpleTestCase):
    """What every connector owes, whatever its database."""

    def setUp(self):
        cache.clear()

    def test_every_connector_is_a_declared_publication_source(self):
        for slug in registry.connector_slugs():
            with self.subTest(source=slug):
                self.assertEqual('publications', external_sources.get(slug).kind)

    def test_a_declared_database_without_connector_is_a_listed_gap(self):
        declared = {s.key for s in external_sources.SOURCES if s.kind == 'publications'}
        self.assertEqual(declared - set(registry.connector_slugs()), DECLARED_GAPS)

    def test_every_connector_turns_its_real_answer_into_records(self):
        for slug in registry.connector_slugs():
            with self.subTest(source=slug):
                found, _params = _search(slug)
                self.assertEqual(1, len(found))
                pub = found[0]
                self.assertIsInstance(pub, Publication)
                self.assertEqual(slug, pub.source)
                self.assertTrue(pub.title and pub.source_id and pub.url)
                self.assertIsInstance(pub.year, int)
                self.assertTrue(pub.authors and pub.authors[0]['name'])
                self.assertEqual(pub.doi, normalize_doi(pub.doi))

    def test_each_connector_reads_its_database_shapes(self):
        crossref, _ = _search('crossref')
        self.assertEqual('10.22215/etd/2015-11206', crossref[0].doi, 'DOI lower-cased')
        self.assertEqual('Signs distract drivers.', crossref[0].abstract, 'JATS tags removed')
        openalex, _ = _search('openalex')
        self.assertEqual('Many factors affect', openalex[0].abstract, 'inverted index rebuilt')
        self.assertEqual('0000-0003-0493-900X', openalex[0].authors[0]['orcid'])
        self.assertEqual('W3083705752', openalex[0].ids['openalex'])
        hal, _ = _search('hal')
        self.assertEqual('hal-01599853', hal[0].ids['hal'])
        arxiv, params = _search('arxiv')
        self.assertEqual('2403.03312', arxiv[0].ids['arxiv'], 'version suffix removed')
        self.assertIn('Distracted Driver Communication', arxiv[0].title, 'blanks folded')
        self.assertIn('submittedDate:[201001010000 TO 202412312359]', params['search_query'])

    def test_a_refused_key_is_said_not_returned_as_an_empty_list(self):
        for slug in registry.connector_slugs():
            with self.subTest(source=slug), self.assertRaises(PublicationSourceUnavailable):
                _search(slug, answer=_Answer({}, status=403))

    def test_a_call_without_room_in_the_rhythm_is_never_sent(self):
        connector = registry._CONNECTORS['arxiv']()
        with mock.patch('wama.common.services.source_quota.wait_for_room', return_value=False), \
                mock.patch('requests.get') as get, self.assertRaises(PublicationSourceUnavailable):
            connector.search('x')
        get.assert_not_called()

    def test_no_declared_address_is_written_in_a_connector(self):
        """The address comes from the registry (`base_url`), the guard of `tests_external_sources`
        would see it; here, the declared base is what the call goes to."""
        _found, _params = _search('hal')
        with mock.patch('requests.get', return_value=_Answer(HAL)) as get, \
                mock.patch('wama.common.services.source_quota.wait_for_room', return_value=True):
            registry._CONNECTORS['hal']().search('x')
        self.assertTrue(get.call_args.args[0].startswith(external_sources.base_url('hal')))


class KeysTest(SimpleTestCase):
    """The key that goes out is the one the RULE gives — D11 for Crossref's contact address."""

    def test_the_crossref_contact_goes_as_mailto_only_when_given(self):
        _found, params = _search('crossref', api_key='me@lab.example')
        self.assertEqual('me@lab.example', params['mailto'])
        _found, params = _search('crossref')
        self.assertNotIn('mailto', params)

    def test_the_openalex_key_goes_as_api_key_only_when_given(self):
        _found, params = _search('openalex', api_key='k-123')
        self.assertEqual('k-123', params['api_key'])
        _found, params = _search('openalex')
        self.assertNotIn('api_key', params)


class AccountKeysTest(TestCase):

    def test_the_account_email_is_never_sent_as_the_crossref_contact(self):
        """D11 (Fabien): the contact address is the one the person POSED, never their account's."""
        from wama.accounts.models import UserApiKey
        user = get_user_model().objects.create_user('pub_contact', email='account@lab.example',
                                                    password='x')
        self.assertEqual('', registry.connector_for('crossref', user).api_key)
        UserApiKey.objects.create(user=user, source='crossref', api_key='posed@lab.example')
        connector = registry.connector_for('crossref', user)
        self.assertEqual('posed@lab.example', connector.api_key)
        self.assertEqual(f'user:{user.pk}', connector.scope, 'Crossref counts per address')


def _pub(source, doi='', title='T', abstract='', rank=0):
    return Publication(source=source, source_id=f'{source}-{rank}', title=title, doi=doi,
                       abstract=abstract, ids={'doi': doi} if doi else {})


class MergeTest(SimpleTestCase):

    def test_one_doi_is_one_work_completed_by_the_other_database(self):
        merged = registry.merge([[_pub('openalex', '10.1/a')],
                                 [_pub('crossref', '10.1/a', abstract='Text.')]], 10)
        self.assertEqual(1, len(merged))
        self.assertEqual(['openalex', 'crossref'], merged[0]['found_in'])
        self.assertEqual('Text.', merged[0]['abstract'])

    def test_the_lists_interleave_and_the_limit_holds(self):
        merged = registry.merge([[_pub('openalex', rank=i) for i in range(3)],
                                 [_pub('hal', rank=i) for i in range(3)]], 4)
        self.assertEqual(['openalex', 'hal', 'openalex', 'hal'], [m['source'] for m in merged])

    def test_records_without_doi_are_never_merged_here(self):
        """Same title, no DOI: matching them is step M2 (fuzzy titles), not an identity."""
        merged = registry.merge([[_pub('hal', title='Same')], [_pub('arxiv', title='Same')]], 10)
        self.assertEqual(2, len(merged))


class SearchTest(SimpleTestCase):

    def setUp(self):
        cache.clear()

    def _run(self, failing=()):
        def fake(slug):
            def search(self, query, max_results=10, **kw):
                if slug in failing:
                    raise PublicationSourceUnavailable(f'{slug} refused')
                return [_pub(slug, f'10.9/{slug}')]
            return search
        patches = [mock.patch.object(registry._CONNECTORS[s], 'search', fake(s))
                   for s in registry.connector_slugs()]
        for p in patches:
            p.start()
        try:
            return registry.search(None, 'q')
        finally:
            for p in patches:
                p.stop()

    def test_a_failing_database_is_said_and_the_others_answer(self):
        found = self._run(failing=('arxiv',))
        self.assertEqual({'error': 'arxiv refused'}, found['sources']['arxiv'])
        self.assertEqual(len(registry.connector_slugs()) - 1, found['count'])

    def test_an_unknown_database_is_said(self):
        with mock.patch.object(registry, 'connector_for'):
            found = registry.search(None, 'q', sources=['scopus'])
        self.assertIn('error', found['sources']['scopus'])
        self.assertEqual(0, found['count'])


class ToolTest(SimpleTestCase):

    def test_the_tool_turns_an_anonymous_visitor_away(self):
        from wama.tool_api import TOOL_REGISTRY
        answer = TOOL_REGISTRY['search_publications'](AnonymousUser(), 'x')
        self.assertIn('identifi', answer['error'])

    def test_the_tool_is_a_reading_a_sub_agent_receives(self):
        """The bibliographer of the council gets it without wiring (`WAMA_HARNESS §7.4`)."""
        from wama.tool_api import effect_of, sub_agent_tools
        self.assertEqual('read', effect_of('search_publications')['effect'])
        self.assertIn('search_publications', sub_agent_tools())
