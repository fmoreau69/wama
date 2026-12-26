"""Tests du manifeste `dataset` rendu exécutable (`wama_data/dataset.py`).

⚠ Le test qui porte ce fichier est `ChaineDeclarativeTest` : il fait le parcours COMPLET depuis
des déclarations — manifeste `dataset` → référentiel → `View` → fonction du catalogue →
`Declaration` d'export → fichier. C'est le premier chemin de bout en bout entièrement déclaratif
du monde Data ; sans lui, « la chaîne est exécutable » resterait une affirmation.

Les autres classes vérifient la doctrine du §9bis : **le manifeste déclare des ATTENTES,
l'importer MESURE L'ÉCART** — jamais l'inverse, qui serait circulaire.
"""
import csv
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from django.test import TestCase

from wama.common.manifests.builtin.dataset import validate_dataset_body

from .dataset import (Discrepancy, _prefix_hint, coordinate_attributes, declared_axes, draft,
                      load, lots_with, path, declared_signals, locate, verify, verify_lots)


def _csv(dossier: Path, name: str, rows) -> Path:
    p = dossier / f"{name}.csv"
    with p.open('w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh)
        w.writerow(['time', 'value'])
        w.writerows(rows)
    return p


def _manifeste(ref: str, ids, type_source='csv'):
    return {'source': {'type': type_source, 'ref': ref, 'license': 'cc0-1.0'},
            'signals': [{'id': i, 'data_type': 'timeseries'} for i in ids]}


class LectureDuManifesteTest(unittest.TestCase):

    def test_chemin_absolu_inchange(self):
        p = path({'source': {'ref': str(Path('/tmp/x.csv').resolve())}})
        self.assertTrue(p.is_absolute())

    def test_chemin_relatif_resolu_sous_la_RACINE_jamais_le_cwd(self):
        # Un manifeste doit être rejouable ailleurs : dépendre du cwd le rendrait valide sur une
        # machine et faux sur une autre, sans que rien ne le dise.
        p = path({'source': {'ref': 'sous/x.csv'}}, root='/base')
        self.assertEqual(p, Path('/base') / 'sous' / 'x.csv')

    def test_source_sans_ref_refusee(self):
        with self.assertRaises(ValueError):
            path({'source': {'type': 'csv'}})

    def test_signaux_declares_dans_l_ordre(self):
        self.assertEqual(declared_signals(_manifeste('x', ['b', 'a'])), ['b', 'a'])


class EcartTest(unittest.TestCase):
    """La confrontation — `probe` seul, sans charger."""

    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.dossier = Path(self._d.name)
        _csv(self.dossier, 'capteur', [(0.0, 1.0), (1.0, 2.0)])

    def tearDown(self):
        self._d.cleanup()

    def test_conforme_quand_tout_est_la(self):
        e = verify(_manifeste('capteur.csv', ['capteur']), self.dossier)
        self.assertTrue(e.compliant, e.render())
        self.assertEqual(e.missing, ())

    def test_un_signal_DECLARE_et_absent_est_un_MANQUANT(self):
        e = verify(_manifeste('capteur.csv', ['capteur', 'gps']), self.dossier)
        self.assertFalse(e.compliant)
        self.assertEqual(e.missing, ('gps',))
        self.assertIn('gps', e.render())

    def test_un_flux_present_NON_declare_ne_rend_PAS_non_conforme(self):
        # Asymétrie voulue : une source peut contenir plus qu'on n'en décrit. Seule la promesse
        # non tenue compte.
        e = verify(_manifeste('capteur.csv', []), self.dossier)
        self.assertTrue(e.compliant)
        self.assertEqual(e.undeclared, ('capteur',))

    def test_source_introuvable_le_DIT(self):
        e = verify(_manifeste('absent.csv', ['x']), self.dossier)
        self.assertFalse(e.compliant)
        self.assertTrue(any('introuvable' in n for n in e.notes), e.notes)

    def test_aucun_lecteur_pour_le_format_le_DIT(self):
        (self.dossier / 'x.inconnu').write_text('rien', encoding='utf-8')
        e = verify(_manifeste('x.inconnu', ['x']), self.dossier)
        self.assertTrue(any('aucun lecteur' in n for n in e.notes), e.notes)

    def test_PROVENANCE_et_CAPACITE_sont_deux_axes_et_ne_se_comparent_PAS(self):
        """⚠ Correction d'une erreur de catégorie que j'avais encodée la veille (§9decies).

        `source.type` dit d'où la donnée VIENT (rtmaps, lsl, csv, db…) ; le format du lecteur dit
        QUI SAIT L'OUVRIR (trip, tabular). Le kind `dataset` réclame en toutes lettres un
        « **reader source-agnostique** » : les deux vocabulaires sont donc **volontairement
        indépendants**, et `reader_for()` ne consulte jamais `source.type`.

        La version précédente rapportait leur différence comme une divergence « garde-fou G1 » —
        elle se déclenchait donc sur TOUT manifeste valide. **Un contrôle qui sonne toujours
        apprend à ignorer le compte-rendu.**
        """
        e = verify(_manifeste('capteur.csv', ['capteur'], type_source='rtmaps'), self.dossier)
        self.assertTrue(e.compliant)
        self.assertEqual(e.reader, 'tabular')      # informatif : qui a lu
        self.assertIn('conforme', e.render())       # et surtout : PAS un écart

    def test_le_rendu_dit_QUI_a_lu(self):
        e = verify(_manifeste('capteur.csv', ['capteur']), self.dossier)
        self.assertIn('tabular', e.render())


class ChargementTest(unittest.TestCase):

    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.dossier = Path(self._d.name)
        _csv(self.dossier, 'capteur', [(0.0, 1.0), (1.0, 2.0), (2.0, 3.0)])

    def tearDown(self):
        self._d.cleanup()

    def test_on_ne_rend_JAMAIS_le_referentiel_seul(self):
        # ① : ignorer l'écart doit être un geste délibéré, pas une distraction.
        resultat = load(_manifeste('capteur.csv', ['capteur']), self.dossier)
        self.assertEqual(len(resultat), 2)
        ref, ecart = resultat
        self.assertEqual(ref.names, ['capteur'])
        self.assertIsInstance(ecart, Discrepancy)

    def test_un_ecart_n_est_PAS_une_erreur_par_defaut(self):
        # Un corpus réel est hétérogène : refuser une passation partielle rendrait le manifeste
        # inutilisable. On charge ce qui est là, on RAPPORTE le reste.
        ref, ecart = load(_manifeste('capteur.csv', ['capteur', 'gps']), self.dossier)
        self.assertEqual(ref.names, ['capteur'])
        self.assertEqual(ecart.missing, ('gps',))

    def test_strict_refuse_une_promesse_non_tenue(self):
        with self.assertRaises(ValueError) as ctx:
            load(_manifeste('capteur.csv', ['capteur', 'gps']), self.dossier, strict=True)
        self.assertIn('gps', str(ctx.exception))

    def test_source_introuvable_leve_meme_sans_strict(self):
        # Distinguer « il manque un signal » (on continue) de « il n'y a rien à ouvrir » (on lève).
        with self.assertRaises(ValueError):
            load(_manifeste('absent.csv', ['x']), self.dossier)

    def test_seuls_les_signaux_DECLARES_sont_charges(self):
        _csv(self.dossier, 'autre', [(0.0, 9.0)])
        ref, _ = load(_manifeste('capteur.csv', ['capteur']), self.dossier)
        self.assertNotIn('autre', ref.names)

    def test_le_referentiel_est_reellement_interrogeable(self):
        ref, _ = load(_manifeste('capteur.csv', ['capteur']), self.dossier)
        self.assertEqual(ref.span(), (0.0, 2.0))
        self.assertIsNotNone(ref.at('capteur', 1.0))


class ChaineDeclarativeTest(unittest.TestCase):
    """⚠ LE test : manifeste → référentiel → Vue → fonction → export, sans une ligne impérative."""

    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.dossier = Path(self._d.name)
        _csv(self.dossier, 'vitesse',
             [(float(i), 40.0 if 3 <= i <= 6 else 5.0) for i in range(12)])

    def tearDown(self):
        self._d.cleanup()

    def test_le_manifeste_declare_est_VALIDE_par_son_kind(self):
        # La déclaration utilisée ici doit passer la validation officielle du kind, sinon le test
        # prouverait un chemin que le corpus n'accepterait pas.
        self.assertEqual(validate_dataset_body(_manifeste('vitesse.csv', ['vitesse'])), [])

    def test_de_la_DECLARATION_au_FICHIER(self):
        from .core.export import Column, Declaration, Identity, render
        from .functions.io.export import exporter_frames
        from .view import DerivedColumn, Track, View, apply

        # ① le jeu — une déclaration
        ref, ecart = load(_manifeste('vitesse.csv', ['vitesse']), self.dossier)
        self.assertTrue(ecart.compliant, ecart.render())

        # ② ce qu'on regarde — une déclaration
        view = View(name='exploration', tracks=(Track('vitesse'),),
                  derived=(DerivedColumn('calc_rolling', 'vitesse',
                                           {'window_s': 2.0, 'column': 'value'}),))
        resultat = apply(view, ref)
        self.assertIn('value_mean', resultat.tables['vitesse'].df.columns)

        # ③ ce qu'on livre — une déclaration
        decl = Declaration(
            name='livrable',
            columns=(Column('vitesse', 'time'), Column('vitesse', 'value'),
                      Column('vitesse', 'value_mean')),
            identity=Identity(('trip_id',)))
        fichiers = exporter_frames([decl], {'A': resultat.tables}, {'A': {'trip_id': 'ESSAI'}})

        text = render(fichiers[0])
        self.assertTrue(text.startswith(
            'trip_id;vitesse.time;vitesse.value;vitesse.value_mean'))
        self.assertEqual(len(text.strip().split('\n')), 13)   # en-tête + 12 lignes

    def test_les_TROIS_declarations_font_l_aller_retour_JSON(self):
        # Le corollaire de §9quater.5 : ce qu'on persiste, c'est la déclaration. Si l'une des
        # trois ne survivait pas à un aller-retour, la chaîne ne serait pas rejouable.
        import json

        from .core.export import Column, Declaration, Identity, declaration_from_dict
        from .view import Track, View, from_dict

        manifeste = _manifeste('vitesse.csv', ['vitesse'])
        view = View(name='v', tracks=(Track('vitesse'),))
        decl = Declaration(name='d', columns=(Column('vitesse', 'time'),),
                           identity=Identity(()))

        self.assertEqual(json.loads(json.dumps(manifeste)), manifeste)
        self.assertEqual(from_dict(json.loads(json.dumps(view.to_dict()))), view)
        self.assertEqual(declaration_from_dict(json.loads(json.dumps(decl.to_dict()))), decl)


class SituerLesAxesTest(unittest.TestCase):
    """Le plan d'expérience confronté à la source — `WAMA_DATA_WORLD §13`.

    ⭐ Ces tests encodent un RELEVÉ, pas une convention : un `.trip` de 2019 range déjà ses
    coordonnées dans `MetaTripDatas`, **sans préfixe** (`scenario`, `participant_id`). Les trois
    graphies acceptées ne sont donc pas une commodité, elles sont la condition pour que WAMA
    reconnaisse les corpus qui existaient avant lui.
    """

    AXES = [{'key': 'passation', 'role': 'observation', 'source_key': 'participant_id'},
            {'key': 'scenario', 'role': 'factor', 'crosses': 'passation'},
            {'key': 'groupe', 'role': 'factor', 'contains': 'passation'}]

    def test_la_convention_wama_prefixee_est_lue(self):
        trouvees, absents = locate(self.AXES, {'axe.scenario': 'nuit'})
        self.assertEqual(trouvees['scenario'], 'nuit')

    def test_la_convention_SANS_prefixe_de_l_outil_d_origine_est_lue_aussi(self):
        trouvees, _ = locate(self.AXES, {'scenario': 'Test'})
        self.assertEqual(trouvees['scenario'], 'Test')

    def test_un_alias_declare_rattrape_un_nom_divergent(self):
        # Mesuré : l'unité d'observation se range sous `participant_id`, dont la VALEUR nomme
        # pourtant une passation (`Passation_01`).
        trouvees, _ = locate(self.AXES, {'participant_id': 'Passation_01'})
        self.assertEqual(trouvees['passation'], 'Passation_01')

    def test_le_prefixe_wama_prime_sur_la_forme_nue(self):
        trouvees, _ = locate(self.AXES, {'axe.scenario': 'nuit', 'scenario': 'jour'})
        self.assertEqual(trouvees['scenario'], 'nuit')

    def test_un_axe_sans_coordonnee_est_NOMME_pas_devine(self):
        _, absents = locate(self.AXES, {'scenario': 'Test'})
        self.assertEqual(absents, ['passation', 'groupe'])

    def test_aucun_axe_declare_ne_produit_aucun_manque(self):
        self.assertEqual(locate([], {'scenario': 'Test'}), ({}, []))

    def test_un_axe_sans_cle_est_ignore_pas_planté(self):
        self.assertEqual([a['key'] for a in declared_axes({'axes': [{'role': 'factor'},
                                                                   {'key': 'p'}]})], ['p'])


class AllerRetourDesCoordonneesTest(unittest.TestCase):
    """⭐ L'aller-retour COMPLET des coordonnées d'axes : écrites dans le conteneur, relues par
    `locate()`. Sans lui, « le `.wdat` porte son rangement » resterait une affirmation.

    C'est le quick win ④ (`WAMA_DATA_WORLD §13.12`), et il ne demandait **aucun changement de
    schéma** : `Context.attributes` alimente déjà `WamaMeta`, et les quatre lecteurs exposent déjà
    `SourceInfo.attributes`.
    """

    AXES = [{'key': 'passation', 'role': 'observation'},
            {'key': 'scenario', 'role': 'factor', 'crosses': 'passation'}]

    def test_la_forme_canonique_est_prefixee(self):
        self.assertEqual(coordinate_attributes({'passation': 'P01'}),
                         {'axe.passation': 'P01'})

    def test_une_valeur_absente_devient_une_chaine_vide_pas_None(self):
        # `WamaMeta.value` est du TEXT : y écrire None donnerait 'None' à la relecture.
        self.assertEqual(coordinate_attributes({'groupe': None}), {'axe.groupe': ''})

    def test_ecrites_dans_un_wdat_elles_sont_RELUES(self):
        from .containers import Context, write
        from .core.temporal import Signal, SignalMeta, TemporalReferential
        from . import sources

        ref = TemporalReferential(name='essai')
        ref.add(Signal(SignalMeta(name='vitesse'), [0.0, 0.1],
                       lambda i0, i1: [{'time': 0.0, 'v': 1.0}, {'time': 0.1, 'v': 2.0}][i0:i1]))

        coords = {'passation': 'Passation_01', 'scenario': 'nuit'}
        with tempfile.TemporaryDirectory() as d:
            cible = Path(d) / 'essai.wdat'
            write(ref, cible, context=Context(
                author='test', attributes=coordinate_attributes(coords)))

            trouvees, absents = locate(self.AXES, sources.probe(cible).attributes)

        self.assertEqual(trouvees, coords)
        self.assertEqual(absents, [])

    def test_les_metas_TECHNIQUES_ne_sont_jamais_prises_pour_des_axes(self):
        # `WamaMeta` est un espace PARTAGÉ : `format`, `schema_version`, `created_at` y vivent.
        # C'est la raison d'être du préfixe (D21) — sans lui, un axe nommé `format` les capterait.
        axes = [{'key': 'format', 'role': 'observation'}]
        trouvees, absents = locate(axes, {'format': 'wdat', 'axe.format': 'A4'})
        self.assertEqual(trouvees, {'format': 'A4'})
        self.assertEqual(absents, [])


class EcartDesAxesTest(unittest.TestCase):
    """L'écart PORTE les axes — et un axe sans coordonnée n'est jamais un verdict."""

    def test_un_axe_sans_coordonnee_ne_rend_PAS_l_ecart_non_conforme(self):
        # Tous les axes ne sont pas des coordonnées de conteneur : une fenêtre d'analyse indexe
        # des LIGNES. Sonner dessus ferait sonner le contrôle sur tout manifeste correct.
        e = Discrepancy(axes_without_coordinate=('fenetre',))
        self.assertTrue(e.compliant)

    def test_le_rendu_montre_les_coordonnees_situees(self):
        e = Discrepancy(coordinates=(('scenario', 'Test'),))
        self.assertIn('scenario=Test', e.render())

    def test_le_rendu_nomme_les_axes_sans_coordonnee(self):
        e = Discrepancy(axes_without_coordinate=('groupe',))
        self.assertIn('groupe', e.render())


class IndiceDePrefixeTest(unittest.TestCase):
    """⚠ Défaut RÉEL du lecteur `.trip`, mesuré le 2026-08-26 (D31) : `probe()` liste des noms de
    TABLE (`data_X`), `read()` rend des signaux au nom du CATALOGUE (`X`). Un auteur de manifeste
    lit le catalogue — il écrira donc toujours la mauvaise forme. On NOMME la cause au lieu
    d'annoncer « tout est absent » sur un fichier qui contient tout."""

    def test_un_ecart_total_recouvert_par_un_prefixe_est_EXPLIQUE(self):
        notes = _prefix_hint(('CADISP', 'BIOPAC_MP150'),
                                   {'event_CADISP', 'data_BIOPAC_MP150'})
        self.assertEqual(len(notes), 1)
        self.assertIn('PRÉFIXÉ', notes[0])
        # L'exemple montré est le PREMIER manquant, dans l'ordre du manifeste.
        self.assertIn('event_CADISP', notes[0])

    def test_l_exemple_traverse_les_familles(self):
        notes = _prefix_hint(('BIOPAC_MP150',), {'data_BIOPAC_MP150'})
        self.assertIn('data_BIOPAC_MP150', notes[0])

    def test_un_manque_REEL_ne_declenche_aucun_indice(self):
        # Si un seul des manquants n'est pas recouvert, l'explication serait fausse : on se tait.
        self.assertEqual(_prefix_hint(('CADISP', 'ABSENT_PARTOUT'), {'event_CADISP'}), ())

    def test_aucun_manquant_aucun_indice(self):
        self.assertEqual(_prefix_hint((), {'data_X'}), ())


if __name__ == '__main__':
    unittest.main()


class ConnectedCorpusTest(unittest.TestCase):
    """Le manifeste et N bases CONNECTÉES (question de Fabien du 2026-12-20) : le brouillon tiré
    d'une connexion, et l'écart entre un manifeste existant et ces bases. L'exemple : une petite
    expérimentation, deux participants, deux scénarios, une passation qui manque."""

    AXES = [{'key': 'participant', 'role': 'observation', 'source_key': 'participant_id'},
            {'key': 'scenario', 'role': 'factor', 'crosses': 'participant'},
            {'key': 'groupe', 'role': 'factor', 'contains': 'participant'}]

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self._base('P01', 'ville', 'jeunes', cardiac=True)
        self._base('P01', 'route', 'jeunes')
        self._base('P02', 'ville', 'seniors')

    def _base(self, participant, scenario, group, cardiac=False):
        from .containers import Context, write
        from .core.temporal import Signal, SignalMeta, TemporalReferential
        ref = TemporalReferential(name=f'{participant}_{scenario}')
        for name in ['vitesse'] + ['ecg'] * cardiac:
            ref.add(Signal(SignalMeta(name=name, data_type='timeseries'), [0.0, 0.1],
                           lambda i0, i1: [{'time': 0.0, 'v': 1.0}, {'time': 0.1, 'v': 2.0}][i0:i1]))
        write(ref, self.root / f'{participant}_{scenario}.wdat', context=Context(attributes={
            'participant_id': participant, 'scenario': scenario, 'groupe': group}))

    def _lots(self):
        from .functions.io.connector import connect
        return connect(self.root)

    def test_a_draft_is_a_valid_manifest_that_its_own_bases_hold(self):
        from wama.common.manifests.ingest import validate
        proposal = draft(self._lots(), 'essai', axes=self.AXES)
        self.assertEqual(validate(proposal.manifest), [])
        body = proposal.manifest['body']
        self.assertEqual({a['key']: a.get('levels') for a in body['axes']},
                         {'participant': None, 'scenario': ['route', 'ville'],
                          'groupe': ['jeunes', 'seniors']})
        # Le flux que toutes ne portent pas est compté, pas promis : les bases tiennent le brouillon.
        self.assertEqual(proposal.partial_streams, {'ecg': 1})
        self.assertEqual([s['id'] for s in body['signals']], ['vitesse'])
        self.assertTrue(verify_lots(body, self._lots()).compliant)
        self.assertEqual(proposal.untyped, ())

    def test_a_draft_counts_the_attributes_and_gives_none_a_role(self):
        proposal = draft(self._lots(), 'essai')
        self.assertEqual(proposal.attributes['participant_id'], {'P01': 2, 'P02': 1})
        self.assertNotIn('axes', proposal.manifest['body'])

    def test_an_axis_no_base_locates_is_refused_with_what_they_carry(self):
        with self.assertRaisesRegex(ValueError, 'age.*participant_id'):
            draft(self._lots(), 'essai', axes=[{'key': 'age', 'role': 'attribute'}])

    def test_the_missing_session_is_named(self):
        body = draft(self._lots(), 'essai', axes=self.AXES).manifest['body']
        gap = verify_lots(body, self._lots())
        self.assertEqual(gap.missing_crossings, (('P02', 'scenario', 'route'),))
        # Une expérimentation en cours reste conforme : le manque se dit, il ne bloque pas.
        self.assertTrue(gap.compliant, gap.render())
        self.assertIn('P02', gap.render())

    def test_a_base_that_leaves_the_manifest_is_named(self):
        body = draft(self._lots(), 'essai', axes=self.AXES).manifest['body']
        self._base('P02', 'nuit', 'jeunes')
        gap = verify_lots(body, self._lots())
        self.assertEqual(gap.unknown_levels, (('scenario', 'nuit', 'P02_nuit'),))
        self.assertEqual(gap.contradictions, (('P02', 'groupe', ('jeunes', 'seniors')),))
        self.assertFalse(gap.compliant)

    def test_a_draft_of_one_file_opens_that_file(self):
        from .functions.io.connector import connect
        body = draft(connect(self.root / 'P01_ville.wdat'), 'essai').manifest['body']
        ref, gap = load(body)
        self.assertTrue(gap.compliant)
        self.assertEqual(sorted(ref.names), ['ecg', 'vitesse'])

    def test_a_draft_counts_no_technical_attribute(self):
        self.assertEqual(sorted(draft(self._lots(), 'essai').attributes),
                         ['groupe', 'participant_id', 'scenario', 'trip_id'])

    def test_what_no_base_locates_is_said_and_never_passes_for_checked(self):
        # Vécu à la relecture du 2026-12-24 : un attribut mal nommé se lisait « conforme ».
        wrong = [{**self.AXES[0], 'source_key': 'sujet'}, self.AXES[1]]
        gap = verify_lots({'axes': wrong}, self._lots())
        self.assertEqual([axis for axis, _ in gap.unlocated], ['participant'])
        self.assertIn('« participant » : situé par aucune base', gap.render())

    def test_a_nested_plan_is_checked_at_every_level(self):
        # passation ⊂ participant ⊂ groupe : l'unité d'observation n'est pas la seule jugée.
        self._base('P01', 'nuit', 'seniors')
        axes = [{'key': 'trip_id', 'role': 'observation'},
                {'key': 'participant', 'role': 'factor', 'source_key': 'participant_id',
                 'contains': 'trip_id'},
                {'key': 'groupe', 'role': 'factor', 'contains': 'participant'}]
        self.assertEqual(verify_lots({'axes': axes}, self._lots()).contradictions,
                         (('P01', 'groupe', ('jeunes', 'seniors')),))

    def test_an_axis_no_base_locates_expects_no_crossing(self):
        # Une fenêtre d'analyse indexe des lignes, pas des bases : rien à compter.
        window = {'key': 'fenetre', 'role': 'factor', 'crosses': 'participant', 'levels': ['0_15']}
        gap = verify_lots({'axes': [self.AXES[0], window]}, self._lots())
        self.assertEqual(gap.missing_crossings, ())

    def test_two_bases_of_the_same_place_in_the_design_are_named_without_being_a_fault(self):
        # A recording and the base drawn from it, or a session deposited twice.
        body = draft(self._lots(), 'essai', axes=self.AXES).manifest['body']
        self.assertEqual((), verify_lots(body, self._lots()).same_coordinates)
        (self.root / 'copie.wdat').write_bytes((self.root / 'P01_ville.wdat').read_bytes())
        gap = verify_lots(body, self._lots())
        self.assertEqual([('P01_ville', 'copie')], [tuple(sorted(n)) for _, n in gap.same_coordinates])
        self.assertTrue(gap.compliant, gap.render())
        self.assertIn('mêmes coordonnées', gap.render())
        # Bases the manifest places nowhere are not « the same » : nothing was compared.
        self.assertEqual((), verify_lots({'signals': []}, self._lots()).same_coordinates)

    def test_levels_declared_as_numbers_are_compared_as_numbers_and_only_those(self):
        self._base('P03', '50', 'jeunes')
        self._base('P04', '50,0', 'jeunes')
        lots = [lot for lot in self._lots() if lot.name[:3] in ('P03', 'P04')]
        def gap(levels):
            return verify_lots({'axes': [self.AXES[0], {**self.AXES[1], 'levels': levels}]}, lots)
        self.assertEqual(((), ()), (gap([50.0]).unknown_levels, gap([50.0]).missing_crossings))
        self.assertEqual((('scenario', '50', 'P03_50'),), gap([70, 50.5, 5]).unknown_levels[:1])
        self.assertEqual((('scenario', '50,0', 'P04_50,0'),), gap(['50']).unknown_levels)

    def test_the_bases_holding_a_declared_nature_are_named_with_the_place(self):
        body = {'signals': [{'id': 'ecg', 'data_type': 'timeseries', 'nature': {'v': 'cardiac'}},
                            {'id': 'vitesse', 'data_type': 'timeseries', 'nature': 'vehicle'}]}
        self.assertEqual(lots_with(body, self._lots(), 'cardiac'), {'P01_ville': [('ecg', 'v')]})
        self.assertEqual(sorted(lots_with(body, self._lots(), 'vehicle')),
                         ['P01_route', 'P01_ville', 'P02_ville'])
        self.assertEqual(lots_with(body, self._lots(), 'gaze'), {})

    def test_a_draft_never_guesses_a_nature_and_keeps_the_one_it_is_given(self):
        from wama.common.manifests.ingest import validate
        from .functions.io.connector import connect
        one = connect(self.root / 'P01_ville.wdat')     # holds a stream NAMED `ecg`
        self.assertFalse([s for s in draft(one, 'essai').manifest['body']['signals'] if 'nature' in s])
        given = draft(one, 'essai', natures={'ecg': {'v': 'cardiac'}})
        self.assertEqual(validate(given.manifest), [])
        self.assertEqual(lots_with(given.manifest['body'], one, 'cardiac'), {'P01_ville': [('ecg', 'v')]})
        with self.assertRaisesRegex(ValueError, 'ecg'):  # a stream that not every base holds
            draft(self._lots(), 'essai', natures={'ecg': 'cardiac'})

    def test_a_declared_type_the_base_contradicts_is_named_and_a_finer_one_is_not(self):
        lots = self._lots()
        wrong = verify_lots({'signals': [{'id': 'vitesse', 'data_type': 'events'}]}, lots)
        self.assertFalse(wrong.compliant)
        self.assertEqual(wrong.bases[0][1].mistyped, (('vitesse', 'events', 'timeseries'),))
        self.assertIn('« vitesse » déclaré events', wrong.render())
        finer = {'source': {'ref': str(self.root / 'P01_ville.wdat')},
                 'signals': [{'id': 'vitesse', 'data_type': 'geo_track'}]}
        self.assertTrue(verify(finer).compliant, verify(finer).render())
        self.assertFalse(verify({**finer, 'signals': [{'id': 'vitesse', 'data_type': 'events'}]}).compliant)

    def test_a_nature_on_a_column_the_stream_does_not_have_is_named(self):
        """The manifest says « the column `v` of `ecg` is cardiac » : a base whose `ecg` has no such column
        does not hold a cardiac signal, and the gap names it (2026-12-25)."""
        def body(column):
            return {'signals': [{'id': 'ecg', 'data_type': 'timeseries', 'nature': {column: 'cardiac'}}]}
        one = [lot for lot in self._lots() if lot.name == 'P01_ville']
        self.assertTrue(verify_lots(body('v'), one).compliant)
        wrong = verify_lots(body('heart'), one)
        self.assertFalse(wrong.compliant)
        self.assertEqual((('ecg', 'heart'),), wrong.bases[0][1].misplaced)
        self.assertIn('« ecg » n\'a pas la colonne « heart »', wrong.render())
        self.assertEqual({}, lots_with(body('heart'), one, 'cardiac'))
        alone = verify({'source': {'ref': str(self.root / 'P01_ville.wdat')}, **body('heart')})
        self.assertFalse(alone.compliant)
        self.assertIn('« heart », absente du flux', alone.render())
        # A reader that does not say its columns is never caught out by this.
        one[0].columns = {}
        self.assertTrue(verify_lots(body('heart'), one).compliant)
        self.assertEqual({'P01_ville': [('ecg', 'heart')]}, lots_with(body('heart'), one, 'cardiac'))

    def test_the_command_proposes_and_confronts(self):
        import io
        import json
        from django.core.management import call_command
        out = io.StringIO()
        call_command('draft_dataset', str(self.root), key='essai', stdout=out, stderr=io.StringIO(),
                     axis=['participant:observation:participant_id',
                           'scenario:factor:crosses=participant'])
        manifest = json.loads(out.getvalue())
        self.assertEqual(manifest['key'], 'essai')
        self.assertEqual(manifest['body']['axes'][1]['crosses'], 'participant')
        self._base('P03', 'nuit', 'jeunes')
        with tempfile.TemporaryDirectory() as d:
            existing = Path(d) / 'essai.json'
            existing.write_text(json.dumps(manifest), encoding='utf-8')
            out = io.StringIO()
            call_command('draft_dataset', str(self.root), against=str(existing), stdout=out)
            self.assertIn('nuit', out.getvalue())
            manifest['body']['signals'] = [{'id': 'ecg', 'data_type': 'timeseries', 'nature': 'cardiac'}]
            existing.write_text(json.dumps(manifest), encoding='utf-8')
            out = io.StringIO()
            call_command('draft_dataset', str(self.root), against=str(existing), containing='cardiac',
                         stdout=out)
        self.assertIn('1 base(s) sur 4', out.getvalue())
        self.assertIn('P01_ville : ecg', out.getvalue())


class DescribeDatabasesToolTest(TestCase):
    """The assistant's tool of the Data world (`assistant_tools.describe_databases`, 2026-12-25), through the
    real gate. Its answer may be read by a REMOTE model: it holds the structure and the NAME of the databases
    (Fabien, 2026-12-26: the profile's privacy setting decides what a name may tell), never a value (§13.6)."""

    VALUES = ('P01', 'P02', 'ville', 'route', 'nuit', 'jeunes', 'seniors')
    NAMES = ('P01_ville', 'P01_route', 'P02_ville', 'P02_nuit', 'P09_cassee')
    _base = ConnectedCorpusTest._base

    def setUp(self):
        from django.contrib.auth.models import User
        from wama.filemanager.models import MountedFolder
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / 'essai'
        self.root.mkdir()
        self._base('P01', 'ville', 'jeunes', cardiac=True)
        self._base('P01', 'route', 'jeunes')
        self._base('P02', 'ville', 'seniors')
        self.user = User.objects.create_user('data-tool')
        self.stranger = User.objects.create_user('data-stranger')
        mount = MountedFolder.objects.create(user=self.user, name='Essais', local_path=folder.name)
        self.place = f'mounts/{mount.pk}/essai'

    def _ask(self, user=None, **args):
        from wama.tool_api import execute_tool
        return execute_tool('describe_databases', {'path': self.place, **args}, user or self.user)

    def _save_dataset(self, **extra):
        import json
        from .functions.io.connector import connect
        from wama.common.services import user_datasets
        manifest = draft(connect(self.root), 'essai-outil', axes=ConnectedCorpusTest.AXES).manifest
        manifest['body'].update(extra)
        user_datasets.save(self.user, json.dumps(manifest))

    def _holds_no_value(self, answer):
        import json
        text = json.dumps(answer, ensure_ascii=False)
        for name in self.NAMES:
            text = text.replace(name, '')
        self.assertEqual([], [v for v in self.VALUES if v in text], text)
        self.assertNotIn(str(self.root.parent), text, 'where the folder stands on the server is not said')

    def test_a_folder_is_described_without_any_value(self):
        answer = self._ask()
        self.assertEqual((3, ['wdat']), (answer['databases'], answer['formats']), answer)
        self.assertEqual([{'id': 'vitesse', 'data_type': 'timeseries'}], answer['signals'])
        self.assertEqual(['P01_route', 'P01_ville', 'P02_ville'], sorted(answer['names']))
        self.assertEqual({'ecg': ['P01_ville']}, answer['partial_signals'])
        counted = {a['name']: a['distinct_values'] for a in answer['attributes']}
        self.assertEqual((2, 2, 2), tuple(counted[k] for k in ('participant_id', 'scenario', 'groupe')))
        self._holds_no_value(answer)

    def test_the_comparison_names_signals_and_counts_the_rest(self):
        self._save_dataset()
        self._base('P02', 'nuit', 'jeunes')
        answer = self._ask(dataset='essai-outil')
        gap = answer['comparison']
        self.assertFalse(gap['compliant'])
        self.assertEqual({'scenario': 1}, gap['missing_crossings'], gap)
        self.assertEqual({'scenario': 1}, gap['unknown_levels'])
        self.assertEqual({'groupe': 1}, gap['contradictions'])
        self.assertEqual([], gap['same_place_in_design'])
        self._holds_no_value(answer)

    def test_every_gap_names_the_databases_it_concerns(self):
        """Without their names, nobody knows which database is spoken of (Fabien, 2026-12-26)."""
        self._save_dataset(signals=[{'id': 'ecg', 'data_type': 'events', 'nature': 'cardiac'},
                                    {'id': 'vitesse', 'data_type': 'timeseries', 'nature': {'zz': 'cardiac'}}])
        (self.root / 'P09_cassee.wdat').write_bytes(b'not a database')
        answer = self._ask(dataset='essai-outil')
        gap = answer['comparison']
        self.assertFalse(gap['compliant'])
        self.assertEqual(['P01_route', 'P02_ville'], sorted(gap['missing_signals']['ecg']))
        self.assertEqual([('ecg', ['P01_ville'])], [(m['signal'], m['databases']) for m in gap['mistyped_signals']])
        self.assertEqual([{'signal': 'vitesse', 'column': 'zz', 'databases': 'all'}], gap['misplaced_natures'],
                         'whatever makes it not compliant is told')
        self.assertEqual(['P09_cassee.wdat'], answer['not_readable'])
        for said in (answer, self._ask(dataset='essai-outil', nature='cardiac')):
            self._holds_no_value(said)

    def test_the_databases_holding_a_nature_are_named_and_an_undeclared_nature_is_said(self):
        self._save_dataset(signals=[{'id': 'ecg', 'data_type': 'timeseries', 'nature': 'cardiac'}])
        found = self._ask(dataset='essai-outil', nature='cardiac')
        self.assertEqual((['P01_ville'], True), (found['containing']['names'], found['declared']), found)
        twin = self.root / 'autre' / 'P01_ville.wdat'
        twin.parent.mkdir()
        twin.write_bytes((self.root / 'P01_ville.wdat').read_bytes())
        both = self._ask(dataset='essai-outil', nature='cardiac')
        self.assertEqual((4, 2), (both['databases'], both['containing']['count']), 'two databases of one name are two')
        self.assertEqual(['P01_ville.wdat', 'autre/P01_ville.wdat'], sorted(both['containing']['names']))
        same = self._ask(dataset='essai-outil')['comparison']['same_place_in_design']
        self.assertEqual([['P01_ville.wdat', 'autre/P01_ville.wdat']], [sorted(names) for names in same])
        absent = self._ask(dataset='essai-outil', nature='gaze')
        self.assertEqual((0, False), (absent['containing']['count'], absent['declared']), absent)
        for wrong in ({'nature': 'cardiac'}, {'dataset': 'essai-outil', 'nature': 'zzz'}):
            self.assertIn('error', self._ask(**wrong))

    def test_only_its_owner_reads_a_connected_folder_and_a_dataset(self):
        from django.contrib.auth.models import AnonymousUser
        self._save_dataset()
        for user in (self.stranger, AnonymousUser()):
            self.assertIn('error', self._ask(user))
        self.assertIn('essai-outil', self._ask(self.stranger, dataset='essai-outil')['error'])
        self.assertIn('error', self._ask(path=self.place + '/../..'))

    def test_one_database_answers_and_a_folder_too_large_or_a_damaged_file_says_so(self):
        self.assertEqual(1, self._ask(path=self.place + '/P01_ville.wdat')['databases'])
        with mock.patch('wama_data.assistant_tools.MAX_BASES', 2):
            self.assertIn('3 bases', self._ask()['error'])
        (self.root / 'cassee.wdat').write_bytes(b'not a database')
        answer = self._ask()
        self.assertEqual((3, ['cassee.wdat']), (answer['databases'], answer['not_readable']))
        with mock.patch('wama_data.functions.io.connector.connect', side_effect=OSError(str(self.root))):
            refused = self._ask()['error']
        self.assertIn('illisible', refused)
        self.assertNotIn(str(self.root), refused)
