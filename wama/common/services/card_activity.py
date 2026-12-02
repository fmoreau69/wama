"""
Une card ACTIVE ou DÉSACTIVÉE dans ce que sa card source COMPOSE — `WAMA_APP_GENERATION_ROUTE §10.7.6`,
« Décisions de Fabien du 2026-12-01 », revue le 2026-12-02.

D'OÙ ÇA VIENT. « Si on veut retirer une piste dans le composer ou retirer un calque sur une image ou
une vidéo, on a qu'à la désactiver. » La première forme (2026-12-01) rangeait l'état dans une table
à part, par card : une SECONDE vérité, à côté du réglage que la card source porte déjà, et qui
n'existe qu'une fois les cards nées — le Studio, l'assistant et les lots, qui disent tout AVANT
la séparation, avaient perdu le geste (revérification du même soir, R270 annulé). Décision du
2026-12-02 : « un alignement complet » — UNE vérité.

LA RÈGLE. Un process qui compose les cards dérivées de sa card DÉCLARE le réglage de celle-ci qui
nomme les parties laissées de côté (`ProcessSpec.composes_derived = '<réglage>'` : « Pistes à
retirer » pour la refusion du composer). Ce réglage EST l'état :
  • il se règle comme tout réglage du schéma — volet, ⚙ d'une card ou d'un lot, Studio, assistant —
    avant comme après la naissance des parties ;
  • désactiver une card dérivée y AJOUTE son nom (`derived_label`, sinon son rôle), la réactiver
    l'en RETIRE — écrit sur la source, suivi de ce que tout enregistrement de réglages entraîne
    (`batch_views.settings_saved`) ;
  • l'état d'une card s'y LIT (son rôle ou son libellé y figure, sans tenir compte de la casse).
Le réglage est une liste de noms séparés par des virgules ; ce qu'un nom désigne pour l'app (un
libellé du vocabulaire des instruments) reste sa lecture à elle (`composer.tasks.removed_stems`).
Une card dont la source ne compose rien est active, et ne se désactive pas : le geste n'est offert
que là où un process compose (`wama_actions._card_active_url`).
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def composing_setting(card) -> tuple:
    """`(source, nom du réglage)` quand `card` est une card DÉRIVÉE dont un process de la source
    compose les parties (`ProcessSpec.composes_derived`) ; `(None, '')` sinon."""
    source = getattr(card, 'derived_from', None) if getattr(card, 'derived_from_id', None) else None
    if source is None:
        return None, ''
    from wama.common.services.process_pipeline import pipeline_of
    pipeline = pipeline_of(source)
    for spec in (pipeline.specs if pipeline else ()):
        if isinstance(spec.composes_derived, str) and spec.composes_derived:
            return source, spec.composes_derived
    return None, ''


def _names(value) -> list:
    return [token.strip() for token in str(value or '').split(',') if token.strip()]


def _own_names(card) -> set:
    return {str(name).casefold() for name in (getattr(card, 'derived_role', ''),
                                             getattr(card, 'derived_label', '')) if name}


def is_active(card) -> bool:
    """La card est-elle active dans ce que sa source compose ? Son nom (rôle ou libellé) absent du
    réglage déclaré — et toute card dont la source ne compose rien."""
    source, setting = composing_setting(card)
    if not setting:
        return True
    own = _own_names(card)
    return not any(name.casefold() in own for name in _names(getattr(source, setting, '')))


def inactive_ids(items) -> set:
    """Les identifiants (texte) des cards de `items` qui sont désactivées."""
    return {str(item.pk) for item in items
            if getattr(item, 'pk', None) is not None and not is_active(item)}


def set_active(card, active: bool) -> bool:
    """Active ou désactive la card : son nom retiré du réglage déclaré de sa source, ou ajouté.
    Rend True quand le réglage a changé. Lève `RuntimeError` en le disant quand rien ne compose
    cette card."""
    source, setting = composing_setting(card)
    if not setting:
        raise RuntimeError("Rien ne compose cette card : elle ne se désactive pas.")
    names = _names(getattr(source, setting, ''))
    own = _own_names(card)
    kept = [name for name in names if name.casefold() not in own]
    wanted = kept if active else kept + [getattr(card, 'derived_label', '') or card.derived_role]
    if wanted == names:
        return False
    # Le réglage est une liste de noms (un texte) : il s'écrit tel quel sur la source, puis ce que
    # tout enregistrement de réglages entraîne (`batch_views.settings_saved`). L'écrivain de la ⚙
    # (`write_element_settings`) n'est pas pris : il tient un champ VIDE pour « ne pas toucher » —
    # la dernière partie réactivée ne viderait pas le réglage —, et il n'est inscrit qu'une fois
    # les vues de l'app chargées (une tâche, l'assistant hors d'une page).
    from wama.common.utils.batch_views import settings_saved
    setattr(source, setting, ', '.join(wanted))
    source.save(update_fields=[setting])
    settings_saved(source, [setting])
    return True


# ── TRANSITION jusqu'à la relance de WAMA (2026-12-02) ───────────────────────────────────────────
# Le code EN SERVICE (gunicorn, workers démarrés avant ce changement) appelle encore deux noms de la
# première forme, et importe ce module au moment de l'appel, donc LE FICHIER DE L'ARBRE : sans eux,
# toute suppression de card répondait 500 (`release_card_files` → `forget`, alerte d'une session
# sœur, mesurée au navigateur). Ils répondent selon la règle d'aujourd'hui. À RETIRER après la
# relance (aucun appelant dans le code de l'arbre : `git grep "card_activity.forget"`).

def forget(item) -> int:
    """Transition : la card part — plus aucune ligne à retirer (l'état vit dans le réglage de sa
    source). Rend 0."""
    return 0


def inactive_roles(source) -> list:
    """Transition : les rôles (triés) des cards dérivées de `source` qui sont désactivées."""
    related = getattr(source, 'derived_cards', None)
    if related is None or getattr(source, 'pk', None) is None:
        return []
    try:
        derived = list(related.all())
    except Exception:
        logger.warning("[card_activity] cards dérivées de %s illisibles", source, exc_info=True)
        return []
    return sorted({d.derived_role for d in derived if d.derived_role and not is_active(d)})
