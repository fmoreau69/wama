# Construit la page WAMA du rapport d'évaluation des modèles de traduction (menu « Présentations & annexes »
# › Rapports, `wama.common.reports.REPORTS['translation']`). Les CHIFFRES viennent de la base, jamais
# recopiés : les notes rangées par le banc (`ResultEvaluation`, `bench --task translation --record`, une
# paire de langues après l'autre), les fiches du catalogue (`AIModel`). Le texte qui les relie est écrit ici.
#
# Le rapport SE COMPLÈTE (Fabien, 2026-12-24) : le banc le régénère après chaque mesure rangée
# (`reports.rebuild_reports_reading`). À la main (racine du dépôt, venv_linux) — lit la base, n'écrit que
# le gabarit :
#     python manage.py shell < scripts/reports/build_translation_report.py
import datetime as dt
import sys
from pathlib import Path

from django.conf import settings
from django.utils import translation

from wama.common.models import ResultEvaluation
from wama.model_manager.models import EXECUTION_CLOUD, AIModel
from wama.model_manager.services import bench
from wama.model_manager.services.internal_quality import scale_name

# Par la racine du projet, pas par le répertoire courant : le banc lance ce script depuis son processus
# (`runpy`), et `manage.py shell` l'exécute avec les globales de Django (son `__file__` n'est pas celui-ci).
HERE = Path(settings.BASE_DIR) / 'scripts' / 'reports'
if str(HERE) not in sys.path:      # rejoué par le banc dans un processus long : une fois suffit
    sys.path.insert(0, str(HERE))
from shell_page import coverage_groups, date_fr, esc, fill_shell, nb, num  # noqa: E402

OUT = HERE.parents[1] / 'wama/templates/includes/wama_rapport_translation.html'
SCALE = scale_name(bench.TRANSLATION_METRIC, bench.TRANSLATION_PROTOCOL)


def language(code):
    """Le nom français d'une langue, par la table de Django (aucune table recopiée ici)."""
    from django.utils.translation import get_language_info
    for candidate in (code, {'zh': 'zh-hans'}.get(code, '')):
        try:
            return get_language_info(candidate)['name_translated'] if candidate else code
        except KeyError:
            continue
    return code


def pair_label(pair):
    source, target = pair.split('-', 1)
    return f'{language(source)} → {language(target)}'


def mean(values):
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


rows = list(ResultEvaluation.objects.filter(metric=bench.TRANSLATION_METRIC,
                                            protocol=bench.TRANSLATION_PROTOCOL)
            .exclude(value__isnull=True).order_by('reference_name', 'model_key'))
catalog = {m.model_key: m for m in AIModel.objects.filter(model_key__in=[r.model_key for r in rows])}
by_reference = {}
for r in rows:
    by_reference.setdefault(r.reference_name, []).append(r)


def where(key):
    m = catalog.get(key)
    if m is None:
        return 'hors catalogue'
    if m.execution == EXECUTION_CLOUD:
        return 'distant souverain' if getattr(m, 'hosting', '') == 'sovereign' else 'distant'
    return 'local'


def section(reference, lines):
    declared = sorted({p for r in lines for p in (r.detail or {}).get('pairs_declared') or []}
                      or {p for r in lines for p in (r.detail or {}).get('scores') or {}})
    measured = {r.model_key: (r.detail or {}).get('scores') or {} for r in lines}

    def average(r, pairs):
        return mean([measured[r.model_key][p]['chrf'] for p in pairs]) or 0
    # Colonnes : les modèles qui ont mesuré le plus de paires d'abord, puis leur moyenne.
    ranked = sorted(lines, key=lambda r: (-len(measured[r.model_key]), -average(r, measured[r.model_key])))
    out = [f'<h2>{esc(reference)}</h2>',
           f'<p>{len(lines)} modèle(s) mesuré(s) ; {len(declared)} paires de langues déclarées par la '
           f'référence.</p>']
    # Un graphique par ÉTENDUE mesurée (2026-12-28) : deux modèles ne se comparent que sur les mêmes paires, et
    # certains n'en mesurent que deux — un seul graphique, sur ce que TOUS ont mesuré, n'en gardait qu'une.
    for common, keys in coverage_groups(measured):
        compared = sorted((r for r in lines if r.model_key in keys), key=lambda r: -average(r, common))
        lo = average(compared[-1], common)
        bars = []
        for r in compared:
            value = average(r, common)
            cls = ' best' if r is compared[0] else ''
            width = max(4.0, (value - max(0.0, lo - 10)) / (100 - max(0.0, lo - 10)) * 100)
            bars.append(f'<div class="br{cls}"><span class="lab">{esc(catalog[r.model_key].name if r.model_key in catalog else r.model_key)}'
                        f'</span><span class="cell"><span class="bar"><i style="width:{width:.1f}%"></i>'
                        f'<b>{num(value, 2)}</b></span></span><span class="lab">{esc(where(r.model_key))}</span></div>')
        what = (f'chrF moyen sur {len(common)} paires' if len(common) > 2
                else 'chrF ' + ' et '.join(pair_label(p) for p in common))
        out.append(f'<figure class="chart"><figcaption><strong>{esc(what)} — {len(compared)} modèles</strong>'
                   '<span>Plus haut = mieux. Le chrF d\'une '
                   'paire est celui du corpus (toutes ses phrases), comme le publient les bancs.</span>'
                   f'</figcaption><div class="bars2">{"".join(bars)}</div></figure>')
    head = ''.join(f'<th>{esc(catalog[r.model_key].name if r.model_key in catalog else r.model_key)}</th>'
                   for r in ranked)
    body = []
    for pair in declared:
        cells = []
        values = {r.model_key: measured[r.model_key].get(pair, {}).get('chrf') for r in ranked}
        top = max((v for v in values.values() if v is not None), default=None)
        for r in ranked:
            v = values[r.model_key]
            cells.append('<td>—</td>' if v is None else
                         f'<td>{"<strong>" if v == top else ""}{num(v, 2)}{"</strong>" if v == top else ""}</td>')
        body.append(f'<tr><td>{esc(pair_label(pair))}</td>{"".join(cells)}</tr>')
    totals = []
    for r in ranked:
        d = r.detail or {}
        totals.append(f'<td>{num(100 * (1 - r.value), 2)} — {nb(d.get("sentences") or 0)} phrases, '
                      f'{nb(d.get("failures") or 0)} échec(s), '
                      f'{num((d.get("ms_per_sentence") or 0) / 1000, 1)} s/phrase</td>')
    out.append('<div class="tbl"><table><thead><tr><th>Paire</th>' + head + '</tr></thead><tbody>'
               + ''.join(body) + '<tr><td><em>Note rangée (chrF moyen par phrase)</em></td>'
               + ''.join(totals) + '</tr></tbody></table></div>')
    return '\n'.join(out)


with translation.override('fr'):
    sections = [section(reference, lines) for reference, lines in by_reference.items()]
today = dt.date.today()
intro = (
    '<p>Ce rapport se complète au fil des mesures : le banc de traduction de WAMA (<code>bench --task '
    'translation --record</code>) traduit une paire de langues après l\'autre, par le service commun de '
    'traduction — le même que celui des apps —, et la page se régénère après chaque paire rangée. Une case '
    '« — » est une paire que ce modèle n\'a pas mesurée. Deux modèles ne se comparent que sur les mêmes '
    'paires : il y a un graphique par étendue mesurée.</p>'
    '<p>La référence est FLORES+ (découpage devtest, 1012 phrases par langue, traduites par des '
    'professionnels), l\'anglais en pivot. Chaque phrase traduite est comparée à la traduction publiée par '
    'chrF (sacrebleu) : la proximité des caractères, de 0 à 100, plus haut = mieux. La note rangée est '
    'l\'écart moyen par phrase ; c\'est elle que le choix automatique du traducteur lit, et il ne compare '
    'deux modèles que mesurés sur exactement les mêmes phrases.</p>')
if not sections:
    sections = ['<p>Aucune mesure rangée pour l\'instant.</p>']
page = fill_shell(
    title='Évaluation des modèles de traduction', kicker='Évaluation · traduction',
    sub=f'Mesuré dans WAMA sur FLORES+, chrF · généré le {date_fr(today)}',
    comment=("  Rapport d'évaluation des modèles de traduction — GÉNÉRÉ depuis les mesures rangées\n"
             "  (`ResultEvaluation`, échelle translation_chrf_gap) par `scripts/reports/build_translation_report.py`,\n"
             "  relancé par le banc après chaque paire rangée (`reports.rebuild_reports_reading`). Ne pas éditer.\n"),
    foot=("Mesures du banc de traduction de WAMA, rangées par modèle et complétées paire par paire. Le détail "
          "et sa lecture vivent dans la doc de construction (qualité des modèles)."),
    body=intro + '\n'.join(sections),
    evaluations={r.model_key: [SCALE] for r in rows})
OUT.write_text(page, encoding='utf-8')
print('written', OUT, len(page), 'bytes')
