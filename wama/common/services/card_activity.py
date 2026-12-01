"""
Une card ACTIVE ou DÉSACTIVÉE dans ce qui la compose — `WAMA_APP_GENERATION_ROUTE §10.7.6`,
« Décisions de Fabien du 2026-12-01 ».

D'OÙ ÇA VIENT. « Si on veut retirer une piste dans le composer ou retirer un calque sur une image
ou une vidéo, on a qu'à la désactiver. Pas la peine de refusionner. » Retirer une piste demandait
de la sortir du lot ou de la mettre à zéro dans la table de mixage ; un calque n'avait aucun moyen
d'être écarté sans être perdu. Désactiver garde la card à sa place, avec ses réglages et ses
fichiers : ce que sa card porteuse COMPOSE se fait sans elle, et la réactiver la rend.

CE QUE CE MODULE FAIT. Il tient l'état — UNE ligne par card désactivée (`InactiveCard`, adressée
comme ses lignes d'exécution : `process_runs.address`), retirée à la réactivation ; sans ligne, la
card est active, donc aucune card existante ne change. La ligne part avec la card
(`release_card_files`) et le balayage des orphelins (`process_runs.forget_orphans`) la tient comme
les autres tables adressées par card.

CE QU'IL NE FAIT PAS. Il ne compose rien : ce qu'une card porteuse fait de ses cards inactives se
lit là où elle compose (le mélange des pistes du composer, `composer.tasks.remix_gains` ; l'export
d'un lot). La photo d'un process qui compose des cards dérivées porte leurs états
(`ProcessSpec.composes_derived`, `process_pipeline.ACTIVITY_KEY`) : désactiver le périme, réactiver
retrouve la photo d'avant. Une table absente (migration pas encore passée) se lit « toutes
actives » : la file se rend ; l'écriture le dit.
"""
from __future__ import annotations

import logging

from wama.common.services.process_runs import address

logger = logging.getLogger(__name__)

#: Attribut posé sur un élément : son état lu (True = actif) — lu une fois par instance.
ACTIVE_ATTR = '_card_active'
_MISSING = object()


def inactive_ids(items) -> set:
    """Les identifiants (texte) des cards de `items` (même modèle) qui sont DÉSACTIVÉES — UNE
    requête. Vide sans table."""
    from wama.common.models import InactiveCard
    items = [i for i in items if i is not None and getattr(i, 'pk', None) is not None]
    if not items:
        return set()
    meta = items[0]._meta
    try:
        return set(InactiveCard.objects.filter(
            app=meta.app_label, object_type=meta.object_name,
            object_id__in=[str(i.pk) for i in items]).values_list('object_id', flat=True))
    except Exception:
        logger.warning("[card_activity] états de %s illisibles", meta.label, exc_info=True)
        return set()


def preload(items) -> None:
    """Lit en UNE requête l'état de chaque card de `items` et le retient sur l'instance — la page
    d'une file, comme `card_pipelines.preload`."""
    items = [i for i in items if i is not None and ACTIVE_ATTR not in i.__dict__
             and getattr(i, 'pk', None) is not None]
    off = inactive_ids(items)
    for item in items:
        item.__dict__[ACTIVE_ATTR] = str(item.pk) not in off


def is_active(item) -> bool:
    """La card est-elle active ? Une card sans identifiant, ou sans ligne, l'est."""
    if getattr(item, 'pk', None) is None:
        return True
    cached = item.__dict__.get(ACTIVE_ATTR, _MISSING)
    if cached is _MISSING:
        cached = str(item.pk) not in inactive_ids([item])
        item.__dict__[ACTIVE_ATTR] = cached
    return cached


def set_active(item, active: bool) -> bool:
    """Active ou désactive la card. Rend True quand son état a changé. Lève `RuntimeError` quand
    l'état ne peut pas s'écrire (table absente : WAMA n'a pas été relancé depuis la migration)."""
    from wama.common.models import InactiveCard
    try:
        if active:
            changed = InactiveCard.objects.filter(**address(item)).delete()[0] > 0
        else:
            changed = InactiveCard.objects.get_or_create(**address(item))[1]
    except Exception as exc:
        logger.warning("[card_activity] état de %s non écrit", address(item), exc_info=True)
        raise RuntimeError("L'état de la card ne peut pas s'écrire : relancer WAMA pour jouer la "
                           "migration de `common`.") from exc
    item.__dict__[ACTIVE_ATTR] = bool(active)
    return changed


def inactive_roles(source) -> list:
    """Les rôles (`derived_role`, triés) des cards DÉRIVÉES de `source` qui sont désactivées — ce
    qu'un process qui compose ses cards dérivées laisse de côté, et ce qui entre dans sa photo.
    [] pour une card sans dérivées (ou un modèle qui n'en a pas)."""
    related = getattr(source, 'derived_cards', None)
    if related is None or getattr(source, 'pk', None) is None:
        return []
    try:
        derived = list(related.all())
    except Exception:
        logger.warning("[card_activity] cards dérivées de %s illisibles", address(source),
                       exc_info=True)
        return []
    off = inactive_ids(derived)
    return sorted({d.derived_role for d in derived if str(d.pk) in off and d.derived_role})


def forget(item) -> int:
    """La card part : sa ligne aussi. Rend le nombre de lignes retirées."""
    from wama.common.models import InactiveCard
    deleted, _detail = InactiveCard.objects.filter(**address(item)).delete()
    return deleted
