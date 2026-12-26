"""
Capture des signaux d'exécution — la brique `RunOutcome` de la ROADMAP §16.7.

CE QU'ELLE FAIT : record, en une ligne d'appel, un FAIT observé sur un résultat produit.
CE QU'ELLE NE FAIT PAS : juger. Aucune note n'entre ici (cf. le docstring de `RunOutcome`).

RÈGLE D'INTÉGRATION — best-effort ABSOLU. Un signal manqué est un signal manqué ; une exception
levée ici casserait un téléchargement, une suppression ou une tâche qui, eux, ont réussi.
Toute fonction d'écriture avale donc ses erreurs et se contente de les journaliser. C'est la
même précaution que `record_run`/`notify_job` dans le squelette de tâche.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: Gestes déjà faits par l'utilisateur, dont on se contente (§16.7 : jamais de geste ajouté).
SIGNALS = ('produit', 'echec', 'telecharge', 'corrige', 'relance', 'supprime',
           # Réglages enregistrés par un COLLABORATEUR (2026-10-03, E4) : une trace d'attribution,
           # pas un signal de qualité — `memory.project` ne lui donne aucun poids.
           'regle',
           # Sorties copiées auprès du fichier d'entrée (2026-12-02, `output_placement`) : un fait de
           # rangement, sans poids non plus.
           'depose')


def record(app: str, item, signal: str, *, model_keys=None, detail=None, user=None):
    """
    Consigne un signal sur `item`. Retourne la ligne créée, ou None si rien n'a pu être écrit.

    `item` est l'objet Django concerné (Media, Transcription, ImageGeneration…) : on en tire le
    type et la clé primaire, plus le propriétaire à défaut de `user` explicite.

    `app` peut être la clé d'un domaine (`enhancer.audio`) : la ligne range l'APP, le domaine se
    lit sur l'élément (`object_type`) — `ROUTE §10.6 4.5`, D1 du 2026-12-14.
    """
    if signal not in SIGNALS:
        logger.warning("[run_outcome] signal inconnu %r — ignoré (connus : %s)",
                       signal, ', '.join(SIGNALS))
        return None
    try:
        from wama.common.models import RunOutcome
        from wama.common.utils.app_modes import surface_app

        return RunOutcome.objects.create(
            app=surface_app(app or ''),
            object_type=type(item).__name__,
            object_id=getattr(item, 'pk', None) or 0,
            user=user if user is not None else getattr(item, 'user', None),
            signal=signal,
            model_keys=[str(k) for k in (model_keys or []) if k],
            detail=detail or {},
        )
    except Exception as exc:
        # Best-effort : on ne casse jamais l'action de l'utilisateur pour un journal.
        logger.debug("[run_outcome] signal %s non enregistré (%s: %s)",
                     signal, type(exc).__name__, exc)
        return None


def correction_magnitude(before, after) -> dict:
    """
    Mesure une correction humaine sans l'interpréter : combien de segments, quelle distance.

    Sert le gisement le plus riche de WAMA — les corrections manuelles du Transcriber sont des
    paires (sortie IA → vérité humaine), c'est-à-dire la SEULE vérité terrain du dépôt. C'est
    aussi ce qui permettra de CALIBRER un juge automatique : un juge qui ne retrouve pas le
    verdict humain là où la vérité existe n'a pas à juger là où elle n'existe pas.

    Rend `{}` si la comparaison n'a pas de sens — on préfère ne rien dire qu'estimer à faux.
    """
    def _texts(segments):
        if not isinstance(segments, (list, tuple)):
            return []
        out = []
        for s in segments:
            if isinstance(s, dict):
                out.append(str(s.get('text') or '').strip())
            elif isinstance(s, str):
                out.append(s.strip())
        return out

    before_texts, after_texts = _texts(before), _texts(after)
    if not before_texts or not after_texts:
        return {}

    modified = sum(1 for a, b in zip(before_texts, after_texts) if a != b)
    modified += abs(len(before_texts) - len(after_texts))     # segments ajoutés ou retirés

    before_chars = sum(len(t) for t in before_texts)
    after_chars = sum(len(t) for t in after_texts)

    import difflib
    similarity = difflib.SequenceMatcher(None, ' '.join(before_texts), ' '.join(after_texts)).ratio()

    return {
        'segments_avant': len(before_texts),
        'segments_apres': len(after_texts),
        'segments_modifies': modified,
        # Rapportée au plus GRAND des deux découpages, et bornée à 1. La première version
        # divisait par le nombre de segments AVANT : sur le Transcript #48 (5 segments ASR
        # cassés, réécrits en 2 395 à la main) elle rendait `479.0`, ce qui n'est pas une part.
        'part_modifiee': round(min(1.0, modified / max(len(before_texts), len(after_texts), 1)), 3),
        'caracteres_avant': before_chars,
        'caracteres_apres': after_chars,
        # 1.0 = texte identique. C'est une DISTANCE, pas une note de qualité : une transcription
        # très corrigée peut l'avoir été pour du style, pas pour des erreurs.
        'similarite': round(similarity, 4),
    }


def is_real_correction(measure: dict) -> bool:
    """
    La correction a-t-elle CHANGÉ quelque chose ? Garde-fou du signal `corrige`.

    ⚠ Pourquoi c'est indispensable : `corrected_segments_json` est écrit par l'auto-save de
    l'éditeur **même quand l'utilisateur n'a rien modifié**. Sur les 6 transcripts corrigés du
    dépôt, **trois** (#46, #134, #142) portent un texte strictement identique à la sortie ASR
    (mesuré le 2026-08-13). Enregistrer `corrige` pour ceux-là polluerait le gisement le plus
    précieux de WAMA avec des non-événements, et ferait croire à une correction humaine là où
    l'utilisateur n'a fait qu'ouvrir l'éditeur.
    """
    if not measure:
        return False
    return bool(measure.get('segments_modifies')) or (measure.get('similarite') or 1.0) < 1.0


# ── Lecture (agrégation) ──────────────────────────────────────────────────────────────────
# Volontairement SÉPARÉE de l'écriture, et volontairement pauvre pour l'instant : on capte
# d'abord, on interprète ensuite. « métrique d'abord, boucle ensuite, autonomie en dernier »
# (§16.7-4) — un agent qui réécrit ses réglages sans métrique mesurée dérive au lieu de
# s'améliorer.

def count_signals(app: str = '', since=None) -> dict:
    """Répartition brute des signaux, éventuellement filtrée. Sans interprétation."""
    from django.db.models import Count

    from wama.common.models import RunOutcome

    qs = RunOutcome.objects.all()
    if app:
        qs = qs.filter(app=app)
    if since is not None:
        qs = qs.filter(occurred_at__gte=since)
    return {r['signal']: r['n']
            for r in qs.values('signal').annotate(n=Count('id')).order_by('-n')}


def by_model(signal: str = '', app: str = '', single_model: bool = True) -> dict:
    """
    `{model_key: {signal: n}}` — de quoi ORDONNER des modèles quand le volume le permettra.

    `single_model=True` (défaut) n'agrège que les exécutions à UN SEUL modèle : sur une
    exécution multi-modèles, un signal ne dit pas lequel a démérité, et répartir le crédit à
    parts égales inventerait une information. On préfère un échantillon plus petit et honnête.
    """
    from collections import defaultdict

    from wama.common.models import RunOutcome

    qs = RunOutcome.objects.exclude(model_keys=[])
    if app:
        qs = qs.filter(app=app)
    if signal:
        qs = qs.filter(signal=signal)

    result = defaultdict(lambda: defaultdict(int))
    for keys, sig in qs.values_list('model_keys', 'signal'):
        if single_model and len(keys or []) != 1:
            continue
        for key in (keys or []):
            result[key][sig] += 1
    return {k: dict(v) for k, v in result.items()}


#: Les échecs d'une card qui ne tiennent PAS au modèle sans être passagers (relecture à neuf du
#: 2026-12-26 ; Fabien, même jour : « de quel taux d'échec du modèle parles-tu ? ») — la classe
#: `route` (`process_supervision.failure_class` : un défaut de la route de WAMA), et les deux échecs que
#: le squelette nomme lui-même (`task_skeleton`, `_failure(ctx, '<genre>', …)`) : la durée maximale
#: d'une étape jugée bloquée (« rien de classé comme une erreur du modèle ») et l'abandon d'une attente
#: de service ou d'installation.
NOT_MODEL_CLASSES = ('route',)
NOT_MODEL_FAILURES = ('duree_max', 'service_indisponible')


def failure_counts(model_keys=None, group_of: dict = None) -> dict:
    """`{model_key: {'runs', 'failed', 'transient', 'elsewhere'}}` — les exécutions de cards où le modèle
    a servi (`produit` ou `echec`), celles qui ont échoué, et parmi elles les échecs PASSAGERS (classe
    écrite par le squelette, `task_skeleton._failure`) et ceux qui ne tiennent pas au modèle sans être
    passagers (`elsewhere` : `NOT_MODEL_CLASSES`, `NOT_MODEL_FAILURES`). Décision 2 de Fabien (2026-12-25) : savoir
    statistiquement si un modèle échoue souvent, et le dire à l'utilisateur. Réussites et échecs
    nomment leurs modèles par UNE règle (`task_skeleton._executed_models`) : une réussite, les modèles
    de tous ses process joués — chacun y compte une exécution ; un échec, ceux du seul process qui a
    échoué — c'est à eux qu'il revient. Une exécution à plusieurs modèles compte donc pour chacun
    (`by_model` les écarte, lui : il ORDONNE par signal, où un résultat ne dit pas quel modèle l'a
    fait). Les modèles qu'un échec garde en `servis` (process rendus avant celui qui a échoué) y
    comptent une exécution, sans l'échec. Les échecs écrits avant le 2026-12-25 ne nomment aucun
    modèle : ils ne comptent pour personne.
    `group_of` (`{model_key: groupe}`, le fournisseur d'un modèle) : les mêmes comptes PAR GROUPE — une
    exécution qui emploie deux modèles du groupe n'y compte qu'une fois ; un modèle sans groupe, pour
    personne."""
    from wama.common.models import RunOutcome

    from django.db.models import Q

    qs = RunOutcome.objects.filter(signal__in=('produit', 'echec')).filter(
        ~Q(model_keys=[]) | Q(detail__has_key='servis'))
    wanted = set(model_keys) if model_keys is not None else None
    if wanted is not None and len(wanted) <= 20:
        # Quelques modèles (une fiche) : le filtre en base ; un catalogue entier : une lecture.
        if not wanted:
            return {}
        named = Q()
        for key in wanted:
            named |= Q(model_keys__contains=[key]) | Q(detail__servis__contains=[key])
        qs = qs.filter(named)
    result: dict = {}
    for keys, sig, detail in qs.values_list('model_keys', 'signal', 'detail'):
        at_fault, served = list(keys or []), list((detail or {}).get('servis') or [])
        if group_of is not None:
            at_fault = [group_of[k] for k in at_fault if k in group_of]
            served = [group_of[k] for k in served if k in group_of]
        at_fault = list(dict.fromkeys(at_fault))
        served = [k for k in dict.fromkeys(served) if k not in at_fault]
        for key in at_fault + served:
            if wanted is not None and key not in wanted:
                continue
            seen = result.setdefault(key, {'runs': 0, 'failed': 0, 'transient': 0, 'elsewhere': 0})
            seen['runs'] += 1
            if sig == 'echec' and key in at_fault:
                cause = (detail or {}).get('classe')
                seen['failed'] += 1
                seen['transient'] += cause == 'transient'
                seen['elsewhere'] += cause != 'transient' and (
                    cause in NOT_MODEL_CLASSES or (detail or {}).get('erreur') in NOT_MODEL_FAILURES)
    return result
