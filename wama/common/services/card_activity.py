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
    l'en RETIRE — par l'écrivain de réglages déclaré de l'app (`batch_views.write_element_settings`,
    celui de sa ⚙, du Studio et de la sélection) ;
  • l'état d'une card s'y LIT (son rôle ou son libellé y figure, sans tenir compte de la casse).
Le réglage est une liste TAPÉE de noms ; sa découpe et ce qu'un nom désigne sont UNE règle, celle
des cards dérivées (`derived_cards.part_names`, `names_part` : le rôle ou le libellé de la partie,
sans la casse) — la glu qui compose lit le réglage par elle aussi (`composer.tasks.removed_stems`).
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
    # Le pipeline DÉCLARÉ par l'app, pas celui de la card (`pipeline_of`) : ce qu'une card ajoute à
    # son pipeline ne peut pas composer (`process_pipeline._NOT_ADDABLE`), et lire l'ajout de chaque
    # source coûtait une requête par card à chaque chargement de file.
    from wama.common.services.process_pipeline import app_pipeline
    pipeline = app_pipeline(source._meta.app_label)
    for spec in (pipeline.specs if pipeline else ()):
        if isinstance(spec.composes_derived, str) and spec.composes_derived:
            return source, spec.composes_derived
    return None, ''


def _named(card, value) -> bool:
    """Le réglage `value` nomme-t-il cette card ? La découpe et la règle communes des parties
    (`derived_cards.part_names`, `names_part`) : son rôle ou son libellé, sans la casse."""
    from wama.common.utils.derived_cards import names_part, part_names
    role, label = getattr(card, 'derived_role', ''), getattr(card, 'derived_label', '')
    return any(names_part(name, role, label) for name in part_names(value))


def is_active(card) -> bool:
    """La card est-elle active dans ce que sa source compose ? Son nom (rôle ou libellé) absent du
    réglage déclaré — et toute card dont la source ne compose rien."""
    source, setting = composing_setting(card)
    if not setting:
        return True
    return not _named(card, getattr(source, setting, ''))


def inactive_ids(items) -> set:
    """Les identifiants (texte) des cards de `items` qui sont désactivées."""
    return {str(item.pk) for item in items
            if getattr(item, 'pk', None) is not None and not is_active(item)}


def set_active(card, active: bool) -> bool:
    """Active ou désactive la card : son nom retiré du réglage déclaré de sa source, ou ajouté —
    par l'écrivain de réglages DÉCLARÉ de l'app, celui de sa ⚙, de son lot, du Studio et de la
    sélection (`batch_views.write_element_settings`), avec ses règles et ses refus. Rend True quand
    le réglage a changé. Lève `RuntimeError` en le disant quand rien ne compose cette card, ou que
    l'app refuse la valeur."""
    from django.db import transaction

    from wama.common.utils.batch_views import element_declaration, write_element_settings
    from wama.common.utils.derived_cards import names_part, part_names
    source, setting = composing_setting(card)
    if not setting:
        raise RuntimeError("Rien ne compose cette card : elle ne se désactive pas.")
    role, label = card.derived_role, getattr(card, 'derived_label', '')
    element_declaration(type(source))        # un processus sans les vues de l'app les charge
    # Lire, modifier, écrire sous VERROU de la ligne de la source : deux cards désactivées au même
    # instant (deux onglets, l'assistant et la page) écrivent le même réglage — sans lui, la
    # seconde écriture effaçait la première.
    with transaction.atomic():
        fresh = type(source).objects.select_for_update().get(pk=source.pk)
        names = part_names(getattr(fresh, setting, ''))
        kept = [name for name in names if not names_part(name, role, label)]
        wanted = kept if active else kept + [label or role]
        if wanted == names:
            return False
        value = ', '.join(wanted)
        try:
            # Vide compris : pour un réglage de texte, le vide est une valeur
            # (`param_schema.emptied_values`) — la dernière partie réactivée vide le réglage.
            write_element_settings(fresh, {setting: value})
        except (ValueError, LookupError) as refused:
            raise RuntimeError(str(refused)) from refused
    setattr(source, setting, value)          # la source déjà chargée par l'appelant suit
    return True
