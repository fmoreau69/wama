"""Un AJOUT n'est pas un LANCEMENT — et le résultat de l'outil doit le dire (2026-09-23).

LE DÉFAUT MESURÉ. Conversation Discord #11 du 22/09 : le modèle appelle `add_to_anonymizer`,
lit `{"status": "queued"}`, annonce « la tâche d'anonymisation a été lancée », puis, au tour
suivant, « terminée avec succès » avec un lien inventé. Mesure du lendemain : l'item 647 est
toujours `queued`, progress 0 — `start_anonymizer` n'a jamais été appelé. Rien dans le
résultat ne distinguait « rangé dans la file » de « en cours ».

CE QUE CES GARDES PROTÈGENT :
  1. un `add_to_<app>` en attente rend `started: False` + le NOM du `start_*` à appeler ;
  2. le rappel est DÉRIVÉ (rôle de l'outil + registre), donc une app portée à la triade
     l'obtient sans qu'on touche au code du relais ;
  3. la garde est dans la DONNÉE (l'état rendu), pas dans une liste d'apps : un ajout qui
     aurait déjà dispatché ne reçoit pas le rappel ;
  4. un résultat en erreur ou un outil hors triade ne sont jamais touchés.
"""
from django.test import TestCase

from wama.tool_api import TOOL_REGISTRY, relay_next_step


class NextStepRelayTest(TestCase):

    def test_a_queued_add_says_what_to_call_next(self):
        # La forme RÉELLE de `add_to_anonymizer` (sa clé propre ET la clé uniforme du contrat) —
        # le rappel lit `item_id` (`items_of_step`, 2026-10-06), plus une liste de clés d'app.
        result = relay_next_step('add_to_anonymizer', {'media_id': 647, 'item_id': 647,
                                                       'status': 'queued', 'name': 'photo.jpg'})
        self.assertIs(False, result['started'])
        self.assertEqual('start_anonymizer', result['next_step'])
        self.assertIn('647', result['next_step_hint'])

    def test_the_start_tool_it_names_really_exists(self):
        """Le rappel ne vaut que s'il nomme un outil APPELABLE — sinon il envoie le modèle
        sur un nom inventé, ce que l'on est précisément en train de corriger."""
        for tool in ('add_to_anonymizer', 'add_to_reader', 'add_to_transcriber'):
            result = relay_next_step(tool, {'item_id': 1, 'status': 'queued'})
            self.assertIn(result['next_step'], TOOL_REGISTRY, f'{tool} → {result}')

    def test_the_common_status_vocabulary_is_what_is_read(self):
        """`add_to_reader` rend `PENDING`, l'anonymizer le littéral hérité `queued`. L'état est
        lu par `normalize_job_status` contre `JOB_STATUS_NOT_STARTED` (domicile commun), donc
        `AWAITING_RESOURCES` compte aussi — sans qu'aucune app ait à le redire."""
        for status in ('PENDING', 'queued', 'AWAITING_RESOURCES'):
            result = relay_next_step('add_to_reader', {'item_id': 12, 'status': status})
            self.assertEqual('start_reader', result.get('next_step'), status)

    def test_an_add_that_already_dispatched_gets_no_reminder(self):
        result = relay_next_step('add_to_anonymizer', {'media_id': 5, 'status': 'RUNNING'})
        self.assertNotIn('next_step', result)

    def test_an_error_a_status_tool_and_a_transverse_tool_are_left_alone(self):
        for tool, payload in (('add_to_anonymizer', {'error': 'format non supporté'}),
                              ('get_anonymizer_status', {'jobs': [], 'status': 'queued'}),
                              ('list_user_files', {'status': 'queued'})):
            self.assertNotIn('next_step', relay_next_step(tool, payload), tool)


class BatchLeftBehindTest(TestCase):
    """2026-12-04, web thread no. 46: two images gathered into a batch, one launched, and « the second
    will follow » said twice — nothing was going to launch it, and nothing in the results said so."""

    def setUp(self):
        from django.contrib.auth.models import User

        from wama.converter.models import ConversionBatch, ConversionJob
        self.user = User.objects.create_user('left_behind', 'left@test.local', 'x')
        self.batch = ConversionBatch.objects.create(user=self.user, total=2, media_type='image')
        self.first, self.second = [
            ConversionJob.objects.create(user=self.user, media_type='image', batch=self.batch,
                                         batch_row_index=row) for row in range(2)]

    def _merge(self):
        return relay_next_step('merge_items_into_batch', {
            'merged': True, 'app': 'converter', 'batch_id': self.batch.pk, 'count': 2})

    def _start(self, item):
        return relay_next_step('start_converter', {'started': True, 'item_id': item.pk},
                               self._start_args(item))

    @staticmethod
    def _start_args(item):
        from wama.tool_api import primary_arg_name
        return {primary_arg_name('start_converter'): item.pk}

    def test_a_merge_names_the_launch_of_the_whole_batch(self):
        result = self._merge()
        self.assertEqual('launch_batch', result['next_step'])
        self.assertIn('launch_batch', TOOL_REGISTRY)
        self.assertEqual([self.first.pk, self.second.pk], result['not_launched'])
        self.assertIn(f'batch_id={self.batch.pk}', result['next_step_hint'])

    def test_launching_one_item_says_its_neighbour_was_never_launched(self):
        type(self.first).objects.filter(pk=self.first.pk).update(status='RUNNING')
        self.assertEqual([self.second.pk], self._start(self.first)['not_launched'])

    def test_a_batch_whose_items_are_all_launched_gets_no_reminder(self):
        for status in ('RUNNING', 'AWAITING_RESOURCES', 'SUCCESS'):
            type(self.first).objects.filter(batch=self.batch).update(status=status)
            self.assertNotIn('not_launched', self._merge(), status)
            self.assertNotIn('not_launched', self._start(self.first), status)
