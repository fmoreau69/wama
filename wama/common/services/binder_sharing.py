"""
PARTAGER UN CLASSEUR, c'est partager ce qu'il CONTIENT (`WAMA_COLLABORATION §4.9`, étape 3, 2026-12-26 —
Fabien : « partager un classeur partage le contenu du classeur à qui on veut le partager », et « on suit le
fonctionnement du partage dans wama, pas seulement à une personne »).

Le geste est celui de tout WAMA (`services/sharing`, `services/share_removal`) : la même fenêtre, les mêmes
portées et modes, le même consentement, le même accord pour retirer. Il vise la LIGNE du classeur ; ce module,
que le registre `binders` déclare (`Registry.gestures`, crochets de contenu ci-dessous), fait SUIVRE le contenu :

- chaque droit écrit sur un élément PAR un classeur porte ce classeur (`ObjectGrant.through_binder`). Un
  partage donné directement, ou par un autre classeur, vit à côté : retirer celui-ci ne l'enlève pas ;
- seul ce qui est À CELUI QUI PARTAGE suit. Un élément reçu ou du système garde son propriétaire : il n'est
  pas repartagé, et le compte-rendu le dit ;
- un élément n'a qu'UNE portée (la règle de WAMA) : déjà partagé à un autre niveau, il garde le sien ;
- le classement SUIT : un élément classé dans un classeur partagé l'est aussitôt (`filed`), dit avant
  (`audiences`). Retiré du classeur (`left`), son partage part avec lui — sauf chez qui s'en est SERVI, ou
  au nom d'un niveau pour lequel le propriétaire ne parle pas : ce partage-là devient un partage direct, qui
  se retire par « Partager… » avec l'accord habituel. Rien n'est repris en silence.

CROCHETS DE CONTENU d'une famille dont le partage emporte autre chose qu'elle-même (`sharing.content_of`) :
`carried_objects(row)`, `share_subjects(row)`, `follow(row, person=None)`.
"""
from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from wama.common.models import Binder, BinderEntry, ObjectGrant, ScopedVisibility, owner_id_of, scope_ids

from . import binders
from .owned_gestures import OwnedGestures

PRIVATE = ScopedVisibility.VIS_PRIVATE

GESTURES = OwnedGestures(binders.readable_by, "Classeur introuvable.", binders.BinderRefused)
_row, share, promote = GESTURES.row, GESTURES.share, GESTURES.promote


def delete(user, pk) -> dict:
    """Son auteur, ou un administrateur — le retrait de toute famille (`ownership.remove_row` : ses partages
    se closent, ceux qui le lisaient en sont prévenus). Ce qu'il contenait reste où il vit, ses sous-classeurs
    remontent d'un cran ; ce qu'il donnait à voir est repris (`_take`), ou devient un partage direct."""
    from wama.common.manifests.ownership import removal_refusal, remove_row
    row = _row(user, pk)
    if reason := removal_refusal(user, row):
        raise binders.BinderRefused(reason, status=403)
    with transaction.atomic():
        sources = [b for b in sharing_binders(row) if b.pk != row.pk]
        remaining = _take(row)
        holder, inside = binders.take_out(row)
        remove_row(user, row)
        binders.put_in(holder, inside)
        remaining |= set(left(sources))
    return {'name': row.name, 'raised': len(inside), 'still_shared': sorted(remaining)}


def as_dict(row, user) -> dict:
    from wama.common.manifests.ownership import provenance_of
    return {'pk': row.pk, 'name': row.name, 'tone': row.tone, 'kind': row.kind, **provenance_of(row, user)}


# ── Ce que le partage emporte ────────────────────────────────────────────────────────────────────

def _key(obj) -> tuple:
    return obj._meta.label, obj.pk


def _owned(owner_id, coords) -> tuple[dict, int]:
    """`({clé: objet}, combien d'autres)` — parmi ces coordonnées, ce qui est à `owner_id` avec ce que le
    partage commun y joint (une card et son lot, un lot et ses cards), et combien ne sont pas à lui."""
    from .sharing import _person_objects, _porte_la_visibilite
    from django.contrib.auth import get_user_model
    owner = get_user_model().objects.filter(pk=owner_id).first()
    found, others = {}, 0
    for (family, nature, _pk), obj in binders.resolve(owner, coords).items():
        if isinstance(obj, str):                  # un élément du code : tout le monde le voit déjà
            continue
        # `ObjectGrant` désigne par un entier : une clé qui n'en est pas un ne se partage pas encore.
        if owner_id_of(obj) != owner_id or not isinstance(obj.pk, int) or not _porte_la_visibilite(obj):
            others += 1
            continue
        for part in _person_objects(obj, binders.filing_family(family).model, nature):
            if owner_id_of(part) == owner_id:
                found[_key(part)] = part
    return found, others


def _content(binder) -> tuple[dict, int]:
    """Tout ce que `binder` contient, sous-classeurs compris (leurs lignes aussi), lui-même excepté."""
    inside = binders.with_descendants(binder.user, binder.pk)
    coords = list(BinderEntry.objects.filter(binder__in=inside).exclude(family=binders.BINDERS)
                  .values_list('family', 'nature', 'element_id'))
    found, others = _owned(binder.user_id, coords)
    for row in Binder.objects.filter(pk__in=inside - {binder.pk}, user_id=binder.user_id):
        found[_key(row)] = row
    return found, others


def carried_objects(binder) -> list:
    return list(_content(binder)[0].values())


def share_subjects(binder) -> list:
    """Ce que le contenu porte d'une PERSONNE (`sharing.consent_subject`) : demandé avant d'écrire."""
    from .sharing import consent_subject
    return [s for s in (consent_subject(o) for o in carried_objects(binder)) if s]


# ── Les partages d'un classeur ───────────────────────────────────────────────────────────────────

def _lines(obj):
    return ObjectGrant.in_force().filter(object_type=obj._meta.label, object_id=obj.pk)


def _own_persons(binder):
    """Les partages à une personne donnés AU classeur — pas ceux qu'il tient d'un classeur qui le contient."""
    return _lines(binder).filter(beneficiary__isnull=False, level__in=ObjectGrant.VISIBLE_LEVELS,
                                 through_binder__isnull=True).select_related('beneficiary', 'granted_by')


def _scope_line(obj):
    """La ligne datée de la portée COURANTE d'un élément, None s'il est privé."""
    if getattr(obj, 'visibility', PRIVATE) == PRIVATE:
        return None
    return _lines(obj).filter(beneficiary__isnull=True, visibility=obj.visibility).order_by('-created_at').first()


def _own_scope(binder) -> tuple | None:
    """`(portée, unité, projet)` donnée AU classeur, None sans elle."""
    if binder.visibility == PRIVATE:
        return None
    line = _scope_line(binder)
    return None if line is not None and line.through_binder_id else (binder.visibility, *scope_ids(binder))


def _holders(binder) -> list:
    """Le classeur, puis ceux qui le contiennent, du plus proche à la racine."""
    parents, chain, pk = binders._parents(binder.user), [], binder.pk
    while pk is not None and pk not in chain:
        chain.append(pk)
        pk = parents.get(pk)
    rows = Binder.objects.in_bulk(chain)
    return [rows[pk] for pk in chain if pk in rows]


def sharing_binders(binder) -> list:
    """Ceux de `_holders` qui sont partagés EUX-MÊMES."""
    return [row for row in _holders(binder) if _own_scope(row) or _own_persons(row).exists()]


def audiences(rows) -> dict:
    """`{classeur: « LESCOT et 2 personnes »}` — QUI voit ce qu'on y classe ; absent d'un classeur privé."""
    from .sharing import scope_label
    persons: dict = {}
    for pk, who in (ObjectGrant.in_force().filter(
            object_type=Binder._meta.label, object_id__in=[r.pk for r in rows], beneficiary__isnull=False,
            level__in=ObjectGrant.VISIBLE_LEVELS).values_list('object_id', 'beneficiary_id')):
        persons.setdefault(pk, set()).add(who)
    found = {}
    for row in rows:
        scope = 'tout le monde' if row.visibility == ScopedVisibility.VIS_PUBLIC else scope_label(row)
        count = len(persons.get(row.pk, ()))
        parts = [p for p in (scope, f"{count} personne{'s' if count > 1 else ''}" if count else '') if p]
        if parts:
            found[row.pk] = ' et '.join(parts)
    return found


# ── Donner ───────────────────────────────────────────────────────────────────────────────────────

def _give_person(binder, objects, line) -> int:
    """Le partage `line` du classeur, écrit sur chacun de `objects` ; rend combien sont neufs. Une famille
    qui PROPOSE au lieu de donner (un document du RAG) est proposée, comme par « Partager… »."""
    from .sharing import PERSON_SCOPE, _offer_to_person, _record_consent, consent_subject, instance_registry, share_mode
    now, person, born, fresh = timezone.now(), line.beneficiary, [], 0
    given = {(g.object_type, g.object_id): g for g in ObjectGrant.in_force().filter(
        through_binder=binder, beneficiary=person, level__in=ObjectGrant.VISIBLE_LEVELS)}
    for obj in objects:
        family = instance_registry(obj)
        # Le rôle suit : l'écriture seulement là où la famille la connaît, sinon la lecture.
        level = line.level if family is None or line.level in family.share_modes else ObjectGrant.LEVEL_READ
        if family is not None and family.share_needs_acceptance:
            _offer_to_person(binder.user, obj, person, share_mode(level), family.key, family, through=binder)
            continue
        kept = given.get(_key(obj))
        if kept is not None and kept.level == level:
            if kept.expires_at != line.expires_at:
                ObjectGrant.objects.filter(pk=kept.pk).update(expires_at=line.expires_at)
            continue
        if kept is not None:
            ObjectGrant.objects.filter(pk=kept.pk).update(state=ObjectGrant.STATE_REVOKED, answered_at=now)
        fresh += kept is None
        born.append(ObjectGrant(object_type=obj._meta.label, object_id=obj.pk, surface=_surface(obj),
                                beneficiary=person, level=level, state=ObjectGrant.STATE_GRANTED,
                                granted_by=binder.user, answered_at=now, expires_at=line.expires_at,
                                through_binder=binder))
        if subject := consent_subject(obj):
            _record_consent(binder.user, obj, PERSON_SCOPE, None, None, subject)
    ObjectGrant.objects.bulk_create(born, batch_size=500)
    return fresh


def _surface(obj) -> str:
    """La clé sous laquelle le partage direct aurait rangé la ligne : la file de l'élément (celle des cards
    pour un lot), ou son registre."""
    from wama.common.utils.batch_common import batch_model_for_app
    from wama.common.utils.preview_registry import PreviewRegistry
    from .sharing import instance_registry
    family = instance_registry(obj)
    if family is not None:
        return family.key
    return next((s for s in PreviewRegistry.list_registered()
                 if type(obj) in (PreviewRegistry.get_model(s), batch_model_for_app(s))), '')


def _give_scope(binder, objects, scope) -> int:
    """La portée du classeur, posée sur ceux de `objects` qui sont privés ou qui la tiennent déjà de lui ;
    rend combien gardent la leur, ou ne l'acceptent pas."""
    from .sharing import (RefusDePartage, _accepts_scope, _poser, _record_consent, consent_subject)
    visibility, unit, project = scope
    kept = 0
    for obj in objects:
        current = (obj.visibility, *scope_ids(obj))
        if current == scope or obj.visibility == ScopedVisibility.VIS_PUBLIC:
            continue
        line = _scope_line(obj)
        if obj.visibility != PRIVATE and (line is None or line.through_binder_id != binder.pk):
            kept += 1
            continue
        try:
            _accepts_scope(binder.user, obj, visibility, unit)
        except RefusDePartage:
            kept += 1
            continue
        _poser(obj, visibility, unit, project, binder.user, through=binder)
        if subject := consent_subject(obj):
            _record_consent(binder.user, obj, visibility, unit, project, subject)
    return kept


# ── Reprendre ────────────────────────────────────────────────────────────────────────────────────

def _take(binder, *, keep=(), only=None, persons=None, scope=True, agreed=False) -> set:
    """Les droits donnés PAR `binder`, repris — sauf sur les clés `keep`, et sur `only` seulement s'il est
    donné. `persons` : ces comptes seulement
    (None = tous) ; `scope` : la portée aussi. `agreed` : l'accord est déjà donné (le partage du classeur
    vient d'être retiré par le circuit commun). Sinon, ce dont quelqu'un s'est servi, et une portée dont le
    propriétaire n'est pas la voix, deviennent des partages DIRECTS. Rend chez qui il en reste."""
    from .access_requests import target, withdraw_offers
    lines = ObjectGrant.objects.filter(through_binder=binder)
    named = lines.filter(beneficiary__isnull=False)
    if persons is not None:
        named = named.filter(beneficiary__in=persons)
    offers = named.filter(state=ObjectGrant.STATE_OFFERED)
    withdraw_offers(offers.filter(pk__in=[
        g.pk for g in offers if (key := (g.object_type, g.object_id)) not in keep and (only is None or key in only)]))
    left: dict = {}
    wanted = list(named.filter(pk__in=ObjectGrant.in_force().values('pk')).select_related('beneficiary'))
    if scope:
        wanted += list(lines.filter(pk__in=ObjectGrant.in_force().values('pk'), beneficiary__isnull=True))
    seen: dict = {}
    for line in wanted:
        key = (line.object_type, line.object_id)
        if key in keep or (only is not None and key not in only):
            continue
        obj = seen[key] if key in seen else seen.setdefault(key, target(line))
        if obj is not None:
            left.setdefault(line.beneficiary, []).append((line, obj))
    remaining = set()
    for person, pairs in left.items():
        remaining |= (_take_scope(binder, pairs, agreed) if person is None
                      else _take_person(binder, person, pairs, agreed))
    return remaining


def _detach(line) -> None:
    ObjectGrant.objects.filter(pk=line.pk).update(through_binder=None)


def _take_person(binder, person, pairs, agreed) -> set:
    from wama.common.models import ReceivedEntry
    from .access_requests import entry_of
    from .share_removal import used_by
    rank = {level: i for i, level in enumerate(ObjectGrant.VISIBLE_LEVELS)}
    entries: dict = {}
    for line, obj in pairs:                       # une card et son lot se jugent ensemble
        entries.setdefault(_key(entry_of(obj)), []).append((line, obj))
    kept = False
    for group in entries.values():
        used = not agreed and used_by([obj for _line, obj in group], person)
        for line, obj in group:
            others = _lines(obj).filter(beneficiary=person, level__in=ObjectGrant.VISIBLE_LEVELS).exclude(pk=line.pk)
            covered = any(rank[g.level] >= rank[line.level] for g in others)
            if (used and not covered) or owner_id_of(obj) != binder.user_id:
                _detach(line)
                kept = kept or owner_id_of(obj) == binder.user_id
                continue
            ObjectGrant.objects.filter(pk=line.pk).update(state=ObjectGrant.STATE_REVOKED,
                                                          answered_at=timezone.now())
            if not others.exists():
                ReceivedEntry.objects.filter(recipient=person, object_type=line.object_type,
                                             object_id=line.object_id).delete()
    return {person.get_username()} if kept else set()


def _take_scope(binder, pairs, agreed) -> set:
    from .share_removal import _level_voice, _withdraw_scope
    from .sharing import scope_label
    kept, freed = set(), []
    for line, obj in pairs:
        if owner_id_of(obj) != binder.user_id:
            _detach(line)
        elif agreed or _level_voice(binder.user, obj)[0]:
            freed.append(obj)
        else:
            _detach(line)
            kept.add(scope_label(obj))
    _withdraw_scope(freed, binder.user, through=binder)
    _give_again(binder, freed)
    return kept


def _give_again(binder, objects) -> None:
    """Un élément rendu privé, qu'un AUTRE classeur partagé contient aussi, reprend la portée de celui-là."""
    if not objects:
        return
    wanted = {_key(o): o for o in objects}
    for other in Binder.objects.filter(user_id=binder.user_id).exclude(pk=binder.pk).exclude(visibility=PRIVATE):
        scope = _own_scope(other)
        inside = [wanted[k] for k in _content(other)[0] if k in wanted] if scope else []
        for obj in inside:
            obj.refresh_from_db()
        _give_scope(other, inside, scope)


# ── Le contenu SUIT le classeur ──────────────────────────────────────────────────────────────────

def follow(binder, person=None) -> dict:
    """Le partage du CLASSEUR vient de changer — pour `person`, ou sa portée : son contenu suit. Appelé par
    le partage commun à chaque écriture (`sharing.follow_content`), jamais par une page."""
    with transaction.atomic():
        objects, others = _content(binder)
        report = {'content': len(objects), 'not_yours': others, 'kept_scope': 0}
        if person is not None:
            line = max(_own_persons(binder).filter(beneficiary=person), default=None,
                       key=lambda g: ObjectGrant.VISIBLE_LEVELS.index(g.level))
            if line is None:
                _take(binder, persons=[person], scope=False, agreed=True)
                _leave_holders(binder, objects, person)
            else:
                _give_person(binder, objects.values(), line)
        else:
            scope = _own_scope(binder)
            if scope is None:
                _take(binder, persons=[], agreed=True)
                _leave_holders(binder, objects)
            else:
                report['kept_scope'] = _give_scope(binder, objects.values(), scope)
    report['note'] = _note(report)
    return report


def _leave_holders(binder, objects, person=None) -> None:
    """Le partage retiré À UN SOUS-CLASSEUR qui le tenait de ceux qui le contiennent : ce qu'il contient le
    perd avec lui, le reste de ces classeurs le garde."""
    still = binder.visibility != PRIVATE if person is None else _lines(binder).filter(beneficiary=person).exists()
    if still:
        return
    for holder in _holders(binder)[1:]:
        _take(holder, only=set(objects), persons=[person] if person is not None else [],
              scope=person is None, agreed=True)


def _note(report) -> str:
    """Ce que le geste a fait du contenu, en une phrase pour l'utilisateur."""
    parts = [f"{report['content']} élément(s) du classeur sont partagés avec lui"]
    if report['not_yours']:
        parts.append(f"{report['not_yours']} ne le sont pas (pas à vous, ou impossibles à partager)")
    if report['kept_scope']:
        parts.append(f"{report['kept_scope']} gardent leur propre partage")
    return ' ; '.join(parts)


def gate(user, binder, coords=(), rows=(), consent=False) -> None:
    """Classer dans un classeur PARTAGÉ donne à voir : ce qui porte une personne demande d'abord le
    consentement de tout partage (`sharing.ConsentRequired`). Rien n'est encore écrit."""
    from .sharing import CONSENT_STATEMENT, consent_subject
    if consent or not sharing_binders(binder):
        return
    objects = list(_owned(user.pk, coords)[0].values()) + [o for r in rows for o in carried_objects(r)]
    subject = next((s for s in (consent_subject(o) for o in objects) if s), '')
    if subject:
        raise binders.BinderRefused(f"Ce classeur est partagé, et cet élément contient {subject} : votre "
                                    "consentement est demandé.", status=409,
                                    statement=CONSENT_STATEMENT.format(subject=subject))


def filed(binder, coords=(), rows=()) -> None:
    """Des éléments (`coords`) ou des classeurs (`rows`) viennent d'ENTRER dans `binder` : ils reçoivent ses
    partages, et ceux des classeurs qui le contiennent — eux seuls : ce qu'on a retiré à la main ailleurs
    dans le classeur ne revient pas."""
    objects = _owned(binder.user_id, coords)[0]
    for row in rows:
        objects[_key(row)] = row
        objects.update(_content(row)[0])
    for source in sharing_binders(binder):
        for line in _own_persons(source):
            _give_person(source, objects.values(), line)
        if scope := _own_scope(source):
            _give_scope(source, objects.values(), scope)


def left(sources) -> list:
    """Des éléments viennent de SORTIR des classeurs partagés `sources` : ce qu'ils donnaient et ne
    contiennent plus est repris (`_take`). Rend chez qui le partage reste — ce que la page dit."""
    remaining = set()
    for source in sources:
        remaining |= _take(source, keep=set(_content(source)[0]))
    return sorted(remaining)
