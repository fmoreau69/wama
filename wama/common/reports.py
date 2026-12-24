"""Les RAPPORTS publiés par WAMA — une déclaration, lue par tous ceux qui les montrent.

Un rapport est une page servie à `/reports/<slug>/` (`wama.views.report`), générée par son script
de `scripts/reports/` dans l'enveloppe commune (`scripts/reports/report_shell.html`). Il s'AJOUTE
par sa ligne ici, jamais par une entrée de menu ou un lien écrit à la main : le menu
« Présentations & annexes » de l'accueil les liste, et l'onglet « À propos » d'une app montre ceux
qui la concernent (`apps`). La génération automatique des rapports d'évaluation (WAMA_QUALITE,
« Rapports d'évaluation GÉNÉRÉS ») y déclarera les siens.

Déplacé de `wama/views.py` le 2026-11-03 : le substrat (`app_about`) le lit, et une vue du site
n'est pas un lieu que le substrat importe.
"""
import logging
import re
from functools import lru_cache

logger = logging.getLogger(__name__)

#: slug → gabarit, titre, ligne de détail, et les apps dont le rapport parle (leur clé de
#: déclaration : une jumelle hérite des rapports de sa source, `app_about.declaration_key`).
#: `apps` vide : un rapport TRANSVERSAL, qui ne parle d'aucune app en particulier — il se lit
#: depuis le menu de l'accueil, aucun onglet « À propos » ne le porte.
REPORTS = {
    'transcription': {
        'template': 'includes/wama_rapport_transcription.html',
        'label': 'Évaluation des moteurs de transcription',
        'detail': 'Mesuré dans WAMA, octobre 2026',
        'apps': ('transcriber',),
    },
    'cam-analyzer': {
        'template': 'includes/wama_rapport_cam_analyzer.html',
        'label': 'Analyse vidéo de la navette aux intersections',
        'detail': 'Pipeline du cam_analyzer sur les données ENA, généré depuis les registres',
        'apps': ('cam_analyzer',),
    },
    # Le pendant « ce que livrent les fichiers » du rapport précédent (Fabien, 2026-12-16) : les colonnes
    # des deux CSV par véhicule, et quelles lignes ils contiennent — pas la chaîne qui les calcule.
    'cam-analyzer-exports': {
        'template': 'includes/wama_rapport_cam_analyzer_exports.html',
        'label': 'Exports par véhicule du Cam Analyzer : les colonnes',
        'detail': 'Insertions aux intersections et dépassements, colonne par colonne, session ENA',
        'apps': ('cam_analyzer',),
    },
    'anonymizer': {
        'template': 'includes/wama_rapport_anonymizer.html',
        'label': "Évaluation des détecteurs de l'Anonymizer",
        'detail': 'Visages (WIDER FACE) et plaques, généré depuis les mesures du banc',
        'apps': ('anonymizer',),
    },
    # Le rapport qui se COMPLÈTE (Fabien, 2026-12-24 : « un rapport du même type qui se complète au
    # fur et à mesure des traductions ») : `builder` le régénère depuis les mesures rangées, et le banc
    # le relance après chaque mesure de l'échelle qu'il lit (`reads`, `rebuild_reports_reading`).
    # `apps` vide : la traduction est un service commun, aucune app ne la porte seule.
    'translation': {
        'template': 'includes/wama_rapport_translation.html',
        'label': 'Évaluation des modèles de traduction',
        'detail': 'FLORES+, anglais en pivot, chrF — complété à chaque paire de langues mesurée',
        'apps': (),
        'builder': 'scripts/reports/build_translation_report.py',
        'reads': ('translation_chrf_gap',),
    },
    # Le pendant rédigé de la présentation `licensing/` (2026-11-25) : politique dans LICENSING.md,
    # chiffres de `license_audit`.
    'licensing': {
        'template': 'includes/wama_rapport_licensing.html',
        'label': 'Licences et dépôt de WAMA',
        'detail': "Document de travail : licence du code, non-commercial, dépôt — généré depuis l'audit des licences",
        'apps': (),
    },
}

#: Les PRÉSENTATIONS de l'accueil (« Présentations & annexes ») : route → titre, ligne de détail,
#: icône. Elles étaient écrites à la main dans `home.html` jusqu'au 2026-12-15 — l'assistant ne
#: pouvait ni y emmener ni savoir qu'on s'y trouvait (décision de Fabien, le même jour :
#: « l'assistant sache sur quelle page l'utilisateur est et puisse afficher une page sur demande »).
#: Le menu de l'accueil, la navigation de l'assistant (`navigation.published_pages`) ET l'export
#: PDF (`wama.views.PDF_PAGES`, ses routes `<page>/pdf/` dans `wama/urls.py`) lisent cette SEULE
#: déclaration (2026-12-16 : le gabarit et la forme vivaient à part, et une présentation déclarée
#: sans sa route d'options faisait tomber l'accueil). `slides` : une page 16:9 par étape (« canvas »)
#: plutôt qu'un document A4. Ce que la VUE donne au gabarit (la frise, les mesures des licences)
#: reste du code, à côté d'elle (`wama.views.PDF_CONTEXTS`).
PRESENTATIONS = {
    'presentation': {'label': 'La présentation interactive', 'icon': 'fa-play-circle',
                     'detail': 'Constat, quatre mondes, droits en 3D, fabrique',
                     'template': 'includes/wama_presentation.html', 'slides': True},
    'architecture': {'label': "L'architecture technique", 'icon': 'fa-sitemap',
                     'detail': 'Comment WAMA est construit, en clair',
                     'template': 'includes/wama_architecture.html', 'slides': True},
    'fiches': {'label': 'Le système de fiches', 'icon': 'fa-folder-open',
               'detail': 'Une fiche décrit, la plateforme se construit',
               'template': 'includes/wama_fiches.html', 'slides': False},
    'licensing': {'label': 'Licences et dépôt', 'icon': 'fa-scale-balanced',
                  'detail': 'Licence du code, non-commercial, dépôt du logiciel',
                  'template': 'includes/wama_licensing.html', 'slides': True},
}

#: Présentations ARCHIVÉES (jamais détruites, décision de Fabien du 2026-09-25) : slug → gabarit.
#: Ajouter une version = y déplacer l'ancien gabarit (git mv) et déclarer sa ligne ici ; le menu
#: de l'accueil et l'assistant les listent depuis ce même dict. Déplacé de `wama/views.py` le
#: 2026-12-15, pour la même raison que `REPORTS` : le substrat (la navigation) le lit.
ARCHIVED_PRESENTATIONS = {
    '2026-v1': {
        'template': 'includes/archive/wama_presentation_2026-v1.html',
        'label': 'Présentation v1 (diaporama, 2026)',
    },
    # Remplacée le 2026-10-13 par la v3, resserrée pour un exposé de 20 minutes.
    '2026-v2': {
        'template': 'includes/archive/wama_presentation_2026-v2.html',
        'label': 'Présentation v2 (canvas, octobre 2026)',
    },
    # Remplacée le 2026-10-03 par l'architecture sur le moteur « canvas » de la présentation v2.
    'architecture-2026-v1': {
        'template': 'includes/archive/wama_architecture_2026-v1.html',
        'label': 'Architecture v1 (diaporama, juin 2026)',
    },
}


def published_pages() -> list:
    """Les pages PUBLIÉES de l'accueil, dans l'ordre de son menu : présentations, rapports,
    archives — `[{'key', 'kind', 'label', 'detail', 'icon', 'url'}]`. Le menu de l'accueil et la
    navigation de l'assistant lisent cette liste : ils ne peuvent plus diverger."""
    from django.urls import NoReverseMatch
    from django.urls import reverse as _reverse

    def reverse(name, args=None):
        # Une page déclarée sans sa route se dit au journal et sort du menu : elle ne fait jamais
        # tomber l'accueil (2026-12-16) — `tests_account_pages` exige qu'aucune ne manque.
        try:
            return _reverse(name, args=args)
        except NoReverseMatch:
            logger.warning("[reports] page publiée sans route : %s %s", name, args or '')
            return ''
    # `pdf_options` : la route des options d'export PDF (`wama.views.PDF_PAGES`) ; une archive
    # n'en a pas (autre moteur de diaporama).
    pages = [{'key': name, 'kind': 'presentation', 'label': p['label'], 'detail': p['detail'],
              'icon': p['icon'], 'url': reverse(name),
              'pdf_options': reverse(f'{name}_pdf_options')} for name, p in PRESENTATIONS.items()]
    pages += [{'key': f'report:{slug}', 'kind': 'report', 'slug': slug, 'label': r['label'],
               'detail': r['detail'], 'icon': 'fa-chart-bar', 'url': reverse('report', args=[slug]),
               'pdf_options': reverse('report_pdf_options', args=[slug])}
              for slug, r in REPORTS.items()]
    pages += [{'key': f'archive:{slug}', 'kind': 'archive', 'slug': slug, 'label': a['label'],
               'detail': '', 'icon': 'fa-box-archive',
               'url': reverse('presentation_archive', args=[slug])}
              for slug, a in ARCHIVED_PRESENTATIONS.items()]
    return [p for p in pages if p['url'] and p.get('pdf_options', True)]

# Le sous-titre que l'enveloppe commune pose sous le titre (`report_shell.html`, `@@SUB@@`) ; son
# dernier segment (« · généré le 16 octobre 2026 ») est la date que le générateur y a écrite.
_SUBTITLE = re.compile(r'<p class="sub">(.*?)</p>', re.S)
# Ce que le rapport ÉVALUE (`@@EVALUATIONS@@`, `fill_shell(evaluations=)`) : `{clé de modèle:
# [échelle interne, …]}`, écrit par son générateur — les mesures que la page présente.
_EVALUATIONS = re.compile(r'<meta name="wama-evaluations" content="([^"]*)">')


@lru_cache(maxsize=None)
def _page_facts(path: str, mtime: float) -> tuple:
    """`(date, évaluations)` lues dans la page ; `mtime` fait relire une page régénérée."""
    import html
    import json
    with open(path, encoding='utf-8') as f:
        page = f.read()
    found = _SUBTITLE.search(page)
    date = found.group(1).rsplit(' · ', 1)[-1].strip() if found else ''
    declared = _EVALUATIONS.search(page)
    try:
        evaluations = json.loads(html.unescape(declared.group(1))) if declared else {}
    except ValueError:
        evaluations = {}
    return date, {k: list(v) for k, v in evaluations.items()} if isinstance(evaluations, dict) else {}


def _facts(slug: str) -> tuple:
    import os
    from django.template import TemplateDoesNotExist
    from django.template.loader import get_template
    try:
        path = get_template(REPORTS[slug]['template']).origin.name
        return _page_facts(path, os.path.getmtime(path))
    except (KeyError, TemplateDoesNotExist, OSError):
        return '', {}


def report_date(slug: str) -> str:
    """La date du rapport telle que son générateur l'a écrite (« généré le 16 octobre 2026 »),
    lue dans la page — jamais recopiée dans la déclaration, où elle périmerait à la régénération
    suivante. Vide si la page ne la porte pas."""
    return _facts(slug)[0]


def report_evaluations(slug: str) -> dict:
    """Ce que le rapport évalue, lu dans la page : `{clé de modèle: [échelle interne, …]}` — vide
    pour un rapport qui ne mesure pas de modèles (celui du cam_analyzer) ou une page d'avant."""
    return _facts(slug)[1]


def _entry(slug: str) -> dict:
    from django.urls import reverse
    return {'slug': slug, 'label': REPORTS[slug]['label'], 'date': report_date(slug),
            'url': reverse('report', args=[slug])}


def reports_for(app_key: str) -> list:
    """Les rapports qui parlent de l'app (sa clé de déclaration) : `[{slug, label, date, url}]`."""
    return [_entry(slug) for slug, entry in REPORTS.items() if app_key in entry.get('apps', ())]


def rebuild_reports_reading(metric: str) -> list:
    """Régénère les rapports qui lisent cette échelle (`REPORTS[…]['reads']`, par leur `builder`),
    dans le processus de l'appelant — le banc, après chaque mesure rangée. Rend les slugs régénérés.
    Un générateur en échec se dit au journal et n'arrête jamais la mesure qui l'a déclenché. Sous le
    lanceur de tests (`WAMA_RUNNING_TESTS`), rien : la page vit dans l'arbre du code, qu'un test
    n'écrit jamais (vécu le jour même : un banc de test a réécrit la vraie page avec ses mesures)."""
    import runpy
    from django.conf import settings
    if getattr(settings, 'WAMA_RUNNING_TESTS', False):
        return []
    done = []
    for slug, entry in REPORTS.items():
        if metric not in entry.get('reads', ()) or not entry.get('builder'):
            continue
        try:
            runpy.run_path(str(settings.BASE_DIR / entry['builder']), run_name='__wama_report__')
            done.append(slug)
        except Exception:  # noqa: BLE001 — le rapport suit la mesure, il ne la commande pas
            logger.warning("[reports] régénération de « %s » en échec", slug, exc_info=True)
    return done


def reports_evaluating(model_keys) -> dict:
    """Les rapports qui évaluent chacun de ces modèles : `{clé: [{slug, label, date, url,
    scales}]}`, `scales` les échelles internes que le rapport présente pour lui. La mesure
    interne d'un modèle (`internal_quality`) mène ainsi au rapport qui la porte — demande de
    Fabien, 2026-11-05. Un modèle qu'aucun rapport n'évalue est absent."""
    wanted = set(model_keys)
    out = {}
    for slug in REPORTS:
        evaluations = report_evaluations(slug)
        hits = wanted & set(evaluations)
        if not hits:
            continue
        entry = _entry(slug)
        for key in hits:
            out.setdefault(key, []).append({**entry, 'scales': list(evaluations[key])})
    return out
