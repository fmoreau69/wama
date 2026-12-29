"""Tests de la brique COMMUNE d'auto-sélection de modèle (`common/utils/auto_model.py`).

Trois surfaces : la résolution (« auto » → tirage par le domaine du schéma, valeur
explicite respectée, repli sans jamais lever), la prévision (le modèle qui serait retenu
maintenant), et l'endpoint d'options (« auto » servi en 1ʳᵉ position, opt-in `auto=1`).
"""

from unittest import mock

from django.contrib.auth import get_user_model
from django.test import Client, SimpleTestCase, TestCase

from wama.common.utils.auto_model import (
    ASSISTANT_OPENING, AUTO_LABEL, catalog_domain, cloud_keys_for, is_auto, predict_model_choice, resolve_model_choice,
)
from wama.model_manager.models import AIModel


def _tts(model_key, name, vram_gb, engine=None):
    return AIModel.objects.create(
        model_key=model_key, name=name, model_type='speech', source='synthesizer',
        vram_gb=vram_gb, is_available=True, is_downloaded=True,
        capabilities={'task': 'text-to-speech', 'modalities': ['audio']},
        composition={'runtime': {'engine': engine}} if engine else {},
    )


class ResolutionAutoTest(TestCase):

    def setUp(self):
        self.leger = _tts('synthesizer:tts-leger', 'TTS léger', 0.5)
        self.lourd = _tts('synthesizer:tts-lourd', 'TTS lourd', 4.0)

    def test_une_valeur_explicite_revient_telle_quelle(self):
        self.assertEqual(
            resolve_model_choice('synthesizer:tts-lourd', app_id='synthesizer'),
            'synthesizer:tts-lourd')

    def test_auto_tire_dans_le_domaine_declare_au_schema_et_rend_la_cle_entiere(self):
        """Le domaine du tirage EST celui des options (`options_query` du schéma) ; sans
        `source`, l'espace de clés du retour est la clé catalogue ENTIÈRE (règle
        `select_model_id`, mesurée le 2026-09-01)."""
        choix = resolve_model_choice('auto', app_id='synthesizer', fallback='repli')
        self.assertIn(choix, {'synthesizer:tts-leger', 'synthesizer:tts-lourd'})

    def test_une_valeur_vide_vaut_auto(self):
        self.assertTrue(is_auto(''))
        self.assertTrue(is_auto(None))
        choix = resolve_model_choice('', app_id='synthesizer', fallback='repli')
        self.assertIn(choix, {'synthesizer:tts-leger', 'synthesizer:tts-lourd'})

    def test_a_model_that_just_failed_is_never_drawn_again(self):
        """`exclude` (2026-12-04), through the REAL selector: `play_drawn_model` counts on it."""
        first = resolve_model_choice('auto', app_id='synthesizer', fallback='')
        second = resolve_model_choice('auto', app_id='synthesizer', fallback='', exclude=[first])
        self.assertEqual({'synthesizer:tts-leger', 'synthesizer:tts-lourd'}, {first, second})
        self.assertEqual('', resolve_model_choice('auto', app_id='synthesizer', fallback='',
                                                  exclude=[first, second]))

    def test_catalogue_vide_rend_le_repli_sans_lever(self):
        AIModel.objects.all().delete()
        self.assertEqual(
            resolve_model_choice('auto', app_id='synthesizer', fallback='le-repli'),
            'le-repli')

    def test_un_domaine_introuvable_rend_le_repli_sans_lever(self):
        """Une app sans select `catalog` au schéma (ou un spec vide) ne doit pas faire
        échouer un lancement : la brique encaisse et rend le repli."""
        self.assertEqual(
            resolve_model_choice('auto', spec={}, fallback='le-repli'), 'le-repli')

    def test_le_domaine_des_deux_adopteurs_est_lisible_au_schema(self):
        self.assertEqual(catalog_domain('synthesizer'), {'task': 'text-to-speech'})
        self.assertEqual(catalog_domain('avatarizer'), {'task': 'text-to-speech'})


class UneVoixCloneeExigeUnMoteurQuiCloneTest(TestCase):
    """Décision Fabien (13/09) : « auto » reste COMPATIBLE avec une voix clonée dans l'UI ;
    c'est le TIRAGE qui porte la contrainte (`requires=['supports_cloning']`)."""

    def setUp(self):
        self.muet = _tts('synthesizer:tts-muet', 'TTS sans clonage', 0.5)
        self.muet.capabilities['supports_cloning'] = False
        self.muet.save(update_fields=['capabilities'])
        self.cloneur = _tts('synthesizer:tts-cloneur', 'TTS qui clone', 4.0)
        self.cloneur.capabilities['supports_cloning'] = True
        self.cloneur.save(update_fields=['capabilities'])

    def test_sans_exigence_le_tirage_prend_le_leger(self):
        self.assertEqual(resolve_model_choice('auto', app_id='synthesizer', quality_intent=0,
                                              fallback='r'), 'synthesizer:tts-muet')

    def test_avec_une_voix_clonee_le_tirage_ne_retient_qu_un_moteur_qui_clone(self):
        self.assertEqual(resolve_model_choice('auto', app_id='synthesizer', quality_intent=0,
                                              requires=['supports_cloning'], fallback='r'),
                         'synthesizer:tts-cloneur')

    def test_les_deux_workers_portent_l_exigence_au_tirage(self):
        from pathlib import Path
        from unittest import mock
        from django.conf import settings
        # Synthesizer : le tirage vit dans `utils/speech_render.resolve_tts_model` depuis le
        # 2026-09-28 (le worker ET l'aperçu de voix l'appellent) — on mesure le COMPORTEMENT, plus
        # une phrase du worker.
        from wama.synthesizer import workers
        from wama.synthesizer.models import VoiceSynthesis
        from wama.synthesizer.utils import speech_render
        from wama.common.utils.auto_model import declared_resolution
        self.assertIs(workers.resolve_tts_model, speech_render.resolve_tts_model)
        # Depuis le 2026-10-28 les deux passent la VOIX au tirage (clé `voice`), qui en tire
        # l'exigence (`auto_model.narrow_by_voice`) — et la contrainte est la même pour tous.
        # Depuis le 2026-12-13 la voix vient de la DÉCLARATION du select (`options_resolution`,
        # lue par le tirage NOMMÉ), comme la prévision : plus passée à la main.
        for app in ('synthesizer', 'avatarizer'):
            self.assertEqual('voice_preset', declared_resolution(app, 'tts_model').get('voice'), app)
        item = VoiceSynthesis(tts_model='auto', voice_preset='ua_1')
        with mock.patch('wama.model_manager.services.select_model_id',
                        return_value='synthesizer:tts-cloneur') as draw:
            self.assertEqual('synthesizer:tts-cloneur',
                             speech_render.resolve_tts_model(item, fallback='r'))
        self.assertEqual(['supports_cloning'], draw.call_args.kwargs.get('requires'),
                         'the declared voice bounds the draw to an engine that clones')
        self.assertEqual(resolve_model_choice('auto', app_id='synthesizer', quality_intent=0,
                                              voice='ua_1', fallback='r'),
                         'synthesizer:tts-cloneur')
        # Avatarizer : son worker nomme le même select au tirage commun.
        src = (Path(settings.BASE_DIR) / 'wama/avatarizer/workers.py').read_text(encoding='utf-8')
        self.assertIn("field='tts_model', item=job, ctx=ctx", src)

    def test_auto_n_est_jamais_grise_par_la_brique_d_appariement(self):
        from pathlib import Path
        from django.conf import settings
        js = (Path(settings.BASE_DIR) / 'wama/common/static/common/js/wama-input-match.js').read_text(encoding='utf-8')
        # Forme généralisée le 2026-10-05 (l'« auto » d'un groupe aussi) ; le COMPORTEMENT est
        # exercé en V8 par `tests_input_match_capability` (jumeau de `auto_model.is_auto`).
        self.assertIn("if (isAutoValue(mid)) return true;", js)


class PrevisionTest(TestCase):

    def setUp(self):
        self.seul = _tts('synthesizer:tts-seul', 'TTS seul', 0.5)

    def test_la_prevision_nomme_le_modele_et_sa_vram(self):
        p = predict_model_choice({'task': 'text-to-speech'})
        self.assertIsNotNone(p)
        self.assertEqual(p['id'], 'synthesizer:tts-seul')
        self.assertEqual(p['name'], 'TTS seul')
        self.assertEqual(p['vram_gb'], 0.5)

    def test_sans_candidat_la_prevision_rend_None(self):
        AIModel.objects.all().delete()
        self.assertIsNone(predict_model_choice({'task': 'text-to-speech'}))


class PreviewOriginTest(TestCase):
    """2026-10-13 (Fabien): « Prévu : qwen-3.8-27b » did not say it was ILaaS. The preview carries
    WHERE the model runs — the sentence of the menu's group titles (`AIModel.origin_label`) — and
    the note under the select shows it."""

    def test_a_local_preview_says_local(self):
        _tts('synthesizer:tts-seul', 'TTS seul', 0.5)
        self.assertEqual('WAMA local', predict_model_choice({'task': 'text-to-speech'})['origin'])

    def test_a_remote_preview_names_its_provider(self):
        from unittest import mock
        from wama.model_manager.models import EXECUTION_CLOUD
        remote = AIModel.objects.create(
            model_key='ilaas:qwen-3.8-27b', name='qwen-3.8-27b', model_type='llm', source='ilaas',
            execution=EXECUTION_CLOUD, cost_tier='free', is_available=True)
        with mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                        return_value=remote.model_key):
            origin = predict_model_choice({'model_type': 'llm'})['origin']
        self.assertEqual(remote.origin_label, origin)
        self.assertIn('ILaaS', origin)
        self.assertIn('souverain', origin)

    def test_the_note_under_the_select_shows_the_origin(self):
        """On the SERVED file, in V8: the origin is said; a remote model shows no local VRAM."""
        from pathlib import Path
        from django.conf import settings
        from py_mini_racer import MiniRacer
        v8 = MiniRacer()
        v8.eval("var window = {}; var document = {readyState: 'complete', "
                "addEventListener: function () {}, querySelectorAll: function () { return []; }};")
        v8.eval((Path(settings.BASE_DIR) / 'staticfiles/common/js/wama-params.js')
                .read_text(encoding='utf-8'))
        remote = v8.eval("window.WamaParams.autoPreviewText({name: 'qwen-3.8-27b', vram_gb: 0, "
                         "origin: 'Cloud souverain · ILaaS (ESR) · gratuit (quota)'})")
        self.assertEqual('Prévu : qwen-3.8-27b · Cloud souverain · ILaaS (ESR) · gratuit (quota)'
                         ' — réévalué au lancement', remote)
        local = v8.eval("window.WamaParams.autoPreviewText({name: 'qwen3.5:4b', vram_gb: 3.4, "
                        "origin: 'WAMA local · Ollama'})")
        self.assertEqual('Prévu : qwen3.5:4b (3.4 Go) · WAMA local · Ollama — réévalué au lancement',
                         local)
        # Counter-test: a preview without an origin (older answer) keeps the former text.
        self.assertEqual('Prévu : x (1 Go) — réévalué au lancement',
                         v8.eval("window.WamaParams.autoPreviewText({name: 'x', vram_gb: 1})"))
        # 2026-10-29 (Fabien): a quantised version inherits its origin's score — its PRECISION
        # follows the name, so that the user knows at least that.
        self.assertEqual('Prévu : chandra · Q6_K (4.8 Go) · WAMA local · Ollama — réévalué au '
                         'lancement',
                         v8.eval("window.WamaParams.autoPreviewText({name: 'chandra', "
                                 "quantization: 'Q6_K', vram_gb: 4.8, origin: 'WAMA local · Ollama'})"))

    def test_the_preview_carries_the_precision_of_the_weights(self):
        """`AIModel.quantization` — what the Ollama sync reads (`/api/show`) — reaches the preview ;
        a model whose precision nothing says has none."""
        from unittest import mock
        quantised = _tts('ollama:hf.co/org/m-GGUF:Q6_K', 'm', 1.0)
        quantised.extra_info = {'quantization': 'Q6_K'}
        quantised.save(update_fields=['extra_info'])
        with mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                        return_value=quantised.model_key):
            self.assertEqual('Q6_K', predict_model_choice({'task': 'text-to-speech'})['quantization'])
        plain = _tts('synthesizer:plain', 'plain', 0.5)
        with mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                        return_value=plain.model_key):
            self.assertEqual('', predict_model_choice({'task': 'text-to-speech'})['quantization'])

    def test_an_item_preview_names_each_part_and_outlives_the_silent_domain(self):
        """2026-12-06 : the forecast of an ITEM (the anonymizer's classes, `tasks.classes_forecast`)
        is rendered by the common note — one model list per part, shown on « auto » only — and the
        domain's answer, silent for such a list and arriving later, does not wipe it; `null`
        withdraws it (a gesture changed what it depends on)."""
        from pathlib import Path
        from django.conf import settings
        from py_mini_racer import MiniRacer
        v8 = MiniRacer()
        v8.eval("var window = {}; var document = {readyState: 'complete', "
                "addEventListener: function () {}, querySelectorAll: function () { return []; },"
                " createElement: function () { return {hidden: false, textContent: ''}; }};")
        v8.eval((Path(settings.BASE_DIR) / 'staticfiles/common/js/wama-params.js')
                .read_text(encoding='utf-8'))
        self.assertEqual('Prévu : Visage → EgoBlur, YOLO · Plaque → aucun modèle installé'
                         ' — réévalué au lancement',
                         v8.eval("window.WamaParams.autoPreviewText({parts: ["
                                 "{concept: 'Visage', by: ['EgoBlur', 'YOLO']},"
                                 " {concept: 'Plaque', by: []}]})"))
        v8.eval("var note = null; var sel = {value: 'auto', addEventListener: function () {},"
                " parentNode: {querySelector: function () { return note; }},"
                " insertAdjacentElement: function (w, el) { note = el; }};"
                "window.WamaParams.showItemAutoPreview(sel, {parts: [{concept: 'Visage', by: ['A']}]});")
        self.assertEqual('Prévu : Visage → A — réévalué au lancement', v8.eval('note.textContent'))
        self.assertFalse(v8.eval('note.hidden'))
        # The domain's answer arrives, silent for a multi-task list: the item's forecast stays.
        v8.eval("window.WamaParams.bindAutoPreview(sel, undefined)")
        self.assertFalse(v8.eval('note.hidden'))
        self.assertEqual('Prévu : Visage → A — réévalué au lancement', v8.eval('note.textContent'))
        # A NAMED answer of the domain, arriving late, does not overwrite it either.
        v8.eval("window.WamaParams.bindAutoPreview(sel, {name: 'Domaine'})")
        self.assertEqual('Prévu : Visage → A — réévalué au lancement', v8.eval('note.textContent'))
        # Withdrawn, the note hides — and the domain's silence no longer brings it back.
        v8.eval("window.WamaParams.showItemAutoPreview(sel, null)")
        self.assertTrue(v8.eval('note.hidden'))
        v8.eval("window.WamaParams.bindAutoPreview(sel, undefined)")
        self.assertTrue(v8.eval('note.hidden'))
        # Off « auto », the item's forecast hides like the domain's.
        v8.eval("sel.value = 'yolo:x';"
                "window.WamaParams.showItemAutoPreview(sel, {parts: [{concept: 'Visage', by: ['A']}]})")
        self.assertTrue(v8.eval('note.hidden'))


class PreviewSaysWhatItCouldNotCompareTest(TestCase):
    """Q10 marche 2 (2026-11-12, `WAMA_QUALITE §0`) : la prévision dit SUR QUOI le choix repose et
    les modèles SANS note qu'elle n'a pas pu départager — rempli par le tirage lui-même
    (`select_model(report=…)`), jamais recalculé à côté ; rien de plus quand il n'y a rien à dire."""

    def setUp(self):
        # The draw reads the free memory of the REAL card : full, the lot lost its models (2026-12-29).
        free = mock.patch('wama.model_manager.services.model_selector.get_free_vram_gb', return_value=24.0)
        free.start()
        self.addCleanup(free.stop)

    def _rated(self, key, name, vram, quality):
        row = _tts(key, name, vram)
        row.quality_index = quality
        row.save(update_fields=['quality_index'])
        return row

    def test_an_unranked_model_is_named_with_the_basis(self):
        self._rated('synthesizer:a', 'A', 2.0, 60.0)
        self._rated('synthesizer:b', 'B', 3.0, 50.0)
        _tts('synthesizer:u', 'U', 1.0)          # sans note, VRAM seulement déclarée
        p = predict_model_choice({'task': 'text-to-speech', 'quality_intent': 100})
        self.assertEqual(('synthesizer:a', 'a priori déclaré', ['U']),
                         (p['id'], p['basis'], p['unranked']))

    def test_a_fully_rated_lot_says_nothing_more(self):
        self._rated('synthesizer:a', 'A', 2.0, 60.0)
        self._rated('synthesizer:b', 'B', 3.0, 50.0)
        p = predict_model_choice({'task': 'text-to-speech', 'quality_intent': 100})
        self.assertEqual(('', []), (p['basis'], p['unranked']))

    def test_a_lone_model_compared_nothing(self):
        """AudioGen, seul des ambiances : un lot d'un modèle n'a rien comparé, rien à dire."""
        _tts('synthesizer:u', 'U', 1.0)
        p = predict_model_choice({'task': 'text-to-speech', 'quality_intent': 100})
        self.assertEqual(('synthesizer:u', '', []), (p['id'], p['basis'], p['unranked']))

    def test_the_note_under_the_select_says_it(self):
        """Sur le fichier SERVI, en V8 : la phrase de la page, trois noms au plus."""
        from pathlib import Path
        from django.conf import settings
        from py_mini_racer import MiniRacer
        v8 = MiniRacer()
        v8.eval("var window = {}; var document = {readyState: 'complete', "
                "addEventListener: function () {}, querySelectorAll: function () { return []; }};")
        v8.eval((Path(settings.BASE_DIR) / 'staticfiles/common/js/wama-params.js')
                .read_text(encoding='utf-8'))
        self.assertEqual(
            'Prévu : A (2 Go) — selon : a priori déclaré ; sans note, non comparés : U, V, W (+1)'
            ' — réévalué au lancement',
            v8.eval("window.WamaParams.autoPreviewText({name: 'A', vram_gb: 2, "
                    "basis: 'a priori déclaré', unranked: ['U', 'V', 'W', 'X']})"))
        # Contre-épreuve : sans rien à dire, la phrase d'avant.
        self.assertEqual('Prévu : A (2 Go) — réévalué au lancement',
                         v8.eval("window.WamaParams.autoPreviewText({name: 'A', vram_gb: 2, "
                                 "basis: '', unranked: []})"))
        # 2026-12-01 : le modèle de même qualité mesurée, plus coûteux, écarté pour celui-ci.
        self.assertEqual('Prévu : A (2 Go) — selon : mesure WAMA ; même qualité, plus coûteux : B'
                         ' — réévalué au lancement',
                         v8.eval("window.WamaParams.autoPreviewText({name: 'A', vram_gb: 2, "
                                 "basis: 'mesure WAMA', unranked: [], same_quality: ['B']})"))
        # 2026-12-07 : le plus rapide, écarté par le seuil de qualité.
        self.assertEqual('Prévu : A (2 Go) — selon : mesure WAMA ; trop peu fiables, écartés malgré'
                         ' leur vitesse : C — réévalué au lancement',
                         v8.eval("window.WamaParams.autoPreviewText({name: 'A', vram_gb: 2, "
                                 "basis: 'mesure WAMA', unranked: [], below_floor: ['C']})"))
        # 2026-12-19 : le lot n'est pas chronométré, le coût a été lu à la mémoire.
        self.assertEqual('Prévu : A (2 Go) ; coût lu à la mémoire, sans vitesse apprise : B'
                         ' — réévalué au lancement',
                         v8.eval("window.WamaParams.autoPreviewText({name: 'A', vram_gb: 2, "
                                 "basis: '', unranked: [], unclocked: ['B']})"))

    def test_an_unclocked_lot_names_its_models_without_a_learned_speed(self):
        """2026-12-19 (`WAMA_QUALITE §10.13` M4) : le curseur retombait sur la VRAM sans le dire. Un
        lot dont tous les modèles ont leur vitesse apprise ne nomme personne (contre-épreuve)."""
        from wama.model_manager.services.eta_estimator import record_run
        _tts('synthesizer:a', 'A', 2.0)
        _tts('synthesizer:b', 'B', 3.0)
        record_run('synthesizer:a', size=10, unit='char', process_seconds=1)
        p = predict_model_choice({'task': 'text-to-speech', 'quality_intent': 0})
        self.assertEqual(['B'], p['unclocked'])
        record_run('synthesizer:b', size=10, unit='char', process_seconds=2)
        p = predict_model_choice({'task': 'text-to-speech', 'quality_intent': 0})
        self.assertEqual([], p['unclocked'])
        # A REMOTE model without a speed learned at its source blocks the comparison too : it is
        # named, never left silent (revérification of 2026-12-19).
        from wama.model_manager.models import EXECUTION_CLOUD
        from wama.model_manager.services.model_selector import _unclocked
        remote = _tts('synthesizer:remote', 'R', 0)
        AIModel.objects.filter(pk=remote.pk).update(execution=EXECUTION_CLOUD)
        pool = list(AIModel.objects.filter(model_key__startswith='synthesizer:'))
        self.assertEqual(['synthesizer:remote'], _unclocked(pool))

    def test_a_faster_model_below_the_quality_floor_is_named(self):
        """2026-12-07 : the forecast says why the fastest model is not drawn, even at « Rapide »."""
        from wama.common.models import ResultEvaluation
        from wama.model_manager.services.internal_quality import PER_ITEM_KEY
        for key, name, vram, errors in (('synthesizer:a', 'A', 3.0, [2, 3, 2, 1, 2] * 4),
                                        ('synthesizer:c', 'C', 1.0, [9, 8, 10, 9, 7] * 4)):
            _tts(key, name, vram)
            ResultEvaluation.objects.create(
                app='model_manager', object_type='Bench', object_id=int(vram), model_key=key,
                metric='wer', value=sum(errors) / 2000, direction='lower', protocol='p',
                reference_sha256='ref', detail={
                    'errors': sum(errors), 'reference_length': 2000,
                    PER_ITEM_KEY: {f'i{k}': [e, 100] for k, e in enumerate(errors)}})
        p = predict_model_choice({'task': 'text-to-speech', 'quality_intent': 0})
        self.assertEqual(('synthesizer:a', ['C']), (p['id'], p['below_floor']))

    def test_a_model_of_the_same_measured_quality_that_costs_more_is_named(self):
        from wama.common.models import ResultEvaluation
        from wama.model_manager.services.internal_quality import PER_ITEM_KEY
        for key, name, vram, errors in (('synthesizer:a', 'A', 2.0, [4, 5, 3, 6, 4] * 4),
                                        ('synthesizer:b', 'B', 3.0, [5, 4, 4, 5, 3] * 4)):
            _tts(key, name, vram)
            ResultEvaluation.objects.create(
                app='model_manager', object_type='Bench', object_id=int(vram), model_key=key,
                metric='wer', value=sum(errors) / 2000, direction='lower', protocol='p',
                reference_sha256='ref', detail={
                    'errors': sum(errors), 'reference_length': 2000,
                    PER_ITEM_KEY: {f'i{k}': [e, 100] for k, e in enumerate(errors)}})
        p = predict_model_choice({'task': 'text-to-speech', 'quality_intent': 100})
        self.assertEqual(('synthesizer:a', 'mesure WAMA', ['B']),
                         (p['id'], p['basis'], p['same_quality']))


class EndpointOptionsAutoTest(TestCase):

    URL = '/model-manager/api/models/options/'

    def setUp(self):
        _tts('synthesizer:tts-seul', 'TTS seul', 0.5)
        user = get_user_model().objects.create_user(
            username='auto_model_test', password='x')
        self.client = Client()
        self.client.force_login(user)

    def test_auto_est_servi_en_premiere_option_avec_la_prevision(self):
        r = self.client.get(self.URL, {'task': 'text-to-speech', 'auto': '1'})
        self.assertEqual(r.status_code, 200)
        d = r.json()
        premiere = d['groups'][0]['options'][0]
        self.assertEqual(premiere, ['auto', AUTO_LABEL])
        self.assertEqual(d.get('auto_preview', {}).get('name'), 'TTS seul')

    def test_sans_le_drapeau_la_reponse_est_inchangee(self):
        r = self.client.get(self.URL, {'task': 'text-to-speech'})
        d = r.json()
        valeurs = [o[0] for g in d['groups'] for o in g['options']]
        self.assertNotIn('auto', valeurs)
        self.assertNotIn('auto_preview', d)


class DeclaredCloudModelsInTheAutoDrawTest(TestCase):
    """2026-09-30 (Fabien's decision): « auto » may draw a REMOTE model for any app whose schema
    declares `options_cloud` — within what the PROFILE opens to the automatic draw
    (`allowed_cloud_keys(automatic=True)`). Until then only the assistant passed `cloud_keys`."""

    CLOUD_FIELD = {'name': 'model', 'options_source': 'catalog',
                   'options_query': {'task': 'text-to-speech'}, 'options_cloud': True}

    def setUp(self):
        self.user = get_user_model().objects.create_user('auto_cloud', password='x')

    def _draw(self, field, **kwargs):
        from unittest import mock
        with mock.patch('wama.common.utils.auto_model.catalog_field', return_value=field), \
                mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                           return_value={'albert:tts'}) as allowed, \
                mock.patch('wama.model_manager.services.select_model_id',
                           return_value='x') as select:
            resolve_model_choice('auto', app_id='any', user=self.user, **kwargs)
        return select.call_args.kwargs.get('cloud_keys'), allowed

    def test_a_declared_select_hands_the_profiles_automatic_keys_to_the_draw(self):
        keys, allowed = self._draw(self.CLOUD_FIELD)
        self.assertEqual(['albert:tts'], list(keys))
        self.assertTrue(allowed.call_args.kwargs.get('automatic'),
                        "the automatic draw, never the manual choice's keys")

    def test_without_the_declaration_the_draw_stays_local(self):
        keys, allowed = self._draw(dict(self.CLOUD_FIELD, options_cloud=False))
        self.assertIsNone(keys)
        allowed.assert_not_called()

    def test_a_select_run_under_another_contract_opens_only_the_sources_it_can_serve(self):
        """2026-12-05: the Reader's second reader offers language models that see and makes them READ
        under the OCR contract. `options_cloud='ocr'` keeps the remote models whose source has an OCR
        backend — the Claude Code subscription has none (its CLI takes no image by this call)."""
        from unittest import mock
        field = dict(self.CLOUD_FIELD, options_cloud='ocr')
        with mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                        return_value={'albert:gemma-4-31b-it', 'claude_code:sonnet'}):
            self.assertEqual(['albert:gemma-4-31b-it'],
                             cloud_keys_for(field['options_cloud'], self.user, automatic=True))
            self.assertEqual({'albert:gemma-4-31b-it', 'claude_code:sonnet'},
                             set(cloud_keys_for(ASSISTANT_OPENING, self.user, automatic=True)),
                             'the assistant keeps every key the profile opens')
            # The SYSTEM (`user=None`, 2026-12-24) : a select opens what its shared instance keys
            # open, as outside a select — fresh reviewer : it returned None, a card without an owner
            # stayed local while `drawn_llm(None)` drew ILaaS.
            self.assertEqual(['albert:gemma-4-31b-it'],
                             cloud_keys_for(field['options_cloud'], None, automatic=True))

    def test_a_task_without_a_backend_contract_opens_what_the_common_call_serves(self):
        """2026-12-24 : the Describer's vision select says `options_cloud='captioning'` — a task no
        backend contract covers, its client being the common call (`vision_probe.describe_image`).
        Every declared provider serves it, the subscription excepted (its CLI takes no picture)."""
        from unittest import mock
        with mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                        return_value={'ilaas:gemma-4-31b', 'claude_code:sonnet'}):
            for automatic in (True, False):
                self.assertEqual(['ilaas:gemma-4-31b'],
                                 cloud_keys_for('captioning', self.user, automatic=automatic))

    def test_no_select_of_an_app_offers_a_model_the_apps_cannot_call(self):
        """2026-12-25 : seven selects (`options_cloud=True`) offered the Claude Code subscription, which
        `chat_with_catalog_model` refuses once the task is launched. On EVERY declared select of the
        catalogue ; the assistant, which has its loop for it, keeps it."""
        from unittest import mock
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.auto_model import catalog_fields
        from wama.common.utils.llm_utils import chat_with_catalog_model
        answer, error = chat_with_catalog_model('claude_code:sonnet', [{'role': 'user', 'content': 'x'}])
        self.assertIsNone(answer)
        self.assertIn('Claude Code', error)
        seen = {}
        with mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                        return_value={'ilaas:gemma-4-31b', 'claude_code:sonnet'}):
            for app in [*APP_CATALOG, 'assistant']:
                for field in catalog_fields(app):
                    if field.get('options_cloud'):
                        keys = cloud_keys_for(field['options_cloud'], self.user, automatic=False) or []
                        seen[f"{app}.{field['name']}"] = 'claude_code:sonnet' in keys
        self.assertEqual({'assistant'}, {name.split('.')[0] for name, offered in seen.items() if offered})
        self.assertGreater(len(seen), 5)

    def test_a_model_that_receives_a_whole_file_is_never_drawn_where_the_profile_masks(self):
        """2026-12-29 (Fabien) : a voice or a picture cannot be pseudonymised, so a hosting the account asks
        to mask receives none. On EVERY select of the catalogue : « auto » leaves it out — the launch, the
        forecast and the relief of a saturated WAMA read these same keys —, a select that sends TEXT keeps it
        (the gate rewrites the text), and the manual choice still shows it (greyed, next test)."""
        from unittest import mock
        from wama.common.app_registry import APP_CATALOG
        from wama.common.privacy.gate import whole_file_of
        from wama.common.utils.auto_model import catalog_fields, declared_cloud_keys
        natures = {}
        with mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                        return_value={'albert:m'}), \
                mock.patch('wama.model_manager.services.cloud_models.saturation_cloud_keys',
                           return_value={'albert:m'}):
            for app in APP_CATALOG:
                for field in catalog_fields(app):
                    opening = field.get('options_cloud')
                    if not opening or not cloud_keys_for(opening, self.user, automatic=False):
                        continue
                    sent = whole_file_of(opening if isinstance(opening, str)
                                         else (field.get('options_query') or {}).get('task'))
                    natures.setdefault(sent, []).append(f"{app}.{field['name']}")
                    for gesture in ('none', 'pseudonymize', 'occult'):
                        with mock.patch('wama.common.privacy.gate.gesture_for', return_value=gesture):
                            for saturated in (False, True):
                                drawn = declared_cloud_keys(app, self.user, field['name'], saturated)
                                self.assertEqual(None if sent and gesture != 'none' else ['albert:m'], drawn,
                                                 (app, field['name'], sent, gesture, saturated))
                            self.assertEqual(['albert:m'], cloud_keys_for(opening, self.user, automatic=False))
        self.assertIn('transcriber.backend', natures['audio'])
        self.assertLessEqual({'reader.backend', 'reader.second_model', 'describer.vision_model'},
                             set(natures['image']))
        self.assertIn('transcriber.llm_model', natures[''], 'a language model receives text')

    def test_the_menu_greys_what_the_profile_would_refuse_and_says_what_to_set(self):
        """2026-12-29 : the menu offered it, and the refusal came once the task was launched. On EVERY select
        that opens the remote models : greyed exactly where « auto » leaves it out, the reason in its title."""
        from unittest import mock
        from wama.common.app_registry import APP_CATALOG
        from wama.common.privacy.gate import whole_file_of
        from wama.common.utils.auto_model import catalog_fields, executed_task
        self.client.force_login(self.user)
        served = ([('albert:m', 'M'), ('local', 'L')],
                  [{'id': 'albert:m', 'execution': 'cloud'}, {'id': 'local'}])
        seen = set()
        with mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys', return_value={'albert:m'}), \
                mock.patch('wama.model_manager.services.get_registry_models', return_value=served):
            for app in APP_CATALOG:
                for field in catalog_fields(app):
                    opening, task = field.get('options_cloud'), (field.get('options_query') or {}).get('task')
                    if not (opening and task) or not cloud_keys_for(opening, self.user, automatic=False):
                        continue
                    sent = whole_file_of(executed_task(opening, task))
                    seen.add(sent)
                    for gesture in ('none', 'pseudonymize', 'occult'):
                        with self.subTest(app=app, field=field['name'], gesture=gesture), \
                                mock.patch('wama.common.privacy.gate.gesture_for', return_value=gesture):
                            answer = self.client.get('/model-manager/api/models/options/', {
                                'task': task, 'cloud': '1' if opening is True else opening}).json()
                            greyed = {o['value']: o['title'] for g in answer['groups'] for o in g['options']
                                      if isinstance(o, dict) and o.get('disabled')}
                            self.assertEqual(['albert:m'] if sent and gesture != 'none' else [], list(greyed))
                            self.assertTrue(all('Envoyer tel quel' in said for said in greyed.values()))
        self.assertLessEqual({'audio', 'image', ''}, seen)

    def test_a_caller_passing_its_own_keys_keeps_control(self):
        keys, allowed = self._draw(self.CLOUD_FIELD, cloud_keys={'anthropic:x'})
        self.assertEqual({'anthropic:x'}, keys)
        allowed.assert_not_called()

    def test_the_preview_tells_the_automatic_draw_not_the_manual_list(self):
        """A « cloud when saturated » profile LISTS remote models but never DRAWS one: the
        preview used to receive the list's keys and announce a model auto would not pick."""
        from unittest import mock
        _tts('synthesizer:tts-seul', 'TTS seul', 0.5)
        client = Client()
        client.force_login(self.user)

        def allowed(user, automatic=True):
            return set() if automatic else {'albert:tts'}
        with mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                        side_effect=allowed), \
                mock.patch('wama.common.utils.auto_model.predict_model_choice',
                           return_value=None) as preview:
            client.get('/model-manager/api/models/options/',
                       {'task': 'text-to-speech', 'auto': '1', 'cloud': '1'})
        self.assertNotIn('cloud_keys', preview.call_args.args[0])


class CloudWhenSaturatedTest(TestCase):
    """« Cloud si WAMA est saturé » (Fabien, 2026-10-14, `ROADMAP §8d` step 4 — wired 2026-12-14):
    the LOCAL model first, a remote one when the local is saturated — it does not fit in VRAM right
    now AND the GPU queue will not empty within the wait (default 0). Until then this level drew
    nothing remote at all."""

    CLOUD_FIELD = DeclaredCloudModelsInTheAutoDrawTest.CLOUD_FIELD

    def setUp(self):
        self.user = get_user_model().objects.create_user('auto_saturated', password='x')
        self.user.profile.cloud_policy = 'cloud_when_saturated'
        self.user.profile.save()

    def _draw(self, saturated, policy='cloud_when_saturated', **named):
        from unittest import mock
        self.user.profile.cloud_policy = policy
        self.user.profile.save()

        def allowed(user, automatic=True, available_only=True, when_saturated=False):
            return {'albert:tts'} if when_saturated or policy == 'cloud_allowed' else set()

        def select(source, **domain):
            return 'albert:tts' if domain.get('cloud_keys') else 'synthesizer:local'
        # Le select NOMMÉ par `field` se lit parmi les selects de catalogue de l'app (`catalog_fields`).
        named_select = dict(self.CLOUD_FIELD, name=named.get('field') or 'model')
        with mock.patch('wama.common.utils.auto_model.catalog_field', return_value=self.CLOUD_FIELD), \
                mock.patch('wama.common.utils.auto_model.catalog_fields', return_value=[named_select]), \
                mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                           side_effect=allowed), \
                mock.patch('wama.model_manager.services.cloud_models.local_is_saturated',
                           return_value=saturated) as probe, \
                mock.patch('wama.model_manager.services.select_model_id',
                           side_effect=select) as drawn:
            key = resolve_model_choice('auto', app_id='any', user=self.user, **named)
        return key, probe, drawn

    def test_a_saturated_local_model_gives_way_to_a_remote_one(self):
        # Le domaine du select, ou un domaine EXPLICITE avec le select NOMMÉ (`field`) — le second
        # lecteur du Reader depuis le 2026-12-15 : le select nommé apporte ses distants.
        for named in ({}, {'spec': {'task': 'ocr'}, 'field': 'second_model'}):
            with self.subTest(named=named):
                key, probe, drawn = self._draw(saturated=True, **named)
                self.assertEqual('albert:tts', key)
                probe.assert_called_once_with('synthesizer:local', 0.0, own=None)
                self.assertEqual(['albert:tts'], drawn.call_args.kwargs['candidates'],
                                 'the second draw is among the remote models this level opens, only')

    def test_counter_proof_an_explicit_domain_without_a_named_select_opens_nothing_remote(self):
        key, probe, _ = self._draw(saturated=True, spec={'task': 'ocr'})
        self.assertEqual('synthesizer:local', key)
        probe.assert_not_called()

    def test_counter_proof_a_local_model_that_fits_stays(self):
        key, probe, drawn = self._draw(saturated=False)
        self.assertEqual('synthesizer:local', key)
        self.assertEqual(1, drawn.call_count, 'no second draw')

    def test_the_other_levels_are_untouched(self):
        for policy in ('local_only', 'cloud_allowed'):
            with self.subTest(policy=policy):
                key, probe, _ = self._draw(saturated=True, policy=policy)
                self.assertEqual('albert:tts' if policy == 'cloud_allowed' else 'synthesizer:local',
                                 key)
                probe.assert_not_called()

    def test_saturated_means_no_room_now_and_no_free_card_within_the_wait(self):
        from datetime import timedelta
        from unittest import mock

        from django.utils import timezone

        from wama.common.services.global_queue import QueueEntry
        from wama.model_manager.services import cloud_models
        now = timezone.now()
        own = mock.Mock(pk=7, _meta=mock.Mock(label_lower='app.card'))

        def held(item_id, end):
            # A task in the GPU queue, until `end`.
            return [QueueEntry(position=0, state='running', task_id='t', task_name='n',
                               expected_start=now, expected_end=end, duration_source='declared',
                               item_id=item_id, model_label='app.card')] if end != now else []
        # Its OWN task, held by the GPU worker while it draws (revérification 2026-12-15), is not a
        # queue it waits behind — another card's task still is.
        later = now + timedelta(minutes=5)
        with mock.patch('wama.common.utils.task_skeleton.model_vram_need', return_value=10.0), \
                mock.patch('wama.common.services.resource_governor.effective_free_gb',
                           return_value=4.0), \
                mock.patch('django.utils.timezone.now', return_value=now):
            for queue, expected in ((held(7, later), False),
                                    (held(7, later) + held(8, later), True)):
                with self.subTest(queue=[e.item_id for e in queue]), \
                        mock.patch('wama.common.services.global_queue.snapshot',
                                   return_value=queue):
                    self.assertIs(expected,
                                  cloud_models.local_is_saturated('x:local', 0, own=own))
        for need, free, empty_at, remote, wait_s, expected in (
                (10.0, 4.0, now + timedelta(minutes=5), False, 0, True),
                (10.0, 4.0, now, False, 0, False),         # nothing queued: the governor frees room
                (3.0, 4.0, now + timedelta(minutes=5), False, 0, False),    # it fits now
                (10.0, 4.0, now + timedelta(minutes=5), True, 0, False),    # a remote model holds no card
                (None, 4.0, now + timedelta(minutes=5), False, 0, False),   # unknown need: local first
                (10.0, 4.0, now + timedelta(minutes=5), False, 600, False)):  # the card frees in time
            with self.subTest(need=need, free=free, empty_at=empty_at, remote=remote, wait_s=wait_s):
                with mock.patch('wama.common.utils.task_skeleton.model_vram_need',
                                return_value=need), \
                        mock.patch('wama.common.services.resource_governor.effective_free_gb',
                                   return_value=free), \
                        mock.patch('wama.common.services.global_queue.snapshot',
                                   return_value=held(8, empty_at)), \
                        mock.patch('django.utils.timezone.now', return_value=now), \
                        mock.patch.object(cloud_models, 'is_cloud_key', return_value=remote):
                    self.assertIs(expected, cloud_models.local_is_saturated('x:local', wait_s))

    def test_a_switch_drawn_at_launch_is_said_on_the_cards_console(self):
        """The launch draws without a task context (`launch_key`, the batch planner) : the switch
        reaches the console of the card's account all the same — not the log alone."""
        from unittest import mock

        from wama.common.utils.auto_model import relieved_by_cloud
        item = mock.Mock(user_id=self.user.pk)
        with mock.patch('wama.model_manager.services.cloud_models.local_is_saturated',
                        return_value=True) as probe, \
                mock.patch('wama.model_manager.services.select_model_id',
                           return_value='albert:tts'), \
                mock.patch('wama.common.utils.console_utils.push_console_line') as said:
            key = relieved_by_cloud('synthesizer:local', {'albert:tts'}, {'user': self.user},
                                    item=item, app_id='synthesizer')
        self.assertEqual('albert:tts', key)
        self.assertIs(item, probe.call_args.kwargs['own'])
        self.assertEqual(self.user.pk, said.call_args.args[0])
        self.assertIn('albert:tts', said.call_args.args[1])

    def test_the_wait_is_the_one_the_account_sets(self):
        from wama.model_manager.services.cloud_models import saturation_wait_s
        self.user.profile.cloud_saturation_wait_min = 15
        self.assertEqual(900.0, saturation_wait_s(self.user))
        self.assertEqual(0.0, saturation_wait_s(None))
        _key, probe, _drawn = self._draw(saturated=True)
        probe.assert_called_once_with('synthesizer:local', 900.0, own=None)

    def test_only_this_level_opens_the_saturation_pool(self):
        from unittest import mock

        from wama.model_manager.services import cloud_models
        for policy, expected in (('cloud_when_saturated', {'albert:tts'}),
                                 ('cloud_allowed', set()), ('local_only', set())):
            with self.subTest(policy=policy):
                self.user.profile.cloud_policy = policy
                with mock.patch.object(cloud_models, 'allowed_cloud_keys',
                                       return_value={'albert:tts'}):
                    self.assertEqual(expected, set(cloud_models.saturation_cloud_keys(self.user)))


def _compared_values(condition):
    """Les valeurs qu'une condition `show_if` COMPARE (`equals`, `in`), à travers `any`/`all`/`not`
    — un champ seul (interrupteur) n'en compare aucune."""
    if not isinstance(condition, dict):
        return []
    for combined in ('any', 'all'):
        if condition.get(combined):
            return [value for one in condition[combined] for value in _compared_values(one)]
    if 'not' in condition:
        return _compared_values(condition['not'])
    if 'equals' in condition:
        return [condition['equals']]
    return list(condition.get('in') or [])


class CurseurDeQualiteTest(TestCase):
    """Le curseur 0-100 traverse toute la chaîne : brique, endpoint, schémas, UI."""

    URL = '/model-manager/api/models/options/'

    def setUp(self):
        self.leger = _tts('synthesizer:tts-leger', 'TTS léger', 0.5)
        self.lourd = _tts('synthesizer:tts-lourd', 'TTS lourd', 4.0)

    def test_le_curseur_traverse_la_brique_jusqu_au_selecteur(self):
        """0 rend le léger, 100 le meilleur — quel que soit l'état VRAM réel de la
        machine (à 100 le budget cesse de borner, à 0 le léger tient toujours)."""
        self.assertEqual(
            resolve_model_choice('auto', app_id='synthesizer', quality_intent=0,
                                 fallback='repli'),
            'synthesizer:tts-leger')
        self.assertEqual(
            resolve_model_choice('auto', app_id='synthesizer', quality_intent=100,
                                 fallback='repli'),
            'synthesizer:tts-lourd')

    def test_l_endpoint_previsionne_selon_le_curseur(self):
        user = get_user_model().objects.create_user(username='intent_test', password='x')
        client = Client()
        client.force_login(user)
        rapide = client.get(self.URL, {'task': 'text-to-speech', 'auto': '1',
                                       'quality_intent': '0'}).json()
        qualite = client.get(self.URL, {'task': 'text-to-speech', 'auto': '1',
                                        'quality_intent': '100'}).json()
        self.assertEqual(rapide.get('auto_preview', {}).get('name'), 'TTS léger')
        self.assertEqual(qualite.get('auto_preview', {}).get('name'), 'TTS lourd')

    def test_toute_app_qui_porte_le_curseur_le_declare_conditionne_a_auto(self):
        """Parcours du CATALOGUE, jamais une liste d'adopteurs (Fabien, 2026-09-19 : « toutes
        les apps auront le curseur ») : chaque app dont le schéma porte `quality_intent` le
        déclare en type `intent`, défaut 50, visible seulement quand SON sélecteur de modèle
        est sur « auto » — le nom du sélecteur est celui de l'app (`tts_model`…), et il doit
        exister dans le même schéma. Ce test nommait ses deux adopteurs ; une app ralliée
        demain est gardée sans qu'on l'ajoute ici."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.param_schema import condition_fields, schema_for_app
        adopteurs = []
        for app in sorted(APP_CATALOG):
            schema = schema_for_app(app) or []
            champ = next((f for f in schema if f.get('name') == 'quality_intent'), None)
            if champ is None:
                continue
            adopteurs.append(app)
            self.assertEqual(champ.get('type'), 'intent', app)
            self.assertEqual(champ.get('default'), 50, app)
            condition = champ.get('show_if') or {}
            # Une app qui TIRE un modèle conditionne le curseur à « auto » — nu (imager,
            # synthesizer…) ou un « auto » par tâche (`auto:<tâche>`) : une valeur `equals`, ou une
            # liste `in`. Un curseur qui décline AUSSI en réglages (converter : l'encodage,
            # conditionné par la NATURE) n'est pas réduit à « auto » — seule la condition doit
            # viser un champ du schéma. Une condition COMPOSÉE (`any`/`all`, 2026-11-08 : le reader
            # lit un texte OU une partition, chacun par son sélecteur) : chaque valeur comparée doit
            # être un « auto ».
            # Le tirage se lit à sa DÉCLARATION, `options_auto` sur le sélecteur (2026-11-25) : un
            # choix dont la valeur commence par « auto » n'est pas un modèle — mesuré ce jour sur les
            # 20 schémas à curseur, cette lecture ne trouvait QUE des choix sans modèle (`vocals`,
            # `output_language`, `mode`, `language_mode`, `vad_mode`, `source_language`, le débit
            # « Auto » du converter devenu `auto`), et tout sélecteur de modèle déclare `options_auto`.
            # Un curseur qui ÉCRIT aussi des réglages (`effect_source` — converter : l'encodage)
            # se montre par ce qu'il écrit, pas seulement sur « auto » (2026-12-14 : ses
            # post-traitements tirent leur modèle) ; le test suivant garde qu'il ne tait aucun tirage.
            values = _compared_values(condition)
            serves_auto = (any(f.get('options_auto') for f in schema)
                           and not champ.get('effect_source'))
            if serves_auto:
                self.assertTrue(values and all(str(v).startswith('auto') for v in values),
                                f"{app} : le curseur doit n'apparaître que sur « auto » ({condition})")
            fields = condition_fields(condition)
            self.assertTrue(fields and set(fields) <= {f.get('name') for f in schema},
                            f"{app} : la condition d'affichage vise un champ absent du schéma")
        self.assertGreaterEqual(len(adopteurs), 2, 'parcours vacueux : au moins deux adopteurs')

    #: Schémas dont le curseur ne suit pas encore TOUS les selects qu'il arbitre — liste qui ne
    #: peut que baisser (motif `DECLARED_GAPS`, AGENTS.md). Relevé du 2026-12-13 ; le composer et
    #: l'anonymizer alignés le soir même. Restent les jumelles reader_01, transcriber_01 (le curseur
    #: n'y périme pas la lecture / la transcription), composer_01, anonymizer_01 : elles se
    #: régénèrent par la route (`app_sandbox substitute`), après les manifestes.
    SLIDER_GAPS = {'reader_01', 'transcriber_01', 'composer_01', 'anonymizer_01'}

    def test_the_slider_shows_and_stales_with_every_select_it_draws(self):
        """Le curseur pèse sur CHAQUE tirage « auto » de la card (`resolve_model_choice` le lit par
        `quality_intent_of`) : tout select de catalogue dont « auto » est le tirage commun
        (`options_auto=True` ; « silent » = une cascade propre) doit figurer dans la condition
        d'affichage du curseur, et ce qu'il périme doit l'être par le curseur. Vu le 2026-12-13 : le
        modèle de langage du transcriber, du reader et du describer, aligné sur le tirage commun la
        veille, était tiré selon un curseur caché et qui ne périmait ni résumé ni mise en forme."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.param_schema import (_pget, condition_fields,
                                                    declared_param_schemas)
        seen, still_gapped = 0, set()
        for app in sorted(APP_CATALOG):
            schemas = ((declared_param_schemas(app) or {}).get('schemas') or {}).values()
            for schema in schemas:
                intent = next((p for p in schema if _pget(p, 'type') == 'intent'), None)
                drawn = [p for p in schema if _pget(p, 'options_auto') is True]
                if intent is None or not drawn:
                    continue
                # Un curseur SANS condition d'affichage se voit toujours (l'anonymizer : il règle
                # aussi la taille et la segmentation de la détection) — il ne tait aucun tirage.
                condition = _pget(intent, 'show_if')
                shown = set(condition_fields(condition) or ()) if condition else None
                staled = set(_pget(intent, 'stales') or ())
                # Un curseur qui ÉCRIT des réglages (`effect_source`) se montre par sa propre
                # condition : un select qu'il arbitre ne se voit que sous une condition qui CONTIENT
                # la sienne (converter : le débruitage d'une IMAGE, le curseur sur toute image).
                writes = bool(_pget(intent, 'effect_source'))
                gaps = ([_pget(p, 'name') for p in drawn
                         if shown is not None and (
                             not shown <= set(condition_fields(_pget(p, 'show_if')) or ())
                             if writes else _pget(p, 'name') not in shown)]
                        + sorted({s for p in drawn for s in (_pget(p, 'stales') or ())} - staled))
                if app in self.SLIDER_GAPS:
                    if gaps:
                        still_gapped.add(app)
                    continue
                seen += 1
                self.assertEqual(gaps, [], f"{app} : curseur muet sur un tirage qu'il arbitre")
        self.assertGreaterEqual(seen, 5, 'parcours vacueux')
        installed = {a for a in self.SLIDER_GAPS if a in APP_CATALOG}
        self.assertEqual(installed - still_gapped, set(),
                         'écart soldé : le retirer de SLIDER_GAPS (la liste ne fait que baisser)')

    def test_l_anonymizer_est_rallie_au_curseur_commun_avec_son_pas_reel(self):
        """Même FORME utilisateur (type='intent') : le champ reste `precision_level` (frontière
        des données — tasks/model_selector le lisent) et le pas reste 5 (5 paliers moteur réels,
        leçon du 2026-08-19). La déclinaison, elle, est au commun depuis le 20/09
        (`tests_intent_vision` la garde cran par cran)."""
        from wama.common.utils.param_schema import schema_for_app
        champ = next((f for f in schema_for_app('anonymizer')
                      if f.get('name') == 'precision_level'), None)
        self.assertIsNotNone(champ, "anonymizer : precision_level absent du schéma")
        self.assertEqual(champ.get('type'), 'intent')
        self.assertEqual(champ.get('step'), 5)

    def test_la_lecture_d_un_post_est_bornee_et_ne_leve_jamais(self):
        from wama.common.utils.auto_model import read_quality_intent
        self.assertEqual(read_quality_intent('85'), 85)
        self.assertEqual(read_quality_intent(140), 100)
        self.assertEqual(read_quality_intent(-3), 0)
        self.assertEqual(read_quality_intent('n_importe_quoi'), 50)
        self.assertEqual(read_quality_intent(None), 50)

    def test_le_grisage_est_un_verdict_verifie_pas_une_liste(self):
        """Décision Fabien 02/09 (solde le pending « grisage » du 31/08) : pas de grisage à
        la main — un SYSTÈME qui vérifie. Un moteur déclaré qu'aucun inventaire ne sert est
        POSITIVEMENT inlançable ; tout le reste est permissif (pas de moteur = pas de
        verdict, backend_ref d'app = l'app assume)."""
        from types import SimpleNamespace
        from wama.common.backends.manager import backend_missing, engine_backends, known_engines
        from wama.synthesizer.backends import ENGINE_BACKENDS
        # ⚠ L'inventaire n'annonce que les moteurs EXÉCUTABLES (raffinement 03/09 :
        # backend enregistré ET runtime importable) — il est donc DÉPENDANT DU VENV par
        # conception, et un roster figé ici casserait dans le venv qui n'a pas tel
        # runtime (vécu : kokoro_onnx absent de venv_win). On teste le MÉCANISME :
        connus = known_engines()
        # (a) rien d'inventé : tout moteur annoncé est DÉCLARÉ quelque part.
        # ⚠ La SOURCE s'est élargie le 2026-09-04 : jusque-là seuls 2 inventaires étaient
        # enregistrés à la main (synthesizer, composer), alors que 18 moteurs sont déclarés
        # par les backends via `BaseModelBackend.ENGINE`. Conséquence MESURÉE de cette
        # étroitesse : un modèle exigeant `pyannote` était jugé « moteur sans backend
        # installé » — verdict FAUX, masqué seulement par `backend_ref`. L'inventaire est
        # désormais DÉRIVÉ des déclarations ; l'assertion suit la source, pas l'inverse.
        from wama.common.services.backend_inventory import inventory
        declares = {e.engine for a in inventory() if not a.generated_from
                    for e in a.entries if e.engine}
        # ⚠ 2026-09-06 — la source s'élargit une 2ᵉ fois, et pour une raison de NATURE, pas de
        # rattrapage : certains moteurs n'ont PAS de classe de backend et n'en auront jamais,
        # parce qu'ils ne sont pas du code Python qu'on charge. `audio-cpp` est un binaire C++ ;
        # `ollama` est un DÉMON. Leur déclaration passe donc par un inventaire enregistré à la
        # main (`register_engine_inventory`), seule voie possible pour eux. Les lister ici n'est
        # pas une dérogation : c'est dire que la 2ᵉ voie de déclaration existe et laquelle.
        # 2026-09-15 : les fournisseurs LLM DISTANTS (Albert…) sont de même nature — un service
        # qu'on appelle, déclaré par sa source `external_sources` (lue ici, jamais recopiée).
        from wama.common.external_sources import llm_engine_inventory
        HORS_PROCESSUS = {'audio-cpp', 'ollama'} | set(llm_engine_inventory())
        self.assertTrue(connus <= declares | set(ENGINE_BACKENDS) | HORS_PROCESSUS,
                        f"moteurs annoncés sans déclaration : "
                        f"{sorted(connus - declares - set(ENGINE_BACKENDS) - HORS_PROCESSUS)}")
        # (b) la POLITIQUE « exécutable », testée sur le mécanisme et non sur un roster.
        # ⚠ Cette assertion figeait `assertNotIn('qwen3-tts', connus)` au motif que « son
        # runtime pip n'est installé nulle part tant que Fabien n'a pas donné le GO ». Elle
        # contredisait la docstring écrite JUSTE AU-DESSUS (« un roster figé ici casserait
        # dans le venv qui n'a pas tel runtime — on teste le MÉCANISME ») : un état
        # d'INSTALLATION est par nature volatil. `qwen-tts 0.1.1` a été installé dans
        # venv_linux le 2026-09-03 à 14:25, et le test est devenu rouge sans qu'une ligne de
        # code applicative ne bouge — il mesurait le contenu d'un venv, pas une règle.
        # La règle, elle, est vraie dans TOUS les venvs et ne périme pas : un moteur annoncé
        # est un moteur dont il ne manque AUCUN paquet.
        self.assertIn('qwen3-tts', ENGINE_BACKENDS,
                      'le backend qwen3-tts reste ENREGISTRÉ (déclaration, pas installation)')
        for moteur, cls in engine_backends().items():
            manquants = getattr(cls, 'missing_packages', lambda: [])()
            if manquants:
                self.assertNotIn(
                    moteur, connus,
                    f"{moteur} a des paquets manquants ({manquants}) : l'inventaire ne doit "
                    f"pas l'annoncer — c'est toute la politique « exécutable »")
        fantome = SimpleNamespace(backend_ref='', composition={'runtime': {'engine': 'moteur-fantome'}})
        self.assertIn('moteur-fantome', backend_missing(fantome))
        self.assertIsNone(backend_missing(
            SimpleNamespace(backend_ref='', composition={'runtime': {'engine': 'kokoro'}})))
        # ⚠ ASSERTION INVERSÉE le 2026-09-29 (décision Fabien) : sans moteur ET sans app, il n'y
        # a aucune route d'exécution — la permissivité ne tenait qu'à un compte périmé (159/174
        # le 05/09, 2/144 le 29/09). Cf. `BackendRefNAbsoutPlusTest` pour la contrepartie.
        self.assertIn('aucune route', backend_missing(
            SimpleNamespace(backend_ref='', composition={}, source='huggingface')) or '')
        self.assertIsNone(backend_missing(SimpleNamespace(backend_ref='', composition={})),
                          "sans source de balayage générique, pas de verdict sans moteur")
        # ⚠ ASSERTION INVERSÉE le 2026-09-05, DÉLIBÉRÉMENT. Elle attendait `None` : un
        # `backend_ref` renseigné suffisait à absoudre un moteur introuvable. C'était le
        # court-circuit de `backend_missing`, et il contredisait le nom même de ce test —
        # `backend_ref` porte un nom d'APP, donc il atteste une APPARTENANCE, jamais une
        # EXÉCUTABILITÉ. Mesuré avant de retirer : sur 174 modèles du catalogue réel, UN SEUL
        # change de verdict (`ResembleAI/chatterbox`), et il devient juste — aucun backend
        # chatterbox n'existe dans `wama/synthesizer/backends/`.
        self.assertIn('moteur-fantome', backend_missing(
            SimpleNamespace(backend_ref='une.classe.Backend',
                            composition={'runtime': {'engine': 'moteur-fantome'}})),
            "un backend_ref ne doit plus absoudre un moteur que personne ne pilote")

    def test_le_tirage_auto_exclut_l_inlancable_et_le_backend_qui_apparait_reautorise(self):
        """Le vécu du jour : chatterbox (sans backend) prévu à curseur 50 — refus garanti
        au lancement. Le tirage EXCLUT le positivement inlançable, même meilleur au score ;
        et l'inventaire étant relu à chaque appel, un backend qui apparaît ré-autorise
        SANS AUCUN GESTE — c'est le contrat demandé par Fabien."""
        from wama.common.backends import manager as backends_manager
        from wama.model_manager.services import select_model
        _tts('synthesizer:tts-fantome', 'TTS fantôme', 8.0, engine='moteur-fantome')

        def _tirer():
            chosen = select_model(source='synthesizer', prefer_loaded=False,
                                  vram_budget_gb=10, quality_intent=100)
            return chosen.model_key if chosen else None

        self.assertEqual(_tirer(), 'synthesizer:tts-lourd',
                         "le fantôme (8 Go, meilleur au proxy) devait être exclu du tirage")
        inventaire = lambda: {'moteur-fantome'}  # noqa: E731 — le « backend » apparaît
        backends_manager.register_engine_inventory(inventaire)
        try:
            self.assertEqual(_tirer(), 'synthesizer:tts-fantome',
                             "le backend apparu devait ré-autoriser le moteur tout seul")
        finally:
            backends_manager._ENGINE_INVENTORIES.remove(inventaire)

    def test_l_endpoint_grise_avec_la_raison_sans_retirer_de_la_liste(self):
        """Lister n'est pas pouvoir choisir (INPUT_MODEL_MATCHING §2) : l'option reste
        AFFICHÉE — grisée, raison en title — jamais retirée."""
        _tts('synthesizer:tts-fantome', 'TTS fantôme', 8.0, engine='moteur-fantome')
        user = get_user_model().objects.create_user(username='grisage_test', password='x')
        client = Client()
        client.force_login(user)
        d = client.get(self.URL, {'task': 'text-to-speech', 'auto': '1'}).json()
        options = [o for g in d['groups'] for o in g['options']]
        fantome = next((o for o in options if not isinstance(o, list)
                        and o.get('value') == 'synthesizer:tts-fantome'), None)
        self.assertIsNotNone(fantome, "l'option inlançable doit RESTER dans la liste")
        self.assertTrue(fantome.get('disabled'))
        self.assertIn('moteur-fantome', fantome.get('title', ''))
        self.assertIn('backend absent', fantome.get('label', ''))
        valeurs = [o[0] if isinstance(o, list) else o.get('value') for o in options]
        self.assertIn('synthesizer:tts-leger', valeurs)

    def test_un_modele_DECLARE_la_librairie_que_son_moteur_exige(self):
        """Trou 1 de l'audit d'intégration (03/09) : `app→modèle` et `app→librairie`
        étaient déclarés, `modèle→librairie` vivait UNIQUEMENT dans le PIP_PACKAGES du
        backend — donc dans du code Python, invisible de la couche manifeste.

        Règle CUMULATIVE, la même que la jambe `library` d'une app : le backend qui sert
        le moteur exige la distribution ET elle est SEMÉE au corpus. La 2ᵉ condition n'est
        pas cosmétique — `valider()` traite une référence pendante comme une ERREUR."""
        from wama.common.manifests.builtin.model import _requires_librairies

        # (a) moteur servi + lib semée → la référence est émise…
        corps = {'composition': {'runtime': {'engine': 'kokoro-onnx'}}}
        self.assertEqual(_requires_librairies(corps),
                         [{'kind': 'library', 'key': 'kokoro-onnx'}])
        # (b) …et elle RÉSOUT (aucune pendante — sinon le manifeste serait invalide).
        from wama.common.manifests.builtin.model import extract_model
        from wama.common.manifests.ingest import resolve_requires, validate
        man = extract_model('huggingface:onnx-community/Kokoro-82M-v1.0-ONNX')
        if man:                      # le modèle peut ne pas être catalogué sur ce poste
            self.assertEqual(list(validate(man) or []), [])
            _, pendantes = resolve_requires(man)
            self.assertEqual(pendantes, [], "une référence pendante invalide le manifeste")
        # (c) moteur SANS backend : on ne sait pas ce qu'il exige → on n'invente rien.
        self.assertEqual(
            _requires_librairies({'composition': {'runtime': {'engine': 'moteur-fantome'}}}), [])
        # (d) aucun moteur déclaré → rien (cas général du modèle mono-fichier).
        self.assertEqual(_requires_librairies({'composition': {}}), [])

    def test_an_engine_seen_only_by_the_static_inventory_still_names_its_libraries(self):
        """2026-10-16 : l'inventaire STATIQUE rend un porteur sans classe (`_DeclaredEngine`) ;
        son `pip_install_spec` manquant tombait dans le `except` et le modèle sortait sans
        `requires` — 68 manifestes de modèle ce jour-là, MuScriptor compris."""
        from wama.common.backends.manager import engine_backends
        from wama.common.manifests.builtin.model import _requires_librairies
        self.assertFalse(hasattr(engine_backends()['muscriptor'], 'pip_install_spec'),
                         'the case : a carrier, not a class')
        self.assertEqual([{'kind': 'library', 'key': 'beat-this'},
                          {'kind': 'library', 'key': 'muscriptor'},
                          {'kind': 'library', 'key': 'rotary-embedding-torch'}],
                         _requires_librairies({'composition': {'runtime': {'engine': 'muscriptor'}}}))

    def test_l_inventaire_expose_les_CLASSES_et_le_commun_filtre_l_executable(self):
        """La politique « exécutable » vit au COMMUN (03/09) : un producteur qui filtrait
        lui-même privait `engine_backends()` de la carte moteur→backend — celle dont la
        jambe `requires` ci-dessus a besoin pour remonter au PIP_PACKAGES."""
        from wama.common.backends.manager import engine_backends, known_engines
        from wama.synthesizer.backends import ENGINE_BACKENDS
        carte = engine_backends()
        # Tous les moteurs TTS ENREGISTRÉS sont dans la carte, installés ou non…
        self.assertTrue(set(ENGINE_BACKENDS) <= set(carte))
        # …et `known_engines` n'en retient que les EXÉCUTABLES.
        self.assertTrue(known_engines() <= set(carte) | {'audio-cpp'})
        for moteur, cls in carte.items():
            if cls.missing_packages():
                self.assertNotIn(moteur, known_engines(),
                                 f"{moteur} : runtime absent, il ne doit pas être annoncé")

    def test_le_grisage_serveur_survit_a_la_passe_d_appariement_client(self):
        """Mesuré au smoke du 02/09 : `wama-input-match` réécrit disabled/title à chaque
        change et EFFAÇAIT le grisage « backend absent ». Les deux sources composent via
        le marqueur `data-backend-missing` — le fill l'émet, l'appariement le respecte."""
        from pathlib import Path
        from django.conf import settings
        base = Path(settings.BASE_DIR)
        params_js = (base / 'wama/common/static/common/js/wama-params.js').read_text(encoding='utf-8')
        match_js = (base / 'wama/common/static/common/js/wama-input-match.js').read_text(encoding='utf-8')
        self.assertIn('data-backend-missing', params_js)
        self.assertIn('backendMissing', match_js)

    def test_le_partial_serveur_et_le_renderer_js_partagent_le_contrat(self):
        """Le volet maison (partial Django) et les modales (renderer JS) rendent le MÊME
        markup — la liaison déléguée de wama-params.js ne connaît que ces classes, et
        l'échelle est la même (0-100, graduations Rapide/Équilibré/Qualité)."""
        from pathlib import Path
        from django.conf import settings
        base = Path(settings.BASE_DIR)
        partial = (base / 'wama/common/templates/common/_intent_slider.html').read_text(encoding='utf-8')
        js = (base / 'wama/common/static/common/js/wama-params.js').read_text(encoding='utf-8')
        for marqueur in ('wama-intent', 'wama-intent-slider', 'wama-intent-val',
                         'max="100"', 'Rapide', 'Équilibré', 'Qualité'):
            self.assertIn(marqueur, partial)
            self.assertIn(marqueur, js)


def _html_tree(markup):
    """Arbre minimal {tag, classes, text, children} d'un fragment HTML."""
    from html.parser import HTMLParser
    root = {'tag': None, 'classes': [], 'text': '', 'children': []}
    stack = [root]

    class Builder(HTMLParser):
        def handle_starttag(self, tag, attrs):
            node = {'tag': tag, 'classes': (dict(attrs).get('class') or '').split(),
                    'text': '', 'children': []}
            stack[-1]['children'].append(node)
            if tag != 'input':
                stack.append(node)

        def handle_endtag(self, tag):
            if tag != 'input' and len(stack) > 1:
                stack.pop()

        def handle_data(self, data):
            stack[-1]['text'] += data

    Builder().feed(markup)
    return root


def _walk(node):
    yield node
    for child in node['children']:
        yield from _walk(child)


class IntentGraduationsUnderTheSliderTest(SimpleTestCase):
    """2026-10-13, relevé de Fabien sur l'accueil : les graduations Rapide / Équilibré / Qualité
    prenaient toute la largeur de la ligne, alors que la valeur (« 50 · Équilibré ») est à droite
    du curseur — elles ne tombaient pas sous les positions qu'elles nomment. Elles vivent dans la
    colonne du curseur, sans la valeur, et les DEUX rendus (partial serveur, renderer JS) le font."""

    def _assert_graduations_under_the_slider(self, markup):
        tracks = [n for n in _walk(_html_tree(markup)) if 'wama-intent-track' in n['classes']]
        self.assertEqual(1, len(tracks), 'une colonne du curseur')
        inside = list(_walk(tracks[0]))
        self.assertTrue(any('wama-intent-slider' in n['classes'] for n in inside), 'le curseur')
        self.assertEqual(['Rapide', 'Équilibré', 'Qualité'],
                         [n['text'] for n in inside if n['tag'] == 'span'], 'ses graduations')
        self.assertFalse(any('wama-intent-val' in n['classes'] for n in inside),
                         'la valeur est À CÔTÉ du curseur, pas au-dessus des graduations')

    def test_the_server_partial_puts_the_graduations_under_the_slider(self):
        from django.template.loader import render_to_string
        self._assert_graduations_under_the_slider(render_to_string(
            'common/_intent_slider.html', {'dom_id': 'q', 'name': 'q', 'value': 50}))

    def test_the_js_renderer_puts_the_graduations_under_the_slider(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter la brique')
        from pathlib import Path
        from django.conf import settings
        ctx = MiniRacer()
        ctx.eval("""
            var window = this; function CustomEvent(t) { this.type = t; } function Event(t) { this.type = t; }
            var document = { getElementById: function () { return null; },
                             querySelectorAll: function () { return []; },
                             addEventListener: function () {} };
            function box() { return { innerHTML: '', querySelectorAll: function () { return []; },
                                      querySelector: function () { return null; },
                                      addEventListener: function () {} }; }
        """)
        ctx.eval((Path(settings.BASE_DIR) / 'staticfiles/common/js/wama-params.js')
                 .read_text(encoding='utf-8'))
        markup = ctx.eval("(function(){ var b = box(); WamaParams.render(b, [{ name: 'quality_intent',"
                          " type: 'intent', label: 'Qualité' }], { context: 'panel', values: {} });"
                          " return b.innerHTML; })()")
        self.assertIn('wama-intent-slider', markup, 'le renderer a bien rendu le curseur')
        self._assert_graduations_under_the_slider(markup)


class PredicatDeVoixClonéeDéfiniUneFoisTest(TestCase):
    """Le prédicat « cette voix est clonée » (`^ua_` ; `cv_` retiré le 2026-09-30) vit en UN
    endroit — la brique.

    Mesuré le 2026-09-12 : il était recopié sur QUATRE sites dans DEUX apps (2 `hideOption`
    dans WamaModelCaps.init, 2 `isProvided` dans WamaInputMatch.init — synthesizer et
    avatarizer). Quatre copies d'un même prédicat sont quatre occasions de le corriger à
    moitié le jour où un 3ᵉ préfixe apparaît. Les deux directions (modèle → voix, voix →
    modèle) le LISENT désormais dans `wama-model-caps.js` (`isClonedVoice`), et les pages ne
    font que DÉCLARER leurs ids (`cloneVoiceFilter`, `voiceSlot`, `langSlot`).

    ⚠ Garde TEXTUELLE — elle atteste une forme, pas un comportement. Le comportement (les
    moteurs se grisent bien dans les deux sens) est attesté par le filet navigateur, qui
    exécute les briques SERVIES : aucun test Python ne peut le faire (pas de runtime JS ici).
    """

    RACINE = None

    def _lire(self, rel):
        from pathlib import Path
        from django.conf import settings
        return (Path(settings.BASE_DIR) / rel).read_text(encoding='utf-8')

    def test_le_predicat_n_existe_qu_en_un_seul_endroit(self):
        from pathlib import Path
        from django.conf import settings
        import re
        base = Path(settings.BASE_DIR) / 'wama'
        porteurs = []
        for f in list(base.rglob('*.js')) + list(base.rglob('*.html')):
            if 'staticfiles' in f.parts or 'node_modules' in f.parts:
                continue
            # Toute forme de préfixe de clonage en expression régulière : l'actuelle (`^ua_`)
            # comme l'ancienne (`^(ua_|cv_)`), qu'une copie oubliée porterait encore.
            if re.search(r'\^\(?ua_', f.read_text(encoding='utf-8', errors='replace')):
                porteurs.append(f.relative_to(base).as_posix())
        self.assertEqual(['common/static/common/js/wama-model-caps.js'], sorted(porteurs),
                         'le prédicat `^ua_` doit vivre dans la SEULE brique — '
                         f'porteurs mesurés : {sorted(porteurs)}')

    def test_les_deux_pages_ne_font_que_DECLARER(self):
        # Une « page » = son gabarit ET le JS d'app qu'il charge : depuis le 2026-09-24 la modale
        # ⚙ de l'avatarizer est GÉNÉRÉE à l'ouverture (cycle commun `WamaParams.settingsModal`),
        # et la déclaration d'appariement la suit dans `index.js` — où elle se branche sur chaque
        # modale ouverte. L'exigence ne change pas : déclarer, jamais recopier.
        pages = {'wama/synthesizer/templates/synthesizer/index.html': (),
                 'wama/avatarizer/templates/avatarizer/index.html':
                     ('wama/avatarizer/static/avatarizer/js/index.js',)}
        for page, js in pages.items():
            gabarit = self._lire(page)
            src = gabarit + ''.join(self._lire(f) for f in js)
            for attendu in ('WamaModelCaps.cloneVoiceFilter(', 'WamaInputMatch.voiceSlot(',
                            'WamaInputMatch.langSlot(', 'capsProvider:'):
                self.assertIn(attendu, src, f'{page} : {attendu} absent — la page recopie '
                                            'au lieu de déclarer, ou la langue n’a pas de '
                                            'direction inverse')
            self.assertNotIn('hideOption: function', src,
                             f'{page} : un prédicat de masquage est encore écrit dans la page')
            # ⚠ DÉCLARER ne suffit pas : la page doit CHARGER les briques. Mesuré le 13/09 :
            # l'avatarizer déclarait tout et n'incluait ni l'un ni l'autre — le bloc, gardé par
            # `if (window.WamaModelCaps)`, était mort sans signal. Cette garde ne lisait que la
            # déclaration ; elle lit désormais aussi le <script src>.
            # Deux formes de chargement : le <script src> direct, ou — depuis `9739b6e5` (socle JS
            # d'app, ROUTE §11 #25) — le socle commun AVEC le drapeau de la brique. La garde lisait
            # le seul <script src> et était rouge depuis ce portage (relevé le 2026-10-05).
            socle = 'common/_app_scripts.html' in gabarit
            for brique, drapeau in (('common/js/wama-model-caps.js', 'with_model_caps=True'),
                                    ('common/js/wama-input-match.js', 'with_input_match=True')):
                self.assertTrue(brique in gabarit or (socle and drapeau in gabarit),
                                f'{page} : la brique {brique} n’est pas chargée — '
                                'le bloc d’appariement se tait sans elle')

    def test_les_briques_exposent_les_deux_directions(self):
        caps_js = self._lire('wama/common/static/common/js/wama-model-caps.js')
        match_js = self._lire('wama/common/static/common/js/wama-input-match.js')
        self.assertIn('isClonedVoice: isClonedVoice', caps_js)
        self.assertIn('cloneVoiceFilter: cloneVoiceFilter', caps_js)
        self.assertIn('langSlot: langSlot', match_js)
        self.assertIn('voiceSlot: voiceSlot', match_js)
        # La langue entre dans l'appariement par un prédicat de VALEUR — le crochet `accepts`.
        self.assertIn('typeof s.accepts === ', match_js,
                      'un slot doit pouvoir porter son propre prédicat de compatibilité')
        # Et la brique d'appariement NE recopie PAS les prédicats : elle les LIT (2026-10-28 : la
        # voix de la médiathèque et la règle des voix de moteur, `voiceFits`).
        self.assertIn('mc.isReferenceVoice(el.value)', match_js)
        self.assertIn('mc.voiceFits(caps, ', match_js)


def _upscaler(key, task, scale=None):
    return AIModel.objects.create(
        model_key=key, name=key.split(':')[1], model_type='upscaling', source='enhancer',
        vram_gb=0.1, is_available=True, is_downloaded=True, is_proposed=False,
        capabilities={'task': task, **({'scale': scale} if scale else {})})


class MultiTaskDomainDrawTest(TestCase):
    """2026-10-14 — a domain of SEVERAL tasks (enhancer: « upscale,denoise ») drew nothing: the
    whole string went to `model_type_for_task`, which answered None, and `select_model` refuses
    to draw without a category. Every « auto » of the enhancer returned its FALLBACK, whatever
    the slider, since the domain became tasks (2026-10-06). The listing already had the rule."""

    def setUp(self):
        _upscaler('enhancer:up2', 'upscale', 2)
        _upscaler('enhancer:up4', 'upscale', 4)
        _upscaler('enhancer:dn1', 'denoise')

    def test_several_tasks_sharing_a_category_are_drawn_from(self):
        chosen = resolve_model_choice('auto', spec={'task': 'upscale,denoise'}, fallback='FALLBACK')
        self.assertIn(chosen, {'enhancer:up2', 'enhancer:up4', 'enhancer:dn1'})

    def test_one_rule_for_the_listing_and_the_draw(self):
        from wama.model_manager.models import model_type_for_tasks
        self.assertEqual('upscaling', model_type_for_tasks('upscale,denoise'))
        self.assertEqual('upscaling', model_type_for_tasks('upscale'))
        self.assertIsNone(model_type_for_tasks('upscale,text-to-speech'),
                          'two categories: no guess')

    def test_two_model_types_are_drawn_among_the_models_of_their_tasks_only(self):
        """2026-12-04 — « describe an image » (captioning, text-generation) has no single category :
        the draw raised and always gave its fallback. Drawn now, but only among the models that
        declare one of the tasks : the listing's unfiltered fallback would open the whole park."""
        from unittest import mock
        AIModel.objects.create(model_key='huggingface:o/vlm', name='vlm', model_type='vlm',
                               source='huggingface', is_downloaded=True, is_available=True,
                               capabilities={'task': 'captioning'})
        with mock.patch('wama.common.backends.manager.backend_missing', return_value=None):
            self.assertEqual('huggingface:o/vlm', resolve_model_choice(
                'auto', spec={'task': 'captioning,text-to-music'}, fallback='FALLBACK'))
            # Counter-proof : no model of these tasks → the fallback, never an upscaler of the park.
            self.assertEqual('FALLBACK', resolve_model_choice(
                'auto', spec={'task': 'image-to-3d,text-to-music'}, fallback='FALLBACK'))

    def test_an_input_no_model_of_the_tasks_reads_never_opens_their_category(self):
        """2026-12-28 — a photo given to « create a character, or an object from a photo » while no
        installed model read a photo : a DEPTH model was drawn, of the same category. Nothing fits
        → the fallback; a model whose inputs fit is still drawn."""
        for given, expected in ((['work_image'], 'FALLBACK'), ([], 'enhancer:up2')):
            for task in ('upscale,inpainting', 'upscale'):
                AIModel.objects.filter(model_key='enhancer:up2').update(
                    capabilities={'task': 'upscale', 'inputs_required': []})
                AIModel.objects.filter(model_key='enhancer:up4').delete()
                with self.subTest(given=given, task=task):
                    self.assertEqual(expected, resolve_model_choice(
                        'auto', spec={'task': task}, fallback='FALLBACK',
                        available_inputs=given, consumes=given))


class DeclaredNeedsTest(TestCase):
    """2026-10-14 — the element's NEED (`options_resolution.needs`, {capability: field}) bounds
    the draw BEFORE ranking, read on the element at launch and in the form for the forecast:
    one declaration, the same answer. The enhancer's factor ×2/×4 is the first one."""

    URL = '/model-manager/api/models/options/'

    def setUp(self):
        _upscaler('enhancer:up2', 'upscale', 2)
        _upscaler('enhancer:up4', 'upscale', 4)
        _upscaler('enhancer:dn1', 'denoise')
        user = get_user_model().objects.create_user(username='needs_test', password='x')
        self.client = Client()
        self.client.force_login(user)

    def test_the_need_narrows_the_draw_to_the_models_that_meet_it(self):
        for factor, expected in ((2, 'enhancer:up2'), (4, 'enhancer:up4')):
            with self.subTest(factor=factor):
                self.assertEqual(expected, resolve_model_choice(
                    'auto', spec={'task': 'upscale,denoise', 'needs': {'scale': factor}},
                    fallback='FALLBACK'))

    def test_an_unmet_need_leaves_the_whole_domain(self):
        from wama.common.utils.auto_model import need_candidates
        self.assertIsNone(need_candidates({'scale': 3}, {'task': 'upscale,denoise'}))
        self.assertIsNone(need_candidates({'scale': ''}, {'task': 'upscale,denoise'}))

    def test_the_launch_reads_the_need_on_the_element(self):
        from django.contrib.auth import get_user_model as users
        from wama.enhancer.models import Enhancement
        owner = users().objects.create_user(username='needs_owner', password='x')
        for factor, expected in ((2, 'enhancer:up2'), (4, 'enhancer:up4')):
            with self.subTest(factor=factor):
                item = Enhancement.objects.create(user=owner, media_type='image',
                                                  ai_model='auto', upscale_factor=factor)
                self.assertEqual(expected, resolve_model_choice(
                    'auto', app_id='enhancer', item=item, fallback='FALLBACK'))

    def test_a_multi_task_menu_forecasts_once_the_need_travels(self):
        def preview(**query):
            r = self.client.get(self.URL, {'task': 'upscale,denoise', 'auto': '1', **query})
            self.assertEqual(200, r.status_code)
            return r.json().get('auto_preview')
        self.assertIsNone(preview(), 'without the need, the draw is not known: silence')
        self.assertEqual('enhancer:up4', preview(needs='scale:4')['id'])
        self.assertEqual('enhancer:up2', preview(needs='scale:2')['id'])

    def test_the_need_does_not_narrow_the_list(self):
        """Listing is not choosing (`INPUT_MODEL_MATCHING §2`): the need bounds the DRAW only."""
        r = self.client.get(self.URL, {'task': 'upscale,denoise', 'auto': '1', 'needs': 'scale:4'})
        values = {o[0] if isinstance(o, list) else o['value']
                  for g in r.json()['groups'] for o in g['options']}
        self.assertEqual({'auto', 'enhancer:up2', 'enhancer:up4', 'enhancer:dn1'}, values)

    def test_the_browser_reads_the_need_in_the_form_and_refreshes_the_forecast(self):
        from pathlib import Path
        from django.conf import settings
        js = (Path(settings.BASE_DIR) / 'wama/common/static/common/js/wama-params.js').read_text(
            encoding='utf-8')
        self.assertIn("'needs=' + encodeURIComponent(pairs.join(','))", js)
        self.assertIn("n.el.addEventListener('change', refreshPreview)", js)


class RequiredCapabilitiesTest(TestCase):
    """2026-12-01 — the CAPABILITIES the drawn model must carry (`options_resolution.requires`, a
    schema constant like `priority`) : the anonymizer's depth span is set in METRES, so its « auto »
    draws among the models whose depth is metric only — at launch and in the forecast alike."""

    URL = '/model-manager/api/models/options/'

    # Two lines as the catalogue declares them (`model_registry._discover_depth_models`) : a line
    # that no backend serves leaves the draw (`backend_missing`), the requirement would prove nothing.
    LIGHT, METRIC = 'huggingface:zoedepth-kitti', 'huggingface:depthpro'

    def setUp(self):
        for key, vram, metric in ((self.LIGHT, 2.0, False), (self.METRIC, 8.0, True)):
            AIModel.objects.create(
                model_key=key, name=key.split(':')[1], model_type='vision', source='huggingface',
                vram_gb=vram, is_available=True, is_downloaded=True, is_proposed=False,
                composition={'runtime': {'engine': 'transformers'}},
                capabilities={'task': 'depth-estimation', 'metric_depth': metric})
        user = get_user_model().objects.create_user(username='requires_test', password='x')
        self.client = Client()
        self.client.force_login(user)

    def test_the_draw_keeps_only_the_models_that_carry_the_required_capability(self):
        from wama.common.utils.auto_model import RESOLUTION_KEYS, model_for_task, read_refinement
        self.assertIn('requires', RESOLUTION_KEYS)
        self.assertEqual(['metric_depth'], read_refinement('requires', 'metric_depth'))
        self.assertEqual(self.LIGHT, model_for_task('depth-estimation', 'auto', quality_intent=0),
                         'counter-proof : without the requirement, « fast » takes the lighter one')
        self.assertEqual(self.METRIC, model_for_task('depth-estimation', 'auto', quality_intent=0,
                                                     requires=['metric_depth']))

    def test_the_forecast_says_the_model_the_launch_will_draw(self):
        def preview(**query):
            r = self.client.get(self.URL, {'task': 'depth-estimation', 'auto': '1',
                                           'quality_intent': '0', **query})
            self.assertEqual(200, r.status_code)
            return r.json()['auto_preview']['id']
        self.assertEqual(self.LIGHT, preview())
        self.assertEqual(self.METRIC, preview(requires='metric_depth'))

    def test_a_family_left_on_auto_keeps_the_forecast_silent(self):
        """Relecture du 2026-12-07 : a family field on « auto » is settled at launch (the Reader looks
        at its pages) — the forecast would name the model of the whole measure, so it says nothing."""
        def preview(**query):
            r = self.client.get(self.URL, {'task': 'depth-estimation', 'auto': '1', **query})
            return (r.json().get('auto_preview') or {}).get('id')
        self.assertIsNone(preview(benchmark_family='auto', detected_by='page_kind'))
        self.assertIsNotNone(preview(benchmark_family='chart', detected_by='page_kind'),
                             'counter-proof : a declared type is said')
        self.assertIsNotNone(preview(benchmark_family='auto'),
                             'without a detector, « auto » ranks on the whole measure : said')


class FamilyFieldRefinementTest(SimpleTestCase):
    """2026-12-06 — the FAMILY the draw ranks on, read in a FIELD of the element
    (`options_resolution.benchmark_family`, the Reader's page type) : at launch on the element, in
    the forecast from the form ; « auto » asks for none ; a caller that passes one keeps it."""

    def _drawn_family(self, item, **kwargs):
        from types import SimpleNamespace
        from unittest import mock
        with mock.patch('wama.common.utils.auto_model.declared_resolution',
                        return_value={'benchmark_family': 'mode'}), \
                mock.patch('wama.common.utils.auto_model.catalog_domain', return_value={'task': 'ocr'}), \
                mock.patch('wama.common.utils.auto_model.declared_cloud_keys', return_value=None), \
                mock.patch('wama.model_manager.services.select_model_id', return_value='m') as draw:
            resolve_model_choice('auto', app_id='any_app', item=SimpleNamespace(user=None, **item),
                                 quality_intent=50, **kwargs)
        return draw.call_args.kwargs.get('benchmark_family')

    def test_the_family_is_the_value_of_the_declared_field(self):
        self.assertEqual('handwritten', self._drawn_family({'mode': 'handwritten'}))
        self.assertEqual('', self._drawn_family({'mode': 'auto'}), '« auto » : no family')
        self.assertEqual('table', self._drawn_family({'mode': 'auto'}, benchmark_family='table'),
                         'the type found at launch outranks the declared « auto »')

    def test_the_forecast_reads_it_like_the_launch(self):
        from wama.common.utils.auto_model import (FIELD_RESOLUTION_KEYS, SCALAR_RESOLUTION_KEYS,
                                                  read_refinement)
        self.assertEqual('chart', read_refinement('benchmark_family', 'chart'))
        self.assertEqual('', read_refinement('benchmark_family', 'auto'))
        # « auto » is settled at launch on what the element carries (relecture du 2026-12-07) : the
        # forecast, which ranks on the whole measure, would name another model — it keeps silent.
        from wama.common.utils.auto_model import forecast_is_silent
        self.assertEqual((True, False, False),
                         tuple(forecast_is_silent('1', 'ocr', family=value)
                               for value in ('auto', 'chart', None)))
        from pathlib import Path
        from django.conf import settings
        js = (Path(settings.BASE_DIR) / 'wama/common/static/common/js/wama-params.js').read_text(
            encoding='utf-8')
        fields = sorted(k for k in FIELD_RESOLUTION_KEYS if k in SCALAR_RESOLUTION_KEYS)
        listed = 'var FIELD_REFINEMENTS = [' + ', '.join(f"'{k}'" for k in fields)
        self.assertIn(listed + '];', js, 'the browser sends the same field refinements as the server reads')

    def _drawn_usage(self, item, key='usage'):
        from types import SimpleNamespace
        from unittest import mock
        with mock.patch('wama.common.utils.auto_model.declared_resolution',
                        return_value={key: key}), \
                mock.patch('wama.common.utils.auto_model.catalog_domain',
                           return_value={'task': 'transcription'}), \
                mock.patch('wama.common.utils.auto_model.declared_cloud_keys', return_value=None), \
                mock.patch('wama.model_manager.services.select_model_id', return_value='m') as draw:
            resolve_model_choice('auto', app_id='any_app', item=SimpleNamespace(user=None, **item),
                                 quality_intent=50)
        return draw.call_args.kwargs.get(key)

    def test_the_usage_is_the_value_of_the_declared_field(self):
        """2026-12-19 (`WAMA_QUALITE §10.13` M5 marche 2) — the USAGE a card declares (a meeting, an
        interview…) reaches the draw like the family : read on the element, « auto » asks none,
        and the forecast reads the form's value the same way."""
        from wama.common.utils.auto_model import read_refinement
        self.assertEqual('meeting', self._drawn_usage({'usage': 'meeting'}))
        self.assertEqual('', self._drawn_usage({'usage': 'auto'}), '« auto » : the whole measure')
        self.assertEqual(('phone', ''), (read_refinement('usage', 'phone'),
                                         read_refinement('usage', 'auto')))

    def test_the_language_is_the_value_of_the_declared_field(self):
        """2026-12-20 (Fabien : « c'est le modèle qui porte ses langues […] la card n'a qu'à tirer
        les infos ») — the LANGUAGE the card carries reaches the draw like the usage : the model's
        capacity of THAT language ranks it (`unified_index.lot_capacities`)."""
        from wama.common.utils.auto_model import read_refinement
        self.assertEqual('fr', self._drawn_usage({'language': 'fr'}, key='language'))
        self.assertEqual('', self._drawn_usage({'language': ''}, key='language'), 'unknown : none')
        self.assertEqual(('en', ''), (read_refinement('language', 'en'),
                                      read_refinement('language', 'auto')))

    def test_a_declared_usage_field_offers_the_declared_usages(self):
        """Generic, over every app schema : a catalog select that names a usage field
        (`options_resolution.usage`) names a field of the same schema whose choices are the declared
        usages (`manifests.builtin.dataset.usage_choices`) — never a list of the app's own."""
        from wama.common.manifests.builtin.dataset import usage_choices
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.param_schema import schema_for_app
        expected = [value for value, _label in usage_choices()]
        found = []
        for app_id in APP_CATALOG:
            schema = schema_for_app(app_id) or []
            by_name = {p.get('name'): p for p in schema}
            for p in schema:
                name = ((p.get('options_resolution') or {}).get('usage'))
                if not name:
                    continue
                found.append(app_id)
                field = by_name.get(name)
                self.assertIsNotNone(field, f'{app_id} : the usage field « {name} » is not in the schema')
                self.assertEqual(expected, [c[0] if isinstance(c, (list, tuple)) else c
                                            for c in field.get('choices') or []], app_id)
        # Aucun nom d'app dans un test de contrat (AGENTS.md) : la boucle doit seulement avoir
        # trouvé une déclaration à juger, sinon elle ne prouverait rien.
        self.assertTrue(found, 'no app declares a usage field : the loop judged nothing')


class NextModelWhenADrawnOneFailsTest(SimpleTestCase):
    """`play_drawn_model` (2026-12-04): WAMA chose the model, so WAMA tries the next one."""

    def _play(self, order, failing, **kwargs):
        from wama.common.utils.auto_model import play_drawn_model
        played = []

        def play(key):
            played.append(key)
            if key in failing:
                raise failing[key]
            return key
        result = play_drawn_model(lambda failed: next((k for k in order if k not in failed), None),
                                  play, **kwargs)
        return result, played

    def test_the_next_model_plays_and_the_failure_is_said(self):
        said = []
        self.assertEqual(('b', ['a', 'b']), self._play(
            'ab', {'a': RuntimeError('broken')}, console=lambda text, level=None: said.append(text)))
        self.assertIn('broken', said[0])

    def test_when_all_fail_the_first_error_is_kept_and_the_others_are_named(self):
        with self.assertRaisesRegex(RuntimeError, 'first .*b, c'):
            self._play('abcde', {k: RuntimeError('first' if k == 'a' else 'later') for k in 'abcde'})

    def test_a_wait_or_a_time_limit_is_not_a_failure_of_the_model(self):
        from wama.common.utils.task_skeleton import ServiceNotReady, TaskTimeLimitExceeded
        for signal in (ServiceNotReady('loading'), TaskTimeLimitExceeded(60)):
            with self.subTest(signal=type(signal).__name__), self.assertRaises(type(signal)):
                self._play('ab', {'a': signal})


class ChosenModelServedElsewhereTest(TestCase):
    """The bascule of a CHOSEN model (decision of Fabien, 2026-12-23 : « la bascule ne doit chercher
    qu'à utiliser le modèle sélectionné en switchant de cloud distant et ou local ») : the same model
    served elsewhere — never another one —, admitted as the profile admits a manual choice, at the
    cost the user consented to (« OpenRouter si gratuit »), remotes before locals, a saturated
    source last. `chosen_model_relays` is the one reading ; processes, translator and assistant play it."""

    CHOSEN = 'ilaas:gemma-4-31b'

    def setUp(self):
        from wama.model_manager.models import EXECUTION_CLOUD
        rows = {  # key: (cloud, cost, downloaded)
            self.CHOSEN: (True, 'free', False),
            'albert:gemma-4-31b-it': (True, 'free', False),
            'openrouter:google/gemma-4-31b-it': (True, 'metered', False),
            'openrouter:google/gemma-4-31b-it:free': (True, 'free', False),
            'ollama:gemma-4-31b-qat': (False, '', True),
            'ollama:gemma-4-31b-absent': (False, '', False),
            'albert:not-allowed': (True, 'free', False),
        }
        for key, (cloud, cost, downloaded) in rows.items():
            AIModel.objects.create(model_key=key, name=key, model_type='llm', source=key.split(':')[0],
                                   execution=EXECUTION_CLOUD if cloud else 'local', cost_tier=cost,
                                   is_available=True, is_downloaded=downloaded)
        self.twins = list(rows)
        self.allowed = {k for k, (cloud, _c, _d) in rows.items() if cloud and k != 'albert:not-allowed'}
        self.automatic = set()   # what the AUTOMATIC admission opens (no metered consent)

    def _relays(self, saturated=()):
        from wama.common.utils import auto_model
        with mock.patch.object(auto_model, 'same_model_keys', return_value=self.twins), \
                mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                           side_effect=lambda user, automatic=True, **kw: (
                               self.automatic if automatic else self.allowed)) as allowed, \
                mock.patch('wama.common.services.source_quota.saturation_reason',
                           side_effect=lambda user, source, model: (
                               'limite de débit' if f'{source}:{model}' in saturated else '')):
            out = auto_model.chosen_model_relays(self.CHOSEN, user=object())
        self.assertFalse(allowed.call_args_list[0].kwargs['automatic'])   # the manual admission
        return out

    def test_a_costlier_twin_enters_only_where_the_automatic_admission_opens_it(self):
        """The admission arbitrates the cost (`allowed_cloud_keys` : `cloud_metered_auto`, never the
        subscription) — no second rule : a metered twin of a free choice enters when the profile
        consents to metered models drawn automatically ; a twin of unknown cost is the worst."""
        self.automatic = {'openrouter:google/gemma-4-31b-it'}
        self.assertIn('openrouter:google/gemma-4-31b-it', self._relays())
        AIModel.objects.filter(model_key='albert:gemma-4-31b-it').update(cost_tier='')
        self.assertNotIn('albert:gemma-4-31b-it', self._relays())

    def test_the_same_model_elsewhere_follows_at_the_cost_consented_remotes_first(self):
        self.assertEqual([self.CHOSEN, 'albert:gemma-4-31b-it', 'openrouter:google/gemma-4-31b-it:free',
                          'ollama:gemma-4-31b-qat'], self._relays())

    def test_a_saturated_source_comes_last_after_the_locals(self):
        self.assertEqual([self.CHOSEN, 'openrouter:google/gemma-4-31b-it:free', 'ollama:gemma-4-31b-qat',
                          'albert:gemma-4-31b-it'], self._relays(saturated={'albert:gemma-4-31b-it'}))

    def test_without_a_twin_only_the_chosen_model_plays_and_the_system_relays_by_its_shared_keys(self):
        """Without an account (`user=None`), the SYSTEM (2026-12-24, Fabien : « ILaaS pour une
        utilisation par le système ») relays by what its shared instance keys open — none shared
        here : the local twin only ; Albert's shared : Albert too. Fresh reviewer, same day : the
        relays said « sans compte, aucun distant » while the draw opened the shared keys."""
        from wama.common.utils import auto_model
        with mock.patch.object(auto_model, 'same_model_keys', return_value=[self.CHOSEN]):
            self.assertEqual([self.CHOSEN], auto_model.chosen_model_relays(self.CHOSEN, user=object()))
        with mock.patch.object(auto_model, 'same_model_keys', return_value=self.twins):
            self.assertEqual([self.CHOSEN, 'ollama:gemma-4-31b-qat'],
                             auto_model.chosen_model_relays(self.CHOSEN, user=None))
            with mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                            side_effect=lambda user, automatic=True, **kw: (
                                {'albert:gemma-4-31b-it'} if user is None else set())):
                self.assertEqual([self.CHOSEN, 'albert:gemma-4-31b-it', 'ollama:gemma-4-31b-qat'],
                                 auto_model.chosen_model_relays(self.CHOSEN, user=None))

    def test_a_chosen_model_of_a_process_plays_its_twin_and_never_draws_another(self):
        from wama.common.utils import auto_model
        played = []

        def play(key):
            played.append(key)
            if key == self.CHOSEN:
                raise RuntimeError('quota')
            return key
        with mock.patch.object(auto_model, 'chosen_model_relays',
                               return_value=[self.CHOSEN, 'albert:gemma-4-31b-it']), \
                mock.patch.object(auto_model, 'resolve_model_choice') as draw:
            self.assertEqual('albert:gemma-4-31b-it', auto_model.play_model_choice(self.CHOSEN, play))
        self.assertEqual([self.CHOSEN, 'albert:gemma-4-31b-it'], played)
        draw.assert_not_called()
        with mock.patch.object(auto_model, 'chosen_model_relays', return_value=[self.CHOSEN]), \
                self.assertRaisesRegex(RuntimeError, 'quota'):
            auto_model.play_model_choice(self.CHOSEN, play)


class SeveralModelsTest(SimpleTestCase):
    """Several values of a single-choice setting (2026-12-21, `WAMA_QUALITE §10.12.1`, Fabien's
    decision of 2026-12-09 night, Q1-Q2): kept as a list in place of the value; « auto » in the list
    draws SEVERAL models, as many as the slider asks, never two of the same engine."""

    def test_a_list_holds_several_values_and_a_value_holds_one(self):
        from wama.common.utils.auto_model import several_values, single_value
        self.assertEqual(['a', 'auto'], several_values([' a', 'auto', 'a', '', None]))
        self.assertIsNone(several_values('a'))
        self.assertIsNone(several_values(None))
        self.assertIsNone(several_values([]))
        self.assertIsNone(single_value(['a', 'b']))
        self.assertEqual('a', single_value('a'))

    def test_a_switch_or_a_number_keeps_its_type_in_a_list(self):
        """2026-12-26, several values of ANY single-value setting (Fabien: « la voie 1 », like the
        models): « with AND without » is `[True, False]` — read as text, `'False'` would be truthy
        for the variation that receives it. A value alone stays what it was."""
        from wama.common.utils.auto_model import several_values, single_value
        with_and_without = several_values([True, False, True])
        self.assertEqual([True, False], with_and_without)
        self.assertIs(False, with_and_without[1])
        self.assertEqual([0.3, 2], several_values([0.3, 2, 0.3]))
        self.assertIs(True, single_value(True))
        self.assertIs(False, single_value(False))
        self.assertIsNone(single_value([True, False]))

    def test_the_number_of_models_follows_the_slider(self):
        from wama.common.utils.auto_model import several_count
        self.assertEqual(2, several_count(6, 0))
        self.assertEqual(6, several_count(6, 100))
        self.assertEqual(4, several_count(6, 50))
        self.assertEqual(1, several_count(1, 100))
        counts = [several_count(9, intent) for intent in range(0, 101, 10)]
        self.assertEqual(sorted(counts), counts, 'the count never drops when the slider moves right')

    def _draw(self, values, ranking, engines, intent=100):
        from wama.common.utils import auto_model

        def resolve(requested, *, exclude=(), report=None, **kwargs):
            return next((k for k in ranking if k not in exclude), None)
        with mock.patch.object(auto_model, 'resolve_model_choice', side_effect=resolve), \
                mock.patch('wama.common.backends.manager.engine_of', side_effect=lambda k: engines.get(k, '')), \
                mock.patch.object(auto_model, 'named_catalog_field', return_value={}):
            return auto_model.draw_several(values, app_id='app', field='model', quality_intent=intent)

    def test_auto_draws_several_models_of_distinct_engines(self):
        engines = {'s:a1': 'A', 's:a2': 'A', 's:b': 'B', 's:c': 'C'}
        self.assertEqual(['s:a1', 's:b', 's:c'], self._draw(['auto'], ['s:a1', 's:a2', 's:b', 's:c'], engines))
        self.assertEqual(['s:a1', 's:b'], self._draw(['auto'], ['s:a1', 's:a2', 's:b', 's:c'], engines, intent=0))

    def test_a_named_model_is_kept_and_its_engine_is_not_drawn_again(self):
        engines = {'s:a1': 'A', 's:a2': 'A', 's:b': 'B'}
        self.assertEqual(['s:a2', 's:b'], self._draw(['s:a2', 'auto'], ['s:a1', 's:b'], engines))
        self.assertEqual(['s:a2', 's:b'], self._draw(['s:a2', 's:b'], [], engines))


class OneDrawPerLaunchTest(TestCase):
    """2026-12-13, marche 3b de `ROUTE §10.6` 4.5 — le modèle d'un select se tire UNE fois par
    lancement (`launch_key`), avant la file et le groupement du lot, et le process joue CE tirage
    (`launch_model_choice`) ; « auto » qui ne se dit qu'à l'appel reste à la glu."""

    def _launch_key(self, item, app, field):
        from wama.common.utils import auto_model
        with mock.patch.object(auto_model, 'resolve_model_choice', return_value='family:drawn') as draw:
            key = auto_model.launch_key(item, app, field)
        return key, draw

    @staticmethod
    def _declared_selects():
        """(app, champ, déclaration, élément) de CHAQUE select de catalogue des apps réelles —
        l'élément est la card de l'app (`DetailRegistry`), son select en « auto ». Les selects de
        LANGAGE (`card_llm_key`) ont leur propre garde."""
        from wama.common.sandbox import non_sandbox_apps
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.auto_model import catalog_fields
        from wama.common.utils.detail_registry import DetailRegistry
        real = set(non_sandbox_apps(APP_CATALOG))
        for app in DetailRegistry.registered_apps():
            model = (DetailRegistry.get(app) or {}).get('model')
            if app not in real or model is None:
                continue
            names = {f.name for f in model._meta.get_fields() if getattr(f, 'concrete', False)}
            for declared in catalog_fields(app):
                field = declared.get('name')
                if field in names and (declared.get('options_query') or {}).get('model_type') != 'llm':
                    yield app, field, declared, model(**{field: 'auto'})

    def test_every_declared_select_is_drawn_at_launch_unless_only_the_call_can_say(self):
        """Pour CHAQUE select déclaré des apps réelles : tiré au lancement par son déclaré, avec sa
        card (`resolve_model_choice(app_id, field, item)`) — sauf un « auto » que seul l'appel
        tranche, qui reste « auto » sans tirage : un DÉTECTEUR déclaré (`detected_by`), une
        prévision qui se tait (`forecast_is_silent`)."""
        from wama.common.utils.auto_model import DETECTION_KEY, forecast_is_silent
        drawn, left = [], []
        for app, field, declared, item in self._declared_selects():
            resolution = declared.get('options_resolution') or {}
            only_the_call = bool(resolution.get(DETECTION_KEY)) or forecast_is_silent(
                declared.get('options_auto'), (declared.get('options_query') or {}).get('task'),
                resolution.get('needs'))
            key, draw = self._launch_key(item, app, field)
            if only_the_call:
                self.assertEqual(('auto', False), (key, draw.called), f'{app}.{field}')
                left.append(f'{app}.{field}')
            else:
                self.assertEqual('family:drawn', key, f'{app}.{field}')
                self.assertEqual((app, field, item), tuple(
                    draw.call_args.kwargs[k] for k in ('app_id', 'field', 'item')), f'{app}.{field}')
                drawn.append(f'{app}.{field}')
        # La garde ne boucle pas sur rien : les deux familles existent dans les déclarations.
        self.assertTrue(drawn and left, (drawn, left))

    def test_a_reading_draws_without_the_relief_of_a_launch(self):
        """2026-12-24 (`AppPipeline._same_model`) : « would auto draw the same model ? » is asked
        by a READING — the relief « cloud when WAMA is saturated » is the decision of a launch, said
        on the console of the card : `relieve=False` closes it (no key opens it)."""
        from wama.common.utils import auto_model
        from wama.common.utils.auto_model import DETECTION_KEY, forecast_is_silent
        for app, field, declared, item in self._declared_selects():
            resolution = declared.get('options_resolution') or {}
            if resolution.get(DETECTION_KEY) or forecast_is_silent(
                    declared.get('options_auto'), (declared.get('options_query') or {}).get('task'),
                    resolution.get('needs')):
                continue
            with mock.patch.object(auto_model, 'resolve_model_choice', return_value='family:drawn') as draw:
                auto_model.launch_key(item, app, field, relieve=False)
                self.assertEqual((), draw.call_args.kwargs.get('saturation_keys', None), f'{app}.{field}')
                auto_model.launch_key(item, app, field)
                self.assertNotIn('saturation_keys', draw.call_args.kwargs, 'a launch keeps its relief')
            # What `saturation_keys=()` closes, with its POSITIVE control (second fresh-eyes review :
            # without an opening the relief was called in neither case, the assertion proved nothing).
            opened = lambda app_id, owner, name=None, when_saturated=False: (   # noqa: E731
                ['cloud:relief'] if when_saturated else [])
            with mock.patch.object(auto_model, 'relieved_by_cloud', return_value='local-one') as relief, \
                    mock.patch.object(auto_model, 'declared_cloud_keys', side_effect=opened), \
                    mock.patch('wama.model_manager.services.select_model_id', return_value='local-one'):
                auto_model.resolve_model_choice('auto', app_id=app, field=field, item=item)
                if not relief.called:
                    continue        # a select drawn from a `source` : no relief either way
                relief.reset_mock()
                auto_model.resolve_model_choice('auto', app_id=app, field=field, item=item,
                                                saturation_keys=())
                relief.assert_not_called()
            return
        self.fail('no declared select is drawn at launch with a relief to close')

    def test_a_reading_closes_the_relief_of_a_language_model_select_too(self):
        """Second fresh-eyes review of 2026-12-24 : a select of LANGUAGE model left `launch_key`
        before `relieve` was read (`card_llm_key` → `drawn_llm`) — its reading still played the
        relief, and could say it on the console of the card."""
        from django.contrib.auth import get_user_model
        from wama.common.sandbox import non_sandbox_apps
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils import auto_model
        from wama.common.utils.auto_model import catalog_fields
        from wama.common.utils.detail_registry import DetailRegistry
        seen = []
        for app in sorted(set(non_sandbox_apps(APP_CATALOG)) & set(DetailRegistry.registered_apps())):
            model = (DetailRegistry.get(app) or {}).get('model')
            names = {f.name for f in model._meta.get_fields() if getattr(f, 'concrete', False)} if model else set()
            for declared in catalog_fields(app):
                field = declared.get('name')
                if field not in names or (declared.get('options_query') or {}).get('model_type') != 'llm':
                    continue
                item = model(**{field: 'auto'})
                item.user = get_user_model()(username='reading_owner')
                with mock.patch.object(auto_model, 'resolve_model_choice', return_value='ollama:drawn') as draw:
                    auto_model.launch_key(item, app, field, relieve=False)
                    self.assertEqual((), draw.call_args.kwargs.get('saturation_keys', None), f'{app}.{field}')
                    auto_model.launch_key(item, app, field)
                    self.assertNotIn('saturation_keys', draw.call_args.kwargs, f'{app}.{field}')
                seen.append(f'{app}.{field}')
        self.assertTrue(seen, 'no declared select of language model')

    def test_a_family_set_on_the_card_awaits_no_detector(self):
        """2026-12-25 : « Manuscrit » chosen on the card, « auto » still waited for the detector — its
        reader was drawn once the step had begun on the card. Left to « auto », it awaits."""
        from wama.common.utils.auto_model import awaits_detection, declared_detector, declared_resolution
        seen = []
        for app, field, _declared, item in self._declared_selects():
            family = declared_resolution(app, field).get('benchmark_family')
            if not declared_detector(app, field) or not family:
                continue
            self.assertTrue(awaits_detection(app, field, item), f'{app}.{field}')
            setattr(item, family, 'handwriting')
            self.assertFalse(awaits_detection(app, field, item), f'{app}.{field}')
            self.assertEqual('family:drawn', self._launch_key(item, app, field)[0], f'{app}.{field}')
            seen.append(f'{app}.{field}')
        self.assertTrue(seen)

    def test_a_wait_for_the_card_is_not_a_failure_of_the_model(self):
        """2026-12-25 : a second reader waiting for its room was counted as failed, the next one tried."""
        from wama.common.utils import task_skeleton
        from wama.common.utils.auto_model import play_drawn_model
        for wait in (task_skeleton._HandOver, task_skeleton._StepRefused):
            drawn = []

            def play(key):
                raise wait('wait')
            with self.assertRaises(wait):
                play_drawn_model(lambda failed: drawn.append(1) or f'family:{len(drawn)}', play)
            self.assertEqual(1, len(drawn))

    def test_a_field_no_schema_names_stays_auto(self):
        app, field, _declared, item = next(self._declared_selects())
        key, draw = self._launch_key(item, app, 'no_such_select')
        self.assertEqual(('auto', False), (key, draw.called))

    def test_a_process_plays_the_retained_key_and_draws_the_next_without_it(self):
        from wama.common.utils import auto_model

        replaced = []

        class _Ctx:
            def setting_model(self, field):
                return 'family:retained' if field == 'model_select' else 'auto'

            def replace_setting_model(self, field, key):
                replaced.append((field, key))
        played = []

        def play(key):
            played.append(key)
            if key == 'family:retained':
                raise RuntimeError('broken')
            return key
        with mock.patch.object(auto_model, 'resolve_model_choice',
                               return_value='family:next') as draw:
            self.assertEqual('family:retained', auto_model.launch_model_choice(
                'auto', ctx=_Ctx(), field='model_select'))
            self.assertFalse(draw.called, 'the launch retained it: no second draw')
            self.assertEqual('family:next', auto_model.play_model_choice(
                'auto', play, ctx=_Ctx(), field='model_select'))
        self.assertEqual(['family:retained', 'family:next'], played)
        self.assertEqual({'family:retained'}, set(draw.call_args.kwargs['exclude']))
        # Marche 4 (2026-12-14) : the replacement REPLACES the draw of the launch — the next steps
        # play it, the batch scheduler groups the card under it. The first one played : nothing.
        self.assertEqual([('model_select', 'family:next')], replaced)
        replaced.clear()
        with mock.patch.object(auto_model, 'resolve_model_choice', return_value='family:next'):
            auto_model.play_model_choice('auto', lambda key: key, ctx=_Ctx(), field='model_select')
        self.assertEqual([], replaced)
        # Un select que le lancement ne tranche pas se tire à l'appel, comme avant.
        with mock.patch.object(auto_model, 'resolve_model_choice', return_value='family:call'):
            self.assertEqual('family:call', auto_model.launch_model_choice(
                'auto', ctx=_Ctx(), field='other_select'))
