"""Tests du catalogue des docs (`common/docs_catalog.py`) et de la doc développeur dérivée
(`common/dev_docs.py`) : la liste UNIQUE, le lecteur, la garde, les projections.

Ce qui est vérifié est ce qui justifie ces modules :
  - la déclaration est la seule liste — `check_docs` en dérive, et la table d'AGENTS.md ne peut
    pas citer un doc qu'elle ne porte pas (sinon on retrouve deux listes qui divergent) ;
  - tout doc est un FICHIER, et une doc dérivée vit là où rien ne s'écrit à la main ;
  - le lecteur ne lit QUE ce qui est déclaré, n'exécute aucun HTML des `.md`, et ne fait pas de
    la page un navigateur du dépôt ;
  - la page est réservée aux administrateurs, et le menu dit la même chose que la vue ;
  - une page développeur est une PROJECTION : elle couvre TOUT son registre, pas un échantillon.
"""
import re
import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase
from django.shortcuts import resolve_url
from django.urls import reverse

from .. import doc_journal
from ..dev_docs import READING_PATH, module_api
from ..docs_catalog import (AUDIENCES, BY_KEY, BY_PATH, CONSTRUCTION, DOCS, FAMILIES, USER,
                           checked_paths, file_of, journal_paths, render_doc, render_markdown,
                           visible_to)

from ..doc_journal import MONTHS_DIR, STATUS_PATH

BASE = Path(settings.BASE_DIR)
DERIVEES = [d for d in DOCS if d.plan]
DOSSIERS_DERIVES = ('docs/dev/', 'docs/utilisateur/')


def _cites_de_la_table_agents():
    """Les `.md` cités dans la 2ᵉ colonne de la table « Fichiers de référence par domaine »,
    hors noms anciens (« ex-`…` », « l'ancien `…` ») — eux sont cités POUR être retrouvés."""
    texte = (BASE / 'AGENTS.md').read_text(encoding='utf-8')
    debut = texte.index('### Fichiers de référence par domaine')
    fin = texte.index('\n> ⚠ Cette table', debut)
    cites = []
    for ligne in texte[debut:fin].splitlines():
        cellules = ligne.split('|')
        if not ligne.startswith('|') or len(cellules) < 3:
            continue
        cellule = cellules[2]
        for m in re.finditer(r'`([\w./\-]+\.md)`', cellule):
            avant = cellule[max(0, m.start() - 12):m.start()].lower()
            if 'ex-' in avant or 'ancien' in avant:
                continue
            cites.append(m.group(1))
    return cites


class DeclarationTest(SimpleTestCase):

    def test_chaque_doc_existe_sur_le_disque(self):
        absents = [d.path for d in DOCS if not file_of(d).is_file()]
        self.assertEqual(absents, [], f"docs déclarés mais absents : {absents}")

    def test_une_doc_derivee_vit_la_ou_rien_ne_s_ecrit_a_la_main(self):
        # Et réciproquement : un fichier écrit à la main dans `docs/dev/` serait écrasé à la
        # prochaine génération, ou oublié par elle.
        self.assertTrue(DERIVEES, "aucune doc dérivée : le test ne mesurerait rien")
        mal_places = [d.key for d in DERIVEES
                      if not d.path.startswith(DOSSIERS_DERIVES) or d.audience == CONSTRUCTION]
        sans_plan = [d.key for d in DOCS if d.path.startswith(DOSSIERS_DERIVES) and not d.plan]
        self.assertEqual((mal_places, sans_plan), ([], []))

    def test_cles_et_chemins_uniques(self):
        self.assertEqual(len(BY_KEY), len(DOCS), "clé en double dans DOCS")
        self.assertEqual(len(BY_PATH), len(DOCS), "chemin en double dans DOCS")

    def test_les_cles_sont_utilisables_dans_une_url(self):
        mauvaises = [d.key for d in DOCS if not re.fullmatch(r'[a-z0-9\-]+', d.key)]
        self.assertEqual(mauvaises, [])

    def test_familles_et_audiences_sont_du_vocabulaire_declare(self):
        self.assertEqual([d.key for d in DOCS if d.family not in FAMILIES], [])
        self.assertEqual([d.key for d in DOCS if d.audience not in AUDIENCES], [])

    def test_la_table_d_AGENTS_ne_cite_que_des_docs_declares(self):
        # Le garde-fou de la liste UNIQUE tant que la table reste écrite à la main : un doc de
        # référence ajouté à la table sans être déclaré ici serait invisible du lecteur ET de
        # check_docs — les deux lisent ce catalogue.
        cites = _cites_de_la_table_agents()
        self.assertGreater(len(cites), 20, "table introuvable ou mal lue : le test ne mesure rien")
        orphelins = sorted({c for c in cites
                            if not any(p == c or p.endswith('/' + c) for p in BY_PATH)})
        self.assertEqual(orphelins, [],
                         f"cités par la table d'AGENTS.md mais non déclarés dans docs_catalog : "
                         f"{orphelins}")

    def test_check_docs_derive_du_catalogue_sans_les_docs_derivees(self):
        from wama.common.management.commands.check_docs import DOCS as CIBLES, JOURNAUX
        self.assertEqual(list(CIBLES), checked_paths())
        self.assertEqual(set(JOURNAUX), journal_paths())
        self.assertEqual([d.path for d in DERIVEES if d.path in CIBLES], [])

    def test_le_parcours_ne_cite_que_des_docs_declares(self):
        self.assertEqual([k for k in READING_PATH if k not in BY_KEY], [])

    def test_le_readme_porte_l_arborescence_generee_de_tous_les_docs(self):
        # Palier C du déménagement (2026-09-14) : l'index de la doc est un bloc GÉNÉRÉ du README.
        # La table à la main d'avant citait 11 docs quand le catalogue en déclarait plus de 40.
        texte = (BASE / 'README.md').read_text(encoding='utf-8')
        debut = texte.index('<!-- WAMA:FAITS(arborescence_docs)')
        fin = texte.index('<!-- /WAMA:FAITS(arborescence_docs) -->')
        bloc = texte[debut:fin]
        # The monthly journal has ONE line, its folder: a new month must not make the README stale.
        self.assertIn(f']({MONTHS_DIR}/)', bloc)
        absents = [d.path for d in DOCS if d.path != 'README.md' and f"]({d.path})" not in bloc
                   and not d.path.startswith(MONTHS_DIR + '/')]
        self.assertEqual(absents, [], "docs déclarés absents de l'arborescence du README : "
                                      "lancer `python manage.py doc_facts`")


class MonthlyArchiveTest(SimpleTestCase):
    """`ROADMAP §25.1bis`: the status file keeps the last days, the month files keep every word."""

    HEAD = '# Status\n\nintro\n\n## Index\n\n- generated\n\n'
    OLD = ('## §PALIER — 2026-10-30, « A »\n\nsee [route](../architecture/R.md) and [web](https://x.y/z)\n'
           '```\n## not a title 2026-01-01\n```\n\n')
    UNDATED = '## §REPRISE — addendum\r\n\r\nbody\r\n'
    SPAN = '## §CLÔTURE — 2026-11-02→04, « B »\n\nold span\n'
    DAY_BEFORE = '## §SUITE — 2026-12-24, « C »\n\nbody\n'
    LATE_SPAN = '## §CLÔTURE — 2026-12-20→25, « D »\n\nwritten on the last day\n'
    LAST = '## §PALIER — 2026-12-25, « E »\n\nbody\n'
    TEXT = HEAD + OLD + UNDATED + SPAN + DAY_BEFORE + LATE_SPAN + LAST

    def test_old_blocks_leave_for_their_month_and_nothing_is_lost(self):
        status, journals = doc_journal.roll(self.TEXT, {})
        self.assertEqual(status, self.HEAD + self.DAY_BEFORE + self.LATE_SPAN + self.LAST)
        self.assertEqual(sorted(journals), ['2026-10', '2026-11'])
        october = doc_journal.month_header('2026-10')
        self.assertEqual(journals['2026-10'], october + self.OLD.replace('](../', '](../../') + self.UNDATED)
        self.assertEqual(journals['2026-11'], doc_journal.month_header('2026-11') + self.SPAN)

    def test_a_second_run_and_an_interrupted_one_add_nothing_twice(self):
        status, journals = doc_journal.roll(self.TEXT, {})
        self.assertEqual(doc_journal.roll(status, journals), (status, {}))
        # Cut between the two writes: the journal has the blocks, the status file still does too.
        self.assertEqual(doc_journal.roll(self.TEXT, journals), (status, {}))

    def test_a_month_already_begun_is_continued(self):
        begun = doc_journal.month_header('2026-11') + '## §PALIER — 2026-11-01, « Z »\n\nfirst\n'
        _status, journals = doc_journal.roll(self.TEXT, {'2026-11': begun})
        self.assertEqual(journals['2026-11'], begun + self.SPAN)

    def test_a_status_file_without_any_date_is_left_alone(self):
        self.assertEqual(doc_journal.roll(self.HEAD, {}), (self.HEAD, {}))

    def test_every_month_on_disk_enters_the_catalogue_as_dated(self):
        months = doc_journal.months(BASE)
        self.assertGreater(len(months), 5, "journal introuvable : le test ne mesure rien")
        self.assertLessEqual({doc_journal.month_path(m) for m in months} | {STATUS_PATH}, journal_paths())


class RegistryTablesTest(SimpleTestCase):
    """`ROADMAP §24.11` ③: a table a registry can write is written by it, sandbox left out."""

    def _rows(self, fact):
        from ..management.commands.doc_facts import FAITS
        _header, rule, *rows = FAITS[fact][1]().splitlines()
        self.assertEqual(set(rule), {'|', '-'})
        return [[cell.strip(' `*') for cell in row.strip('|').split(' | ')] for row in rows]

    def test_each_table_says_what_its_registry_holds(self):
        from wama.enhancer.utils.model_config import ENHANCER_MODELS
        from wama.imager.utils.model_config import IMAGER_MODELS

        from ..app_registry import APP_CATALOG, declared_extensions
        from ..sandbox import non_sandbox_apps
        from ..utils.app_metadata import PROMPT_TARGETS

        self.assertEqual({app: set(found.split(', ')) for app, found in self._rows('app_extensions')},
                         {app: set(declared_extensions(app)) for app in non_sandbox_apps(APP_CATALOG)})
        self.assertEqual(sorted((app, field) for app, field, *_ in self._rows('prompt_targets')),
                         sorted((app, t['field']) for app, targets in PROMPT_TARGETS.items() for t in targets))
        for fact, declared in (('enhancer_models', ENHANCER_MODELS), ('imager_models', IMAGER_MODELS)):
            self.assertEqual(sorted(row[0] for row in self._rows(fact)), sorted(declared), fact)


class RenduTest(SimpleTestCase):

    def test_le_html_brut_des_md_est_echappe(self):
        html = render_markdown("Avant <script>alert(1)</script>\n\n"
                               "<div onclick='x'>bloc</div>\n")['html']
        self.assertNotIn('<script', html)
        self.assertNotIn('<div', html)
        self.assertIn('&lt;script&gt;', html)

    def test_un_lien_vers_un_doc_declare_mene_au_lecteur(self):
        html = render_markdown("[llm](docs/construction/ia/WAMA_LLM.md#skills)",
                               'AGENTS.md')['html']
        self.assertIn(f'href="{reverse("common:doc_read", args=["llm"])}#skills"', html)

    def test_un_lien_vers_une_doc_que_le_lecteur_ne_peut_pas_lire_reste_du_texte(self):
        texte = "[agents](AGENTS.md) et [guide](docs/utilisateur/transcriber-correction.md)"
        html = render_markdown(texte, 'README.md', visible=lambda d: visible_to(d, False))['html']
        self.assertNotIn(reverse('common:doc_read', args=['agents']), html)
        self.assertIn(reverse('common:doc_read', args=['user-transcriber-correction']), html)

    def test_un_lien_relatif_se_resout_depuis_le_dossier_du_doc(self):
        html = render_markdown("[carte](README.md)",
                               'wama_lab/cam_analyzer/CAM_ANALYZER_CHANGELOG.md')['html']
        self.assertIn(reverse('common:doc_read', args=['cam-readme']), html)

    def test_un_fichier_non_declare_n_est_pas_cliquable(self):
        html = render_markdown("[env](../.env) et [code](wama/settings.py)", 'AGENTS.md')['html']
        self.assertNotIn('<a ', html)
        self.assertEqual(html.count('wama-doc-horslien'), 2)

    def test_un_chemin_absolu_n_est_jamais_suivi(self):
        # Dans un `.md` du dépôt, `/x` désigne un fichier à la racine, pas une page de WAMA.
        self.assertNotIn('<a ', render_markdown("[b](/common/backends/)")['html'])

    def test_un_lien_externe_s_ouvre_ailleurs(self):
        html = render_markdown("[x](https://example.org)")['html']
        self.assertIn('href="https://example.org"', html)
        self.assertIn('target="_blank"', html)

    def test_javascript_n_est_jamais_un_lien(self):
        # markdown-it refuse le schéma (`validateLink`) : le texte reste, INERTE. La 1ʳᵉ version
        # de ce test cherchait la chaîne `javascript:` et accusait donc un texte sans danger —
        # c'est le LIEN qu'il faut chercher.
        html = render_markdown("[x](javascript:alert(1))")['html']
        self.assertNotIn('<a', html)
        self.assertNotIn('href="javascript', html)

    def test_les_titres_portent_des_ancres_uniques_et_un_texte_propre(self):
        r = render_markdown("## Règle A\n\n## Règle A\n\n### **Gras** et `code`\n")
        self.assertEqual([h['id'] for h in r['toc']], ['règle-a', 'règle-a-1', 'gras-et-code'])
        self.assertEqual(r['toc'][2]['text'], 'Gras et code')
        self.assertIn('id="règle-a-1"', r['html'])

    def test_les_tableaux_sont_rendus(self):
        self.assertIn('<table>', render_markdown("| a | b |\n|---|---|\n| 1 | 2 |\n")['html'])

    def test_un_commentaire_html_est_masque_comme_sur_github(self):
        # Les marqueurs `WAMA:FAITS` s'affichaient en texte brut avant le 2026-09-11.
        html = render_markdown("<!-- WAMA:FAITS(x) — généré -->\ncontenu\n"
                               "<!-- /WAMA:FAITS(x) -->\n")['html']
        self.assertNotIn('WAMA:FAITS', html)
        self.assertIn('contenu', html)

    def test_un_fait_en_ligne_montre_sa_valeur_sans_ses_balises(self):
        html = render_markdown(
            "Il y a <!-- WAMA:FAIT(registres) -->15<!-- /WAMA:FAIT --> registres.")['html']
        self.assertIn('Il y a 15 registres.', html)
        self.assertNotIn('WAMA:FAIT', html)

    def test_un_commentaire_cite_en_code_reste_lisible(self):
        # Masquer les commentaires ne doit pas effacer une doc qui EXPLIQUE la syntaxe.
        html = render_markdown("La balise `<!-- WAMA:FAIT(x) -->` s'écrit ainsi.")['html']
        self.assertIn('&lt;!-- WAMA:FAIT(x) --&gt;', html)


class ModuleApiTest(SimpleTestCase):
    """L'API d'une brique est lue par AST — ce qu'on montre doit être ce que le code DÉCLARE."""

    def _api(self, source):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        f = Path(tmp.name) / 'mod.py'
        f.write_text(source, encoding='utf-8')
        return module_api(f)

    def test_signatures_docstrings_et_prives_exclus(self):
        api = self._api('"""Module X.\n\nDétail qui ne sort pas."""\n'
                        'def f(a, b=1, *, c: str = "x") -> int:\n    """Fait f.\n\n    Plus."""\n'
                        'def _cache():\n    pass\n'
                        'class C(Base):\n    """La classe C."""\n')
        self.assertTrue(api['lisible'])
        self.assertEqual(api['doc'], 'Module X.')
        self.assertEqual([i['name'] for i in api['items']], ['f', 'C'])
        self.assertEqual(api['items'][0]['sig'], "f(a, b=1, *, c: str='x') -> int")
        self.assertEqual(api['items'][0]['doc'], 'Fait f.')
        self.assertEqual(api['items'][1]['sig'], 'class C(Base)')

    def test_the_detail_mode_says_what_a_caller_needs_and_changes_nothing_without_it(self):
        """2026-12-03 : the role `backend` had its own AST reader of a library's public API beside
        this one. ONE reader : `detail` adds whole docstrings, the members of a class (its
        constructor first) and the module constants ; without it the map of the bricks is as before."""
        source = ('LIMIT = 3\n_hidden = 1\n'
                  'class Worker(Base):\n    """Does the work.\n\n    Second paragraph."""\n'
                  '    def __init__(self, checkpoint: str, mode: str = "offline"):\n'
                  '        """`checkpoint` is the FILE of the weights."""\n'
                  '    def run(self, audio) -> int:\n        """Runs."""\n'
                  '    def _private(self):\n        pass\n')
        brief = self._api(source)
        self.assertEqual(['Worker'], [i['name'] for i in brief['items']])
        self.assertEqual('Does the work.', brief['items'][0]['doc'])
        self.assertNotIn('members', brief['items'][0])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        f = Path(tmp.name) / 'mod.py'
        f.write_text(source, encoding='utf-8')
        constant, worker = module_api(f, detail=True)['items']
        self.assertEqual(('constant', 'LIMIT = 3'), (constant['kind'], constant['sig']))
        self.assertEqual('class', worker['kind'])
        self.assertIn('Second paragraph.', worker['doc'])
        self.assertEqual(["__init__(self, checkpoint: str, mode: str='offline')",
                          'run(self, audio) -> int'], [m['sig'] for m in worker['members']])
        self.assertEqual('`checkpoint` is the FILE of the weights.', worker['members'][0]['doc'])

    def test_what_a_package_exports_is_read_in_the_order_it_announces(self):
        from ..dev_docs import package_exports
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        init = Path(tmp.name) / '__init__.py'
        init.write_text('from pkg.audio import load_audio as load\nfrom pkg.core import Worker\n'
                        'from pkg.core import _secret\n__all__ = ["Worker", "load"]\n',
                        encoding='utf-8')
        self.assertEqual([('Worker', 'core', 'Worker'), ('load', 'audio', 'load_audio')],
                         package_exports(init))
        self.assertEqual([], package_exports(Path(tmp.name) / 'absent.py'))

    def test_un_module_illisible_le_dit(self):
        self.assertFalse(self._api("def (:\n")['lisible'])
        self.assertFalse(module_api(Path('/nulle/part/absent.py'))['lisible'])


class DocDeveloppeurTest(TestCase):
    """Les docs dérivées couvrent TOUT leur registre — une projection partielle mentirait."""

    def test_chaque_doc_derivee_se_rend(self):
        self.assertTrue(DERIVEES, "aucune doc dérivée : le test ne mesurerait rien")
        for d in DERIVEES:
            r = render_doc(d)
            self.assertTrue(r['toc'], f"{d.key} : page sans titre")
            self.assertNotEqual(d.audience, CONSTRUCTION, d.key)

    def test_les_registres_sont_tous_projetes(self):
        from ..dev_docs import registry_entries
        from ..registries import REGISTRIES
        texte = registry_entries()
        manquants = [k for k in REGISTRIES if f"`{k}`" not in texte]
        self.assertEqual(manquants, [])

    def test_chaque_mecanisme_a_sa_section(self):
        from ..mecanismes import MECHANISMS
        toc = render_doc(BY_KEY['dev-briques'])['toc']
        self.assertEqual(sum(1 for h in toc if h['level'] == 3), len(MECHANISMS))

    def test_le_parcours_mene_au_lecteur(self):
        html = render_doc(BY_KEY['dev-parcours'])['html']
        for cle in READING_PATH:
            self.assertIn(reverse('common:doc_read', args=[cle]), html, cle)


class PageTest(TestCase):

    def setUp(self):
        self.admin = User.objects.create_superuser('docs_admin', 'docs_admin@example.org', 'x')
        self.compte = User.objects.create_user('docs_compte', password='x')

    def test_un_anonyme_est_envoye_se_connecter(self):
        r = self.client.get(reverse('common:docs_catalog'))
        self.assertEqual(r.status_code, 302)
        # `@login_required` : la redirection de connexion COMMUNE à WAMA (`LOGIN_URL`).
        self.assertTrue(r.url.startswith(resolve_url(settings.LOGIN_URL)), r.url)

    def test_un_anonyme_ne_lit_pas_meme_la_doc_utilisateur(self):
        cle = next(d.key for d in DOCS if d.audience == USER)
        r = self.client.get(reverse('common:doc_read', args=[cle]))
        self.assertEqual(r.status_code, 302)
        # `@login_required` : la redirection de connexion COMMUNE à WAMA (`LOGIN_URL`).
        self.assertTrue(r.url.startswith(resolve_url(settings.LOGIN_URL)), r.url)

    def test_un_compte_non_admin_ne_voit_que_la_doc_utilisateur(self):
        # Décision de Fabien, 2026-09-14.
        self.client.force_login(self.compte)
        r = self.client.get(reverse('common:docs_catalog'))
        self.assertEqual(r.status_code, 200)
        vues = {row['id'] for row in r.context['rows']}
        attendues = {d.key for d in DOCS if d.audience == USER}
        self.assertTrue(attendues, "aucune doc utilisateur : le test ne mesurerait rien")
        self.assertEqual(vues, attendues)
        self.assertNotContains(r, reverse('common:doc_read', args=['agents']))

    def test_un_compte_non_admin_lit_la_doc_utilisateur_et_rien_d_autre(self):
        self.client.force_login(self.compte)
        cle = next(d.key for d in DOCS if d.audience == USER)
        r = self.client.get(reverse('common:doc_read', args=[cle]))
        self.assertEqual(r.status_code, 200)
        # « Écouter » à chaque titre (2026-12-06) : la page le DÉCLARE, la voix commune le pose.
        self.assertContains(r, 'class="wama-doc-body" data-wama-listen="sections"')
        # Son pied « Source » vise la doc de construction : du texte, jamais un lien vers un 404.
        self.assertNotContains(r, reverse('common:doc_read', args=['transcriber-correction']))
        for autre in ('agents', 'dev-briques'):
            self.assertEqual(
                self.client.get(reverse('common:doc_read', args=[autre])).status_code, 404, autre)

    def test_l_admin_suit_le_lien_source_d_une_doc_utilisateur(self):
        self.client.force_login(self.admin)
        cle = next(d.key for d in DOCS if d.audience == USER)
        r = self.client.get(reverse('common:doc_read', args=[cle]))
        self.assertContains(r, reverse('common:doc_read', args=['transcriber-correction']))

    def test_l_admin_lit_le_catalogue_puis_un_doc(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse('common:docs_catalog'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, reverse('common:doc_read', args=['agents']))
        r = self.client.get(reverse('common:doc_read', args=['agents']))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'wama-doc-body')
        self.assertTrue(r.context['rendu']['toc'], "AGENTS.md sans sommaire : rendu vide ?")

    def test_l_admin_lit_une_doc_derivee(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse('common:doc_read', args=['dev-briques']))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'API publique')

    def test_une_cle_non_declaree_rend_404(self):
        self.client.force_login(self.admin)
        self.assertEqual(
            self.client.get(reverse('common:doc_read', args=['inconnu'])).status_code, 404)

    def test_le_menu_montre_la_doc_a_tout_compte_connecte(self):
        cible = reverse('common:docs_catalog')
        for compte in (self.admin, self.compte):
            self.client.force_login(compte)
            self.assertContains(self.client.get(reverse('accounts:profile')), cible)


class RegistreTest(SimpleTestCase):

    def test_le_registre_docs_derive_du_catalogue(self):
        from ..registries import DERIVED, REGISTRIES
        r = REGISTRIES['docs']
        self.assertEqual(r.nature, DERIVED)
        self.assertEqual(r.count(), len(DOCS))
        self.assertEqual(reverse(r.url_name), reverse('common:docs_catalog'))
