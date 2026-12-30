"""La PROVENANCE des éléments de chaque registre — étape 1 du chantier `ROADMAP §29`.

Deux axes de droits, à ne pas confondre : « qui a le DROIT » (`accounts.permissions.accessible`,
famille par famille dans `KIND_DECISION`) et « à QUI c'est » (propriétaire et portée,
`ScopedVisibility`). Ce fichier tient le second pour le CATALOGUE : chaque registre dit où vit la
provenance de ses éléments, et une capacité nouvelle ne peut pas entrer sans le dire.

Aucune décision d'accès ne change ici : on DÉCLARE et on MESURE. Les familles qui attendent leur
porteur sont nommées dans un budget qui ne peut que descendre — porter une famille (§29, étapes
2 à 5) la retire du budget dans le même commit.

⚠ À ne pas confondre avec `tests_provenance` : la provenance d'un FICHIER d'entrée (lien source ⟷
copie de travail, `MEDIA_STORAGE_TIERING §8.7`), une autre notion qui porte le même mot.
"""
from django.apps import apps
from django.test import SimpleTestCase, TestCase

from wama.accounts.permissions import KIND_DECISION
from wama.common.models import ScopedVisibility, owner_field_of
from wama.common.registries import (CARRIED, DERIVED, MANIFEST_MODEL, PROVENANCES, REGISTRIES,
                                    TO_CARRY, Registry,
                                    overview, register)

#: Les registres dont les éléments d'utilisateurs n'ont pas encore de porteur, mesuré le
#: 2026-10-18. Ne peut que DESCENDRE : y ajouter une clé, c'est faire entrer une capacité sans
#: dire à qui sont ses éléments ; en garder une qui ne l'est plus, c'est laisser une marge.
#: `models` en est sorti à l'étape 3 (même jour) : `AIModel` porte propriétaire et portée.
#: `skills` le 2026-10-20 : un skill d'utilisateur a sa ligne `PromptSkill`.
TO_CARRY_BUDGET = {'apps', 'libraries', 'ui_bricks'}


def _real_registries():
    """Les registres de WAMA, sans ceux qu'un test pose le temps d'un cas (`_t_…`)."""
    return {k: r for k, r in REGISTRIES.items() if not k.startswith('_t_')}


class ProvenanceIsDeclaredTest(SimpleTestCase):

    def test_every_registry_states_where_its_elements_provenance_lives(self):
        undeclared = sorted(k for k, r in _real_registries().items()
                            if r.provenance not in PROVENANCES)
        self.assertEqual(undeclared, [],
                         f"registre(s) sans provenance déclarée : {undeclared} — dire à QUI sont "
                         f"leurs éléments (`registries.PROVENANCES`, ROADMAP §29)")

    def test_a_carried_provenance_names_a_row_that_carries_owner_and_scope(self):
        # `ScopedVisibility`, ou le magasin des manifestes (un jeu de données, 2026-12-05), qui porte
        # les mêmes colonnes, ses portées en CODES : le filtre lit les deux (`scoped_visible_q`), le
        # partage écrit les deux (`models.scope_values`) — et sa famille nomme son kind.
        from wama.common.models import ScopedQuerySet
        from wama.common.registries import MANIFEST_MODEL
        carried = {k: r for k, r in _real_registries().items() if r.provenance in CARRIED}
        self.assertTrue(carried, "aucun registre porté : le test ne mesurerait rien")
        self.assertIn(MANIFEST_MODEL, {r.owner_model for r in carried.values()},
                      "aucune famille portée par le magasin des manifestes : rien à mesurer")
        for key, r in carried.items():
            model = apps.get_model(r.owner_model)
            if issubclass(model, ScopedVisibility):
                continue
            with self.subTest(registry=key):
                for name in ('owner', 'visibility', 'scope_org_unit', 'scope_project'):
                    model._meta.get_field(name)          # lève si la ligne ne le porte pas
                self.assertIsInstance(model._default_manager.all(), ScopedQuerySet)
                self.assertEqual(MANIFEST_MODEL, r.owner_model)
                self.assertTrue(r.manifest_kind)

    def test_the_families_still_to_carry_can_only_shrink(self):
        measured = {k for k, r in _real_registries().items() if r.provenance == TO_CARRY}
        self.assertEqual(
            measured, TO_CARRY_BUDGET,
            f"en trop : {sorted(measured - TO_CARRY_BUDGET)} — une capacité nouvelle déclare son "
            f"porteur ; devenues portées : {sorted(TO_CARRY_BUDGET - measured)} — les retirer du "
            f"budget dans le même commit")

    def test_the_overview_shows_the_provenance(self):
        rows = {r['key']: r for r in overview()}
        self.assertEqual(rows['rag']['provenance_label'], PROVENANCES['owned'])
        self.assertEqual(rows['functions']['owner_model'], 'common.UserFunction')


class ProvenanceMeetsTheAccessDecisionTest(SimpleTestCase):
    """Le lien entre les deux axes : une famille de `KIND_DECISION` = un registre."""

    def test_each_access_family_is_listed_by_exactly_one_registry(self):
        declared = [r.access_kind for r in _real_registries().values() if r.access_kind]
        unknown = sorted(set(declared) - set(KIND_DECISION))
        self.assertEqual(unknown, [], f"famille(s) absente(s) de KIND_DECISION : {unknown}")
        twice = sorted({k for k in declared if declared.count(k) > 1})
        self.assertEqual(twice, [], f"famille(s) listée(s) par plusieurs registres : {twice}")
        self.assertEqual(sorted(set(KIND_DECISION) - set(declared)), [],
                         "famille d'accès sans registre qui en liste les éléments")

    def test_a_family_decided_by_scoped_visibility_has_carried_elements(self):
        # `rag_scope` est gardé par la portée héritée : son registre doit la porter réellement.
        by_kind = {r.access_kind: r for r in _real_registries().values() if r.access_kind}
        decided = [k for k, d in KIND_DECISION.items() if d == 'ScopedVisibility']
        self.assertTrue(decided, "aucune famille gardée par la portée : le test ne mesurerait rien")
        for kind in decided:
            self.assertIn(by_kind[kind].provenance, CARRIED, kind)

    def test_a_family_decided_by_its_provenance_names_the_row_and_its_key(self):
        # `accessible()` lit l'élément sur la ligne que son registre déclare : sans elle, la
        # décision ne saurait où chercher (`permissions._provenance_accessible`).
        by_kind = {r.access_kind: r for r in _real_registries().values() if r.access_kind}
        decided = [k for k, d in KIND_DECISION.items() if d == 'provenance']
        self.assertTrue(decided, "aucune famille décidée par la provenance : rien à mesurer")
        for kind in decided:
            r = by_kind[kind]
            self.assertIn(r.provenance, CARRIED, kind)
            model = apps.get_model(r.owner_model)
            self.assertTrue(issubclass(model, ScopedVisibility), kind)
            model._meta.get_field(r.owner_key)      # lève si le champ n'existe pas
            model._meta.get_field('owner')          # le filtre des catalogues lit `owner`


class ModalSharedFamiliesTest(SimpleTestCase):
    """Une famille qui se partage par la modale commune SANS être des cards (`share_modes`,
    2026-12-01 : un document du RAG) : la route de la modale la vise par la clé de son registre et
    une ligne de son `owner_model`. Le contrat se lit sur les DÉCLARATIONS, pour toute famille."""

    def test_a_modal_shared_family_has_owned_rows_a_page_and_a_surface_of_its_own(self):
        from django.urls import reverse
        from wama.common.services.sharing import PORTEES, SHARE_MODES
        from wama.common.utils.preview_registry import PreviewRegistry
        shared = {k: r for k, r in _real_registries().items() if r.share_modes}
        self.assertTrue(shared, "aucune famille partagée par la modale : le test ne mesurerait rien")
        for key, r in shared.items():
            model = apps.get_model(r.owner_model)
            # `ScopedVisibility`, ou le magasin des manifestes, qui porte ses portées en codes.
            self.assertTrue(issubclass(model, ScopedVisibility) or r.owner_model == MANIFEST_MODEL, key)
            # Son propriétaire, `user` ou `owner` (`owner_field_of`, D1 du 2026-12-07).
            self.assertEqual(model._meta.get_field(owner_field_of(model)).related_model._meta.label,
                             'auth.User', f"{key} : la modale ne partage que ce qu'un compte possède")
            self.assertTrue(reverse(r.url_name), key)
            self.assertNotIn(key, PreviewRegistry.list_registered(),
                             f"{key} : la surface heurte une surface de file, la modale viserait l'autre")
            self.assertLessEqual(set(r.share_modes), {m['key'] for m in SHARE_MODES}, key)
            self.assertLessEqual(set(r.share_scopes), set(PORTEES), key)

    def test_a_family_whose_author_shares_goes_through_the_common_modal(self):
        """D1 (2026-12-07, `WAMA_COLLABORATION §4.8`) : UN geste de partage — une famille dont le
        module de gestes partage (`share`) se partage aussi par la modale (`share_modes`), partage à
        une personne compris ; sa page ne pose plus une liste de portées à côté."""
        import importlib
        carried = {k: r for k, r in _real_registries().items() if r.gestures}
        self.assertTrue(carried, "aucune famille ne porte de gestes : le test ne mesurerait rien")
        for key, r in carried.items():
            if hasattr(importlib.import_module(r.gestures), 'share'):
                self.assertTrue(r.share_modes, f"{key} : son auteur partage hors de la modale commune")

    def test_the_owner_field_is_read_on_the_model(self):
        """`owner_field_of` : `user` pour un élément de travail, `owner` pour un élément de catalogue
        — la règle que lisent le filtre, la modale, le partage à une personne et le retrait."""
        self.assertEqual('user', owner_field_of(apps.get_model('common.RagDocument')))
        self.assertEqual('owner', owner_field_of(apps.get_model('common.PromptSkill')))
        self.assertEqual('owner', owner_field_of(apps.get_model('common.Manifest')))

    def test_register_rejects_modal_sharing_for_a_family_without_owners(self):
        for declared in ({'share_modes': ('read',)}, {'share_needs_acceptance': True}):
            with self.subTest(declared=declared), self.assertRaises(ValueError):
                register(Registry(key='_t_share_system', label='x', nature=DERIVED, source='x',
                                  provenance='system', **declared))
            REGISTRIES.pop('_t_share_system', None)
        # Un drapeau qui borne le partage par la modale, sans `share_modes` : rien ne le lirait.
        with self.assertRaisesRegex(ValueError, 'share_needs_acceptance'):
            register(Registry(key='_t_share_bare', label='x', nature=DERIVED, source='x',
                              provenance='owned', owner_model='common.RagDocument',
                              when_account_closes='follows', share_needs_acceptance=True))
        REGISTRIES.pop('_t_share_bare', None)


class AuthorGesturesTest(SimpleTestCase):
    """The gestures on an author's line (`Registry.gestures`, 2026-12-06) : the module a family
    declares is called by its page's view AND by the assistant (`tool_api.manage_registry_entry`),
    which reads no family by name — the contract is read on the declarations."""

    def test_a_family_with_gestures_names_a_module_that_carries_them(self):
        import importlib
        import inspect
        declared = {k: r for k, r in _real_registries().items() if r.gestures}
        self.assertTrue(declared, "aucune famille ne déclare ses gestes : le test ne mesurerait rien")
        for key, r in declared.items():
            module = importlib.import_module(r.gestures)
            with self.subTest(registry=key):
                self.assertIn(r.provenance, CARRIED)
                # The calls the tool makes, by position : `share(user, pk, scope)`,
                # `delete(user, pk)`, `promote(user, pk)`, `as_dict(row, user)`.
                for name, arity in (('share', 3), ('delete', 2), ('promote', 2), ('as_dict', 2)):
                    function = getattr(module, name, None)
                    self.assertTrue(callable(function), f'{r.gestures}.{name}')
                    positional = [p for p in inspect.signature(function).parameters.values()
                                  if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
                    self.assertEqual(arity, len(positional), f'{r.gestures}.{name}')
                # Its owner, by the common rule (`owner_field_of` : `owner` for a catalogue line,
                # `user` for a work object — a pipeline, 2026-12-08).
                model = apps.get_model(r.owner_model)
                model._meta.get_field(owner_field_of(model))

    def test_every_family_removes_a_row_by_the_common_rule(self):
        """D4 and gap 6 of `WAMA_COLLABORATION §4.8` (2026-12-07) : removing a line goes through
        `ownership.remove_row` — the rule of every family (its author, or an administrator, a system
        line included, except what lives in the repository) and the closing of what aimed at it. A
        family that writes its own rule (`owner_id is None`) or deletes the line itself is caught."""
        import importlib
        import inspect
        for key, r in _real_registries().items():
            if not r.gestures:
                continue
            source = inspect.getsource(importlib.import_module(r.gestures).delete)
            with self.subTest(registry=key):
                self.assertIn('remove_row(', source)
                self.assertNotIn('.delete()', source)
                self.assertNotIn('owner_id', source)

    def test_the_tool_names_no_family(self):
        import inspect

        from wama import tool_api
        body = inspect.getsource(tool_api._registry_entry) + inspect.getsource(tool_api.manage_registry_entry)
        for key, r in _real_registries().items():
            if r.gestures:
                self.assertNotIn(r.gestures, body, key)
                self.assertNotIn(r.owner_model, body, key)


class AuthorGesturesByTheAssistantTest(TestCase):
    """The assistant's tool on EVERY family that states its gestures : a line it cannot reach is an
    ERROR said to the user, never an exception — the contract the tool relies on (`.status`)."""

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model
        cls.user = get_user_model().objects.create_user('gestures_reader', password='x')

    def test_a_line_out_of_reach_is_answered_by_every_family(self):
        import importlib

        from wama import tool_api
        for key, r in _real_registries().items():
            if not r.gestures:
                continue
            module = importlib.import_module(r.gestures)
            for action in ('share', 'delete', 'promote'):
                with self.subTest(registry=key, action=action):
                    args = (self.user, -1, 'public') if action == 'share' else (self.user, -1)
                    with self.assertRaises(Exception) as caught:
                        getattr(module, action)(*args)
                    self.assertTrue(hasattr(caught.exception, 'status'), repr(caught.exception))
                    answer = tool_api.manage_registry_entry(self.user, key, '_no_such_entry', action)
                    self.assertIn('error', answer)
                    self.assertFalse(tool_api.needs_approval(
                        'manage_registry_entry',
                        {'registry': key, 'entry': '_no_such_entry', 'action': action}, self.user))

    def test_no_page_decides_and_an_administrator_removes_a_system_line_here_too(self):
        """Universal gestures (Fabien, 2026-12-13) : the tool reads no page right — what the account
        sees and the rules of the element decide, as on the page. Until then it checked the page of
        the registry and left the system lines out : an administrator removed one from the page
        (D4), never through the assistant ; an ordinary account is still refused by the element."""
        from unittest import mock

        from django.contrib.auth import get_user_model
        from django.db import IntegrityError, transaction

        from wama import tool_api
        from wama.accounts.models import UserProfile
        from wama.common.registries import family_rows
        admin = get_user_model().objects.create_user('gestures_admin', password='x')
        UserProfile.objects.update_or_create(user=admin, defaults={'account_tier': 'admin'})
        admin = get_user_model().objects.get(pk=admin.pk)
        exercised = []
        for key, r in _real_registries().items():
            if not r.gestures:
                continue
            model = family_rows(r).model
            values = {owner_field_of(model): None, r.owner_key: f'_zz_system_{key}'}
            if r.owner_model == MANIFEST_MODEL:
                values['manifest_kind'] = r.manifest_kind
            try:
                with transaction.atomic():
                    row = model.objects.create(**values)
            except (IntegrityError, TypeError, ValueError):
                continue                    # a family whose line needs more than its key
            with self.subTest(registry=key), mock.patch('wama.accounts.permissions.refused_app',
                                                        return_value='registries') as refused:
                answer = tool_api.manage_registry_entry(self.user, key, row_key := values[r.owner_key],
                                                        'delete')
                self.assertIn('error', answer, 'an ordinary account does not remove a system line')
                self.assertTrue(model.objects.filter(pk=row.pk).exists())
                answer = tool_api.manage_registry_entry(admin, key, row_key, 'delete')
                refused.assert_not_called()
                if 'error' in answer and 'dépôt' in answer['error']:
                    continue                # it lives in the repository, removed by it (D4)
                self.assertTrue(answer.get('done'), answer)
                self.assertFalse(model.objects.filter(pk=row.pk).exists())
                exercised.append(key)
        self.assertTrue(exercised, 'no family could be exercised: the test would measure nothing')

    def test_two_lines_of_the_same_key_are_named_with_their_author(self):
        """Two authors publish a line under the same key: the tool asks for the `pk` and names whose
        each one is. The helper that names them was committed INSIDE the docstring (0245b69ad,
        2026-12-13) — the branch raised NameError, and no test reached it (revérification du
        2026-12-16)."""
        from django.contrib.auth import get_user_model
        from django.db import IntegrityError, transaction

        from wama import tool_api
        from wama.common.registries import family_rows
        authors = [get_user_model().objects.create_user(f'twice_author_{n}', password='x')
                   for n in (1, 2)]
        exercised, skipped = [], {}
        for key, r in _real_registries().items():
            if not r.gestures:
                continue
            model = family_rows(r).model
            values = {r.owner_key: f'_zz_twice_{key}'}
            if issubclass(model, ScopedVisibility):
                values['visibility'] = ScopedVisibility.VIS_PUBLIC
            if r.owner_model == MANIFEST_MODEL:
                values['manifest_kind'] = r.manifest_kind
            try:
                with transaction.atomic():
                    for author in authors:
                        model.objects.create(**values, **{owner_field_of(model): author})
            except (IntegrityError, TypeError, ValueError) as error:
                skipped[key] = repr(error)[:80]  # one line per key, or a line that needs more
                continue
            with self.subTest(registry=key):
                answer = tool_api.manage_registry_entry(self.user, key, values[r.owner_key], 'delete')
                if 'Plusieurs entrées' not in answer.get('error', ''):
                    skipped[key] = str(answer)[:80]   # the account does not see both lines
                    continue
                self.assertIn('twice_author_1', answer['error'])
                self.assertIn('twice_author_2', answer['error'])
                exercised.append(key)
        self.assertTrue(exercised, f'no family could hold two lines of a key: {skipped}')


class RemovingALineTest(TestCase):
    """D4 and gap 6 of `WAMA_COLLABORATION §4.8` (2026-12-07), on EVERY family that states its
    gestures : an administrator removes a system line — unless it lives in the repository, removed by
    the repository —, and what aimed at a removed line closes, its persons told."""

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model

        from wama.accounts.models import UserProfile
        User = get_user_model()
        cls.author = User.objects.create_user('removal_author', password='x')
        cls.other = User.objects.create_user('removal_other', password='x')
        admin = User.objects.create_user('removal_admin', password='x')
        UserProfile.objects.update_or_create(user=admin, defaults={'account_tier': 'admin'})
        cls.admin = User.objects.get(pk=admin.pk)

    def test_an_administrator_removes_a_system_line_of_every_family(self):
        from wama.common.manifests.ownership import removal_refusal
        families = {k: r for k, r in _real_registries().items() if r.gestures}
        self.assertTrue(families)
        for key, r in families.items():
            model = apps.get_model(r.owner_model)
            row = model(**{owner_field_of(model): None})
            if r.owner_model == MANIFEST_MODEL:
                row.manifest_kind = r.manifest_kind
            with self.subTest(registry=key):
                self.assertEqual('', removal_refusal(self.admin, row))
                self.assertTrue(removal_refusal(self.author, row), 'nobody else')

    def test_what_lives_in_the_repository_is_removed_by_it(self):
        """The rule read through the hook each family's gestures module may carry (`in_repo`) ;
        what the hook reads (a seed, a corpus) is tested with its family."""
        import importlib
        from unittest import mock

        from wama.common.manifests.ownership import removal_refusal
        families = {k: r for k, r in _real_registries().items()
                    if r.gestures and hasattr(importlib.import_module(r.gestures), 'in_repo')}
        self.assertTrue(families)
        for key, r in families.items():
            module = importlib.import_module(r.gestures)
            model = apps.get_model(r.owner_model)
            row = model(**{owner_field_of(model): None})
            if r.owner_model == MANIFEST_MODEL:
                row.manifest_kind = r.manifest_kind
            with self.subTest(registry=key):
                with mock.patch.object(module, 'in_repo', return_value=True):
                    self.assertIn('dépôt', removal_refusal(self.admin, row))
                with mock.patch.object(module, 'in_repo', return_value=False):
                    self.assertEqual('', removal_refusal(self.admin, row))

    def test_a_granted_promotion_stays_the_trace_of_its_decision(self):
        """Removing a line that became system closes its shares, never the promotion that made it
        system : that line records a decision, and its author is not told a share went away."""
        from wama.common.models import Notification, ObjectGrant
        from wama.common.services import user_skills
        from wama.common.services.access_requests import (
            answer_promotion, request_promotion, target_of,
        )
        row = user_skills.create(self.author, 'zz-promoted-removal', 'x')
        answer_promotion(self.admin, request_promotion(self.author, row), True)
        object_type, object_id = target_of(row)
        user_skills.delete(self.admin, row.pk)
        promotion = ObjectGrant.objects.get(object_type=object_type, object_id=object_id,
                                            level=ObjectGrant.LEVEL_SYSTEM)
        self.assertEqual(ObjectGrant.STATE_GRANTED, promotion.state)
        self.assertFalse(Notification.objects.filter(recipient=self.author,
                                                     kind='access_revoked').exists())

    def test_a_removed_line_takes_its_shares_and_requests_with_it(self):
        from wama.common.models import Notification, ObjectGrant, PromptSkill
        from wama.common.services import user_skills
        from wama.common.services.access_requests import request_promotion, target_of
        from wama.common.services.sharing import share_scope, share_with_person
        row = user_skills.create(self.author, 'zz-removal', 'x')
        share_with_person(self.author, row, PromptSkill, self.other, 'read', surface='skills')
        share_scope(self.author, row, 'public')
        request_promotion(self.author, row)
        object_type, object_id = target_of(row)
        lines = ObjectGrant.objects.filter(object_type=object_type, object_id=object_id)
        self.assertTrue(lines.filter(pk__in=ObjectGrant.in_force().values('pk')).exists())
        user_skills.delete(self.author, row.pk)
        self.assertFalse(lines.filter(pk__in=ObjectGrant.in_force().values('pk')).exists())
        self.assertFalse(lines.filter(state=ObjectGrant.STATE_REQUESTED).exists())
        told = Notification.objects.filter(recipient=self.other, kind='access_revoked')
        self.assertTrue(told.filter(title__contains='zz-removal').exists(), list(told.values('title')))

    def test_every_family_shares_a_line_to_a_named_person_then_its_removal_closes_it(self):
        """The NAMED share on EVERY family the modal shares (`share_modes` + `gestures`, the work order
        of `WAMA_COLLABORATION §4.8`, step 3, 2026-12-08) : the person SEES the line by the family's
        own reading — the one its page and the assistant use (`GESTURES.rows`) —, and once its author
        removes it, the share is closed. Lines are built from the declared model : no family named."""
        import importlib

        from wama.common.models import ObjectGrant
        from wama.common.services.access_requests import target_of
        from wama.common.services.sharing import share_with_person
        families = {k: r for k, r in _real_registries().items() if r.gestures and r.share_modes}
        self.assertGreaterEqual(len(families), 8, sorted(families))
        for key, r in families.items():
            module = importlib.import_module(r.gestures)
            model = apps.get_model(r.owner_model)
            with self.subTest(registry=key):
                row = _authored_row(model, r, self.author)
                self.assertFalse(module.GESTURES.rows(self.other).filter(pk=row.pk).exists())
                share_with_person(self.author, row, model, self.other, 'read', surface=key)
                self.assertTrue(module.GESTURES.rows(self.other).filter(pk=row.pk).exists())
                object_type, object_id = target_of(row)
                module.delete(self.author, row.pk)
                self.assertFalse(ObjectGrant.in_force().filter(object_type=object_type,
                                                               object_id=object_id).exists())


def _authored_row(model, registry, owner):
    """A line of `model` written by `owner`, every required field filled from its DECLARATION (a
    text unique to the line, an empty JSON, the first declared choice) — the family's kind for the
    manifest store. What the named-share test needs, for any family, without naming one."""
    import uuid

    from django.db import models as dj
    from django.db.models.fields import NOT_PROVIDED
    tag = f'zz{uuid.uuid4().hex[:10]}'
    values = {owner_field_of(model): owner}
    # The KEY that designates the line (`owner_key`) is filled even when the model lets it blank : a
    # line without its key is one no page lists (an untitled discussion is a blank thread, 2026-12-23).
    key_field = model._meta.get_field(registry.owner_key.split('__')[0]) if registry.owner_key else None
    if isinstance(key_field, dj.CharField) and not key_field.choices:
        values[key_field.name] = tag[:key_field.max_length]
    if registry.owner_model == MANIFEST_MODEL:
        values['manifest_kind'] = registry.manifest_kind
    for field in model._meta.concrete_fields:
        if (field.name in values or field.primary_key or field.null or field.blank
                or field.default is not NOT_PROVIDED or getattr(field, 'auto_now', False)
                or getattr(field, 'auto_now_add', False) or field.db_default is not NOT_PROVIDED):
            continue
        if field.choices:
            values[field.name] = field.choices[0][0]
        elif isinstance(field, dj.JSONField):
            values[field.name] = {}
        elif isinstance(field, (dj.CharField, dj.TextField)):
            values[field.name] = tag[:field.max_length] if field.max_length else tag
        elif isinstance(field, (dj.IntegerField, dj.FloatField)):
            values[field.name] = 0
        elif isinstance(field, dj.BooleanField):
            values[field.name] = False
    return model.objects.create(**values)


class RegisterRejectsAnIncoherentProvenanceTest(SimpleTestCase):

    def tearDown(self):
        for key in ('_t_prov_unknown', '_t_prov_no_row', '_t_prov_stray_row', '_t_prov_stray_key',
                    '_t_prov_stray_app', '_t_prov_stray_code', '_t_prov_all_kinds',
                    '_t_prov_stray_gestures', '_t_prov_gestures_no_page'):
            REGISTRIES.pop(key, None)

    def test_gestures_without_the_row_key_raise_and_need_no_page(self):
        # The gestures act on the lines `owner_key` names ; without it, no line would be designated.
        with self.assertRaises(ValueError):
            register(Registry(key='_t_prov_stray_gestures', label='x', nature=DERIVED, source='s',
                              provenance='mixed', owner_model='common.PromptSkill',
                              gestures='wama.common.services.user_skills'))
        # ... and no page decides them (universal gestures, Fabien, 2026-12-13) : a family without a
        # page of its own declares its gestures like the others (`register` asked for one from
        # 2026-12-06, which kept families without a page from declaring theirs).
        try:
            register(Registry(key='_t_prov_gestures_no_page', label='x', nature=DERIVED, source='s',
                              provenance='mixed', owner_model='common.PromptSkill', owner_key='name',
                              gestures='wama.common.services.user_skills'))
        finally:
            REGISTRIES.pop('_t_prov_gestures_no_page', None)

    def test_a_family_of_the_manifest_store_without_its_kind_is_refused(self):
        # Le magasin tient tous les kinds : sans `manifest_kind`, la famille compterait les autres.
        with self.assertRaises(ValueError):
            register(Registry(key='_t_prov_all_kinds', label='x', nature=DERIVED, source='s',
                              provenance='mixed', owner_model='common.Manifest', owner_key='key'))

    def test_a_code_overlap_without_the_row_key_is_refused(self):
        # `in_code` dit qu'une clé de ligne désigne AUSSI un élément du code ; sans `owner_key`,
        # aucune ligne n'est cherchée d'abord (`registries.declared_in_code`).
        with self.assertRaises(ValueError):
            register(Registry(key='_t_prov_stray_code', label='x', nature=DERIVED, source='s',
                              provenance='mixed', owner_model='common.PromptSkill',
                              in_code=lambda key: True))

    def test_a_declaring_app_without_the_row_key_is_refused(self):
        # `element_app` dit l'app d'un élément SANS ligne ; sans `owner_key`, rien ne
        # chercherait la ligne d'abord (`registries.declaring_app`).
        with self.assertRaises(ValueError):
            register(Registry(key='_t_prov_stray_app', label='x', nature=DERIVED, source='s',
                              provenance='mixed', owner_model='common.UserFunction',
                              element_app=lambda key: ''))

    def test_a_key_field_without_its_row_is_refused(self):
        with self.assertRaises(ValueError):
            register(Registry(key='_t_prov_stray_key', label='x', nature=DERIVED, source='s',
                              provenance='system', owner_key='model_key'))

    def test_an_unknown_provenance_is_refused(self):
        with self.assertRaises(ValueError):
            register(Registry(key='_t_prov_unknown', label='x', nature=DERIVED, source='s',
                              provenance='shared'))

    def test_a_family_of_its_author_says_what_becomes_of_it_when_the_account_closes(self):
        """Left out, the closing of an account would hand it to somebody without a word."""
        for said in ('', 'someday'):
            with self.subTest(said=said), self.assertRaisesRegex(ValueError, 'when_account_closes'):
                register(Registry(key="_t_prov_no_fate", label="x", nature=DERIVED, source="s", provenance="owned",
                                  owner_model='common.Binder', when_account_closes=said))
        self.addCleanup(REGISTRIES.pop, '_t_prov_no_fate', None)

    def test_a_family_says_what_it_misses_and_decides_only_what_it_does_not_do(self):
        """Read by the scene « Ce qui entre dans WAMA »: a gap and a decision are two different answers."""
        carried = {'provenance': 'mixed', 'owner_model': 'common.UserFunction'}
        for said, fields in (('missing', {'provenance': 'to_carry'}),
                             ('own_levels', {**carried, 'share_modes': ('read',), 'own_levels': (('unit', 'x'),)}),
                             ('own_levels', {'provenance': 'system', 'own_levels': (('unit', 'x'),)}),
                             ('decided', {**carried, 'share_modes': ('read',), 'decided': (('share', 'x'),)}),
                             ('decided', {**carried, 'protection': ('locked',), 'decided': (('protection', 'x'),)}),
                             ('decided', {**carried, 'decided': (('colour', 'x'),)})):
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, said):
                register(Registry(key='_t_prov_answers', label='x', nature=DERIVED, source='s', **fields))
        self.assertNotIn('_t_prov_answers', REGISTRIES)

    def test_a_carried_provenance_without_its_row_is_refused(self):
        with self.assertRaises(ValueError):
            register(Registry(key='_t_prov_no_row', label='x', nature=DERIVED, source='s',
                              provenance='owned'))

    def test_a_row_without_a_carried_provenance_is_refused(self):
        with self.assertRaises(ValueError):
            register(Registry(key='_t_prov_stray_row', label='x', nature=DERIVED, source='s',
                              provenance='system', owner_model='common.UserFunction'))
