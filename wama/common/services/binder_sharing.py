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
- un élément n'a qu'UNE portée (la règle de WAMA) : déjà partagé à un autre niveau, il garde le sien — sauf
  quand il le tient d'un autre classeur et que celui-ci l'ÉLARGIT (`scope_covers`) : personne n'y perd rien ;
- ce qu'on a retiré À LA MAIN (d'une personne, ou de la portée) ne revient pas quand le partage du classeur
  change de date ou de mode : sa ligne retirée porte encore le classeur (`_withheld`), et elle seule — tout
  retrait fait par le classeur ou par une échéance l'en détache. Classer à nouveau, ou un partage neuf du
  classeur, le redonne. Retiré d'un SOUS-CLASSEUR, il vaut pour tout ce qu'il contient, présent ou à venir :
  seul le sous-classeur porte la trace, et tout parcours s'arrête à lui (`_cut`) ;
- un élément PROTÉGÉ (`services/protection`) ne part jamais par ricochet : le partage d'un classeur ne
  l'emporte pas, et le dit (`held_back`) ; ce qu'on lui voyait déjà reste. Il se partage lui-même, par un
  geste qui nomme le verrou — et ce que seul CE classeur protège suit, son partage l'a nommé ;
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
_row, promote = GESTURES.row, GESTURES.promote


def share(user, pk, scope: str) -> dict:
    """La portée du classeur, par le geste des familles à auteur — mais il porte des CARDS : la RESSERRER leur
    reprend un partage, et le niveau qui l'a reçu y consent d'abord, comme par la fenêtre commune
    (`views.api_partage`). Revenir au privé le lui demande (`message` dit ce qui s'est fait), passer à un autre
    niveau se refuse."""
    from .share_removal import ASK_LEVEL_FIRST, drops_level, request_unshare
    from .sharing import RefusDePartage, scope_parts
    row = _row(user, pk)
    visibility, target = scope_parts(scope)
    if row.user_id != getattr(user, 'pk', None) or not drops_level(
            row, visibility, target if visibility == 'unit' else None, target if visibility == 'project' else None):
        return GESTURES.share(user, pk, scope, row=row)
    if visibility != PRIVATE:
        raise binders.BinderRefused(ASK_LEVEL_FIRST, status=403)
    try:
        return request_unshare(user, row, Binder, persons=[], level=True)
    except RefusDePartage as exc:
        raise binders.BinderRefused(str(exc), status=403) from exc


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
        holding = [b.pk for b in _holders(row)[1:]]
        remaining = _take(row)
        holder, inside = binders.take_out(row)
        _hand_down(row, inside, holding)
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


def _reach(binder, cut=frozenset()) -> tuple[set, set]:
    """`(classeurs dont on lit le contenu, sous-classeurs rencontrés)` sous `binder`, lui compris dans les
    premiers. Un sous-classeur de `cut` se rencontre, et rien de ce qu'il contient."""
    met = binders.with_descendants(binder.user, binder.pk)
    for pk in cut & met:
        met -= binders.with_descendants(binder.user, pk) - {pk}
    return met - cut, met - {binder.pk}


def _content(binder, cut=frozenset()) -> tuple[dict, int]:
    """Tout ce que `binder` contient, sous-classeurs compris (leurs lignes aussi), lui-même excepté ; un
    sous-classeur de `cut` (`_cut`) n'y est que par sa ligne."""
    read, met = _reach(binder, cut)
    coords = list(BinderEntry.objects.filter(binder__in=read).exclude(family=binders.BINDERS)
                  .values_list('family', 'nature', 'element_id'))
    found, others = _owned(binder.user_id, coords)
    for row in Binder.objects.filter(pk__in=met, user_id=binder.user_id):
        found[_key(row)] = row
    return found, others


def _still_filed(binder, cut=frozenset()) -> set:
    """Les clés de ce que `binder` contient encore (hors d'un sous-classeur de `cut`), lues SANS filtre de
    visibilité : un élément que son propriétaire ne voit plus dans sa file (une cession qui attend) y est
    toujours classé. Une table illisible rend son type entier (`Modèle` au lieu de `(Modèle, clé)`) : on ne
    reprend pas ce qu'on n'a pas pu lire."""
    from django.db import DatabaseError

    from .sharing import _person_objects
    read, met = _reach(binder, cut)
    keys = {(Binder._meta.label, pk) for pk in met}
    entries = BinderEntry.objects.filter(binder__in=read).exclude(family=binders.BINDERS)
    for (name, nature), ids in binders._by_family(entries.values_list('family', 'nature', 'element_id')).items():
        family = binders.filing_family(name)
        model = family and (family.batch_model if nature == binders.BATCH else family.model)
        if not model:
            continue
        try:
            with transaction.atomic():
                rows = model._base_manager.filter(pk__in=family._keys(model, ids))
                keys |= {_key(part) for row in rows for part in _person_objects(row, family.model, nature)}
        except DatabaseError:
            keys |= {m._meta.label for m in (family.model, family.batch_model) if m}
    return keys


def carried_objects(binder) -> list:
    return list(_content(binder)[0].values())


def share_subjects(binder) -> list:
    """Ce que le contenu porte d'une PERSONNE (`sharing.consent_subject`) : demandé avant d'écrire."""
    from .protection import held_back
    from .sharing import consent_subject
    carried = carried_objects(binder)
    locked = held_back(carried, binder)
    return [s for s in (consent_subject(o) for o in carried if _key(o) not in locked) if s]


# ── Les partages d'un classeur ───────────────────────────────────────────────────────────────────

def _lines(obj):
    return ObjectGrant.in_force().filter(object_type=obj._meta.label, object_id=obj.pk)


def _own_persons(binder):
    """Les partages à une personne donnés AU classeur — pas ceux qu'il tient d'un classeur qui le contient."""
    return _lines(binder).filter(beneficiary__isnull=False, level__in=ObjectGrant.VISIBLE_LEVELS,
                                 through_binder__isnull=True).select_related('beneficiary', 'granted_by')


def _widest(binder) -> list:
    """Une ligne de `_own_persons` par personne : son mode le plus large."""
    best = {line.beneficiary_id: line for line in sorted(
        _own_persons(binder), key=lambda g: ObjectGrant.VISIBLE_LEVELS.index(g.level))}
    return list(best.values())


def _withheld(binder, person=None) -> set:
    """Ce qu'on a retiré À LA MAIN de ce que `binder` donne à `person` (None : par sa portée)."""
    return set(ObjectGrant.objects.filter(through_binder=binder, beneficiary=person, state=ObjectGrant.STATE_REVOKED)
               .values_list('object_type', 'object_id'))


def _cut(binder, person=None) -> frozenset:
    """Les sous-classeurs qu'on a retirés À LA MAIN de ce que `binder` donne à `person` (None : par sa portée) :
    ce qu'ils contiennent ne passe plus par lui."""
    return frozenset(pk for label, pk in _withheld(binder, person) if label == Binder._meta.label)


def _forget_withheld(binder, person=None, keys=None) -> None:
    """Le partage du classeur a pris fin : le suivant repart de tout son contenu — ou de `keys` seulement, ce
    qu'on vient de classer à nouveau."""
    marks = ObjectGrant.objects.filter(through_binder=binder, beneficiary=person, state=ObjectGrant.STATE_REVOKED)
    if keys is not None:
        marks = marks.filter(pk__in=[g.pk for g in marks if (g.object_type, g.object_id) in keys])
    marks.update(through_binder=None)


def _mark(line, binder, object_id) -> ObjectGrant:
    """La trace d'un retrait à la main que `binder` doit connaître : `line`, retirée, à son nom."""
    return ObjectGrant(object_type=line.object_type, object_id=object_id, beneficiary_id=line.beneficiary_id,
                       visibility=line.visibility, scope_org_unit_id=line.scope_org_unit_id,
                       scope_project_id=line.scope_project_id, level=line.level, state=ObjectGrant.STATE_REVOKED,
                       granted_by_id=line.granted_by_id, answered_at=timezone.now(), through_binder=binder)


def withhold_scope(obj, line) -> None:
    """La portée de `obj` (sa ligne : `line`) est retirée À LA MAIN (`sharing._record_scope_share`) : une seule
    ligne la portait, donc un seul classeur le saurait. Chaque AUTRE classeur partagé qui le contient en garde
    aussi la trace, qu'il l'ait donnée ou non : rendu privé, un élément le reste à leur prochain changement."""
    if not Binder.objects.filter(user_id=owner_id_of(obj)).exclude(visibility=PRIVATE).exists():
        return
    others = {row.pk: row for binder in _filed_in(obj) for row in _holders(binder)
              if row.pk != line.through_binder_id and _key(row) != _key(obj)}
    ObjectGrant.objects.bulk_create([_mark(line, row, obj.pk) for row in others.values() if _own_scope(row)])


def _hand_down(binder, inside, holding) -> None:
    """`binder` va être supprimé, ses sous-classeurs (`inside`) remontent d'un cran : ce dont on l'avait retiré à
    la main ne leur revient pas — par ceux qui le contiennent (`holding`) : la trace d'un classeur dont il est
    sorti depuis ne vaut plus."""
    marks = ObjectGrant.objects.filter(object_type=Binder._meta.label, object_id=binder.pk,
                                       through_binder__in=holding, state=ObjectGrant.STATE_REVOKED)
    ObjectGrant.objects.bulk_create([_mark(line, line.through_binder, int(pk))
                                     for line in marks.select_related('through_binder') for pk in inside])


def _filed_in(obj) -> list:
    """Les classeurs de son propriétaire où `obj` est classé, lui, son lot ou une de ses cards — lu depuis
    l'ÉLÉMENT : relire le contenu de chaque classeur coûtait une lecture complète par card d'un lot retiré."""
    from .access_requests import entry_of
    from .sharing import _person_objects
    if isinstance(obj, Binder):
        return [obj]
    family = binders.filing_family(_surface(obj))
    if family is not None and family.batch_model is type(obj):
        wanted = {_key(o) for o in _person_objects(obj, family.model, binders.BATCH)}
    else:
        wanted = {_key(obj), _key(entry_of(obj))}
    entries = BinderEntry.objects.filter(binder__user_id=owner_id_of(obj),
                                         element_id__in={str(pk) for _label, pk in wanted})
    found = {}
    for entry in entries.exclude(family=binders.BINDERS).select_related('binder__user'):
        filed_as = binders.filing_family(entry.family)
        model = filed_as and (filed_as.batch_model if entry.nature == binders.BATCH else filed_as.model)
        if model and entry.element_id.isdigit() and (model._meta.label, int(entry.element_id)) in wanted:
            found[entry.binder_id] = entry.binder
    return list(found.values())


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


def _sources(binder) -> list:
    """`[(classeur, ses partages à une personne, sa portée)]` — ce que reçoit un élément classé dans `binder` : ses
    partages, et ceux des classeurs qui le contiennent. Un partage dont on a retiré `binder`, ou un classeur
    entre les deux, n'arrive pas jusqu'à lui (`_cut`)."""
    found, path = [], set()
    for row in _holders(binder):
        lines = [line for line in _widest(row) if not path & _cut(row, line.beneficiary)]
        scope = None if path & _cut(row) else _own_scope(row)
        if lines or scope:
            found.append((row, lines, scope))
        path.add(row.pk)
    return found


def sharing_binders(binder) -> list:
    """Les classeurs dont le partage atteint ce qu'on classe dans `binder`."""
    return [source[0] for source in _sources(binder)]


def _person_paths(obj, person_id) -> list:
    """`[(classeur, son partage)]` — ceux dont le partage à cette personne atteint `obj`, sans celui dont elle a
    REFUSÉ la proposition."""
    refused = set(ObjectGrant.objects.filter(
        object_type=obj._meta.label, object_id=obj.pk, beneficiary=person_id, state=ObjectGrant.STATE_REFUSED,
        through_binder__isnull=False).values_list('through_binder_id', flat=True))
    found = {}
    for binder in _filed_in(obj):
        for source, lines, _scope in _sources(binder):
            for line in lines:
                if (line.beneficiary_id == person_id and source.pk not in refused
                        and _key(obj) not in _withheld(source, person_id)):
                    found[source.pk] = (source, line)
    return list(found.values())


def accepted(obj, person) -> None:
    """`person` vient d'ACCEPTER `obj` (`access_requests.answer_offer`) : sa réponse vaut pour chaque classeur qui
    le lui propose — une seule question a été posée. Sinon, sorti du premier, elle le perdrait."""
    for source, line in _person_paths(obj, person.pk):
        _give_person(source, [obj], line)


def _pass_on(offer, binder) -> bool:
    """La proposition sans réponse que `binder` ne porte plus passe à un autre classeur qui la donne."""
    from .access_requests import target
    obj = target(offer)
    other = next(((source, line) for source, line in _person_paths(obj, offer.beneficiary_id)
                  if source.pk != binder.pk), None) if obj is not None else None
    if other is not None:
        ObjectGrant.objects.filter(pk=offer.pk).update(through_binder=other[0], expires_at=other[1].expires_at)
    return other is not None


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

def _give_person(binder, objects, line, withheld=frozenset()) -> tuple[int, int]:
    """Le partage `line` du classeur, écrit sur chacun de `objects` sauf `withheld` et ce qui est protégé ; rend
    combien des uns et des autres restent dehors. Une famille qui PROPOSE au lieu de donner (un document du RAG) est proposée, comme par
    « Partager… »."""
    from .sharing import PERSON_SCOPE, _offer_to_person, _record_consent, consent_subject, instance_registry, share_mode
    from .protection import held_back
    objects = list(objects)
    locked, protected = held_back(objects, binder), 0
    now, person, born, out = timezone.now(), line.beneficiary, [], 0
    given = {(g.object_type, g.object_id): g for g in ObjectGrant.in_force().filter(
        through_binder=binder, beneficiary=person, level__in=ObjectGrant.VISIBLE_LEVELS)}
    for obj in objects:
        kept = given.get(_key(obj))
        if kept is None and _key(obj) in locked:
            protected += 1
            continue
        if kept is None and _key(obj) in withheld:
            out += 1
            continue
        family = instance_registry(obj)
        # Le rôle suit : l'écriture seulement là où la famille la connaît, sinon la lecture.
        level = line.level if family is None or line.level in family.share_modes else ObjectGrant.LEVEL_READ
        if family is not None and family.share_needs_acceptance:
            _offer_to_person(binder.user, obj, person, share_mode(level), family.key, family, through=binder,
                             until=line.expires_at)
            continue
        if kept is not None and kept.level == level:
            if kept.expires_at != line.expires_at:
                ObjectGrant.objects.filter(pk=kept.pk).update(expires_at=line.expires_at)
            continue
        if kept is not None:
            ObjectGrant.objects.filter(pk=kept.pk).update(state=ObjectGrant.STATE_REVOKED, answered_at=now,
                                                          through_binder=None)
        born.append(ObjectGrant(object_type=obj._meta.label, object_id=obj.pk, surface=_surface(obj),
                                beneficiary=person, level=level, state=ObjectGrant.STATE_GRANTED,
                                granted_by=binder.user, answered_at=now, expires_at=line.expires_at,
                                through_binder=binder))
        if subject := consent_subject(obj):
            _record_consent(binder.user, obj, PERSON_SCOPE, None, None, subject)
    from .card_transfer import lots_kept_true
    # Une sœur de lot hors du classeur n'est pas donnée : lire n'ouvre rien, collaborer si.
    with lots_kept_true(objects if line.level != ObjectGrant.LEVEL_READ else (), binder.user):
        ObjectGrant.objects.bulk_create(born, batch_size=500)
    if born and line.level != ObjectGrant.LEVEL_READ:
        from wama.common.services.fork_follow import right_given
        right_given([obj for obj in objects if _key(obj) not in locked])
    return out, protected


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


def _scope_takes(binder, obj, scope, covers) -> bool | None:
    """La portée `scope` de `binder` se poserait-elle sur `obj` ? None : ceux du classeur le voient déjà ; False : il
    garde la sienne, ou sa famille ne l'accepte pas."""
    from .sharing import RefusDePartage, _accepts_scope
    current = (obj.visibility, *scope_ids(obj))
    if current == scope:
        return None
    if obj.visibility != PRIVATE:
        line = _scope_line(obj)
        through = line.through_binder_id if line is not None else None
        if through != binder.pk:
            if covers(current, scope):
                return None
            if through is None or not covers(scope, current):
                return False
    try:
        _accepts_scope(binder.user, obj, scope[0], scope[1])
    except RefusDePartage:
        return False
    return True


def _give_scope(binder, objects, scope, withheld=frozenset()) -> tuple[int, int, int]:
    """La portée du classeur, posée sur ceux de `objects` qui sont privés (sauf `withheld`, et ce qui est
    protégé), qui la tiennent déjà de lui, ou qui en tiennent une plus étroite d'un AUTRE classeur ; rend combien
    gardent la leur ou ne l'acceptent pas, combien de `withheld` restent dehors, et combien de protégés."""
    from functools import lru_cache

    from .protection import held_back
    from .share_removal import scope_covers
    from .sharing import _poser, _record_consent, consent_subject
    covers = lru_cache(maxsize=None)(scope_covers)          # la hiérarchie des unités, lue une fois par portée
    visibility, unit, project = scope
    kept = out = protected = 0
    objects = list(objects)
    locked = held_back(objects, binder)
    for obj in objects:
        if _key(obj) in locked and _scope_takes(binder, obj, scope, covers):
            protected += 1
            continue
        if obj.visibility == PRIVATE and _key(obj) in withheld:
            out += 1
            continue
        takes = _scope_takes(binder, obj, scope, covers)
        if not takes:
            kept += takes is False
            continue
        _poser(obj, visibility, unit, project, binder.user, through=binder)
        if subject := consent_subject(obj):
            _record_consent(binder.user, obj, visibility, unit, project, subject)
    return kept, out, protected


# ── Reprendre ────────────────────────────────────────────────────────────────────────────────────

def _take(binder, *, still=False, persons=None, scope=True, agreed=False) -> set:
    """Les droits donnés PAR `binder`, repris — sauf, avec `still`, sur ce qu'il contient encore pour chacun
    (`_still_filed`). `persons` : ces comptes seulement (None = tous) ; `scope` : la portée aussi. `agreed` :
    l'accord est déjà donné (le partage du classeur vient d'être retiré par le circuit commun). Sinon, ce dont
    quelqu'un s'est servi, et une portée dont le propriétaire n'est pas la voix, deviennent des partages
    DIRECTS. Rend chez qui il en reste."""
    from .access_requests import target, withdraw_offers
    lines = ObjectGrant.objects.filter(through_binder=binder)
    named = lines.filter(beneficiary__isnull=False)
    if persons is not None:
        named = named.filter(beneficiary__in=persons)
    offers = named.filter(state=ObjectGrant.STATE_OFFERED)
    cuts, kept_by_cut = {}, {}

    def concerned(line) -> bool:
        if not still:
            return True
        who = line.beneficiary_id
        cut = cuts[who] if who in cuts else cuts.setdefault(who, _cut(binder, who))
        if cut not in kept_by_cut:
            kept_by_cut[cut] = _still_filed(binder, cut)
        return not {line.object_type, (line.object_type, line.object_id)} & kept_by_cut[cut]
    unanswered = [g.pk for g in offers if concerned(g) and not _pass_on(g, binder)]
    withdraw_offers(offers.filter(pk__in=unanswered))
    ObjectGrant.objects.filter(pk__in=unanswered).update(through_binder=None)
    left: dict = {}
    wanted = list(named.filter(pk__in=ObjectGrant.in_force().values('pk')).select_related('beneficiary'))
    if scope:
        wanted += list(lines.filter(pk__in=ObjectGrant.in_force().values('pk'), beneficiary__isnull=True))
    seen: dict = {}
    for line in wanted:
        if not concerned(line):
            continue
        key = (line.object_type, line.object_id)
        obj = seen[key] if key in seen else seen.setdefault(key, target(line))
        if obj is not None:
            left.setdefault(line.beneficiary, []).append((line, obj))
    remaining = set()
    # La portée d'abord : ce qu'une personne voit encore se juge une fois tout repris.
    for person, pairs in sorted(left.items(), key=lambda pair: pair[0] is not None):
        remaining |= (_take_scope(binder, pairs, agreed) if person is None
                      else _take_person(binder, person, pairs, agreed))
    return remaining


def _detach(line) -> None:
    ObjectGrant.objects.filter(pk=line.pk).update(through_binder=None)


def _take_person(binder, person, pairs, agreed) -> set:
    """Ce que `binder` donnait à `person`, repris ou laissé en direct ; ce qu'elle ne voit plus lui est DIT, en
    une annonce, comme tout retrait — pas quand le retrait du classeur lui-même l'a déjà fait (`agreed`)."""
    from wama.common.models import ReceivedEntry
    from .access_requests import entry_of, still_sees
    from .share_removal import used_by
    rank = {level: i for i, level in enumerate(ObjectGrant.VISIBLE_LEVELS)}
    entries: dict = {}
    for line, obj in pairs:                       # une card et son lot se jugent ensemble
        entries.setdefault(_key(entry_of(obj)), []).append((line, obj))
    kept, lost = False, []
    for group in entries.values():
        used = not agreed and used_by([obj for _line, obj in group], person)
        gone = []
        for line, obj in group:
            others = _lines(obj).filter(beneficiary=person, level__in=ObjectGrant.VISIBLE_LEVELS).exclude(pk=line.pk)
            covered = any(rank[g.level] >= rank[line.level] for g in others)
            if (used and not covered) or owner_id_of(obj) != binder.user_id:
                _detach(line)
                kept = kept or owner_id_of(obj) == binder.user_id
                continue
            ObjectGrant.objects.filter(pk=line.pk).update(state=ObjectGrant.STATE_REVOKED,
                                                          answered_at=timezone.now(), through_binder=None)
            if not still_sees(obj, person):
                ReceivedEntry.objects.filter(recipient=person, object_type=line.object_type,
                                             object_id=line.object_id).delete()
                gone.append(obj)
        # Une card se nomme elle-même ; le lot, quand il part avec plusieurs des siennes.
        cards = [o for o in gone if o != entry_of(o)]
        whole = [o for o in gone if o not in cards]
        lost += whole if len(cards) != 1 and whole else cards
    if lost and not agreed:
        _tell_lost(binder, person, lost)
    return {person.get_username()} if kept else set()


def _tell_lost(binder, person, lost) -> None:
    from wama.common.utils.notifications import notify_in_app
    from .access_requests import _label
    from .share_removal import _who
    what = f"« {_label(lost[0])} »" if len(lost) == 1 else f"{len(lost)} éléments"
    notify_in_app([person], 'access_revoked', f"{_who(binder.user)} ne partage plus avec vous {what}",
                  body=f"Partagé avec vous par le classeur « {binder.name} », et sorti de ce classeur. "
                       "Il reste à son propriétaire.", url='', app=lost[0]._meta.app_label, item=lost[0])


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
        inside = [wanted[k] for k in _content(other, _cut(other))[0] if k in wanted] if scope else []
        for obj in inside:
            obj.refresh_from_db()
        if inside:
            _give_scope(other, inside, scope, _withheld(other))


# ── Le contenu SUIT le classeur ──────────────────────────────────────────────────────────────────

def follow(binder, person=None) -> dict:
    """Le partage du CLASSEUR vient de changer — pour `person`, ou sa portée : son contenu suit. Appelé par
    le partage commun à chaque écriture (`sharing.follow_content`), jamais par une page."""
    with transaction.atomic():
        objects, others = _content(binder, _cut(binder, person))
        report = {'content': len(objects), 'not_yours': others, 'kept_scope': 0, 'withheld': 0, 'protected': 0}
        if person is not None:
            line = next((g for g in _widest(binder) if g.beneficiary_id == person.pk), None)
            if line is None:
                _take(binder, persons=[person], scope=False, agreed=True)
                _forget_withheld(binder, person)
                _leave_holders(binder, person)
            else:
                report['withheld'], report['protected'] = _give_person(
                    binder, objects.values(), line, _withheld(binder, person))
        else:
            scope = _own_scope(binder)
            if scope is None:
                _take(binder, persons=[], agreed=True)
                _forget_withheld(binder)
                _leave_holders(binder)
            else:
                report['kept_scope'], report['withheld'], report['protected'] = _give_scope(
                    binder, objects.values(), scope, _withheld(binder))
    report['note'] = _note(report)
    return report


def _leave_holders(binder, person=None) -> None:
    """Le partage retiré À UN SOUS-CLASSEUR qui le tenait de ceux qui le contiennent : ce qu'il contient le
    perd avec lui (`_cut`), le reste de ces classeurs le garde — un élément classé aussi ailleurs compris."""
    for holder in _holders(binder)[1:]:
        if binder.pk in _cut(holder, person):
            _take(holder, still=True, persons=[person] if person is not None else [],
                  scope=person is None, agreed=True)


def _note(report) -> str:
    """Ce que le geste a fait du contenu, en une phrase pour l'utilisateur."""
    given = report['content'] - report['withheld'] - report['protected']
    parts = [f"{given} élément(s) du classeur sont partagés avec lui"]
    if report['protected']:
        parts.append(f"{report['protected']} ne le sont pas (protégés : chacun se partage par lui-même)")
    if report['withheld']:
        parts.append(f"{report['withheld']} n'y reviennent pas (retirés à la main)")
    if report['not_yours']:
        parts.append(f"{report['not_yours']} ne le sont pas (pas à vous, ou impossibles à partager)")
    if report['kept_scope']:
        parts.append(f"{report['kept_scope']} gardent leur propre partage")
    return ' ; '.join(parts)


def gate(user, binder, coords=(), rows=(), consent=False) -> None:
    """Classer dans un classeur PARTAGÉ donne à voir : ce qui porte une personne demande d'abord le
    consentement de tout partage (`sharing.ConsentRequired`). Rien n'est encore écrit."""
    from .protection import held_back
    from .sharing import CONSENT_STATEMENT, consent_subject
    if consent or not sharing_binders(binder):
        return
    objects = list(_owned(user.pk, coords)[0].values()) + [o for r in rows for o in carried_objects(r)]
    locked = held_back(objects, binder)
    objects = [o for o in objects if _key(o) not in locked]             # ils ne seront pas partagés
    subject = next((s for s in (consent_subject(o) for o in objects) if s), '')
    if subject:
        raise binders.BinderRefused(f"Ce classeur est partagé, et cet élément contient {subject} : votre "
                                    "consentement est demandé.", status=409,
                                    statement=CONSENT_STATEMENT.format(subject=subject))


def _news(binder_rows, sources, named) -> tuple[set, bool]:
    """`(ce que classer là donnerait de NEUF à voir, y a-t-il là ce dont on avait retiré l'accès à la main ?)`, dans
    les règles mêmes de `_give_person` et de `_give_scope` : `named` ({clé: objet} qu'on classe) et le contenu de
    `binder_rows` (des classeurs qu'on range), pour les destinataires de chaque partage de `sources`. Ce qu'un
    destinataire tient déjà, aussi largement et aussi longtemps, n'est pas neuf ; ce qu'on lui a retiré de CE partage
    n'y revient pas ; ce qu'il tient de sa seule portée l'est : le partage du classeur, lui, restera."""
    from functools import lru_cache

    from .protection import held_back
    from .share_removal import scope_covers
    from .sharing import instance_registry
    covers, rank = lru_cache(maxsize=None)(scope_covers), ObjectGrant.VISIBLE_LEVELS.index
    entering: dict = {}

    def objects_for(source, person=None) -> dict:
        cut = _cut(source, person) - {row.pk for row in binder_rows}
        if cut not in entering:
            entering[cut] = {**named, **{key: obj for row in binder_rows for key, obj in _content(row, cut)[0].items()}}
        out = _withheld(source, person) - set(named) | held_back(entering[cut].values(), source)
        return {key: obj for key, obj in entering[cut].items() if key not in out}

    def grants_of(person, objects) -> dict:
        found: dict = {}
        for grant in ObjectGrant.objects.filter(beneficiary=person, object_type__in={label for label, _pk in objects},
                                                object_id__in={pk for _label, pk in objects}):
            found.setdefault((grant.object_type, grant.object_id), []).append(grant)
        return found

    def has(obj, line, mine) -> bool:
        family, now = instance_registry(obj), timezone.now()
        level = line.level if family is None or line.level in family.share_modes else ObjectGrant.LEVEL_READ
        if family is not None and family.share_needs_acceptance and any(
                g.state == ObjectGrant.STATE_OFFERED or g.state == ObjectGrant.STATE_REFUSED and g.through_binder_id
                for g in mine if g.level == level):
            return True                               # déjà proposé, ou refusé d'un classeur : rien ne repart
        return any(g.state == ObjectGrant.STATE_GRANTED and g.level in ObjectGrant.VISIBLE_LEVELS
                   and rank(g.level) >= rank(level) and (g.expires_at is None or g.expires_at > now
                   and line.expires_at is not None and g.expires_at >= line.expires_at) for g in mine)

    new, back = set(), False
    for source, lines, scope in sources:
        for line in lines:
            objects = objects_for(source, line.beneficiary)
            grants = grants_of(line.beneficiary, objects)
            found = {key for key, obj in objects.items() if not has(obj, line, grants.get(key, ()))}
            back = back or any(g.state == ObjectGrant.STATE_REVOKED and g.through_binder_id
                               for key in found for g in grants.get(key, ()))
            new |= found
        if scope:
            found = {key for key, obj in objects_for(source).items() if _scope_takes(source, obj, scope, covers)}
            back = back or bool(found & set(ObjectGrant.objects.filter(
                beneficiary__isnull=True, state=ObjectGrant.STATE_REVOKED, through_binder__isnull=False,
                object_type__in={k[0] for k in found}).values_list('object_type', 'object_id')))
            new |= found
    return new, back


def notice(user, binder, coords=(), rows=(), name: str = '') -> str:
    """Ce que la page dit AVANT de classer dans un classeur partagé (Fabien, 2026-12-26 : « Vous êtes sur le
    point de partager xxx avec xxx ») — '' quand ce geste ne donne rien de neuf à voir : classeur privé, élément
    qui n'est pas à `user`, élément ou classeur que ces destinataires voient déjà, contenu compris (`_news`) — et ce
    qu'on leur avait retiré à la main est DIT quand il leur reviendrait. `rows` : des classeurs qu'on y range ; `name` : un classeur qu'on y crée. Demandée par la ROUTE de la page, donc par tous
    ses chemins ; l'assistant a sa propre question (`tool_api._into_shared_binder`)."""
    from .share_removal import _level_voice
    from .sharing import _person_objects, _porte_la_visibilite, scope_label
    sources = _sources(binder)
    if not sources:
        return ''
    coords = [(str(f), n or binders.ELEMENT, str(i)) for f, n, i in coords]
    held = set(binder.entries.values_list('family', 'nature', 'element_id'))    # classé là : rien n'est redonné
    mine = {coord: obj for coord, obj in binders.resolve(user, [c for c in coords if c not in held]).items()
            if not isinstance(obj, str) and owner_id_of(obj) == user.pk and _porte_la_visibilite(obj)}
    parts = {(family, nature, pk): [part for part in _person_objects(obj, binders.filing_family(family).model, nature)
                                    if owner_id_of(part) == user.pk]
             for (family, nature, pk), obj in mine.items()}
    new, back = _news((), sources, {_key(part): part for found in parts.values() for part in found}) if mine else (set(), False)
    fresh = {coord: obj for coord, obj in mine.items() if any(_key(part) in new for part in parts[coord])}
    given = [f'« {label} »' for label in binders._names(fresh).values()]
    for row in rows:
        new, returned = _news((row,), sources, {_key(row): row})
        if new:
            given.append(f"le classeur « {row.name} » et ce qu'il contient")
            back = back or returned
    if name:
        given.append(f'le classeur « {name} » et ce que vous y classerez')
    if not given:
        return ''
    if len(given) > 3:
        given[3:] = [f"{len(given) - 3} autre{'s' if len(given) > 4 else ''}"]
    said = ' et '.join(filter(None, (', '.join(given[:-1]), given[-1])))
    text = (f"Vous êtes sur le point de partager {said} avec {audiences([binder]).get(binder.pk, '')} : "
            f"le classeur « {binder.name} » est partagé.")
    if back:
        text += " Vous aviez retiré l'accès à une partie de ces éléments : il leur sera rendu."
    if binder.visibility != PRIVATE and not _level_voice(user, binder)[0]:
        level = 'tout le monde' if binder.visibility == ScopedVisibility.VIS_PUBLIC else scope_label(binder)
        text += (f" Vous ne répondez pas de ce niveau ({level}) : pour revenir en arrière, il faudra l'accord de "
                 "ses responsables.")
    return text


def filed(binder, coords=(), rows=()) -> int:
    """Des éléments (`coords`) ou des classeurs (`rows`) viennent d'ENTRER dans `binder` : ils reçoivent ses
    partages, et ceux des classeurs qui le contiennent (`_sources`). Classer est un geste : ce qu'on avait retiré à
    la main d'un partage y revient si on le classe à nouveau — un sous-classeur avec ce qu'il contient, sauf ce
    qu'on en avait retiré lui-même. Rend combien n'ont PAS été partagés, étant protégés."""
    protected = 0
    named = _owned(binder.user_id, coords)[0]
    named.update({_key(row): row for row in rows})

    def entering(source, person=None) -> tuple:
        _forget_withheld(source, person, set(named))
        cut, objects = _cut(source, person), dict(named)
        for row in rows:
            objects.update(_content(row, cut)[0])
        return objects.values(), _withheld(source, person)
    for source, lines, scope in _sources(binder):
        for line in lines:
            objects, withheld = entering(source, line.beneficiary)
            protected = max(protected, _give_person(source, objects, line, withheld)[1])
        if scope:
            objects, withheld = entering(source)
            protected = max(protected, _give_scope(source, objects, scope, withheld)[2])
    return protected


def left(sources) -> list:
    """Des éléments viennent de SORTIR des classeurs partagés `sources` : ce qu'ils donnaient et ne
    contiennent plus est repris (`_take`). Rend chez qui le partage reste — ce que la page dit."""
    remaining = set()
    for source in sources:
        remaining |= _take(source, still=True)
    return sorted(remaining)
