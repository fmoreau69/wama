"""SUPPRIMER une card de lot — sans rechargement de la page, le serveur dit ce que devient le lot.

POURQUOI (relevé par Fabien le 2026-09-14). Supprimer une card d'un lot de deux « fonctionnait »,
mais le lot restait affiché jusqu'au rechargement manuel. Cause mesurée le 2026-09-15 : un TROU
DE LA ROUTE. Le 2026-08-23 (`145e738f`), la brique `queue-actions.js` a cessé de recharger la
page après chaque suppression pour ne plus le faire que si la réponse portait `batch_changed` —
un champ que 8 vues sur 10 écrivaient à la main, chacune à sa façon, et que rien ne vérifiait.
Le converter et l'imager ne l'écrivaient pas : leur lot restait figé, sans aucune erreur.

⚠ La 1ʳᵉ correction (14/09) ajoutait le champ dans ces deux vues : elle bouchait le trou app par
app au lieu de le fermer au commun, et le test qui l'accompagnait exigeait que chaque vue écrive
la clé à la main — il protégeait la duplication au lieu du comportement.

Correction AU COMMUN (validée par Fabien le 2026-09-15) :
  • serveur — `batch_common.batch_snapshot` / `batch_state` : la vue dit ce que DEVIENT le lot,
    sans rechercher son lot à la main ; `is_batch_child` : la position de la card dans la file,
    pour les vues `card_html` qui rendent une card seule ;
  • navigateur — `queue-actions.js` met la file à jour SANS RECHARGEMENT DE LA PAGE : lot vidé
    retiré, lot réduit à une card redevenu card simple (redemandée au serveur), card mère aux
    compteurs à jour. Un rechargement ramenait l'utilisateur en haut de la file.

Ce module éprouve le COMPORTEMENT côté serveur, et sur CHAQUE app. Le geste à l'écran — la page
ne se recharge pas, l'utilisateur garde sa place — est éprouvé par le scénario nocturne
`<app>.delete_from_batch` (`common/services/ui_smoke.py`).
"""
import json
import re
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import models
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from wama.common.utils.batch_common import (batch_model_for, batch_of, batch_snapshot, batch_state,
                                            is_batch_child)

User = get_user_model()


# ── Fabrique de témoins, sans rien connaître d'aucune app ─────────────────────────────────────

def _instance(modele, user, **valeurs):
    """Une ligne MINIMALE de `modele` : chaque champ obligatoire sans défaut reçoit une valeur neutre.

    Écrit pour que le test couvre TOUTES les apps sans une fabrique par app : une app de plus
    est couverte sans y toucher. Un champ que cette règle ne sait pas remplir (FK obligatoire
    vers autre chose que l'utilisateur) fait échouer la création — et l'échec nomme le champ.
    """
    for f in modele._meta.concrete_fields:
        if f.name in valeurs or f.primary_key or f.null or f.has_default():
            continue
        if getattr(f, 'auto_now', False) or getattr(f, 'auto_now_add', False):
            continue
        if isinstance(f, models.ForeignKey):
            if f.related_model is User:
                valeurs[f.name] = user
        elif isinstance(f, models.FileField):
            valeurs[f.name] = f'temoin/{f.name}.txt'
        elif isinstance(f, (models.IntegerField, models.FloatField, models.DecimalField)):
            valeurs[f.name] = 0
        elif isinstance(f, models.BooleanField):
            valeurs[f.name] = False
        elif isinstance(f, models.DateTimeField):
            valeurs[f.name] = timezone.now()
        elif isinstance(f, models.JSONField):
            valeurs[f.name] = {}
    if any(f.name == 'user' for f in modele._meta.concrete_fields):
        valeurs.setdefault('user', user)
    return modele.objects.create(**valeurs)


def derived_card_carriers() -> list:
    """The models whose cards can derive from one another (`DerivedCardMixin`), sandbox apps aside
    — the population of every family test, no app named."""
    from django.apps import apps as django_apps
    from wama.common.app_registry import APP_CATALOG
    from wama.common.models import DerivedCardMixin
    return [m for m in django_apps.get_models() if issubclass(m, DerivedCardMixin)
            and not (APP_CATALOG.get(m._meta.app_label) or {}).get('sandbox')]


def _lot_de(modele_element, user, n):
    """Un lot de `n` éléments de `modele_element`, rattachés sous la forme que l'app déclare."""
    modele_lot = batch_model_for(modele_element)
    lot = _instance(modele_lot, user, total=n)
    elements = []
    for i in range(n):
        el = _instance(modele_element, user)
        if any(f.name == 'batch' for f in modele_element._meta.concrete_fields):
            el.batch = lot                                   # forme à FK DIRECTE
            fields = ['batch']
            # L'ORDRE des lignes, comme la liaison pose `row_index` : `batch_elements` trie sur ce
            # champ, et à égalité l'ordre rendu dépendait de l'état de la base (2026-11-17,
            # `BatchSendToConverterTest` rouge dans une longue série, vert seul).
            if any(f.name == 'batch_row_index' for f in modele_element._meta.concrete_fields):
                el.batch_row_index = i
                fields.append('batch_row_index')
            el.save(update_fields=fields)
        else:                                                # forme par modèle de LIAISON
            rel = next(r for r in modele_element._meta.related_objects
                       if r.one_to_one and any(f.name == 'batch'
                                               for f in r.related_model._meta.concrete_fields))
            extra = {'batch': lot, rel.field.name: el}
            if any(f.name == 'row_index' for f in rel.related_model._meta.concrete_fields):
                extra['row_index'] = i
            _instance(rel.related_model, user, **extra)
        elements.append(el)
    lot.refresh_from_db()
    return lot, elements


# ── La brique serveur ─────────────────────────────────────────────────────────────────────────

class EtatDuLotApresSuppressionTest(TestCase):
    """`batch_snapshot` / `batch_state` / `is_batch_child` — les DEUX formes de rattachement."""

    def setUp(self):
        self.u = User.objects.create_user('lot_suppression', password='x')

    def _lot_converter(self, n, statuts=()):
        from wama.converter.models import ConversionJob
        lot, jobs = _lot_de(ConversionJob, self.u, n)
        for job, statut in zip(jobs, statuts):
            job.status = statut
            job.save(update_fields=['status'])
        return lot, jobs

    def test_forme_directe_le_lot_passe_de_trois_a_deux_puis_un_puis_disparait(self):
        from wama.converter.models import ConversionJob
        lot, jobs = self._lot_converter(3)
        # Id gardé À PART : `lot` est l'instance même que `batch_sync` supprime au dernier
        # retrait (sa clé passe alors à None) — la raison exacte pour laquelle `batch_snapshot`
        # garde une référence et non l'instance.
        modele_lot, lot_id = type(lot), lot.pk
        attendus = [2, 1, 0]
        for job, total in zip(jobs, attendus):
            instantane = batch_snapshot(job)
            job.delete()
            etat = batch_state(instantane, ConversionJob)
            self.assertEqual((etat['id'], etat['total']), (lot_id, total))
        self.assertFalse(modele_lot.objects.filter(pk=lot_id).exists(),
                         "un lot vidé est supprimé par `batch_sync`")

    def test_forme_par_liaison_le_lot_de_deux_redevient_unitaire(self):
        from wama.imager.models import ImageGeneration
        lot, gens = _lot_de(ImageGeneration, self.u, 2)
        instantane = batch_snapshot(gens[0])
        gens[0].delete()
        self.assertEqual(batch_state(instantane, ImageGeneration)['total'], 1)

    def test_les_compteurs_sont_ceux_de_la_card_mere(self):
        from wama.converter.models import ConversionJob
        _lot, jobs = self._lot_converter(3, statuts=('SUCCESS', 'FAILURE', 'PENDING'))
        instantane = batch_snapshot(jobs[2])
        jobs[2].delete()
        etat = batch_state(instantane, ConversionJob)
        self.assertEqual((etat['success_count'], etat['failure_count'], etat['running_count'],
                          etat['has_success']), (1, 1, 0, True))

    def test_un_element_hors_lot_ne_rend_aucun_etat(self):
        from wama.converter.models import ConversionJob
        seul = _instance(ConversionJob, self.u)
        self.assertIsNone(batch_snapshot(seul))
        self.assertIsNone(batch_state(None, ConversionJob))

    def test_une_fille_de_lot_est_rendue_en_fille_une_card_de_lot_unitaire_non(self):
        from wama.imager.models import ImageGeneration
        from wama.converter.models import ConversionJob
        for modele in (ConversionJob, ImageGeneration):
            with self.subTest(forme=modele.__name__):
                _lot, deux = _lot_de(modele, self.u, 2)
                _lot1, un = _lot_de(modele, self.u, 1)
                self.assertTrue(is_batch_child(deux[0]))
                self.assertFalse(is_batch_child(un[0]))
                self.assertFalse(is_batch_child(_instance(modele, self.u)))


# ── Chaque app, par sa VUE ────────────────────────────────────────────────────────────────────

def _surfaces():
    """(surface, route de suppression, route de card) pour toute app du catalogue exposant `<app>:delete`.

    ⚠ Jumelles de bac à sable : seules celles dont les VUES sont GÉNÉRÉES (`substituted.views`
    au registre `sandbox_apps.json`) sont tenues au contrat. Les autres portent une COPIE des
    vues de leur app source figée à leur création (étape S1) — elles ne suivent pas le code
    réel par construction, et les exiger ici reviendrait à les éditer à la main.
    """
    from wama.common.app_registry import APP_CATALOG
    from wama.common.sandbox import twins_with_copied_views
    from wama.common.utils.app_modes import domain_surface, get_domains

    copiees = twins_with_copied_views()
    sortie = []
    for app in APP_CATALOG:
        if app in copiees:
            continue
        try:
            reverse(f'{app}:delete', args=[1])
        except NoReverseMatch:
            continue
        sortie.append((app, f'{app}:delete', f'{app}:card_html'))
        # Un domaine qui a SES routes (`route_prefix` déclaré) a sa famille, sous la clé du
        # domaine (`enhancer.audio`, D1 du 2026-12-14) — lue de la déclaration, jamais écrite ici.
        for domain in get_domains(app):
            prefix = domain.get('route_prefix')
            if prefix:
                sortie.append((domain_surface(app, domain.get('id')), f'{app}:{prefix}_delete',
                               f'{app}:{prefix}_card_html'))
    return sortie


#: Ce qui distingue une card rendue EN FILLE de lot. Neuf gabarits sur dix portent la classe
#: commune ; le transcriber ne change que le titre de son bouton ⧉.
MARQUE_DE_FILLE = {'transcriber': 'dans le batch'}


class SuppressionDansChaqueAppTest(TestCase):
    """Le geste complet, vue par vue : lot de deux → une card simple → plus de lot."""

    def _compte_pour(self, surface):
        """Le compte qui FRANCHIT le portier de la surface — jamais un superutilisateur.

        Même routage que le filet nocturne (`ui_smoke._test_session_key`) : le compte standard
        pour les apps, le compte développeur DÉDIÉ pour une jumelle de bac à sable (dev-gated
        par conception, `sandbox.py`). Mesuré : `converter_01` rendait 302 au compte standard.
        La règle est LUE au filet (`ui_smoke._uses_dev_account`), jamais recopiée : la copie
        d'ici ne voyait que `generated_from`, pas une app née d'un manifeste — writer_01 et
        translator_01 rendaient 302 (mesuré le 2026-10-31).
        """
        from wama.common.services.nightly_tests import get_test_dev_user, get_test_user
        from wama.common.services.ui_smoke import _uses_dev_account
        compte = get_test_dev_user() if _uses_dev_account(surface) else get_test_user()
        self.client.force_login(compte)
        return compte

    def test_le_parc_est_mesure(self):
        """Non-vacuité : sans les dix apps de file, les sous-tests ne garderaient rien."""
        self.assertGreaterEqual(len(_surfaces()), 11, [s for s, *_ in _surfaces()])

    def test_card_html_renders_the_card_of_the_element_it_is_asked_for(self):
        """Contract 5 (`WAMA_VERIFICATION §8`, 2026-09-26): the card re-rendered by the server —
        what the JS asks for instead of reloading the page — is a REAL card for that element
        (its id on it), for every app. It was checked for the converter alone."""
        from wama.common.utils.preview_registry import PreviewRegistry
        for surface, _route_suppression, route_card in _surfaces():
            with self.subTest(surface=surface):
                compte = self._compte_pour(surface)
                element = _instance(PreviewRegistry.get_model(surface), compte)
                r = self.client.get(reverse(route_card, args=[element.pk]))
                self.assertEqual(200, r.status_code, r.content[:200])
                html = r.content.decode()
                self.assertRegex(html, rf'data-(?:id|job-id|item-id)="{element.pk}"',
                                 'la card rendue ne porte pas l\'identifiant de son élément')

    def test_a_running_card_keeps_its_gear_and_its_settings(self):
        """Contract of `queue-actions.js` (2026-10-21, transcriber card #2522): the ⚙ of a card is
        laid in EVERY state. Its `data-*` (`card_gear`) are what the right panel and the modal
        read of the card's settings (`WamaInspector.gearValues`); the transcriber and the
        avatarizer omitted it while RUNNING — the panel then showed other settings than the card's,
        and the ⚙ was gone. The ⚙ of a PROCESS row (`data-process`) does not stand for it."""
        from wama.common.utils.preview_registry import PreviewRegistry
        gear_tag = re.compile(r'<button\b[^>]*class="[^"]*(?<![\w-])settings-btn(?![\w-])[^"]*"[^>]*>')
        for surface, _route_suppression, route_card in _surfaces():
            with self.subTest(surface=surface):
                compte = self._compte_pour(surface)
                modele = PreviewRegistry.get_model(surface)
                element = _instance(modele, compte)
                modele.objects.filter(pk=element.pk).update(status='RUNNING')
                r = self.client.get(reverse(route_card, args=[element.pk]))
                self.assertEqual(200, r.status_code, r.content[:200])
                html = r.content.decode()
                gears = [g for g in gear_tag.findall(html)
                         if 'data-process=' not in g and f'data-id="{element.pk}"' in g]
                self.assertTrue(gears, 'a RUNNING card lost its ⚙ — the panel reads nothing of it')
                expected = getattr(modele.objects.get(pk=element.pk), 'gear_data', None) or {}
                missing = [k for k in expected if f'data-{k}=' not in html]
                self.assertEqual([], missing, 'settings the ⚙ should carry while RUNNING')

    def test_supprimer_une_card_d_un_lot_de_deux_dit_que_le_lot_redevient_une_card_simple(self):
        from wama.common.utils.preview_registry import PreviewRegistry
        for surface, route_suppression, route_card in _surfaces():
            with self.subTest(surface=surface):
                compte = self._compte_pour(surface)
                modele = PreviewRegistry.get_model(surface)
                self.assertIsNotNone(modele, f"aucun modèle d'élément déclaré pour {surface}")
                lot, (partant, restant) = _lot_de(modele, compte, 2)
                marque = MARQUE_DE_FILLE.get(surface, 'wcv3--batch-child')

                avant = self.client.get(reverse(route_card, args=[restant.pk]))
                self.assertEqual(avant.status_code, 200)
                self.assertIn(marque, avant.content.decode(),
                              "tant que le lot a deux cards, la card se rend EN FILLE")

                r = self.client.post(reverse(route_suppression, args=[partant.pk]),
                                     data='{}', content_type='application/json')
                self.assertEqual(r.status_code, 200, r.content[:300])
                etat = json.loads(r.content).get('batch')
                self.assertEqual((etat or {}).get('id'), lot.pk,
                                 "la réponse doit dire le lot de l'élément supprimé")
                self.assertEqual(etat['total'], 1)

                apres = self.client.get(reverse(route_card, args=[restant.pk]))
                self.assertNotIn(marque, apres.content.decode(),
                                 "lot réduit à une card : elle se rend en card SIMPLE")

                r = self.client.post(reverse(route_suppression, args=[restant.pk]),
                                     data='{}', content_type='application/json')
                self.assertEqual(json.loads(r.content)['batch']['total'], 0,
                                 "dernière card : le lot a disparu")


class DeletingACardRemovesTheFilesItOwnsTest(TestCase):
    """Le SORT DU FICHIER, sur chaque app : ce qui vit chez l'app part, ce qui est référencé reste.

    Né le 2026-09-22. Les tests ci-dessus éprouvent l'ÉTAT DU LOT après suppression, jamais ce
    que devient le fichier — et c'est dans cet angle mort qu'une règle de propriété restée à
    l'ancien domicile (`<app>/<uid>/…`, avant la bascule du 12/09) a laissé chaque sortie migrée
    sur le disque, pour toujours, sans une erreur. *Une garde qui refuse à tort ne plante
    jamais : elle fuit.*

    Deux témoins par app, construits sans rien connaître d'elle :
      • « possédé » — chaque champ fichier pointe DANS le domicile de l'app (`app_media_dir`) ;
      • « référencé » — chaque champ pointe dans l'espace de l'utilisateur (`users/<u>/temp/`),
        comme une source envoyée depuis le gestionnaire de fichiers.
    ⚠ RÉÉCRIT LE 2026-10-01 (décision de Fabien du 30/09, `MEDIA_STORAGE_TIERING` D34) : retirer
    une card ne SUPPRIME plus rien, elle LIBÈRE. Le premier témoin reste sur le disque ET devient
    un fichier libéré (une ligne `ReleasedFile` : l'utilisateur en sera prévenu) ; le second reste
    sur le disque SANS être signalé — il a son propre maître. La règle de propriété garde donc tout
    son poids : c'est elle qui décide de PRÉVENIR, et un témoin possédé non signalé serait la même
    fuite muette qu'avant, déplacée du disque à l'annonce.
    """

    _account_for = SuppressionDansChaqueAppTest._compte_pour

    def setUp(self):
        import shutil
        import tempfile

        from django.test import override_settings

        self.tmp = tempfile.mkdtemp()
        setting = override_settings(MEDIA_ROOT=self.tmp)
        setting.enable()
        self.addCleanup(setting.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _witness(self, model, account, folder, el=None):
        """Un élément dont CHAQUE champ fichier désigne un vrai fichier sous `folder` (créé, ou
        l'élément `el` fourni — celui d'un lot, par exemple)."""
        el = el or _instance(model, account)
        files = []
        for f in model._meta.concrete_fields:
            if not isinstance(f, models.FileField):
                continue
            # Le MODÈLE dans le nom : deux surfaces partagent parfois un domicile ET des noms de
            # champ (`enhancer` / `audio_enhancer`) — à pk égal, un témoin en écrasait un autre
            # et le sous-test suivant lisait la note `ReleasedFile` du précédent (relevé par une
            # autre instance le 2026-10-01 ; vert en suite complète par le seul décalage des pk).
            rel = f'{folder}/temoin_{model._meta.model_name}_{el.pk}_{f.name}.bin'
            path = Path(self.tmp) / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'x')
            setattr(el, f.name, rel)
            files.append(path)
        el.save()
        return el, files

    def _delete_card(self, delete_route, el):
        r = self.client.post(reverse(delete_route, args=[el.pk]),
                             data='{}', content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content[:300])

    def _fleet(self):
        """(surface, route, compte, modèle, domicile de l'app) pour chaque app de file."""
        from wama.common.utils.media_paths import app_media_dir
        from wama.common.utils.preview_registry import PreviewRegistry
        for surface, delete_route, _card_route in _surfaces():
            account = self._account_for(surface)
            model = PreviewRegistry.get_model(surface)
            self.assertIsNotNone(model, f"aucun modèle d'élément déclaré pour {surface}")
            # Le domicile est celui de l'APP DU MODÈLE — une surface peut en partager un (une
            # famille de routes d'une app range sous le nom de l'app, pas sous celui de la route).
            yield (surface, delete_route, account, model,
                   app_media_dir(model._meta.app_label, account.id, 'output'))

    def _not_released(self, files):
        """Les témoins qu'aucune ligne `ReleasedFile` ne signale (donc dont personne ne sera prévenu)."""
        from wama.common.models import ReleasedFile
        rels = {p: p.relative_to(self.tmp).as_posix() for p in files}
        noted = set(ReleasedFile.objects.filter(path__in=list(rels.values()))
                    .values_list('path', flat=True))
        return [p.name for p, rel in rels.items() if rel not in noted]

    def _lost(self, files):
        return [p.name for p in files if not p.exists()]

    def test_each_app_releases_the_files_it_owns(self):
        for surface, route, account, model, app_home in self._fleet():
            with self.subTest(surface=surface):
                el, files = self._witness(model, account, app_home)
                if not files:
                    continue                      # élément sans fichier : rien à éprouver
                self._delete_card(route, el)
                self.assertEqual([], self._lost(files), 'retirer la card a SUPPRIMÉ ses fichiers : '
                                                        'la suppression est un geste de l’utilisateur')
                self.assertEqual([], self._not_released(files),
                                 'les fichiers de l’app ne sont pas signalés comme libérés — la règle '
                                 'de propriété ne les reconnaît pas comme siens')

    # ── Les TROIS gestes qui suppriment, et ce qu'aucun ne doit détruire ─────────────────────────
    #
    # ⚠ Ces tests REMPLACENT, le 2026-09-22, un budget de « 10 apps qui détruisent un fichier
    # référencé » posé la veille. Revérifié à la demande de Fabien (« ça m'étonne… a-t-on cassé
    # quelque chose, ou pas été au bout du chantier ? ») : RIEN n'a été cassé. `safe_delete_file`
    # n'a jamais regardé OÙ vit le fichier — une seule version depuis le 2026-03-10, qui ne compte
    # que les autres lignes du même modèle. La garde « jamais hors de chez soi » est née le 31/08
    # d'un audit du SEUL converter (et de sa jumelle, par le générateur) et n'a jamais été portée
    # aux autres apps. Deux pointeurs vivants en font une perte réelle : `text_file` (synthesizer,
    # import d'un fichier déjà sur le serveur) et `audio_input` (avatarizer, lot `-i`).

    def _route_for(self, delete_route, canonical, args):
        """URL du geste `canonical` pour la même app que `delete_route`, '' si l'app ne l'offre pas.

        Les orthographes viennent de `route_variants` (la table qui sert déjà l'API de
        l'assistant) ; la famille de routes (`audio_`) se lit sur la route de suppression. Rien
        n'est supposé d'une app en particulier.
        """
        from django.urls import NoReverseMatch
        from wama.common.manifests.codegen.urls_gen import route_variants
        namespace, name = delete_route.split(':')
        family = name[:-len('delete')]
        for variant in route_variants(canonical):
            try:
                return reverse(f'{namespace}:{family}{variant}', args=args)
            except NoReverseMatch:
                continue
        return ''

    def _post(self, url):
        r = self.client.post(url, data='{}', content_type='application/json')
        self.assertLess(r.status_code, 400, f'{url} : {r.status_code} {r.content[:300]}')
        return r

    def _by_gesture(self, surface, route, account, model, folder):
        """(geste, fichiers témoins) après avoir joué chaque geste de suppression offert."""
        el, files = self._witness(model, account, folder)
        if not files:
            return []
        self._delete_card(route, el)
        played = [('delete', files)]

        el, files = self._witness(model, account, folder)
        url = self._route_for(route, 'clear_all', [])
        if url:
            self._post(url)
            played.append(('clear_all', files))

        batch, (el,) = _lot_de(model, account, 1)
        el, files = self._witness(model, account, folder, el=el)
        url = self._route_for(route, 'batch_delete', [batch.pk])
        if url:
            self._post(url)
            played.append(('batch_delete', files))
        return played

    def test_no_deletion_gesture_destroys_a_file_the_card_only_references(self):
        for surface, route, account, model, _app_home in self._fleet():
            for gesture, files in self._by_gesture(surface, route, account, model,
                                                 f'users/{account.id}/temp'):
                with self.subTest(surface=surface, gesture=gesture):
                    self.assertEqual([], self._lost(files), f'« {gesture} » a détruit des fichiers '
                                     'de l’utilisateur que la card ne faisait que RÉFÉRENCER')
                    self.assertEqual(sorted(p.name for p in files), sorted(self._not_released(files)),
                                     f'« {gesture} » signale comme libéré un fichier que la card ne '
                                     'faisait que RÉFÉRENCER — il a son propre maître')

    def test_every_deletion_gesture_releases_the_files_the_app_owns(self):
        for surface, route, account, model, app_home in self._fleet():
            for gesture, files in self._by_gesture(surface, route, account, model, app_home):
                with self.subTest(surface=surface, gesture=gesture):
                    self.assertEqual([], self._lost(files), f'« {gesture} » a SUPPRIMÉ des fichiers '
                                                            'au lieu de les libérer')
                    self.assertEqual([], self._not_released(files), f'« {gesture} » n’a pas signalé '
                                     'les fichiers de l’app qu’il vient de rendre orphelins')

    def test_every_app_offers_the_three_deletion_gestures(self):
        """Non-vacuité : un geste introuvable ferait sauter ses sous-tests EN SILENCE."""
        for surface, route, _account, _model, _app_home in self._fleet():
            with self.subTest(surface=surface):
                self.assertTrue(self._route_for(route, 'clear_all', []), 'pas de « tout effacer »')
                self.assertTrue(self._route_for(route, 'batch_delete', [1]), 'pas de suppression de lot')

    def test_a_file_shared_by_a_duplicate_survives_until_its_last_card_goes(self):
        """« Dupliquer » PARTAGE le fichier (`duplicate_instance`, par contrat) : supprimer
        l'original ne doit ni casser la copie ni annoncer un orphelin, et le fichier n'est libéré
        qu'avec la dernière card. La copie repart sans ce que les process de la source ont ÉCRIT
        (`AppPipeline.produced_fields`, 2026-10-21) : un tel résultat n'est désigné que par
        l'original, et part avec lui — libéré, jamais détruit."""
        from wama.common.utils.queue_duplication import duplicate_instance
        for surface, route, account, model, app_home in self._fleet():
            with self.subTest(surface=surface):
                original, files = self._witness(model, account, app_home)
                if not files:
                    continue
                duplicate = duplicate_instance(original)
                shared = self._designated_by(duplicate, files)
                results = [p for p in files if p not in shared]
                self._delete_card(route, original)
                self.assertEqual([], self._lost(files), 'supprimer l’original a détruit un fichier '
                                                        '— que sa COPIE utilise, ou un résultat à libérer')
                self.assertEqual(sorted(p.name for p in shared), sorted(self._not_released(shared)),
                                 'un fichier que la copie utilise encore est annoncé orphelin')
                self.assertEqual([], self._not_released(results),
                                 'un résultat de l’original, que la copie ne désigne pas, n’est pas libéré')
                self._delete_card(route, duplicate)
                self.assertEqual([], self._lost(files))
                self.assertEqual([], self._not_released(files),
                                 'la dernière card partie, le fichier n’est pas signalé comme libéré')

    # ── Ce que la fenêtre de suppression DIT et PROPOSE, cas par cas (2026-12-27) ────────────────
    #
    # Fabien : « selon les filiations, les partages, etc, la modale de suppression propose les choix
    # […] s'assurer que tout fonctionne correctement dans les différents cas de figure ». La fenêtre lit
    # UNE réponse (`api_released_files_preview`) : ces tests la lisent sur CHAQUE app, puis jouent le
    # geste — ce qui est annoncé est ce qui arrive.

    def _question(self, surface, nature, pk=''):
        r = self.client.get(reverse('common:api_released_files_preview'),
                            {'surface': surface, 'nature': nature, 'pk': pk})
        self.assertEqual(200, r.status_code, r.content[:300])
        return r.json()

    def _drawn(self, model, account, source, asset=False):
        """Ce que `account` a tiré de `source` : une copie (une card de la même app), ou un asset."""
        from wama.common.models import LineageLink
        from wama.common.services import lineage
        from wama.media_library.models import UserAsset
        if asset:
            made = UserAsset.objects.create(user=account, name=f'tiré de {source._meta.label} {source.pk}',
                                            asset_type='document', file='')
        else:
            made = _instance(model, account)
        lineage.record(made, source=source, user=account,
                       relation=LineageLink.RELATION_ASSET if asset else LineageLink.RELATION_COPY)
        return made

    def _there(self, *objects):
        return [type(o)._default_manager.filter(pk=o.pk).exists() for o in objects]

    def test_a_card_whose_source_another_card_uses_asks_the_plain_question(self):
        """The example of Fabien (2026-12-27) : it only POINTS at a file another card uses, nothing
        drawn from it, not shared — no box, no choice : one plain question."""
        for surface, route, account, model, _home in self._fleet():
            with self.subTest(surface=surface):
                card, files = self._witness(model, account, f'users/{account.id}/temp')
                other = _instance(model, account)
                for f in model._meta.concrete_fields:
                    if isinstance(f, models.FileField):
                        setattr(other, f.name, getattr(card, f.name))
                other.save()
                self.assertEqual({'files': [], 'rag': [], 'drawn': [],
                                  'shared': {'text': '', 'refused': '', 'partial': False}},
                                 self._question(surface, 'element', card.pk))
                self._delete_card(route, card)
                self.assertEqual([False, True], self._there(card, other))
                self.assertEqual([], self._lost(files))

    def test_what_was_drawn_from_a_card_is_named_and_goes_only_when_ticked(self):
        for surface, route, account, model, _home in self._fleet():
            with self.subTest(surface=surface):
                card = _instance(model, account)
                copy, asset = self._drawn(model, account, card), self._drawn(model, account, card, asset=True)
                self.assertEqual(2, len(self._question(surface, 'element', card.pk)['drawn']))
                self._delete_card(route, card)
                self.assertEqual([False, True, True], self._there(card, copy, asset),
                                 'the box left alone : what was made from it stays')

                card = _instance(model, account)
                lot, (copy, sister) = _lot_de(model, account, 2)
                from wama.common.models import LineageLink
                from wama.common.services import lineage
                lineage.record(copy, source=card, relation=LineageLink.RELATION_COPY, user=account)
                asset = self._drawn(model, account, copy, asset=True)      # drawn from what was drawn
                r = self.client.post(reverse(route, args=[card.pk]), {'drawn': '1'})
                self.assertEqual(200, r.status_code, r.content[:300])
                self.assertEqual([False, False, False, True], self._there(card, copy, asset, sister),
                                 'ticked : they go, and nothing else')
                gone = {(g['id'], (g['batch'] or {}).get('total')) for g in r.json()['drawn']['removed']}
                self.assertEqual({(copy.pk, 1), (asset.pk, None)}, gone, 'the page removes them in place')
                self.assertIn('2 élément(s)', r.json()['drawn']['message'])

    def test_a_lot_and_a_queue_take_what_was_drawn_from_them_only_when_ticked(self):
        for surface, route, account, model, _home in self._fleet():
            for ticked in (False, True):
                with self.subTest(surface=surface, ticked=ticked):
                    body = {'drawn': '1'} if ticked else {}
                    lot, (card, _sister) = _lot_de(model, account, 2)
                    asset = self._drawn(model, account, card, asset=True)
                    self.assertEqual(1, len(self._question(surface, 'lot', lot.pk)['drawn']))
                    r = self.client.post(self._route_for(route, 'batch_delete', [lot.pk]), body)
                    self.assertEqual((200, [False, not ticked]),
                                     (r.status_code, self._there(card, asset)), r.content[:300])
                    card = _instance(model, account)
                    asset = self._drawn(model, account, card, asset=True)
                    self.assertEqual(1, len(self._question(surface, 'queue')['drawn']))
                    r = self.client.post(self._route_for(route, 'clear_all', []), body)
                    self.assertEqual((200, [False, not ticked]),
                                     (r.status_code, self._there(card, asset)), r.content[:300])

    def test_a_shared_card_is_said_ceded_not_deleted_and_keeps_its_files(self):
        """The window said « définitive » of a card its owner only RELINQUISHES, and offered to delete
        files its next owner keeps."""
        from wama.common.services.sharing import share_with_person
        from wama.common.utils.batch_common import batch_model_for
        heir = User.objects.create_user('ceded_heir', password='x')
        for surface, route, account, model, app_home in self._fleet():
            with self.subTest(surface=surface):
                lot, (card,) = _lot_de(model, account, 1)
                card, files = self._witness(model, account, app_home, el=card)
                before = self._question(surface, 'element', card.pk)
                self.assertEqual((bool(files), ''), (bool(before['files']), before['shared']['text']),
                                 'witness : not shared, its files are offered')
                share_with_person(account, card, model, heir, 'read', surface=surface)
                for nature, pk in (('element', card.pk), ('lot', lot.pk)):
                    said = self._question(surface, nature, pk)
                    self.assertEqual([], said['files'], nature)
                    self.assertIn('ne sera pas supprimé', said['shared']['text'], nature)
                    self.assertIn('ceded_heir', said['shared']['text'], 'who keeps it')
                    self.assertEqual('', said['shared']['refused'], nature)
                # A queue : it says HOW MANY are ceded, and offers the files of the others only.
                plain, plain_files = self._witness(model, account, app_home)
                queue = self._question(surface, 'queue')
                self.assertIn('1 élément(s) partagé(s)', queue['shared']['text'])
                rels = {p.relative_to(self.tmp).as_posix() for p in files}
                self.assertFalse(rels & {f['path'] for f in queue['files']})
                self.assertEqual({p.relative_to(self.tmp).as_posix() for p in plain_files},
                                 {f['path'] for f in queue['files']}
                                 & {p.relative_to(self.tmp).as_posix() for p in plain_files})
                # Running : the refusal is said BEFORE the gesture, in the words of the gesture.
                if any(f.name == 'status' for f in model._meta.concrete_fields):
                    model.objects.filter(pk=card.pk).update(status='RUNNING')
                    refused = self._question(surface, 'element', card.pk)['shared']['refused']
                    r = self.client.post(reverse(route, args=[card.pk]), {'drawn': '1'})
                    self.assertEqual((409, refused), (r.status_code, r.json().get('error')))
                    self.assertIn('arrêtez-le', refused)
                    model.objects.filter(pk=card.pk).update(status='SUCCESS')
                self.assertTrue(batch_model_for(model).objects.filter(pk=lot.pk).exists())
                self._post(self._route_for(route, 'clear_all', []))
                self.assertEqual([True, False], self._there(card, plain), 'ceded, and deleted')

    def test_a_queue_keeps_what_was_drawn_from_the_card_it_could_not_remove(self):
        from unittest import mock

        from wama.common.services.sharing import share_with_person
        heir = User.objects.create_user('stuck_heir', password='x')
        for surface, route, account, model, _home in self._fleet():
            with self.subTest(surface=surface):
                _lot, (stuck,) = _lot_de(model, account, 1)
                _other, (plain,) = _lot_de(model, account, 1)
                share_with_person(account, stuck, model, heir, 'read', surface=surface)
                kept, gone = (self._drawn(model, account, c, asset=True) for c in (stuck, plain))
                # Through a card of the queue, which leaves : its link to the stuck one leaves with it.
                between = self._drawn(model, account, stuck)
                far = self._drawn(model, account, between, asset=True)
                with mock.patch('wama.common.services.card_transfer._cession_refusal', return_value='busy'):
                    said = self._question(surface, 'queue')['drawn']
                    r = self.client.post(self._route_for(route, 'clear_all', []), {'drawn': '1'})
                self.assertEqual([gone.name in name for name in said], [True], 'the window names what goes, only')
                self.assertEqual(200, r.status_code, r.content[:300])
                self.assertEqual([True, True, True, False, False],
                                 self._there(stuck, kept, far, plain, gone))
                self.assertEqual([{'id': stuck.pk, 'error': 'busy'}], r.json()['errors'],
                                 'what stayed is said, with the reason')

    def test_a_card_that_stays_unexpectedly_keeps_everything_drawn_and_it_is_said(self):
        from unittest import mock

        from wama.common.services.sharing import share_with_person
        heir = User.objects.create_user('sudden_heir', password='x')
        surface, route, account, model, _home = next(iter(self._fleet()))
        _lot, (shared,) = _lot_de(model, account, 1)
        _other, (plain,) = _lot_de(model, account, 1)
        share_with_person(account, shared, model, heir, 'read', surface=surface)
        made = self._drawn(model, account, plain, asset=True)
        with mock.patch('wama.common.services.card_transfer._cession_refusal', side_effect=['', 'busy']):
            r = self.client.post(self._route_for(route, 'clear_all', []), {'drawn': '1'})
        self.assertEqual([True, False, True], self._there(shared, plain, made))
        self.assertIn("n'a pas été supprimé", r.json()['drawn']['message'])

    def test_a_private_card_is_never_handed_over_with_the_shared_one_of_its_lot(self):
        """Sharing ONE card also marks its lot (the queue is read by lots). Its private sister, seen by
        nobody, was offered to the recipient once alone in that lot — while the window said « deleted »
        (relecture du 2026-12-27). Both orders, the queue, the card alone and the lot."""
        from wama.common.models import ObjectGrant
        from wama.common.services.sharing import share_with_person
        heir = User.objects.create_user('mixed_heir', password='x')
        for surface, route, account, model, _home in self._fleet():
            for shared_first in (True, False):
                for gesture in ('queue', 'cards', 'lot'):
                    with self.subTest(surface=surface, shared_first=shared_first, gesture=gesture):
                        lot, cards = _lot_de(model, account, 2)
                        shared, private = cards if shared_first else reversed(cards)
                        share_with_person(account, shared, model, heir, 'read', surface=surface)
                        if gesture == 'cards':
                            self._delete_card(route, shared)
                            self.assertEqual('', self._question(surface, 'element', private.pk)['shared']['text'])
                            self._delete_card(route, private)
                        elif gesture == 'lot':
                            said = self._question(surface, 'lot', lot.pk)['shared']
                            self.assertTrue(said['partial'], said)
                            self.assertIn('1 de ses cards', said['text'])
                            r = self.client.post(self._route_for(route, 'batch_delete', [lot.pk]))
                            self.assertEqual((200, ['mixed_heir']), (r.status_code, r.json().get('heirs')))
                        else:
                            self._post(self._route_for(route, 'clear_all', []))
                        self.assertEqual([True, False], self._there(shared, private))
                        # The private one gone first, the shared card is alone in its lot : both are offered.
                        whole = gesture == 'queue' and not shared_first
                        offered = shared if not whole else lot
                        self.assertEqual({(offered._meta.label, offered.pk)}, set(
                            ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_OWN, offered=True,
                                                       object_id__in=[shared.pk, lot.pk])
                            .values_list('object_type', 'object_id')), 'the shared card is offered, nothing else')
                        ObjectGrant.objects.all().delete()
                        model.objects.filter(pk=shared.pk).delete()

    def test_cards_shared_with_different_people_are_each_offered_to_their_own(self):
        """The line of the lot carries EVERY recipient of its cards : read for the heirs, it offered a
        card to someone who had never received it (relecture du 2026-12-27)."""
        from wama.common.models import ObjectGrant
        from wama.common.services.sharing import share_with_person
        people = [User.objects.create_user(f'apart_{i}', password='x') for i in range(2)]
        for surface, route, account, model, _home in self._fleet():
            for gesture in ('queue', 'cards', 'lot'):
                with self.subTest(surface=surface, gesture=gesture):
                    lot, cards = _lot_de(model, account, 2)
                    for card, person in zip(cards, people):
                        share_with_person(account, card, model, person, 'read', surface=surface)
                    if gesture == 'cards':
                        for card in cards:
                            self._delete_card(route, card)
                    elif gesture == 'lot':
                        said = self._question(surface, 'lot', lot.pk)['shared']
                        self.assertEqual((False, ''), (said['partial'], said['refused']))
                        self.assertIn('pas de la même façon', said['text'])
                        self.assertNotIn('supprimées.', said['text'].split('Vous vous en')[1])
                        answer = self._post(self._route_for(route, 'batch_delete', [lot.pk])).json()
                        self.assertNotIn('Les autres', answer['message'])
                        self.assertFalse(answer['partial'], 'nothing is deleted : the assistant must not say so')
                    else:
                        self._post(self._route_for(route, 'clear_all', []))
                    self.assertEqual([True, True], self._there(*cards))
                    # One by one, the last card is alone in its lot, which then says what it says.
                    offered = cards if gesture == 'lot' else [cards[0], lot]
                    self.assertEqual({(o._meta.label, o.pk, p.pk) for o, p in zip(offered, people)}, set(
                        ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_OWN, offered=True)
                        .values_list('object_type', 'object_id', 'beneficiary_id')))
                    ObjectGrant.objects.all().delete()
                    model.objects.filter(pk__in=[c.pk for c in cards]).delete()

    def test_a_lot_forgets_the_share_of_a_card_that_left_it(self):
        """A lot shared as ONE, one of its cards shared with someone else too : that card gone, the lot is
        ceded as one again, and nobody hears of a lot that holds nothing of theirs."""
        from wama.common.models import ObjectGrant, ScopedVisibility
        from wama.common.services.sharing import partager, share_with_person
        first, extra = (User.objects.create_user(f'left_{i}', password='x') for i in range(2))
        for surface, route, account, model, _home in self._fleet():
            with self.subTest(surface=surface):
                lot, cards = _lot_de(model, account, 3)
                for card in cards:
                    share_with_person(account, card, model, first, 'read', surface=surface)
                share_with_person(account, cards[2], model, extra, 'read', surface=surface)
                partager(account, cards[2], ScopedVisibility.VIS_PUBLIC)
                self._delete_card(route, cards[2])
                lot.refresh_from_db()
                self.assertEqual(ScopedVisibility.VIS_PRIVATE, lot.visibility)
                self.assertEqual({first.pk}, set(ObjectGrant.in_force().filter(
                    object_type=lot._meta.label, object_id=lot.pk, beneficiary__isnull=False)
                    .values_list('beneficiary_id', flat=True)))
                self._post(self._route_for(route, 'batch_delete', [lot.pk]))
                self.assertEqual([(lot._meta.label, lot.pk)], list(ObjectGrant.objects.filter(
                    level=ObjectGrant.LEVEL_OWN, beneficiary=first, object_id__in=[lot.pk, *(c.pk for c in cards[:2])])
                    .values_list('object_type', 'object_id')))
                ObjectGrant.objects.all().delete()                 # the ids of the next app are the same

    def test_a_card_erased_by_any_path_takes_its_traces_along(self):
        """Not only by its gesture : a row deleted by a script or a scenario, an account that goes with all it
        has (`queue_duplication.follow_deletions`, 2026-12-27 : 6 195 traces of removed cards had piled up).
        The gesture itself forgets ONCE."""
        from unittest import mock

        from wama.common.models import InputProvenance, ObjectGrant
        from wama.common.utils import queue_duplication
        from wama.common.utils.provenance import record_provenance
        heir = User.objects.create_user('trace_heir', password='x')
        for surface, route, account, model, _home in self._fleet():
            with self.subTest(surface=surface):
                leaving = User.objects.create_user(f'leaving_{surface}'[:30], password='x')
                by_row, by_account = _lot_de(model, account, 2), _lot_de(model, leaving, 1)
                kept = by_row[1].pop()
                for lot, cards in (by_row, by_account):
                    for card in [*cards, *([kept] if lot is by_row[0] else [])]:
                        record_provenance(card, 'input_file', kind='temp', ref='temp/source.txt')
                    ObjectGrant.objects.create(object_type=lot._meta.label, object_id=lot.pk, beneficiary=heir,
                                               level='read', state=ObjectGrant.STATE_GRANTED)
                model.objects.filter(pk=by_row[1][0].pk).delete()
                leaving.delete()
                self.assertEqual({kept.pk}, set(InputProvenance.objects.filter(
                    app=model._meta.app_label, object_type=model.__name__).values_list('object_id', flat=True)))
                self.assertEqual([by_row[0].pk], list(ObjectGrant.in_force().filter(
                    object_type=by_row[0]._meta.label).values_list('object_id', flat=True)), 'closed, kept as a trace')
                ObjectGrant.objects.all().delete()
                with mock.patch.object(queue_duplication, '_forget_origins',
                                       wraps=queue_duplication._forget_origins) as forgotten:
                    self._delete_card(route, kept)
                self.assertEqual(1, forgotten.call_count)
                self.assertFalse(InputProvenance.objects.filter(
                    app=model._meta.app_label, object_type=model.__name__).exists())

    def _said_by(self, lot):
        """`({person: level}, scope)` as the lot's own line says it now."""
        from wama.common.models import ObjectGrant
        return (dict(ObjectGrant.in_force().filter(
            object_type=lot._meta.label, object_id=lot.pk, beneficiary__isnull=False,
            level__in=ObjectGrant.VISIBLE_LEVELS).values_list('beneficiary__username', 'level')),
            type(lot).objects.get(pk=lot.pk).visibility)

    def test_a_lot_says_what_its_cards_say_after_each_queue_gesture(self):
        """Isolated, moved, merged : a shared card stays in the queue of who received it, the lot it left no
        longer counts them, and its private sisters stay private. The right to collaborate asked on the lot of
        a card alone (`access_requests.request_access`) goes with the card, never to its new sisters."""
        from wama.common.models import ObjectGrant
        from wama.common.services.sharing import partager, share_with_person
        from wama.common.utils.batch_common import batch_model_for
        from wama.common.utils.scoping import can_edit
        first, extra = (User.objects.create_user(f'moved_{i}', password='x') for i in range(2))
        private, public = ({}, 'private'), ({}, 'public')
        for surface, route, account, model, _home in self._fleet():
            with self.subTest(surface=surface):
                lots = batch_model_for(model).objects
                gesture = lambda name, *args, **data: self.client.post(
                    self._route_for(route, name, list(args)), data)

                def lot_now(card):
                    return batch_of(model.objects.get(pk=card.pk))
                lot, cards = _lot_de(model, account, 3)
                share_with_person(account, cards[0], model, first, 'read', surface=surface)
                partager(account, cards[1], 'public')
                self.assertEqual(200, gesture('remove_from_batch', cards[0].pk).status_code)
                self.assertEqual(({'moved_0': 'read'}, 'private'), self._said_by(lot_now(cards[0])))
                self.assertEqual(public, self._said_by(lot), 'the lot it left')
                self.assertTrue(lots.visible_to(first).filter(pk=lot_now(cards[0]).pk).exists())

                other, (sister,) = _lot_de(model, account, 1)
                self.assertEqual(200, gesture('move_to_batch', cards[1].pk, batch_id=other.pk).status_code)
                self.assertEqual(public, self._said_by(other))
                self.assertEqual(private, self._said_by(lot))
                self.assertFalse(model.objects.visible_to(first).filter(pk=sister.pk).exists())

                asked, (alone,) = _lot_de(model, account, 1)
                share_with_person(account, alone, model, extra, 'read', surface=surface)
                ObjectGrant.in_force().filter(object_type=asked._meta.label, object_id=asked.pk).update(
                    level=ObjectGrant.LEVEL_COLLABORATE)
                self.assertEqual(200, self.client.post(self._route_for(route, 'merge', []), data={
                    'ids': [cards[0].pk, alone.pk]}).status_code)
                self.assertEqual(lot_now(alone).pk, lot_now(cards[0]).pk)
                self.assertEqual({'moved_0': 'read', 'moved_1': 'read'}, self._said_by(lot_now(alone))[0],
                                 'one card gives the right to collaborate, the lot does not')
                self.assertEqual([True, False], [can_edit(extra, model.objects.get(pk=c.pk))
                                                 for c in (alone, cards[0])])
                ObjectGrant.objects.all().delete()                 # the ids of the next app are the same

    def test_a_lot_never_opens_a_card_that_was_not_given(self):
        """The right to collaborate is read on the LOT too : a private card, or one given to read, that comes in
        is neither edited nor run by who collaborates on another (review of 2026-12-27) — and a move takes no
        right away, whoever sees the cards by their scope included."""
        from wama.common.models import ObjectGrant
        from wama.common.services.sharing import partager, partager_lot, share_with_person
        from wama.common.utils.scoping import can_edit
        guest = User.objects.create_user('lot_guest', password='x')
        surface, route, account, model, _home = next(iter(self._fleet()))
        may = lambda *cards: [can_edit(guest, model.objects.get(pk=c.pk)) for c in cards]
        move = lambda card, lot: self.assertEqual(200, self.client.post(
            self._route_for(route, 'move_to_batch', [card.pk]), {'batch_id': lot.pk}).status_code)
        lot, (worked, _other) = _lot_de(model, account, 2)
        share_with_person(account, lot, model, guest, 'collaborate', nature='lot', surface=surface)
        (_a, (secret,)), (_b, (read,)) = _lot_de(model, account, 1), _lot_de(model, account, 1)
        share_with_person(account, read, model, guest, 'read', surface=surface)
        move(secret, lot)
        self.assertEqual({'lot_guest': 'read'}, self._said_by(lot)[0], 'every card given, or the lot only reads')
        move(read, lot)
        self.assertEqual([True, True, False, False], may(worked, _other, secret, read))
        self.assertEqual({'lot_guest': 'read'}, self._said_by(lot)[0])
        # The line of the lot alone still says it : a private sister stays closed (`can_edit`).
        ObjectGrant.in_force().filter(object_type=lot._meta.label, object_id=lot.pk).update(level='collaborate')
        self.assertEqual([False], may(secret))
        # Collaborating on a lot everyone sees : no line on the cards, and the right stays when one leaves.
        opened_lot, seen = _lot_de(model, account, 3)
        partager_lot(account, opened_lot, model, 'public')
        ObjectGrant.objects.create(object_type=opened_lot._meta.label, object_id=opened_lot.pk, surface=surface,
                                   beneficiary=guest, level='collaborate', state=ObjectGrant.STATE_GRANTED,
                                   granted_by=account)
        self.client.post(self._route_for(route, 'remove_from_batch', [seen[0].pk]))
        self.assertEqual([True, True, True], may(*seen), 'the one that left included')
        _c, (also_public,) = _lot_de(model, account, 1)
        partager(account, also_public, 'public')
        move(also_public, opened_lot)
        self.assertEqual([True, True, True, False], may(*seen, also_public), 'seen, never given')

    def test_what_a_lot_gave_survives_the_removal_of_a_card_and_stops_when_one_stops(self):
        """Collaborating was given on the LOT alone (a request is answered there) : its cards keep it when one is
        removed. Two lines (a binder, a person) stay two ; the first card to stop ends it for the lot."""
        from datetime import timedelta

        from django.utils import timezone
        from wama.common.models import Binder, ObjectGrant
        from wama.common.services.access_requests import answer, request_access
        from wama.common.services.card_transfer import leave_lot
        from wama.common.services.sharing import share_with_person
        from wama.common.utils.scoping import can_edit
        guest = User.objects.create_user('kept_guest', password='x')
        surface, route, account, model, _home = next(iter(self._fleet()))
        may = lambda *cards: [can_edit(guest, model.objects.get(pk=c.pk)) for c in cards]
        lot, (stays, leaves) = _lot_de(model, account, 2)
        share_with_person(account, lot, model, guest, 'read', nature='lot', surface=surface)
        answer(account, request_access(guest, stays, 'collaborate', surface), True)
        leave_lot(leaves, account)
        self.assertEqual([True, True], may(stays, leaves))
        lot_lines = lambda: sorted(ObjectGrant.in_force().filter(
            object_type=lot._meta.label, object_id=lot.pk).values_list('level', 'through_binder__name'), key=str)
        # Read through a binder as well : a card given to read comes in, and no line of the lot says more.
        binder = Binder.objects.create(user=account, name='kept')
        ObjectGrant.objects.create(object_type=lot._meta.label, object_id=lot.pk, surface=surface, beneficiary=guest,
                                   level='read', state=ObjectGrant.STATE_GRANTED, through_binder=binder)
        ObjectGrant.objects.create(object_type=model._meta.label, object_id=stays.pk, surface=surface,
                                   beneficiary=guest, level='read', state=ObjectGrant.STATE_GRANTED,
                                   through_binder=binder)
        _a, (read,) = _lot_de(model, account, 1)
        share_with_person(account, read, model, guest, 'read', surface=surface)
        move = lambda card: self.client.post(self._route_for(route, 'move_to_batch', [card.pk]), {'batch_id': lot.pk})
        move(read)
        self.assertEqual([('read', 'kept'), ('read', None)], lot_lines())
        self.assertEqual([True, False], may(stays, read))
        # Both given, one until tomorrow : the lot is seen as long as the other, worked on until tomorrow.
        soon = timezone.now() + timedelta(days=1)
        share_with_person(account, model.objects.get(pk=read.pk), model, guest, 'collaborate', surface=surface, until=soon)
        self.assertEqual({('read', None), ('collaborate', soon)}, set(ObjectGrant.in_force().filter(
            object_type=lot._meta.label, object_id=lot.pk, through_binder=None).values_list('level', 'expires_at')))

    def test_collaborating_on_one_card_opens_neither_its_sister_nor_what_it_leaves(self):
        from wama.common.models import ObjectGrant
        from wama.common.services.access_requests import revoke
        from wama.common.services.sharing import share_with_person
        from wama.common.utils.scoping import can_edit
        guest = User.objects.create_user('one_guest', password='x')
        surface, _route, account, model, _home = next(iter(self._fleet()))
        lot, (worked, read) = _lot_de(model, account, 2)
        share_with_person(account, read, model, guest, 'read', surface=surface)
        share_with_person(account, worked, model, guest, 'collaborate', surface=surface)
        self.assertEqual([True, False], [can_edit(guest, c) for c in (worked, read)])
        for card in (worked, read):
            self.assertEqual({'one_guest': 'read'}, self._said_by(lot)[0])
            revoke(account, ObjectGrant.in_force().get(object_type=model._meta.label, object_id=card.pk),
                   consented=True)
        self.assertEqual({}, self._said_by(lot)[0], 'an empty lot stayed in their queue')

    def test_a_collaboration_granted_on_request_holds_on_the_cards_that_were_given(self):
        """The request is answered on the lot : the right is written on its cards. It neither goes when someone
        else, or another card, is withdrawn, nor lasts longer than the share, nor opens a sister later made public ;
        and choosing « read » again takes it back."""
        from datetime import timedelta

        from django.utils import timezone
        from wama.common.models import ObjectGrant
        from wama.common.services.access_requests import answer, request_access, revoke
        from wama.common.services.sharing import partager, share_with_person
        from wama.common.utils.scoping import can_edit
        guest, second = (User.objects.create_user(f'granted_{i}', password='x') for i in range(2))
        surface, _route, account, model, _home = next(iter(self._fleet()))
        may = lambda *cards: [can_edit(guest, model.objects.get(pk=c.pk)) for c in cards]
        lines = lambda thing, who: ObjectGrant.in_force().filter(
            object_type=thing._meta.label, object_id=thing.pk, beneficiary=who)
        ask = lambda card: answer(account, request_access(guest, card, 'collaborate', surface), True)
        with self.subTest('another person, another card withdrawn'):
            lot, (kept, gone) = _lot_de(model, account, 2)
            for who in (guest, second):
                share_with_person(account, lot, model, who, 'read', nature='lot', surface=surface)
            # As it was written until 2026-12-27 : on the lot alone.
            lines(lot, guest).update(level='collaborate')
            revoke(account, lines(kept, second).get(), consented=True)
            self.assertEqual([True, True], may(kept, gone))
            revoke(account, lines(gone, guest).get(), consented=True)
            self.assertEqual([True, False], may(kept, gone))
        with self.subTest('never longer than the share'):
            soon = timezone.now() + timedelta(days=1)
            _lot, (brief,) = _lot_de(model, account, 1)
            share_with_person(account, brief, model, guest, 'read', surface=surface, until=soon)
            ask(brief)
            self.assertEqual([True], may(brief))
            self.assertEqual({soon}, set(lines(brief, guest).values_list('expires_at', flat=True)))
        with self.subTest('a sister never given'):
            lot, (given, sister) = _lot_de(model, account, 2)
            share_with_person(account, given, model, guest, 'read', surface=surface)
            ask(given)
            self.assertEqual({'read'}, set(lines(lot, guest).values_list('level', flat=True)))
            partager(account, sister, 'public')
            self.assertEqual([True, False], may(given, sister))
            share_with_person(account, given, model, guest, 'read', surface=surface)
            self.assertEqual([False], may(given), 'read, chosen again, left the right to change it')
        with self.subTest('read chosen again'):
            lot, cards = _lot_de(model, account, 2)
            share_with_person(account, lot, model, guest, 'read', nature='lot', surface=surface)
            ask(cards[0])
            self.assertEqual([True, True], may(*cards))
            share_with_person(account, lot, model, guest, 'read', nature='lot', surface=surface)
            self.assertEqual([False, False], may(*cards))
            # The lot said two things : seen without end, worked on until the first card stops.
            for card, until in zip(cards, (soon, None)):
                share_with_person(account, card, model, guest, 'collaborate', surface=surface, until=until)
            self.assertEqual(2, lines(lot, guest).count())
            share_with_person(account, lot, model, guest, 'read', nature='lot', surface=surface)
            self.assertEqual([False, False], may(*cards))

    def test_a_right_written_on_the_lot_alone_is_neither_lost_nor_widened(self):
        """What a lot says alone (written so until 2026-12-27) goes to its cards BEFORE any gesture realigns it."""
        from datetime import timedelta

        from django.utils import timezone
        from wama.common.models import Binder, ObjectGrant
        from wama.common.services.access_requests import AccessRequestRefused, answer, request_access, revoke
        from wama.common.services.sharing import partager, share_with_person
        from wama.common.utils.scoping import can_edit
        guest = User.objects.create_user('old_format', password='x')
        surface, _route, account, model, _home = next(iter(self._fleet()))
        may = lambda *cards: [can_edit(guest, model.objects.get(pk=c.pk)) for c in cards]
        lines = lambda thing: ObjectGrant.in_force().filter(
            object_type=thing._meta.label, object_id=thing.pk, beneficiary=guest)
        with self.subTest('the scope of a card changes'):
            lot, (given, sister) = _lot_de(model, account, 2)
            share_with_person(account, given, model, guest, 'read', surface=surface)
            lines(lot).update(level='collaborate')
            partager(account, sister, 'public')
            self.assertEqual([True, False], may(given, sister))
            partager(account, model.objects.get(pk=sister.pk), 'private')
            self.assertEqual([True, False], may(given, sister))
        with self.subTest('the card received by a binder is taken back'):
            lot, (card,) = _lot_de(model, account, 1)
            binder = Binder.objects.create(user=account, name='gave it')
            for thing, level, through in ((card, 'read', binder), (lot, 'read', binder), (lot, 'collaborate', None)):
                ObjectGrant.objects.create(object_type=thing._meta.label, object_id=thing.pk, surface=surface,
                                           beneficiary=guest, level=level, state='granted', granted_by=account,
                                           through_binder=through)
            revoke(account, lines(card).get(), consented=True)
            self.assertFalse(lines(card).exists() or lines(lot).exists())
        with self.subTest('the lot shared again keeps its longest card'):
            lot, cards = _lot_de(model, account, 2)
            ends = [timezone.now() + timedelta(days=n) for n in (1, 9)]
            for card, until in zip(cards, ends):
                share_with_person(account, card, model, guest, 'collaborate', surface=surface, until=until)
            share_with_person(account, lot, model, guest, 'collaborate', nature='lot', surface=surface)
            self.assertEqual({('collaborate', ends[0]), ('read', ends[1])},
                             set(lines(lot).values_list('level', 'expires_at')))
        with self.subTest('nothing is shared any more when the owner answers'):
            lot, (card,) = _lot_de(model, account, 1)
            share_with_person(account, card, model, guest, 'read', surface=surface)
            asked = request_access(guest, card, 'collaborate', surface)
            revoke(account, lines(card).get(), consented=True)
            with self.assertRaises(AccessRequestRefused):
                answer(account, asked, True)
            asked.refresh_from_db()
            self.assertEqual('requested', asked.state)

    def test_the_queue_says_which_cards_of_a_received_lot_may_be_changed(self):
        from unittest import mock

        from wama.common.models import Notification
        from wama.common.services.access_requests import answer, request_access
        from wama.common.services.reception import entry_arrangement
        from wama.common.services.sharing import persons_of, share_with_person
        guest = User.objects.create_user('partly', password='x')
        surface, _route, account, model, _home = next(iter(self._fleet()))
        with self.subTest('one card received : the lot is shown as that card'):
            lot, (given, _hidden) = _lot_de(model, account, 2)
            share_with_person(account, given, model, guest, 'read', surface=surface)
            answer(account, request_access(guest, given, 'collaborate', surface), True)
            said = entry_arrangement(guest, lot, {})
            self.assertEqual(('collaborate', set()), (said['share_mode'], said['worked_cards']))
        with self.subTest('two cards received, one to work on'):
            lot, (worked, read) = _lot_de(model, account, 2)
            for card, level in ((worked, 'collaborate'), (read, 'read')):
                share_with_person(account, card, model, guest, level, surface=surface)
            said = entry_arrangement(guest, lot, {})
            self.assertEqual(('read', {worked.pk}), (said['share_mode'], said['worked_cards']))
            self.assertIn('Collaboration sur 1 card', said['share_label'])
            self.assertEqual(1, entry_arrangement(account, lot, {})['collaborators'], 'the owner is not told')
            (person,) = persons_of(lot)
            self.assertEqual(('read', True), (person['mode']['key'], person['partly']))
        with self.subTest('three cards, two received : the answer says how many'):
            lot, cards = _lot_de(model, account, 3)
            for card in cards[:2]:
                share_with_person(account, card, model, guest, 'read', surface=surface)
            answer(account, request_access(guest, cards[0], 'collaborate', surface), True)
            self.assertIn('les 2 cards que vous en voyez',
                          Notification.objects.filter(recipient=guest, kind='access_granted').latest('pk').body)
        with self.subTest('a private lot costs nothing more'):
            lot, _cards = _lot_de(model, account, 2)
            with mock.patch('wama.common.services.access_requests.collaborators_of', side_effect=AssertionError):
                self.assertEqual({}, entry_arrangement(account, lot, {}))

    def test_a_lot_keeps_the_scope_of_the_sister_that_stays_open(self):
        from wama.common.models import Project, ProjectMembership
        from wama.common.services.sharing import partager
        surface, _route, account, model, _home = next(iter(self._fleet()))
        project = Project.objects.create(code='LOT_SISTER', name='Lot sister', owner=account)
        ProjectMembership.objects.get_or_create(project=project, user=account, defaults={'role': 'viewer'})
        lot, (wide, narrow) = _lot_de(model, account, 2)
        partager(account, wide, 'public')
        for visibility, target in (('project', project.pk), ('private', None)):
            with self.subTest(visibility=visibility):
                partager(account, model.objects.get(pk=narrow.pk), visibility, project_id=target)
                self.assertEqual('public', type(lot).objects.get(pk=lot.pk).visibility,
                                 'the public card left the queue of everyone')

    def test_the_new_owner_is_told_who_else_keeps_the_card(self):
        from wama.common.models import Notification
        from wama.common.services.card_transfer import transfer_card
        from wama.common.services.sharing import share_with_person
        heir, other = (User.objects.create_user(f'heir_{i}', password='x') for i in range(2))
        surface, _route, account, model, _home = next(iter(self._fleet()))
        for readers, said in (((heir,), 'Elle est privée'), ((heir, other), 'Elle reste partagée')):
            with self.subTest(readers=len(readers)):
                _lot, (card,) = _lot_de(model, account, 1)
                for reader in readers:
                    share_with_person(account, card, model, reader, 'read', surface=surface)
                with self.captureOnCommitCallbacks(execute=True):
                    transfer_card(account, model.objects.get(pk=card.pk), heir, consent=True)
                body = Notification.objects.filter(recipient=heir, kind='card_transferred').latest('pk').body
                self.assertIn(said, body)

    def test_a_binder_shared_to_collaborate_opens_only_what_it_holds(self):
        from wama.common.models import Binder, ObjectGrant
        from wama.common.services.binder_sharing import _give_person
        from wama.common.services.sharing import share_with_person
        from wama.common.utils.scoping import can_edit
        guest = User.objects.create_user('binder_guest', password='x')
        surface, _route, account, model, _home = next(iter(self._fleet()))
        lot, (held, outside) = _lot_de(model, account, 2)
        share_with_person(account, outside, model, guest, 'read', surface=surface)
        binder = Binder.objects.create(user=account, name='holds one')
        _give_person(binder, [lot, held], ObjectGrant(beneficiary=guest, level='collaborate'))
        self.assertEqual([True, False], [can_edit(guest, c) for c in (held, outside)])

    def test_a_request_waiting_on_a_lot_of_one_follows_its_card(self):
        from datetime import timedelta

        from django.utils import timezone
        from wama.common.services.access_requests import answer, request_access
        from wama.common.services.sharing import share_with_person
        from wama.common.utils.scoping import can_edit
        guest = User.objects.create_user('asking_guest', password='x')
        surface, route, account, model, _home = next(iter(self._fleet()))
        (_home_lot, (asked,)), (lot, (sister,)) = _lot_de(model, account, 1), _lot_de(model, account, 1)
        soon = timezone.now() + timedelta(days=1)
        for card in (asked, sister):
            share_with_person(account, card, model, guest, 'read', surface=surface, until=soon)
        waiting = request_access(guest, asked, 'collaborate', surface)
        self.client.post(self._route_for(route, 'move_to_batch', [asked.pk]), {'batch_id': lot.pk})
        waiting.refresh_from_db()
        answer(account, waiting, True)
        self.assertEqual([True, False], [can_edit(guest, model.objects.get(pk=c.pk)) for c in (asked, sister)])
        self.assertEqual(soon, waiting.expires_at, 'the share of the card ends then')

    def test_a_lot_lasts_as_long_as_its_cards_and_opens_as_wide(self):
        from datetime import timedelta

        from django.utils import timezone
        from wama.common.models import ObjectGrant, OrgUnit, Project
        from wama.common.services.sharing import _poser, partager, share_with_person
        guest = User.objects.create_user('lasting_guest', password='x')
        surface, route, account, model, _home = next(iter(self._fleet()))
        lot, (brief, _other) = _lot_de(model, account, 2)
        share_with_person(account, brief, model, guest, 'read', surface=surface,
                          until=timezone.now() + timedelta(days=1))
        _a, (lasting,) = _lot_de(model, account, 1)
        share_with_person(account, lasting, model, guest, 'read', surface=surface)
        project = Project.objects.create(code='LOT_SCOPE', name='Lot scope', owner=account)
        for thing in (lot, brief):
            _poser(thing, 'project', None, project.pk, account)
        partager(account, lasting, 'public')
        self.client.post(self._route_for(route, 'move_to_batch', [lasting.pk]), {'batch_id': lot.pk})
        [line] = ObjectGrant.in_force().filter(object_type=lot._meta.label, object_id=lot.pk, beneficiary=guest)
        self.assertIsNone(line.expires_at, 'the lot would leave their queue with the card in it')
        self.assertEqual('public', type(lot).objects.get(pk=lot.pk).visibility, 'the widest : a lot has only one')
        # A unit above the other covers it.
        lab = OrgUnit.objects.create(code='LOT_LAB', name='Lab', unit_type='labo')
        team = OrgUnit.objects.create(code='LOT_TEAM', name='Team', unit_type='equipe', parent=lab)
        team_lot, (of_team,) = _lot_de(model, account, 1)
        _b, (of_lab,) = _lot_de(model, account, 1)
        for thing, unit in ((team_lot, team), (of_team, team), (of_lab, lab)):
            _poser(thing, 'unit', unit.pk, None, account)
        self.client.post(self._route_for(route, 'move_to_batch', [of_lab.pk]), {'batch_id': team_lot.pk})
        self.assertEqual(lab.pk, type(team_lot).objects.get(pk=team_lot.pk).scope_org_unit_id)

    def test_moving_a_card_tells_nobody_and_no_binder_takes_it_for_a_withdrawal(self):
        from wama.common.models import Binder, Notification, ObjectGrant
        from wama.common.services.binder_sharing import _withheld
        from wama.common.services.sharing import partager, share_with_person
        guest = User.objects.create_user('quiet_guest', password='x')
        surface, route, account, model, _home = next(iter(self._fleet()))
        binder = Binder.objects.create(user=account, name='quiet')
        home, (alone,) = _lot_de(model, account, 1)
        lot, cards = _lot_de(model, account, 2)
        for card in (alone, cards[0]):
            share_with_person(account, card, model, guest, 'read', surface=surface)
        partager(account, cards[0], 'public')
        ObjectGrant.in_force().update(through_binder=binder)
        Notification.objects.all().delete()
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self._route_for(route, 'remove_from_batch', [cards[0].pk]))
            self.client.post(self._route_for(route, 'move_to_batch', [alone.pk]), {'batch_id': lot.pk})
        self.assertFalse(type(home).objects.filter(pk=home.pk).exists(), 'the lot it left was emptied')
        self.assertEqual([], list(Notification.objects.filter(recipient=guest).values_list('title', flat=True)))
        self.assertEqual((set(), set()), (_withheld(binder, guest) - {(home._meta.label, home.pk)}, _withheld(binder)),
                         'only the lot that is gone')
        self.assertEqual({'quiet_guest': 'read'}, self._said_by(lot)[0])

    def test_a_card_opened_to_a_scope_leaves_its_private_sister_out_of_the_cession(self):
        """The scope of ONE card is posted on its lot too (`sharing.partager`)."""
        from unittest import mock

        from wama.common.models import ScopedVisibility
        from wama.common.services.sharing import partager
        heir = User.objects.create_user('scope_heir', password='x', is_staff=True, is_superuser=True)
        for surface, route, account, model, _home in self._fleet():
            with self.subTest(surface=surface), mock.patch(
                    'wama.accounts.permissions.administrators', return_value=[heir]):
                lot, (opened, private) = _lot_de(model, account, 2)
                partager(account, opened, ScopedVisibility.VIS_PUBLIC)
                self.assertTrue(self._question(surface, 'lot', lot.pk)['shared']['partial'])
                answer = self._post(self._route_for(route, 'batch_delete', [lot.pk])).json()
                self.assertEqual(['scope_heir'], answer['heirs'])
                self.assertEqual([True, False], self._there(opened, private))

    def test_a_lot_already_waiting_for_an_answer_is_not_split(self):
        from wama.common.models import ObjectGrant
        from wama.common.services.card_transfer import relinquish_element, relinquish_lot
        from wama.common.services.sharing import share_with_person
        heir = User.objects.create_user('waiting_heir', password='x')
        surface, _route, account, model, _home = next(iter(self._fleet()))
        for level in (ObjectGrant.LEVEL_REMOVE, ObjectGrant.LEVEL_OWN):
            with self.subTest(level=level):
                lot, cards = _lot_de(model, account, 2)
                share_with_person(account, cards[0], model, heir, 'read', surface=surface)
                ObjectGrant.objects.create(
                    object_type=lot._meta.label, object_id=lot.pk, surface=surface, beneficiary=heir,
                    level=level, offered=True, state=ObjectGrant.STATE_OFFERED, granted_by=account)
                self.assertTrue(relinquish_lot(lot, model).get('already'))
                self.assertTrue(relinquish_element(cards[0]).get('already'), 'nor by the retention, card by card')
                self.assertEqual({lot.pk}, {batch_of(model.objects.get(pk=c.pk)).pk for c in cards})

    def test_a_lot_partly_shared_moves_whole_or_not_at_all(self):
        from unittest import mock

        from wama.common.services.sharing import share_with_person
        heir = User.objects.create_user('refused_heir', password='x')
        for surface, route, account, model, _home in self._fleet():
            if not any(f.name == 'status' for f in model._meta.concrete_fields):
                continue
            with self.subTest(surface=surface):
                lot, cards = _lot_de(model, account, 3)
                for card in cards[:2]:
                    share_with_person(account, card, model, heir, 'read', surface=surface)
                model.objects.filter(pk=cards[1].pk).update(status='RUNNING')
                self.assertIn('arrêtez-le', self._question(surface, 'lot', lot.pk)['shared']['refused'])
                with mock.patch('wama.common.services.sharing._tell_person') as told:
                    r = self.client.post(self._route_for(route, 'batch_delete', [lot.pk]))
                self.assertEqual(409, r.status_code)
                self.assertFalse(told.called, 'nobody is written to about an offer that does not exist')
                self.assertEqual([True] * 4, self._there(lot, *cards))
                self.assertEqual({lot.pk}, {batch_of(model.objects.get(pk=c.pk)).pk for c in cards})

    def test_what_was_drawn_and_is_running_stays_and_the_window_said_so(self):
        for surface, route, account, model, _home in self._fleet():
            if not any(f.name == 'status' for f in model._meta.concrete_fields):
                continue
            with self.subTest(surface=surface):
                card = _instance(model, account)
                copy = self._drawn(model, account, card)
                model.objects.filter(pk=copy.pk).update(status='RUNNING')
                [name] = self._question(surface, 'element', card.pk)['drawn']
                self.assertIn('en cours : il restera', name)
                answer = self.client.post(reverse(route, args=[card.pk]), {'drawn': '1'}).json()
                self.assertEqual([False, True], self._there(card, copy))
                self.assertIn('traitement en cours', answer['drawn']['message'])

    def test_the_window_says_what_will_happen_to_each_drawn_element(self):
        from wama.common.models import ObjectGrant
        from wama.common.services.sharing import share_with_person
        heir = User.objects.create_user('noted_heir', password='x')
        surface, _route, account, model, _home = next(iter(self._fleet()))
        card = _instance(model, account)
        plain, shared = self._drawn(model, account, card), self._drawn(model, account, card)
        asset = self._drawn(model, account, card, asset=True)
        share_with_person(account, shared, model, heir, 'read', surface=surface)
        names = self._question(surface, 'element', card.pk)['drawn']
        self.assertEqual([0, 1, 1], sorted(n.count('(') for n in names), names)
        self.assertEqual(1, sum('partagé : cédé' in n for n in names))
        self.assertEqual(1, sum('avec son fichier' in n for n in names))
        ObjectGrant.objects.create(object_type=asset._meta.label, object_id=asset.pk, beneficiary=heir,
                                   level='read', state=ObjectGrant.STATE_GRANTED, granted_by=account)
        names = self._question(surface, 'element', card.pk)['drawn']
        self.assertEqual((2, 0), (sum('partagé : cédé' in n for n in names),
                                  sum('avec son fichier' in n for n in names)),
                         'a shared asset is ceded as a shared card is (2026-12-27) : the window says so')
        self.assertTrue(plain.pk)

    def test_a_shared_track_is_ceded_when_its_source_goes_with_what_was_drawn(self):
        from wama.common.services.sharing import share_with_person
        heir = User.objects.create_user('drawn_heir', password='x')
        surface, route, account, model, _home = next(iter(self._fleet()))
        card = _instance(model, account)
        _lot, (copy,) = _lot_de(model, account, 1)
        from wama.common.models import LineageLink
        from wama.common.services import lineage
        lineage.record(copy, source=card, relation=LineageLink.RELATION_COPY, user=account)
        share_with_person(account, copy, model, heir, 'read', surface=surface)
        answer = self.client.post(reverse(route, args=[card.pk]), {'drawn': '1'}).json()
        self.assertEqual([False, True], self._there(card, copy), 'what others received lives on')
        self.assertIn('dessaisissez', answer['drawn']['message'])

    def test_the_assistant_reads_the_same_question_and_ticks_the_same_box(self):
        from wama.tool_api import execute_tool
        surface, _route, account, model, _home = next(iter(self._fleet()))
        card = _instance(model, account)
        copy, asset = self._drawn(model, account, card), self._drawn(model, account, card, asset=True)
        said = execute_tool('preview_freed_files', {'app': surface, 'pk': card.pk}, account)
        self.assertEqual((2, ''), (len(said['drawn']), said['shared']['text']), said)
        done = execute_tool('delete_item', {'app': surface, 'pk': card.pk, 'with_drawn': True}, account)
        self.assertEqual((True, 2), (done.get('deleted'), done['drawn']['removed']), done)
        self.assertEqual([False, False, False], self._there(card, copy, asset))
        lot, (card,) = _lot_de(model, account, 1)
        asset = self._drawn(model, account, card, asset=True)
        done = execute_tool('delete_batch', {'app': surface, 'batch_id': lot.pk, 'confirm': True}, account)
        self.assertNotIn('drawn', done)
        self.assertEqual([False, True], self._there(card, asset), 'not asked, not taken')

    def _designated_by(self, card, files):
        """Les témoins que `card` désigne encore (ses champs fichier)."""
        card.refresh_from_db()
        names = {str(getattr(card, f.name) or '') for f in card._meta.concrete_fields
                 if isinstance(f, models.FileField)}
        return [p for p in files if p.relative_to(self.tmp).as_posix() in names]


class DuplicatingAndRestartingKeepFilesTest(TestCase):
    """« Dupliquer » PARTAGE les fichiers ; « Relancer » ne détruit rien qu'il ne possède seul.

    Né le 2026-09-22 (plan de robustesse, H et F). Mêmes témoins, même parc, même lecture des
    routes (`route_variants`) que le contrat de suppression — rien n'y nomme une app.
      H — la copie est UNE nouvelle card, qui désigne les fichiers de l'original au lieu de les
          recopier : aucun fichier ne s'ajoute sur le disque ;
      F — relancer une card n'efface ni une entrée qu'elle ne fait que RÉFÉRENCER, ni un fichier
          qu'une copie partage encore. (Les vues de relance effacent l'ancienne sortie : c'est
          là que se loge le risque.)
    """

    _account_for = SuppressionDansChaqueAppTest._compte_pour
    setUp = DeletingACardRemovesTheFilesItOwnsTest.setUp
    _witness = DeletingACardRemovesTheFilesItOwnsTest._witness
    _fleet = DeletingACardRemovesTheFilesItOwnsTest._fleet
    _route_for = DeletingACardRemovesTheFilesItOwnsTest._route_for
    _post = DeletingACardRemovesTheFilesItOwnsTest._post
    _delete_card = DeletingACardRemovesTheFilesItOwnsTest._delete_card

    def _files_on_disk(self):
        return sorted(p for p in Path(self.tmp).rglob('*') if p.is_file())

    def test_duplicating_shares_the_files_instead_of_copying_them(self):
        for surface, route, account, model, app_home in self._fleet():
            with self.subTest(surface=surface):
                original, files = self._witness(model, account, app_home)
                url = self._route_for(route, 'duplicate', [original.pk])
                self.assertTrue(url, 'pas de « Dupliquer » — le geste manque à cette app')
                before_rows = set(model.objects.filter(pk__gt=0).values_list('pk', flat=True))
                before_disk = self._files_on_disk()
                self._post(url)
                new_rows = model.objects.exclude(pk__in=before_rows)
                self.assertEqual(1, new_rows.count(), 'la duplication doit créer UNE card')
                copy = new_rows.get()
                self.assertEqual(before_disk, self._files_on_disk(),
                                 'la duplication a recopié des fichiers au lieu de les partager')
                originals = {str(getattr(original, f.name) or '') for f in model._meta.concrete_fields
                             if isinstance(f, models.FileField)}
                for f in model._meta.concrete_fields:
                    name = str(getattr(copy, f.name) or '') if isinstance(f, models.FileField) else ''
                    if name:
                        self.assertIn(name, originals, f'la copie désigne un fichier inconnu ({f.name})')

    def test_a_copy_says_its_origin_and_takes_it_along_when_it_leaves(self):
        """La FILIATION (`ROUTE §10.7.17` marche ③, 2026-12-26), par la route du menu d'une card : ⧉ garde
        sa parenté (`WAMA_COLLABORATION` V2), dite des deux côtés ; retirer la copie emporte ses liens ET
        ses traces de provenance (elles restaient, et nommaient une card retirée) ; retirer l'original
        laisse à la copie de quoi dire d'où elle vient. La copie d'une card REÇUE ne nomme ni la card ni
        le fichier de l'autre compte."""
        from wama.common.models import InputProvenance, LineageLink
        from wama.common.utils.provenance import record_provenance
        from wama.common.utils.queue_duplication import duplicate_instance
        owner = User.objects.create_user('lineage_card_owner', password='x')

        def lineage(surface, card):
            r = self.client.get(reverse('common:api_lineage'), {'surface': surface, 'pk': card.pk})
            self.assertEqual(200, r.status_code, r.content[:300])
            return r.json()

        def said(rows, relation):
            return [row for row in rows if row['relation'] == relation]

        for surface, route, account, model, app_home in self._fleet():
            with self.subTest(surface=surface):
                original, files = self._witness(model, account, app_home)
                if files:
                    field = next(f.name for f in model._meta.concrete_fields if isinstance(f, models.FileField))
                    record_provenance(original, field, kind='url', ref='https://example.org/a.wav')
                before = set(model.objects.values_list('pk', flat=True))
                self._post(self._route_for(route, 'duplicate', [original.pk]))
                copy = model.objects.exclude(pk__in=before).get()
                (origin,) = said(lineage(surface, copy)['origins'], 'copy')
                self.assertEqual(original.pk, origin['pk'])
                self.assertTrue(origin['url'], 'sans page, le clic n’ouvre rien')
                (issued,) = said(lineage(surface, original)['issued'], 'copy')
                self.assertEqual(copy.pk, issued['pk'])

                self._delete_card(route, copy)
                self.assertEqual([], lineage(surface, original)['issued'])
                gone = dict(app=model._meta.app_label, object_type=model.__name__, object_id=copy.pk)
                self.assertFalse(InputProvenance.objects.filter(**gone).exists(), 'traces d’une card retirée')
                self.assertFalse(LineageLink.objects.filter(
                    derived_app=gone['app'], derived_object_type=gone['object_type'],
                    derived_object_id=str(copy.pk)).exists(), 'liens d’une card retirée')

                other = duplicate_instance(original)
                self._delete_card(route, original)
                (origin,) = said(lineage(surface, other)['origins'], 'copy')
                self.assertIn('(retirée)', origin['text'])
                self.assertNotIn('url', origin)

                theirs, _files = self._witness(model, owner, app_home.replace(
                    f'users/{account.id}/', f'users/{owner.id}/'))
                self.assertEqual(404, self.client.get(reverse('common:api_lineage'), {
                    'surface': surface, 'pk': theirs.pk}).status_code, 'la card PRIVÉE d’autrui se lit')
                mine = duplicate_instance(theirs, for_user=account)
                view = lineage(surface, mine)
                self.assertEqual(["Copie d'une card d'un autre compte"],
                                 [row['text'] for row in said(view['origins'], 'copy')])
                self.assertNotIn(f'users/{owner.id}/', str(view), 'le fichier de l’autre compte est nommé')

    def test_a_received_card_is_duplicated_into_the_requesters_own_card(self):
        """« Dupliquer » une card REÇUE (2026-10-01, `WAMA_COLLABORATION §3bis`, mode lecture) : la
        copie appartient à celui qui duplique, elle est privée, et chacun de ses fichiers est une
        COPIE chez lui — le propriétaire peut supprimer les siens sans casser la copie. Les
        originaux ne bougent pas. Contre-épreuve : la card PRIVÉE d'autrui reste introuvable."""
        from wama.common.utils.media_paths import app_media_dir
        owner = User.objects.create_user('received_card_owner', password='x')
        for surface, route, account, model, _home in self._fleet():
            with self.subTest(surface=surface):
                owner_home = app_media_dir(model._meta.app_label, owner.id, 'output')
                original, files = self._witness(model, owner, owner_home)
                if not files:
                    continue
                url = self._route_for(route, 'duplicate', [original.pk])
                refused = self.client.post(url, data='{}', content_type='application/json')
                self.assertEqual(404, refused.status_code, 'la card PRIVÉE d’autrui a été dupliquée')

                model.objects.filter(pk=original.pk).update(visibility='public')
                before_rows = set(model.objects.values_list('pk', flat=True))
                self._post(url)
                copy = model.objects.exclude(pk__in=before_rows).get()
                self.assertEqual(account.pk, copy.user_id, 'la copie doit appartenir au demandeur')
                self.assertEqual('private', copy.visibility, 'la copie naît privée')
                mine = app_media_dir(model._meta.app_label, account.id, '')
                for f in model._meta.concrete_fields:
                    name = str(getattr(copy, f.name) or '') if isinstance(f, models.FileField) else ''
                    if name:
                        self.assertTrue(name.startswith(mine), f'{f.name} désigne {name}, pas un '
                                        'fichier du demandeur')
                        self.assertTrue((Path(self.tmp) / name).exists(), f'{f.name} : copie absente')
                self.assertEqual([], [p.name for p in files if not p.exists()],
                                 'les fichiers du propriétaire ont bougé')

    def test_restarting_never_destroys_a_referenced_input_nor_a_shared_file(self):
        from unittest import mock
        from wama.common.utils.queue_duplication import duplicate_instance
        started = 0
        with mock.patch('celery.app.task.Task.apply_async',
                        return_value=mock.Mock(id='tache-de-test')) as dispatch:
            for surface, route, account, model, app_home in self._fleet():
                with self.subTest(surface=surface):
                    # Une card dont les fichiers sont RÉFÉRENCÉS (le temp de l'utilisateur)…
                    referenced, ref_files = self._witness(model, account,
                                                          f'users/{account.id}/temp')
                    # …et une card dont les fichiers sont PARTAGÉS avec une copie.
                    shared, shared_files = self._witness(model, account, app_home)
                    duplicate_instance(shared)
                    for card in (referenced, shared):
                        url = self._route_for(route, 'start', [card.pk])
                        self.assertTrue(url, 'pas de « Démarrer » — le geste manque à cette app')
                        dispatch.reset_mock()
                        self.client.post(url, data='{}', content_type='application/json')
                        started += int(dispatch.called)
                    lost = [p.name for p in ref_files + shared_files if not p.exists()]
                    self.assertEqual([], lost, 'relancer a détruit un fichier référencé ou partagé')
        # Non-vacuité : une vue de démarrage peut refuser un témoin minimal (format absent,
        # prompt vide…) sans rien toucher — le contrat ne mesurerait alors que des refus.
        self.assertGreater(started, 0, 'aucun démarrage n’a réellement eu lieu : contrat vide')
        print(f'\n[relance : {started} démarrage(s) réellement lancé(s) sur les témoins]')


class TransferringACardTest(TestCase):
    """« Transférer à… » (2026-10-01, `WAMA_COLLABORATION §3bis`) — sur CHAQUE app, sans en nommer :
    la card change de propriétaire ; ce qu'elle POSSÉDAIT est DÉPLACÉ chez le nouveau, ce qu'elle
    ne faisait que DÉSIGNER est COPIÉ (l'ancien garde l'original). Elle naît privée chez lui."""

    _account_for = SuppressionDansChaqueAppTest._compte_pour
    setUp = DeletingACardRemovesTheFilesItOwnsTest.setUp
    _witness = DeletingACardRemovesTheFilesItOwnsTest._witness
    _fleet = DeletingACardRemovesTheFilesItOwnsTest._fleet

    def _transfer(self, surface, pk, to, consent=False):
        data = {'surface': surface, 'pk': pk, 'to': to}
        if consent:
            data['consent'] = '1'
        return self.client.post(reverse('common:api_transfer'), data)

    def test_owned_files_move_and_designated_files_are_copied(self):
        from wama.common.utils.media_paths import app_media_dir
        recipient = User.objects.create_user('transfer_recipient', password='x',
                                             email='recipient@example.org')
        for surface, _route, account, model, app_home in self._fleet():
            with self.subTest(surface=surface):
                owned, owned_files = self._witness(model, account, app_home)
                if not owned_files:
                    continue
                res = self._transfer(surface, owned.pk, 'transfer_recipient').json()
                self.assertTrue(res.get('transferred'), res)
                owned.refresh_from_db()
                self.assertEqual(recipient.pk, owned.user_id)
                self.assertEqual('private', owned.visibility)
                theirs = app_media_dir(model._meta.app_label, recipient.pk, '')
                for f in model._meta.concrete_fields:
                    name = str(getattr(owned, f.name) or '') if isinstance(f, models.FileField) else ''
                    if name:
                        self.assertTrue(name.startswith(theirs), f'{f.name} : {name}')
                        self.assertTrue((Path(self.tmp) / name).exists(), f'{f.name} : absent')
                self.assertEqual([], [p.name for p in owned_files if p.exists()],
                                 'un fichier POSSÉDÉ est déplacé, pas laissé à l’ancien')

                temp = f'users/{account.id}/temp'
                designating, ref_files = self._witness(model, account, temp)
                res = self._transfer(surface, designating.pk, 'recipient@example.org').json()
                self.assertTrue(res.get('transferred'), res)
                self.assertEqual([], [p.name for p in ref_files if not p.exists()],
                                 'un fichier seulement DÉSIGNÉ reste à l’ancien propriétaire')
                designating.refresh_from_db()
                for f in model._meta.concrete_fields:
                    name = str(getattr(designating, f.name) or '') if isinstance(f, models.FileField) else ''
                    if name:
                        self.assertTrue(name.startswith(theirs), f'{f.name} : {name}')

    def test_a_transferred_card_leaves_the_owners_batch(self):
        """La card sort du LOT de l'ancien propriétaire (`batch_common.leave_batch`), dans les DEUX
        formes de rattachement ; le lot quitté se recale, et la réponse dit ce qu'il devient."""
        from wama.common.utils.batch_common import batch_of
        User.objects.create_user('transfer_batch_recipient', password='x')
        for surface, _route, account, model, _home in self._fleet():
            with self.subTest(surface=surface):
                lot, (first, second) = _lot_de(model, account, 2)
                res = self._transfer(surface, first.pk, 'transfer_batch_recipient').json()
                self.assertTrue(res.get('transferred'), res)
                first.refresh_from_db()
                self.assertIsNone(batch_of(first), 'la card transférée est restée dans le lot')
                self.assertEqual(second.pk and lot.pk, batch_of(second).pk)
                self.assertEqual(1, res['batch']['total'], 'le lot quitté dit ce qu’il devient')

    def test_a_whole_batch_is_transferred_with_its_cards(self):
        """Le LOT entier (2026-10-01) : lot et cards changent de propriétaire d'un bloc, rien ne
        sort du lot ; un fichier que deux cards du lot portent est DÉPLACÉ une fois, les deux liens
        suivent (le partage se juge sur l'ensemble cédé)."""
        from wama.common.utils.batch_common import batch_elements
        from wama.common.utils.media_paths import app_media_dir
        recipient = User.objects.create_user('transfer_lot_recipient', password='x')
        for surface, _route, account, model, app_home in self._fleet():
            with self.subTest(surface=surface):
                lot, (first, second) = _lot_de(model, account, 2)
                first, files1 = self._witness(model, account, app_home, el=first)
                second, files2 = self._witness(model, account, app_home, el=second)
                if not files1:
                    continue
                shared_field = next(f.name for f in model._meta.concrete_fields
                                    if isinstance(f, models.FileField))
                # La 2ᵉ card porte désormais le fichier de la 1ʳᵉ : le sien n'est plus porté par
                # personne, il sort du témoin (le transfert n'a pas à déplacer un fichier orphelin).
                replaced = Path(self.tmp) / getattr(second, shared_field).name
                setattr(second, shared_field, getattr(first, shared_field).name)
                second.save(update_fields=[shared_field])
                replaced.unlink()
                files2 = [p for p in files2 if p != replaced]
                res = self._transfer_lot(surface, lot.pk, 'transfer_lot_recipient').json()
                self.assertTrue(res.get('transferred'), res)
                lot.refresh_from_db()
                self.assertEqual(recipient.pk, lot.user_id)
                kept = list(batch_elements(lot, model))
                self.assertEqual({first.pk, second.pk}, {e.pk for e in kept}, 'le lot garde ses cards')
                theirs = app_media_dir(model._meta.app_label, recipient.pk, '')
                for el in kept:
                    self.assertEqual(recipient.pk, el.user_id)
                    self.assertEqual('private', el.visibility)
                    for f in model._meta.concrete_fields:
                        name = str(getattr(el, f.name) or '') if isinstance(f, models.FileField) else ''
                        if name:
                            self.assertTrue(name.startswith(theirs), f'{f.name} : {name}')
                            self.assertTrue((Path(self.tmp) / name).exists(), f'{f.name} : absent')
                a, b = (next(e for e in kept if e.pk == pk) for pk in (first.pk, second.pk))
                self.assertEqual(getattr(a, shared_field).name, getattr(b, shared_field).name,
                                 'le fichier commun aux deux cards est déplacé UNE fois')
                self.assertEqual([], [p.name for p in files1 + files2 if p.exists()],
                                 'plus rien chez l’ancien propriétaire')

    def _transfer_lot(self, surface, pk, to):
        return self.client.post(reverse('common:api_transfer'),
                                {'surface': surface, 'pk': pk, 'to': to, 'nature': 'lot'})

    def test_guards(self):
        surface, _route, account, model, app_home = next(iter(self._fleet()))
        mine, _ = self._witness(model, account, app_home)
        other = User.objects.create_user('transfer_other_owner', password='x')
        theirs = _instance(model, other)
        self.assertEqual(404, self._transfer(surface, theirs.pk, account.username).status_code)
        unknown = self._transfer(surface, mine.pk, 'nobody-at-all').json()
        self.assertFalse(unknown['transferred'])
        self.assertIn('aucun compte', unknown['reason'])
        self.assertFalse(self._transfer(surface, mine.pk, account.username).json()['transferred'],
                         'on ne se transfère pas sa propre card')

    def test_deleting_a_shared_card_relinquishes_it_in_every_app(self):
        """SE DESSAISIR (2026-12-23, marche M1 de `WAMA_COLLABORATION §4.8`) — sur CHAQUE app, par sa
        route de suppression : une card partagée ne part pas, elle quitte la file de son
        propriétaire et sa propriété est proposée à qui l'a reçue ; la réponse le dit. Puis
        l'héritier l'accepte par la route commune, et elle est à lui, partage de l'autre gardé."""
        from wama.common.models import ObjectGrant
        from wama.common.services.sharing import share_with_person
        from wama.common.utils.batch_common import batch_model_for
        heir = User.objects.create_user('relinquish_heir', password='x')
        other = User.objects.create_user('relinquish_other', password='x')
        for surface, route, account, model, _home in self._fleet():
            with self.subTest(surface=surface):
                lot, (card,) = _lot_de(model, account, 1)
                share_with_person(account, card, model, heir, 'collaborate', surface=surface)
                share_with_person(account, card, model, other, 'read', surface=surface)
                r = self.client.post(reverse(route, args=[card.pk]), data='{}',
                                     content_type='application/json')
                self.assertEqual(200, r.status_code, r.content[:300])
                self.assertEqual((True, ['relinquish_heir']),
                                 (r.json().get('relinquished'), r.json().get('heirs')), r.content[:300])
                self.assertTrue(model.objects.filter(pk=card.pk).exists(), 'nothing is removed')
                lot_model = batch_model_for(model)
                self.assertFalse(lot_model.objects.visible_to(account).filter(pk=lot.pk).exists(),
                                 "it left its owner's queue")
                offer = ObjectGrant.objects.get(object_type=lot._meta.label, object_id=lot.pk,
                                                level=ObjectGrant.LEVEL_OWN,
                                                state=ObjectGrant.STATE_OFFERED)
                self.client.force_login(heir)
                answer = self.client.post(reverse('common:access_request_answer', args=[offer.pk]),
                                          {'accept': '1'})
                self.assertTrue(answer.json().get('done'), answer.content[:300])
                card.refresh_from_db()
                self.assertEqual(heir.pk, card.user_id)
                self.assertTrue(model.objects.visible_to(other).filter(pk=card.pk).exists(),
                                'the other share is kept')   # le compte suivant : `_fleet`

    def test_a_card_carrying_a_person_asks_for_consent(self):
        from wama.common.services.card_transfer import TransferConsentRequired, transfer_card
        from wama.media_library.models import UserAsset
        owner = User.objects.create_user('transfer_voice_owner', password='x')
        recipient = User.objects.create_user('transfer_voice_recipient', password='x')
        voice = UserAsset.objects.create(user=owner, name='voix', asset_type='voice',
                                         file=f'users/{owner.id}/media_library/assets/v.wav')
        with self.assertRaises(TransferConsentRequired) as ctx:
            transfer_card(owner, voice, recipient)
        self.assertIn('transfer_voice_recipient', ctx.exception.statement)


class ReceivedCardsAppearInTheQueueTest(TestCase):
    """Une card PARTAGÉE apparaît dans la file du destinataire — sur CHAQUE app (2026-10-02).

    Le mode lecture (`WAMA_COLLABORATION §3bis`) n'existe pour le destinataire que s'il VOIT la card :
    sans elle, ni la dupliquer ni la recevoir n'ont de sens. Mesuré le 2026-10-01 en construisant la
    duplication : la file du converter ne montrait que les cards du propriétaire. Le témoin est un
    VRAI partage : la card dans son lot, partagée par le service commun (`partager`), qui pose la
    visibilité sur la card ET sur son lot — la file se construit à partir des lots."""

    _account_for = SuppressionDansChaqueAppTest._compte_pour

    def test_a_shared_card_is_listed_in_the_recipients_queue(self):
        from wama.common.services.sharing import partager
        owner = User.objects.create_user('received_queue_owner', password='x')
        seen = set()
        for surface, _delete, card_route in _surfaces():
            from wama.common.utils.preview_registry import PreviewRegistry
            model = PreviewRegistry.get_model(surface)
            app = model._meta.app_label
            with self.subTest(surface=surface):
                account = self._account_for(surface)
                self.assertNotEqual(account.pk, owner.pk)
                _lot, (card,) = _lot_de(model, owner, 1)
                partager(owner, card, 'public')
                # Son FRAGMENT répond au destinataire : sinon la file la montre puis 404 au premier
                # rafraîchissement — « une porte à moitié ouverte, pire qu'une porte fermée ».
                self.assertEqual(200, self.client.get(reverse(card_route, args=[card.pk])).status_code,
                                 'le fragment de la card reçue refuse le destinataire')
                # Son APERÇU aussi (2026-10-02, trouvé par le geste joué sur le converter : la
                # vignette du résultat sortait en 403). Le témoin n'a pas de vrai fichier : on ne
                # demande pas un 200, on exige que le DROIT ne refuse pas.
                preview = f'/common/preview/{surface}/{card.pk}/'
                self.assertNotEqual(403, self.client.get(preview).status_code,
                                    'l’aperçu de la card reçue refuse le destinataire')
                partager(owner, card, 'private')
                self.assertEqual(403, self.client.get(preview).status_code,
                                 'contre-épreuve : l’aperçu d’une card PRIVÉE d’autrui reste refusé')
                partager(owner, card, 'public')
                if app in seen:                   # une page par app (l'enhancer porte deux files)
                    continue
                seen.add(app)
                html = self.client.get(f'/{app}/').content.decode()
                self.assertIn(f'data-id="{card.pk}"', html,
                              'la card partagée n’apparaît pas dans la file du destinataire')

    def test_a_received_lot_status_answers_the_recipient(self):
        # 2026-10-03 : la fabrique de lot ne lisait le lot QUE chez son propriétaire, sauf
        # déclaration (2 apps sur 10) — le statut et le ZIP d'un lot reçu répondaient 404.
        from wama.common.services.sharing import partager
        from wama.common.utils.preview_registry import PreviewRegistry
        owner = User.objects.create_user('received_lot_status_owner', password='x')
        checked = 0
        for surface, _delete, card_route in _surfaces():
            try:
                reverse(card_route.replace('card_html', 'batch_status'), args=[1])
            except NoReverseMatch:
                continue
            with self.subTest(surface=surface):
                self._account_for(surface)
                lot, (card,) = _lot_de(PreviewRegistry.get_model(surface), owner, 1)
                partager(owner, card, 'public')
                url = reverse(card_route.replace('card_html', 'batch_status'), args=[lot.pk])
                self.assertNotEqual(404, self.client.get(url).status_code,
                                    'le statut du lot reçu refuse le destinataire')
                partager(owner, card, 'private')
                self.assertEqual(404, self.client.get(url).status_code,
                                 'contre-épreuve : le statut d’un lot PRIVÉ d’autrui est lisible')
                checked += 1
        self.assertGreater(checked, 5, f'trop peu de fabriques de lot mesurées : {checked}')

    def test_a_shared_child_arrives_alone_without_its_private_sisters(self):
        # Trouvé par Fabien le 2026-10-07 : partager UNE fille rendait son lot visible, et le
        # destinataire recevait TOUT le lot — file, état, ZIP —, sœurs privées comprises. Partager
        # une card ne partage qu'elle (`batch_common.visible_members`) ; le lot réduit à elle
        # s'affiche en card SEULE (`is_unitary`, total recompté en mémoire).
        from wama.common.services.sharing import partager
        from wama.common.utils.preview_registry import PreviewRegistry
        owner = User.objects.create_user('received_child_owner', password='x')
        seen, statuses = set(), 0
        for surface, _delete, card_route in _surfaces():
            model = PreviewRegistry.get_model(surface)
            app = model._meta.app_label
            with self.subTest(surface=surface):
                self._account_for(surface)
                lot, (shared, sister) = _lot_de(model, owner, 2)
                partager(owner, shared, 'public')
                try:
                    status_url = reverse(card_route.replace('card_html', 'batch_status'),
                                         args=[lot.pk])
                except NoReverseMatch:
                    status_url = None
                if status_url:
                    ids = [i['id'] for i in self.client.get(status_url).json()['items']]
                    self.assertEqual([shared.pk], ids, 'l’état du lot reçu montre une sœur privée')
                    statuses += 1
                if app in seen:
                    continue
                seen.add(app)
                html = self.client.get(f'/{app}/').content.decode()
                self.assertIn(f'data-id="{shared.pk}"', html, 'la fille partagée n’est pas reçue')
                self.assertNotIn(f'data-id="{sister.pk}"', html,
                                 'la sœur PRIVÉE apparaît dans la file du destinataire')
                self.assertNotIn(f'class="batch-group mb-2" data-batch-id="{lot.pk}"', html,
                                 'une fille reçue seule s’affiche encore comme un lot')
        self.assertGreater(statuses, 5, f'trop peu de fabriques de lot mesurées : {statuses}')

    def test_a_shared_card_without_a_batch_does_not_break_the_recipients_queue(self):
        # Mesuré le 2026-10-02 par le geste `common.received_card_visible`, joué SUR LE SERVEUR LIVE :
        # une card partagée que son propriétaire n'a pas encore rangée dans un lot (le rangement du
        # converter est paresseux, à SA visite) faisait tomber la file du destinataire en 500 — le
        # tri commun supposait un lot. Ce test-ci, écrit avant, partageait toujours une card DANS
        # son lot : il ne pouvait pas le voir.
        from wama.common.services.sharing import partager
        from wama.common.utils.preview_registry import PreviewRegistry
        owner = User.objects.create_user('received_loose_owner', password='x')
        seen = set()
        for surface, _delete, _card_route in _surfaces():
            model = PreviewRegistry.get_model(surface)
            app = model._meta.app_label
            if app in seen:
                continue
            seen.add(app)
            with self.subTest(surface=surface):
                self._account_for(surface)
                card = _instance(model, owner)
                partager(owner, card, 'public')
                self.assertEqual(200, self.client.get(f'/{app}/').status_code,
                                 'une card reçue sans lot fait tomber la file du destinataire')


class ReceivedEntriesArrangedByTheRecipientTest(TestCase):
    """Le RANGEMENT chez le destinataire — `WAMA_COLLABORATION §3bis.2` (2026-10-02), sur CHAQUE app.

    *Une card reçue est indépendante dans SA file* : il la retire (« retirer de ma file » ≠
    supprimer), la remet, l'ordonne — sans que rien ne bouge chez le propriétaire. Témoin : un VRAI
    partage (la card dans son lot, `partager`)."""

    _account_for = SuppressionDansChaqueAppTest._compte_pour

    def _post(self, **fields):
        return self.client.post('/common/api/reception/', fields).json()

    def test_a_received_entry_leaves_the_recipients_queue_and_comes_back(self):
        from wama.common.services.sharing import partager
        from wama.common.utils.preview_registry import PreviewRegistry
        owner = User.objects.create_user('arranged_owner', password='x')
        seen = set()
        for surface, _delete, _card_route in _surfaces():
            model = PreviewRegistry.get_model(surface)
            app = model._meta.app_label
            if app in seen:                      # une page par app (l'enhancer porte deux files)
                continue
            seen.add(app)
            with self.subTest(surface=surface):
                self._account_for(surface)
                lot, (card,) = _lot_de(model, owner, 1)
                partager(owner, card, 'public')
                html = self.client.get(f'/{app}/').content.decode()
                self.assertIn(f'data-id="{card.pk}"', html)
                self.assertIn('data-received-from="', html, 'l’entrée reçue n’est pas marquée')

                answer = self._post(surface=surface, pk=card.pk, nature='element', action='hide')
                self.assertTrue(answer.get('done'), answer)
                self.assertNotIn(f'data-id="{card.pk}"', self.client.get(f'/{app}/').content.decode(),
                                 'retirée, elle est encore dans la file du destinataire')
                self.assertEqual(1, self.client.get('/common/api/reception/hidden/',
                                                    {'app': app}).json()['count'])
                # Retirer n'est PAS supprimer : l'élément, son lot et son partage sont intacts.
                card.refresh_from_db()
                self.assertTrue(type(lot).objects.filter(pk=lot.pk).exists())
                self.assertEqual('public', card.visibility)

                self.client.post('/common/api/reception/show-all/', {'app': app})
                self.assertIn(f'data-id="{card.pk}"', self.client.get(f'/{app}/').content.decode(),
                              '« Réafficher » ne la remet pas dans la file')

    def test_only_a_visible_entry_of_someone_else_can_be_arranged(self):
        """Contre-épreuves : la ligne de rangement ne porte aucun droit."""
        from wama.common.services.sharing import partager
        from wama.common.utils.preview_registry import PreviewRegistry
        surface = _surfaces()[0][0]
        model = PreviewRegistry.get_model(surface)
        owner = User.objects.create_user('arranged_owner_2', password='x')
        _lot, (private_card,) = _lot_de(model, owner, 1)
        self._account_for(surface)
        answer = self._post(surface=surface, pk=private_card.pk, nature='element', action='hide')
        self.assertFalse(answer.get('done'), 'une card PRIVÉE d’autrui a été rangée')
        self.client.force_login(owner)
        partager(owner, private_card, 'public')
        answer = self._post(surface=surface, pk=private_card.pk, nature='element', action='hide')
        self.assertFalse(answer.get('done'), 'le propriétaire range sa propre card par ce chemin')
        from wama.common.models import ReceivedEntry
        self.assertFalse(ReceivedEntry.objects.exists())

    def test_the_recipients_order_is_his_own(self):
        """`reorder_queue` : l'entrée reçue prend SA place dans la ligne de rangement ; l'ordre du
        lot, celui de son propriétaire, ne bouge pas."""
        from wama.common.models import ReceivedEntry
        from wama.common.services.sharing import partager
        from wama.common.utils.preview_registry import PreviewRegistry
        owner = User.objects.create_user('arranged_owner_3', password='x')
        checked = 0
        for surface, _delete, card_route in _surfaces():
            model = PreviewRegistry.get_model(surface)
            try:                                 # même préfixe que la card (file audio de l'enhancer)
                url = reverse(card_route.replace('card_html', 'reorder_queue'))
            except NoReverseMatch:
                continue
            with self.subTest(surface=surface):
                self._account_for(surface)
                lot, (card,) = _lot_de(model, owner, 1)
                partager(owner, card, 'public')
                before = getattr(lot, 'queue_index', 0)
                self.client.post(url, {'order': f'{lot.pk}'})
                line = ReceivedEntry.objects.get(object_type=lot._meta.label, object_id=lot.pk)
                self.assertEqual(1, line.queue_index)
                lot.refresh_from_db()
                self.assertEqual(before, getattr(lot, 'queue_index', 0),
                                 'l’ordre du lot de son propriétaire a bougé')
                checked += 1
        self.assertGreater(checked, 0, 'aucune app n’expose reorder_queue : test vide')


class ListedFilesFollowTheCardTest(TestCase):
    """Les LISTES de chemins déclarées (`file_references.listed_paths` — aujourd'hui les images
    d'une génération de l'imager) suivent le transfert et la duplication d'une card reçue
    (2026-10-02, branchement demandé par Fabien) : une image POSSÉDÉE est déplacée (forme de l'entrée
    conservée : absolue reste absolue), une image DÉSIGNÉE est copiée et seule SON entrée change."""

    setUp = DeletingACardRemovesTheFilesItOwnsTest.setUp

    def _file(self, rel):
        path = Path(self.tmp) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'x')
        return path

    def _generation(self, owner):
        from wama.common.utils.media_paths import app_media_dir
        from wama.imager.models import ImageGeneration
        owned = self._file(f"{app_media_dir('imager', owner.id, 'output')}/img_owned.png")
        designated = self._file(f'users/{owner.id}/temp/img_designated.png')
        gen = _instance(ImageGeneration, owner)
        ImageGeneration.objects.filter(pk=gen.pk).update(
            generated_images=[str(owned), f'users/{owner.id}/temp/img_designated.png'])
        gen.refresh_from_db()
        return gen, owned, designated

    def test_a_transfer_moves_owned_images_and_copies_designated_ones(self):
        from wama.common.services.card_transfer import transfer_card
        from wama.common.utils.media_paths import app_media_dir
        owner = User.objects.create_user('listed_owner', password='x')
        recipient = User.objects.create_user('listed_recipient', password='x')
        gen, owned, designated = self._generation(owner)
        transfer_card(owner, gen, recipient)
        gen.refresh_from_db()
        moved, copied = gen.generated_images
        self.assertTrue(Path(moved).is_absolute(), 'forme de l’entrée conservée (absolue)')
        self.assertTrue(Path(moved).exists() and not owned.exists(), 'image possédée DÉPLACÉE')
        self.assertIn(app_media_dir('imager', recipient.id, 'output'), moved.replace('\\', '/'))
        self.assertTrue(copied.startswith(app_media_dir('imager', recipient.id, '')), copied)
        self.assertTrue((Path(self.tmp) / copied).exists(), 'copie de l’image désignée absente')
        self.assertTrue(designated.exists(), 'l’original désigné reste à l’ancien propriétaire')

    def test_the_versions_of_a_card_follow_its_transfer(self):
        """2026-12-04: the files a version keeps move with the card, and the version still reads them.
        Since 2026-12-21 a version POINTS its files : the next pass, through the skeleton, first sets
        aside what the version points (`set_aside_shared`), then writes a NEW file at the same name."""
        from wama.common.services import revisions
        from wama.common.services.card_transfer import transfer_card
        from wama.common.utils.file_references import listed_paths
        from wama.common.utils.queue_duplication import set_aside_shared
        owner = User.objects.create_user('listed_version_owner', password='x')
        recipient = User.objects.create_user('listed_version_recipient', password='x')
        gen, owned, _designated = self._generation(owner)
        type(gen).objects.filter(pk=gen.pk).update(status='SUCCESS', generated_images=[str(owned)])
        gen.refresh_from_db()
        number = revisions.keep_version('imager', gen, user=owner).number
        self.assertTrue(set_aside_shared(gen, ['generated_images']), 'the version points the image')
        owned.write_bytes(b'the next pass')
        type(gen).objects.filter(pk=gen.pk).update(generated_images=[str(owned)])
        gen.refresh_from_db()           # the links followed IN BASE ; the skeleton reloads them too
        self.assertEqual(2, transfer_card(owner, gen, recipient)['moved'], 'the image and its version')
        gen.refresh_from_db()
        (seen,) = [rel for field, rel in listed_paths(revisions.item_at('imager', gen, number))
                   if field == 'generated_images']
        self.assertTrue(seen.startswith(f'users/{recipient.id}/'), seen)
        self.assertEqual(b'x', (Path(self.tmp) / seen).read_bytes())

    def test_duplicating_for_another_user_copies_the_listed_images(self):
        from wama.common.utils.queue_duplication import duplicate_instance
        from wama.common.utils.media_paths import app_media_dir
        owner = User.objects.create_user('listed_dup_owner', password='x')
        requester = User.objects.create_user('listed_dup_requester', password='x')
        gen, owned, designated = self._generation(owner)
        before = list(gen.generated_images)
        copy = duplicate_instance(gen, for_user=requester)
        gen.refresh_from_db()
        self.assertEqual(before, gen.generated_images, 'la liste de l’original ne bouge pas')
        mine = app_media_dir('imager', requester.id, '')
        for entry in copy.generated_images:
            rel = str(Path(entry).relative_to(self.tmp)).replace('\\', '/') if Path(entry).is_absolute() else entry
            self.assertTrue(rel.startswith(mine), entry)
            self.assertTrue((Path(self.tmp) / rel).exists(), entry)
        self.assertTrue(owned.exists() and designated.exists(), 'les fichiers du propriétaire restent')

    def test_copy_subfolder_keeps_the_place_in_the_app_home(self):
        from wama.common.utils.queue_duplication import copy_subfolder
        self.assertEqual('output', copy_subfolder('users/3/imager/output/a.png', 'imager'))
        self.assertEqual('output/videos', copy_subfolder('users/3/imager/output/videos/a.mp4', 'imager'))
        self.assertEqual('input', copy_subfolder('users/3/temp/a.png', 'imager'))
        self.assertEqual('input', copy_subfolder('users/3/describer/output/a.png', 'imager'))


class SafeDeleteFileContractTest(TestCase):
    """Le contrat de LA brique : `safe_delete_file` ne détruit qu'un fichier de l'app, non partagé.

    Les tests de parc ci-dessus passent par les VUES (ils attestent que chaque geste emploie la
    brique) ; ceux-ci fixent la brique elle-même, cas par cas, sur le premier modèle de file du
    registre — n'importe lequel convient, c'est la règle qu'on éprouve, pas une app.
    """

    def setUp(self):
        import shutil
        import tempfile

        from django.test import override_settings
        from wama.common.utils.preview_registry import PreviewRegistry

        self.tmp = tempfile.mkdtemp()
        setting = override_settings(MEDIA_ROOT=self.tmp)
        setting.enable()
        self.addCleanup(setting.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.user = User.objects.create_user('brique_suppression', password='x')
        self.other = User.objects.create_user('brique_suppression_autre', password='x')
        surface = _surfaces()[0][0]
        self.model = PreviewRegistry.get_model(surface)
        self.field = next(f.name for f in self.model._meta.concrete_fields
                          if isinstance(f, models.FileField))

    def _card(self, rel, owner=None):
        path = Path(self.tmp) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'x')
        card = _instance(self.model, owner or self.user)
        setattr(card, self.field, rel)
        card.save()
        return card, path

    def _home(self, user, name):
        from wama.common.utils.media_paths import app_media_dir
        return f"{app_media_dir(self.model._meta.app_label, user.id, 'output')}/{name}"

    def test_the_apps_own_unshared_file_is_deleted(self):
        from wama.common.utils.queue_duplication import safe_delete_file
        card, path = self._card(self._home(self.user, 'a.bin'))
        self.assertTrue(safe_delete_file(card, self.field))
        self.assertFalse(path.exists())

    def test_a_file_in_the_users_own_space_is_never_deleted(self):
        from wama.common.utils.queue_duplication import safe_delete_file
        card, path = self._card(f'users/{self.user.id}/temp/a.bin')
        self.assertFalse(safe_delete_file(card, self.field))
        self.assertTrue(path.exists())

    def test_a_file_in_another_users_home_is_never_deleted(self):
        """Même app, autre propriétaire : le chemin est « chez une app », mais pas chez CELLE-CI
        pour CE compte — le préfixe porte l'identifiant, et c'est lui qui tranche."""
        from wama.common.utils.queue_duplication import safe_delete_file
        card, path = self._card(self._home(self.other, 'a.bin'))
        self.assertFalse(safe_delete_file(card, self.field))
        self.assertTrue(path.exists())

    def test_a_shared_file_survives_until_its_last_card_goes(self):
        from wama.common.utils.queue_duplication import duplicate_instance, safe_delete_file
        card, path = self._card(self._home(self.user, 'a.bin'))
        copy = duplicate_instance(card)
        self.assertFalse(safe_delete_file(card, self.field), 'fichier encore partagé')
        card.delete()
        self.assertTrue(path.exists())
        self.assertTrue(safe_delete_file(copy, self.field))
        self.assertFalse(path.exists())

    def test_an_empty_field_is_a_no_op(self):
        from wama.common.utils.queue_duplication import safe_delete_file
        card = _instance(self.model, self.user)
        setattr(card, self.field, '')
        self.assertFalse(safe_delete_file(card, self.field))


# ── Le jumeau gabarit ↔ JS ────────────────────────────────────────────────────────────────────

class EnrobageUnitaireJumeauTest(TestCase):
    """`queue-actions.js::unwrapBatch` recrée l'entrée unitaire de `_queue_entry.html`.

    Deux écritures du même markup : si l'une bouge seule, la card redevenue simple sans
    rechargement de la page n'est plus la card que la file rend (réordonnancement, glisser-déposer
    et partage lisent ces attributs). Les deux côtés sont lus ici, ensemble.
    """

    ATTRIBUTS = ('wama-queue-entry', 'display:contents', 'data-entry-batch-id', 'data-card-url')

    def test_le_gabarit_rend_l_enrobage_unitaire_avec_l_url_de_la_card(self):
        from wama.converter.models import ConversionJob
        u = User.objects.create_user('enrobage', password='x')
        lot, (job,) = _lot_de(ConversionJob, u, 1)
        job.elem = job
        html = render_to_string('common/_queue_entry.html', {
            'batch_info': {'obj': lot, 'items': [job]}, 'app': 'converter',
            'card_template': 'converter/_job_card.html'})
        entree = re.search(r'<div class="wama-queue-entry"[^>]*>', html)
        self.assertIsNotNone(entree, html[:500])
        for attribut in self.ATTRIBUTS[1:]:
            self.assertIn(attribut, entree.group(0))
        self.assertIn(f'data-card-url="{reverse("converter:card_html", args=[0])}"', entree.group(0))
        # 2026-11-17 : la route des réglages de l'élément, par laquelle le volet l'enregistre.
        self.assertIn(f'data-settings-url="{reverse("converter:update_settings", args=[0])}"',
                      entree.group(0))

    def test_every_queue_says_where_an_element_is_saved(self):
        """2026-11-18 : the panel saves an element by the route its queue declares (`queue_context`
        → `data-settings-url`), for every app of the catalogue and every domain with its own routes
        — the enhancer's audio (`audio_update`), that the `update_settings` derivation missed, left
        its panel without saving."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.manifests.codegen.urls_gen import served_route
        from wama.common.templatetags.wama_actions import queue_context
        from wama.common.utils.app_modes import get_domains, route_prefix
        missing = []
        for app in APP_CATALOG:
            for domain in [None] + [d['id'] for d in get_domains(app)]:
                p = route_prefix(app, domain) if domain else ''
                if not served_route(app, 'card_html', [0], prefix=f'{p}_' if p else ''):
                    continue                        # no queue of cards there
                if not queue_context(app, domain)['settings_url']:
                    missing.append((app, domain))
        self.assertEqual([], missing)

    def test_le_js_recree_les_memes_attributs(self):
        src = (Path(__file__).parent.parent / 'static/common/js/queue-actions.js').read_text(encoding='utf-8')
        corps = src[src.index('function unwrapBatch'):src.index('function updateBatchHeader')]
        for trace in ("className = 'wama-queue-entry'", "style.display = 'contents'",
                      'dataset.entryBatchId', 'dataset.cardUrl', 'entry.dataset.settingsUrl ='):
            self.assertIn(trace, corps)


class FamiliesBornBeforeTest(TestCase):
    """Until 2026-11-23 a card split into derived cards BECAME a lot : the source and its derived
    cards were daughters of one lot. `derived_cards.split_family` (the command `split_family_lots`)
    gives the derived cards a lot of their own — lines MOVED, nothing copied — the form new
    families are born with. Every model that carries the link, both lot forms, no app named."""

    def test_a_family_in_one_lot_is_split_and_a_composed_lot_is_left(self):
        from wama.common.utils.batch_common import batch_of
        from wama.common.utils.derived_cards import family_in_one_lot, split_family
        carriers = derived_card_carriers()
        self.assertTrue(carriers)
        user = User.objects.create_user('family_before', password='x')
        for model in carriers:
            with self.subTest(model=model.__name__):
                lot, (source, first, second) = _lot_de(model, user, 3)
                model.objects.filter(pk__in=[first.pk, second.pk]).update(derived_from=source)
                self.assertEqual(source.pk, family_in_one_lot(lot, model)[0].pk)
                self.assertEqual(2, split_family(lot, model))
                home, own = batch_of(model.objects.get(pk=source.pk)), batch_of(model.objects.get(pk=first.pk))
                self.assertEqual((lot.pk, 1), (home.pk, home.items.count()), 'the source stays, alone')
                self.assertEqual(1, type(lot).objects.get(pk=lot.pk).total)
                self.assertNotEqual(lot.pk, own.pk)
                self.assertEqual((2, 2, own.pk), (own.total, own.items.count(),
                                                  batch_of(model.objects.get(pk=second.pk)).pk))
                self.assertEqual(0, split_family(own, model), 'no source in it : nothing to split')
                # Counter-proof : a lot the user composed — two sources, or a stranger — is left.
                composed, (a, b, c) = _lot_de(model, user, 3)
                model.objects.filter(pk=c.pk).update(derived_from=a)
                self.assertEqual((None, []), family_in_one_lot(composed, model))
                self.assertEqual((0, 3), (split_family(composed, model), composed.items.count()))

    def test_the_command_counts_before_it_writes(self):
        from io import StringIO
        from django.core.management import call_command
        out = StringIO()
        call_command('split_family_lots', stdout=out)
        self.assertIn("rien n'est changé", out.getvalue())


class APollSaysTheLotOfItsElementTest(TestCase):
    """The other direction of the same contract (2026-11-13, relevé par Fabien : une card devenue
    lot par ses pistes séparées ne s'affichait en lot qu'après F5). A process may make cards BORN
    in its element's lot (`derived_cards`) : the common progress view says the element's lot
    (`batch` : id, total), the common `Poller` announces each answer (`wama:poll-data`), and the
    queue brick (`queue-actions.js`) reshapes an entry that shows fewer cards — both lot forms."""

    def test_the_progress_of_an_element_says_its_lot_in_both_forms(self):
        from django.test import RequestFactory
        from wama.common.utils.progress_views import make_progress_views
        from wama.converter.models import ConversionJob
        from wama.imager.models import ImageGeneration
        user = User.objects.create_user('poll_lot', password='x')
        for model in (ConversionJob, ImageGeneration):
            with self.subTest(model=model.__name__):
                lot, elements = _lot_de(model, user, 3)
                view = make_progress_views(work_model=model, app_id=model._meta.app_label,
                                           get_user=lambda r: r.user)['progress']
                request = RequestFactory().get('/x/')
                request.user = user
                data = json.loads(view(request, elements[0].pk).content)
                self.assertEqual({'id': lot.pk, 'total': 3}, data['batch'])
        alone = _instance(ConversionJob, user)
        view = make_progress_views(work_model=ConversionJob, app_id='converter',
                                   get_user=lambda r: r.user)['progress']
        request = RequestFactory().get('/x/')
        request.user = user
        self.assertNotIn('batch', json.loads(view(request, alone.pk).content), 'no lot, nothing said')

    def test_a_card_says_how_many_cards_derive_from_it_outside_its_lot(self):
        """2026-11-23 : the cards derived from a card are born in a lot of their own
        (`derived_cards.family_lot`) — the total of its lot no longer moves, so the progress says
        their count (`derived`), which the queue brick compares with what it shows under the card.
        Alone or the daughter of a lot (2026-11-24) ; a derived card kept in the lot of its source
        (a family born before) is already counted by `batch.total`, never twice. Every model that
        carries the link, no app named."""
        from django.test import RequestFactory
        from wama.common.utils.progress_views import make_progress_views
        carriers = derived_card_carriers()
        self.assertTrue(carriers, 'witness : a model whose cards can derive from one another')
        user = User.objects.create_user('poll_family', password='x')
        request = RequestFactory().get('/x/')
        request.user = user
        for model in carriers:
            with self.subTest(model=model.__name__):
                view = make_progress_views(work_model=model, app_id=model._meta.app_label,
                                           get_user=lambda r: r.user)['progress']
                _lot, (source,) = _lot_de(model, user, 1)
                for role in ('a', 'b'):
                    _instance(model, user, derived_from=source, derived_role=role)
                data = json.loads(view(request, source.pk).content)
                self.assertEqual((1, 2), (data['batch']['total'], data['derived']))
                _real, members = _lot_de(model, user, 3)
                self.assertEqual(0, json.loads(view(request, members[2].pk).content)['derived'])
                type(members[1]).objects.filter(pk=members[1].pk).update(derived_from=members[0])
                _instance(model, user, derived_from=members[0], derived_role='c')
                data = json.loads(view(request, members[0].pk).content)
                self.assertEqual((3, 1), (data['batch']['total'], data['derived']),
                                 'the one kept in its lot is in the total, the other under the card')
                # A card not ranged in a lot yet (added, launched, the page not opened again) : its
                # derived cards are said all the same — nothing else announces them (2026-12-25).
                alone = _instance(model, user)
                _instance(model, user, derived_from=alone, derived_role='d')
                data = json.loads(view(request, alone.pk).content)
                self.assertEqual((None, 1), (data.get('batch'), data['derived']))
        from wama.converter.models import ConversionJob
        _lot, (job,) = _lot_de(ConversionJob, user, 1)
        view = make_progress_views(work_model=ConversionJob, app_id='converter',
                                   get_user=lambda r: r.user)['progress']
        self.assertNotIn('derived', json.loads(view(request, job.pk).content),
                         'a model without the link says nothing')

    #: A queue entry holding card #5 (lot 1) and the lots of its derived cards shown under it — the
    #: DOM calls the queue brick makes, and the page the SERVER would render now (`served`). The
    #: entry is a card alone, or a lot (`KIND = 'lot'`, set before) : the two branches of the
    #: template. A block is SET where it is asked (`afterend` only, after its anchor).
    _FAMILY_DOM_JS = """
        var reloads = 0, stored = {}, listeners = {}, fetched = [], waiting = [], piles = 0, refreshed = 0;
        var gone = false, toasts = [];
        var LOT = typeof KIND !== 'undefined' && KIND === 'lot', MARK = LOT ? '.batch-group' : '.wama-queue-entry';
        // `nested` : the card alone is shown under a daughter of a lot — the lot AROUND is not its entry.
        var NESTED = typeof KIND !== 'undefined' && KIND === 'nested';
        var around = {dataset: {batchId: '77'}, matches: function (s) { return s === '.batch-group'; },
                      querySelectorAll: function () { return []; }, contains: function () { return true; }};
        var location = {reload: function () { reloads++; }, href: 'http://t/composer/'};
        var sessionStorage = {getItem: function (k) { return stored[k] || null; },
                              setItem: function (k, v) { stored[k] = v; },
                              removeItem: function (k) { delete stored[k]; },
                              key: function (i) { return Object.keys(stored)[i]; }};
        Object.defineProperty(sessionStorage, 'length', {get: function () { return Object.keys(stored).length; }});
        // A block of the lots derived from card `of` ; `entered` : one has entered a lot INSIDE it,
        // `root` : the block itself is the entered level (`wama-queue-depth.js` marks the block).
        function makeBlock(home, ids, of) {
            var b = {home: home, cards: [], of: of || '5', entered: false, root: false,
                     contains: function (n) { return n === b; },
                     matches: function (s) { return b.root && /wama-depth-root/.test(s); },
                     querySelector: function (s) {
                         return /wama-depth-root/.test(s) ? (b.entered ? {} : null) : (b.cards[0] || null); },
                     querySelectorAll: function () { return b.cards.slice(); },
                     remove: function () { home.blocks.splice(home.blocks.indexOf(b), 1); },
                     insertAdjacentElement: function (where, node) {
                         if (where !== 'afterend') throw new Error(where);
                         home.blocks.splice(home.blocks.indexOf(b) + 1, 0, node); }};
            b.parentElement = {closest: function () { return home; }};
            ids.forEach(function (id) {
                var c = {dataset: {id: id}, closest: function (s) { return s === '.wama-derived' ? b : null; },
                         remove: function () { b.cards.splice(b.cards.indexOf(c), 1); }};
                b.cards.push(c);
            });
            return b;
        }
        function makeEntry(lot, url) {
            var e = {blocks: [], dataset: LOT ? {batchId: String(lot), cardUrl: url}
                                              : {entryBatchId: String(lot), cardUrl: url},
                     matches: function (s) { return s === MARK; },
                     contains: function (n) { return n === e || e.blocks.indexOf(n) !== -1; },
                     querySelectorAll: function (s) {
                         var of = /data-derived-of="(\\d+)"/.exec(s);
                         if (of) return e.blocks.filter(function (b) { return b.of === of[1]; });
                         return [e.source].concat.apply([e.source], e.blocks.map(function (b) { return b.cards; }));
                     }};
            // A card answers the DOM calls of every follower of the brick (`passes`, 2026-12-04).
            // `e.bare` : the card was ADDED in the page, set without its entry (in a queue, no envelope).
            e.source = {dataset: {id: '5'}, querySelector: function () { return null; },
                        closest: function (s) { if (e.bare) return s === '[data-wama-queue]' ? {} : null;
                                                return NESTED && s === '.batch-group' ? around
                                                     : s.split(', ').indexOf(MARK) !== -1 ? e : null; },
                        insertAdjacentElement: function (where, node) {
                            if (where !== 'afterend') throw new Error(where);
                            if (node.shell) { e.shells = (e.shells || 0) + 1; return; }
                            e.blocks.unshift(node); }};
            return e;
        }
        var entry = makeEntry(1, '/composer/card/0/');
        entry.blocks.push(makeBlock(entry, ['6', '7']));
        var document = {cookie: '', addEventListener: function (t, f) { (listeners[t] = listeners[t] || []).push(f); },
                        querySelector: function (s) { return !gone && /data-id="5"/.test(s) ? entry.source : null; },
                        querySelectorAll: function () { return []; },
                        importNode: function (block, deep) {
                            // The envelope of the server WITHOUT its children : the card of the page enters it.
                            if (deep === false) return {shell: true, appendChild: function () {
                                entry.bare = false; entry.from = block.dataset; }};
                            return makeBlock(entry, block.cards.map(function (c) { return c.dataset.id; })); }};
        var WamaQueue = {initPiles: function () { piles++; }}, WamaFM = {deleted: function () { refreshed++; }};
        var window = {location: location, WamaQueue: WamaQueue, WamaFM: WamaFM};
        // The page as the server renders it : the entry of a lot and a card address, its lots under #5 ;
        // `open` : its first card is running ; `said` : the messages this render consumed.
        function served(lots, opts) {
            opts = opts || {};
            var twin = makeEntry(opts.lot == null ? 1 : opts.lot, opts.url || '/composer/card/0/');
            lots.forEach(function (ids) { twin.blocks.push(makeBlock(twin, ids)); });
            if (opts.open) twin.blocks[0].cards[0].open = true;
            var mark = (LOT ? 'data-batch-id="' : 'data-entry-batch-id="') + (opts.lot == null ? 1 : opts.lot) + '"';
            // `several` : the server renders the card in a lot of SEVERAL ; `absent` : not at all.
            if (opts.several) twin.matches = function (s) { return s === '.batch-group'; };
            if (opts.settings) twin.dataset.settingsUrl = opts.settings;
            return {querySelectorAll: function (s) {
                if (/messages/.test(s)) return opts.said || [];
                if (/wama-card/.test(s)) return opts.absent ? [] : [twin.source];
                return s.indexOf(mark) !== -1 ? [twin] : []; }};
        }
        function shown() { return entry.blocks.map(function (b) { return b.cards.map(function (c) { return c.dataset.id; }); }); }
        var sent = 10;      // when the answers of the follower left
        function answer(derived, total) {
            (listeners['wama:poll-data'] || []).forEach(function (f) {
                f({detail: {id: 5, sentAt: sent, data: {id: 5, batch: {id: 1, total: total || 1}, derived: derived}}}); });
        }
    """

    def test_the_cards_of_a_family_are_not_counted_with_their_source(self):
        """The queue brick counts the cards of an ENTRY (`ownCards`) : the lot shown under a source
        card (`.wama-derived`) is another lot. Counting its cards with the source would read every
        answer as « the lot changed » and reload the page at each turn of the follower ; nor are the
        lots shown under ANOTHER entry counted as its own. And a derived card born since the page was
        rendered (`derived`) reshapes it — once. Here the page cannot be read again (no
        `DOMParser`) : the reload is the FALLBACK since 2026-12-25, the born cards are set in place
        otherwise (the test below)."""
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv')
        js = Path(__file__).parent.parent / 'static/common/js'
        v8 = MiniRacer()
        v8.eval(self._FAMILY_DOM_JS)
        v8.eval((js / 'queue-actions.js').read_text(encoding='utf-8'))
        v8.eval("entry.blocks.push(makeBlock({blocks: []}, ['9']));")      # the block of another entry
        v8.eval('answer(2); answer(2);')
        self.assertEqual(0, v8.eval('reloads'), 'a lot of one and its two stems under it : all shown')
        v8.eval('answer(3);')
        self.assertEqual(1, v8.eval('reloads'), 'a stem born since, no page to read : rendered again')
        v8.eval('answer(3); answer(3);')
        self.assertEqual(1, v8.eval('reloads'), 'once per count')

    #: The page asked again in the background : each demand waits until the test lets it answer.
    _PAGE_ASKED_JS = """
        var pages = {}, serial = 0;
        function DOMParser() {}
        DOMParser.prototype.parseFromString = function (html) { return pages[html]; };
        function fetch(url) {
            if (url !== location.href) {            // the removal of a card, answered at once
                return Promise.resolve({status: 200, ok: true, json: function () {
                    return Promise.resolve({deleted: true}); }});
            }
            fetched.push(url);
            return new Promise(function (resolve, reject) { waiting.push(resolve); refusing.push(reject); });
        }
        var refusing = [];
        function FormData() {}
        // 🗑 of a card shown under #5 — the click the queue brick listens to.
        function removeShown(card) {
            var btn = {dataset: {deleteUrl: '/composer/delete/' + card.dataset.id + '/', id: card.dataset.id,
                                 confirm: 'false'}, querySelector: function () { return null; },
                       closest: function (s) { return s === '.delete-btn[data-delete-url]' ? btn
                                                    : s === '.wama-card' ? card : null; }};
            (listeners['click'] || []).forEach(function (f) { f({target: btn, preventDefault: function () {}}); });
        }
        function reply(page, ok) {
            var name = 'page' + (serial++);
            pages[name] = page;
            waiting.shift()({ok: ok !== false, text: function () { return Promise.resolve(name); }});
        }
    """

    def test_cards_born_under_a_card_are_set_in_place_without_reloading(self):
        """2026-12-25 (Fabien, 2026-12-24 : « il faut la tenir à jour en js local, comme pour le reste,
        pas la page ») — the lots of the cards born under a card are taken from the page the SERVER
        renders now, asked again in the background at its own address, and set after the card, in
        the order of the server : no reload, the fold of the new lot replayed. What the server shows
        is set even when the count still differs (a reload would show nothing else) — the mark is
        then kept, the page is not asked at each turn. One demand flies at a time, those arriving
        meanwhile share the next ; an older answer sets nothing ; the messages the render consumed
        are said. The reload stays the fallback — once — when the page is refused or does not hold
        the entry, when a born card is RUNNING (no follower starts for a node set here), when one
        has ENTERED a lot to replace, or when the lot of the card itself changed."""
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv')
        js = Path(__file__).parent.parent / 'static/common/js'
        source = (js / 'queue-actions.js').read_text(encoding='utf-8')
        lots = lambda: [list(b) for b in v8.eval('shown()')]
        # The two branches of `_queue_entry.html`, and a card alone under a daughter of a lot : its
        # entry is the NEAREST envelope, never the lot around (it was compared to it, and reloaded).
        for kind in ('entry', 'lot', 'nested'):
            with self.subTest(holder=kind):
                v8 = MiniRacer()
                v8.eval(f"var KIND = '{kind}';" + self._FAMILY_DOM_JS + self._PAGE_ASKED_JS)
                v8.eval(source)
                v8.eval("entry.blocks.push(makeBlock(entry, ['20'], '4'));")   # under another daughter
                v8.eval('answer(3);')
                v8.eval("reply(served([['6', '7', '8'], ['9']]));")
                self.assertEqual(([['6', '7', '8'], ['9'], ['20']], 0), (lots(), v8.eval('reloads')),
                                 'the lots of THIS card, after it ; those of another card are left')
        v8 = MiniRacer()
        v8.eval(self._FAMILY_DOM_JS + self._PAGE_ASKED_JS)
        v8.eval(source)
        v8.eval("""var WamaApp = {isCardOpen: function (c) { return !!c.open; },
                                  toast: function (m, k) { toasts.push([m, k]); }};
                   window.WamaApp = WamaApp;""")
        v8.eval('answer(2);')
        self.assertEqual(0, v8.eval('fetched.length'), 'all shown : nothing is asked')
        v8.eval('answer(3); answer(3);')
        self.assertEqual(['http://t/composer/'], list(v8.eval('fetched')), 'the page itself, asked once')
        v8.eval("reply(served([['6', '7', '8']]));")
        self.assertEqual([['6', '7', '8']], lots(), 'the lot the server renders')
        self.assertEqual((0, 1, 1, 0), (v8.eval('reloads'), v8.eval('piles'), v8.eval('refreshed'),
                                        v8.eval('Object.keys(stored).length')),
                         'no reload ; the fold of the new lot replayed, the file tree told, no mark kept')
        v8.eval('answer(3);')
        self.assertEqual(1, v8.eval('fetched.length'), 'shown now : nothing more is asked')
        # A second lot born under the same card : both are set, in the order of the server.
        v8.eval("answer(5); reply(served([['6', '7', '8'], ['9', '10']]));")
        self.assertEqual([['6', '7', '8'], ['9', '10']], lots())
        # The derived cards are gone (deleted elsewhere) : their lots leave, still no reload.
        v8.eval("answer(0); reply(served([]));")
        self.assertEqual(([], 0), (lots(), v8.eval('reloads')))
        # Three answers while ONE demand flies : they share the next. The demand that left first
        # says the page of BEFORE — its answer, superseded, sets nothing.
        asked = v8.eval('fetched.length')
        v8.eval("answer(1); answer(2); answer(3);")
        self.assertEqual(asked + 1, v8.eval('fetched.length'), 'one demand in flight')
        v8.eval("reply(served([['6']]));")
        self.assertEqual(([], asked + 2), (lots(), v8.eval('fetched.length')),
                         'the older answer sets nothing ; the shared demand leaves after it')
        v8.eval("reply(served([['6', '7', '8']]));")
        self.assertEqual(([['6', '7', '8']], asked + 2, 0), (lots(), v8.eval('fetched.length'), v8.eval('reloads')),
                         'the last count announced wins, two renders for three answers')
        # The server shows FEWER than the follower counts (a derived card put away elsewhere) : what
        # it shows is set, the mark is kept — the page is asked once, never at each turn.
        v8.eval("answer(4); reply(served([['6', '7']]));")
        v8.eval('answer(4); answer(4);')
        self.assertEqual(([['6', '7']], asked + 3, 0, ['wama.queue.reshaped.5.1.4']),
                         (lots(), v8.eval('fetched.length'), v8.eval('reloads'), list(v8.eval('Object.keys(stored)'))))
        # Follower and page AGREE again : the marks of the card are lifted — the same count, later,
        # is a new fact (N cards removed then N born again got no answer before).
        v8.eval('answer(2);')
        self.assertEqual([], list(v8.eval('Object.keys(stored)')))
        v8.eval("answer(4); reply(served([['6', '7']]));")
        self.assertEqual(asked + 4, v8.eval('fetched.length'), 'asked again')
        # … and a demand still flying when they agree is outdated : its page sets nothing.
        v8.eval('answer(3); answer(2);')
        v8.eval("reply(served([['1', '2', '3']]));")
        self.assertEqual([['6', '7']], lots(), 'the page of before the agreement is not set')
        # The messages this render consumed are said : a reload showed them.
        v8.eval("""answer(3); reply(served([['6', '7', '8']], {said: [{className: 'error', textContent: ' Refusé '}]}));""")
        self.assertEqual(([['Refusé', 'danger']], [['6', '7', '8']]), ([list(t) for t in v8.eval('toasts')], lots()))
        # A card REMOVED in the page while it was asked : that page says the queue of before — set,
        # it would bring the removed card back. It is read again.
        asked = v8.eval('fetched.length')
        v8.eval("var now = 5000; Date.now = function () { return now; }; answer(4);")
        v8.eval("now = 5100; removeShown(entry.blocks[0].cards[1]);")
        self.assertEqual([['6', '8']], lots(), 'removed in place')
        v8.eval("now = 5200; reply(served([['6', '7', '8', '9']]));")
        self.assertEqual(([['6', '8']], asked + 2), (lots(), v8.eval('fetched.length')),
                         'the page of before the removal is not set : asked again')
        v8.eval("now = 5300; reply(served([['6', '8', '9']]));")
        self.assertEqual(([['6', '8', '9']], 0), (lots(), v8.eval('reloads')))
        v8.eval('sent = 6000;')             # the answers below left after that removal
        # The source card removed while the page was asked : nothing to do, and no reload.
        v8.eval("answer(9); gone = true; reply(served([['1', '2', '3', '4', '5', '6', '7', '8', '9']]));")
        v8.eval('gone = false;')
        self.assertEqual(([['6', '8', '9']], 0), (lots(), v8.eval('reloads')))
        # Fallbacks — rendered again ONCE each, nothing set.
        for count, page, why in (
                (10, "served([['6', '7', '8', '9']], {lot: 2})", 'another lot'),
                (11, "served([['1', '2', '3']], {url: '/composer/audio/card/0/'})", 'the same number in the other queue'),
                (12, 'null, false', 'the page is refused'),
                (13, "served([['6', '7', '8']], {open: true})", 'a born card is running'),
                (14, "(entry.blocks[0].root = true, served([['6', '7', '8']]))", 'one has entered the lot to replace'),
                (15, "(entry.blocks[0].entered = true, served([['6', '7', '8']]))", 'one has entered a lot inside it')):
            with self.subTest(why=why):
                before = (v8.eval('reloads'), lots())
                v8.eval(f'answer({count}); reply({page});')         # the answers are read once it returned
                v8.eval(f'answer({count}); entry.blocks[0].entered = entry.blocks[0].root = false;')
                self.assertEqual((before[0] + 1, before[1]), (v8.eval('reloads'), lots()),
                                 'rendered again once, nothing set')
        # The lot of the card ITSELF changed : the page is rendered again, nothing is asked.
        asked = v8.eval('fetched.length')
        v8.eval('reloads = 0; answer(2, 3);')
        self.assertEqual((1, asked), (v8.eval('reloads'), v8.eval('fetched.length')))

    def test_a_card_added_in_the_page_gets_its_entry_with_its_born_cards(self):
        """2026-12-25 — a card ADDED in the page is set there BARE : the apps ask it alone
        (`WamaApp.fetchCard`) and put it at the head of the queue, without its entry. Nothing was
        compared, so its born cards were neither set nor reloaded (add a piece, launch it, « séparer » :
        no stem until F5). As soon as the follower counts derived cards for it, its entry is taken
        from the page the server renders — the envelope WITHOUT its children, the card of the page
        enters it as it is — with the lots under it. With a lot said (ranged at the add) or without
        (ranged at the next opening of the page : that render does it). Rendered again, once, when
        the server shows the card in a lot of several, or not at all."""
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv')
        js = Path(__file__).parent.parent / 'static/common/js'
        source = (js / 'queue-actions.js').read_text(encoding='utf-8')
        bare = """entry.blocks.length = 0; entry.bare = true; entry.source.dataset.cardUrl = '/composer/card/0/';
                  function alone(derived) { (listeners['wama:poll-data'] || []).forEach(function (f) {
                      f({detail: {id: 5, sentAt: sent, data: {id: 5, derived: derived}}}); }); }"""
        for said, call in (('a lot said', 'answer(2)'), ('no lot said', 'alone(2)')):
            with self.subTest(said=said):
                v8 = MiniRacer()
                v8.eval(self._FAMILY_DOM_JS + self._PAGE_ASKED_JS)
                v8.eval(source)
                v8.eval(bare)
                v8.eval(f'{call.replace("2", "0")};')
                self.assertEqual(0, v8.eval('fetched.length'), 'no derived card : nothing is asked')
                v8.eval(f'{call}; {call};')
                self.assertEqual(1, v8.eval('fetched.length'), 'the page, asked once')
                v8.eval("reply(served([['6', '7']], {settings: '/composer/settings/0/'}));")
                self.assertEqual(
                    ([['6', '7']], 1, False, '/composer/settings/0/', '1', 0, 0),
                    ([list(b) for b in v8.eval('shown()')], v8.eval('entry.shells'), v8.eval('entry.bare'),
                     v8.eval('entry.from.settingsUrl'), v8.eval('entry.from.entryBatchId'),
                     v8.eval('reloads'), v8.eval('Object.keys(stored).length')),
                    'the envelope of the server set after the card, the card in it, its lots under it')
                v8.eval(f'{call};')
                self.assertEqual((1, 0), (v8.eval('fetched.length'), v8.eval('reloads')), 'an entry like another now')
        for page, why in (("served([['6', '7']], {several: true})", 'in a lot of several'),
                          ("served([['6', '7']], {absent: true})", 'not rendered'),
                          ("served([['6', '7']], {url: '/composer/audio/card/0/'})", 'the same number in the other queue')):
            with self.subTest(why=why):
                v8 = MiniRacer()
                v8.eval(self._FAMILY_DOM_JS + self._PAGE_ASKED_JS)
                v8.eval(source)
                v8.eval(bare)
                v8.eval(f'answer(2); reply({page}); answer(2);')
                self.assertEqual((1, True, []), (v8.eval('reloads'), v8.eval('entry.bare'),
                                                 [list(b) for b in v8.eval('shown()')]),
                                 'rendered again once, nothing set')
        # An entry the follower says in NO lot (fresh review of 2026-12-25 : the branch was read for
        # a bare card only — once set in its envelope, its born cards waited for a render of the
        # page to have put it in a lot) : its derived cards alone are compared, its entry found by
        # its card and its address.
        v8 = MiniRacer()
        v8.eval("var KIND = 'entry';" + self._FAMILY_DOM_JS + self._PAGE_ASKED_JS)
        v8.eval(source)
        v8.eval("""delete entry.dataset.entryBatchId;
                   function alone(derived) { (listeners['wama:poll-data'] || []).forEach(function (f) {
                       f({detail: {id: 5, sentAt: sent, data: {id: 5, derived: derived}}}); }); }""")
        v8.eval('alone(2); alone(2);')
        self.assertEqual(0, v8.eval('fetched.length'), 'its two stems are shown : nothing is asked')
        v8.eval('alone(3); alone(3);')
        self.assertEqual(1, v8.eval('fetched.length'), 'one more born : the page, asked once')
        v8.eval("reply(served([['6', '7', '8']]));")
        self.assertEqual(([['6', '7', '8']], 0), ([list(b) for b in v8.eval('shown()')], v8.eval('reloads')))
        self.assertEqual('1', v8.eval('entry.dataset.entryBatchId'),
                         'the lot the server now gives the entry : the queue names its entries by it')
        v8.eval('alone(3);')
        self.assertEqual(1, v8.eval('fetched.length'), 'shown now')
        # A count back to ZERO is a count (2026-12-26) : read as « nothing to compare », it left an
        # entry without lot the « once » mark of a past count — its stems removed, then as many
        # born again, were never set. The page shows two of the three the server counts (the mark
        # is kept : asking again would show nothing else) ; they are removed, the follower says
        # zero : follower and page agree, the mark goes, and three born again are asked for.
        v8 = MiniRacer()
        v8.eval("var KIND = 'entry';" + self._FAMILY_DOM_JS + self._PAGE_ASKED_JS)
        v8.eval(source)
        v8.eval("""delete entry.dataset.entryBatchId;
                   function alone(derived) { (listeners['wama:poll-data'] || []).forEach(function (f) {
                       f({detail: {id: 5, sentAt: sent, data: {id: 5, derived: derived}}}); }); }""")
        v8.eval("alone(3); reply(served([['6', '7']])); alone(3);")
        self.assertEqual((1, 1), (v8.eval('fetched.length'), v8.eval('Object.keys(stored).length')),
                         'two shown for three counted : the mark is kept, the page not asked again')
        v8.eval('delete entry.dataset.entryBatchId; entry.blocks.length = 0; alone(0);')
        self.assertEqual((1, 0, 0), (v8.eval('fetched.length'), v8.eval('Object.keys(stored).length'),
                                     v8.eval('reloads')), 'zero counted, zero shown : the mark is lifted')
        v8.eval('alone(3);')
        self.assertEqual(2, v8.eval('fetched.length'), 'as many born again : a new fact, asked for')
        # The same for a card set BARE whose page could not set its born cards (not rendered : the
        # fallback, once) : back to zero it has no envelope to compare — the mark goes all the same.
        v8 = MiniRacer()
        v8.eval(self._FAMILY_DOM_JS + self._PAGE_ASKED_JS)
        v8.eval(source)
        v8.eval(bare)
        v8.eval("alone(2); reply(served([['6', '7']], {absent: true})); alone(2);")
        self.assertEqual((1, 1), (v8.eval('fetched.length'), v8.eval('Object.keys(stored).length')),
                         'two counted, none set : the mark is kept')
        v8.eval('alone(0);')
        self.assertEqual(0, v8.eval('Object.keys(stored).length'), 'zero counted for a bare card too')
        v8.eval('alone(2);')
        self.assertEqual(2, v8.eval('fetched.length'), 'born again : asked for')
        # A card that is not of a queue, or carries no address to ask it again, is left alone.
        v8 = MiniRacer()
        v8.eval(self._FAMILY_DOM_JS + self._PAGE_ASKED_JS)
        v8.eval(source)
        v8.eval(bare + "delete entry.source.dataset.cardUrl; answer(2);")
        self.assertEqual((0, 0), (v8.eval('fetched.length'), v8.eval('reloads')))

    def test_a_page_that_never_answers_and_a_browser_without_storage(self):
        """2026-12-25 — two holes of the pose. A page read that never came back held every next one,
        without end : it is given up after a delay, and the page is rendered again, once. And without
        session storage nothing was done at all : the born cards are now set (« once » is kept in the
        page), but the page is never reloaded — nothing would keep it from looping."""
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv')
        js = Path(__file__).parent.parent / 'static/common/js'
        source = (js / 'queue-actions.js').read_text(encoding='utf-8')
        v8 = MiniRacer()
        v8.eval(self._FAMILY_DOM_JS + self._PAGE_ASKED_JS)
        v8.eval(source)
        v8.eval("""var timers = [], cleared = 0;
                   function setTimeout(f, ms) { timers.push([f, ms]); return timers.length; }
                   function clearTimeout() { cleared++; }
                   function AbortController() { this.signal = {};
                       this.abort = function () { waiting.shift(); refusing.shift()(new Error('aborted')); }; }""")
        v8.eval('answer(3);')
        self.assertEqual((1, 1), (v8.eval('fetched.length'), v8.eval('timers.length')))
        self.assertGreaterEqual(v8.eval('timers[0][1]'), 30000, 'a slow page is not given up too early')
        v8.eval('timers[0][0]();')
        v8.eval('answer(3);')
        self.assertEqual((1, 1, [['6', '7']]), (v8.eval('reloads'), v8.eval('fetched.length'),
                                                [list(b) for b in v8.eval('shown()')]),
                         'given up : rendered again once, nothing set')
        v8.eval("answer(4); reply(served([['6', '7', '8', '9']]));")
        self.assertEqual((2, [['6', '7', '8', '9']]), (v8.eval('cleared'), [list(b) for b in v8.eval('shown()')]),
                         'the next demand is not held ; a page that came back stops its delay')
        # Without session storage.
        v8 = MiniRacer()
        v8.eval(self._FAMILY_DOM_JS + self._PAGE_ASKED_JS)
        v8.eval(source)
        v8.eval("""sessionStorage.getItem = sessionStorage.setItem = sessionStorage.removeItem =
                       function () { throw new Error('no storage'); };""")
        v8.eval("answer(3); reply(served([['6', '7', '8']]));")
        self.assertEqual(([['6', '7', '8']], 0), ([list(b) for b in v8.eval('shown()')], v8.eval('reloads')),
                         'set in place')
        v8.eval("answer(5); reply(served([['6', '7', '8']])); answer(5); answer(5);")
        self.assertEqual(2, v8.eval('fetched.length'), 'a count that still differs : asked once, not at each turn')
        v8.eval('answer(3);')                   # they agree : the marks of the page are lifted
        v8.eval('answer(5);')
        self.assertEqual(3, v8.eval('fetched.length'), 'the same count later is a new fact')
        v8.eval('reply(null, false); answer(2, 3);')
        self.assertEqual(0, v8.eval('reloads'), 'never reloaded without a storage to say « once »')

    def test_a_lot_set_after_the_page_loaded_gets_its_fold_and_folds_the_others(self):
        """2026-12-25 — the lot of the cards born under a card is set in the page AFTER it loaded :
        `WamaQueue.initPiles` is replayable. The new lot gets the fold kept for it, opening it folds
        the others (the piles of the MOMENT, not those of the load), and a lot already followed is
        not followed twice."""
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv')
        js = Path(__file__).parent.parent / 'static/common/js'
        v8 = MiniRacer()
        v8.eval("""
            var kept = {wama_batch_app_2: 'open'}, piles = [], hidden = [];
            var localStorage = {getItem: function (k) { return kept[k] || null; },
                                setItem: function (k, v) { kept[k] = v; }};
            function pile(id) {
                var p = {id: 'batchItems' + id, dataset: {wamaBatchKey: 'app_' + id}, on: {}, shown: false,
                         classList: {add: function (c) { if (c === 'show') p.shown = true; },
                                     contains: function (c) { return c === 'show' && p.shown; }},
                         contains: function (o) { return o === p; },
                         addEventListener: function (t, f) { (p.on[t] = p.on[t] || []).push(f); },
                         fire: function (t) { (p.on[t] || []).forEach(function (f) { f({target: p}); }); }};
                piles.push(p);
                return p;
            }
            var document = {cookie: '', readyState: 'loading', addEventListener: function () {},
                            querySelector: function () { return null; },
                            querySelectorAll: function (s) { return /data-wama-batch-key/.test(s) ? piles.slice() : []; }};
            var bootstrap = {Collapse: function (el) { this.hide = function () { hidden.push(el.id); el.shown = false; }; }};
            bootstrap.Collapse.getInstance = function () { return null; };
            var window = {location: {href: 'http://t/'}, bootstrap: bootstrap};
            var first = pile(1);
        """)
        v8.eval((js / 'wama-queue.js').read_text(encoding='utf-8'))
        v8.eval('window.WamaQueue.initPiles(); first.shown = true;')
        listeners = "function (p) { return (p.on['show.bs.collapse'] || []).length; }"
        self.assertEqual(2, v8.eval(f'({listeners})(first)'), 'the fold kept and the accordion')
        # A lot set since : the fold kept for it (« open »), and its own listeners.
        v8.eval('var born = pile(2); window.WamaQueue.initPiles();')
        self.assertEqual((True, 2, 2), (v8.eval('born.shown'), v8.eval(f'({listeners})(born)'),
                                        v8.eval(f'({listeners})(first)')),
                         'the new lot is restored and followed ; the first is not followed twice')
        v8.eval("born.fire('show.bs.collapse');")
        self.assertEqual(['batchItems1'], list(v8.eval('hidden')), 'opening the new lot folds the other')
        v8.eval("hidden = []; first.shown = true; born.shown = true; first.fire('show.bs.collapse');")
        self.assertEqual(['batchItems2'], list(v8.eval('hidden')),
                         'and a lot of the load folds the one set since')

    def test_a_lot_reads_its_own_daughters_and_opening_a_lot_keeps_its_lineage_open(self):
        """2026-11-24 — the lot of the cards derived from a DAUGHTER is shown under her, inside the
        lot. Whatever acts on « the daughters of a lot » reads them through ONE reader
        (`WamaQueueActions.ownCards`) that leaves the cards of the lots shown below ; and opening a
        lot never folds the lot that holds it (`WamaQueue.pilesToClose`)."""
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv')
        js = Path(__file__).parent.parent / 'static/common/js'
        v8 = MiniRacer()
        v8.eval("""
            var asked = [];
            var document = {cookie: '', readyState: 'loading', addEventListener: function () {},
                            querySelector: function () { return null; },
                            querySelectorAll: function () { return []; }};
            var window = {location: {href: 'http://t/'}};
            function node(name) {
                var n = {name: name, inside: [], shown: true,
                         classList: {contains: function (c) { return c === 'show' && n.shown; }},
                         contains: function (o) { return o === n || n.inside.indexOf(o) !== -1; }};
                return n;
            }
            // A lot : two daughters ; under the first, the lot of its two derived cards.
            var group = node('group'), below = node('below');
            group.inside.push(below);
            function card(id, block) {
                return {dataset: {id: id}, closest: function (s) { return s === '.wama-derived' ? block : null; }};
            }
            var all = [card('1', null), card('11', below), card('12', below), card('2', null)];
            group.querySelectorAll = function (s) { asked.push(s); return all.slice(); };
            below.querySelectorAll = function () { return [all[1], all[2]]; };
        """)
        v8.eval((js / 'queue-actions.js').read_text(encoding='utf-8'))
        ids = "function (c) { return c.dataset.id; }"
        self.assertEqual(['1', '2'], list(v8.eval(f"window.WamaQueueActions.ownCards(group).map({ids})")))
        self.assertEqual(['11', '12'], list(v8.eval(f"window.WamaQueueActions.ownCards(below).map({ids})")))
        v8.eval("window.WamaQueueActions.ownCards(group, '.job-card[data-id]')")
        self.assertEqual('.job-card[data-id]', v8.eval("asked[asked.length - 1]"), 'the selector asked')
        v8.eval((js / 'wama-queue.js').read_text(encoding='utf-8'))
        v8.eval("""
            var outer = node('outer'), nested = node('nested'), other = node('other');
            outer.inside.push(nested);
            function closed(opened) {
                return window.WamaQueue.pilesToClose([outer, nested, other], opened)
                    .map(function (n) { return n.name; });
            }
        """)
        self.assertEqual(['other'], list(v8.eval('closed(nested)')), 'the lot that holds it stays open')
        self.assertEqual(['other'], list(v8.eval('closed(outer)')), 'and the lots it holds')
        self.assertEqual(['outer', 'nested'], list(v8.eval('closed(other)')), 'another pile folds both')
        v8.eval('other.shown = false;')
        self.assertEqual([], list(v8.eval('closed(nested)')), 'a folded pile is left alone')
        # Every reader of the daughters of a lot goes through it — none reads the cards below.
        for name, reads in (('queue-actions.js', 2), ('wama-card-menu.js', 1),
                            ('wama-inspector.js', 2), ('wama-queue-dnd.js', 1)):
            source = (js / name).read_text(encoding='utf-8')
            with self.subTest(brick=name):
                self.assertGreaterEqual(len(re.findall(r'\bownCards\((?!holder)', source)), reads)
                self.assertEqual([], re.findall(
                    r"(?:group|groupEl|collapse)\.querySelectorAll\([^)]*data-id", source))
                self.assertNotIn("$$('.wama-card[data-id]', card.closest('.batch-group')", source)
        queue = (js / 'wama-queue.js').read_text(encoding='utf-8')
        self.assertEqual(3, queue.count('e.target'),
                         'the event of a lot shown below rises to the lot that holds it : not its own')

    def test_the_event_the_poller_announces_is_the_one_the_queue_brick_reads(self):
        js = Path(__file__).parent.parent / 'static/common/js'
        poller = (js / 'wama-app-base.js').read_text(encoding='utf-8')
        queue = (js / 'queue-actions.js').read_text(encoding='utf-8')
        announced = set(re.findall(r"new CustomEvent\('(wama:[\w-]+)'", poller))
        read = set(re.findall(r"addEventListener\('(wama:[\w-]+)'", queue))
        self.assertIn('wama:poll-data', announced & read)
        body = queue[queue.index("addEventListener('wama:poll-data'"):]
        body = body[:body.index('});')]
        for trace in ('batch.total', 'markFocus', 'location.reload', 'sessionStorage'):
            self.assertIn(trace, body, 'reshaped by the server render, focused, once per total')

    # A lot of three on the page, the common queue brick loaded in V8 with a fake DOM, fetch and
    # clock : a click on 🗑 of card 1, then the answers of the follower of card 2.
    _QUEUE_V8 = """
        var now = 1000, reloads = 0, stored = {};
        Date.now = function () { return now; };
        var listeners = {};
        var location = {reload: function () { reloads++; }, href: 'http://t/enhancer/'};
        var sessionStorage = {getItem: function (k) { return stored[k] || null; },
                              setItem: function (k, v) { stored[k] = v; }};
        var group = {dataset: {batchId: '9'}, children: [],
                     querySelectorAll: function () { return group.children.slice(); },
                     querySelector: function () { return null; },
                     matches: function (s) { return s === '.batch-group'; },
                     remove: function () {}, closest: function () { return null; }};
        function card(id) {
            var c = {dataset: {id: id},
                     closest: function (s) { return s.split(', ').indexOf('.batch-group') !== -1 ? group : null; },
                     querySelector: function () { return null; },     // the `passes` follower asks it
                     remove: function () { group.children = group.children.filter(function (x) { return x !== c; }); }};
            group.children.push(c);
            return c;
        }
        var c1 = card('1'), c2 = card('2'), c3 = card('3');
        var btn = {dataset: {deleteUrl: '/enhancer/delete/1/', id: '1', confirm: 'false'},
                   querySelector: function () { return null; },
                   closest: function (s) { return s === '.delete-btn[data-delete-url]' ? btn
                                                : s === '.wama-card' ? c1 : null; }};
        var document = {cookie: '', addEventListener: function (t, f) { (listeners[t] = listeners[t] || []).push(f); },
                        querySelector: function (s) { var m = /data-id="(\\d+)"/.exec(s);
                            return m ? (group.children.filter(function (c) { return c.dataset.id === m[1]; })[0] || null) : null; },
                        querySelectorAll: function () { return []; }};
        var window = {location: location}, alerts = [];
        function FormData() {}
        function alert(m) { alerts.push(m); }
        function fetch() {
            return Promise.resolve({status: 200, ok: true, json: function () {
                return Promise.resolve({deleted: true, batch: {id: 9, total: 2, success_count: 0}}); }});
        }
        function fire(type, e) { (listeners[type] || []).forEach(function (f) { f(e); }); }
        function answer(sentAt, total) {
            fire('wama:poll-data', {detail: {id: 2, sentAt: sentAt, data: {id: 2, batch: {id: 9, total: total}}}});
        }
    """

    def test_an_answer_sent_before_a_removal_never_reloads_the_page(self):
        """The follower of a card of the lot asks its state every 1.2 s. An answer whose request
        left BEFORE a removal was applied still says the lot of before (3), while the page shows 2 :
        read as « cards were born », it reloaded the page (`enhancer.delete_from_batch`, « la page
        s'est RECHARGÉE », 2026-11-21, green when replayed alone). Such an answer says the queue of
        before ; an answer sent after the removal that says more cards still reshapes the page."""
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv')
        js = Path(__file__).parent.parent / 'static/common/js'
        v8 = MiniRacer()
        v8.eval(self._QUEUE_V8)
        v8.eval((js / 'queue-actions.js').read_text(encoding='utf-8'))
        v8.eval("now = 1500; fire('click', {target: btn});")        # the removal, applied at 1500
        self.assertEqual(['2', '3'], list(v8.eval("group.children.map(function (c) { return c.dataset.id; })")))
        v8.eval("now = 1600; answer(1400, 3);")      # left at 1400, before the removal : stale
        self.assertEqual(0, v8.eval('reloads'), 'an answer of before the removal says the old lot')
        v8.eval("now = 3000; answer(2800, 3);")      # left after it, and says one card more
        self.assertEqual(1, v8.eval('reloads'), 'a card born in the lot still reshapes the page')
        # The answer is dated at its DEPARTURE by the common loop, the one every follower runs on.
        poller = (js / 'wama-app-base.js').read_text(encoding='utf-8')
        tick = poller[poller.index('Poller.prototype._tick'):]
        tick = tick[:tick.index('\n  };')]
        self.assertLess(tick.index('const sentAt = Date.now()'), tick.index('fetch(url)'),
                        'dated before the request leaves')
        self.assertIn('sentAt: sentAt', tick[tick.index("'wama:poll-data'"):])


    #: The window of a removal, answered by the test : what it was asked, what was posted.
    _WINDOW_V8 = """
        var asked = [], posted = [], toasts = [], preview = {}, reply = {ok: true, extras: {}}, deleted = {};
        function URLSearchParams(q) { this.q = q; }
        URLSearchParams.prototype.toString = function () { return JSON.stringify(this.q); };
        URLSearchParams.prototype.get = function () { return ''; };
        function URL() { this.searchParams = new URLSearchParams({}); }
        FormData = function () { this.fields = {}; };
        FormData.prototype.append = function (k, v) { this.fields[k] = v; };
        var WamaApp = window.WamaApp = {
            ask: function (o) { asked.push(o); return Promise.resolve(reply); },
            toast: function (m) { toasts.push(m); }, ragRemovalExtras: function () { return []; }};
        var WamaShare = window.WamaShare = {
            coordonnees: function (c) { return {surface: c.surface || 'enhancer', pk: c.dataset.id}; },
            coordonneesDuLot: function () { return {surface: 'enhancer', pk: '9'}; }};
        fetch = function (url, o) {
            var read = url.indexOf('/released-files/preview/') !== -1;
            if (!read) posted.push([url, o.body instanceof FormData ? o.body.fields : JSON.parse(o.body || '{}')]);
            return Promise.resolve({status: 200, ok: true, json: function () {
                return Promise.resolve(read ? preview : deleted); }});
        };
        delete btn.dataset.confirm;
        group.children.forEach(function (c) { c.querySelectorAll = function () { return []; }; });
        document.querySelectorAll = function (s) { var m = /data-id="(\\d+)"/.exec(s);
            return m ? group.children.filter(function (c) { return c.dataset.id === m[1]; }) : []; };
    """

    def _window(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv')
        v8 = MiniRacer()
        v8.eval(self._QUEUE_V8)
        v8.eval(self._WINDOW_V8)
        js = Path(__file__).parent.parent / 'static/common/js'
        v8.eval((js / 'queue-actions.js').read_text(encoding='utf-8'))
        return v8

    def _click(self, v8, setup):
        v8.eval(setup)
        v8.eval("fire('click', {target: btn});")
        for _ in range(6):                                    # one promise settles per `eval`
            v8.eval('1')
        return json.loads(v8.eval('JSON.stringify({asked: asked, posted: posted, toasts: toasts})'))

    def test_the_window_says_each_case_and_posts_what_was_ticked(self):
        answered = "deleted = {deleted: true, batch: {id: 9, total: 2}};"
        with self.subTest('nothing to say : the plain question, no box'):
            seen = self._click(self._window(), answered)
            self.assertEqual(1, len(seen['asked']))
            self.assertIn('définitive', seen['asked'][0]['text'])
            self.assertEqual(([], None), (seen['asked'][0]['extras'], seen['asked'][0]['option']))
            self.assertEqual([['/enhancer/delete/1/', {}]], seen['posted'])
        with self.subTest('drawn, box left : named, nothing more posted'):
            seen = self._click(self._window(), answered + "preview = {drawn: ['Composer #3', 'Reader #2']};")
            [extra] = seen['asked'][0]['extras']
            self.assertEqual(('drawn', False, ['Composer #3', 'Reader #2']),
                             (extra['key'], extra['checked'], extra['details']))
            self.assertEqual([['/enhancer/delete/1/', {}]], seen['posted'])
        with self.subTest('drawn, ticked : posted, and the cards of THIS surface leave the page'):
            v8 = self._window()
            seen = self._click(v8, "preview = {drawn: ['a', 'b']}; reply = {ok: true, extras: {drawn: true}};"
                               "c3.surface = 'composer';"
                               "deleted = {deleted: true, batch: {id: 9, total: 2}, drawn: {message: 'parti',"
                               " removed: [{surface: 'enhancer', id: 2, batch: {id: 9, total: 1}},"
                               "           {surface: 'enhancer', id: 3, batch: null}]}};")
            self.assertEqual([['/enhancer/delete/1/', {'drawn': '1'}]], seen['posted'])
            self.assertEqual(['3'], list(v8.eval('group.children.map(function (c) { return c.dataset.id; })')),
                             'card 3 is the one of another app that bears the same number')
            self.assertIn('parti', seen['toasts'])
        with self.subTest('shared : ceded, not « définitive »'):
            seen = self._click(self._window(), answered + "preview = {shared: {text: 'Il est partagé.'}};")
            self.assertEqual('Il est partagé.', seen['asked'][0]['text'])
            self.assertIn('dessaisir', seen['asked'][0]['okLabel'])
        with self.subTest('shared and stuck : said, nothing asked, nothing posted'):
            seen = self._click(self._window(), "preview = {shared: {text: 'x', refused: 'traitement en cours'}};")
            self.assertEqual(([], []), (seen['asked'], seen['posted']))
            self.assertIn('traitement en cours', seen['toasts'][0])
        with self.subTest('a lot partly shared : deleted AND ceded, both said'):
            seen = self._click(self._window(), answered
                               + "preview = {shared: {text: '1 de ses cards', partial: true}};")
            self.assertIn('définitive', seen['asked'][0]['text'])
            self.assertIn('1 de ses cards', seen['asked'][0]['text'])
            self.assertEqual('Supprimer', seen['asked'][0]['okLabel'])
        with self.subTest('the reading failed : the window says it does not know'):
            seen = self._click(self._window(), answered + "preview = {unread: true};")
            self.assertIn('n’a pas pu lire', seen['asked'][0]['text'])

    def test_a_filtered_queue_cleared_with_what_was_drawn_keeps_its_filter(self):
        """The answer of the window turns the body into a form : the cards SHOWN went missing from it,
        and « Tout effacer » under a filter would have cleared the whole queue (2026-12-27)."""
        v8 = self._window()
        seen = self._click(v8, """
            var clear = {dataset: {}, querySelector: function () { return null; },
                getAttribute: function (a) { return a === 'data-queue-clear-url' ? '/enhancer/clear/' : ''; },
                closest: function (s) { return s === '[data-queue-clear-url]' ? clear : null; }};
            btn = clear;
            document.querySelectorAll = function (s) { return s === '[data-wama-dnd]' ? [{closest: function () { return null; }}]
                : s.indexOf('data-preview-url') !== -1 ? [c1] : []; };
            window.WamaQueue = {narrowedBy: function () { return ['la recherche']; }, visibleCards: function () { return ['1', '3']; }};
            var WamaQueue = window.WamaQueue;
            preview = {drawn: ['a']}; reply = {ok: true, extras: {drawn: true}}; deleted = {success: true};""")
        self.assertEqual(('/enhancer/clear/', {'shown': '1,3', 'drawn': '1'}), tuple(seen['posted'][-1]))
        self.assertIn('que ce filtre masque', seen['asked'][0]['text'], 'the box reaches past the filter')


# ── La grille : les critères qui tiennent ce palier ───────────────────────────────────────────

class CriteresDeLaGrilleTest(SimpleTestCase):
    """Les critères ajoutés le 2026-09-15, mesurés sur des apps FICTIVES — l'état réel du parc se
    lit par `check_app_conformity`, jamais ici. Chaque critère a sa contre-épreuve : un cas
    ROUGE, et un commentaire citant l'ancienne forme qui ne doit PAS le faire rougir."""

    URLS = ("path('delete/<int:pk>/', views.delete, name='delete'),\n"
            "path('card/<int:pk>/html/', views.card_html, name='card_html'),\n")

    def _app(self, fichiers):
        import tempfile
        from wama.common.services import conformity_checker as cc
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        for nom, contenu in fichiers.items():
            chemin = Path(dossier.name) / nom
            chemin.parent.mkdir(parents=True, exist_ok=True)
            chemin.write_text(contenu, encoding='utf-8')
        f = cc._AppFiles('app_fictive')
        f.root = Path(dossier.name)
        return f, cc

    def _critere(self, cle):
        from wama.common.services import conformity_checker as cc
        return next(c for c in cc.CRITERIA if c.key == cle)

    def test_suppression_la_brique_est_verte_la_main_rouge_un_commentaire_neutre(self):
        brique = "s = batch_snapshot(x)\nreturn JsonResponse({'batch': batch_state(s, M)})\n"
        f, cc = self._app({'urls.py': self.URLS, 'views.py': brique})
        self.assertIs(cc._delete_batch_state(f)[0], True)
        f, cc = self._app({'urls.py': self.URLS,
                           'views.py': "return JsonResponse({'batch_changed': b is not None})\n"})
        self.assertIs(cc._delete_batch_state(f)[0], False)
        f, cc = self._app({'urls.py': self.URLS, 'views.py': '# ex-batch_changed\n' + brique})
        self.assertIs(cc._delete_batch_state(f)[0], True)
        f, cc = self._app({'urls.py': self.URLS, 'views.py': 'return JsonResponse({"b": batch_state(s, M)})\n'})
        self.assertEqual(cc._delete_batch_state(f)[0], 'partial')
        f, cc = self._app({'urls.py': "path('', v, name='index'),\n", 'views.py': ''})
        self.assertIsNone(cc._delete_batch_state(f)[0])

    def test_card_seule_in_batch_par_la_brique_vert_calcule_ou_absent_rouge(self):
        f, cc = self._app({'urls.py': self.URLS,
                           'views.py': "render(r, 't', {'elem': e, 'in_batch': is_batch_child(e)})\n"})
        self.assertIs(cc._card_in_batch(f)[0], True)
        f, cc = self._app({'urls.py': self.URLS,
                           'views.py': "in_batch = L.objects.filter(t=t, batch__total__gt=1).exists()\n"})
        self.assertIs(cc._card_in_batch(f)[0], False)
        f, cc = self._app({'urls.py': self.URLS, 'views.py': "render(r, 't', {'elem': e})\n"})
        self.assertIs(cc._card_in_batch(f)[0], False)
        f, cc = self._app({'urls.py': "path('', v, name='index'),\n", 'views.py': ''})
        self.assertIsNone(cc._card_in_batch(f)[0])

    def test_rafraichir_une_card_par_la_brique_vert_copie_locale_rouge(self):
        f, cc = self._app({'static/a/js/a.js': 'WamaApp.fetchCard(APP.urls.cardHtml, id);\n'})
        self.assertIs(cc._card_refresh_common(f)[0], True)
        f, cc = self._app({'static/a/js/a.js': 'async function upsertCard(i) { fetch(urlFor("cardHtml", i)); }\n'})
        self.assertIs(cc._card_refresh_common(f)[0], False)
        # Nom de fonction quelconque, URL tenue ailleurs : la MENTION de la route suffit.
        f, cc = self._app({'static/a/js/a.js': 'const tpl = IMAGER_CARD.urls.cardHtml;\n'})
        self.assertIs(cc._card_refresh_common(f)[0], False)
        f, cc = self._app({'static/a/js/a.js': ('WamaApp.fetchCard(u, id);\n'
                                               'fetch(WamaApp.getUrl(APP.cardHtmlUrlTemplate, id));\n')})
        self.assertEqual(cc._card_refresh_common(f)[0], 'partial')
        f, cc = self._app({'static/a/js/a.js': '// ancien refreshCard sur cardHtml\n'})
        self.assertIsNone(cc._card_refresh_common(f)[0])

    def test_cycle_de_modale_par_la_brique_vert_a_la_main_rouge_sans_ouvreur_non_applicable(self):
        ouvreur = 'WamaQueueActions.onSettings(function (id) { ouvrir(id); });\n'
        f, cc = self._app({'static/a/js/a.js': ouvreur + 'WamaParams.settingsModal({ id: id });\n'})
        self.assertIs(cc._settings_modal_cycle(f)[0], True)
        f, cc = self._app({'static/a/js/a.js': ouvreur + 'WamaParams.render(host, schema, {});\n'})
        self.assertIs(cc._settings_modal_cycle(f)[0], False)
        f, cc = self._app({'static/a/js/a.js': '// WamaQueueActions.onSettings cité en commentaire\n'})
        self.assertIsNone(cc._settings_modal_cycle(f)[0])

    def test_modele_de_lot_porte_les_deux_contrats_communs(self):
        modele = 'class LotX(BatchMixin, QueueOrderMixin, ScopedVisibility):\n    pass\n'
        f, _cc = self._app({'models.py': modele})
        self.assertIs(self._critere('batch_semantics').fn(f)[0], True)
        self.assertIs(self._critere('queue_order').fn(f)[0], True)
        f, _cc = self._app({'models.py': 'class LotX(QueueOrderMixin, models.Model):\n    pass\n'})
        self.assertIs(self._critere('batch_semantics').fn(f)[0], False,
                      "le défaut de la jumelle `converter_01` du 15/09 : lot sans `is_unitary`")

    def test_les_mecanismes_de_ce_palier_ont_chacun_un_critere(self):
        from wama.common.services.mecanismes_scan import orphan_criteria, mechanisms_without_criterion
        sans = {m.key for m, _apps in mechanisms_without_criterion()}
        for cle in ('queue_order', 'inspector', 'app_scripts'):
            self.assertNotIn(cle, sans, f"mécanisme `{cle}` : aucun critère ne le vérifie")
        self.assertEqual(orphan_criteria(), [])

    def test_app_scripts_the_socle_is_green_recopied_tags_red_both_partial(self):
        """ROUTE §11 #25 (2026-10-03) : le socle JS d'app inclus, ou ses balises recopiées."""
        page = 'templates/app_fictive/index.html'
        socle = "{% include 'common/_app_scripts.html' with with_modes=True %}\n"
        tag = "<script src=\"{% static_v 'common/js/wama-params.js' %}\"></script>\n"
        crit = self._critere('app_scripts_common').fn
        self.assertIs(crit(self._app({page: socle})[0])[0], True)
        self.assertIs(crit(self._app({page: tag})[0])[0], False)
        self.assertEqual(crit(self._app({page: socle + tag})[0])[0], 'partial')
        self.assertIsNone(crit(self._app({page: '<div></div>\n'})[0])[0])
        # Un COMMENTAIRE qui cite le socle ne l'inclut pas.
        self.assertIs(crit(self._app({page: "{# _app_scripts.html #}\n" + tag})[0])[0], False)


class BatchActionsOwnedByTheBrickTest(SimpleTestCase):
    """▶ ⧉ 🗑 ↓ of a LOT belong to the common brick (`queue-actions.js`, `batchAction`): it holds
    the click, the confirmation, the POST and the reload, and an app only DECLARES what follows
    (`onBatchStarted`, `onBatchSettings`). Measured on 2026-10-13: the reader still bound the same
    buttons itself (handlers of April, older than the brick) — every click left TWICE, a ⧉ made
    two copies of the lot, a ▶ launched it twice. Held on every app's script, never on one."""

    #: `settings` since 2026-11-17: the brick holds the ⚙ click and calls the opener an app declares
    #: (`onBatchSettings`, per domain) — three apps listened to it themselves as well (enhancer,
    #: imager, avatarizer), and the brick warned « no opener declared » on each click.
    OWNED = ('start', 'delete', 'duplicate', 'realign', 'settings')
    BRICK = Path('wama/common/static/common/js/queue-actions.js')

    @staticmethod
    def _code(text):
        """The script without its comments: a comment that names the old binding binds nothing."""
        text = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
        return re.sub(r'(?m)(^|[^:"\'`])//[^\n]*', r'\1', text)

    def _bindings(self, text):
        owned = '|'.join(self.OWNED)
        pattern = (r"(querySelectorAll|closest)\(\s*['\"`][^'\"`]*\.batch-(?:%s)-btn\b" % owned)
        return [m.group(0) for m in re.finditer(pattern, self._code(text))]

    def _scripts(self):
        from django.conf import settings
        from wama.common.app_registry import APP_CATALOG
        # A sandbox twin is measured against its source by its own grid, never by this suite.
        twins = {k for k, v in APP_CATALOG.items() if (v or {}).get('sandbox')}
        base = Path(settings.BASE_DIR)
        for root in ('wama', 'wama_lab', 'wama_data'):
            for path in (base / root).rglob('static/**/*.js'):
                rel = path.relative_to(base)
                if (rel == self.BRICK or 'vendor' in rel.parts or 'vendors' in rel.parts
                        or rel.parts[1] in twins):
                    continue
                yield rel, path.read_text(encoding='utf-8', errors='replace')

    def test_no_app_binds_a_lot_action_the_brick_owns(self):
        found = {str(rel): hits for rel, text in self._scripts() if (hits := self._bindings(text))}
        self.assertEqual({}, found, 'a lot action bound by the app as well as by the brick '
                                    'leaves twice — declare the follow-up to WamaQueueActions')

    def test_the_rule_sees_a_binding_and_not_a_comment_nor_a_proxy_click(self):
        self.assertTrue(self._bindings(
            "document.querySelectorAll('.batch-duplicate-btn').forEach(b => b.onclick = f);"))
        self.assertTrue(self._bindings("const b = e.target.closest('.batch-start-btn');"))
        self.assertFalse(self._bindings("// document.querySelectorAll('.batch-delete-btn')"))
        # The card menu PROXIES a click to the brick's button: that is no second binding.
        self.assertFalse(self._bindings("var dup = env.querySelector('.batch-duplicate-btn');"))
        # The ⚙ of a lot is the brick's too: it dispatches it to the opener the app declares.
        self.assertTrue(self._bindings("const b = e.target.closest('.batch-settings-btn');"))
