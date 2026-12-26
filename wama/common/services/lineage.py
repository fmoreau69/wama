"""La FILIATION — ce qui est issu de quoi, une lecture pour tout WAMA (`ROUTE §10.7.17`).

Décision de Fabien du 2026-12-26 (« une seule table, ta proposition me convient ») : chaque geste
qui produit un élément depuis un autre ÉCRIT le lien (`record`), dans une seule table
(`LineageLink`) ; une seule brique le LIT (`issued_from`, `origins`). L'adresse d'un élément est
celle des tables communes (`process_runs.address` : `app`, `object_type`, `object_id`) ; un fichier
se désigne par son chemin (`source_path`, relatif à `media/` ou `mounts/<id>/…`).

Marche ① : les documents du RAG (`memory.index`) — l'élément versé, le fichier, la page, le texte
saisi ou téléversé, et le texte qu'une card a gardé à son dépôt. C'est ce qui tranche les deux
points restés ouverts de `WAMA_MEMORY §7ter` : (a) l'effacement suit le lien quel que soit le
propriétaire courant de la card (une cession ne le coupe plus) ; (b) un document tiré de plusieurs
gestes ne part qu'avec sa DERNIÈRE origine vivante (`still_issued`).
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: Une adresse web peut être longue ; la contrainte d'unicité indexe le chemin.
PATH_MAX = 1000


def address(obj) -> dict:
    """L'adresse d'un élément — celle de `process_runs.address`, la convention commune
    (`ROUTE §10.7.11`)."""
    from wama.common.services.process_runs import address as element_address
    return element_address(obj)


def _side(prefix, obj) -> dict:
    if obj is None:
        return {f'{prefix}_app': '', f'{prefix}_object_type': '', f'{prefix}_object_id': ''}
    where = address(obj)
    return {f'{prefix}_app': where['app'], f'{prefix}_object_type': where['object_type'],
            f'{prefix}_object_id': where['object_id']}


def record(derived, *, relation, source=None, path='', gesture='', user=None):
    """Écrit « `derived` est issu de `source` (un élément) et/ou de `path` » — au geste, dans la
    transaction de l'appelant. Le même geste refait ne pose pas un second lien. Rend le lien."""
    from wama.common.models import LineageLink
    link, _ = LineageLink.objects.get_or_create(
        **_side('source', source), source_path=str(path or '')[:PATH_MAX],
        **_side('derived', derived), relation=relation,
        defaults={'gesture': gesture[:64], 'user': user})
    return link


def _of_model(qs, model, prefix):
    meta = model._meta
    return qs.filter(**{f'{prefix}_app': meta.app_label, f'{prefix}_object_type': meta.object_name})


def issued_from(instances=(), paths=(), *, model=None):
    """Les liens dont la SOURCE est l'un de ces éléments ou l'un de ces fichiers — ce qui en est
    issu. `model` : seulement les issus de ce modèle (les documents du RAG)."""
    from django.db.models import Q

    from wama.common.models import LineageLink
    where = Q(pk__in=[])
    for obj in instances:
        if obj is not None and obj.pk is not None:
            where |= Q(**_side('source', obj))
    refs = sorted({str(p) for p in paths if p})
    if refs:
        where |= Q(source_path__in=refs)
    qs = LineageLink.objects.filter(where)
    return _of_model(qs, model, 'derived') if model is not None else qs


def origins(derived_model, ids):
    """`{id de l'issu (texte): [liens]}` — d'où vient chacun de ces éléments, en une requête."""
    from wama.common.models import LineageLink
    found = {}
    if not ids:
        return found
    qs = _of_model(LineageLink.objects, derived_model, 'derived').filter(
        derived_object_id__in=[str(i) for i in ids])
    for link in qs:
        found.setdefault(link.derived_object_id, []).append(link)
    return found


def source_alive(link) -> bool:
    """La source de ce lien vit-elle encore ? Un élément se cherche ; une origine sans élément (un
    fichier versé pour lui-même, une page, un texte saisi ou téléversé) est un geste de l'utilisateur
    qui n'a rien d'autre à perdre — elle compte toujours. Un modèle qui n'existe plus : morte."""
    from django.apps import apps
    if not link.source_object_id:
        return True
    try:
        model = apps.get_model(link.source_app, link.source_object_type)
    except LookupError:
        return False
    return model.objects.filter(pk=link.source_object_id).exists()


def still_issued(links, leaving=()) -> list:
    """Parmi `links` (les origines d'UN issu), celles qui le portent encore quand les liens
    `leaving` partent : vivantes et pas sur le départ. Vide = l'issu n'a plus d'origine."""
    gone = {link.pk for link in leaving}
    return [link for link in links if link.pk not in gone and source_alive(link)]


def forget(derived) -> int:
    """L'issu `derived` n'existe plus : ses liens partent (ce qui le désignait ne désigne plus rien)."""
    from wama.common.models import LineageLink
    if derived is None or derived.pk is None:
        return 0
    n, _ = LineageLink.objects.filter(**_side('derived', derived)).delete()
    return n


def _forget_document(sender, instance, **kwargs):
    forget(instance)


def connect_signals():
    """Un document du RAG qui part — par son geste ou en cascade avec son compte — emporte ses
    liens (`CommonConfig.ready`)."""
    from django.db.models.signals import post_delete

    from wama.common.models import RagDocument
    post_delete.connect(_forget_document, sender=RagDocument, dispatch_uid='lineage_rag_document')
