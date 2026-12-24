"""Tests de `check_model_completeness` — la carte des trous des modèles INSTALLÉS.

Ce contrôle est né du 🔚 point d'entrée du 02/09 (« vérifier les informations de l'ENSEMBLE
des modèles installés »). Ce qu'il faut protéger tient en deux points, tous deux appris à
la mesure du 03/09 :

  1. **la SÉPARATION des deux situations de backend.** `backend_missing()` est PERMISSIF par
     construction : pas de moteur déclaré ⇒ pas de verdict (décision écrite dans
     `manager.py:32-35`). Le rapport distingue donc « on SAIT qu'il manque un backend »
     (`backend_unserved`, actionnable — c'est Qwen3-TTS) de « le modèle est hors du périmètre
     du verdict » (`backend_out_of_scope`). Les fondre en un seul compte ferait disparaître
     la nuance qui décide s'il y a quelque chose à faire ;
  2. **le contrôle NE GARDE RIEN** — un backend écrit dont le runtime attend un GO humain
     est un état légitime. Un gate rouge en permanence se relit comme la normale.

⚠⚠ `backend_out_of_scope` NE VEUT PAS DIRE « cassé » — rectification du 03/09 même (recadrage
Fabien : « normalement le grisage est effectif de bout en bout ». Il l'EST : `backend_missing`
→ `get_registry_models` → `data-backend-missing` → grisage client → exclusion du tirage,
chaîne vérifiée maillon par maillon). Décomposition MESURÉE des 16 du jour : **10** sont des
lignes `huggingface:*` non rattachées à une app, donc absentes de tout select (filtré par
`source`) ; **6** sont routées par le gestionnaire de backends propre à leur app
(composer/reader, antérieur à l'inventaire commun) et fonctionnent. **Aucune n'est cassée.**
Le seul constat sans réserve est table-transformer, dont le backend EXISTE (B2 n°1) sans
qu'aucune ligne ne le déclare.
"""

from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from wama.model_manager.models import AIModel


def _installe(model_key, **extra):
    return AIModel.objects.create(
        model_key=model_key, name=model_key, model_type='speech',
        source=extra.pop('source', 'synthesizer'),
        vram_gb=extra.pop('vram_gb', 4.0), is_downloaded=True, is_available=True,
        license=extra.pop('license', 'mit'),
        capabilities=extra.pop('capabilities', {'task': 'text-to-speech'}),
        **extra,
    )


def _rapport(**kwargs):
    import json
    sortie = StringIO()
    call_command('check_model_completeness', '--json', stdout=sortie, **kwargs)
    return json.loads(sortie.getvalue())


class CompletenessTest(TestCase):

    def test_un_modele_sans_moteur_ni_backend_ref_sort_du_perimetre_du_verdict(self):
        """Axe `backend_out_of_scope` = « ni moteur déclaré ni app qui le porte ». Jusqu'au
        2026-09-29, `backend_missing()` rendait None pour lui (permissivité justifiée par 159
        modèles sur 174 sans moteur) ; depuis, il est GRISÉ — aucune route d'exécution. Le
        rapport le compte toujours À PART de `backend_unserved` : le remède n'est pas le même
        (déclarer le moteur d'abord, écrire le backend ensuite)."""
        from wama.common.backends.manager import backend_missing
        m = _installe('test:sans-moteur', composition={}, source='huggingface')
        axes = _rapport()['axes']
        self.assertIn('test:sans-moteur', axes['backend_out_of_scope'])
        self.assertNotIn('test:sans-moteur', axes['backend_unserved'])
        self.assertIn('aucune route', backend_missing(m) or '')

    def test_un_backend_ref_pose_sort_le_modele_du_hors_verdict(self):
        """`backend_ref` = « l'app assume son moteur » (doctrine de `backend_missing`).
        Le rapport doit suivre la MÊME règle que le grisage, sinon il accuserait des
        modèles que le système considère servis."""
        _installe('test:avec-backend-ref', backend_ref='ollama', composition={})
        axes = _rapport()['axes']
        self.assertNotIn('test:avec-backend-ref', axes['backend_out_of_scope'])
        self.assertNotIn('test:avec-backend-ref', axes['backend_unserved'])

    def test_un_moteur_declare_sans_inventaire_est_rouge_pas_hors_verdict(self):
        """Deux situations à ne JAMAIS confondre : « on SAIT qu'il manque un backend »
        (rouge — actionnable, c'est Qwen3-TTS, et le tirage l'exclut) et « le modèle est
        hors du périmètre du verdict » (garde permissive — rien à faire dans la plupart
        des cas). Les fondre en un seul compte ferait lire la seconde comme la première,
        c'est-à-dire annoncer des pannes là où il n'y en a pas."""
        _installe('test:moteur-inconnu',
                  composition={'runtime': {'engine': 'moteur-qui-nexiste-pas'}})
        axes = _rapport()['axes']
        self.assertIn('test:moteur-inconnu', axes['backend_unserved'])
        self.assertNotIn('test:moteur-inconnu', axes['backend_out_of_scope'])

    def test_licence_et_vram_manquantes_sont_relevees(self):
        """Une licence inconnue bloque toute décision de diffusion (LICENSING.md) et une
        VRAM nulle fait échapper le modèle à la sélection VRAM-aware — deux trous qui
        n'empêchent pas le modèle de paraître parfaitement installé."""
        _installe('test:sans-licence', license='', backend_ref='x')
        _installe('test:sans-vram', vram_gb=0, backend_ref='x')
        axes = _rapport()['axes']
        self.assertIn('test:sans-licence', axes['license_missing'])
        self.assertIn('test:sans-vram', axes['vram_missing'])

    def test_une_vram_estimee_est_distinguee_d_une_vram_absente(self):
        """`vram_estimated` était ÉCRIT par la découverte et relu par personne. Un plancher
        estimé depuis les poids n'est pas une absence : il est utilisable, il attend juste
        un banc. Les confondre ferait réestimer ce qui l'est déjà."""
        _installe('test:vram-estimee', vram_gb=3.1, backend_ref='x',
                  extra_info={'vram_estimated': True})
        axes = _rapport()['axes']
        self.assertIn('test:vram-estimee', axes['vram_never_measured'])
        self.assertNotIn('test:vram-estimee', axes['vram_missing'])

    def test_une_vram_estimee_puis_MESUREE_sort_de_l_axe_estime(self):
        """La mesure au chargement est rendue au catalogue depuis le 2026-09-14
        (`extra_info['vram_measured']`) : un plancher estimé qui a été mesuré n'attend plus de
        banc — `vram_estimated` ne se levait jamais seul, faute de chemin de retour."""
        _installe('test:vram-mesuree', vram_gb=3.1, backend_ref='x',
                  extra_info={'vram_estimated': True,
                              'vram_measured': {'max_gb': 3.0, 'last_gb': 3.0, 'n': 1}})
        axes = _rapport()['axes']
        self.assertNotIn('test:vram-mesuree', axes['vram_never_measured'])

    def test_une_mesure_AU_DELA_du_declare_est_relevee(self):
        """Le défaut du 29/07 : Qwen-Image déclaré 16 Go, 38,1 Go alloués au chargement."""
        _installe('test:sous-declaree', vram_gb=16, backend_ref='x',
                  extra_info={'vram_measured': {'max_gb': 38.1, 'last_gb': 38.1, 'n': 1}})
        _installe('test:conforme', vram_gb=16, backend_ref='x',
                  extra_info={'vram_measured': {'max_gb': 15.2, 'last_gb': 15.2, 'n': 1}})
        axes = _rapport()['axes']
        self.assertIn('test:sous-declaree', axes['vram_under_declared'])
        self.assertNotIn('test:conforme', axes['vram_under_declared'])

    def test_le_controle_ne_garde_rien_meme_avec_des_trous(self):
        """DÉCISION EXPLICITE, protégée ici parce qu'elle est tentante à « corriger » :
        aucun constat de ce rapport n'est interdit (un backend écrit dont le runtime attend
        un GO humain est légitime). Un gate rouge en permanence finit par être relu comme
        la normale — le défaut que `/reprise` documente sur son attendu de suite."""
        _installe('test:trou', license='', vram_gb=0, composition={})
        try:
            call_command('check_model_completeness', stdout=StringIO())
        except SystemExit as e:                      # pragma: no cover — le régression-cas
            self.fail(f"le contrôle a gardé (exit {e.code}) : c'est une CARTE, pas un gate")

    def test_les_lignes_yolo_sont_repliees_par_defaut(self):
        """~47 lignes de même forme, déclarées en famille : les déplier noierait les trous
        réels. `--yolo` reste disponible pour qui veut les voir."""
        _installe('test:yolo11n-seg', composition={})
        replies = _rapport()['yolo_folded']
        self.assertGreaterEqual(replies, 1)
        self.assertNotIn('test:yolo11n-seg', _rapport()['axes']['backend_out_of_scope'])
        self.assertIn('test:yolo11n-seg', _rapport(yolo=True)['axes']['backend_out_of_scope'])


class WeightsAxesTest(TestCase):
    """Les deux axes du POIDS PAR COMPOSANT (2026-09-20, question de Fabien : « les pics ne
    devraient-ils pas venir du catalogue ? »).

    Sa question portait sur mes tests de `peaks_from_weights`, qui épinglent des chiffres FIXES.
    C'est la place d'un test unitaire — il tient la FONCTION, et lire la base le ferait casser dès
    qu'un modèle est désinstallé, sur une autre machine ou dans un clone neuf. Mais il avait
    raison sur ce qui MANQUAIT : rien ne regardait les DONNÉES. C'est ce que ces axes font, et
    ils vivent là où les autres cartes de complétude vivent déjà.
    """

    def test_a_line_without_per_component_weights_is_listed(self):
        """Sans ce relevé, le rang « source » de la cascade n'existe pas pour cette ligne et
        l'empreinte retombe sur la valeur déclarée — sans que rien ne le dise."""
        _installe('test:sans-poids', backend_ref='ollama', vram_gb=8)
        axes = _rapport()['axes']
        self.assertIn('test:sans-poids', axes['weights_missing'])
        self.assertNotIn('test:sans-poids', axes['peak_under_declared'])

    def test_the_smallest_peak_above_the_declaration_is_a_false_declaration(self):
        """Si le PLUS GROS COMPOSANT (le pic du déchargement, donc le plus petit des deux)
        dépasse déjà la VRAM déclarée, la déclaration est fausse quelle que soit la stratégie.
        Cas réel : hunyuan-image-2.1 déclare 16 Go pour un transformer de 32,5 — et le garde de
        cohérence de l'imager ne pouvait pas le voir, puisqu'il compare deux TABLES entre elles,
        jamais aux fichiers."""
        _installe('test:sous-declare', backend_ref='ollama', vram_gb=16,
                  extra_info={'weights': {'total_gb': 49.5, 'largest_gb': 32.5}})
        _installe('test:coherent', backend_ref='ollama', vram_gb=16,
                  extra_info={'weights': {'total_gb': 20.2, 'largest_gb': 10.5}})
        axes = _rapport()['axes']
        self.assertIn('test:sous-declare', axes['peak_under_declared'])
        self.assertNotIn('test:coherent', axes['peak_under_declared'],
                         "un pic SOUS la déclaration n'est pas un défaut : c'est le cas normal")
        self.assertNotIn('test:sous-declare', axes['weights_missing'])


class QualityUnknownAxisTest(TestCase):
    """2026-12-24 (Fabien : « tous les modèles qui rentrent dans WAMA doivent avoir un minimum
    d'informations tirées pour pouvoir les comparer ») : a DRAWABLE model that no stage of the
    cascade rates — the measured case, BLIP drawn for captioning with nothing comparing it — is
    listed, read through the quality sheet (`quality_facts.strongest_signal`). Remote models count :
    they are drawable."""

    def test_a_drawable_model_rated_by_no_stage_is_listed_and_a_prior_takes_it_out(self):
        _installe('test:nothing', backend_ref='x')
        _installe('test:with-prior', backend_ref='x', quality_index=42.0)
        AIModel.objects.create(model_key='remote:nothing', name='remote', model_type='llm',
                               source='remote', execution='cloud', is_available=True)
        AIModel.objects.create(model_key='remote:off', name='off', model_type='llm',
                               source='remote', execution='cloud', is_available=False)
        listed = _rapport()['axes']['quality_unknown']
        self.assertIn('test:nothing', listed)
        self.assertIn('remote:nothing', listed)
        self.assertNotIn('test:with-prior', listed)
        self.assertNotIn('remote:off', listed, 'not drawable : not listed')


class TheCatalogueSaysWhatTheSelectsSayTest(TestCase):
    """Le model manager porte le verdict d'exécutabilité des selects d'app (2026-11-08).

    Vécu : ACE-Step 1.5, moteur déclaré et validé, aucun backend encore — le Composer le
    grisait « backend absent », l'inspecteur du model manager le disait « téléchargé,
    disponible ». `is_available` ne dit que l'appartenance aux choix ; seul `backend_missing`
    dit qu'un backend sait l'exécuter, et c'est le MÊME verdict partout."""

    def test_the_catalogue_listing_serves_the_verdict_of_the_selects(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from wama.common.backends.manager import backend_missing
        row = _installe('huggingface:Org/NoBackend', source='huggingface',
                        composition={'runtime': {'engine': 'no_such_engine_2026'}})
        admin = get_user_model().objects.create_superuser('verdict_listing', password='x')
        self.client.force_login(admin)
        listed = {m['model_key']: m for m in
                  self.client.get(reverse('model_manager:api_models_db')).json()['models']}
        self.assertEqual(backend_missing(row), listed[row.model_key]['backend_missing'])
        self.assertTrue(listed[row.model_key]['backend_missing'])

    def test_the_inspector_says_it_before_available(self):
        from pathlib import Path
        page = (Path(__file__).resolve().parents[1] / 'templates' / 'model_manager'
                / 'index.html').read_text(encoding='utf-8')
        badge = page.index('m.is_available && m.backend_missing')
        self.assertLess(badge, page.index("m.is_available ? '<span class=\"badge bg-success-subtle"))
        self.assertIn('backend absent</span>', page[badge:badge + 300])
