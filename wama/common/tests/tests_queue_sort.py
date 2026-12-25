"""Tri + filtre COMMUNS de la file (`common/utils/queue_view.apply_queue_sort_filter`).

POURQUOI CE FICHIER (2026-08-27). Quatre apps triaient leur `batches_list` en dur JUSTE
AVANT d'appeler cette brique, qui re-trie INCONDITIONNELLEMENT (`q_sort` vaut au minimum
`'recent'`, et `.sort()` n'est sous aucune garde). Ce code était donc MORT : il s'exécutait,
coûtait, et n'avait aucun effet observable. `c9408354` en a retiré 3 (enhancer ×2,
synthesizer ×1), le 4ᵉ (avatarizer) a suivi. Rien n'empêchait le 5ᵉ.

Un tri mort ne plante pas, ne se voit pas dans l'UI et ne laisse pas de trace : seule une
ASSERTION peut le tenir dehors. D'où les deux familles ci-dessous —
  * `TriEtFiltre*` : la brique fait-elle ce qu'elle promet, sur les 5 tris × 5 filtres ;
  * `GardeTriMort` : aucune app ne re-trie avant de l'appeler.
"""
from datetime import timedelta
from types import SimpleNamespace

from django.test import RequestFactory, SimpleTestCase
from django.utils import timezone

from wama.common.utils.queue_view import STATUS_FILTERS, apply_queue_sort_filter

TRIS = ['recent', 'oldest', 'name', 'batches_first', 'singles_first']
FILTRES = ['all', 'draft', 'running', 'success', 'failure']


def _entree(ident, nom, total, age_min, succes=0, en_cours=0, echecs=0):
    """Une entrée de `batches_list` telle que les vues la construisent."""
    return {
        'obj': SimpleNamespace(id=ident, total=total,
                               created_at=timezone.now() - timedelta(minutes=age_min)),
        'nom': nom,
        'success_count': succes, 'running_count': en_cours, 'failure_count': echecs,
    }


def _jeu():
    """4 entrées : deux LOTS et deux CARDS, âges / noms / types volontairement décorrélés.

    Décorrélés à dessein, et le premier jet ne l'était pas ASSEZ : avec des cards toutes
    plus récentes que les lots, `singles_first` rendait le MÊME ordre que `recent` par pure
    coïncidence, et la garde ci-dessous a échoué sur une donnée dégénérée — pas sur un
    défaut du code. D'où une card (#2) intercalée entre les deux lots : aucun des cinq tris
    ne peut plus coïncider avec un autre par accident.
    """
    return [
        _entree(1, 'delta', total=3, age_min=30, succes=3),               # lot, milieu
        _entree(2, 'alpha', total=1, age_min=40, en_cours=1),             # card, AVANT un lot
        _entree(3, 'charlie', total=5, age_min=50, succes=1, echecs=1),   # lot, le + vieux
        _entree(4, 'bravo', total=1, age_min=1),                          # card, le + récent
    ]


def _appliquer(tri=None, filtre=None, entrees=None, session=None):
    requete = RequestFactory().get('/', {k: v for k, v in
                                         (('sort', tri), ('filter', filtre)) if v})
    requete.session = {} if session is None else session
    return apply_queue_sort_filter(requete, entrees if entrees is not None else _jeu(),
                                   name_of=lambda b: b['nom'])


class TriEtFiltreTests(SimpleTestCase):
    """Les 5 tris et les 5 filtres exposés par `_queue_toolbar.html`."""

    def test_les_cinq_tris_du_toolbar_sont_tous_reconnus(self):
        # Un tri absent du dictionnaire retomberait SILENCIEUSEMENT sur `recent`
        # (`_sorters.get(q_sort, _sorters['recent'])`) : la liste déroulante proposerait
        # une option sans effet, exactement le mode de panne muet que ce fichier traque.
        par_defaut = [e['obj'].id for e in _appliquer('recent')[0]]
        for tri in TRIS:
            ordre = [e['obj'].id for e in _appliquer(tri)[0]]
            if tri == 'recent':
                continue
            self.assertNotEqual(
                ordre, par_defaut,
                f"le tri '{tri}' rend le MÊME ordre que 'recent' — il n'est probablement "
                f"pas reconnu et retombe sur le défaut")

    def test_recent_va_du_plus_recent_au_plus_ancien(self):
        ordre = [e['obj'].id for e in _appliquer('recent')[0]]
        self.assertEqual(ordre, [4, 1, 2, 3])

    def test_oldest_est_exactement_l_inverse_de_recent(self):
        self.assertEqual([e['obj'].id for e in _appliquer('oldest')[0]],
                         list(reversed([e['obj'].id for e in _appliquer('recent')[0]])))

    def test_name_suit_name_of_et_non_la_date(self):
        self.assertEqual([e['nom'] for e in _appliquer('name')[0]],
                         ['alpha', 'bravo', 'charlie', 'delta'])

    def test_batches_first_place_les_lots_avant_les_cards(self):
        entrees = _appliquer('batches_first')[0]
        totaux = [e['obj'].total > 1 for e in entrees]
        self.assertEqual(totaux, [True, True, False, False])
        # …et, à type égal, reste chronologique décroissant.
        self.assertEqual([e['obj'].id for e in entrees], [1, 3, 4, 2])

    def test_singles_first_place_les_cards_avant_les_lots(self):
        entrees = _appliquer('singles_first')[0]
        self.assertEqual([e['obj'].total > 1 for e in entrees], [False, False, True, True])

    def test_un_tri_inconnu_retombe_sur_recent_sans_lever(self):
        entrees, tri, _ = _appliquer('n_importe_quoi')
        self.assertEqual([e['obj'].id for e in entrees], [4, 1, 2, 3])
        # Changé le 2026-12-25 : la valeur était RENVOYÉE telle quelle, et écrite dans le script de
        # la barre (`onchange`) — ce qui vient de l'adresse n'y retourne plus que s'il est connu.
        self.assertEqual(tri, 'recent')
        session = {}
        _, tri, filtre = _appliquer("x');alert(1);//", "running,x');alert(1);//", session=session)
        self.assertEqual(('recent', 'running'), (tri, filtre))
        self.assertEqual({'q_sort': 'recent', 'q_filter': 'running'}, session)

    def test_the_chosen_statuses_add_up(self):
        """2026-12-25 (demande de Fabien du 2026-12-20 : « à choix multiple ») : an entry passes when it
        carries ONE of the chosen statuses ; none, all of them, or nothing known = the whole queue."""
        def shown(value):
            entries, _, kept = _appliquer('recent', value)
            return {e['obj'].id for e in entries}, kept
        self.assertEqual(({2, 3}, 'running,failure'), shown('failure,running'))
        self.assertEqual(({1, 2, 3}, 'running,success'), shown('running,success'))
        for whole in ('all', 'unknown', ',', ','.join(STATUS_FILTERS)):
            with self.subTest(value=whole):
                self.assertEqual(({1, 2, 3, 4}, 'all'), shown(whole))
        special = _jeu() + [dict(_entree(5, 'echo', 1, 2, succes=1), stale_count=1),
                            dict(_entree(6, 'foxtrot', 1, 3), awaiting_count=1)]
        self.assertEqual({5, 6}, {e['obj'].id for e in _appliquer(
            'recent', 'awaiting,stale', entrees=special)[0]})

    def test_the_menu_offers_exactly_the_statuses_the_server_reads(self):
        """The boxes are written in the template (read hot by a running server) : they are the
        declared statuses, in order, and the served choice is the one ticked."""
        import re
        from django.template.loader import render_to_string
        html = render_to_string('common/toolbar/_statut.html',
                                {'q_sort': 'name', 'q_filter': 'running,failure'})
        boxes = re.findall(r'<input type="checkbox"[^>]*value="(\w+)"[^>]*>', html)
        self.assertEqual(list(STATUS_FILTERS), boxes)
        self.assertEqual(['running', 'failure'],
                         re.findall(r'value="(\w+)"[^>]* checked>', html))
        self.assertNotIn('checked', render_to_string('common/toolbar/_statut.html',
                                                     {'q_sort': 'name', 'q_filter': 'all'}))
        for one in STATUS_FILTERS:
            self.assertFalse([o for o in STATUS_FILTERS if o != one and one in o],
                             'the template tells a chosen status by `in`')

    def test_le_filtre_all_ne_retire_rien(self):
        self.assertEqual(len(_appliquer('recent', 'all')[0]), 4)

    def test_chaque_filtre_ne_garde_que_les_entrees_concernees(self):
        attendus = {'running': {2}, 'failure': {3}, 'success': {1, 3}}
        for filtre, ids in attendus.items():
            with self.subTest(filtre=filtre):
                self.assertEqual({e['obj'].id for e in _appliquer('recent', filtre)[0]}, ids)

    def test_draft_retient_ce_qui_n_est_pas_entierement_traite(self):
        # brouillon = traités (succès+en cours+échecs) < total
        # #1 : 3/3 traités → non ; #2 : 1/1 → non ; #3 : 2/5 → oui ; #4 : 0/1 → oui
        self.assertEqual({e['obj'].id for e in _appliquer('recent', 'draft')[0]}, {3, 4})

    def test_les_vingt_cinq_combinaisons_ne_levent_pas(self):
        for tri in TRIS:
            for filtre in FILTRES:
                with self.subTest(tri=tri, filtre=filtre):
                    entrees, t, f = _appliquer(tri, filtre)
                    self.assertEqual((t, f), (tri, filtre))
                    self.assertLessEqual(len(entrees), 4)

    def test_le_tri_est_stable_si_on_le_rejoue(self):
        self.assertEqual([e['obj'].id for e in _appliquer('name')[0]],
                         [e['obj'].id for e in _appliquer('name')[0]])

    def test_une_liste_vide_ou_a_un_element_passe_sur_les_cinq_tris(self):
        for entrees in ([], [_entree(9, 'seule', 1, 5)]):
            for tri in TRIS:
                with self.subTest(n=len(entrees), tri=tri):
                    self.assertEqual(len(_appliquer(tri, entrees=list(entrees))[0]),
                                     len(entrees))

    def test_a_received_entry_is_sorted_manually_on_its_recipients_order(self):
        # 2026-10-02 (`WAMA_COLLABORATION §3bis.2`) : l'ordre du LOT est celui de son propriétaire ;
        # une entrée reçue porte celui du destinataire (`queue_index` de la ligne de file).
        mine = _entree(1, 'mine', 1, 5)
        mine['obj'].queue_index = 2
        received = _entree(2, 'received', 1, 5)
        received['obj'].queue_index = 9          # l'ordre de SON propriétaire : ignoré ici
        received['queue_index'] = 1
        ordered = _appliquer('manual', entrees=[mine, received])[0]
        self.assertEqual(['received', 'mine'], [e['nom'] for e in ordered])

    def test_an_entry_without_a_batch_is_sorted_on_its_card(self):
        # 2026-10-02 : une card REÇUE du converter, pas encore rangée dans un lot par son
        # propriétaire, arrivait avec `obj=None` et faisait tomber la file du destinataire en 500.
        # Elle se trie sur sa card : la plus récente de toutes, elle passe en tête de `recent`.
        card = SimpleNamespace(created_at=timezone.now())
        loose = {'obj': None, 'items': [card], 'nom': 'zulu',
                 'success_count': 0, 'running_count': 0, 'failure_count': 0}
        for tri in TRIS + ['manual']:
            for filtre in FILTRES:
                with self.subTest(tri=tri, filtre=filtre):
                    _appliquer(tri, filtre, entrees=_jeu() + [loose])
        self.assertIs(_appliquer('recent', entrees=_jeu() + [loose])[0][0], loose)
        self.assertIn(loose, _appliquer('recent', 'draft', entrees=_jeu() + [loose])[0],
                      'une card seule, non traitée, est un brouillon (total = 1)')


class PersistanceEnSessionTests(SimpleTestCase):
    """Le choix survit à la requête suivante — et les clefs sont PARTAGÉES entre apps."""

    def test_le_choix_est_memorise_puis_reappliquee_sans_parametre(self):
        session = {}
        _appliquer('name', 'running', session=session)
        self.assertEqual((session['q_sort'], session['q_filter']), ('name', 'running'))
        # requête suivante SANS paramètre : la session tranche
        entrees, tri, filtre = _appliquer(session=session)
        self.assertEqual((tri, filtre), ('name', 'running'))
        self.assertEqual([e['obj'].id for e in entrees], [2])

    def test_le_defaut_est_recent_et_all_hors_session(self):
        # Décision 2026-06-29 : plus de « batchs d'abord » par défaut.
        _, tri, filtre = _appliquer(session={})
        self.assertEqual((tri, filtre), ('recent', 'all'))

    def test_un_parametre_d_url_l_emporte_sur_la_session(self):
        _, tri, _ = _appliquer('oldest', session={'q_sort': 'name', 'q_filter': 'all'})
        self.assertEqual(tri, 'oldest')


class GardeTriMortTests(SimpleTestCase):
    """Aucune vue ne doit trier sa liste avant de la confier à la brique commune.

    C'est la garde qui manquait : les 4 tris morts ont vécu des semaines parce qu'AUCUNE
    assertion ne les voyait. Volontairement TEXTUELLE — un tri mort ne se détecte pas à
    l'exécution, par définition : son effet est écrasé.
    """

    def test_aucune_vue_ne_trie_sa_liste_avant_apply_queue_sort_filter(self):
        import re
        from pathlib import Path

        from django.conf import settings

        motif = re.compile(r'^\s*\w*(?:batches|list|entries)\w*\.sort\s*\(', re.M)
        coupables = []
        for racine in ('wama', 'wama_lab', 'wama_data'):
            base = Path(settings.BASE_DIR) / racine
            if not base.is_dir():
                continue
            for vue in base.rglob('views*.py'):
                texte = vue.read_text(encoding='utf-8', errors='replace')
                if 'apply_queue_sort_filter' not in texte:
                    continue
                for m in motif.finditer(texte):
                    coupables.append(f"{vue.relative_to(settings.BASE_DIR)}:"
                                     f"{texte[:m.start()].count(chr(10)) + 1}")
        self.assertEqual(
            coupables, [],
            "tri LOCAL dans une vue qui appelle ensuite apply_queue_sort_filter — il sera "
            "écrasé (le tri commun est inconditionnel) : c'est du code mort, le retirer. "
            f"Trouvé : {coupables}")
