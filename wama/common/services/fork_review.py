"""
Consulter, comparer et REPRENDRE les versions des autres (`WAMA_COLLABORATION §3bis.4`, étape 3, 2026-12-28 ; Fabien :
« chacun a sa version et pourra consulter la version de l'autre pour comparer »).

Autour d'une originale : sa card, et les versions qui la SUIVENT encore (`fork_follow._both` — la personne peut toujours la
changer). Qui peut changer l'originale (`scoping.can_change` : son propriétaire, qui y collabore, qui l'a en
« Modification ») LIT chacune d'elles ; un partage en lecture ne montre que l'originale. Un partage retiré ferme les deux
sens : la version détachée n'est plus lue par les autres, et la personne ne lit plus les leurs.

Lire, et rien d'autre : ces cards n'entrent dans aucune liste (`scoping.listable_by` ne les connaît pas), ne se modifient ni
ne se dupliquent. Elles se lisent à leur adresse — l'aperçu, les infos, le ⬇, leurs fichiers —, comme une card de
démonstration (`scoping.visible_or_404`, `can_view`, `media_paths.readable_by`).

REPRENDRE (M3) est au seul propriétaire de l'originale : elle devient ce qu'est la version. Ce sont les gestes de la
descente (`fork_follow`), dans l'autre sens, pour ce qui est à la PERSONNE seulement : le reste suit déjà. Les fichiers repris
sont COPIÉS chez lui : la card d'un autre peut être effacée avec tout ce qui désigne ses fichiers. Les autres versions suivent
alors l'originale, comme après n'importe quel changement — celle qu'on vient de reprendre aussi. Son résultat est d'abord
GARDÉ chez elle comme version : le prochain de l'originale le remplacera, et il est son travail.
"""
from __future__ import annotations

import logging
from itertools import islice

from django.db import transaction

logger = logging.getLogger(__name__)


def original_of(card):
    """L'originale que `card`, une version, suit encore ; None pour toute autre card."""
    from wama.common.services.fork_follow import _both
    from wama.common.services.forks import _links
    link = _links(type(card), [card.pk], side='derived').select_related('user').first()
    return _both(link)[0] if link is not None else None


def consultable(user, card) -> bool:
    """`card` est-elle une version que `user` peut LIRE parce qu'il peut changer son originale ?"""
    from wama.common.utils.scoping import can_change
    original = original_of(card) if card is not None and getattr(user, 'is_authenticated', False) else None
    return original is not None and can_change(user, original)


def consultable_among(user, queryset, limit: int) -> list:
    """Les versions consultables parmi `queryset` : ce que `scoping.listable_by` ne rend pas, et qu'une lecture à l'adresse
    ouvre (`send_to.item_for_output_path`, la porte des fichiers)."""
    from wama.common.models import LineageLink
    meta = queryset.model._meta
    owns = LineageLink.objects.filter(relation=LineageLink.RELATION_FORK, derived_app=meta.app_label,
                                      derived_object_type=meta.object_name).values_list('derived_object_id', flat=True)
    owns = [int(own) for own in owns if own.isdigit()]
    found = (card for card in queryset.filter(pk__in=owns).order_by('-pk') if consultable(user, card)) if owns else ()
    return list(islice(found, limit))


def _around(user, card) -> list:
    """`[(originale, lien ou None, card)]` — l'originale puis ses versions, de la plus ancienne à la plus récente, pour
    chaque originale où `card` a sa place : celle qu'elle suit, et elle-même. `card` y figure."""
    from wama.common.services.fork_follow import _both
    from wama.common.services.forks import _links
    from wama.common.utils.scoping import can_change
    found = []
    for original in filter(None, (original_of(card), card)):
        links = _links(type(card), [original.pk], side='source').select_related('user').order_by('pk')
        alive = [(link, version) for link in links for kept, version in [_both(link)] if kept is not None]
        if alive and can_change(user, original):
            found += [(original, None, original), *((original, link, version) for link, version in alive)]
    return found


def label(user, original, card) -> str:
    """Comment une page nomme cette card parmi les versions d'une originale."""
    if card.pk == original.pk:
        return 'Votre originale' if original.user == user else f"L'originale de {original.user.username}"
    return 'Votre version' if card.user == user else f'Version de {card.user.username}'


def rows(app_id: str, card, user) -> list:
    """Ce que le volet liste sous « Versions des autres » quand on regarde `card` : l'originale et les versions des autres
    — `{pk, label, said, preview, compare, take, keeps, unkept}` ; `take` : l'adresse de « Reprendre », '' quand ce n'est pas
    à lui, ou que la personne n'y a rien à reprendre ; `keeps`, `unkept` : ce que « garder d'abord » garde (`_kept_first`)."""
    from django.urls import reverse
    from wama.common.services.fork_follow import said
    if not getattr(user, 'is_authenticated', False):
        return []
    out, seen = [], {card.pk}
    for original, link, other in _around(user, card):
        if other.pk in seen:
            continue
        seen.add(other.pk)
        hers = _hers(original, other, link) if link is not None and original.pk == card.pk and original.user == user else {}
        keeps, unkept = _kept_first(original, hers) if any(hers.values()) else (False, [])
        out.append({
            'pk': other.pk, 'label': label(user, original, other), 'said': said(link) if link is not None else '',
            'preview': reverse('common:unified_preview', args=[app_id, other.pk]),
            'compare': f"{reverse('common:api_card_versions_compare', args=[app_id, card.pk])}?with={other.pk}",
            'take': reverse('common:api_card_version_take', args=[app_id, card.pk]) if any(hers.values()) else '',
            'keeps': keeps, 'unkept': unkept})
    return out


def facing(user, card, other) -> list:
    """`[(card, libellé), (card, libellé)]` de deux cards autour d'une même originale, la plus ancienne d'abord. Lève
    `LookupError` quand elles n'en partagent aucune que `user` puisse changer."""
    around = _around(user, card)
    if card.pk == other.pk or not {card.pk, other.pk} <= {held.pk for _original, _link, held in around}:
        raise LookupError("Ces deux cards ne sont pas des versions de la même.")
    named = {held.pk: (held, label(user, original, held)) for original, _link, held in around}
    return [named[pk] for pk in named if pk in (card.pk, other.pk)]


def _held(original, link) -> dict:
    """La photo de ce que la version a reçu ; sans photo, l'originale d'aujourd'hui : tout ce qui diffère est à la personne."""
    from wama.common.services import fork_follow
    return link.received or fork_follow._photo(original, original)


def _results(original, version) -> dict:
    from wama.common.services import fork_follow
    return {side: {**fork_follow._result(card, own=False), 'number': None}
            for side, card in (('own', version), ('source', original))}


def _hers(original, version, link) -> dict:
    """Ce que « Reprendre » prendrait, par nature : ce qui est à la personne (`fork_follow._own`), son résultat s'il est
    achevé, n'est pas déjà celui de l'originale, et n'a pas déjà été repris tel quel."""
    from wama.common.services import fork_follow
    held = _held(original, link)
    hers = fork_follow._own(original, version, held)
    if hers['result']:
        results = _results(original, version)
        hers['result'] = (getattr(version, 'status', None) == 'SUCCESS' and results != held.get('taken')
                          and fork_follow._differs(results['own'], results['source']))
    return hers


def _received(original, version, link, hers, facts, *, followed: bool) -> dict:
    """La photo d'après une reprise : SEUL ce qui a été repris passe pour reçu. Le reste garde ce que la photo en disait :
    un changement de l'originale qui n'est pas encore descendu reste à descendre. `followed` : son résultat suit de nouveau."""
    from wama.common.services import fork_follow
    held, now = _held(original, link), fork_follow._photo(original, version)
    photo = {**now, **held}
    for nature in ('settings', 'inputs', 'tracks', 'edits'):
        taken = hers[nature] | (set(facts) if nature == 'settings' else set())
        photo[nature] = {**{name: value for name, value in (held.get(nature) or {}).items() if name not in taken},
                         **{name: value for name, value in now[nature].items() if name in taken}}
    if hers['pipeline']:
        photo['pipeline'] = now['pipeline']
    if followed:
        photo['result'] = now['result']
    elif hers['result']:
        photo['taken'] = _results(original, version)
    return photo


def _unreadable(version, hers) -> bool:
    """Un fichier à reprendre manque-t-il sur le disque ? À demander avant de garder ou d'écrire quoi que ce soit."""
    from wama.common.services import fork_follow
    inputs = fork_follow._inputs(version)
    files = [rel for unit in hers['inputs'] for rel in inputs.get(unit) or []]
    files += fork_follow._files(version, fork_follow._result_columns(version)) if hers['result'] else []
    return not all(map(fork_follow._readable, files))


def _kept_first(original, hers) -> tuple:
    """`(garder d'abord garderait-il un résultat ?, ce qu'aucune version ne garde et que la reprise remplace)` — dit AVANT de
    reprendre : une version porte un résultat et ses courbes, jamais l'entrée, ses coupes, ni les étapes ajoutées."""
    from wama.common.services import fork_follow, revisions
    surface, inputs = fork_follow._surface(original), fork_follow._inputs(original)
    keeps = bool(revisions.result_fields(surface, original, revisions._result_names(surface, original)))
    unkept = [said for touched, held, said in (
        (hers['inputs'], any(inputs.get(unit) for unit in hers['inputs']), "votre fichier d'entrée"),
        (hers['edits'] or any(fork_follow._unit_of(original, line[0]) in hers['inputs']
                              for line in fork_follow._edits(original).values()),
         fork_follow._edits(original), 'vos coupes et vos marques'),
        (hers['tracks'] and not keeps, fork_follow._tracks(original), 'vos courbes de réglage'),
        (hers['pipeline'], fork_follow._added(original), 'vos étapes ajoutées')) if touched and held]
    return keeps, unkept


def take_back(user, original, version_pk, *, keep_present: bool = False):
    """REPRENDRE : `original`, à `user`, devient ce qu'est la version `version_pk` d'un autre — réglages, entrées, pistes,
    étapes, et son résultat s'il en est un, pour ce qui est à la personne (`_hers`). `keep_present` garde d'abord le résultat
    présent comme version. Rend la version reprise ; lève `LookupError` (pas une version de cette card) ou `ValueError`
    (rien n'est changé)."""
    from wama.common.models import LineageLink, owner_id_of
    from wama.common.services import fork_follow, process_runs, revisions
    from wama.common.services.forks import _links
    from wama.common.utils.media_paths import copies_undone_on_failure
    from wama.common.utils.process_control import end_passes
    from wama.common.utils.queue_duplication import bring_home
    if owner_id_of(original) != getattr(user, 'pk', None):
        raise LookupError("Seul le propriétaire de l'originale reprend une version.")
    surface, model = fork_follow._surface(original), type(original)
    links = _links(model, [original.pk], side='source').filter(derived_object_id=str(version_pk))
    for pending in links.filter(received__isnull=False).values_list('pk', flat=True):
        fork_follow._caught_up(pending)         # une descente encore en attente n'est pas un choix de la personne
    try:
        with revisions.limits_after() as limits, copies_undone_on_failure(), transaction.atomic():
            # L'ordre des verrous de `fork_follow.catch_up` : le lien, puis les cards.
            link = links.select_for_update(of=('self',)).select_related('user').first()
            kept, version = fork_follow._both(link) if link is not None else (None, None)
            if kept is None:
                raise LookupError("Cette card n'est pas une version de la vôtre, ou elle ne la suit plus.")
            original, version = (model._base_manager.select_for_update().get(pk=pk) for pk in (kept.pk, version.pk))
            for card, whose in ((original, 'Votre card'), (version, 'Cette version')):
                if getattr(card, 'status', None) in process_runs.OPEN_STATES:
                    raise ValueError(f"{whose} est en cours de traitement : attendre la fin, ou l'arrêter d'abord.")
            hers = _hers(original, version, link)
            if not any(hers.values()):
                raise ValueError("Cette version n'a rien de différent à reprendre : elle suit la vôtre.")
            if _unreadable(version, hers):
                raise ValueError("Un fichier de cette version ne peut pas être lu : rien n'a été repris.")
            if keep_present and _kept_first(original, hers)[0]:
                _kept(surface, original, user)
            followed = hers['result'] and _kept(surface, version, version.user, may_fail=True) and _whole(surface, version)
            gone, moved, facts = _laid(version, original, user, hers)
            if not moved:
                raise ValueError("Rien de cette version n'a pu être repris.")
            # Copiés chez lui : une card d'un autre s'efface avec tout ce qui désigne ses fichiers.
            bring_home(original, home_of=owner_id_of(version))
            original.refresh_from_db()
            end_passes(original, durable=False)
            # Elle suit de nouveau. Un résultat qui n'a pas été repris, ou qu'aucune version ne garde en entier, reste à la personne.
            if followed:
                process_runs.lines(version).update(task_id='')
            LineageLink.objects.filter(pk=link.pk).update(
                received=_received(original, version, link, hers, facts, followed=followed))
            limits.pop((surface, version.pk), None)     # le geste d'un autre ne chasse aucune des versions de la personne
    except OSError as failed:
        raise ValueError(f"Un fichier de cette version n'a pas pu être repris ({failed.strerror or failed}).") from failed
    try:
        fork_follow._settled(original, gone, measured=True)
    except Exception:                           # la reprise est faite : ce ménage n'en fait pas un refus
        logger.warning('[versions] reprise de %s : ménage inachevé', version.pk, exc_info=True)
    fork_follow.changed(original)
    fork_follow._tell_pages(version)
    _tell(user, original, version, result=hers['result'], followed=followed)
    return version


def _whole(surface, card) -> bool:
    """Une version garde-t-elle TOUT le résultat de `card` ? Une correction que l'app range à part (les détections corrigées de
    l'Anonymizer) n'y entre pas : l'originale ne doit pas la remplacer."""
    from wama.common.services import fork_follow, revisions
    held = set(revisions._result_names(surface, card))
    return not any(getattr(card, name, None) for name in fork_follow._result_columns(card) if name not in held)


def _kept(surface, card, user, *, may_fail: bool = False) -> bool:
    """Garde le résultat présent de `card` comme une version, et la montre : elle est gardée exprès. `may_fail` : rend faux
    pour une app qui ne sait pas le garder, au lieu de refuser."""
    from wama.common.services import revisions
    try:
        revisions.keep_version(surface, card, user=user)
    except ValueError:
        if not may_fail:
            raise
        return False
    if not revisions.versions_on(surface, card):
        revisions.set_versions(surface, card, True)
    card.refresh_from_db()
    return True


def _laid(version, original, user, hers) -> tuple:
    """`(fichiers lâchés, ce qui a été repris, ses faits)` : ce qui est à la personne dans `version` (`hers`), posé sur `original`."""
    from wama.common.models import ItemRevision
    from wama.common.services import card_history, fork_follow
    got = fork_follow._photo(original, original)
    spared = {'settings': fork_follow._setting_names(version) - hers['settings'],
              'tracks': {*fork_follow._tracks(version), *fork_follow._tracks(original)} - hers['tracks'],
              'edits': {*fork_follow._edits(version), *fork_follow._edits(original)} - hers['edits'],
              'inputs': set(fork_follow._inputs(version)) - hers['inputs'], 'pipeline': not hers['pipeline']}
    waiting, how = {}, {'place': card_history.TAKEN}
    moved = fork_follow._descend_inputs(version, original, got, spared, waiting)
    moved += fork_follow._descend_settings(version, original, spared, user=user, **how)
    moved += fork_follow._descend_tracks(version, original, spared, **how)
    moved += fork_follow._descend_edits(version, original, spared, waiting, **how)
    moved += fork_follow._descend_pipeline(version, original, spared)
    if waiting:
        raise ValueError("Un fichier de cette version ne peut pas être lu : rien n'a été repris.")
    gone, facts = {}, {}
    if hers['result']:
        gone = fork_follow._descend_result(version, original, got, origin=ItemRevision.ORIGIN_RESTORED, **how)
        moved.append('result')
    # Un nom, une durée parlent du fichier ou du résultat qu'ils accompagnent : un réglage repris n'en change aucun.
    if hers['result'] or hers['inputs']:
        facts = fork_follow._descend_facts(version, original, got)
    return gone, moved, facts


def _tell(user, original, version, *, result: bool, followed: bool) -> None:
    from wama.common.services.access_requests import _label
    from wama.common.utils.notifications import _job_url, notify_in_app
    notify_in_app([version.user], 'own_version',
                  f"{user.username} a repris votre version de « {_label(original)} »",
                  body="Sa card porte maintenant vos changements, et votre version suit de nouveau la sienne." + (
                      " Votre résultat est gardé dans votre card, sous « Versions »." if followed
                      else " Votre résultat, lui, reste le vôtre." if result else ''),
                  url=_job_url(version), app=version._meta.app_label, item=version)
