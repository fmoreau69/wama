"""La mémoire d'une page (`common/utils/request_memo`, 2026-12-25) : ce qu'elle retient, et surtout ce
qu'elle ne retient PAS — une écriture, une tâche, une absence, une exception."""
import os
import tempfile
from unittest import mock

from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase

from wama.common.middleware import RequestMemoMiddleware
from wama.common.utils import request_memo
from wama.common.utils.request_memo import file_exists, memo_per_page, page_memo


class PageMemoTest(SimpleTestCase):

    def _counted(self):
        asked = []

        @memo_per_page
        def read(key, raises=False):
            asked.append(key)
            if raises:
                raise ValueError(key)
            return [key]
        return read, asked

    def _served(self, method, read):
        def view(request):
            read('a'), read('a'), read('b')
            return HttpResponse('')
        RequestMemoMiddleware(view)(getattr(RequestFactory(), method)('/'))

    def test_a_page_asks_each_question_once_and_the_next_page_asks_again(self):
        read, asked = self._counted()
        self._served('get', read)
        self.assertEqual(['a', 'b'], asked)
        self._served('get', read)
        self.assertEqual(['a', 'b'] * 2, asked)

    def test_a_request_that_writes_and_a_task_read_every_time(self):
        read, asked = self._counted()
        self._served('post', read)
        self.assertEqual(['a', 'a', 'b'], asked)
        read('a')
        self.assertEqual(4, len(asked))

    def test_a_failure_is_not_kept_and_the_memo_closes_after_it(self):
        read, asked = self._counted()
        with self.assertRaises(ValueError), page_memo():
            for _ in range(2):
                with self.assertRaises(ValueError):
                    read('a', raises=True)
            self.assertEqual(2, len(asked))
            read('b', raises=True)
        self.assertIsNone(request_memo._answers.get())

    def test_a_file_seen_is_not_looked_up_again_an_absent_one_always_is(self):
        with tempfile.TemporaryDirectory() as folder, page_memo():
            path = os.path.join(folder, 'result.txt')
            self.assertFalse(file_exists(path))
            open(path, 'w').close()
            self.assertTrue(file_exists(path), 'written by the page itself : seen')
            with mock.patch('os.path.exists', side_effect=AssertionError):
                self.assertTrue(file_exists(path))
            self.assertFalse(file_exists(folder, os.path.isfile), 'a folder is not a file')


class ImplementationLookupTest(SimpleTestCase):

    def test_a_designation_already_found_no_longer_searches_the_disk_for_the_names_that_do_not_exist(self):
        from importlib import import_module

        from wama.common.catalog.function_catalog import resolve_impl
        named = 'common.utils.request_memo:file_exists'
        self.assertIs(file_exists, resolve_impl(named))
        with mock.patch('importlib.import_module', side_effect=import_module) as looked_up:
            self.assertIs(file_exists, resolve_impl(named))
        self.assertEqual([mock.call('wama.common.utils.request_memo')], looked_up.call_args_list)
        with mock.patch.object(request_memo, 'file_exists', 'replaced'):
            self.assertEqual('replaced', resolve_impl(named), 'the object itself is read every time')


class CatalogueIndexQueriesTest(TestCase):
    """L'index du catalogue coûte le même nombre de requêtes, quel que soit le nombre de modèles (902 le 2026-12-25 :
    un champ que `backend_for_model` lit manquait à sa lecture, relu ligne par ligne)."""

    def _queries(self) -> int:
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from wama.common.backends import manager
        manager.invalidate_catalog_index()
        self.addCleanup(manager.invalidate_catalog_index)
        with CaptureQueriesContext(connection) as asked:
            manager._catalog_index()
        return len(asked)

    def test_the_index_costs_the_same_whatever_the_number_of_models(self):
        from wama.model_manager.models import AIModel
        self._queries()                 # le parc de moteurs, lu une fois par processus
        before = self._queries()
        for number in range(3):
            AIModel.objects.create(model_key=f'memo_test:m{number}', name=f'm{number}', source='memo_test',
                                   composition={'runtime': {'engine': 'transformers'}},
                                   capabilities={'task': 'text-generation'})
        self.assertEqual(before, self._queries())
