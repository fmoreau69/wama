"""
L'ÉCHELLE DES SIGNAUX se juge sur le sous-ensemble qu'elle couvre (2026-09-26, Fabien).

LE DÉFAUT MESURÉ. Le tirage de DÉVELOPPEMENT rendait `qwen3.6:35b` (coding 41,9 — 23 Go) là
où `qwen3.8:latest` (coding 58,2 — 17 Go) est meilleur ET plus léger. Cause : le lot contenait
`albert:gpt-oss-120b`, SANS score coding. La règle « le sous-indice si TOUT le lot le porte »
tombait donc d'un étage, puis d'un autre, jusqu'au dernier repli — la VRAM. À ce moment-là
« le meilleur » veut dire « le plus gros », ce que la docstring du sélecteur dément
elle-même (un MoE a la qualité d'un 36B au coût d'un 3B).

⭐ *Un lot ne se juge pas au modèle qu'on n'a pas mesuré.*

ET LA DISTINCTION LOCAL / DISTANT. Un modèle distant a `vram_gb = 0` : le repli VRAM en
faisait le PIRE du lot, alors que sa VRAM est nulle par NATURE. Elle se lit désormais sur le
champ DÉCLARÉ `AIModel.execution`, jamais devinée d'un `vram_gb` — la même absence voulant
dire « inconnu » pour un local et « hors sujet » pour un distant.

⚠ Ce que ces gardes NE disent pas : que le sélecteur choisisse entre local et distant.
**C'est l'utilisateur qui le définit** (`cloud_policy`, appliqué à l'ADMISSION par
`allowed_cloud_keys`) ; un distant qui atteint le classement a déjà été autorisé, et il ne
prend rien sur cette carte. Son coût PROPRE (`cost_tier`) reste délibérément non lu ici : son
domicile est l'admission, pas le score — mêler des euros et des gigaoctets dans un min-max
inventerait l'équivalence que l'échelle des signaux interdit.
"""
from django.test import TestCase

from wama.model_manager.models import AIModel, EXECUTION_CLOUD, EXECUTION_LOCAL
from wama.model_manager.services.model_selector import (
    _best_by_vram, _quality_scalars, is_cloud)


def _row(key, *, vram=None, coding=None, quality_index=None, cloud=False,
           benchmark_index=None, scale=None, rank=None, scales=None, population_range=None,
           measured_vram=None):
    meta = {}
    if coding is not None:
        meta['family_scores'] = {'coding': coding}
    if scale is not None:
        meta['scale'] = scale
    if rank is not None:
        meta['percentile_rank'] = rank
    if scales is not None:
        meta['scales'] = [{'scale': s, 'value': v, 'direction': d} for s, v, d in scales]
    if population_range is not None:
        meta['population_range'] = population_range
    extra = {'vram_measured': {'max_gb': measured_vram, 'n': 1}} if measured_vram else {}
    return AIModel(model_key=key, name=key, vram_gb=vram, quality_index=quality_index,
                   benchmark_index=benchmark_index, benchmark_meta=meta or None,
                   extra_info=extra, execution=EXECUTION_CLOUD if cloud else EXECUTION_LOCAL)


class SubsetScaleTest(TestCase):

    def test_one_unscored_model_no_longer_drags_the_whole_batch_down(self):
        """LE cas mesuré, reconstitué à l'identique."""
        batch = [_row('albert:gemma-4-31b-it', coding=43.4, vram=0, cloud=True),
               _row('albert:gpt-oss-120b', vram=0, cloud=True),          # AUCUN score
               _row('ollama:qwen3.6:35b', coding=41.9, vram=23.0, quality_index=33.67),
               _row('ollama:qwen3.8:latest', coding=58.2, vram=17.0, quality_index=54.71)]

        values, proxy_vram = _quality_scalars(batch, 'coding')
        self.assertFalse(proxy_vram, "le lot ne doit plus retomber sur la taille")
        self.assertEqual(3, len(values), "les 3 modèles notés, et eux seuls")

        best = _best_by_vram(batch, budget_gb=None, family='coding', quality_intent=100)
        self.assertEqual('ollama:qwen3.8:latest', best.model_key)

    def test_the_unmeasured_model_never_wins_by_default(self):
        batch = [_row('mesure', coding=12.0, vram=4.0), _row('inconnu', vram=40.0)]
        best = _best_by_vram(batch, budget_gb=None, family='coding', quality_intent=100)
        self.assertEqual('mesure', best.model_key)

    def test_but_it_is_chosen_when_it_is_the_only_candidate(self):
        batch = [_row('inconnu', vram=40.0)]
        self.assertEqual('inconnu', _best_by_vram(batch, budget_gb=None, family='coding',
                                                  quality_intent=100).model_key)

    def test_the_benchmark_tier_still_needs_a_single_scale(self):
        """Contre-épreuve : le sous-ensemble mesuré doit AUSSI partager une seule échelle —
        un Elo et un Intelligence Index ne se classent pas ensemble."""
        batch = [_row('a', benchmark_index=1100, scale='arena_elo', vram=5.0),
               _row('b', benchmark_index=52, scale='intelligence_index', vram=9.0),
               _row('c', vram=3.0)]
        values, proxy_vram = _quality_scalars(batch, None)
        self.assertTrue(proxy_vram, "deux échelles → on redescend, comme avant")

    def test_two_scales_fall_back_to_the_percentile_rank_not_to_the_size(self):
        """Le rang centile est la lecture INTER-échelles : elle existait depuis le 01/09 et
        la sélection ne la lisait pas. Un lot local (Intelligence Index) + distant (Elo) se
        classe désormais par rang, au lieu de tomber sur la taille."""
        batch = [_row('local', benchmark_index=26.2, scale='aa_intelligence_index',
                        rank=80.0, vram=17.0),
                 _row('distant', benchmark_index=1458.0, scale='arena_elo_text',
                        rank=95.0, cloud=True, vram=0)]
        values, proxy_vram = _quality_scalars(batch, None)
        self.assertFalse(proxy_vram, "deux échelles ne doivent plus mener à la VRAM")
        self.assertEqual([80.0, 95.0], [values[id(m)] for m in batch])
        best = _best_by_vram(batch, budget_gb=None, family=None, quality_intent=100)
        self.assertEqual('distant', best.model_key)

    def test_a_single_scale_still_uses_the_exact_value_not_the_rank(self):
        """Le rang vient APRÈS : à échelle unique, le score exact dit plus que le rang —
        et le rang est ordinal, dépendant de la population de son banc."""
        batch = [_row('a', benchmark_index=26.2, scale='aa_intelligence_index', rank=10.0,
                        vram=5.0),
                 _row('b', benchmark_index=18.2, scale='aa_intelligence_index', rank=99.0,
                        vram=5.0)]
        values, _ = _quality_scalars(batch, None)
        self.assertEqual([26.2, 18.2], [values[id(m)] for m in batch])

    def test_the_family_tier_beats_the_benchmark_tier_when_it_compares(self):
        batch = [_row('a', coding=70.0, benchmark_index=10, scale='ii', vram=5.0),
                 _row('c', coding=60.0, benchmark_index=95, scale='ii', vram=5.0),
                 _row('b', benchmark_index=90, scale='ii', vram=5.0)]
        values, _ = _quality_scalars(batch, 'coding')
        self.assertEqual([70.0, 60.0], list(values.values()))

    def test_a_family_score_on_one_model_yields_to_a_tier_that_compares(self):
        """2026-11-10 : un étage qui ne note qu'UN modèle ne compare rien — l'étage inférieur qui
        compare le lot l'emporte (`AStageRanksOnlyIfItComparesTest`)."""
        batch = [_row('a', coding=70.0, benchmark_index=10, scale='ii', vram=5.0),
                 _row('b', benchmark_index=90, scale='ii', vram=5.0)]
        values, _ = _quality_scalars(batch, 'coding')
        self.assertEqual([10, 90], [values[id(m)] for m in batch])

    def test_sub_scores_of_two_index_versions_are_not_compared(self):
        """2026-10-30 : AA est passé à l'Intelligence Index v5 — un sous-indice v4 et un sous-indice
        v5 sont deux échelles. L'étage s'abstient, le tri descend (ici au rang centile)."""
        batch = [_row('v4', coding=58.2, benchmark_index=26.2, scale='aa_intelligence_index',
                      rank=80.0, vram=5.0),
                 _row('v5', coding=31.0, benchmark_index=15.7, scale='aa_intelligence_index_v5',
                      rank=40.0, vram=5.0)]
        values, _ = _quality_scalars(batch, 'coding')
        self.assertEqual([80.0, 40.0], [values[id(m)] for m in batch])


class AStageRanksOnlyIfItComparesTest(TestCase):
    """2026-11-10, régression du Composer relevée par Fabien (« il ne faut rien casser du tirage
    des modèles du composer […] on ne laisse pas un tel piège en suspens »). Depuis `966bd5f0b`
    (10/10), MiniMax Music 3 porte une note AA et il est le SEUL du lot `text-to-music` : l'étage
    benchmark le classait seul, les a priori DÉCLARÉS des quatre autres n'étaient plus lus, et le
    curseur rendait MiniMax (13 Go) à toutes ses positions. La règle de la mesure interne — au moins
    deux modèles — vaut pour chaque étage de qualité. Valeurs du catalogue, mesurées ce jour."""

    def _music_lot(self):
        return [_row('composer:minimax-music3', benchmark_index=1000.0,
                     scale='aa_elo_music_with_vocals', quality_index=62.83, vram=13.0),
                _row('composer:musicgen-medium', quality_index=60.12, vram=8.0),
                _row('composer:musicgen-small', quality_index=57.62, vram=4.0),
                _row('huggingface:ACE-Step/Ace-Step1.5', quality_index=60.12, vram=12.1),
                _row('huggingface:m-a-p/YuE2-3B', quality_index=67.32, vram=8.8)]

    def test_a_lone_benchmark_does_not_hide_the_priors_of_the_others(self):
        lot = self._music_lot()
        values, proxy_vram = _quality_scalars(lot, None)
        self.assertFalse(proxy_vram)
        self.assertEqual([62.83, 60.12, 57.62, 60.12, 67.32], [values[id(m)] for m in lot])

    def test_the_cursor_moves_again_on_the_music_draw(self):
        """Le comportement mesuré le 2026-10-03 (`WAMA_QUALITE §0`) : rapide → MusicGen Small,
        équilibré et qualité → YuE2."""
        lot = self._music_lot()
        picks = [_best_by_vram(lot, budget_gb=24.0, quality_intent=i).model_key for i in (0, 50, 100)]
        self.assertEqual(['composer:musicgen-small', 'huggingface:m-a-p/YuE2-3B',
                          'huggingface:m-a-p/YuE2-3B'], picks)

    def test_the_lone_measured_model_still_beats_what_nothing_rates(self):
        """Contre-épreuve : quand aucun étage ne compare, le seul modèle noté garde sa place —
        devant un modèle que rien ne note, même plus gros."""
        lot = [_row('rated', benchmark_index=1000.0, scale='x', vram=4.0), _row('unrated', vram=20.0)]
        self.assertEqual('rated', _best_by_vram(lot, budget_gb=None, quality_intent=100).model_key)


class UnknownQualityIsBoundedTest(TestCase):
    """Q10, 2026-11-12 (`WAMA_QUALITE §0`, avis du concile) : un modèle SANS note n'est plus écarté
    d'office. Son score est borné — ni meilleur que le meilleur, ni pire que le pire de la
    population de l'échelle (du lot à défaut) — et trois verdicts en sortent ; seul « gagnant même
    au pire », sur un coût MESURÉ, change le choix."""

    def _lot(self, *, measured=None, unrated_vram=2.0):
        return [_row('a', benchmark_index=60.0, scale='s', vram=10.0),
                _row('b', benchmark_index=50.0, scale='s', vram=8.0),
                _row('u', vram=unrated_vram, measured_vram=measured)]

    def _verdicts(self, lot, intent):
        from wama.model_manager.services.model_selector import (
            _quality_ladder, unrated_verdicts)
        costs = {id(m): m.vram_gb for m in lot if m.vram_gb}    # comme `_best_by_vram`
        found = unrated_verdicts(lot, _quality_ladder(lot), costs, False, intent)
        return {m.model_key: found[id(m)][0] for m in lot if id(m) in found}

    def test_fast_takes_the_lighter_unrated_model_once_its_cost_is_measured(self):
        """Le défaut de Q10 : au curseur 0 la qualité ne pèse rien, et le plus léger était écarté
        parce que rien ne le notait."""
        lot = self._lot(measured=2.5)
        self.assertEqual('u', _best_by_vram(lot, budget_gb=None, quality_intent=0).model_key)
        self.assertEqual({'u': 'wins'}, self._verdicts(lot, 0))

    def test_a_declared_cost_does_not_make_an_unknown_model_win(self):
        """Garde du concile : sur une VRAM seulement déclarée, prudence — le meilleur noté."""
        lot = self._lot()
        self.assertEqual('b', _best_by_vram(lot, budget_gb=None, quality_intent=0).model_key)
        self.assertEqual({'u': 'undetermined'}, self._verdicts(lot, 0))

    def test_at_full_quality_the_unknown_stays_undetermined_and_the_rated_wins(self):
        lot = self._lot(measured=2.5)
        self.assertEqual('a', _best_by_vram(lot, budget_gb=None, quality_intent=100).model_key)
        self.assertEqual({'u': 'undetermined'}, self._verdicts(lot, 100))

    def test_a_model_beaten_even_at_its_best_is_said_dominated(self):
        lot = [_row('a', benchmark_index=60.0, scale='s', vram=4.0),
               _row('b', benchmark_index=50.0, scale='s', vram=6.0),
               _row('u', vram=40.0, measured_vram=40.0)]
        self.assertEqual('a', _best_by_vram(lot, budget_gb=None, quality_intent=50).model_key)
        self.assertEqual({'u': 'dominated'}, self._verdicts(lot, 50))

    def test_the_population_of_the_scale_widens_the_unknown(self):
        """Correction du concile : borner par le LOT plafonne un excellent inconnu dans un lot faible.
        Au rang centile, la population va de 0 à 100 : l'inconnu bien plus léger ne gagne plus « à
        coup sûr » à 40 (il gagnerait avec les bornes du lot, 40ᵉ–60ᵉ centile)."""
        lot = [_row('r1', benchmark_index=1.0, scale='s1', rank=40.0, vram=8.0),
               _row('r2', benchmark_index=2.0, scale='s2', rank=60.0, vram=10.0),
               _row('u', vram=2.0, measured_vram=2.0)]
        self.assertEqual('r2', _best_by_vram(lot, budget_gb=None, quality_intent=40).model_key)
        self.assertEqual({'u': 'undetermined'}, self._verdicts(lot, 40))

    def test_the_verdict_does_not_depend_on_the_spread_of_the_rated_models(self):
        """2026-12-24 (Fabien : « stabiliser la règle ») — le cas mesuré du sous-titrage. L'unité de
        qualité était l'écart des modèles NOTÉS du lot : deux notés à 3,76 points (Gemma 4 31B,
        qwen3.8) rendaient BLIP « indéterminé », un seul restant (Gemma écarté comme jumeau à
        égalité) le rendait « gagnant ». La variante 2 (choix de Fabien) garde l'unité du lot : un
        modèle noté (ou des notés à égalité) sur une échelle dont la population est connue laisse
        l'inconnu indéterminé — le noté est gardé, même verdict dans les deux cas, à tout curseur."""
        from wama.model_manager.services.model_selector import QualityLadder, unrated_verdicts
        gemma = _row('gemma', benchmark_index=1279.45, scale='arena', vram=18.0)
        qwen = _row('qwen', benchmark_index=1275.69, scale='arena', vram=17.0)
        blip = _row('blip', vram=1.8, measured_vram=1.8)
        bounds = (811.61, 1325.74)

        def verdict(rated, intent):
            lot = rated + [blip]
            ladder = QualityLadder({id(m): m.benchmark_index for m in rated}, False, 'benchmark',
                                   bounds)
            costs = {id(m): m.vram_gb for m in lot}
            return unrated_verdicts(lot, ladder, costs, False, intent)[id(blip)][0]

        for intent in (15, 50, 85):
            self.assertEqual(verdict([gemma, qwen], intent), verdict([qwen], intent), intent)
        self.assertEqual('undetermined', verdict([qwen], 15))
        self.assertEqual('undetermined', verdict([gemma, qwen], 85))

    def test_a_benchmark_scale_reads_the_population_range_the_sync_wrote(self):
        """Même borne sur une échelle de banc : l'étendue que la synchro écrit (`population_range`)."""
        from wama.model_manager.services.model_selector import _quality_ladder
        lot = [_row('a', benchmark_index=60.0, scale='s', vram=10.0, population_range=[0.0, 100.0]),
               _row('b', benchmark_index=50.0, scale='s', vram=8.0, population_range=[0.0, 100.0]),
               _row('u', vram=2.0)]
        ladder = _quality_ladder(lot)
        self.assertEqual(('benchmark', (0.0, 100.0)), (ladder.stage, ladder.bounds))
        lot[0].benchmark_meta.pop('population_range')
        lot[1].benchmark_meta.pop('population_range')
        self.assertIsNone(_quality_ladder(lot).bounds, 'sans étendue écrite : bornes du lot')

    def test_a_lower_is_better_scale_turns_its_bounds_around(self):
        from wama.model_manager.services.benchmark_sync import scale_population_bounds
        row = _row('wer', benchmark_index=12.0, scale='wer_fr', population_range=[5.0, 40.0])
        row.benchmark_meta['direction'] = 'lower'
        self.assertEqual((-40.0, -5.0), scale_population_bounds([row]))

    def test_an_unknown_cost_is_neither_beaten_nor_winning(self):
        """Un local à `vram_gb = 0` n'a pas de coût connu (Phonon, mesuré le 2026-11-12) : « au
        mieux » il pourrait être le plus léger, « au pire » le plus lourd — indéterminé, jamais
        « battu même au mieux », jamais tiré."""
        lot = self._lot(unrated_vram=0.0)
        self.assertEqual({'u': 'undetermined'}, self._verdicts(lot, 0))
        self.assertEqual('b', _best_by_vram(lot, budget_gb=None, quality_intent=0).model_key)

    def test_a_fully_rated_lot_has_no_verdict(self):
        """Contre-épreuve : sans modèle inconnu, rien ne change — le curseur comme avant."""
        lot = self._lot()[:2]
        self.assertEqual({}, self._verdicts(lot, 0))
        self.assertEqual('b', _best_by_vram(lot, budget_gb=None, quality_intent=0).model_key)


class LowerStagePlacementTest(TestCase):
    """THE COMPLEMENT OF THE CASCADE (decided by Fabien on 2026-12-24 : « on prend les modèles qui
    sont au niveau le plus élevé de la cascade et on complète si d'autres modèles ont des notes de
    comparaison a priori ») : a model the retained stage does not rate is PLACED among the rated ones
    by the first lower stage that rates it WITH them — bounds on the retained scale, never a value.
    Here the retained stage is a bench (`s`), the lower one the declared prior (`quality_index`)."""

    def _lot(self, unrated_prior):
        return [_row('a', benchmark_index=60.0, scale='s', quality_index=50.0, vram=10.0),
                _row('b', benchmark_index=50.0, scale='s', quality_index=40.0, vram=8.0),
                _row('u', quality_index=unrated_prior, cloud=True)]

    def test_a_new_model_placed_above_the_best_is_drawn_and_said_so(self):
        """The gemma-4-31b case : no WAMA measure, a better prior than every measured model."""
        lot, report = self._lot(70.0), {}
        chosen = _best_by_vram(lot, budget_gb=None, quality_intent=100, report=report)
        self.assertEqual('u', chosen.model_key)
        self.assertEqual(('benchmark', {'u': 'prior'}), (report['stage'], report['placed']))
        self.assertIn('placé par a priori déclaré', report['basis'])

    def test_a_model_placed_below_the_worst_is_dominated(self):
        from wama.model_manager.services.model_selector import _quality_ladder, unrated_verdicts
        lot = self._lot(30.0)
        ladder = _quality_ladder(lot, place=True)
        found = unrated_verdicts(lot, ladder, {id(m): m.vram_gb or 0.0 for m in lot}, False, 100)
        self.assertEqual('dominated', found[id(lot[2])][0])
        self.assertEqual('a', _best_by_vram(lot, budget_gb=None, quality_intent=100).model_key)

    def test_a_stage_that_orders_the_rated_the_other_way_round_places_nothing(self):
        """Counter-case : the prior puts `a` under `b` while the bench puts it above — the two stages
        disagree around `u`, so it keeps the bounds of the retained stage (Q10 as before)."""
        from wama.model_manager.services.model_selector import _quality_ladder
        lot = self._lot(45.0)
        lot[0].quality_index, lot[1].quality_index = 40.0, 50.0
        self.assertEqual({}, _quality_ladder(lot, place=True).placed)

    def test_the_whole_lot_is_ordered_with_the_placed_models_in_their_gap(self):
        from wama.model_manager.services.model_selector import quality_order
        lot = self._lot(45.0) + [_row('v', vram=3.0)]
        self.assertEqual(['a', 'u', 'b', 'v'], [m.model_key for m in quality_order(lot)])

    def test_models_placed_in_the_same_gap_keep_the_order_of_the_stage_that_placed_them(self):
        """Two models placed above the best share the same bounds (the best rated) : the stage
        that placed them orders them, never the order of the lot — seen by Fabien on 2026-12-24,
        gemma4:12b drawn ahead of Gemma 4 31B that the prior puts above it (reader, cursor 100)."""
        from wama.model_manager.services.model_selector import quality_order
        lot = self._lot(60.0)
        lot.append(_row('w', quality_index=70.0, cloud=True))
        self.assertEqual('w', _best_by_vram(lot, budget_gb=None, quality_intent=100).model_key)
        self.assertEqual(['w', 'u', 'a', 'b'], [m.model_key for m in quality_order(lot)])

    def test_equal_bounds_are_a_tie_not_a_gap_and_place_nothing(self):
        """Fresh reviewer, 2026-12-24 : `u` above one rated model and below another of the SAME
        retained value was placed (50, 50) and won at an equal floor."""
        from wama.model_manager.services.model_selector import _quality_ladder
        lot = [_row('a', benchmark_index=50.0, scale='s', quality_index=50.0, vram=10.0),
               _row('b', benchmark_index=50.0, scale='s', quality_index=40.0, vram=8.0),
               _row('c', benchmark_index=40.0, scale='s', quality_index=30.0, vram=6.0),
               _row('u', quality_index=45.0, cloud=True)]
        ladder = _quality_ladder(lot, place=True)
        self.assertEqual('benchmark', ladder.stage)
        self.assertEqual({}, ladder.placed)

    def test_placed_models_of_the_same_rank_are_settled_by_cost_not_by_the_lot(self):
        lot = self._lot(60.0)
        lot += [_row('big', quality_index=70.0, measured_vram=20.0, vram=20.0),
                _row('small', quality_index=70.0, measured_vram=5.0, vram=5.0)]
        self.assertEqual('small', _best_by_vram(lot, budget_gb=None, quality_intent=100).model_key)

    def test_models_the_placing_stage_cannot_tell_apart_share_a_rank(self):
        """Fresh reviewer, 2026-12-24 : within a gap the placing stage's value ordered two models
        it holds for equal (`ties`) — everywhere else the cheaper one stays (`_without_costlier_twins`),
        which the shared rank leaves to the cost (test above)."""
        from wama.model_manager.services.model_selector import (
            QualityLadder, _gap_order, _placed_by_lower_stages)
        rated, x, y = object(), object(), object()
        retained = QualityLadder({id(rated): 1.0}, False, 'internal')
        lower = QualityLadder({id(rated): 50.0, id(x): 70.0, id(y): 69.0}, False, 'unified',
                              ties=frozenset({frozenset((id(x), id(y)))}))
        placed = _placed_by_lower_stages(retained, [id(x), id(y)], iter([lower]))
        self.assertEqual(_gap_order(placed, id(x)), _gap_order(placed, id(y)))
        self.assertEqual((1.0, None), placed[id(x)][:2])
        untied = _placed_by_lower_stages(retained, [id(x), id(y)], iter([lower._replace(ties=frozenset())]))
        self.assertGreater(_gap_order(untied, id(x)), _gap_order(untied, id(y)))


class CommonScaleTest(TestCase):
    """2026-10-30, décision de Fabien : deux porteurs différents, mais une échelle que tout le lot
    porte AUSSI (l'Arena derrière un porteur AA) — la valeur sur cette échelle passe avant le rang
    centile. Le cas mesuré : qwen3.8 (AA v5, 11ᵉ centile sur 73) contre gemma-4-31b (Arena, 79,5ᵉ),
    alors que l'Arena les note tous deux, 1438 et 1443."""

    def _pair(self, qwen_elo=1438.4, gemma_scales=True):
        qwen = _row('ilaas:qwen-3.8-27b', benchmark_index=20.1, scale='aa_intelligence_index_v5',
                    rank=95.0, cloud=True, vram=0,
                    scales=[('aa_intelligence_index_v5', 20.1, 'higher'),
                            ('arena_elo_text', qwen_elo, 'higher')])
        gemma = _row('albert:gemma-4-31b-it', benchmark_index=1443.0, scale='arena_elo_text',
                     rank=79.5, cloud=True, vram=0,
                     scales=[('arena_elo_text', 1443.0, 'higher')] if gemma_scales else None)
        return qwen, gemma

    def test_a_scale_the_whole_lot_carries_ranks_before_the_percentile(self):
        qwen, gemma = self._pair(qwen_elo=1450.0)
        values, proxy_vram = _quality_scalars([qwen, gemma], None)
        self.assertFalse(proxy_vram)
        self.assertEqual([1450.0, 1443.0], [values[id(m)] for m in (qwen, gemma)])
        best = _best_by_vram([qwen, gemma], budget_gb=None, family=None, quality_intent=100)
        self.assertEqual('ilaas:qwen-3.8-27b', best.model_key, 'le rang (95 > 79,5) aurait dit pareil')
        qwen, gemma = self._pair(qwen_elo=1438.4)
        best = _best_by_vram([qwen, gemma], budget_gb=None, family=None, quality_intent=100)
        self.assertEqual('albert:gemma-4-31b-it', best.model_key,
                         "l'Elo commun tranche, pas le rang de deux populations")

    def test_without_a_shared_scale_the_percentile_still_decides(self):
        qwen, gemma = self._pair(gemma_scales=False)
        values, _ = _quality_scalars([qwen, gemma], None)
        self.assertEqual([95.0, 79.5], [values[id(m)] for m in (qwen, gemma)])

    def test_two_directions_are_not_one_scale(self):
        a = _row('a', benchmark_index=4.0, scale='x', rank=60.0, scales=[('wer', 4.0, 'lower')])
        b = _row('b', benchmark_index=70.0, scale='y', rank=40.0, scales=[('wer', 6.0, 'higher')])
        values, _ = _quality_scalars([a, b], None)
        self.assertEqual([60.0, 40.0], [values[id(m)] for m in (a, b)])

    def test_an_error_rate_shared_by_the_lot_reads_lower_is_better(self):
        a = _row('a', benchmark_index=1.0, scale='x', rank=10.0, scales=[('wer', 4.0, 'lower')])
        b = _row('b', benchmark_index=2.0, scale='y', rank=90.0, scales=[('wer', 6.0, 'lower')])
        best = _best_by_vram([a, b], budget_gb=None, family=None, quality_intent=100)
        self.assertEqual('a', best.model_key)

    def test_the_installed_reference_reads_the_same_stage(self):
        """`AIModel.best_installed` (le référentiel de la prospection) se dit « même règle d'étage
        que la sélection » : il lit le même domicile."""
        from wama.model_manager.models import AIModel
        # Créé en second et nommé après l'autre : sans l'étage, le repli le rangerait derrière.
        for key, scale, value, elo in (('x:a-arena', 'arena_elo_text', 1443.0, 1443.0),
                                       ('x:z-aa', 'aa_intelligence_index_v5', 20.1, 1450.0)):
            scales = [{'scale': 'arena_elo_text', 'value': elo, 'direction': 'higher'}]
            if scale != 'arena_elo_text':
                scales.insert(0, {'scale': scale, 'value': value, 'direction': 'higher'})
            AIModel.objects.create(model_key=key, name=key, model_type='llm', is_downloaded=True,
                                   benchmark_index=value,
                                   benchmark_meta={'scale': scale, 'scales': scales})
        self.assertEqual(['x:z-aa', 'x:a-arena'],
                         [m.model_key for m in AIModel.best_installed('llm', limit=2)])


class NoiseTiesOnABenchScaleTest(TestCase):
    """2026-12-24 (Fabien : « commence par l'égalité dans le bruit ») : les étages qui comparent des
    notes d'UNE échelle (banc unique, échelle commune, échelle la plus partagée) disent indiscernables
    deux notes plus proches que l'écart-type de leur différence, quand la source les publie (l'Arena)
    — la règle de l'indice unifié (`unified_index.noise_ties`, k = 1). Le moins coûteux reste, comme
    pour la mesure WAMA (`_without_costlier_twins`). Le cas qui l'a demandé : la légende d'image,
    Gemma 4 31B (Arena vision 1279,45 ± 2,74) contre Qwen3.8-27B (1275,69 ± 3,45) — égaux depuis
    l'écart-type de la différence (décision de Fabien, le même jour : 3,76 < 4,40)."""

    @staticmethod
    def _rated(key, elo, se, vram, carrier='arena_elo_vision'):
        row = _row(key, benchmark_index=elo, scale=carrier, vram=vram)
        row.benchmark_meta['scales'] = [{'scale': carrier, 'value': elo, 'direction': 'higher',
                                         **({'se': se} if se else {})}]
        if se:
            row.benchmark_meta['se'] = se
        return row

    def _best(self, *lot):
        return _best_by_vram(list(lot), budget_gb=None, family=None, quality_intent=100).model_key

    def test_two_notes_within_the_noise_leave_the_cheaper_model(self):
        self.assertEqual('cheap', self._best(self._rated('dear', 1279.0, 2.7, 18.0),
                                             self._rated('cheap', 1277.0, 3.4, 17.0)))

    def test_the_measured_vision_case_is_a_tie_by_the_error_of_the_difference(self):
        # Vision : 3,76 d'écart, √(2,74² + 3,45²) = 4,40 — égaux, le moins coûteux reste. Sous
        # l'ancienne règle (le plus grand des deux, 3,45), Gemma passait devant.
        self.assertEqual('qwen', self._best(self._rated('gemma', 1279.45, 2.74, 18.0),
                                            self._rated('qwen', 1275.69, 3.45, 17.0)))

    def test_a_gap_wider_than_the_noise_still_tells_them_apart(self):
        # Texte : 5,37 d'écart, √(3,78² + 2,18²) = 4,36 — distingués.
        self.assertEqual('gemma', self._best(
            self._rated('gemma', 1443.36, 3.78, 18.0, carrier='arena_elo_text'),
            self._rated('qwen', 1437.99, 2.18, 17.0, carrier='arena_elo_text')))

    def test_a_scale_without_a_published_error_says_no_tie(self):
        self.assertEqual('dear', self._best(self._rated('dear', 1279.0, None, 18.0),
                                            self._rated('cheap', 1277.0, None, 17.0)))

    def test_the_common_scale_reads_the_error_of_that_scale(self):
        """Deux porteurs différents (AA et l'Arena) : l'échelle commune est l'Arena texte, et son
        écart-type se lit dans `scales`, pas sur le porteur."""
        aa = _row('aa', benchmark_index=20.1, scale='aa_intelligence_index_v5', rank=95.0, vram=18.0)
        aa.benchmark_meta['scales'] = [
            {'scale': 'aa_intelligence_index_v5', 'value': 20.1, 'direction': 'higher'},
            {'scale': 'arena_elo_text', 'value': 1443.0, 'direction': 'higher', 'se': 3.8}]
        arena = self._rated('arena', 1440.0, 2.2, 17.0, carrier='arena_elo_text')
        self.assertEqual('arena', self._best(aa, arena), 'within sqrt(3.8² + 2.2²) = 4.39 : the cheaper stays')
        aa.benchmark_meta['scales'][1].pop('se')
        arena.benchmark_meta['scales'][0].pop('se')
        arena.benchmark_meta.pop('se')
        self.assertEqual('aa', self._best(aa, arena), 'no published error : the higher note wins')


class MostSharedScaleTest(TestCase):
    """2026-12-04, the OCR draw: chandra, olmOCR and glm-ocr rated by one bench, PaddleOCR-VL by
    another, no percentile. Installing the fourth took their rating away from the first three: the
    draw fell back to the declared prior and silently changed model."""

    def _lot(self, with_outsider=True):
        lot = [_row('chandra', benchmark_index=85.8, scale='ocr_bench', vram=4.8),
               _row('olmocr', benchmark_index=82.3, scale='ocr_bench', vram=14.0),
               _row('glm', benchmark_index=75.2, scale='ocr_bench', vram=2.2)]
        for m, prior in zip(lot, (10.0, 5.0, 90.0)):
            m.quality_index = prior                # the prior ranks the other way round
        if with_outsider:
            outsider = _row('paddle', benchmark_index=78.9, scale='other_bench', vram=1.0)
            outsider.quality_index = 1.0
            lot.append(outsider)
        return lot

    def test_a_model_rated_elsewhere_does_not_take_the_rating_of_the_others(self):
        from wama.model_manager.services.model_selector import _quality_ladder
        lot = self._lot()
        ladder = _quality_ladder(lot)
        self.assertEqual('shared_scale', ladder.stage)
        self.assertEqual([85.8, 82.3, 75.2], [ladder.values[id(m)] for m in lot[:3]])
        self.assertNotIn(id(lot[3]), ladder.values, 'another bench is never read on this scale')
        for intent in (50, 100):
            self.assertEqual('chandra', _best_by_vram(lot, budget_gb=None,
                                                      quality_intent=intent).model_key)

    def test_without_the_outsider_the_single_scale_decides_as_before(self):
        from wama.model_manager.services.model_selector import _quality_ladder
        self.assertEqual('benchmark', _quality_ladder(self._lot(with_outsider=False)).stage)

    def test_two_scales_covering_as_many_models_leave_the_prior(self):
        from wama.model_manager.services.model_selector import _quality_ladder
        lot = self._lot()
        lot[2].benchmark_meta['scale'] = 'other_bench'
        self.assertEqual('prior', _quality_ladder(lot).stage, 'nothing says which bench to believe')

    def test_an_error_rate_reads_lower_is_better(self):
        from wama.model_manager.services.benchmark_sync import most_shared_scale
        lot = self._lot()
        for m in lot[:3]:
            m.benchmark_meta['direction'] = 'lower'
        _scale, values = most_shared_scale(lot)
        self.assertEqual(id(lot[2]), max(values, key=values.get))


class SharedPopulationRankTest(TestCase):
    """2026-11-06, demande de Fabien : l'étage du rang centile lisait le seul rang du PORTEUR. Le cas
    mesuré sur le tirage de l'assistant : Gemma 4 31B portée par AA v5 (93 modèles, surtout
    frontière : 2,2ᵉ centile), DeepSeek V4 Flash portée par l'Arena (72,2ᵉ sur 302) — l'Arena notant
    les deux, Gemma devant. Chaque modèle se lit désormais dans la population la plus partagée."""

    @staticmethod
    def _rated(key, *ranks, vram=0, cloud=True):
        """`ranks` : (échelle, valeur, rang) dans l'ordre de priorité des sources."""
        m = _row(key, benchmark_index=ranks[0][1], scale=ranks[0][0], rank=ranks[0][2],
                 cloud=cloud, vram=vram)
        m.benchmark_meta['scales'] = [{'scale': s, 'value': v, 'direction': 'higher',
                                       'percentile_rank': r} for s, v, r in ranks]
        return m

    def _measured_lot(self):
        gemma = self._rated('albert:gemma-4-31b-it', ('aa_intelligence_index_v5', 4.4, 2.2),
                            ('arena_elo_text', 1443.0, 79.1))
        deepseek = self._rated('albert:deepseek-v4-flash-0731', ('arena_elo_text', 1431.8, 72.2))
        qwen = self._rated('ilaas:qwen-3.8-27b', ('aa_intelligence_index_v5', 20.1, 22.6),
                           ('arena_elo_text', 1438.4, 75.5))
        mistral = self._rated('ilaas:mistral-small-4-119b', ('aa_intelligence_index_v5', 4.3, 1.1))
        # Mesuré : l'Arena note huit modèles du lot, AA v5 cinq.
        small = self._rated('albert:mistral-small-3-2-24b-instruct-2506',
                            ('arena_elo_text', 1338.0, 40.1))
        return gemma, deepseek, qwen, mistral, small

    def test_the_measured_draw_reads_the_population_the_lot_shares(self):
        lot = self._measured_lot()
        values, proxy_vram = _quality_scalars(lot, None)
        self.assertFalse(proxy_vram)
        self.assertEqual([79.1, 72.2, 75.5, 1.1, 40.1], [values[id(m)] for m in lot])
        best = _best_by_vram(lot, budget_gb=None, family=None, quality_intent=100)
        self.assertEqual('albert:gemma-4-31b-it', best.model_key,
                         "l'Arena classe Gemma devant DeepSeek : le rang de deux populations ne "
                         "doit plus l'inverser")

    def test_a_model_the_shared_scale_does_not_rate_keeps_its_own_rank(self):
        lot = self._measured_lot()
        values, _ = _quality_scalars(lot, None)
        self.assertEqual(1.1, values[id(lot[3])])

    def test_the_most_shared_population_wins_not_the_carrier(self):
        """Le porteur (AA, prioritaire) ne décide plus seul : l'Arena note plus de modèles du lot."""
        from wama.model_manager.services.benchmark_sync import shared_percentile_values
        gemma, deepseek, qwen, mistral, small = lot = self._measured_lot()
        self.assertEqual(79.1, shared_percentile_values(lot)[id(gemma)])
        # Avec Mistral seul, c'est AA v5 qui note le plus de modèles du lot.
        self.assertEqual(2.2, shared_percentile_values([gemma, mistral])[id(gemma)])
        # Seule, Gemma est notée autant par l'une que par l'autre : sans population connue, l'ordre
        # de ses échelles (la priorité des sources) tranche.
        self.assertEqual(2.2, shared_percentile_values([gemma])[id(gemma)])

    def test_at_equal_coverage_the_larger_population_wins(self):
        """2026-11-09 (lot ILaaS, Albert en panne) : AA v5 (94 modèles, surtout frontière) et
        l'Arena (302) notaient chacune gemma et qwen-3.8 ; la priorité des sources donnait AA v5, et
        le 58ᵉ centile d'une note AA v4 PÉRIMÉE (570) passait devant les deux."""
        from wama.model_manager.services.benchmark_sync import shared_percentile_values
        gemma, _deepseek, qwen, _mistral, _small = self._measured_lot()
        for m, populations in ((gemma, (94, 302)), (qwen, (94, 302))):
            for entry, n in zip(m.benchmark_meta['scales'], populations):
                entry['population'] = n
        stale = _row('ilaas:qwen-3.6-35b-instruct', benchmark_index=18.2,
                     scale='aa_intelligence_index', rank=58.1, cloud=True)
        values = shared_percentile_values([gemma, qwen, stale])
        self.assertEqual((79.1, 75.5, 58.1), (values[id(gemma)], values[id(qwen)], values[id(stale)]))
        self.assertEqual(79.1, shared_percentile_values([gemma])[id(gemma)])

    def test_a_row_synced_before_the_per_scale_rank_reads_its_carrier_rank(self):
        legacy = _row('legacy', benchmark_index=26.2, scale='aa_intelligence_index', rank=80.0,
                      scales=[('aa_intelligence_index', 26.2, 'higher')])
        other = self._rated('other', ('arena_elo_text', 1400.0, 60.0))
        values, _ = _quality_scalars([legacy, other], None)
        self.assertEqual([80.0, 60.0], [values[id(m)] for m in (legacy, other)])

    def test_the_sync_writes_a_rank_per_independent_scale(self):
        """La synchro écrit le rang de CHAQUE échelle, dans la population de sa source — et aucun
        rang pour une valeur auto-déclarée (règle du rang du porteur, 2026-10-10)."""
        from wama.model_manager.services import benchmark_sync as bs
        ident = ('qwen', (3, 8), 27.0)
        other = ('other', (1,), 27.0)
        sources = {
            'aa': {'llm': [{'name': 'Qwen3.8 27B', 'slug': 'qwen3-8-27b', 'value': 20.1,
                            'scale': 'aa_intelligence_index_v5', 'identity': ident,
                            'family_scores': {}},
                           {'name': 'Other 1', 'slug': 'other-1', 'value': 30.0,
                            'scale': 'aa_intelligence_index_v5', 'identity': other,
                            'family_scores': {}}]},
            'arena': {'llm': [{'name': 'Qwen3.8-27B', 'elo': 1438.4, 'votes': 9, 'identity': ident},
                              {'name': 'Other 1', 'elo': 1300.0, 'votes': 9, 'identity': other},
                              {'name': 'Other 2', 'elo': 1200.0, 'votes': 9, 'identity': other}]}}
        row = AIModel(model_key='ilaas:qwen-3.8-27b', name='qwen-3.8-27b')
        benchmark, _ = bs._benchmark_for_category(row, 'llm', None, sources)
        self.assertEqual([('aa_intelligence_index_v5', 0.0, 2), ('arena_elo_text', 66.7, 3)],
                         [(s['scale'], s['percentile_rank'], s['population'])
                          for s in benchmark['scales']])
        self.assertEqual(0.0, benchmark['percentile_rank'], 'le rang du porteur est inchangé')

        sources['aa']['llm'][0]['provenance'] = bs.PROVENANCE_SELF_DECLARED
        benchmark, _ = bs._benchmark_for_category(row, 'llm', None, sources)
        self.assertNotIn('percentile_rank', benchmark['scales'][0])
        self.assertEqual(66.7, benchmark['scales'][1]['percentile_rank'])


class BestInstalledReadsTheSelectorLadderTest(TestCase):
    """2026-11-07 : `AIModel.best_installed` (le référentiel de la prospection) se disait « même règle
    d'étage que la sélection » et n'en recopiait que trois étages — ni rang centile, ni mesure
    interne, ni repli VRAM. Il lit désormais `_quality_scalars`."""

    def _installed(self, key, *, quality=None, ranks=(), vram=0.0):
        meta = {}
        if ranks:
            meta = {'scale': ranks[0][0], 'percentile_rank': ranks[0][2],
                    'scales': [{'scale': s, 'value': v, 'direction': 'higher', 'percentile_rank': r}
                               for s, v, r in ranks]}
        return AIModel.objects.create(model_key=key, name=key, model_type='llm', is_downloaded=True,
                                      quality_index=quality, vram_gb=vram,
                                      benchmark_index=ranks[0][1] if ranks else None,
                                      benchmark_meta=meta)

    def test_two_scales_rank_by_the_shared_population_not_by_the_prior(self):
        # A priori à l'envers du banc : l'ancienne copie retombait sur lui dès deux échelles.
        self._installed('x:arena-strong', quality=1.0,
                        ranks=[('aa_intelligence_index_v5', 20.1, 22.6), ('arena_elo_text', 1481, 80.0)])
        self._installed('x:arena-weak', quality=9.0, ranks=[('arena_elo_text', 1300, 40.0)])
        self.assertEqual(['x:arena-strong', 'x:arena-weak'],
                         [m.model_key for m in AIModel.best_installed('llm', limit=2)])

    def test_a_model_no_tier_rates_comes_after(self):
        # Nommé pour passer PREMIER dans l'ordre de la table : seul le classement le met après.
        self._installed('x:a-unrated')
        self._installed('x:z-rated', ranks=[('arena_elo_text', 1300, 40.0)])
        self.assertEqual(['x:z-rated', 'x:a-unrated'],
                         [m.model_key for m in AIModel.best_installed('llm', limit=2)])


class LocalAndCloudAreDistinctTest(TestCase):

    def test_cloud_is_read_from_the_declared_field_not_from_vram(self):
        self.assertTrue(is_cloud(_row('x', vram=0, cloud=True)))
        self.assertFalse(is_cloud(_row('y', vram=0)))     # local jamais mesuré ≠ distant

    def test_the_vram_proxy_only_ranks_local_models(self):
        """Un distant n'a pas de taille : il ne peut pas être « le plus petit », ni le pire."""
        batch = [_row('distant', vram=0, cloud=True), _row('local', vram=8.0)]
        values, proxy_vram = _quality_scalars(batch, None)
        self.assertTrue(proxy_vram)
        self.assertEqual(['local'], [m.model_key for m in batch if id(m) in values])

    def test_a_cloud_model_costs_nothing_on_this_card(self):
        """Ce SCORE n'arbitre pas local/distant : `cloud_policy` admet, et depuis le 2026-12-24 un
        local que le classement retient cède ENSUITE au meilleur distant admis
        (`model_selector._remote_first`, lue par `select_model._pick`). Un distant admis
        jusqu'ici ne prend rien sur cette carte — au curseur « Rapide », à qualité égale, c'est une
        mesure, pas une faveur."""
        batch = [_row('distant', vram=0, cloud=True, quality_index=50.0),
                 _row('local', vram=6.0, quality_index=50.0)]
        best = _best_by_vram(batch, budget_gb=None, family=None, quality_intent=15)
        self.assertEqual('distant', best.model_key)

    def test_an_unmeasured_local_is_still_the_worst_cost(self):
        """Contre-épreuve de la garde du 02/09 : « pas mesuré » ne devient pas « gratuit »
        parce qu'on a appris à reconnaître le distant."""
        batch = [_row('jamais_mesure', vram=0), _row('leger', vram=0.5, quality_index=1.0),
                 _row('lourd', vram=20.0, quality_index=1.0)]
        batch[0].quality_index = 1.0
        best = _best_by_vram(batch, budget_gb=None, family=None, quality_intent=15)
        self.assertEqual('leger', best.model_key)

    def test_a_cloud_model_still_wins_on_quality(self):
        batch = [_row('distant', vram=0, cloud=True, quality_index=90.0),
               _row('local', vram=6.0, quality_index=20.0)]
        best = _best_by_vram(batch, budget_gb=None, family=None, quality_intent=100)
        self.assertEqual('distant', best.model_key)


class LearnedSpeedCostTest(TestCase):
    """La VITESSE apprise est le coût du curseur quand TOUT le lot en a une (2026-10-11, demande
    de Fabien : « intégrer la vitesse dans la sélection », pour toutes les apps). Elle vient de la
    boucle d'ETA commune (`ModelRuntimeStat`, clé de catalogue, ce matériel) ; sinon la VRAM."""

    def _time(self, key, seconds, unit='image'):
        from wama.model_manager.models import ModelRuntimeStat
        from wama.model_manager.services.eta_estimator import hardware_fingerprint
        ModelRuntimeStat.objects.create(model_key=key, hardware_fingerprint=hardware_fingerprint(),
                                        unit=unit, per_unit_ema_seconds=seconds, samples=3)

    def _batch(self):
        # Le plus LÉGER en VRAM est le plus LENT : c'est le cas que la VRAM classait mal.
        return [_row('small_slow', vram=1.0, quality_index=40.0),
                _row('big_fast', vram=8.0, quality_index=40.0)]

    def test_fast_takes_the_fastest_model_once_the_lot_is_timed(self):
        self._time('small_slow', 0.09)
        self._time('big_fast', 0.01)
        self.assertEqual('big_fast', _best_by_vram(self._batch(), None, quality_intent=0).model_key)

    def test_without_timings_the_vram_stays_the_cost(self):
        self.assertEqual('small_slow',
                         _best_by_vram(self._batch(), None, quality_intent=0).model_key)

    def test_a_lot_timed_in_part_keeps_the_vram(self):
        """Règle de lot : on ne compare pas un modèle chronométré à un autre qui ne l'est pas."""
        self._time('big_fast', 0.01)
        self.assertEqual('small_slow',
                         _best_by_vram(self._batch(), None, quality_intent=0).model_key)

    def test_two_units_do_not_compare(self):
        from wama.model_manager.services.eta_estimator import comparable_speeds
        self._time('small_slow', 0.09, unit='image')
        self._time('big_fast', 0.01, unit='token')
        self.assertEqual({}, comparable_speeds(['small_slow', 'big_fast']))
        self.assertEqual('small_slow',
                         _best_by_vram(self._batch(), None, quality_intent=0).model_key)

    def test_the_budget_still_filters_before_speed(self):
        """La VRAM reste le BUDGET : un modèle rapide qui ne tient pas n'est pas candidat."""
        self._time('small_slow', 0.09)
        self._time('big_fast', 0.01)
        self.assertEqual('small_slow',
                         _best_by_vram(self._batch(), 4.0, quality_intent=0).model_key)


class RetiredNoteTest(TestCase):
    """2026-12-05, décision de Fabien : une note d'une version RETIRÉE d'un classement (AA v4) ne passe
    plus devant une note actuelle (AA v5) par le rang centile — deux rangs dans deux populations qui
    ne se comparent pas. Mesuré : sans modèle chargé, « Auto » prenait `qwen3.5:4b` (v4, 47ᵉ centile
    sur 570) devant `qwen3.8` (v5, 17ᵉ sur 138)."""

    @staticmethod
    def _retired(key, value, rank, vram, bridged=None):
        from wama.model_manager.services.benchmark_sync import BRIDGED_KEY, STALE_KEY
        m = _row(key, benchmark_index=value, scale='aa_intelligence_index', rank=rank, vram=vram)
        m.benchmark_meta[STALE_KEY] = '2026-11-02'
        if bridged:
            m.benchmark_meta[BRIDGED_KEY] = bridged
        return m

    @staticmethod
    def _current(key, value, rank, vram):
        m = _row(key, benchmark_index=value, scale='aa_intelligence_index_v5', rank=rank, vram=vram)
        m.benchmark_meta['scales'] = [{'scale': 'aa_intelligence_index_v5', 'value': value,
                                       'direction': 'higher', 'percentile_rank': rank}]
        return m

    def _lot(self, **bridged):
        return (self._retired('ollama:qwen3.5:4b', 13.1, 47.0, 3.4, **bridged),
                self._current('ollama:qwen3.8:latest', 16.0, 17.4, 17.0),
                self._current('ollama:gemma4:12b', 5.0, 4.3, 7.6))

    def test_a_retired_note_no_longer_outranks_a_current_one(self):
        old, qwen38, gemma = lot = self._lot()
        values, _ = _quality_scalars(lot, None)
        self.assertEqual({id(qwen38): 16.0, id(gemma): 5.0}, values,
                         "la note retirée ne se compare plus : l'échelle actuelle range les deux autres")
        best = _best_by_vram(list(lot), budget_gb=None, family=None, quality_intent=100)
        self.assertEqual('ollama:qwen3.8:latest', best.model_key)

    def test_two_notes_of_the_same_version_still_compare(self):
        """Contre-épreuve : sur une seule échelle, deux notes retirées se rangent comme avant."""
        a = self._retired('a', 13.1, 47.0, 3.4)
        b = self._retired('b', 20.0, 60.0, 5.0)
        values, _ = _quality_scalars([a, b], None)
        self.assertEqual({id(a): 13.1, id(b): 20.0}, values)

    def test_a_lot_without_any_current_note_keeps_its_retired_notes(self):
        """Rien d'actuel ne s'y fait doubler : le rang centile les compare comme avant."""
        a = self._retired('a', 13.1, 47.0, 3.4)
        c = _row('c', benchmark_index=1300.0, scale='arena_elo_text', rank=30.0, vram=4.0)
        c.benchmark_meta['stale_since'] = '2026-11-06'
        values, _ = _quality_scalars([a, c], None)
        self.assertEqual({id(a): 47.0, id(c): 30.0}, values)

    def test_a_bridged_note_competes_on_the_current_scale(self):
        """Une note retirée PONTÉE (estimée sur l'échelle actuelle) y entre par son estimation."""
        old, qwen38, gemma = lot = self._lot(bridged={
            'scale': 'aa_intelligence_index_v5', 'value': 18.0, 'direction': 'higher',
            'percentile_rank': 30.0, 'population': 138, 'estimated': True})
        values, _ = _quality_scalars(lot, None)
        self.assertEqual({id(old): 18.0, id(qwen38): 16.0, id(gemma): 5.0}, values,
                         "l'échelle actuelle, partagée par tous, compare la note estimée")

    def test_the_assistant_is_told_a_note_is_retired_and_its_estimate(self):
        """L'assistant compare des candidats par leur note (`tool_api._benchmark_summary`) : une note
        retirée le DIT, avec son estimation pontée — sans quoi il ferait ce que le tirage ne fait plus."""
        from wama.tool_api import _benchmark_summary
        old = self._retired('ollama:qwen3.5:4b', 13.1, 47.0, 3.4, bridged={
            'scale': 'aa_intelligence_index_v5', 'value': 18.0, 'pairs': 9})
        summary = _benchmark_summary(old)
        self.assertEqual('2026-11-02', summary['retired_since'])
        self.assertEqual({'value': 18.0, 'scale': 'aa_intelligence_index_v5', 'pairs': 9}, summary['estimate'])
        self.assertNotIn('retired_since', _benchmark_summary(self._current('ollama:qwen3.8', 16.0, 17.4, 17.0)))


class UnifiedIndexStageTest(TestCase):
    """M8 marche 2 (2026-12-20, `PROSPECTION_PIPELINE`, « Indice unifié », décision 8) : two models
    rated by two DIFFERENT benches of a served family compare on the unified capacity, before the
    single-bench, common-scale and percentile stages it replaces ; a lot it does not cover keeps
    them."""

    @staticmethod
    def _rated(key, value, scale, *, capacity=None, prior=None):
        m = _row(key, benchmark_index=value, scale=scale, vram=4.0, quality_index=prior)
        if capacity is not None:
            from wama.model_manager.services.unified_index import INDEX_VERSION
            m.benchmark_meta['benchmarks'] = [
                {'category': 'text-to-image', 'value': value, 'scale': scale,
                 'unified': {'family': 'text-to-image/preference', 'capacity': capacity, 'se': 0.2,
                             'range': [-3.0, 2.0], 'version': INDEX_VERSION}}]
        return m

    def test_two_benches_of_one_family_compare_on_the_unified_capacity(self):
        from wama.model_manager.services.model_selector import STAGE_LABELS, _quality_ladder
        # Raw notes on two benches say nothing together ; the priors rank the other way round.
        lot = [self._rated('a', 1100.0, 'aa_elo_text_to_image', capacity=0.4, prior=90.0),
               self._rated('b', 1300.0, 'arena_elo_text_to_image', capacity=1.1, prior=10.0)]
        ladder = _quality_ladder(lot)
        self.assertEqual('unified', ladder.stage)
        self.assertIn('unified', STAGE_LABELS)
        self.assertEqual({id(lot[0]): 0.4, id(lot[1]): 1.1}, ladder.values)
        self.assertEqual((-3.0, 2.0), ladder.bounds)
        self.assertEqual('b', _best_by_vram(lot, budget_gb=None, quality_intent=100).model_key)
        self.assertEqual('text-to-image/preference', ladder.restriction,
                         'the forecast says which family ranked the lot')

    def test_on_one_bench_the_unified_capacity_still_ranks_first(self):
        """Décision 8 : the capacity REPLACES the single-bench stage — on one scale too, where the
        bench stage would rank on its own (the capacities here invert the raw notes)."""
        from wama.model_manager.services.model_selector import _quality_ladder
        lot = [self._rated('a', 1100.0, 'aa_elo_text_to_image', capacity=1.1),
               self._rated('b', 1300.0, 'aa_elo_text_to_image', capacity=0.4)]
        ladder = _quality_ladder(lot)
        self.assertEqual('unified', ladder.stage)
        self.assertEqual('a', _best_by_vram(lot, budget_gb=None, quality_intent=100).model_key)

    def test_capacities_the_index_cannot_tell_apart_leave_the_cheaper_one(self):
        """The TIES of the stage (`unified_index.TIE_FACTOR`, 2026-12-20, Fabien's decision on the
        council's opinion) give way like those of the WAMA measure (`_without_costlier_twins`) :
        0.05 apart under a standard error of 0.2, the heavier model steps aside, even at full quality —
        never a draw at random ; a gap the index can tell still counts."""
        from wama.model_manager.services.model_selector import _quality_ladder
        heavy = self._rated('heavy', 1300.0, 'arena_elo_text_to_image', capacity=1.05)
        light = self._rated('light', 1100.0, 'aa_elo_text_to_image', capacity=1.0)
        heavy.vram_gb, light.vram_gb = 20.0, 6.0
        self.assertEqual(frozenset({frozenset((id(heavy), id(light)))}), _quality_ladder([heavy, light]).ties)
        report = {}
        self.assertEqual('light', _best_by_vram([heavy, light], budget_gb=None, quality_intent=100,
                                                report=report).model_key)
        self.assertEqual(['heavy'], report['set_aside'])
        heavy.benchmark_meta['benchmarks'][0]['unified']['capacity'] = 1.5
        self.assertEqual('heavy', _best_by_vram([heavy, light], budget_gb=None,
                                                quality_intent=100).model_key)

    def test_without_capacities_the_former_stages_decide_as_before(self):
        from wama.model_manager.services.model_selector import _quality_ladder
        lot = [self._rated('a', 1100.0, 'aa_elo_text_to_image'),
               self._rated('b', 1300.0, 'aa_elo_text_to_image')]
        self.assertEqual('benchmark', _quality_ladder(lot).stage)

    def test_a_single_rated_model_does_not_win_by_default(self):
        """« Un étage classe s'il compare » (2026-11-10) : one capacity in the lot gives way."""
        from wama.model_manager.services.model_selector import _quality_ladder
        lot = [self._rated('a', 1100.0, 'aa_elo_text_to_image', capacity=0.4),
               self._rated('b', 1300.0, 'aa_elo_text_to_image')]
        self.assertEqual('benchmark', _quality_ladder(lot).stage)
