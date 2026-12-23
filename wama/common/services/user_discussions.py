"""
Les DISCUSSIONS avec l'assistant, comme une famille à auteur — les gestes, un seul lieu (décision de
Fabien du 2026-12-23 : « Famille + page », et le partage « en lecture »).

Jusque-là une discussion ne vivait que dans le menu déroulant du chat (`ROADMAP §19.5`, marches 1-2),
construit à la main, sans recherche, sans volet ni partage. Elle suit désormais la route des autres
familles (`common/services/owned_gestures`, `WAMA_COLLABORATION §4.8`) :

- elle est un objet de TRAVAIL, comme un pipeline enregistré : son propriétaire est `user`, elle se
  LIT par `listable_by` — l'administrateur n'y voit pas tout (une discussion est privée tant que son
  auteur ne la partage pas) ;
- elle se PARTAGE en lecture par la modale commune (`wama-share.js` : portée, personne nommée) ; celui
  qui la reçoit la lit (`transcript`), il ne la reprend pas — reprendre, c'est y écrire ;
- QUI Y ÉCRIT (la reprendre, la renommer) ne se décide pas ici : c'est le magasin, seule définition des
  discussions où un compte parle (`conversation_store._discussions`, lu par `writable`). Aujourd'hui
  son auteur seul. Les DISCUSSIONS À PLUSIEURS (Fabien, 2026-12-23 : « permettre plus tard le partage
  en collaboration ») s'ouvriront là, par la règle commune d'écriture (`scoping.can_edit` : l'auteur ou
  un collaborateur accordé) et le mode `collaborate` déclaré au registre — la page, son menu et
  l'assistant suivront sans changer (`ROADMAP §19.5`, marche 3, ce qui reste) ;
- son auteur la RENOMME et la SUPPRIME par les mêmes gestes que le menu du chat et l'assistant
  (`conversation_store.rename`, `clear_thread`) ; un administrateur peut retirer une discussion qu'il
  voit (D4, la règle de toute famille) ;
- elle ne devient jamais système : son propriétaire est obligatoire (`promotion_family`).

Seules les discussions qu'on reprend d'un lieu à l'autre entrent ici, celles du menu : nées au web
ou en message privé d'un canal, jamais dans un salon (décision b) ni par l'API, et pas les fils
encore vierges.
"""
from __future__ import annotations

from wama.common.services.owned_gestures import OwnedGestures, Refused


class DiscussionRefused(Refused):
    """Refus MOTIVÉ — le motif est destiné à l'utilisateur."""


def visible_discussions(user):
    """Les discussions que `user` peut lister : les siennes et celles qu'on lui partage
    (`listable_by`), parmi celles du menu du chat (`conversation_store.discussion_surfaces`)."""
    from django.db.models import Count

    from wama.common.utils.scoping import listable_by

    from .conversation_store import discussion_rows, listed
    rows = (listed(discussion_rows()).select_related('user', 'scope_org_unit', 'scope_project')
            .annotate(turn_count=Count('turns')))
    return listable_by(rows, user)


GESTURES = OwnedGestures(visible_discussions, "Discussion introuvable.", DiscussionRefused)
_row, share, promote = GESTURES.row, GESTURES.share, GESTURES.promote


def writable(user) -> set:
    """Les numéros des discussions où `user` ÉCRIT — celles du menu de son chat, décidées par le
    magasin (`conversation_store.discussions_of`) et jamais redécidées ici."""
    from . import conversation_store
    return {row.pk for row in conversation_store.discussions_of(user)}


def _writable_row(user, pk):
    """La discussion `pk`, si `user` y écrit (`writable`) — reprendre et renommer sont des écritures."""
    row = _row(user, pk)
    if row.pk not in writable(user):
        raise DiscussionRefused("Partagée en lecture, une discussion se lit ; seul qui y parle la "
                                "reprend ou la renomme.", status=403)
    return row


def delete(user, pk):
    """Son auteur, ou un administrateur — le retrait de toute famille (`ownership.remove_row` : ses
    partages se closent, ceux qui la lisaient en sont prévenus). L'accord qu'elle attendait part avec
    elle (`conversation_store.forget_side_state`, le même nettoyage que le menu du chat). Jamais
    pendant que l'assistant y répond (`conversation_store.answering`) : sa réponse serait perdue — la
    règle vaut pour la page, `manage_registry_entry` et l'outil des discussions."""
    from wama.common.manifests.ownership import removal_refusal, remove_row

    from . import conversation_store
    row = _row(user, pk)
    if reason := removal_refusal(user, row):
        raise DiscussionRefused(reason, status=403)
    if conversation_store.answering(row.user, row):
        raise DiscussionRefused(f"L'assistant répond en ce moment dans « {row.title} » : elle se "
                                "supprime une fois sa réponse écrite.", status=409)
    conversation_store.forget_side_state(row)
    remove_row(user, row)


def rename(user, pk, title: str) -> str:
    """Le titre, par le geste du menu du chat (`conversation_store.rename`)."""
    from . import conversation_store
    row = _writable_row(user, pk)
    try:
        return conversation_store.rename(row, title)
    except ValueError as exc:
        raise DiscussionRefused(str(exc))


def resume(user, pk) -> str:
    """L'ouvre dans le chat du navigateur — le geste « ouvrir » du menu (`act_on_thread('open')`) ;
    rend la clé ouverte."""
    from . import conversation_store
    row = _writable_row(user, pk)
    return conversation_store.act_on_thread(user, 'open', conversation_store.key_in(row, 'web', user))


def transcript(user, pk, limit: int = 200) -> list:
    """Ce qu'on LIT d'une discussion qu'on voit — la sienne ou une partagée : ses messages, au format
    d'affichage du chat (`conversation_store.display_entries`)."""
    from . import conversation_store
    return conversation_store.display_entries(_row(user, pk), limite=limit)


def as_dict(row, user, *, written=None) -> dict:
    """Ce que la page montre d'une discussion : son titre, son numéro (`#43`, celui qui la désigne
    d'un lieu à l'autre), d'où elle vient, son nombre de messages, sa date, sa provenance et ses
    gestes (`ownership.provenance_of`), dont `can_write` — y écrire (`writable`). `written` : ce même
    ensemble, lu une fois pour toute une page."""
    from wama.common.manifests.ownership import provenance_of

    from . import conversation_store
    return {'pk': row.pk, 'title': row.title, 'ref': conversation_store.ref_of(row),
            'surface': row.surface, 'surface_label': row.get_surface_display(),
            'turns': row.turn_count if hasattr(row, 'turn_count') else row.turns.count(),
            'updated_at': row.updated_at,
            'can_write': row.pk in (writable(user) if written is None else written),
            **provenance_of(row, user)}
