"""Le process « MEILLEURE VERSION » d'une card — l'étape COMMUNE de fusion de ses variations.

D'où ça vient : le plan d'essais (`WAMA_QUALITE §10.12.1` points 6-7, marche 7 de l'ordonnanceur de
lot, `ROUTE §10.6` 4.5) et deux décisions de Fabien :
  • 2026-12-09 — « combinaison et fusion ne font qu'UN : une étape commune de fusion à partir des
    résultats de plusieurs modèles, que chaque app décline par option (vote horodaté pour un texte,
    union de détections pour l'Anonymizer) » — l'union est inscrite le 2026-12-21, et l'Anonymizer
    porté au plan d'essais le même jour (« Ok pour les étapes (a) et (b) ») ;
  • 2026-12-21 — « un mécanisme unifié qui tire les fonctions adaptées selon l'usage déclaré », pas
    des fonctions dispersées ; une seule étape qui appelle la sous-fonction adaptée.

LA RÈGLE (la cartographie des familles, `WAMA_QUALITE` « Les familles de cards ») : une famille déclare
sa RELATION, la relation dit comment ses filles se RECOMPOSENT — variation → une meilleure version
(ICI), parallèle → un mixage, série → un montage, calque → appliqué à ce qui est dessous. Pour une
variation, c'est le TYPE DE DONNÉE du résultat (`catalog/data_types.DataType`) qui tire la
sous-fonction, dans un REGISTRE où le monde qui sait fusionner l'inscrit (`register_fusion`, depuis
son `apps.py` — le substrat ne cite aucun monde) ; une option de l'app choisit quand plusieurs
conviennent. ⏳ La recomposition des PARTIES (`ProcessSpec.composes_derived`, le remix du Composer)
garde sa glu d'app : la ramener sous cette étape est une marche à part, sans rien casser.

Le patron est celui des process COMMUNS (`output_process`, `ocr_process`, `pipeline_decl.
COMMON_PROCESSES`) : une brique, une GLU au contrat du squelette, que l'app déclare comme un process
de son pipeline (`ProcessSpec(FUSION_KEY, fuses_variations=True, …)`) :

    PROCESSES = {…, FUSION_KEY: fusion_step(keep_best_version), …}

CE QUE LA BRIQUE TIENT, pour toute app :
  • les MEMBRES — les variations actives réussies, la moins isolée d'abord, la trop isolée écartée
    (`batch_plan.fusion_members`) ; leur résultat lu par ce que l'app déclare déjà (`_reader`) — sa
    déclaration d'évaluation pour un texte horodaté (`EvaluationSpec.result_segments`), le port de
    sortie de l'amont de la fusion pour un document typé (des détections) : aucune seconde
    déclaration de lecture ;
  • la SOUS-FONCTION du type de donnée, et la forme commune de son analyse — pour un texte, passages,
    statuts, accord mot à mot, alternatives (`wama_data/functions/fusion/versions`) ; pour des
    détections, l'UNION (`detection_ensemble.union_of_versions`, inscrite par le substrat, la même
    que l'ensemble de détecteurs d'une card) ;
  • les ALTERNATIVES devenues propositions (`text_proposals`, source `variation`), l'analyse
    entière rangée en fichier (`output_ref` de sa ligne), le libellé, l'empreinte.
CE QUE L'APP DIT : comment GARDER la meilleure version sur sa card (`keep(item, fused, members,
ctx)`) — ses champs et ses lignes, ce qu'elle seule connaît — et, quand plusieurs sous-fonctions
conviennent à son type, laquelle (`method`).
"""
from __future__ import annotations

import hashlib
import json

from wama.common.catalog.data_types import DataType

#: Clé du process dans le pipeline d'une app, et libellé de sa ligne sur la card.
FUSION_KEY = 'best_version'
FUSION_LABEL = 'Meilleure version'

#: `{type de donnée: {méthode: fonction}}` — la première inscrite pour un type est son défaut.
_METHODS: dict = {}


def register_fusion(kind: str, method: str, fn) -> None:
    """Le monde qui sait fusionner des résultats de type `kind` inscrit sa sous-fonction (idempotent :
    réinscrire une méthode la remplace). `fn(versions: {nom: résultat}, order: [noms]) -> analyse`."""
    _METHODS.setdefault(kind, {})[method] = fn


def fusion_methods(kind: str) -> dict:
    """`{méthode: fonction}` inscrites pour `kind`, dans l'ordre d'inscription."""
    return dict(_METHODS.get(kind) or {})


def fusion_method(kind: str, method: str = ''):
    """La sous-fonction de `kind` : `method` si elle est nommée, sinon la première inscrite. Lève, en le
    disant, quand rien n'est inscrit — une étape de fusion sans fonction n'invente rien."""
    found = _METHODS.get(kind) or {}
    if method:
        if method not in found:
            raise LookupError(f"fusion : aucune méthode « {method} » pour le type « {kind} » "
                              f"(inscrites : {', '.join(found) or 'aucune'})")
        return found[method]
    if not found:
        raise LookupError(f"fusion : aucune méthode inscrite pour le type « {kind} »")
    return next(iter(found.values()))


#: Les clés de l'analyse qui sont le RÉSULTAT fusionné lui-même — gardé sur la card par l'app
#: (`keep`), jamais recopié dans le fichier d'analyse : le texte horodaté d'un vote, le document d'une
#: union de détections.
_RESULT_KEYS = ('segments', 'text', 'document')


def _reader(surface: str, kind: str):
    """Comment lire le résultat d'une card de `surface` en `kind` — ce que l'app DÉCLARE déjà, jamais une
    seconde déclaration de lecture :
      • un texte horodaté : sa déclaration d'évaluation, qui le lit pour mesurer et comparer ses cards
        (`EvaluationSpec.result_segments`) ;
      • un document typé (des détections) : la sortie de ce type que l'étape de fusion LIT de son amont
        dans le pipeline déclaré (`AppPipeline.upstream_output`, le port de sortie du `FunctionSpec`),
        par le lecteur commun du type (`process_runs.typed_output`)."""
    from wama.common.services.result_evaluation import evaluation_spec
    spec = evaluation_spec(surface)
    if kind == DataType.SEGMENTS and spec is not None and spec.result_segments is not None:
        return spec.result_segments
    from wama.common.services.process_pipeline import app_pipeline
    from wama.common.services.process_runs import TYPED_OUTPUTS, typed_output
    pipeline = app_pipeline(surface)
    if (kind in TYPED_OUTPUTS and pipeline is not None
            and FUSION_KEY in {declared.key for declared in pipeline.specs}
            and any(pipeline.output_type(pipeline.spec(up)) == kind
                    for up in pipeline.spec(FUSION_KEY).depends_on)):
        return lambda card: typed_output(kind, pipeline.upstream_output(card, FUSION_KEY, kind))
    raise LookupError(f"fusion : « {surface} » ne déclare pas comment lire un résultat de type "
                      f"« {kind} » (`EvaluationSpec`, ou un amont de « {FUSION_KEY} » qui le rend)")


def fusion_analysis(item) -> dict:
    """L'ANALYSE de la dernière fusion réussie de la card — le fichier JSON de la ligne de son process
    (`output_ref`) ; {} sans fusion, ou si le fichier manque. Lue par la piste d'accord et par qui doit
    dire où les versions s'accordent. Une fusion PÉRIMÉE compte (2026-12-28) : un réglage touché depuis
    n'efface pas le texte qu'elle a rendu, la card le montre encore et la personne le corrige encore. Une
    fusion REMPLACÉE ne compte plus : la card relancée avec un seul modèle porte le texte de ce modèle
    (`AppPipeline.fusion_stands`)."""
    import os
    from django.conf import settings
    from wama.common.services.process_pipeline import pipeline_of
    from wama.common.services.process_runs import RENDERED_STATES, lines, still_rendered
    if getattr(item, 'pk', None) is None:
        return {}                   # une card qui n'est pas rangée n'a pas de ligne : aucune requête
    rows = list(lines(item))
    row = next((r for r in rows if r.node_id == FUSION_KEY and still_rendered(r) and r.output_ref), None)
    if row is None or not pipeline_of(item).fusion_stands(rows, RENDERED_STATES):
        return {}
    try:
        with open(os.path.join(settings.MEDIA_ROOT, row.output_ref), encoding='utf-8') as handle:
            found = json.load(handle)
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def agreement_passages(item, segments=None, *, version: bool = False) -> list:
    """L'accord des versions, chacun de ses passages avec ses mots — la source de la piste « Accord des
    versions ». Relu sur le découpage que la personne voit et corrige (2026-12-28, `versions.projected`) :
    `segments`, ou à défaut la piste PRINCIPALE que l'app déclare ; sans texte à montrer, les passages du vote.
    `version` : `segments` est une autre version, mise en face du texte qu'on corrige (`versions.projected`)."""
    passages = [p for p in fusion_analysis(item).get('passages') or () if isinstance(p, dict)]
    if not passages:
        return []
    segments = _shown_segments(item) if segments is None else segments
    if not any(segment.get('text') for segment in segments):
        return passages
    from wama_data.functions.fusion.versions import projected
    return projected(passages, segments, getattr(item, 'language', '') or None, version=version)


def _shown_segments(item) -> list:
    """Les segments de texte que l'app montre de cette card : sa piste principale déclarée, si elle en a."""
    from wama.common.catalog.marks import read_track, tracks_of
    main = next((track for track in tracks_of(item) if track.main and 'text' in track.carried()), None)
    return [{'start_time': mark.get('start'), 'end_time': mark.get('end'), 'text': mark.get('text')}
            for mark in (read_track(item, main.key) if main else ())]


def _levels() -> tuple:
    """Les niveaux d'accord, du plus bénin au plus grave : les noms de `divergence.SEUILS` (ceux que la
    fusion d'un texte écrit dans chaque passage et chaque mot)."""
    from wama.common.services.divergence import SEUILS
    return tuple(name for _bound, name in SEUILS)


def agreement_tracks(key: str = 'agreement') -> tuple:
    """Les deux PISTES « Accord des versions » d'une card qui fusionne ses variations (décision de
    Fabien du 2026-12-21 : une piste DÉDIÉE, pas une couleur sur une piste existante — une piste n'a
    qu'un `color_by`, et ses phrases ont déjà leur sévérité) : les passages, et leurs mots en piste
    fille ; colorées par leur niveau d'accord sur l'échelle de sévérité, du vert au rouge — ce qui
    n'est pas transcrit n'a pas de niveau, hors de l'échelle ; le vert a deux nuances (`shade_by`) :
    franc quand les versions sont identiques, clair pour de petits écarts. L'app les ajoute à ses pistes
    (`marks.register_tracks`) ; la source est l'analyse rangée par l'étape (`agreement_passages`)."""
    from wama.common.catalog.marks import SEVERITY, Track
    levels = _levels()
    return (
        Track(key, 'Accord des versions', source=f'{__name__}:agreement_passages',
              fields=(('start', 'start_time'), ('end', 'end_time')),
              attributes=('text', 'status', 'level', 'exact', 'composed', 'divergence'), origin='fusion',
              color_by='level', scale=SEVERITY, steps=levels, shade_by='exact'),
        Track(f'{key}_words', 'Accord mot à mot', within='words', parent=key,
              attributes=(('text', 'word'), 'support', 'level', 'exact'), origin='fusion',
              color_by='level', scale=SEVERITY, steps=levels, shade_by='exact'),
    )


def proposals_of(passages: list, names: dict) -> list:
    """Les ALTERNATIVES d'une analyse de texte devenues propositions : là où la meilleure version
    garde un texte, ce que d'autres versions y ont entendu, sur les seuls MOTS qui diffèrent
    (`text_proposals.changes`, la même comparaison que deux lectures du Reader — un passage peut faire
    cent mots) ; là où elle ne garde rien, ce qui a été entendu s'accroche au passage précédent.
    Une erreur à revoir : des mots qu'aucune majorité ne soutient, ou un passage que la majorité a
    entendu sans s'accorder ; le reste est un signal."""
    from wama.common.services.text_proposals import changes, proposal
    from wama_data.functions.fusion.versions import CONFLICT, DIVERGENCE

    def voices(roles):
        return ', '.join(names.get(role, role) for role in roles)

    def local(passage) -> list:
        """Une proposition par endroit et par remplacement, les versions qui le disent réunies."""
        text, offered = passage['text'], {}
        # Où est chaque mot sans majorité : les mots de l'accord suivent ceux du texte.
        red, at = [], 0
        for word in passage.get('words') or ():
            own = str(word.get('word') or '').strip()
            place = text.lower().find(own.lower(), at)
            if place < 0:
                continue
            at = place + len(own)
            if word.get('level') == DIVERGENCE:
                red.append((place, at))
        for other in passage['alternatives']:
            for change in (changes(text, other['text']) if other['text'] else
                           [{'at': 0, 'passage': text, 'replacement': ''}]):
                key = (change['at'], change['passage'], change['replacement'])
                offered.setdefault(key, []).extend(other['roles'])
        made = []
        for (start, cited, replacement), roles in sorted(offered.items(), key=lambda pair: pair[0][:2]):
            end = start + len(cited)
            doubtful = any(low < end and start < high for low, high in red)
            made.append(proposal(
                passage['start_time'], cited, replacement,
                f"{voices(roles)} : « {replacement} »" if replacement else f"{voices(roles)} : rien entendu ici",
                'error' if doubtful else 'warn'))
        return made

    found, previous = [], None
    for passage in passages:
        severity = 'error' if passage['status'] == CONFLICT else 'warn'
        if passage['text']:
            found += local(passage)
        for other in () if passage['text'] else passage['alternatives']:
            if other['text'] and previous:
                found.append(proposal(
                    previous['start_time'], previous['text'], f"{previous['text']} {other['text']}",
                    f"{voices(other['roles'])} a entendu ensuite : « {other['text']} »", severity))
        if passage['text']:
            previous = passage
    return found


def fused_label(fused: dict, members: int, set_aside: int) -> str:
    """Le libellé de la ligne : les versions fusionnées et, pour un texte, ses passages par niveau
    d'accord — pour un autre type, ce que sa sous-fonction en dit (`summary`)."""
    if fused.get('passages') is None:
        parts = [f"{members} versions"] + ([fused['summary']] if fused.get('summary') else [])
        if set_aside:
            parts.append(f"{set_aside} écartée(s)")
        return ', '.join(parts)
    levels = fused.get('levels') or {}
    counts = fused.get('counts') or {}
    from wama_data.functions.fusion.versions import AGREEMENT, ATTENTION, DIVERGENCE, UNTRANSCRIBED
    parts = [f"{members} versions", f"{levels.get(AGREEMENT, 0)} passage(s) identique(s)",
             f"{levels.get(ATTENTION, 0)} à vérifier", f"{levels.get(DIVERGENCE, 0)} divergent(s)"]
    if counts.get(UNTRANSCRIBED):
        parts.append(f"{counts[UNTRANSCRIBED]} non transcrit(s)")
    if set_aside:
        parts.append(f"{set_aside} écartée(s)")
    return ', '.join(parts)


def fusion_step(keep, *, kind: str = DataType.SEGMENTS, method: str = ''):
    """La GLU du process de fusion, au contrat du squelette (`glu(item, ctx) -> dict`).

    `keep(item, fused, members, ctx)` : la meilleure version gardée sur la card (ce que l'app seule
    sait ranger) — `fused` l'analyse de la sous-fonction, `members` ceux de `batch_plan.fusion_members` ;
    rend la part du retour du squelette qu'elle seule connaît (`fields`, `output_fingerprint`…), ou
    None. `kind` : le type de donnée du
    résultat, qui tire la sous-fonction ; `method` : l'option de l'app, quand plusieurs conviennent."""

    def step(item, ctx):
        from wama.common.services import batch_plan, text_proposals
        from wama.common.services.result_evaluation import evaluable_surface_of
        from wama.common.utils.derived_cards import role_label
        surface = evaluable_surface_of(type(item)) or ctx.app_id
        read = _reader(surface, kind)
        fuse = fusion_method(kind, method)
        members = batch_plan.fusion_members(item, surface)
        results = {str(card.pk): read(card) for card in members['kept']}
        voting = [card for card in members['kept'] if results[str(card.pk)]]
        if not voting:
            raise RuntimeError("Aucune variation n'a rendu de résultat : rien à fusionner.")
        names = {str(card.pk): role_label(card.derived_role) for card in voting}
        ctx.progress(20, f"Fusion de {len(voting)} version(s)…")
        fused = fuse({pk: results[pk] for pk in names}, list(names))
        kept = dict(keep(item, fused, members, ctx) or {})
        if fused.get('passages') is not None:
            text_proposals.replace(item, 'variation', proposals_of(fused['passages'], names))
        from wama.common.services.batch_identity import entry_file
        rel, path = ctx.output_place('.json', nature=FUSION_KEY, source_name=entry_file(item))
        set_aside = {str(c.pk): role_label(c.derived_role) for c in members['set_aside']}
        with open(path, 'w', encoding='utf-8') as handle:
            json.dump({'kind': kind, 'method': method or next(iter(fusion_methods(kind))),
                       'members': names, 'set_aside': set_aside,
                       'missing': {str(c.pk): role_label(c.derived_role) for c in members['missing']},
                       'isolation': {str(pk): value for pk, value in members['isolation'].items()},
                       **{key: value for key, value in fused.items() if key not in _RESULT_KEYS}},
                      handle, ensure_ascii=False, indent=1)
        label = fused_label(fused, len(voting), len(set_aside))
        ctx.console(f"Meilleure version — {label} ✓")
        ctx.progress(100, 'Terminé')
        # L'empreinte de ce que la card porte désormais — celle que l'app rend (elle sait relire sa
        # card), sinon celle du résultat fusionné : c'est elle qui périme l'aval quand la meilleure
        # version change.
        result = next((fused[key] for key in _RESULT_KEYS if key in fused and key != 'text'), fused)
        return {'label': label, 'output_ref': rel, **kept, 'output_fingerprint': kept.get(
            'output_fingerprint') or hashlib.sha256(json.dumps(
                result, sort_keys=True, default=str).encode('utf-8')).hexdigest()[:16]}

    return step
