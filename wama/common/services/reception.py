"""Le RANGEMENT d'une entrée reçue chez le destinataire — `WAMA_COLLABORATION §3bis.2` (2026-10-02).

Décision de Fabien (2026-09-30) : *une card reçue est indépendante dans SA file*. Le destinataire
la retire de sa file sans rien supprimer, l'y remet, et l'ordonne à sa façon — rien de tout cela
ne touche l'élément ni la file de son propriétaire.

La ligne (`common.ReceivedEntry`) ne porte AUCUN droit : avant chaque geste, on revérifie que
l'élément est VISIBLE par le destinataire (`scoping.listable_by`) et qu'il n'est PAS à lui
(`queue_duplication.is_received`). Ranger ce qu'on ne voit pas, ou ranger le sien par ce chemin,
est refusé — le sien se range par les gestes ordinaires de la file.

L'unité est l'ENTRÉE de file — le lot, ou la card sans lot (voir le modèle). Les constructeurs de
file (`batch_common.build_batches_list`, l'index du converter) lisent ces lignes une fois par page.
"""
from django.utils import timezone

from wama.common.models import ReceivedEntry


class NotReceived(Exception):
    """L'entrée n'est pas une entrée REÇUE par cet utilisateur (invisible pour lui, ou à lui)."""


def object_type_of(obj_or_model) -> str:
    return obj_or_model._meta.label


def _check_received(user, entry):
    from wama.common.utils.queue_duplication import is_received
    from wama.common.utils.scoping import listable_by
    model = type(entry)
    manager = model._default_manager
    if not hasattr(manager, 'visible_to'):
        raise NotReceived('élément non partageable')
    if not is_received(entry, user):
        raise NotReceived('cet élément est à vous')
    if not listable_by(manager.all(), user).filter(pk=entry.pk).exists():
        raise NotReceived('élément introuvable')


def _line(user, entry):
    line, _ = ReceivedEntry.objects.get_or_create(
        recipient=user, object_type=object_type_of(entry), object_id=entry.pk)
    return line


def hide(user, entry) -> ReceivedEntry:
    """Retire l'entrée reçue de la file de `user`. L'élément et la file du propriétaire : intacts."""
    _check_received(user, entry)
    line = _line(user, entry)
    if line.hidden_at is None:
        line.hidden_at = timezone.now()
        line.save(update_fields=['hidden_at'])
    return line


def show(user, entry) -> ReceivedEntry:
    """Remet dans la file de `user` une entrée reçue qu'il en avait retirée."""
    _check_received(user, entry)
    line = _line(user, entry)
    if line.hidden_at is not None:
        line.hidden_at = None
        line.save(update_fields=['hidden_at'])
    return line


def show_all(user, app_label: str) -> int:
    """Remet dans la file de `user` tout ce qu'il avait retiré dans une app. Rend le nombre."""
    return (ReceivedEntry.objects
            .filter(recipient=user, object_type__startswith=f'{app_label}.', hidden_at__isnull=False)
            .update(hidden_at=None))


def hidden_count(user, app_label: str) -> int:
    """Combien d'entrées reçues `user` a retirées de sa file dans cette app."""
    if not getattr(user, 'pk', None):
        return 0
    return ReceivedEntry.objects.filter(recipient=user, object_type__startswith=f'{app_label}.',
                                        hidden_at__isnull=False).count()


def lines_for(user, *models) -> dict:
    """{(object_type, object_id): ReceivedEntry} des lignes de `user` pour ces modèles d'entrée
    (le lot, et la card quand une entrée peut être sans lot) — UNE requête par page de file."""
    if not getattr(user, 'pk', None):
        return {}
    types = [object_type_of(m) for m in models]
    return {(line.object_type, line.object_id): line for line in
            ReceivedEntry.objects.filter(recipient=user, object_type__in=types)}


def entry_arrangement(user, entry, lines):
    """Ce que le RANGEMENT de `user` fait d'une entrée de sa file — la règle UNIQUE des trois
    constructeurs de file (`build_batches_list`, l'index du converter, l'index généré en FK directe).

    Rend None si l'entrée est REÇUE et retirée de sa file (à ne pas montrer) ; `{}` si elle est à
    lui ; sinon ce que sa ligne de file reçoit en plus : `received_from` (« reçue de … ») et SON
    ordre manuel `queue_index` (0 = jamais ordonné). `lines` vient de `lines_for`.

    `share_label` (2026-10-03) — la PASTILLE du niveau de partage, des DEUX côtés : « Reçue de X ·
    👁 Lecture seule » chez le destinataire, « Partagée · LESCOT · 👁 Lecture seule » chez le
    propriétaire d'une entrée partagée ; absente d'une entrée privée."""
    from wama.common.services.access_requests import collaborators_of
    from wama.common.services.sharing import CURRENT_SHARE_MODE, persons_of, scope_label, share_mode
    from wama.common.models import owner_id_of
    read = f"{CURRENT_SHARE_MODE['icon']} {CURRENT_SHARE_MODE['label']}"
    if owner_id_of(entry) == getattr(user, 'pk', None):
        scope = scope_label(entry)
        persons = persons_of(entry)
        n = len(collaborators_of(entry)) if persons else 0      # rien de plus à lire pour une entrée privée
        # Les personnes nommées en LECTURE (2026-10-06) ; celles qui collaborent sont comptées à part.
        readers = sum(1 for p in persons if p['mode']['key'] != 'collaborate' and not p['partly'])
        if not scope and not n and not readers:
            return {}
        label = f'Partagée · {scope} · {read}' if scope else 'Partagée'
        if readers:
            label += f" · {read} à {readers} personne{'s' if readers > 1 else ''}"
        collab = share_mode('collaborate')
        if n:
            label += f" · {collab['icon']} {n} collaborateur{'s' if n > 1 else ''}"
        return {'share_label': css_safe(label), 'collaborators': n}
    line = lines.get((object_type_of(entry), entry.pk))
    if line is not None and line.hidden_at is not None:
        return None
    sender = owner_label(entry)
    mode, worked = received_mode(user, entry)
    return {'received_from': sender, 'share_mode': 'read' if worked else mode['key'], 'worked_cards': worked,
            'share_label': css_safe(f"Reçue de {sender} · {mode['icon']} {mode['label']}"),
            'queue_index': line.queue_index if line is not None else 0}


def received_mode(user, entry) -> tuple:
    """`(mode, cards)` d'une entrée REÇUE : son mode, et celles de ses cards où `user` collabore quand il ne
    collabore pas sur tout ce qu'il en voit (la file déverrouille celles-là, et le dit). Un lot dont il ne voit
    qu'UNE card s'affiche en card seule (`batch_common.visible_members`) : son mode est celui de cette card."""
    from wama.common.services.access_requests import cards_worked_on, collaboration_grant
    from wama.common.services.sharing import share_mode
    if collaboration_grant(user, entry) is not None:
        return share_mode('collaborate'), set()
    worked, seen = cards_worked_on(user, entry)
    if not worked:
        return share_mode('read'), set()
    mode = share_mode('collaborate')
    if len(seen) == 1:
        return mode, set()
    return {**mode, 'label': f"{mode['label']} sur {len(worked)} card{'s' if len(worked) > 1 else ''}"}, worked


def css_safe(text: str) -> str:
    """Un texte écrit dans une chaîne CSS (`--wama-share-label`, `_queue_entry.html`) : ni guillemet
    ni barre oblique inverse n'y entrent — l'apostrophe devient sa forme typographique."""
    return (text or '').replace("'", '’').replace('"', '').replace('\\', '')


def set_order(user, model, ordered_ids) -> int:
    """Pose l'ordre MANUEL de `user` sur ses entrées REÇUES (celles qu'il voit et qui ne sont pas à
    lui), dans l'ordre donné, en 1..N comme `reorder_queue` — jamais 0, qui veut dire « jamais
    ordonné ». Rend le nombre d'entrées reçues ordonnées. Un id étranger ou invisible est IGNORÉ."""
    from wama.common.utils.scoping import listable_by
    manager = model._default_manager
    if not hasattr(manager, 'visible_to') or not ordered_ids:
        return 0
    received = set(listable_by(manager.all(), user).filter(id__in=ordered_ids)
                   .exclude(user=user).values_list('id', flat=True))
    n = 0
    for idx, pk in enumerate(ordered_ids, start=1):
        if pk in received:
            ReceivedEntry.objects.update_or_create(
                recipient=user, object_type=object_type_of(model), object_id=pk,
                defaults={'queue_index': idx})
            n += 1
    return n


def owner_label(entry) -> str:
    """Le nom à afficher pour « reçue de … » : celui du propriétaire de l'entrée (CSS-sûr) — son
    champ propriétaire, `user` ou `owner` (`models.owner_field_of`)."""
    from wama.common.models import owner_field_of
    owner = getattr(entry, owner_field_of(type(entry)), None)
    if owner is None:
        return ''
    return css_safe(owner.get_full_name() or owner.username)
