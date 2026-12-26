"""Verrouille le contrôle d'intégrité `check_docs`, skills comprises.

Pourquoi ces tests existent : le 2026-08-26, l'audit des 11 skills a trouvé que 8 portaient des
chiffres ou des chemins faux — dont `/brique`, qui envoyait explorer un package déporté quatre
jours plus tôt. **Rien ne les contrôlait.** La commande a été étendue le 27/08 ; ces tests
prouvent qu'elle DÉTECTE, au lieu d'annoncer « 0 cassée » sur un corpus qu'elle ne lit pas.

C'est la leçon récurrente du dépôt : un harnais qui ne voit rien annonce zéro échec exactement
comme un harnais qui voit tout et ne trouve rien. Seule une régression INJECTÉE les distingue.
"""
import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from wama.common.management.commands.check_docs import JOURNAUX, _hors_depot

SKILL_MINIMAL = "---\nname: {nom}\ndescription: skill de test\n---\n\n# /{nom}\n\n{corps}\n"


def _depot_temporaire(nom, corps):
    """Un dépôt jetable ne contenant qu'une skill : `--skills` n'a besoin de rien d'autre."""
    tmp = tempfile.TemporaryDirectory()
    d = Path(tmp.name) / '.claude' / 'skills' / nom
    d.mkdir(parents=True)
    (d / 'SKILL.md').write_text(SKILL_MINIMAL.format(nom=nom, corps=corps), encoding='utf-8')
    return tmp


def _rapport(tmp):
    sortie = StringIO()
    call_command('check_docs', '--skills', stdout=sortie)
    return sortie.getvalue()


class ChecksDocsSkillsTests(SimpleTestCase):

    def _lancer(self, nom, corps):
        tmp = _depot_temporaire(nom, corps)
        self.addCleanup(tmp.cleanup)
        with override_settings(BASE_DIR=tmp.name):
            return _rapport(tmp)

    def test_un_chemin_de_code_inexistant_dans_une_skill_est_signale(self):
        r = self._lancer('essai', "Voir `wama/common/utils/inexistant_xyz.py` pour le détail.")
        self.assertIn('inexistant_xyz.py', r)
        self.assertIn('CASSÉ', r)

    def test_un_doc_de_reference_inexistant_dans_une_skill_est_signale(self):
        r = self._lancer('essai', "Lire d'abord `DOC_FANTOME_XYZ.md`.")
        self.assertIn('DOC_FANTOME_XYZ.md', r)

    def test_un_nom_de_frontmatter_qui_ne_vaut_pas_le_dossier_est_signale(self):
        tmp = _depot_temporaire('essai', "Rien à signaler.")
        self.addCleanup(tmp.cleanup)
        p = Path(tmp.name) / '.claude' / 'skills' / 'essai' / 'SKILL.md'
        p.write_text(p.read_text(encoding='utf-8').replace('name: essai', 'name: autre'),
                     encoding='utf-8')
        with override_settings(BASE_DIR=tmp.name):
            r = _rapport(tmp)
        self.assertIn('≠ dossier', r)

    def test_une_skill_saine_ne_declenche_aucune_alerte(self):
        # Le pendant indispensable : un contrôle qui signale TOUT ne vaut pas mieux qu'un
        # contrôle qui ne signale rien.
        r = self._lancer('essai', "Rien que du texte, sans référence.")
        self.assertIn('Aucune référence cassée', r)

    def test_une_reference_declaree_supprimee_ne_declenche_pas(self):
        r = self._lancer('essai', "- `wama/x/parti_xyz.py` — SUPPRIMÉ le 2026-01-01.")
        self.assertIn('Aucune référence cassée', r)

    def test_un_qualificatif_en_tete_de_puce_couvre_toute_la_puce(self):
        # Fenêtre élargie le 2026-08-27 : « archivés » ouvrait une puce de trois lignes et le
        # 3e fichier, hors fenêtre ±1, était signalé à tort.
        r = self._lancer('essai', "- Remplacés (archivés `docs/construction/archive/`) : `a/un_xyz.py`,\n"
                                  "  `a/deux_xyz.py`,\n"
                                  "  `a/trois_xyz.py`.")
        self.assertIn('Aucune référence cassée', r)


class ChiffreSansSourceTests(SimpleTestCase):
    """3ᵉ famille (27/08) : un chiffre en position de CONSTAT doit dire d'où il vient.

    Le défaut qui l'a motivée ne cassait aucune référence : `/port-app` annonçait « F6/F7/F8 :
    ZÉRO critère » alors que les critères couvrent les 8 facettes. Le chemin existait, le chiffre
    mentait — angle mort total du contrôle de références.

    Un skill est de la doctrine EXÉCUTABLE : on lui OBÉIT. Un chiffre faux y coûte plus cher que
    dans un doc, et un chiffre périmé posé à côté de la bonne règle se fait lire à sa place.
    """

    def _lancer(self, corps):
        tmp = _depot_temporaire('essai', corps)
        self.addCleanup(tmp.cleanup)
        with override_settings(BASE_DIR=tmp.name):
            return _rapport(tmp)

    def test_un_chiffre_nu_en_position_de_constat_est_signale(self):
        r = self._lancer("La grille couvre 82 critères aujourd'hui.")
        self.assertIn('CHIFFRE SANS SOURCE', r)
        self.assertIn('82 critères', r)

    def test_zero_en_toutes_lettres_compte_comme_un_chiffre(self):
        # C'est la graphie EXACTE du défaut du 26/08. Sans elle, la famille aurait raté le seul
        # cas qui l'a fait naître — un contrôle qui ne détecte pas son propre motif fondateur.
        r = self._lancer("F6/F7/F8 : ZÉRO critère, et 12 apps portées.")
        self.assertIn('CHIFFRE SANS SOURCE', r)

    def test_le_chiffre_apres_deux_points_est_vu_aussi(self):
        r = self._lancer("Bilan : critères : 82, et rien d'autre à dire.")
        self.assertIn('CHIFFRE SANS SOURCE', r)

    def test_la_commande_qui_produit_le_chiffre_l_acquitte(self):
        r = self._lancer("La grille couvre 82 critères — mesurer avec\n"
                         "`python manage.py check_app_conformity`.")
        self.assertNotIn('CHIFFRE SANS SOURCE', r)

    def test_une_date_de_releve_acquitte_le_chiffre(self):
        # La date ne rend pas le chiffre vrai : elle le rend DATÉ, donc relisible comme un constat
        # d'époque plutôt que comme une règle. C'est exactement ce qu'on demande.
        r = self._lancer("Relevé du 2026-08-26 : 82 critères couvrant les 8 facettes.")
        self.assertNotIn('CHIFFRE SANS SOURCE', r)

    def test_un_bloc_genere_doc_facts_est_hors_perimetre(self):
        # Le contenu d'un bloc généré n'est pas écrit à la main : le signaler demanderait de
        # corriger une sortie de commande, c'est-à-dire de mentir à la source.
        r = self._lancer("<!-- WAMA:FAITS(mecanismes) -->\n"
                         "La grille couvre 82 critères.\n"
                         "<!-- /WAMA:FAITS(mecanismes) -->")
        self.assertNotIn('CHIFFRE SANS SOURCE', r)

    def test_un_bloc_de_code_est_hors_perimetre(self):
        r = self._lancer("```bash\npython -c \"print(82)\"  # 82 critères\n```")
        self.assertNotIn('CHIFFRE SANS SOURCE', r)

    def test_une_erreur_passee_citee_entre_guillemets_n_est_pas_reprochee(self):
        # Faux positif réel : `/reprise` cite « un défaut dans les 11 apps » pour dire que c'était
        # FAUX. Reprocher sa propre citation d'erreur apprendrait à ne plus consigner les erreurs.
        r = self._lancer("Ce skill a longtemps annoncé « un défaut dans les 11 apps » — c'était faux.")
        self.assertNotIn('CHIFFRE SANS SOURCE', r)

    def test_un_chiffre_qui_ne_compte_rien_ne_declenche_pas(self):
        # Le filtrage se fait par NOM COMPTABLE, pas par exclusion de faux positifs : la liste des
        # choses que WAMA compte est courte et stable, celle des nombres qui ne comptent rien est
        # infinie. Versions, ports et dates ne doivent donc jamais entrer dans la famille.
        r = self._lancer("Django 5.2 écoute sur le port 8000 depuis le 2026-01-01.")
        self.assertNotIn('CHIFFRE SANS SOURCE', r)

    def test_un_chiffre_non_source_n_est_pas_excuse_par_supprime(self):
        # Deux familles distinctes : « supprimé » excuse une RÉFÉRENCE morte, jamais un chiffre.
        r = self._lancer("- 12 apps portées — SUPPRIMÉ.")
        self.assertIn('CHIFFRE SANS SOURCE', r)


class ExternalCorpusReferenceTests(SimpleTestCase):
    """`<corpus>:<chemin>:<ligne>` désigne un fichier d'un corpus EXTERNE déclaré
    (`wama-dev-ai/corpus.py::CORPORA`), la forme que prescrit `/cartographie §5`. Le contrôle la
    lisait comme un chemin de WAMA : 13 faits de la passe ComfyUI passaient pour morts, et un
    `latent_preview.py:62-85` de ComfyUI se résolvait EN SILENCE vers le fichier WAMA du même nom
    (2026-10-12)."""

    BODY = "Détection par les poids (`{ref}`)."

    def _run(self, ref, corpora=('comfyui',)):
        tmp = _depot_temporaire('essai', self.BODY.format(ref=ref))
        self.addCleanup(tmp.cleanup)
        if corpora is not None:
            (Path(tmp.name) / 'wama-dev-ai').mkdir()
            keys = ', '.join(f"'{c}': Corpus(name='{c}')" for c in corpora)
            (Path(tmp.name) / 'wama-dev-ai' / 'corpus.py').write_text(
                f"CORPORA: Dict[str, Corpus] = {{{keys}}}\n", encoding='utf-8')
        with override_settings(BASE_DIR=tmp.name):
            return _rapport(tmp)

    def test_a_reference_to_a_declared_corpus_is_out_of_the_repository(self):
        self.assertIn('Aucune référence cassée', self._run('comfyui:comfy/model_detection.py:44'))

    def test_without_the_declaration_the_same_reference_is_dead(self):
        self.assertIn('CASSÉ', self._run('comfyui:comfy/model_detection.py:44', corpora=None))

    def test_an_undeclared_prefix_excuses_nothing(self):
        self.assertIn('CASSÉ', self._run('autre:comfy/model_detection.py:44'))


class HorsDepotTests(SimpleTestCase):
    """La mémoire Claude vit hors du dépôt : la citer n'est pas une référence morte."""

    def test_les_fichiers_de_memoire_claude_sont_hors_perimetre(self):
        for c in ('MEMORY.md', 'memory/project_x.md', 'project_wama_data_chantier.md',
                  'reference_infra_wsl_windows.md', 'feedback_no_destructive_tests.md',
                  'user_context.md'):
            self.assertTrue(_hors_depot(c), c)

    def test_un_doc_du_depot_reste_dans_le_perimetre(self):
        for c in ('AGENTS.md', 'docs/construction/ia/WAMA_LLM.md', 'wama/common/README.md', 'docs/construction/suivi/ROADMAP.md'):
            self.assertFalse(_hors_depot(c), c)


class ContratNocturneTests(SimpleTestCase):
    """Le gate nocturne compte des CIBLES DISTINCTES — pending du 23/08, soldé le 27/08.

    ⚠ Le défaut suivant n'a été trouvé qu'en LANÇANT le scénario : l'en-tête du rapport porte
    lui aussi une flèche (« INTÉGRITÉ DOCS+SKILLS → CODE ») et comptait pour une cible. La
    commande affichait 1 cible, le scénario en voyait 2 et restait rouge.
    """

    #: Toute sortie conforme porte la ligne de la 3ᵉ famille (27/08). Les fixtures la posent donc
    #: par défaut : son ABSENCE est elle-même un échec (contrôle muet), éprouvée à part plus bas.
    CHIFFRES_ZERO = "Chiffres sans source : 0 (skills)\n"

    def _verdict(self, sortie, chiffres=CHIFFRES_ZERO):
        from wama.common import nightly_scenarios as ns
        with patch.object(ns, '_capture', return_value=(1, sortie + chiffres)):
            return ns._run_check_docs(None)

    def test_une_meme_cible_citee_cinq_fois_ne_compte_que_pour_une(self):
        lignes = '\n'.join(f"  PROJECT_STATUS.md:{n}  fichier inexistant → common/_x.html"
                           for n in (10, 20, 30, 40, 50))
        ok, detail = self._verdict(f"INTÉGRITÉ DOCS+SKILLS → CODE  (11 documents)\n"
                                   f"CASSÉ (5) :\n{lignes}\n"
                                   f"Bilan : 5 cassée(s), 0 périmée(s)\n")
        # ⚠ Ce test porte sur le COMPTAGE (cinq références, UNE cible), pas sur le verdict.
        # Il assertait aussi `ok` — ce qui le liait au BUDGET : quand `CIBLES_ASSUMEES` est
        # passé de 1 à 0 (seuil resserré une fois les docs à zéro, commit abec23cd), il est
        # devenu rouge sans qu'une ligne de la logique testée ne bouge.
        # *Un test de comptage qui asserte une POLITIQUE casse au premier changement de seuil.*
        # Le verdict reste éprouvé là où il est vraiment en jeu, deux tests plus bas.
        self.assertIn('1 cible(s) distincte(s)', detail)

    def test_la_fleche_de_l_en_tete_ne_compte_pas_pour_une_cible(self):
        ok, detail = self._verdict("INTÉGRITÉ DOCS+SKILLS → CODE  (11 documents)\n"
                                   "CASSÉ (1) :\n"
                                   "  PROJECT_STATUS.md:10  fichier inexistant → common/_x.html\n"
                                   "Bilan : 1 cassée(s), 0 périmée(s)\n")
        # Idem : ce qui est testé est que la flèche de l'EN-TÊTE ne compte pas — donc UNE
        # cible et non deux. Le verdict, lui, dépend du budget et non du parseur.
        self.assertIn('1 cible(s) distincte(s)', detail)

    def test_une_deuxieme_cible_distincte_fait_echouer_le_contrat(self):
        ok, detail = self._verdict("INTÉGRITÉ DOCS+SKILLS → CODE\n"
                                   "CASSÉ (2) :\n"
                                   "  A.md:1  fichier inexistant → common/_x.html\n"
                                   "  B.md:2  fichier inexistant → wama/y/z.py\n"
                                   "Bilan : 2 cassée(s), 0 périmée(s)\n")
        self.assertFalse(ok, detail)

    def test_un_defaut_franc_de_skill_n_est_jamais_assume(self):
        # Un frontmatter invalide ne désigne aucune cible à créer : tolérance zéro.
        ok, detail = self._verdict("INTÉGRITÉ DOCS+SKILLS → CODE\n"
                                   "CASSÉ (1) :\n"
                                   "  .claude/skills/x/SKILL.md:1  `name: autre` ≠ dossier `x`\n"
                                   "Bilan : 1 cassée(s), 0 périmée(s)\n")
        self.assertFalse(ok, detail)
        self.assertIn('défaut(s) franc(s)', detail)

    def test_le_bloc_perime_ne_gonfle_pas_les_defauts_francs(self):
        ok, detail = self._verdict("INTÉGRITÉ DOCS+SKILLS → CODE\n"
                                   "PÉRIMÉ (1) :\n"
                                   "  A.md:3  wama/x.py:900 — le fichier n'a que 10 lignes\n"
                                   "Bilan : 0 cassée(s), 1 périmée(s)\n")
        self.assertFalse(ok, detail)          # une périmée reste un échec…
        self.assertNotIn('défaut(s) franc(s)', detail)   # …mais pas un « défaut franc »

    def test_un_chiffre_sans_source_fait_echouer_le_contrat(self):
        ok, detail = self._verdict("INTÉGRITÉ DOCS+SKILLS → CODE\n"
                                   "Bilan : 0 cassée(s), 0 périmée(s)\n",
                                   chiffres="Chiffres sans source : 1 (skills)\n")
        self.assertFalse(ok, detail)
        self.assertIn('chiffre(s) sans source', detail)

    def test_la_ligne_absente_n_est_PAS_lue_comme_un_zero(self):
        # ⚠ Le défaut que j'ai écrit en premier, et qui est le défaut RÉCURRENT du dépôt : une
        # ligne manquante lue comme 0 rend le scénario VERT sur un contrôle MUET — exactement le
        # harnais qui annonce « 0 échec » sur du vide. Ligne absente = pas conforme, et on le dit.
        ok, detail = self._verdict("INTÉGRITÉ DOCS+SKILLS → CODE\n"
                                   "Bilan : 0 cassée(s), 0 périmée(s)\n",
                                   chiffres="")
        self.assertFalse(ok, detail)
        self.assertIn('ABSENTE', detail)


class JournauxTests(SimpleTestCase):
    """Un journal consigne ce qui était vrai à une date : ses renvois .md ne se corrigent pas."""

    def test_le_statut_projet_est_declare_journal(self):
        self.assertIn('docs/construction/suivi/PROJECT_STATUS.md', JOURNAUX)

    def test_les_docs_de_doctrine_ne_sont_pas_des_journaux(self):
        # L'exemption doit rester ÉTROITE : elle vaut pour l'archive datée, pas pour la doctrine.
        for d in ('AGENTS.md', 'docs/construction/architecture/WAMA_APP_CONVENTIONS.md', 'docs/construction/architecture/WAMA_MECANISMES.md'):
            self.assertNotIn(d, JOURNAUX)


class LienRelatifTests(SimpleTestCase):
    """Un lien markdown se résout depuis le DOSSIER du document (2026-09-11).

    Le contrôle ne résolvait que depuis la racine : muet tant que tous les docs contrôlés y
    vivaient, 9 faux « morts » le jour où le README de cam_analyzer est entré dans la liste. La
    contre-épreuve (un voisin ABSENT reste signalé) empêche que la correction n'aveugle le contrôle.
    """

    def _rapport_doc(self, corps):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name) / 'sous'
        d.mkdir()
        (d / 'VOISIN.md').write_text("# voisin\n", encoding='utf-8')
        (d / 'DOC.md').write_text(corps, encoding='utf-8')
        sortie = StringIO()
        with override_settings(BASE_DIR=tmp.name):
            call_command('check_docs', '--doc', 'sous/DOC.md', stdout=sortie)
        return sortie.getvalue()

    def test_un_lien_vers_un_voisin_du_dossier_est_vivant(self):
        r = self._rapport_doc("Voir [le voisin](VOISIN.md).\n")
        self.assertNotIn('lien .md mort', r)

    def test_un_voisin_absent_reste_signale(self):
        r = self._rapport_doc("Voir [l'absent](ABSENT_XYZ.md).\n")
        self.assertIn('lien .md mort → ABSENT_XYZ.md', r)


class CarteTests(SimpleTestCase):
    """`check_docs --carte` — l'inventaire des .md SUIVIS PAR GIT (2026-09-12/13)."""

    def _carte(self):
        sortie = StringIO()
        call_command('check_docs', '--carte', stdout=sortie)
        return sortie.getvalue()

    def test_la_carte_lit_ce_que_git_suit_et_compte_ce_qu_elle_ecarte(self):
        r = self._carte()
        self.assertIn('CARTE DES .md SUIVIS PAR GIT', r)
        self.assertIn('hors carte — archives', r)
        self.assertIn('AGENTS.md', r)

    def test_les_regles_hors_carte_ne_touchent_que_leur_famille(self):
        from wama.common.management.commands.check_docs import Command
        regles = Command.HORS_CARTE
        self.assertTrue(regles['archives']('docs/archive/X.md'))
        self.assertTrue(regles['archives']('wama_lab/cam_analyzer/archive/Y.md'))
        self.assertFalse(regles['archives']('docs/archivage.md'))
        self.assertTrue(regles['skills de prompt (registre `skills`)'](
            'wama/common/prompt_skills/imager-image.md'))
        self.assertFalse(any(r('AGENTS.md') for r in regles.values()))
        self.assertFalse(any(r('wama/common/README.md') for r in regles.values()))


class ClosesTests(SimpleTestCase):
    """`check_docs --closes` (2026-12-26) : les lignes ouvertes qu'un livrable a peut-être soldées."""

    DOC = (
        "# Lots\n\n"
        "## Ordonnanceur\n\n"
        "- ⏳ Le plan d'exécution du lot,\n  calculé avant le premier modèle.\n"
        "- ✅ La pile des modèles chargés.\n\n"
        "## Avatar\n\n"
        "> ⏳ Les lèvres suivent la voix clonée.\n\n"
        "```\n⏳ un exemple dans un bloc de code\n```\n"
        "| élément | à trancher | mosaïque |\n")

    def _closes(self, designated, **kw):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        (Path(tmp.name) / 'LOTS.md').write_text(self.DOC, encoding='utf-8')
        (Path(tmp.name) / 'JOURNAL.md').write_text("⏳ plan d'exécution du lot\n", encoding='utf-8')
        (Path(tmp.name) / 'message.txt').write_text(
            "feat(lots) : le plan d'exécution d'un lot, calculé ; la mosaïque attend\n", encoding='utf-8')
        out, where = StringIO(), 'wama.common.doc_open_items.'
        with override_settings(BASE_DIR=tmp.name), patch(where + 'journal_paths', return_value={'JOURNAL.md'}), \
                patch(where + 'checked_paths', return_value=['LOTS.md', 'JOURNAL.md']):
            call_command('check_docs', closes=[designated], stdout=out, **kw)
        return out.getvalue()

    NAMED = ("## Volet\n\n- ⏳ `decision:volet-largeur` Quelle largeur\n  par défaut ?\n"
             "- ✅ `reste:volet-repli` livré.\n- Voir `decision:volet-largeur`.\n"
             "```\n⏳ `decision:exemple-de-code`\n```\n")

    def _named(self, **docs):
        from wama.common.doc_open_items import named_in_docs
        tmp, where = tempfile.TemporaryDirectory(), 'wama.common.doc_open_items.'
        self.addCleanup(tmp.cleanup)
        for name, text in docs.items():
            (Path(tmp.name) / f'{name}.md').write_text(text, encoding='utf-8')
        with patch(where + 'journal_paths', return_value={'LOG.md'}), \
                patch(where + 'checked_paths', return_value=[f'{name}.md' for name in docs]):
            return named_in_docs(Path(tmp.name))

    def test_an_identifier_is_declared_where_a_mark_precedes_it(self):
        declared, defects = self._named(A=self.NAMED, LOG='⏳ `decision:volet-largeur` ; `decision:oubliee`\n')
        self.assertEqual([(i.name, i.line, i.is_open) for i in declared],
                         [('decision:volet-largeur', 3, True), ('reste:volet-repli', 5, False)])
        self.assertEqual((declared[0].title, declared[0].text), ('Volet', 'Quelle largeur par défaut ?'))
        self.assertEqual(defects, [])              # a dated log cites what was open that day

    def test_a_quoted_generated_marker_hides_nothing_below_it(self):
        text = ('Le bloc `<!-- WAMA:FAITS(id) -->…<!-- /WAMA:FAITS(id) -->` se cite.\n\n'
                '- ⏳ `decision:avant` la question\n\n'
                '  <!-- WAMA:FAITS(x) — généré -->\n- ⏳ `decision:dans-le-bloc`\n  <!-- /WAMA:FAITS(x) -->\n\n'
                '- ⏳ `decision:apres` la question\n')
        self.assertEqual([i.name for i in self._named(A=text)[0]], ['decision:avant', 'decision:apres'])

    def test_two_homes_or_none_is_a_defect(self):
        _declared, defects = self._named(A=self.NAMED, B='✅ `decision:volet-largeur` 320.\n`reste:inconnu`\n')
        self.assertEqual([(doc, line) for doc, line, _msg in defects], [('B.md', 1), ('B.md', 2)])

    def test_a_message_finds_what_it_names_while_it_is_open(self):
        from wama.common.doc_open_items import named_by
        declared, _defects = self._named(A=self.NAMED)
        cited = named_by('fix(volet) : solde decision:volet-largeur et `reste:volet-repli`', declared)
        self.assertEqual([i.name for i in cited], ['decision:volet-largeur'])
        self.assertEqual(named_by('decision:volet-largeur-max', declared), [])

    def test_the_real_docs_name_each_decision_once(self):
        from wama.common.doc_open_items import named_in_docs
        declared, defects = named_in_docs(Path(settings.BASE_DIR))
        self.assertGreater(len(declared), 30, "aucun identifiant lu : le test ne mesure rien")
        self.assertEqual(defects, [])

    def test_an_open_statement_is_read_whole_and_once(self):
        from wama.common.doc_open_items import open_items
        items = open_items('LOTS.md', self.DOC)
        self.assertEqual([i.line for i in items], [5, 11, 16])     # ni la ligne ✅, ni le bloc de code
        self.assertIn('avant le premier modèle', items[0].text)    # la suite de la puce
        self.assertNotIn('pile', items[0].text)                    # pas la puce suivante
        self.assertEqual(items[1].title, 'Avatar')

    def test_the_line_a_message_delivers_comes_first(self):
        found = [line for line in self._closes('message.txt').splitlines() if 'LOTS.md:' in line]
        self.assertGreater(len(found), 1)          # sinon l'ordre ne serait pas éprouvé
        self.assertIn('LOTS.md:5 ', found[0])

    def test_a_dated_log_is_left_out(self):
        self.assertNotIn('JOURNAL.md:', self._closes('message.txt'))

    def test_the_limit_bounds_what_is_listed(self):
        self.assertEqual(self._closes('message.txt', limit=0).count('LOTS.md:'), 0)

    def test_what_names_neither_a_commit_nor_a_file_is_said(self):
        with self.assertRaises(CommandError):
            self._closes('introuvable-xyz')
        with self.assertRaises(CommandError):
            self._closes('--output=ailleurs')

    def test_a_code_name_meets_its_plain_words(self):
        from wama.common.doc_open_items import words
        self.assertIn('batch', words('`batch_plan.py`'))
        self.assertIn('plan', words('`batch_plan.py`'))
        self.assertEqual(words('Déclaré'), words('declare'))
        for sha in ('2eacabea8', '49781df4c', '792e85caf'):       # un fragment pèserait lourd : il est rare
            self.assertEqual(words(f'voir {sha}'), ['voir'])
        self.assertEqual(words('effacée'), ['effacee'])

    def test_what_touches_a_paragraph_does_not_enter_it(self):
        from wama.common.doc_open_items import open_items
        items = open_items('X.md', (
            "### ⏳ Le titre\ntexte\n### Autre\n"
            "⏳ le reste\n```\n⏳ du code\n```\n"
            "⏳ la suite\n<!-- WAMA:FAITS(modules) — généré -->\n⏳ une ligne générée\n<!-- /WAMA:FAITS(modules) -->\n"))
        self.assertEqual([i.text for i in items], ['### ⏳ Le titre texte', '### Autre ⏳ le reste', '⏳ la suite'])

    def test_a_commit_is_read_without_the_lines_it_wrote(self):
        import subprocess
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        doc, where = Path(tmp.name) / 'LOTS.md', 'wama.common.doc_open_items.'

        def git(*args):
            subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false',
                            '-c', 'core.hooksPath=', *args], cwd=tmp.name, check=True, capture_output=True)

        def closes(*designated):
            out = StringIO()
            with override_settings(BASE_DIR=tmp.name), patch(where + 'journal_paths', return_value=set()), \
                    patch(where + 'checked_paths', return_value=['LOTS.md']):
                call_command('check_docs', closes=list(designated), stdout=out)
            return out.getvalue()

        git('init', '-q')
        doc.write_text(self.DOC, encoding='utf-8')
        git('add', 'LOTS.md')
        git('commit', '-qm', 'doc')
        doc.write_text(self.DOC + "\n⏳ Le plan d'exécution du lot : son reste.\n", encoding='utf-8')
        git('commit', '-qam', "feat(lots) : le plan d'exécution d'un lot, calculé")
        for designated in ('HEAD', 'HEAD~1..HEAD'):
            with self.subTest(designated=designated):
                self.assertIn('LOTS.md:5 ', closes(designated))
                self.assertNotIn('son reste', closes(designated))
        self.assertEqual(closes('HEAD', 'HEAD~1').count('exécution d\'un lot, calculé'), 1)
        self.assertIn('Aucun commit', closes('HEAD..HEAD'))


class ReminderHookTests(SimpleTestCase):
    """The reminder printed after a commit (`scripts/git-hooks/reference-transaction`, decided by Fabien
    on 2026-12-26): shown for every way a commit is made in this repository, never blocking."""

    def setUp(self):
        import os
        import shutil
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        # The parent's GIT_* would point these commands at the SHARED repository (lived 2026-11-08).
        self.env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        self.git('init', '-q')
        scripts = Path(__file__).resolve().parents[3] / 'scripts'
        for name in ('reference-transaction', 'post-commit'):
            hook = self.root / '.git' / 'hooks' / name
            hook.parent.mkdir(exist_ok=True)
            shutil.copyfile(scripts / 'git-hooks' / name, hook)
            hook.chmod(0o755)
        (self.root / 'scripts').mkdir()
        shutil.copyfile(scripts / 'closes_reminder.sh', self.root / 'scripts' / 'closes_reminder.sh')
        self.script("import os, sys; print('REMINDER', sys.argv[1], 'LOCKED' * os.path.exists('.git/index.lock'))")
        self.commit('one')

    def script(self, body):
        (self.root / 'scripts').mkdir(exist_ok=True)
        (self.root / 'scripts' / 'closes_reminder.py').write_text(body, encoding='utf-8')

    def git(self, *args, **env):
        import subprocess
        done = subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', '-c', 'commit.gpgsign=false',
                               '-c', 'core.hooksPath=.git/hooks', *args], cwd=self.root, check=True,
                              capture_output=True, env={**self.env, **env})
        self.shown = done.stderr.decode('utf-8', 'replace')
        self.said = self.shown.count('REMINDER')
        return done.stdout.decode().strip()

    def commit(self, name, **env):
        (self.root / name).write_text(name, encoding='utf-8')
        self.git('add', name)
        self.git('commit', '-qm', name, **env)

    def test_an_ordinary_commit_and_one_made_through_a_private_index_are_both_followed(self):
        self.commit('two')
        self.assertEqual(1, self.said)
        base = self.git('rev-parse', 'HEAD')
        new = self.git('commit-tree', 'HEAD^{tree}', '-p', base, '-m', 'three')
        self.git('update-ref', self.git('symbolic-ref', 'HEAD'), new, base)
        self.assertEqual(1, self.said)

    def test_the_index_is_free_for_the_other_sessions_while_it_speaks(self):
        """Read by a fresh reviewer on 2026-12-26: `git commit` still holds the index when the reference
        moves, and the reminder takes three to ten seconds."""
        for form in ((), ('--', 'one')):                    # the second still holds it at that moment
            (self.root / 'one').write_text(f'edited {len(form)}', encoding='utf-8')
            self.git('add', 'one')
            with self.subTest(form=form):
                self.git('commit', '-qm', 'edit', *form)
                self.assertEqual(1, self.said)
                self.assertNotIn('LOCKED', self.shown)

    def test_a_branch_that_does_not_simply_move_forward_says_nothing(self):
        self.commit('two')
        for args in (('reset', '-q', '--soft', 'HEAD~1'), ('branch', 'other'), ('tag', 'v1'),
                     ('commit', '--amend', '-qm', 'reworded')):
            with self.subTest(args=args):
                self.git(*args)
                self.assertEqual(0, self.said)
        self.commit('three', WAMA_NO_DOC_REMINDER='1')
        self.assertEqual(0, self.said)

    def test_a_reminder_that_fails_does_not_fail_the_commit(self):
        self.script("raise SystemExit(3)")
        self.commit('two')                                  # `check=True` : a refused commit would raise
        self.assertEqual('two', self.git('log', '-1', '--format=%s'))

    def test_the_script_reads_the_real_documentation_without_django(self):
        import subprocess
        import sys
        script = Path(__file__).resolve().parents[3] / 'scripts' / 'closes_reminder.py'
        done = subprocess.run([sys.executable, '-c', (
            "import runpy, sys; sys.argv = ['x', 'HEAD']; runpy.run_path(%r, run_name='__main__'); "
            "assert 'django' not in sys.modules and 'celery' not in sys.modules" % str(script))],
            capture_output=True, env=self.env, cwd=script.parent.parent)
        self.assertEqual(0, done.returncode, done.stderr.decode('utf-8', 'replace')[-600:])
        self.assertIn('.md:', done.stdout.decode('utf-8'))
