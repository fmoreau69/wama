"""
La VERSION D'UNE PERSONNE en mode « Modification » (`WAMA_COLLABORATION §3bis.1`, marche 8b, 2026-12-28).

Une card partagée en mode « Modification » (niveau `fork`) ne se modifie jamais elle-même : au premier
changement que fait son destinataire — un réglage, un ▶, une marque —, WAMA lui crée SA version, une card à
lui, reliée à l'originale par la filiation (`LineageLink.RELATION_FORK`). Tant qu'il n'a rien changé, rien
n'est créé : il lit l'originale. Une version par personne et par originale ; la supprimer rend l'originale
dans sa file, puisque c'est l'ABSENCE de version qui la montre (`reception.entry_arrangement`), pas une ligne
de rangement.

Elle naît DANS L'ÉTAT de l'originale : réglages, pistes, historique, résultats et lignes de process — changer
un réglage ne périme donc que ce qui en dépend. Ses fichiers sont POINTÉS, jamais recopiés (règle du
2026-12-21) ; ce qu'elle relance s'écrit chez son propriétaire, et une relance de l'originale met d'abord de
côté ce qu'une autre card désigne (`queue_duplication.set_aside_shared`).

La porte des écritures : `scoping.changeable_or_404` rend la card à LIRE pour juger le geste, sans rien faire
naître, puis `writable` celle à écrire, une fois le geste accepté — un réglage refusé ne laisse pas de version.
Un chemin qui ne passe pas par là refuse, comme pour une lecture. `scoping.can_edit` reste faux : il est suivi
d'écritures sur l'objet en main.
"""
from __future__ import annotations

import contextlib
import contextvars

from django.db import transaction

from wama.common.utils.media_paths import copies_undone_on_failure

#: Les originales dont une écriture de la requête est allée à la version de la personne :
#: `[(surface, originale, version)]`, que `OwnVersionMiddleware` dit à la page.
_redirected: contextvars.ContextVar = contextvars.ContextVar('wama_forked_cards', default=None)

#: L'en-tête de réponse : `<surface>:<originale>:<version>`, séparés par des virgules.
HEADER = 'X-Wama-Own-Version'


class ForkRefused(ValueError):
    """La version de la personne ne peut pas naître ; le texte dit pourquoi."""


def fork_grant(user, card):
    """Le droit de MODIFICATION de `user` sur `card`, lu sur la card seule — ou None. Un lot partagé l'écrit
    sur chacune de ses cards (`sharing._person_objects`) ; qui collabore modifie l'originale, pas une version."""
    from wama.common.models import ObjectGrant, owner_id_of
    from wama.common.services.access_requests import _granted, collaboration_grant
    if owner_id_of(card) == getattr(user, 'pk', None):
        return None
    grant = _granted(user, [card], ObjectGrant.LEVEL_FORK)
    return grant if grant is not None and collaboration_grant(user, card) is None else None


def _links(model, pks, *, side: str):
    """Les liens de version de `model` dont le bout `side` ('source', 'derived') est parmi `pks`."""
    from wama.common.models import LineageLink
    pks = [str(pk) for pk in pks]
    if not pks:
        return LineageLink.objects.none()
    return LineageLink.objects.filter(**{
        'relation': LineageLink.RELATION_FORK, f'{side}_app': model._meta.app_label,
        f'{side}_object_type': model._meta.object_name, f'{side}_object_id__in': pks})


def forks_of(user, model, pks) -> dict:
    """`{originale: version}` — les cards de `pks` dont `user` a déjà SA version. Lu du lien ET de la card :
    une version supprimée, ou cédée à quelqu'un d'autre, n'en est plus une à lui."""
    from wama.common.models import owner_field_of
    pairs = [(int(source), int(own)) for source, own in
             _links(model, pks, side='source').order_by('pk').values_list('source_object_id', 'derived_object_id')
             if own.isdigit()]
    alive = set(model._default_manager.filter(pk__in=[own for _source, own in pairs],
                                              **{owner_field_of(model): user}).values_list('pk', flat=True))
    return {source: own for source, own in pairs if own in alive}


def owners_of_forks(card) -> set:
    """Les comptes qui ont LEUR version de `card` (`forks_of`, pour tous à la fois)."""
    from wama.common.models import owner_field_of
    model = type(card)
    own = [pk for pk in _links(model, [card.pk], side='source').values_list('derived_object_id', flat=True) if pk.isdigit()]
    return set(model._default_manager.filter(pk__in=own).values_list(owner_field_of(model), flat=True)) if own else set()


def originals_of(model, pks) -> dict:
    """`{version: originale}` (la card, si elle existe encore) — ce que la file dit d'une version."""
    pairs = {int(own): int(source) for own, source in
             _links(model, pks, side='derived').values_list('derived_object_id', 'source_object_id')
             if source.isdigit()}
    found = model._default_manager.in_bulk(set(pairs.values())) if pairs else {}
    return {own: found[source] for own, source in pairs.items() if source in found}


def holders_of(cards, *, kept_by=()) -> list:
    """Les cards d'AUTRES qui tiennent à `cards` sans en avoir les fichiers : leurs versions, et toute card qui DÉSIGNE un de
    leurs fichiers — la copie que la personne a faite de sa version, une card qu'elle en a tirée. Celles d'un compte de
    `kept_by` (des clés) n'en sont pas : elles restent quand les autres partent."""
    from wama.common.models import owner_id_of
    found, frontier = {}, list(cards)
    for card in _pointing_at(cards):
        if owner_id_of(card) not in kept_by:
            found[(type(card), card.pk)] = card
            frontier.append(card)
    while frontier:
        by_model = {}
        for card in frontier:
            by_model.setdefault(type(card), []).append(card.pk)
        frontier = []
        for model, pks in by_model.items():
            owns = [own for own in _links(model, pks, side='source').values_list('derived_object_id', flat=True)
                    if own.isdigit()]
            for own in model._default_manager.filter(pk__in=owns) if owns else ():
                if (model, own.pk) not in found and owner_id_of(own) not in kept_by:
                    found[(model, own.pk)] = own
                    frontier.append(own)
    return list(found.values())


def _pointing_at(cards) -> list:
    """Les cards, hors `cards`, qui désignent un fichier que l'une d'elles POSSÈDE — par un champ, une liste de chemins ou
    une ligne de la table des entrées."""
    from django.apps import apps
    from wama.common.models import ElementInput
    from wama.common.utils.batch_views import element_declaration
    from wama.common.utils.file_references import direct_references
    known, out = {(type(card), card.pk) for card in cards}, []
    for rel in sorted({name for card in cards for name in _own_files(card)}):
        for ref in direct_references(rel):
            model, pk = apps.get_model(ref['label']), ref['pk']
            if model is ElementInput:
                line = ElementInput.objects.filter(pk=pk).first()
                try:
                    model, pk = apps.get_model(line.app, line.object_type), int(line.object_id)
                except (AttributeError, LookupError, ValueError):
                    continue
            if (model, pk) in known or element_declaration(model) is None:
                continue
            known.add((model, pk))
            out += model._default_manager.filter(pk=pk)
    return out


def held(user, card):
    """La version que `user` a DÉJÀ de `card`, ou None."""
    own = forks_of(user, type(card), [card.pk]).get(card.pk)
    return type(card)._default_manager.filter(pk=own).first() if own else None


def writable(user, card):
    """L'élément qu'une écriture de `user` sur `card` doit toucher : `card` quand il peut la modifier, SA
    version quand il l'a en « Modification » (créée ici au besoin). 404 sinon : le droit est relu à l'écriture."""
    from django.http import Http404
    from wama.common.utils.scoping import can_change, can_edit
    if can_edit(user, card):
        return card
    if not can_change(user, card):
        raise Http404('élément non modifiable')
    return take(user, card)


@contextlib.contextmanager
def writing(user, card):
    """`with writing(user, card) as own:` — `writable`, le temps d'un geste qui peut encore être REFUSÉ en écrivant
    (une marque, une piste, l'historique) : la version née pour lui part avec le refus. Sur sa propre card, rien de
    plus qu'avant : un refus y écrit parfois (un geste d'historique « gelé »), et cela doit rester."""
    from wama.common.utils.scoping import can_edit
    if can_edit(user, card):
        yield card
        return
    try:
        with copies_undone_on_failure(), transaction.atomic():
            yield writable(user, card)
    except Exception:
        cards = _redirected.get()
        if cards and held(user, card) is None:
            cards[:] = [line for line in cards if line[1] != card.pk]
        raise


def _own_files(own) -> list:
    from wama.common.utils.file_references import card_files
    from wama.common.utils.port_fields import input_rows
    from wama.common.utils.queue_duplication import owns_file
    named = [name for _field, name in card_files(own)] + [row.file.name for row in input_rows(own)]
    return [name for name in named if name and owns_file(own, name)]


def redirected(card, own) -> None:
    """Une écriture sur `card` est allée à `own` : la réponse le dira (`told`)."""
    from wama.common.utils.detail_registry import DetailRegistry
    cards, line = _redirected.get(), (DetailRegistry.surface_or_label(type(card)), card.pk, own.pk)
    if cards is not None and line not in cards:
        cards.append(line)


def landed(model, pk) -> int:
    """La card qu'a touchée le geste de la requête en cours sur `pk` : la version de la personne s'il y est allé,
    sinon `pk`. Ce que lisent ceux qui jugent un geste d'après sa ROUTE (`RunOutcomeCaptureMiddleware`)."""
    from wama.common.utils.detail_registry import DetailRegistry
    surface = DetailRegistry.surface_or_label(model)
    return next((own for at, original, own in _redirected.get() or () if (at, original) == (surface, int(pk))), int(pk))


def take(user, card):
    """LA version de `user` pour `card` : la sienne, ou celle qui naît maintenant. L'originale est verrouillée
    le temps de la créer — deux envois simultanés n'en font pas deux. Lève `ForkRefused`."""
    model = type(card)
    with copies_undone_on_failure(), transaction.atomic():
        original = model._base_manager.select_for_update().filter(pk=card.pk).first()
        if original is None:
            raise ForkRefused("Cette card n'existe plus.")
        found = held(user, original)
        born = found is None
        if born:
            found = _born(user, original)
    if born:
        _tell_owner(user, original, found)
    redirected(card, found)
    return found


def _born(user, original):
    """La card neuve : la copie de l'originale, avec ce qu'elle a rendu, rangée seule chez `user`."""
    from wama.common.models import LineageLink, ReceivedEntry
    from wama.common.services.light_inputs import InputUnreachable
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.utils.batch_common import batch_of, place_copy
    from wama.common.utils.batch_views import element_declaration
    from wama.common.utils.queue_duplication import duplicate_instance
    declared = element_declaration(type(original))
    if declared is None:
        raise ForkRefused("Cette application ne déclare pas comment copier une card : votre version ne peut pas naître.")
    # Une originale EN COURS n'a pas de résultat à donner : sa version repart de ses seuls réglages.
    settled = getattr(original, 'status', None) not in OPEN_STATES
    try:
        fork = duplicate_instance(
            original, for_user=user, relation=LineageLink.RELATION_FORK, with_results=settled,
            reset_fields={'task_id': ''} if settled else dict(declared['reset_on_duplicate']),
            clear_fields=None if settled else list(declared['output_fields']))
    except InputUnreachable as gone:
        raise ForkRefused(str(gone)) from gone
    if settled:
        _carry_results(original, fork)
    lot = place_copy(fork, original, batch_model=declared['batch_model'], item_extra=declared['item_extra'],
                     batch_extra=declared['batch_extra'], alone=True, **declared['link'])
    # À la place où il avait mis l'originale, quand il l'avait ordonnée à la main.
    entry = batch_of(original) or original
    line = ReceivedEntry.objects.filter(recipient=user, object_type=entry._meta.label, object_id=entry.pk).first()
    if line is not None and line.queue_index and hasattr(lot, 'queue_index'):
        type(lot)._default_manager.filter(pk=lot.pk).update(queue_index=line.queue_index)
    from wama.common.services.binders import file_beside
    from wama.common.utils.detail_registry import DetailRegistry
    for box in file_beside(user, DetailRegistry.surface_or_label(type(original)), original, batch_of(original), fork):
        _tell_left_out(user, original, fork, box)
    from wama.common.services import fork_follow
    fork_follow.photograph(original, type(fork)._base_manager.get(pk=fork.pk))
    return fork


def _carry_results(original, fork, *, trace: bool = True, origin: str = '') -> None:
    """Ce qui fait d'un résultat autre chose qu'une valeur : ses lignes de process, les lignes qui n'existent
    que pour lui (les tours de parole), et la trace du passage qui l'a rendu — sans elle, une version gardée
    prendrait les réglages d'après le changement pour ceux qui l'ont produit (`revisions.keep_version`). `trace` : ce
    passage est neuf pour la version (`fork_follow` : une correction en cours de l'originale n'en est pas un de plus)."""
    from wama.common.models import ProcessRun
    from wama.common.services import process_runs, revisions
    from wama.common.utils.detail_registry import DetailRegistry
    at = process_runs.address(fork)
    ProcessRun.objects.bulk_create([
        revisions._row_from(ProcessRun, {**revisions._row_data(row, at), 'task_id': ''}, at)
        for row in process_runs.lines(original) if row.status not in process_runs.OPEN_STATES])
    for rel in revisions.linked_rows(type(original)):
        rel.related_model._default_manager.bulk_create([
            revisions._row_from(rel.related_model, revisions._row_data(row, ()), {rel.field.name: fork})
            for row in getattr(original, rel.get_accessor_name()).all()])
    surface = DetailRegistry.surface_or_label(type(original))
    last = revisions.current_revision(surface, original) if trace else None
    if last is not None:
        revisions.record_revision(surface, fork, origin=origin or last.origin, user=last.user, model_keys=last.model_keys,
                                  instruction=last.instruction, settings=last.settings)


def _tell_left_out(user, original, fork, box) -> None:
    from wama.common.services.access_requests import _label
    from wama.common.services.binder_sharing import audiences
    from wama.common.utils.notifications import _job_url, notify_in_app
    notify_in_app([user], 'own_version',
                  f"Votre version de « {_label(original)} » n'est pas dans le classeur « {box.name} »",
                  body=f"Ce classeur est partagé{' avec ' + seen if (seen := audiences([box]).get(box.pk)) else ''} : y "
                       "ranger votre version la donnerait à voir. « Classer dans… », dans son menu, l'y met.",
                  url=_job_url(fork), app=fork._meta.app_label, item=fork)


def _tell_owner(user, original, fork) -> None:
    from wama.common.services.access_requests import _label
    from wama.common.utils.notifications import _job_url, notify_in_app
    owner = original.user
    notify_in_app([owner], 'own_version',
                  f"{user.username} travaille sur sa version de « {_label(original)} »",
                  body="Vous lui avez partagé cette card en mode Modification : ses changements vont à sa "
                       "version, la vôtre ne bouge pas. Sa version se regarde, se compare et se reprend au volet de "
                       "votre card, sous « Versions ».",
                  url=_job_url(original), app=original._meta.app_label, item=original)


# ── Dire à l'appelant où son geste est allé ─────────────────────────────────────────────────────────────

class told:
    """`with told() as cards:` — `cards` reçoit `(surface, originale, version)` de chaque écriture du bloc
    allée à une version (la réponse d'une page, celle d'un outil de l'assistant)."""

    def __enter__(self) -> list:
        self.cards = []
        self.token = _redirected.set(self.cards)
        return self.cards

    def __exit__(self, *_error) -> None:
        _redirected.reset(self.token)
        outer = _redirected.get()
        if outer is not None:                    # un outil appelé depuis une page : elle le sait aussi
            outer.extend(line for line in self.cards if line not in outer)


def explain(cards, *, failed: bool = False) -> dict:
    """Ce qu'un outil de l'assistant ajoute à sa réponse quand son geste est allé à une version (`failed` : elle existe,
    le geste n'a pas abouti)."""
    if not cards:
        return {}
    _surface, original, own = cards[-1]
    return {'own_version': own,
            'own_version_note': f"Card partagée en mode Modification : le geste n'a pas abouti, mais la version de "
                                f"l'utilisateur existe, #{own}. Reprendre sur #{own}, jamais sur #{original}."
            if failed else
                                f"Card partagée en mode Modification : ce changement est allé à la version de "
                                f"l'utilisateur, #{own} ; l'originale #{original} n'a pas changé. Continuer sur #{own}."}
