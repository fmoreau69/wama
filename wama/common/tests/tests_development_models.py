"""
Le bridage « niveau développement » (2026-09-22, décision de Fabien après un test réel où le 4b
sans réflexion inventait des jumelles) — un seul domicile, `development_models`, lu par
l'assistant et par les rôles wama-dev-ai.

⚠ CE QUE CES GARDES PROTÈGENT :
  1. la règle est une MESURE (score coding du banc ≥ plancher) plus une déclaration explicite
     pour l'unique modèle non mesuré ; un petit modèle n'est jamais de niveau dev ;
  2. un choix manuel sous le plancher est REFUSÉ en le disant (remplacé jusqu'au 2026-12-24),
     un choix au niveau est respecté ;
  3. les distants SOUVERAINS entrent au tirage dev dès « cloud si saturé », les tiers non ;
  4. en domaine dev l'assistant demande la réflexion et étiquette le tour « · dev » ; charger la
     compétence dev en cours de tour fait basculer la SUITE du tour ; le fil s'en souvient ;
  5. sans modèle de niveau dev : REFUS lisible, jamais un repli silencieux.
"""
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase

from wama.common.services import assistant_engine, development_models as dm
from wama.model_manager.models import AIModel

USAGE = {'input_tokens': 0, 'output_tokens': 0}


def _model(key, coding=None, execution='local', source='ollama', downloaded=True, vram=8.0):
    meta = {'family_scores': {'coding': coding}} if coding is not None else {}
    return AIModel.objects.create(model_key=key, name=key, model_type='llm', source=source,
                                  execution=execution, is_downloaded=downloaded, vram_gb=vram,
                                  capabilities={'completion': True}, benchmark_meta=meta)


class DevelopmentGradeTest(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user('dev_grade', password='x')
        self.small = _model('ollama:small:4b', coding=22.6, vram=3.4)
        self.big = _model('ollama:big:8b', coding=58.2, vram=17.0)
        vram = mock.patch('wama.model_manager.services.model_selector.get_free_vram_gb',
                          return_value=24.0)
        vram.start()
        self.addCleanup(vram.stop)

    def test_the_floor_is_a_measure_and_the_unscored_exception_is_declared(self):
        self.assertTrue(dm.is_development_grade(self.big))
        self.assertFalse(dm.is_development_grade(self.small))
        unscored = _model('albert:gpt-oss-120b', execution='cloud', source='albert', downloaded=False, vram=0)
        other_unscored = _model('albert:mystery', execution='cloud', source='albert', downloaded=False, vram=0)
        self.assertTrue(dm.is_development_grade(unscored))
        self.assertFalse(dm.is_development_grade(other_unscored))
        # 2026-12-25 (Fabien : « + qwen4 en local ») : a model admitted by DECISION is, whatever its
        # rank — the only note read for qwen4 ranks it 15.1 in AA's frontier population.
        declared = _model('ollama:qwen4:latest', vram=36.0)
        ranked_low = _model('ollama:other:35b', vram=20.0)
        self.assertTrue(dm.is_development_grade(declared, rank=15.1, floor=74))
        self.assertFalse(dm.is_development_grade(ranked_low, rank=15.1, floor=74))
        # Fabien's written decision stands before any measure, a fresh coding score under the floor
        # included : two fresh reviews read it both ways, the question is his (WAMA_LLM.md).
        declared.benchmark_meta = {'family_scores': {'coding': dm.DEV_CODING_FLOOR - 10}}
        self.assertTrue(dm.is_development_grade(declared, rank=15.1, floor=74))

    def test_without_an_account_the_development_draw_opens_the_shared_instance_keys(self):
        """2026-12-25 (Fabien : « aligne aussi les rôles de développement ») : a role launched without
        an account (command line, scheduled task) drew the local models only. It opens what the
        SHARED instance keys open (ILaaS), like the system's draw ; a key kept by the instance alone
        opens nothing, and a visitor gets nothing."""
        from django.contrib.auth.models import AnonymousUser

        from wama.accounts.models import InstanceApiKey
        remote = _model('ilaas:qwen-3.8-27b', coding=58.0, execution='cloud', source='ilaas',
                        downloaded=False, vram=0)
        with mock.patch('wama.common.utils.secret_crypto.storage_available', return_value=True):
            InstanceApiKey.objects.create(source='ilaas', api_key='k', shared=True,
                                          open_models=[remote.model_key])
            InstanceApiKey.objects.create(source='albert', api_key='k',
                                          open_models=['albert:gpt-oss-120b'])
        self.assertEqual({remote.model_key}, dm.dev_cloud_keys(None))
        self.assertIn(remote.model_key, dm.development_candidates(None))
        self.assertEqual(set(), dm.dev_cloud_keys(AnonymousUser()))
        # A role launched FOR an account that is no longer active : never the system's keys in its stead.
        with mock.patch.dict('os.environ', {dm.ROLE_USER_ENV: '999999'}):
            self.assertIsNone(dm.role_user())
            self.assertEqual(set(), dm.dev_cloud_keys(dm.role_user()))
        InstanceApiKey.objects.filter(source='ilaas').update(shared=False)
        self.assertEqual(set(), dm.dev_cloud_keys(None), 'an unshared key opens nothing')

    def test_a_manual_choice_below_the_floor_is_refused_and_one_at_the_floor_is_kept(self):
        """2026-12-24 (Fabien, option a) : a choice below the floor is never replaced by another
        model — None, and the refusal names it and the models that have the level."""
        self.assertIsNone(dm.development_model(self.user, requested='ollama:small:4b'))
        refusal = dm.development_refusal(self.user, requested='ollama:small:4b')
        self.assertIn('ollama:small:4b', refusal)
        self.assertIn('ollama:big:8b', refusal)
        self.assertIn("n'a pas le niveau", refusal)
        # The TRUE reason : a choice that has the level but cannot be launched (not installed) is
        # refused, and not said to be below the floor.
        _model('ollama:absent:70b', coding=80.0, downloaded=False, vram=40.0)
        self.assertIsNone(dm.development_model(self.user, requested='ollama:absent:70b'))
        absent = dm.development_refusal(self.user, requested='ollama:absent:70b')
        self.assertIn('lançable', absent)
        self.assertNotIn("n'a pas le niveau", absent)
        self.assertEqual('ollama:big:8b', dm.development_model(self.user, requested='ollama:big:8b'))
        self.assertEqual('ollama:big:8b', dm.development_model(self.user))

    def test_without_any_development_grade_model_there_is_no_fallback(self):
        self.big.delete()
        self.assertIsNone(dm.development_model(self.user))
        self.assertIn('niveau développement', dm.development_refusal(self.user))

    def test_sovereign_cloud_is_admitted_from_the_saturation_level_but_third_party_is_not(self):
        from wama.accounts.models import UserApiKey
        _model('albert:gpt-oss-120b', execution='cloud', source='albert', downloaded=False, vram=0)
        _model('anthropic:claude-x', coding=90, execution='cloud', source='anthropic', downloaded=False, vram=0)
        self.user.profile.cloud_policy = 'cloud_when_saturated'
        self.user.profile.save()
        with mock.patch('wama.common.utils.secret_crypto.storage_available', return_value=True):
            UserApiKey.objects.create(user=self.user, source='albert', api_key='k',
                                      open_models=['albert:gpt-oss-120b'])
            UserApiKey.objects.create(user=self.user, source='anthropic', api_key='k',
                                      open_models=['anthropic:claude-x'])
        keys = dm.dev_cloud_keys(self.user)
        self.assertIn('albert:gpt-oss-120b', keys)
        self.assertNotIn('anthropic:claude-x', keys)
        self.assertIn('albert:gpt-oss-120b', dm.development_candidates(self.user))
        # Contre-épreuve : « 100 % local » reste 100 % local.
        self.user.profile.cloud_policy = 'local_only'
        self.user.profile.save()
        self.assertEqual(set(), dm.dev_cloud_keys(get_user_model().objects.get(pk=self.user.pk)))

    def test_a_saturated_sovereign_source_leaves_the_development_draw(self):
        """2026-10-20 : les souverains ouverts au tirage dev venaient du choix MANUEL, qui n'écarte
        pas une source saturée — un ILaaS ou un Albert saturé restait tirable par un rôle. La
        saturation est simulée (`unavailable_keys`) : une vraie note s'écrirait dans le cache
        PARTAGÉ, sous un `user:<pk>` qui peut être celui d'un compte réel."""
        from wama.accounts.models import UserApiKey
        _model('albert:gpt-oss-120b', execution='cloud', source='albert', downloaded=False, vram=0)
        self.user.profile.cloud_policy = 'cloud_when_saturated'
        self.user.profile.save()
        with mock.patch('wama.common.utils.secret_crypto.storage_available', return_value=True):
            UserApiKey.objects.create(user=self.user, source='albert', api_key='k',
                                      open_models=['albert:gpt-oss-120b'])
        with mock.patch('wama.common.services.source_quota.unavailable_keys',
                        return_value={'albert:gpt-oss-120b': 'saturé'}) as busy:
            keys = dm.dev_cloud_keys(self.user)
        self.assertNotIn('albert:gpt-oss-120b', keys)
        busy.assert_called_once()
        self.assertEqual('user:%d' % self.user.pk, busy.call_args.args[1]('albert'),
                         'la portée est la clé de l’utilisateur, qu’il a posée')


def _ranked(key, rank, value, scale='arena_elo_text', coding=None, stale=None, vram=8.0):
    """Une ligne telle que la synchro l'écrit : son échelle, sa valeur, son rang centile — et, pour
    une note qu'aucune source ne confirme plus, son sous-indice v4 marqué périmé."""
    model = _model(key, coding=coding, vram=vram)
    model.benchmark_index = value
    model.benchmark_meta = {**model.benchmark_meta, 'scale': scale, 'percentile_rank': rank,
                            'scales': [{'scale': scale, 'value': value, 'percentile_rank': rank}],
                            **({'stale_since': stale} if stale else {})}
    model.save(update_fields=['benchmark_index', 'benchmark_meta'])
    return model


class DevelopmentLevelReadsALivingMeasureTest(TestCase):
    """2026-11-08 (question de Fabien : « pourquoi ce n'est pas qwen3.8 ou gemma 31b qui sont
    appelés ? »). AA v5 ne publie plus `coding` : le plancher ne voyait plus que la note v4
    PÉRIMÉE de qwen-3.6 (41,9), qui l'emportait seule ; qwen3.8 et gemma-4-31b, notés frais par
    l'Arena, restaient dehors. Lignes reprises du catalogue mesuré ce jour-là."""

    def setUp(self):
        self.user = get_user_model().objects.create_user('dev_living', password='x')
        self.gemma = _ranked('ollama:gemma-31b', 79.5, 1443.0)
        self.qwen38 = _ranked('ollama:qwen3.8', 75.5, 1438.0)
        self.stale = _ranked('ollama:qwen3.6', 58.1, 37.0, scale='aa_intelligence_index',
                             coding=41.9, stale='2026-11-02')
        self.small = _ranked('ollama:gemma-12b', 50.2, 25.0, scale='aa_intelligence_index',
                             coding=31.0, stale='2026-11-02')
        self.weak = _ranked('ollama:llama-8b', 16.2, 1193.0)
        vram = mock.patch('wama.model_manager.services.model_selector.get_free_vram_gb',
                          return_value=24.0)
        vram.start()
        self.addCleanup(vram.stop)

    def test_a_fresh_rank_admits_and_a_low_one_excludes(self):
        """Depuis le 2026-12-06 (décision de Fabien), la note RETIRÉE de qwen-3.6 (58,1ᵉ centile
        d'AA v4) ne l'admet plus : une note retirée ne compte que par son pont."""
        self.assertEqual({'ollama:gemma-31b', 'ollama:qwen3.8'},
                         set(dm.development_candidates(self.user)))

    def test_a_retired_note_admits_through_its_bridge_only(self):
        # The bridge's rank sits above the general rule (74 since 2026-12-25 ; it was 60 under 55).
        from wama.model_manager.services.benchmark_sync import BRIDGED_KEY
        self.stale.benchmark_meta = {**self.stale.benchmark_meta, BRIDGED_KEY: {
            'scale': 'aa_intelligence_index_v5', 'value': 30.0, 'direction': 'higher',
            'percentile_rank': 80.0, 'population': 138, 'estimated': True}}
        self.stale.save(update_fields=['benchmark_meta'])
        self.assertIn('ollama:qwen3.6', dm.development_candidates(self.user))

    def test_the_draw_takes_the_best_living_measure_not_the_lone_stale_note(self):
        self.assertEqual('ollama:gemma-31b', dm.development_model(self.user))

    def test_a_fresh_coding_score_still_decides_alone(self):
        fresh = _ranked('ollama:fresh-coder', 20.0, 30.0, scale='aa_intelligence_index', coding=45.0)
        self.assertTrue(dm.is_development_grade(fresh, rank=20.0))
        self.assertFalse(dm.is_development_grade(self.small, rank=None))

    def test_without_the_stale_mark_the_coding_note_decides_again(self):
        """Contre-épreuve : c'est la marque de péremption qui rend la main aux mesures fraîches.
        Depuis le 2026-11-10, une note coding SEULE ne décide plus de toute façon — un étage classe
        s'il compare (`model_selector._quality_scalars`) ; la contre-épreuve oppose donc deux notes
        de la même échelle, dont la périmée."""
        _ranked('ollama:coder-b', 60.0, 30.0, scale='aa_intelligence_index', coding=40.5)
        self.assertEqual('ollama:gemma-31b', dm.development_model(self.user))
        self.stale.benchmark_meta = {k: v for k, v in self.stale.benchmark_meta.items()
                                     if k != 'stale_since'}
        self.stale.save(update_fields=['benchmark_meta'])
        self.assertEqual('ollama:qwen3.6', dm.development_model(self.user))


def _scaled(key, *scales, execution='local', source='ollama'):
    """Une ligne notée sur plusieurs échelles : `scales` = (échelle, valeur, rang, population)."""
    model = _model(key, execution=execution, source=source, downloaded=execution == 'local',
                   vram=8.0 if execution == 'local' else 0)
    model.benchmark_index = scales[0][1]
    model.benchmark_meta = {'scale': scales[0][0], 'percentile_rank': scales[0][2],
                            'scales': [{'scale': s, 'value': v, 'percentile_rank': r,
                                        'population': n} for s, v, r, n in scales]}
    model.save(update_fields=['benchmark_index', 'benchmark_meta'])
    return model


class AnOutageDoesNotChangeTheRankTest(TestCase):
    """2026-11-09 (rôle `backend` d'ACE-Step, Albert injoignable) : le rang d'admission se lisait
    sur le lot DISPONIBLE. Sans Albert, l'échelle la plus partagée du lot basculait de l'Arena vers
    AA v5 — et qwen3.8 LOCAL, 75ᵉ centile à l'Arena, 18ᵉ chez AA v5, sortait du niveau dev. La
    population du rang est tout ce que le compte PEUT lancer ; la panne n'écarte qu'au tirage."""

    V5, ARENA = 'aa_intelligence_index_v5', 'arena_elo_text'

    def setUp(self):
        from wama.accounts.models import UserApiKey
        self.user = get_user_model().objects.create_user('dev_outage', password='x')
        self.user.profile.cloud_policy = 'cloud_when_saturated'
        self.user.profile.save()
        _scaled('ollama:qwen3.8', (self.V5, 15.7, 18.1, 94), (self.ARENA, 1437.0, 75.2, 302))
        _scaled('ollama:gemma-12b', (self.V5, 10.0, 9.0, 94))
        _scaled('ollama:mini', (self.V5, 5.0, 4.0, 94))
        albert = {'albert:gemma-4-31b-it': ((self.V5, 4.4, 2.1, 94), (self.ARENA, 1442.0, 77.8, 302)),
                  'albert:deepseek-v4': ((self.ARENA, 1431.0, 72.2, 302),),
                  'albert:mistral-small': ((self.ARENA, 1338.0, 40.1, 302),),
                  'albert:other': ((self.ARENA, 1400.0, 60.0, 302),)}
        for key, scales in albert.items():
            _scaled(key, *scales, execution='cloud', source='albert')
        with mock.patch('wama.common.utils.secret_crypto.storage_available', return_value=True):
            UserApiKey.objects.create(user=self.user, source='albert', api_key='k',
                                      open_models=list(albert))
        vram = mock.patch('wama.model_manager.services.model_selector.get_free_vram_gb',
                          return_value=24.0)
        vram.start()
        self.addCleanup(vram.stop)

    def test_the_local_model_stays_development_grade_while_albert_is_down(self):
        self.assertIn('ollama:qwen3.8', dm.development_candidates(self.user))
        down = lambda keys, scope: {k: 'panne' for k in keys if k.startswith('albert:')}
        with mock.patch('wama.common.services.source_quota.unavailable_keys', side_effect=down):
            candidates = dm.development_candidates(self.user)
            drawn = dm.development_model(self.user)
        self.assertEqual(['ollama:qwen3.8'], candidates, 'Albert out, the local qwen3.8 in')
        self.assertEqual('ollama:qwen3.8', drawn)


class AdmissionReadsTheWidestPopulationTest(TestCase):
    """2026-12-06, mesuré sur le catalogue : AA v5 notait 7 modèles du parc contre 6 pour l'Arena.
    Le rang d'admission se lisait dans l'échelle la plus PARTAGÉE, donc dans les 138 modèles d'AA
    v5, surtout frontière — gemma-4-31b au 2ᵉ centile, qwen3.8 au 17ᵉ : seuls deepseek et gpt-oss
    restaient de niveau développement, et un compte sans distant n'en avait AUCUN. Un seuil ne
    compare pas deux modèles : chacun se lit dans sa population la plus LARGE (l'Arena, 310)."""

    V5, ARENA = 'aa_intelligence_index_v5', 'arena_elo_text'

    def setUp(self):
        self.user = get_user_model().objects.create_user('dev_widest', password='x')
        self.qwen38 = _scaled('ollama:qwen3.8', (self.V5, 16.0, 17.4, 138), (self.ARENA, 1437.7, 75.2, 310))
        self.gemma31 = _scaled('ollama:gemma-31b', (self.V5, 4.0, 2.2, 138), (self.ARENA, 1442.9, 78.7, 310))
        _scaled('ollama:gemma-12b', (self.V5, 5.0, 4.3, 138))
        _scaled('ollama:gemma-e4b', (self.V5, 5.0, 4.3, 138))
        _scaled('ollama:mistral-small', (self.V5, 4.0, 2.2, 138))
        _scaled('ollama:llama-8b', (self.ARENA, 1200.0, 15.8, 310))
        vram = mock.patch('wama.model_manager.services.model_selector.get_free_vram_gb',
                          return_value=24.0)
        vram.start()
        self.addCleanup(vram.stop)

    def test_each_model_is_admitted_on_its_widest_population(self):
        self.assertEqual({'ollama:qwen3.8', 'ollama:gemma-31b'}, set(dm.development_candidates(self.user)))

    def test_the_draw_still_compares_on_the_most_shared_scale(self):
        """Contre-épreuve : COMPARER deux modèles reste l'affaire de l'échelle la plus partagée."""
        from wama.model_manager.models import AIModel
        from wama.model_manager.services.benchmark_sync import shared_percentile_values
        pool = list(AIModel.objects.filter(model_key__in=['ollama:qwen3.8', 'ollama:gemma-31b',
                                                          'ollama:gemma-12b', 'ollama:gemma-e4b',
                                                          'ollama:mistral-small', 'ollama:llama-8b']))
        ranks = shared_percentile_values(pool)
        qwen = next(m for m in pool if m.model_key == 'ollama:qwen3.8')
        self.assertEqual(17.4, ranks[id(qwen)])


class AgentFloorTest(TestCase):
    """Le plancher de l'assistant OUTILLÉ (29/09) : le tirage automatique d'un tour connecté ne
    retient plus un modèle MESURÉ sous `AGENT_CODING_FLOOR` — c'est `qwen3.5:4b` (22,6) qui a
    annoncé sur Discord, trois tours de suite, une anonymisation qu'il n'avait jamais lancée."""

    def setUp(self):
        self.user = get_user_model().objects.create_user('agent_floor', password='x')
        self.small = _model('ollama:small:4b', coding=22.6, vram=3.4)
        self.mid = _model('ollama:mid:12b', coding=31.0, vram=7.6)
        # La carte de la machine ne décide pas du test : le tirage la lit (VRAM libre) et, depuis le
        # 2026-12-21, le lot de l'assistant aussi (`responsive_lot` → `fits_alone`).
        for target, value in (('wama.model_manager.services.model_selector.get_free_vram_gb', 24.0),
                              ('wama.common.services.resource_governor.total_vram_gb', 24.0),
                              ('wama.common.services.resource_governor.card_ceiling_gb', 20.3)):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        from wama.common.utils.user_settings import save_user_app_settings
        # Curseur tout à gauche : la légèreté domine, le petit modèle gagnerait sans plancher.
        save_user_app_settings(self.user, 'assistant', {'model': 'auto', 'quality_intent': 0})

    def test_only_a_measure_below_the_floor_excludes(self):
        self.assertFalse(dm.is_agent_grade(self.small))
        self.assertTrue(dm.is_agent_grade(self.mid))
        unscored = _model('anthropic:frontier', execution='cloud', source='anthropic',
                          downloaded=False, vram=0)
        self.assertTrue(dm.is_agent_grade(unscored))

    def test_a_retired_measure_still_excludes(self):
        """2026-12-06 : une note retirée de son classement ne PROMEUT plus (niveau dev, tirage), mais
        elle EXCLUT encore ici — une mesure ne devient pas bonne parce que son site l'a retirée ;
        sans elle, qwen3.5:4b revenait aux tours outillés."""
        self.small.benchmark_meta = {**self.small.benchmark_meta, 'stale_since': '2026-11-02'}
        self.small.save(update_fields=['benchmark_meta'])
        self.assertFalse(dm.is_agent_grade(self.small))
        self.assertEqual(('ollama', 'mid:12b'), assistant_engine.resolve_turn_model(self.user))

    def test_the_automatic_draw_of_a_connected_turn_skips_the_model_below_the_floor(self):
        self.assertEqual(('ollama', 'mid:12b'), assistant_engine.resolve_turn_model(self.user))

    def test_without_the_floor_the_same_draw_takes_the_small_model(self):
        """Contre-épreuve : c'est bien le plancher qui déplace le tirage, pas le curseur."""
        with mock.patch.object(dm, 'agent_candidates', return_value=[]):
            self.assertEqual(('ollama', 'small:4b'), assistant_engine.resolve_turn_model(self.user))

    def test_a_manual_choice_below_the_floor_is_respected(self):
        from wama.common.utils.user_settings import save_user_app_settings
        save_user_app_settings(self.user, 'assistant', {'model': 'ollama:small:4b'})
        self.assertEqual(('ollama', 'small:4b'), assistant_engine.resolve_turn_model(self.user))

    def test_escalation_goes_only_to_a_stronger_model(self):
        big = _model('ollama:big:8b', coding=58.2, vram=17.0)
        self.assertEqual(big.model_key, dm.escalation_model(self.user, 'ollama:small:4b'))
        self.assertEqual(big.model_key, dm.escalation_model(self.user, 'ollama:mid:12b'))
        # Le plus fort qui invente n'a personne au-dessus de lui : pas de reprise « latérale ».
        self.assertIsNone(dm.escalation_model(self.user, 'ollama:big:8b'))


class AssistantRespondsWithoutWaitingTest(TestCase):
    """`responsive_lot` (decisions of Fabien, 2026-10-14 and 2026-12-21): the assistant is not a task
    — an admitted remote or an already RESIDENT local before any local to load, and never a local
    that overflows the card. Measured on 2026-12-21: at cursor 100 the budget stopped bounding the
    draw and `ollama:qwen4:latest` (36 GB on a 24 GB card) won; two turns died on 180 s of silence."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = get_user_model().objects.create_user('responsive_lot', password='x')
        self.huge = _model('ollama:huge:56b', coding=80.0, vram=36.0)
        self.mid = _model('ollama:mid:12b', coding=31.0, vram=7.6)
        self.remote = _model('albert:chat', coding=50.0, execution='cloud', source='albert',
                             downloaded=False, vram=0)
        # The card as measured on 2026-11-05 (`card_ceiling_gb`): 23.99 GB, 20.3 at best once WAMA
        # has unloaded — what the desktop and the CUDA contexts hold is never released.
        for target, value in (('wama.common.services.resource_governor.total_vram_gb', 24.0),
                              ('wama.common.services.resource_governor.card_ceiling_gb', 20.3),
                              ('wama.common.services.resource_governor.resident_models', {}),
                              ('wama.model_manager.services.model_selector.get_free_vram_gb', 24.0)):
            patcher = mock.patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        from wama.common.utils.user_settings import save_user_app_settings
        save_user_app_settings(self.user, 'assistant', {'model': 'auto', 'quality_intent': 100})

    def _lot(self, cloud=(), saturation=()):
        lot = [self.huge.model_key, self.mid.model_key, self.remote.model_key]
        return dm.responsive_lot(lot, set(cloud), set(saturation))

    def test_an_admitted_remote_comes_before_any_local_to_load(self):
        self.assertEqual([self.remote.model_key], self._lot(cloud={self.remote.model_key}))

    def test_a_resident_local_stays_beside_the_remotes(self):
        with mock.patch('wama.common.services.resource_governor.resident_models',
                        return_value={self.mid.model_key: 7.6}):
            self.assertEqual([self.mid.model_key, self.remote.model_key],
                             self._lot(cloud={self.remote.model_key}))

    def test_without_remote_nor_resident_a_local_larger_than_the_card_is_set_aside(self):
        self.assertEqual([self.mid.model_key], dm.responsive_lot(
            [self.huge.model_key, self.mid.model_key], set(), set()))

    def test_a_local_that_fits_the_card_total_but_not_its_ceiling_is_set_aside(self):
        """Relecture du 2026-12-21: the first version compared to the card's TOTAL. Muse Glimmer 1.5
        (23 GB) passed 23 ≤ 24 — it does not fit the 20.3 GB the card can free (`fits_alone`)."""
        almost = _model('ollama:almost:30b', coding=60.0, vram=23.0)
        self.assertEqual([self.mid.model_key], dm.responsive_lot(
            [almost.model_key, self.mid.model_key], set(), set()))

    def test_a_local_whose_need_is_unknown_does_not_count_as_fitting(self):
        unknown = _model('ollama:unknown:30b', coding=60.0, vram=0)
        with mock.patch('wama.common.utils.task_skeleton.model_vram_need',
                        side_effect=lambda key: None if key == unknown.model_key else 7.6), \
                mock.patch('wama.common.utils.auto_model.vram_needed_gb',
                           side_effect=lambda key: None if key == unknown.model_key else 7.6):
            self.assertEqual([self.mid.model_key], dm.responsive_lot(
                [unknown.model_key, self.mid.model_key], set(), set()))

    def test_a_local_its_server_already_holds_has_nothing_to_wait_for(self):
        """Second look of 2026-12-21 (draw photo): `model_vram_need` also says None when the process
        that serves the model already holds it — « rien à attendre ». gemma4:12b, held by Ollama,
        left the lot of a « 100 % local » account until the two Nones were told apart."""
        with mock.patch('wama.common.utils.task_skeleton.model_vram_need',
                        side_effect=lambda key: None if key == self.mid.model_key else 36.0):
            self.assertEqual([self.mid.model_key], dm.responsive_lot(
                [self.huge.model_key, self.mid.model_key], set(), set()))

    def test_when_every_local_is_down_the_lot_received_is_kept(self):
        """Relecture du 2026-12-21: a lot whose locals were all noted down came back EMPTY, and an
        empty lot makes an unbounded draw (`resolve_turn_model`)."""
        import httpx
        for name in ('huge:56b', 'mid:12b'):
            assistant_engine._note_local_outage(httpx.ReadTimeout('silence'), name)
        lot = [self.huge.model_key, self.mid.model_key]
        self.assertEqual(lot, dm.responsive_lot(lot, set(), set()))

    def test_remotes_opened_on_saturation_stay_for_the_relief(self):
        with mock.patch('wama.common.services.resource_governor.resident_models',
                        return_value={self.mid.model_key: 7.6}):
            self.assertEqual([self.mid.model_key, self.remote.model_key],
                             self._lot(saturation={self.remote.model_key}))

    def test_nothing_that_fits_keeps_the_lot_rather_than_an_unbounded_draw(self):
        self.assertEqual([self.huge.model_key],
                         dm.responsive_lot([self.huge.model_key], set(), set()))

    def test_a_local_noted_down_leaves_the_lot(self):
        import httpx
        assistant_engine._note_local_outage(httpx.ReadTimeout('silence'), 'mid:12b')
        self.assertEqual([self.huge.model_key], dm.responsive_lot(
            [self.huge.model_key, self.mid.model_key], set(), set()))

    def test_the_turn_at_cursor_100_no_longer_draws_the_model_that_overflows_the_card(self):
        """End to end, through `resolve_turn_model`: the measured case of 2026-12-21, profile
        « 100 % local » here (no remote admitted) so that only the card bounds the lot."""
        self.assertEqual(('ollama', 'mid:12b'), assistant_engine.resolve_turn_model(self.user))

    def test_the_turn_takes_the_admitted_remote_over_the_stronger_local(self):
        with mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                        return_value={self.remote.model_key}):
            self.assertEqual(('albert', 'chat'), assistant_engine.resolve_turn_model(self.user))

    def test_the_turn_keeps_the_model_it_drew_while_it_stays_admissible(self):
        """2026-12-24 (Fabien : « c'est surtout là que les modèles doivent rester les mêmes pour des
        questions de performance et rapidité de réponse ») — the measured case : qwen3.8 (20.02 GB)
        entered or left the assistant's lot as the card could free 22 GB or less, and the turns
        alternated. Drawn while the card dipped, the lighter model is KEPT once the stronger one
        fits again ; noted down, it leaves and the turn draws again."""
        strong = _model('ollama:strong:27b', coding=60.0, vram=19.0)
        ceiling = 'wama.common.services.resource_governor.card_ceiling_gb'
        with mock.patch(ceiling, return_value=18.0):
            self.assertEqual(('ollama', 'mid:12b'),
                             assistant_engine.resolve_turn_model(self.user, domain='dev'))
        self.assertIn(strong.model_key, dm.responsive_lot(
            [strong.model_key, self.mid.model_key], set(), set()), 'the stronger one fits again')
        report = {}
        self.assertEqual(('ollama', 'mid:12b'),
                         assistant_engine.resolve_turn_model(self.user, domain='dev', report=report))
        self.assertEqual(self.mid.model_key, report.get('kept'))
        import httpx
        assistant_engine._note_local_outage(httpx.ReadTimeout('silence'), 'mid:12b')
        self.assertEqual(('ollama', 'strong:27b'),
                         assistant_engine.resolve_turn_model(self.user, domain='dev'))

    def test_a_turn_without_account_reads_the_same_lot_and_keeps_its_model(self):
        """2026-12-25 (Fabien : « aligne aussi le tirage du tour système ») : the SYSTEM's turn
        (`user=None`) skipped `agent_draw` — at cursor 100 its draw was unbounded and took the local
        that overflows the card, and it kept nothing. It reads the same lot now, and keeps its model
        under its own key."""
        report = {}
        self.assertEqual(('ollama', 'mid:12b'),
                         assistant_engine.resolve_turn_model(None, quality_intent=100))
        self.assertEqual(('ollama', 'mid:12b'),
                         assistant_engine.resolve_turn_model(None, quality_intent=100, report=report))
        self.assertEqual(self.mid.model_key, report.get('kept'))
        self.assertIn(':system:', assistant_engine._kept_turn_key(None, '', 100))
        from django.contrib.auth.models import AnonymousUser
        self.assertNotIn(':system:', assistant_engine._kept_turn_key(AnonymousUser(), '', 100))

    def test_a_new_cursor_draws_again(self):
        """Moving the cursor asks for another model : the kept one is per cursor."""
        from wama.common.utils.user_settings import save_user_app_settings
        strong = _model('ollama:strong:27b', coding=60.0, vram=19.0)
        with mock.patch('wama.common.services.resource_governor.card_ceiling_gb', return_value=18.0):
            self.assertEqual(('ollama', 'mid:12b'),
                             assistant_engine.resolve_turn_model(self.user, domain='dev'))
        save_user_app_settings(self.user, 'assistant', {'model': 'auto', 'quality_intent': 85})
        self.assertEqual(('ollama', strong.model_key.split(':', 1)[1]),
                         assistant_engine.resolve_turn_model(self.user, domain='dev'))


class ModelLevelThresholdTest(TestCase):
    """2026-12-14 (Fabien : « régler un seuil de qualité pour avoir un meilleur modèle ») : les
    planchers de RANG sont des seuils du registre des limites (`assistant_rank_floor`,
    `development_rank_floor`), réglables pour tous, un rôle, une entité, un projet ou un compte.
    Mesuré ce jour-là : sans note coding fraîche, le plancher outillé laissait entrer gemma4:e4b et
    translategemma:12b, et la reprise d'un tour inventé ne comparait plus rien. Rangs du catalogue."""

    V5, ARENA = 'aa_intelligence_index_v5', 'arena_elo_text'

    def setUp(self):
        self.user = get_user_model().objects.create_user('level_threshold', password='x')
        _scaled('ollama:qwen3.8', (self.V5, 16.0, 17.4, 138), (self.ARENA, 1437.7, 75.2, 310))
        _scaled('ollama:gemma-31b', (self.V5, 4.0, 2.2, 138), (self.ARENA, 1442.9, 78.7, 310))
        _scaled('ollama:gemma-12b', (self.V5, 5.0, 3.9, 138))
        _scaled('ollama:gemma-e4b', (self.V5, 5.0, 3.9, 138))
        _model('ollama:translategemma:12b')
        _model('ollama:small:4b', coding=22.6, vram=3.4)
        vram = mock.patch('wama.model_manager.services.model_selector.get_free_vram_gb',
                          return_value=24.0)
        vram.start()
        self.addCleanup(vram.stop)

    def _rule(self, key, value):
        from wama.accounts import limits
        limits.set_rule(None, 'user', self.user.pk, key, value)

    def test_without_a_threshold_the_tool_lot_is_unchanged_and_a_posed_one_keeps_the_ranked(self):
        from wama.accounts.limits import ASSISTANT_RANK_FLOOR
        everyone = {'ollama:qwen3.8', 'ollama:gemma-31b', 'ollama:gemma-12b', 'ollama:gemma-e4b',
                    'ollama:translategemma:12b'}
        self.assertEqual(everyone, set(dm.agent_candidates(self.user)), 'a coding note < 30 only')
        self._rule(ASSISTANT_RANK_FLOOR, 50)
        self.assertEqual({'ollama:qwen3.8', 'ollama:gemma-31b'}, set(dm.agent_candidates(self.user)))
        self._rule(ASSISTANT_RANK_FLOOR, 0)
        self.assertEqual(everyone, set(dm.agent_candidates(self.user)), '0 = without threshold')

    def test_the_instance_setting_is_the_general_threshold(self):
        from django.test import override_settings
        with override_settings(WAMA_ASSISTANT_RANK_FLOOR=77):
            self.assertEqual(['ollama:gemma-31b'], dm.agent_candidates(self.user))

    def test_a_threshold_drives_the_automatic_draw_of_a_connected_turn(self):
        from wama.accounts.limits import ASSISTANT_RANK_FLOOR
        from wama.common.utils.user_settings import save_user_app_settings
        # Curseur tout à gauche et un petit modèle LÉGER : sans seuil, la légèreté le ferait tirer.
        AIModel.objects.filter(model_key='ollama:gemma-e4b').update(vram_gb=3.4)
        save_user_app_settings(self.user, 'assistant', {'model': 'auto', 'quality_intent': 0})
        self.assertEqual(('ollama', 'gemma-e4b'), assistant_engine.resolve_turn_model(self.user))
        self._rule(ASSISTANT_RANK_FLOOR, 50)
        provider, model = assistant_engine.resolve_turn_model(self.user)
        self.assertIn(f'{provider}:{model}', {'ollama:qwen3.8', 'ollama:gemma-31b'})

    def test_the_escalation_compares_ranks_when_no_coding_note_is_left(self):
        self.assertIn(dm.escalation_model(self.user, 'ollama:gemma-12b'),
                      {'ollama:qwen3.8', 'ollama:gemma-31b'})
        self.assertEqual('ollama:gemma-31b', dm.escalation_model(self.user, 'ollama:qwen3.8'))
        self.assertIsNone(dm.escalation_model(self.user, 'ollama:gemma-31b'))

    def test_the_development_level_reads_its_threshold_for_the_account(self):
        from wama.accounts.limits import DEVELOPMENT_RANK_FLOOR
        # 2026-12-25 (Fabien : « gemma-4-31b ou qwen3.8 minimum ») : the general rule is 74 — a model
        # ranked just below qwen3.8 (DeepSeek V4 Flash, 71.7 measured that day) leaves the level.
        _scaled('ollama:flash', (self.ARENA, 1430.0, 71.7, 310))
        self.assertEqual({'ollama:qwen3.8', 'ollama:gemma-31b'},
                         set(dm.development_candidates(self.user)), 'general rule: 74')
        self._rule(DEVELOPMENT_RANK_FLOOR, 77)
        self.assertEqual(['ollama:gemma-31b'], dm.development_candidates(self.user))
        self.assertIn('77 sur 100', dm.development_refusal(self.user))

    def test_the_nightly_test_account_opens_the_instance_cloud_and_its_threshold_once(self):
        from wama.accounts.limits import ASSISTANT_RANK_FLOOR, effective
        from wama.accounts.models import UsageLimit
        from wama.common.services.nightly_tests import TEST_ASSISTANT_RANK_FLOOR, get_test_user
        account = get_test_user()
        self.assertEqual(('cloud_allowed', 'sovereign'),
                         (account.profile.cloud_policy, account.profile.cloud_hosting_max))
        self.assertEqual(TEST_ASSISTANT_RANK_FLOOR, effective(account, ASSISTANT_RANK_FLOOR))
        UsageLimit.objects.filter(subject_id=account.pk, key=ASSISTANT_RANK_FLOOR).update(value=0)
        get_test_user()
        self.assertEqual(0, effective(account, ASSISTANT_RANK_FLOOR), 'a value set on the page is kept')


class DevelopmentRoleModelTest(TestCase):
    """Le bridage vaut AUSSI pour les rôles wama-dev-ai — « de façon globale à wama-dev-ai, pas
    seulement l'assistant » (Fabien, 22/09).

    ⚠ CE LIVRABLE EST RESTÉ NON GARDÉ JUSQU'À LA CLÔTURE DU 26/09, et c'est exactement le profil
    de défaut que le rituel demande de couvrir en priorité : il ne se voit pas à l'exécution
    locale. Un rôle lancé sans modèle de niveau développement doit S'ARRÊTER en le disant ; s'il
    retombe sur la chaîne de repli de `config.py`, il rend une proposition plausible et fausse,
    et personne ne saura qu'elle vient d'un petit modèle.

    Le dossier `wama-dev-ai` porte un TIRET, donc aucun `import` ne peut l'atteindre (règle de
    nommage d'`AGENTS.md`). On charge le module PAR CHEMIN plutôt que de renoncer à la garde.
    """

    @staticmethod
    def _role_utils():
        import importlib.util
        from pathlib import Path

        from django.conf import settings
        path = Path(settings.BASE_DIR) / 'wama-dev-ai' / 'role_utils.py'
        spec = importlib.util.spec_from_file_location('wama_dev_ai_role_utils', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def setUp(self):
        self.small = _model('ollama:small:4b', coding=22.6, vram=3.4)
        self.big = _model('ollama:big:8b', coding=58.2, vram=17.0)
        vram = mock.patch('wama.model_manager.services.model_selector.get_free_vram_gb',
                          return_value=24.0)
        vram.start()
        self.addCleanup(vram.stop)

    def test_a_local_role_takes_the_development_model_and_never_the_fallback_chain(self):
        import sys
        chain = mock.Mock(side_effect=AssertionError("la chaîne de config.py ne doit pas servir"))
        with mock.patch.dict(sys.modules, {'config': mock.Mock(select_model_for_role=chain)}):
            self.assertEqual('big:8b', self._role_utils().resolve_model('ollama', 'codegen'))
        chain.assert_not_called()

    def test_an_explicit_model_is_kept_at_the_level_and_refused_below_it(self):
        """2026-12-24 (Fabien : plancher strict, option a) : a model NAMED on the command line
        passes the same floor as the draw. It was passed through untouched (« le bridage porte sur
        le TIRAGE »), so a role launched by hand on a small model escaped the level. Never replaced :
        kept when it has the level (the counter-proof — « always returns the drawn model » would
        fail here), refused with the reason below it."""
        role_utils = self._role_utils()
        self.assertEqual('big:8b', role_utils.resolve_model('ollama', 'codegen', model='big:8b'))
        with self.assertRaises(RuntimeError) as refused:
            role_utils.resolve_model('ollama', 'codegen', model='small:4b')
        self.assertIn('ollama:small:4b', str(refused.exception))
        self.assertIn('ollama:big:8b', str(refused.exception))
        # A role launched to MEASURE the named model (the code bench) is not held by the floor :
        # it would forbid ever measuring what has no score yet.
        from wama.common.services.development_models import ROLE_MEASURES_ENV
        with mock.patch.dict('os.environ', {ROLE_MEASURES_ENV: '1'}):
            self.assertEqual('small:4b', role_utils.resolve_model('ollama', 'codegen', model='small:4b'))

    def test_a_role_stops_when_no_development_grade_model_is_available(self):
        self.big.delete()
        with self.assertRaises(RuntimeError) as levee:
            self._role_utils().resolve_model('ollama', 'codegen')
        self.assertIn('niveau développement', str(levee.exception))

    def test_an_unreachable_catalogue_falls_back_to_the_historical_chain(self):
        """Une première installation, sans catalogue, ne doit pas bloquer un rôle : c'est le
        seul cas où la chaîne de `config.py` reste légitime, et le rôle le DIT."""
        import sys
        fallback = mock.Mock(return_value=(None, mock.Mock(ollama_id='de-repli')))
        with mock.patch('wama.common.services.development_models.development_model',
                        side_effect=RuntimeError('catalogue injoignable')), \
             mock.patch.dict(sys.modules, {'config': mock.Mock(select_model_for_role=fallback)}):
            self.assertEqual('de-repli', self._role_utils().resolve_model('ollama', 'codegen'))
        fallback.assert_called_once_with('codegen')


class RoleModelDrawnForTheAccountTest(TestCase):
    """Le modèle d'un rôle lancé par la surface de développement est TIRÉ pour le compte qui le
    lance (2026-10-13), puis passé au rôle — qui ne retire pas.

    Défaut corrigé : le rôle, process détaché, tirait SANS compte (`development_model(None)`) —
    local seulement, profil cloud et clés de l'utilisateur ignorés —, et `provider=albert` prenait
    le modèle par défaut du fournisseur, hors niveau développement. Ces gardes tiennent : le tirage
    est celui du niveau dev pour CE compte ; le rôle reçoit le modèle résolu ; le compte le suit
    dans son process ; un choix sous le niveau est remplacé ET le résultat le dit."""

    def setUp(self):
        from wama.accounts.permissions import set_account_tier
        self.user = get_user_model().objects.create_user('role_draw', password='x')
        set_account_tier(self.user, 'developpeur')
        self.small = _model('ollama:small:4b', coding=22.6, vram=3.4)
        self.big = _model('ollama:big:8b', coding=58.2, vram=17.0)
        vram = mock.patch('wama.model_manager.services.model_selector.get_free_vram_gb',
                          return_value=24.0)
        vram.start()
        self.addCleanup(vram.stop)

    def _launch(self, **kw):
        from wama.common.services import dev_tools
        with mock.patch.object(dev_tools, 'start_job',
                               return_value={'job_id': 'J', 'status': 'running'}) as start:
            job = dev_tools.dev_run_role(self.user, 'librarian', {'dist': 'requests'}, **kw)
        return job, start

    def _open_albert(self):
        from wama.accounts.models import UserApiKey
        _model('albert:gpt-oss-120b', execution='cloud', source='albert', downloaded=False, vram=0)
        self.user.profile.cloud_policy = 'cloud_when_saturated'
        self.user.profile.save()
        with mock.patch('wama.common.utils.secret_crypto.storage_available', return_value=True):
            UserApiKey.objects.create(user=self.user, source='albert', api_key='k',
                                      open_models=['albert:gpt-oss-120b'])

    def test_a_role_on_a_model_receives_its_exact_key_or_is_not_launched(self):
        """2026-12-02 (Voice Isolator, from the assistant) : a role launched on a key written
        loosely started as a background job and failed on its first read, one turn later. The key
        is resolved when ONE installed line matches, the launch says so and carries what is left
        of the route ; otherwise nothing starts and the candidates are named."""
        from wama.common.services import dev_tools
        AIModel.objects.create(model_key='huggingface:Probe/voice-probe', name='voice-probe',
                               model_type='speech', source='huggingface', is_downloaded=True)
        plan = {'remaining': ['backend du moteur validé', 'essai du backend']}
        with mock.patch.object(dev_tools, 'start_job', side_effect=lambda *a, **k: {
                'job_id': 'J', 'status': 'running'}) as start, \
                mock.patch('wama.tool_api.plan_model_integration', return_value=plan):
            job = dev_tools.dev_run_role(self.user, 'backend', {'catalog': 'Probe/voice-probe'})
            exact = dev_tools.dev_run_role(self.user, 'backend',
                                           {'catalog': 'huggingface:Probe/voice-probe'})
            refused = dev_tools.dev_run_role(self.user, 'backend', {'catalog': 'Probe/nothing'})
        argv = start.call_args_list[0].args[2]
        self.assertEqual('huggingface:Probe/voice-probe', argv[argv.index('--catalog') + 1])
        self.assertEqual('huggingface:Probe/voice-probe', job['catalog'])
        self.assertIn('Probe/voice-probe', job['catalog_note'])
        self.assertEqual(plan['remaining'], job['route_remaining'])
        self.assertNotIn('catalog_note', exact)
        self.assertEqual(2, start.call_count, 'an unknown key launches nothing')
        self.assertEqual('unknown_model', refused['error'])
        # The arguments are validated BEFORE a key is read in them : `args` written as a text
        # keeps its readable refusal for these two roles too (a raw AttributeError otherwise).
        with self.assertRaises(dev_tools.DevToolError):
            dev_tools.dev_run_role(self.user, 'backend', 'catalog=Probe/voice-probe')

    def test_the_role_receives_the_model_drawn_for_the_account_and_the_account_follows(self):
        from wama.common.services.development_models import ROLE_USER_ENV
        job, start = self._launch()
        argv = start.call_args.args[2]
        self.assertEqual(['--provider', 'ollama', '--model', 'big:8b'], argv[-4:])
        self.assertEqual(str(self.user.pk), start.call_args.kwargs['env'][ROLE_USER_ENV])
        self.assertEqual('ollama:big:8b', job['model'])
        self.assertNotIn('model_note', job)

    def test_a_choice_below_the_level_is_refused_before_any_launch_and_says_who_has_it(self):
        """2026-12-24 (Fabien : « un modèle choisi reste le même », option a) : the choice was
        REPLACED by the draw and `model_note` said so ; it is now refused, nothing starts, and the
        reason names the models of that level. A choice at the level is launched as is."""
        from wama.common.services import dev_tools
        with mock.patch.object(dev_tools, 'start_job') as start:
            with self.assertRaises(dev_tools.DevToolError) as refused:
                dev_tools.dev_run_role(self.user, 'librarian', {'dist': 'requests'},
                                       model='small:4b')
        start.assert_not_called()
        self.assertIn('ollama:small:4b', str(refused.exception))
        self.assertIn('ollama:big:8b', str(refused.exception))
        job, start = self._launch(model='big:8b')
        self.assertEqual(['--model', 'big:8b'], start.call_args.args[2][-2:])

    def test_a_named_provider_bounds_the_draw_and_its_key_serves(self):
        self._open_albert()
        job, start = self._launch(provider='albert')
        self.assertEqual(['--provider', 'albert', '--model', 'gpt-oss-120b'],
                         start.call_args.args[2][-4:])
        self.assertEqual('albert:gpt-oss-120b', job['model'])

    def test_a_provider_without_a_development_model_is_refused_before_any_launch(self):
        """Contre-épreuve : Albert non ouvert pour ce compte → refus DIT, aucune tâche lancée.
        Avant, le rôle partait sur le modèle par défaut d'Albert avec la clé de l'instance."""
        from wama.common.services import dev_tools
        with mock.patch.object(dev_tools, 'start_job') as start:
            result = dev_tools.call(self.user, 'dev_run_role',
                                    {'role': 'librarian', 'args': {'dist': 'requests'},
                                     'provider': 'albert'})
        start.assert_not_called()
        self.assertIn('« albert »', result['error'])

    def test_a_refused_argument_is_said_before_any_draw(self):
        from wama.common.services import dev_tools
        with mock.patch.object(dev_tools, 'role_model') as draw:
            result = dev_tools.call(self.user, 'dev_run_role',
                                    {'role': 'librarian', 'args': {'dist': '--evil'}})
        draw.assert_not_called()
        self.assertIn('refusée', result['error'])

    def test_the_source_bound_keeps_only_that_provider(self):
        self._open_albert()
        self.assertEqual({'ollama:big:8b', 'albert:gpt-oss-120b'},
                         set(dm.development_candidates(self.user)))
        self.assertEqual(['albert:gpt-oss-120b'], dm.development_candidates(self.user, 'albert'))
        self.assertEqual(['ollama:big:8b'], dm.development_candidates(self.user, 'ollama'))

    def test_the_role_process_finds_its_account_and_only_an_active_one(self):
        from wama.common.services.development_models import ROLE_USER_ENV, role_user
        with mock.patch.dict('os.environ', {ROLE_USER_ENV: str(self.user.pk)}):
            self.assertEqual(self.user, role_user())
            self.user.is_active = False
            self.user.save()
            self.assertIsNone(role_user())
        with mock.patch.dict('os.environ', {ROLE_USER_ENV: 'nobody'}):
            self.assertIsNone(role_user())
        with mock.patch.dict('os.environ', {}, clear=True):
            self.assertIsNone(role_user())

    def test_the_role_cloud_call_carries_the_account(self):
        """Le compte arrive jusqu'à l'appel : SA clé et la garde cloud commune servent
        (`chat_with_source`), plus la clé de l'instance."""
        from wama.common.services.development_models import ROLE_USER_ENV
        role_utils = DevelopmentRoleModelTest._role_utils()
        with mock.patch.dict('os.environ', {ROLE_USER_ENV: str(self.user.pk)}), \
             mock.patch('wama.common.utils.llm_utils.chat_with_source',
                        return_value=('OK', None)) as chat:
            self.assertEqual('OK', role_utils.call_llm('albert', 'gpt-oss-120b', 's', 'm'))
        self.assertEqual(('albert', 'gpt-oss-120b'), chat.call_args.args[:2])
        self.assertEqual(self.user, chat.call_args.kwargs['user'])

    def test_a_refusal_of_the_cloud_guard_stops_the_role_with_its_reason(self):
        from wama.model_manager.services.cloud_models import CloudAccessRefused
        role_utils = DevelopmentRoleModelTest._role_utils()
        with mock.patch('wama.common.utils.llm_utils.chat_with_source',
                        side_effect=CloudAccessRefused('profil « 100 % local »')):
            with self.assertRaises(RuntimeError) as raised:
                role_utils.call_llm('albert', 'gpt-oss-120b', 's', 'm')
        self.assertIn('100 % local', str(raised.exception))

    def test_a_local_role_launched_by_hand_with_an_account_stays_local(self):
        """Le lot du compte contient un distant souverain ; un rôle `--provider ollama` ne doit
        jamais le recevoir (un appel Ollama ne sait pas le servir)."""
        from wama.common.services.development_models import ROLE_USER_ENV
        self._open_albert()
        self.big.delete()
        role_utils = DevelopmentRoleModelTest._role_utils()
        with mock.patch.dict('os.environ', {ROLE_USER_ENV: str(self.user.pk)}):
            with self.assertRaises(RuntimeError):
                role_utils.resolve_model('ollama', 'codegen')


class AssistantDevelopmentBridleLiftedTest(TestCase):
    """Le BRIDAGE de la conversation en domaine dev (22/09) est LEVÉ le 2026-10-12 — décision de
    Fabien, une fois Albert et ILaaS disponibles. Mesuré sur le fil Discord #43 : un seul
    `dev_run_role` faisait passer la conversation d'Albert au modèle local de niveau dev,
    réflexion imposée (2 min 49, puis un délai dépassé). Ces tests gardaient le bridage ; ils
    gardent désormais son ABSENCE. Le niveau dev reste exigé des RÔLES (`DevelopmentRoleModelTest`)."""

    def setUp(self):
        self.user = get_user_model().objects.create_user('dev_bridle', password='x')
        self.small = _model('ollama:small:4b', coding=22.6, vram=3.4)
        self.big = _model('ollama:big:8b', coding=58.2, vram=17.0)
        vram = mock.patch('wama.model_manager.services.model_selector.get_free_vram_gb',
                          return_value=24.0)
        vram.start()
        self.addCleanup(vram.stop)

    def _turn(self, llm, **kw):
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=llm) as call:
            result = assistant_engine.run_assistant_turn(self.user, 'améliore le reader', **kw)
        return result, call

    def test_the_dev_domain_keeps_the_users_model_and_slider(self):
        from wama.common.utils.user_settings import save_user_app_settings
        save_user_app_settings(self.user, 'assistant', {'model': 'ollama:small:4b', 'quality_intent': 15})
        result, call = self._turn(lambda *a, **k: ('ok', USAGE), domain='dev')
        self.assertEqual('small:4b', call.call_args.args[1])
        self.assertIs(False, call.call_args.kwargs['think'])
        self.assertNotIn('· dev', result['model'])

    def test_a_general_turn_is_not_bridled(self):
        from wama.common.utils.user_settings import save_user_app_settings
        save_user_app_settings(self.user, 'assistant', {'model': 'ollama:small:4b', 'quality_intent': 15})
        result, call = self._turn(lambda *a, **k: ('ok', USAGE))
        self.assertEqual('small:4b', call.call_args.args[1])
        self.assertIs(False, call.call_args.kwargs['think'])
        self.assertNotIn('· dev', result['model'])

    def test_loading_the_dev_competence_no_longer_switches_the_turn(self):
        from wama.common.utils.user_settings import save_user_app_settings
        save_user_app_settings(self.user, 'assistant', {'model': 'ollama:small:4b'})

        def llm(messages, *a, **k):
            if len(messages) == 2:
                return ('{"tool": "charger_competence", "args": {"domaine": "dev"}}', USAGE)
            return 'suite', USAGE
        result, call = self._turn(llm)
        first, second = call.call_args_list
        self.assertEqual('small:4b', first.args[1])
        self.assertEqual('small:4b', second.args[1])
        self.assertNotIn('· dev', result['model'])

    def test_the_thread_remembers_the_dev_domain_for_the_next_turn(self):
        from wama.common.services import conversation_store
        fil = conversation_store.thread(self.user, surface='web')
        conversation_store.record_exchange(fil, 'q', {
            'response': 'r', 'model': 'x',
            'tool_steps': [{'tool': 'charger_competence', 'args': {'domaine': 'dev'}, 'result': {}}]})
        self.assertEqual('dev', conversation_store.last_loaded_domain(fil))
        with mock.patch.object(assistant_engine, 'run_assistant_turn',
                               return_value={'success': True, 'response': 'r', 'model': 'm',
                                             'tool_steps': []}) as engine:
            assistant_engine.conversation_turn(self.user, 'et ensuite', surface='web')
        self.assertEqual('dev', engine.call_args.kwargs['domain'])
        # Contre-épreuve : un autre domaine chargé ne colle pas.
        fil2 = conversation_store.thread(self.user, surface='api')
        conversation_store.record_exchange(fil2, 'q', {
            'response': 'r', 'model': 'x',
            'tool_steps': [{'tool': 'charger_competence', 'args': {'domaine': 'science'}, 'result': {}}]})
        with mock.patch.object(assistant_engine, 'run_assistant_turn',
                               return_value={'success': True, 'response': 'r', 'model': 'm',
                                             'tool_steps': []}) as engine:
            assistant_engine.conversation_turn(self.user, 'et ensuite', surface='api')
        self.assertIsNone(engine.call_args.kwargs['domain'])

    def test_without_a_development_model_the_dev_turn_is_still_answered(self):
        """Le refus « aucun modèle de niveau dev » ne vaut plus pour la CONVERSATION : un
        administrateur 100 % local qui pose une question de code obtient une réponse."""
        self.big.delete()
        result, call = self._turn(lambda *a, **k: ('ok', USAGE), domain='dev')
        call.assert_called_once()
        self.assertNotIn('error', result)
