"""La FICHE DE QUALITÉ d'un modèle — ce que WAMA sait de sa qualité et de son coût, en clair, dans
l'ordre de la cascade du tirage (2026-12-20, demande de Fabien : « accéder à toutes ces infos depuis
le model manager et la constellation des modèles […] complètement schéma-driven »).

UNE déclaration (`QUALITY_FACTS`), UNE lecture (`quality_facts_for`), trois surfaces qui la rendent
sans rien recomposer :
  • le volet de la gestion des modèles — `{section: 'Qualité', facts: 'quality_facts'}`, la forme
    générique `facts` de `WamaDetails` (texte et liens d'un fait, échappés par la brique) ;
  • la fiche de la constellation des modèles — une section `kv` (`model_scene`), et la coloration
    « Classé par » (`strongest_signal`) ;
  • l'assistant — `get_ai_model` (`tool_api`), champ `quality`.
Jusqu'ici, chacune lisait `benchmark_meta` à sa façon (trois lecteurs écrits à la main, dont deux
recopiaient la même lecture des mesures internes) ; aucune ne montrait la capacité de l'indice
unifié, la vitesse apprise ni la proposition de retrait d'un modèle dominé.

Un fait : `{key, label, text, links}` — `links` : `[{label, url, date}]` (les rapports qui présentent
une mesure WAMA). Un modèle qui n'a rien sur une ligne ne la porte pas. Les libellés des étages sont
ceux du tirage (`model_selector.STAGE_LABELS`), les provenances et appariements ceux de la synchro
des bancs (`benchmark_sync.PROVENANCE_LABELS`, `MATCHED_BY_LABELS`, `NATURE_LABELS`).
"""
from __future__ import annotations

from typing import Dict, Iterable, List

from .unified_index import current_capacities

#: Le fait « Classé par » : la clé d'étage la plus forte que le modèle porte (`strongest_signal`).
SIGNAL_KEY = 'ranked_by'
#: Les valeurs de `strongest_signal`, du plus fort au plus faible — des clés d'étage du tirage
#: (`model_selector.STAGE_LABELS`), la coloration « Classé par » de la constellation les lit.
SIGNALS = ('internal', 'unified', 'benchmark', 'prior', 'none')


def _value(v) -> str:
    """Une valeur de banc telle qu'elle se lit — une décimale, la règle de `WamaModelHelp.benchValue`
    (une donnée affichée sur une card et dans sa fiche se lit pareil)."""
    try:
        return f'{float(v):.1f}'
    except (TypeError, ValueError):
        return str(v)


def _rate(v) -> str:
    """Une mesure WAMA, un taux de 0 à 1, telle qu'elle se lit partout dans la fiche."""
    return f'{float(v) * 100:.1f} %'


def internal_readings(model_keys: Iterable[str]) -> Dict[str, List[dict]]:
    """Les MESURES WAMA de chaque modèle (`internal_quality.internal_scores`), chaque échelle avec
    les rapports qui la présentent (`common.reports.reports_evaluating`, `{label, date, url}`) — la
    lecture unique de la gestion des modèles, de l'assistant et de cette fiche (elle était écrite
    deux fois, `views.api_models_db` et `tool_api._internal_summary`)."""
    from wama.common.reports import reports_evaluating
    from .internal_quality import internal_scores
    try:
        internal = internal_scores(list(model_keys))
    except Exception:
        return {}
    try:
        # Une note lue chez un jumeau (`measured_on`) se présente dans le rapport de CE jumeau.
        evaluated_in = reports_evaluating({*internal, *(k for scales in internal.values() for s in scales
                                                        for k in s.get('measured_on') or ())})
    except Exception:
        evaluated_in = {}
    for key, scales in internal.items():
        for scale in scales:
            found = {r['url']: {k: r[k] for k in ('label', 'date', 'url')}
                     for one in (key, *(scale.get('measured_on') or ()))
                     for r in evaluated_in.get(one, ()) if scale['scale'] in r['scales']}
            scale['reports'] = list(found.values())
    return internal


def strongest_signal(model, internal: List[dict]) -> str:
    """L'étage le plus fort de la cascade du tirage que ce modèle PORTE — la mesure WAMA, l'indice
    unifié, un banc tiers, l'a priori déclaré —, 'none' sans rien. Ce n'est pas l'étage qui classera
    un lot (il dépend des autres modèles du lot : `model_selector._quality_ladder`), c'est ce que le
    modèle apporte à un tirage. Ses libellés : `model_selector.STAGE_LABELS`."""
    if internal:
        return 'internal'
    if current_capacities(model):
        return 'unified'
    if getattr(model, 'benchmark_index', None) is not None:
        return 'benchmark'
    if getattr(model, 'quality_index', None) is not None:
        return 'prior'
    return 'none'


def _family_text(family: str) -> str:
    """`transcription/capacity/fr` → « transcription · capacité · fr »."""
    from .benchmark_sync import NATURE_LABELS
    parts = str(family or '').split('/')
    if len(parts) >= 2:
        parts[1] = NATURE_LABELS.get(parts[1], parts[1])
    return ' · '.join(p for p in parts if p)


def _signed(v) -> str:
    return f'{float(v):+.2f}'


# ── Les lignes de la fiche — chacune rend [(texte, liens)], [] quand le modèle n'a rien ─────────
def _ranked_by(m, ctx):
    from .model_selector import STAGE_LABELS
    stage = strongest_signal(m, ctx['internal'])
    return [(STAGE_LABELS.get(stage, stage), [])]


def _internal(m, ctx):
    unit = {'character': 'caractères', 'second': 's de parole'}
    out = []
    for s in ctx['internal']:
        rank = (f" · {s['rank']}/{s['population']} sur les mêmes références"
                if s.get('rank') is not None else '')
        text = (f"{str(s.get('metric') or s.get('scale') or '').upper()} {_rate(s['value'])}"
                + (' (plus bas = mieux)' if s.get('direction') == 'lower' else '')
                + f" — {s['items']} élément{'s' if s['items'] > 1 else ''}, {s['references']} "
                f"référence{'s' if s['references'] > 1 else ''}, {round(s['reference_words'])} "
                f"{unit.get(s.get('unit'), 'mots')}" + rank
                + (f" — usage {s['family'][len('usage:'):]}" if str(s.get('family') or '').startswith('usage:')
                   else f" — famille {s['family']}" if s.get('family') else '')
                + (f" — mesuré sur {', '.join(s['measured_on'])}, le même modèle chez un autre fournisseur"
                   if s.get('measured_on') else ''))
        out.append((text, list(s.get('reports') or [])))
    return out


def _unified(m, ctx):
    return [(f"{_family_text(u['family'])} : {_signed(u['capacity'])} ± {float(u['se']):.2f}"
             + (f" (la famille va de {_signed(u['range'][0])} à {_signed(u['range'][1])}, "
                f"en écarts-types de son ancrage ; indice v{u['version']})" if u.get('range') else '')
             + (f" — estimée de sa note {u.get('from_scale') or ''} retirée du classement, reliée à "
                f"la version courante par les modèles notés des deux"
                if u.get('remembered') else ''),
             []) for u in current_capacities(m)]


def _benchmark(m, ctx):
    if m.benchmark_index is None:
        return []
    meta = m.benchmark_meta or {}
    text = (_value(m.benchmark_index) + (f" — {meta['source']}" if meta.get('source') else '')
            + (' (plus bas = mieux)' if meta.get('direction') == 'lower' else ''))
    if meta.get('stale_since'):
        text += (' — note retirée du classement, plus donnée par sa source depuis le '
                 + str(meta['stale_since']))
    bridged = meta.get('bridged')
    if bridged:
        text += (f" — estimée ≈ {_value(bridged.get('value'))} sur {bridged.get('scale')} "
                 f"(pont de {bridged.get('pairs')} modèles notés des deux côtés)")
    return [(text, [])]


def _percentile(m, ctx):
    meta = m.benchmark_meta or {}
    if meta.get('percentile_rank') is None:
        return []
    return [(f"{meta['percentile_rank']}e centile sur {meta.get('population') or '?'} modèles du "
             f"banc (rang, pas une note)", [])]


def _other_benches(m, ctx):
    benches = (m.benchmark_meta or {}).get('benchmarks') or []
    return [(' · '.join(f"{b.get('category')} {_value(b.get('value'))} ({b.get('scale')})"
                        for b in benches[1:] if isinstance(b, dict)), [])] if len(benches) > 1 else []


def _history(m, ctx):
    """Les notes d'avant : celles des bancs tiers (`benchmark_sync.HISTORY_KEY`), puis les mesures de WAMA
    qu'un rejeu a remplacées (`internal_quality.earlier_measures`, 2026-12-26), les trois dernières."""
    history = (m.benchmark_meta or {}).get('history') or {}
    out = [(' · '.join(f"{scale} : {_value(h.get('value'))} ({h.get('at')})"
                       for scale, h in history.items() if isinstance(h, dict)), [])] if history else []
    told = []
    for one in ctx['earlier_measures'].get(m.model_key) or []:
        groups = one.get('replaced_groups') or {}
        if groups:
            said = [f"{name} {_rate(g['value'])}" + (f" ({str(g['at'])[:10]})" if g.get('at') else '')
                    for name, g in sorted(groups.items()) if g.get('value') is not None]
            said = ', '.join(said[:SHOWN_GROUPS]) + (f" et {len(said) - SHOWN_GROUPS} autres"
                                                     if len(said) > SHOWN_GROUPS else '')
        else:
            said = (f"{_rate(one['value'])} (rangée le {str(one['at'])[:10]})"
                    if one.get('value') is not None else '')
        if said:
            told.append((f"mesure WAMA {str(one['metric']).upper()} remplacée : {said}", []))
    # Un balayage d'étalonnage n'a pas de valeur : il ne prend pas la place d'une mesure.
    return out + told[:SHOWN_EARLIER]


#: Les mesures remplacées que la fiche montre : la note les garde toutes.
SHOWN_EARLIER = 3
#: Et les groupes (paires de langues) nommés dans chacune.
SHOWN_GROUPS = 4


def _matched(m, ctx):
    from .benchmark_sync import MATCHED_BY_LABELS
    meta = m.benchmark_meta or {}
    name = (meta.get('aa_name') or meta.get('arena_name') or meta.get('open_asr_name')
            or meta.get('mteb_name') or meta.get('hf_bench_name') or '')
    if not name:
        return []
    how = MATCHED_BY_LABELS.get(meta.get('matched_by'))
    return [(f'{name} ({how})' if how else name, [])]


def _provenance(m, ctx):
    from .benchmark_sync import PROVENANCE_INDEPENDENT, PROVENANCE_LABELS
    if m.benchmark_index is None:
        return []
    meta = m.benchmark_meta or {}
    who = PROVENANCE_LABELS.get(meta.get('provenance') or PROVENANCE_INDEPENDENT,
                                meta.get('provenance'))
    return [(f"{who} — {meta['hf_bench_source']}" if meta.get('hf_bench_source') else who, [])]


def _scale(m, ctx):
    meta = m.benchmark_meta or {}
    scale = meta.get('scale') or meta.get('category')
    return [(scale, [])] if scale else []


def _prior(m, ctx):
    return [(_value(m.quality_index), [])] if m.quality_index is not None else []


def _reserve(m, ctx):
    quant = (m.benchmark_meta or {}).get('local_quant')
    return [(quant, [])] if quant else []


def _speed(m, ctx):
    learned = ctx['speeds'].get(m.model_key)
    if not learned:
        return []
    unit, seconds, samples = learned
    from .model_selector import is_cloud
    where = 'chez sa source' if is_cloud(m) else 'sur cette machine'
    return [(f"{seconds:.3g} s par {unit} ({samples} relevé{'s' if samples > 1 else ''}, {where})", [])]


def _failures(m, ctx):
    """Le nombre d'échecs du modèle (décision 2 de Fabien, 2026-12-25 : « on saurait statistiquement
    si le modèle échoue souvent ou non et on pourrait en donner l'info à l'utilisateur ») — dans les
    cards (`run_outcome.failure_counts`), et dans les évaluations, rattrapés ou non par une relance
    (`internal_quality.evaluation_failures`).
    Seuls ceux du MODÈLE (Fabien, 2026-12-26 : une panne du fournisseur, « surement pas un échec de
    traduction ») : un échec passager n'en est pas un, et une exécution qu'une panne a empêchée ne
    compte pas — ils vont à la disponibilité (`_availability`). Ni un échec qui tient à WAMA (un défaut
    de sa route, une durée maximale, un service abandonné : `run_outcome.NOT_MODEL_FAILURES`), dit à
    part pour qu'il ne se perde pas (relecture à neuf du même jour)."""
    out = []
    cards = ctx['card_failures'].get(m.model_key)
    if cards:
        elsewhere = cards.get('elsewhere', 0)
        failed = cards['failed'] - cards['transient'] - elsewhere
        runs = cards['runs'] - cards['transient'] - elsewhere
        if runs > 0:
            out.append((f"{failed} échec{'s' if failed > 1 else ''} sur {runs} "
                        f"exécution{'s' if runs > 1 else ''} de cards ({100.0 * failed / runs:.1f} %)"
                        + (f", hors {elsewhere} échec{'s' if elsewhere > 1 else ''} qui ne "
                           f"tien{'nent' if elsewhere > 1 else 't'} pas au modèle (défaut de WAMA, durée "
                           f"maximale, service indisponible)" if elsewhere else ''), []))
    bench = ctx['evaluation_failures'].get(m.model_key)
    if bench:
        answered = bench['items'] - bench['provider_lasting']
        if answered > 0:
            out.append((f"évaluations : {bench['model']} élément{'s' if bench['model'] > 1 else ''} en échec "
                        f"sur {answered} ({100.0 * bench['model'] / answered:.1f} %)", []))
    return out


def _availability(m, ctx):
    """La DISPONIBILITÉ du modèle chez sa source (Fabien, 2026-12-26 : un échec du fournisseur « doit
    être classé à part, plutôt dans une note de disponibilité pour les distants ») — les échecs
    PASSAGERS (saturation, limite de débit, délai, 5xx) des cards (`run_outcome.failure_counts`) et des
    évaluations (`internal_quality.evaluation_failures`, appels refusés sur appels faits). Un modèle local
    dit les siens « sur cette machine », comme sa vitesse (`_speed`). Les faits restent PAR MODÈLE : une
    source annonce ses limites modèle par modèle (Albert, `source_quota`) ; la vue d'une source en est la
    somme, faite à la lecture (`source_availability`)."""
    from .model_selector import is_cloud
    return [(text, []) for text in _availability_texts(
        'chez sa source' if is_cloud(m) else 'sur cette machine',
        ctx['card_failures'].get(m.model_key), ctx['evaluation_failures'].get(m.model_key))]


def _availability_texts(where: str, cards: dict, bench: dict) -> List[str]:
    """Les phrases de disponibilité de deux comptes — ceux d'un modèle, ou leur somme pour une source."""
    out = []
    if cards and cards['transient']:
        out.append(f"{where} : {cards['transient']} exécution{'s' if cards['transient'] > 1 else ''} de cards "
                   f"sur {cards['runs']} tombée{'s' if cards['transient'] > 1 else ''} sur une panne passagère "
                   f"({100.0 * cards['transient'] / cards['runs']:.1f} %)")
    if bench and bench['provider'] and bench['calls']:
        out.append(f"{where} : {bench['provider']} appel{'s' if bench['provider'] > 1 else ''} d'évaluation sur "
                   f"{bench['calls']} refusé{'s' if bench['provider'] > 1 else ''} ou sans réponse "
                   f"({100.0 * bench['provider'] / bench['calls']:.1f} %)"
                   + (f", {bench['provider_lasting']} élément{'s' if bench['provider_lasting'] > 1 else ''} "
                      f"laissé{'s' if bench['provider_lasting'] > 1 else ''} sans résultat"
                      if bench['provider_lasting'] else ''))
    return out


def source_availability() -> Dict[str, dict]:
    """`{source: {'texts': [phrase, …], 'models': [{'model_key', 'texts'}, …]}}` — la disponibilité de
    chaque fournisseur, CALCULÉE à la lecture de celle de ses modèles (décision de Fabien, 2026-12-26 :
    « ok pour les chiffres par modèle et calcul de la vue par fournisseur à l'affichage ») : rien n'est
    rangé par source, une somme gardée perdrait les limites qu'une source pose modèle par modèle.
    `models` : ceux qu'une panne a touchés, le plus touché d'abord. Une source sans panne relevée est
    absente ; un modèle local n'a pas de fournisseur."""
    from wama.common.services.run_outcome import failure_counts
    from wama.model_manager.models import EXECUTION_CLOUD, AIModel

    from .internal_quality import evaluation_failures
    cards, benches = failure_counts(), evaluation_failures()
    source_of = dict(AIModel.objects.filter(
        execution=EXECUTION_CLOUD, model_key__in=set(cards) | set(benches)).values_list('model_key', 'source'))
    # Les cards se comptent PAR SOURCE, pas en somme des modèles : une exécution peut en employer deux.
    by_source = failure_counts(group_of=source_of)
    sums: Dict[str, dict] = {}
    touched: Dict[str, list] = {}
    for key, source in source_of.items():
        total = sums.setdefault(source, {})
        for name, n in (benches.get(key) or {}).items():
            total[name] = total.get(name, 0) + n
        texts = _availability_texts(key, cards.get(key), benches.get(key))
        if texts:
            lost = ((cards.get(key) or {}).get('transient') or 0) + ((benches.get(key) or {}).get('provider') or 0)
            touched.setdefault(source, []).append((-lost, key, texts))
    return {source: {'texts': _availability_texts('tous modèles confondus', by_source.get(source), sums[source]),
                     'models': [{'model_key': key, 'texts': texts} for _lost, key, texts in sorted(rows)]}
            for source, rows in touched.items()}


def _removal(m, ctx):
    from .unused_models import UNUSED_KEY
    proposed = (m.extra_info or {}).get(UNUSED_KEY)
    if not isinstance(proposed, dict) or not proposed.get('reason'):
        return []
    return [(f"proposé à la désinstallation depuis le {str(proposed.get('at') or '')[:10]} — "
             f"{proposed['reason']}", [])]


def _tuned(m, ctx):
    """Les réglages que WAMA a mesurés pour ce moteur — et les essais qui l'ont décidé."""
    from .engine_tuning import _call, rate_of, settled, tunings
    rows = []
    for tuning in tunings().values():
        record = settled(m, tuning)
        if record:
            tried = [t for t in record['trials'] if t['items'] and not t.get('error')]
            kept = next(t for t in tried if (t['value'], t['option']) == (record['value'], record['option']))
            rows.append((f"{_call(tuning.told, record['value'], record['option'])} — "
                         f"{100 * rate_of(kept):.1f} % d'erreur sur {len(kept['items'])} extraits, "
                         f"{len(tried)} réglages essayés le {str(record['at'])[:10]}".replace('.', ',', 1), []))
    return rows


#: LA DÉCLARATION de la fiche : `(clé, libellé, lecture)`, dans l'ordre de la cascade du tirage
#: (`model_selector._quality_ladder` : mesure WAMA, indice unifié, banc tiers, rang centile, a
#: priori), puis le coût appris et la proposition de retrait. Une ligne de plus se déclare ICI ; les
#: trois surfaces la montrent sans une ligne de leur côté.
QUALITY_FACTS: tuple = (
    (SIGNAL_KEY, 'Classé par', _ranked_by),
    ('internal', 'Mesure WAMA', _internal),
    ('unified', 'Indice unifié', _unified),
    ('benchmark', 'Banc tiers', _benchmark),
    ('percentile', 'Rang dans son banc', _percentile),
    ('other_benches', 'Autres bancs', _other_benches),
    ('history', 'Historique des notes', _history),
    ('matched', 'Apparié à', _matched),
    ('provenance', 'Provenance', _provenance),
    ('scale', 'Échelle', _scale),
    ('prior', 'Indice a priori', _prior),
    ('reserve', 'Réserve', _reserve),
    ('tuning', 'Réglage mesuré', _tuned),
    ('speed', 'Vitesse apprise', _speed),
    ('failures', 'Échecs', _failures),
    ('availability', 'Disponibilité', _availability),
    ('removal', 'Retrait', _removal),
)


def quality_facts_for(models, internal: Dict[str, List[dict]] = None) -> Dict[str, List[dict]]:
    """`{model_key: [fait, …]}` de chaque modèle — deux lectures pour tout le lot (mesures WAMA,
    vitesses apprises), le reste sur la ligne. `internal` : les mesures déjà lues par l'appelant
    (`internal_readings`), pour ne pas les relire."""
    from .eta_estimator import learned_speeds
    models = list(models)
    keys = [m.model_key for m in models]
    internal = internal_readings(keys) if internal is None else internal
    speeds = learned_speeds(keys)
    # Les échecs du lot (2026-12-25), deux lectures pour tout le lot — une lecture illisible n'ôte
    # que sa ligne.
    try:
        from wama.common.services.run_outcome import failure_counts
        card_failures = failure_counts(keys)
    except Exception:
        card_failures = {}
    try:
        from .internal_quality import evaluation_failures
        bench_failures = evaluation_failures(keys)
    except Exception:
        bench_failures = {}
    try:
        from .internal_quality import earlier_measures
        earlier = earlier_measures(keys)
    except Exception:
        earlier = {}
    out = {}
    for m in models:
        ctx = {'internal': internal.get(m.model_key) or [], 'speeds': speeds,
               'card_failures': card_failures, 'evaluation_failures': bench_failures,
               'earlier_measures': earlier}
        facts = []
        for key, label, read in QUALITY_FACTS:
            try:
                rows = read(m, ctx)
            except Exception:
                rows = []
            facts += [{'key': key, 'label': label, 'text': str(text), 'links': links}
                      for text, links in rows if text not in (None, '')]
        out[m.model_key] = facts
    return out


def quality_facts(model) -> List[dict]:
    """La fiche d'UN modèle (`quality_facts_for`)."""
    return quality_facts_for([model]).get(model.model_key, [])


def fact_rows(facts: List[dict]) -> List[list]:
    """La fiche en lignes `[libellé, texte]` — la section `kv` d'une scène (`common.scenes`), qui ne
    rend pas de liens : le nom de chaque rapport y suit le texte."""
    return [[f['label'], f['text'] + ''.join(f" — {link['label']}" for link in f.get('links') or [])]
            for f in facts]


def facts_by_key(facts: List[dict]) -> Dict[str, List[str]]:
    """`{clé: [texte, …]}` — utile à un test ou à un lecteur qui cherche UNE ligne."""
    out: dict = {}
    for f in facts:
        out.setdefault(f['key'], []).append(f['text'])
    return out
