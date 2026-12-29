"""
Les CLASSEURS — ranger des éléments de WAMA sans les déplacer (`WAMA_COLLABORATION §4.9`, décisions de
Fabien des 2026-12-21 et 2026-12-24). Les gestes sont ceux de leur auteur ; un classeur PARTAGÉ se lit
(`readable_by`), et ce que ce partage fait de son contenu vit dans `binder_sharing`.

Un classeur RANGE, un lot TRAITE. Classer n'écrit qu'un LIEN (`BinderEntry`) : l'élément reste dans sa
file ou sur sa page, il peut être dans plusieurs classeurs, l'en retirer ne le supprime pas, supprimer
le classeur non plus. Classer n'accorde rien, sauf dans un classeur partagé : l'élément suit son partage.

CE QUI SE CLASSE ne s'écrit nulle part (`filing_family`) :
- une card ou un LOT : toute surface d'aperçu qui a un modèle de lot — c'est ce qui fait une file. Les
  médias en sortent d'eux-mêmes : la médiathèque a déjà ses dossiers ;
- un élément de famille : tout registre qui déclare `share_modes` (`sharing.instance_registries`),
  lu par la lecture de SA famille (`GESTURES.rows`) ; un élément système du code, par sa clé ;
- un autre classeur (`BINDERS`), par la même table : un seul parent, jamais de cycle (`move`).

Un élément se désigne par ses COORDONNÉES `(famille, nature, clé)`, celles des adresses de partage.
Les vues (`binder_views`) et les outils de l'assistant (`tool_api`) appellent ce module, rien d'autre.
"""
from __future__ import annotations

import logging

from wama.common.models import Binder, BinderEntry

from .owned_gestures import Refused

logger = logging.getLogger(__name__)

#: La famille des classeurs eux-mêmes : la clé de leur registre.
BINDERS = 'binders'
ELEMENT, BATCH = BinderEntry.NATURE_ELEMENT, BinderEntry.NATURE_BATCH

#: Où le FILTRE se retient (`user_settings`) : pour tout WAMA, et pour une file (décision D6 du
#: 2026-12-17 — le plus précis gagne).
SETTINGS_APP, FILTER_EVERYWHERE, FILTER_PAGE = 'binders', 'filter', 'filter:'
#: « Tout afficher » choisi sur UNE page : il passe devant le filtre de tout WAMA.
SHOW_ALL = 0


class BinderRefused(Refused):
    """Refus MOTIVÉ — le motif est destiné à l'utilisateur ; `status` est le code HTTP de la vue.
    `statement` : le texte de consentement à faire valider, quand c'est lui qui manque."""

    def __init__(self, message: str, status: int = 400, statement: str = ''):
        super().__init__(message, status)
        self.statement = statement


# ── Les classeurs du compte ──────────────────────────────────────────────────────────────────────

def _is_person(user) -> bool:
    """Un compte de visiteur est partagé par tous les visiteurs : il ne range rien."""
    from wama.accounts.permissions import is_guest_account
    return bool(getattr(user, 'is_authenticated', False)) and not is_guest_account(user)


def binders_of(user):
    """Les classeurs du compte ; aucun pour un visiteur."""
    return Binder.objects.filter(user=user) if _is_person(user) else Binder.objects.none()


def binder_of(user, pk) -> Binder:
    row = binders_of(user).filter(pk=pk if str(pk).isdigit() else -1).first()
    if row is None:
        raise BinderRefused("Classeur introuvable.", status=404)
    return row


def readable_by(user):
    """Les classeurs que le compte LIT : les siens et ceux qu'on lui partage. Aucun geste ne s'y décide."""
    from wama.common.utils.scoping import listable_by
    return (listable_by(Binder.objects.select_related('user', 'scope_org_unit', 'scope_project'), user)
            if _is_person(user) else Binder.objects.none())


def readable_binder(user, pk) -> Binder:
    row = readable_by(user).filter(pk=pk if str(pk).isdigit() else -1).first()
    if row is None:
        raise BinderRefused("Classeur introuvable.", status=404)
    return row


def _parents(user, rows=None) -> dict:
    """`{classeur: classeur qui le contient}` — une requête."""
    held_by = binders_of(user) if rows is None else list(rows)
    return {int(child): parent for child, parent in
            BinderEntry.objects.filter(binder__in=held_by, family=BINDERS)
            .values_list('element_id', 'binder_id') if child.isdigit()}


def tree(user, *, received: bool = False) -> list:
    """Les classeurs du compte — ceux qu'on lui partage, avec `received` — dans l'ordre de l'ARBRE (chacun
    après celui qui le contient) : `{pk, name, tone, kind, kind_label, icon, parent, depth, count, path, shared,
    owner}`. `count` : ce qui y est classé et que le compte voit encore, hors sous-classeurs — un élément supprimé
    n'est plus compté. `shared` : qui voit un de SES classeurs (`binder_sharing.audiences`), '' s'il est privé ;
    `owner` : de qui on tient un classeur reçu."""
    from .binder_kinds import FREE, kind_of
    from .binder_sharing import audiences
    rows = {b.pk: b for b in (readable_by(user).exclude(user=user) if received
                              else binders_of(user).select_related('scope_org_unit', 'scope_project'))}
    seen_by = {} if received else audiences(rows.values())
    filed = [(e.binder_id, (e.family, e.nature, e.element_id)) for e in
             BinderEntry.objects.filter(binder__in=list(rows)).exclude(family=BINDERS)]
    seen = resolve(user, [coord for _binder, coord in filed])
    counts: dict = {}
    for binder, coord in filed:
        counts[binder] = counts.get(binder, 0) + (coord in seen)
    parents = {child: parent for child, parent in _parents(user, rows).items()
               if child in rows and parent in rows}
    children: dict = {}
    for pk in rows:                                       # l'ordre des noms, celui du modèle
        children.setdefault(parents.get(pk), []).append(pk)
    found = []

    def walk(parent, depth, path):
        for pk in children.get(parent, []):
            row = rows[pk]
            here = path + [row.name]
            kind = kind_of(row)
            found.append({'pk': pk, 'name': row.name, 'tone': row.tone, 'kind': kind.key, 'parent': parent,
                          'kind_label': '' if kind.key == FREE else kind.label, 'icon': kind.icon,
                          'depth': depth, 'count': counts.get(pk, 0), 'path': ' › '.join(here),
                          'shared': seen_by.get(pk, ''),
                          'owner': (row.user.get_full_name() or row.user.username) if received else ''})
            walk(pk, depth + 1, here)

    walk(None, 0, [])
    return found


def with_descendants(user, pk) -> set:
    """Le classeur et tous ceux qu'il contient, à toute profondeur."""
    children: dict = {}
    for child, parent in _parents(user).items():
        children.setdefault(parent, []).append(child)
    found, waiting = set(), [int(pk)]
    while waiting:
        current = waiting.pop()
        if current not in found:
            found.add(current)
            waiting.extend(children.get(current, []))
    return found


def _clean_name(name) -> str:
    name = ' '.join(str(name or '').split())
    if not name:
        raise BinderRefused("Donnez un nom au classeur.")
    if len(name) > Binder._meta.get_field('name').max_length:
        raise BinderRefused("Ce nom est trop long.")
    return name


def _clean_tone(tone) -> str:
    if tone not in dict(Binder.TONES):
        raise BinderRefused(f"Teinte inconnue : {tone} ({', '.join(dict(Binder.TONES))}).")
    return tone


def create(user, name, *, parent=None, tone: str = '', kind: str = '', subject: str = '') -> Binder:
    """Un classeur neuf, rangé dans `parent` s'il est donné. Sans teinte choisie, la moins employée. `kind` : né avec
    son type — un PROJET neuf porte son nom, sauf `subject`, qui en désigne un existant (`decision:place-des-projets`,
    2026-12-29 : un projet reste un type de classeur, que « Mes classeurs » offre directement)."""
    from django.db import transaction

    from . import binder_sharing
    name = _clean_name(name)
    if not _is_person(user):
        raise BinderRefused("Un classeur demande un compte.", status=403)
    holder = binder_of(user, parent) if parent else None
    if tone:
        tone = _clean_tone(tone)
    else:
        used = list(binders_of(user).values_list('tone', flat=True))
        tone = min(dict(Binder.TONES), key=used.count)
    with transaction.atomic():
        row = Binder.objects.create(user=user, name=name, tone=tone)
        if holder is not None:
            put_in(holder.pk, [row.pk])
            binder_sharing.filed(holder, rows=[row])
            row.refresh_from_db()                 # la portée reçue de `holder`
        if kind:
            row = set_kind(user, row.pk, kind, subject, new_name='' if subject else name)
    return row


def update(user, pk, *, name=None, tone=None) -> Binder:
    row = binder_of(user, pk)
    if name is not None:
        row.name = _clean_name(name)
    if tone is not None:
        row.tone = _clean_tone(tone)
    row.save(update_fields=['name', 'tone', 'updated_at'])
    return row


def set_kind(user, pk, kind, subject: str = '', *, new_name: str = '') -> Binder:
    """Donner son TYPE au classeur (`binder_kinds`) et ce qu'il désigne ; `new_name` CRÉE ce qu'il désigne
    (un projet). Ce qu'il contient ne bouge pas ; revenir à « libre » ne supprime pas ce qu'il désignait."""
    from django.db import transaction

    from .binder_kinds import KINDS
    row, chosen = binder_of(user, pk), KINDS.get(kind)
    if chosen is None:
        raise BinderRefused(f"Type inconnu : {kind} ({', '.join(KINDS)}).")
    subject = str(subject or '')
    if chosen.subjects is None:
        subject, new_name = '', ''
    elif new_name:
        if chosen.create is None:
            raise BinderRefused(f"Un classeur « {chosen.label} » désigne un élément existant.")
        new_name = _clean_name(new_name)
    elif subject not in chosen.subjects(user):
        raise BinderRefused(f"Choisissez ce que désigne ce classeur « {chosen.label} ».", status=404)
    with transaction.atomic():
        row.subject = chosen.create(user, new_name) if new_name else subject
        row.kind = chosen.key
        row.save(update_fields=['kind', 'subject', 'updated_at'])
    return row


def take_out(row) -> tuple:
    """Sortir le classeur de l'arbre : `(celui qui le contenait, ceux qu'il contient)`."""
    from .protection import keep_on_leaving
    keep_on_leaving([row], Binder)                       # sortir d'un classeur protégé ne lève rien
    links = BinderEntry.objects.filter(family=BINDERS, element_id=str(row.pk))
    holder = links.values_list('binder_id', flat=True).first()
    links.delete()
    return holder, list(row.entries.filter(family=BINDERS).values_list('element_id', flat=True))


def put_in(holder, pks) -> None:
    """Ranger ces classeurs dans `holder` (sa clé) ; à la racine sans lui."""
    if holder:
        BinderEntry.objects.bulk_create(
            [BinderEntry(binder_id=holder, family=BINDERS, element_id=str(pk)) for pk in pks])


def move(user, pk, parent=None, *, consent: bool = False) -> Binder:
    """Ranger le classeur dans `parent`, ou à la racine : il quitte celui qui le contenait. Jamais dans
    lui-même ni dans un de ceux qu'il contient. Son contenu suit les partages de ce qui le contient : la ligne
    rendue porte `still_shared`, chez qui un partage d'avant reste (`binder_sharing.left`), et `not_shared`,
    combien d'éléments protégés n'ont pas suivi."""
    from django.db import transaction

    from . import binder_sharing
    row = binder_of(user, pk)
    row.not_shared = 0
    holder = binder_of(user, parent) if parent else None
    with transaction.atomic():
        # Sous VERROU des classeurs du compte : deux déplacements croisés au même instant (A dans B, B
        # dans A) passaient chacun le contrôle, et les deux sortaient de l'arbre.
        list(binders_of(user).select_for_update().order_by('pk').values_list('pk', flat=True))
        if holder is not None and holder.pk in with_descendants(user, row.pk):
            raise BinderRefused(f"« {row.name} » ne peut pas entrer dans un classeur qu'il contient.")
        if holder is not None:
            binder_sharing.gate(user, holder, rows=[row], consent=consent)
        before = [b for b in binder_sharing.sharing_binders(row) if b.pk != row.pk]
        take_out(row)
        if holder is not None:
            put_in(holder.pk, [row.pk])
            row.not_shared = binder_sharing.filed(holder, rows=[row])
        row.still_shared = binder_sharing.left(before)
    return row


def delete(user, pk) -> dict:
    """Supprimer LE classeur : ce qu'il contenait reste où il vit, et ses sous-classeurs remontent d'un
    cran — `{name, raised, still_shared}` (`binder_sharing.delete`, le geste de sa famille)."""
    from . import binder_sharing
    return binder_sharing.delete(user, binder_of(user, pk).pk)


# ── Ce qui se classe ─────────────────────────────────────────────────────────────────────────────

class FilingFamily:
    """Une famille CLASSABLE : comment lire, parmi des clés, ce que le compte voit."""

    def __init__(self, key, label, *, model=None, batch_model=None, registry=None):
        self.key, self.label = key, label
        self.model, self.batch_model, self.registry = model, batch_model, registry

    def visible(self, user, nature, ids) -> dict:
        """`{clé: objet}` — ce que `user` voit parmi `ids` ; l'objet est la CLÉ elle-même pour un
        élément système du code, qui n'a pas de ligne."""
        ids = [str(i) for i in ids]
        if nature == BATCH and self.batch_model is None:
            return {}
        found = {str(row.pk): row for row in self._rows(user, nature).filter(
            pk__in=self._keys(self.batch_model if nature == BATCH else self.model, ids))}
        if self.registry is not None and self.registry.entries is not None:
            coded = [i for i in ids if i not in found and not i.isdigit()]
            if coded:
                known = self.registry.entries()
                found.update({i: i for i in coded if i in known})
        return found

    def _rows(self, user, nature):
        from wama.common.utils.scoping import listable_by
        if self.registry is None:
            return listable_by((self.batch_model if nature == BATCH else self.model).objects.all(), user)
        if self.registry.gestures:
            import importlib
            return importlib.import_module(self.registry.gestures).GESTURES.rows(user)
        from wama.common.registries import family_rows
        return listable_by(family_rows(self.registry), user)

    @staticmethod
    def _keys(model, ids) -> list:
        """Les clés que la table peut porter : une clé illisible (un nom, là où la clé est un numéro)
        n'est pas une erreur, c'est un élément qui n'est pas là."""
        from django.core.exceptions import ValidationError
        good = []
        for i in ids:
            try:
                good.append(model._meta.pk.to_python(i))
            except (ValidationError, ValueError, TypeError):
                continue
        return good


def filing_registry(key):
    """Le registre partageable `key`, ou None (une file)."""
    from wama.common.services.sharing import instance_registries
    return instance_registries().get(key)


def filing_family(key) -> FilingFamily | None:
    """La famille classable `key` — une surface de file, ou un registre partageable ; None sinon."""
    from wama.common.app_registry import app_identity
    from wama.common.utils.batch_common import batch_model_for_app
    from wama.common.utils.preview_registry import PreviewRegistry
    if key in PreviewRegistry.list_registered():
        batch_model = batch_model_for_app(key)
        if batch_model is None:                 # pas une file : un média a déjà ses dossiers
            return None
        model = PreviewRegistry.get_model(key)
        return FilingFamily(key, app_identity(key)['label'], model=model,
                            batch_model=batch_model)
    registry = filing_registry(key)
    if registry is None or key == BINDERS:
        return None
    from django.apps import apps
    return FilingFamily(key, registry.label, model=apps.get_model(registry.owner_model),
                        registry=registry)


def _by_family(coords) -> dict:
    """`{(famille, nature): [clés]}` de coordonnées `(famille, nature, clé)` — sans doublon."""
    groups: dict = {}
    for family, nature, element_id in coords:
        nature = nature or ELEMENT
        if nature not in (ELEMENT, BATCH):
            raise BinderRefused(f"Nature inconnue : {nature}.")
        kept = groups.setdefault((str(family), nature), [])
        if str(element_id) not in kept:
            kept.append(str(element_id))
    return groups


def resolve(user, coords) -> dict:
    """`{(famille, nature, clé): objet}` — ce que le compte VOIT parmi ces coordonnées. Une famille
    dont la table manque (jumelle du bac à sable non migrée) n'emporte pas les autres."""
    from django.db import DatabaseError, transaction
    found = {}
    for (key, nature), ids in _by_family(coords).items():
        family = filing_family(key)
        if family is None:
            continue
        try:
            with transaction.atomic():
                seen = family.visible(user, nature, ids)
        except DatabaseError as exc:
            logger.warning('[classeurs] famille %s illisible : %s', key, exc)
            continue
        found.update({(key, nature, i): obj for i, obj in seen.items()})
    return found


def file(user, pk, coords, *, consent: bool = False) -> dict:
    """CLASSER ces éléments : `{added, already, shared}` — `shared` : qui les voit désormais, le classeur étant
    partagé ('' sinon) — et `not_shared` quand des éléments PROTÉGÉS n'ont pas suivi ce partage : combien. Un
    élément que le compte ne voit pas est refusé, et rien n'est classé ; un classeur se range par `move`. `consent` : le consentement validé, pour un élément qui porte une personne."""
    from django.db import transaction

    from . import binder_sharing
    binder = binder_of(user, pk)
    coords = [(str(f), n or ELEMENT, str(i)) for f, n, i in coords]
    if not coords:
        raise BinderRefused("Rien à classer.")
    if any(family == BINDERS for family, _n, _i in coords):
        raise BinderRefused("Un classeur se déplace, il ne se classe pas comme un élément.")
    seen = resolve(user, coords)
    if any(c not in seen for c in coords):
        raise BinderRefused("Élément introuvable, ou qui ne se classe pas.", status=404)
    binder_sharing.gate(user, binder, coords, consent=consent)
    added, not_shared = [], 0
    with transaction.atomic():
        for family, nature, element_id in dict.fromkeys(coords):
            _row, born = BinderEntry.objects.get_or_create(
                binder=binder, family=family, nature=nature, element_id=element_id)
            if born:
                added.append((family, nature, element_id))
        if added:
            not_shared = binder_sharing.filed(binder, added)
    return {'added': len(added), 'already': len(set(coords)) - len(added),
            'shared': binder_sharing.audiences([binder]).get(binder.pk, ''),
            **({'not_shared': not_shared} if not_shared else {})}


def file_beside(user, surface, original, lot, own) -> list:
    """La version d'une personne (`forks.take`) entre dans SES classeurs qui tiennent l'originale, ou son lot :
    sans quoi sa file filtrée par classeur la cacherait. Pas dans un classeur PARTAGÉ : y classer donne à voir,
    et cela se demande (`binder_sharing.notice`). Rend ceux-là : l'appelant le DIT."""
    from .binder_sharing import sharing_binders
    held = [(ELEMENT, original.pk)] + ([(BATCH, lot.pk)] if lot is not None else [])
    boxes = {row.binder for nature, pk in held for row in BinderEntry.objects.filter(
        binder__in=binders_of(user), family=surface, nature=nature, element_id=str(pk)).select_related('binder')}
    shared = [box for box in boxes if sharing_binders(box)]
    BinderEntry.objects.bulk_create(
        [BinderEntry(binder=box, family=surface, nature=ELEMENT, element_id=str(own.pk))
         for box in boxes if box not in shared], ignore_conflicts=True)
    return shared


def unfile(user, pk, coords) -> dict:
    """RETIRER ces éléments du classeur — le lien part, et ce que le classeur en donnait à voir :
    `{removed, still_shared}`, chez qui un partage reste (`binder_sharing.left`)."""
    from django.db import transaction

    from . import binder_sharing
    binder, groups = binder_of(user, pk), _by_family(coords)
    if any(family == BINDERS for family, _nature in groups):
        raise BinderRefused("Un classeur se déplace, il ne se retire pas comme un élément.")
    from .protection import keep_on_leaving
    with transaction.atomic():
        keep_on_leaving(resolve(user, coords).values(), binder)      # la protection de CE classeur reste sur eux
        removed = sum(binder.entries.filter(family=family, nature=nature, element_id__in=ids).delete()[0]
                      for (family, nature), ids in groups.items())
        remaining = binder_sharing.left(binder_sharing.sharing_binders(binder)) if removed else []
    return {'removed': removed, 'still_shared': remaining}


def filed_in(user, coords) -> dict:
    """`{(famille, nature, clé): [classeurs]}` — où ces éléments sont DÉJÀ classés, par le compte."""
    found: dict = {}
    for (family, nature), ids in _by_family(coords).items():
        for element_id, binder in (BinderEntry.objects
                                   .filter(binder__in=binders_of(user), family=family, nature=nature,
                                           element_id__in=ids)
                                   .values_list('element_id', 'binder_id')):
            found.setdefault((family, nature, element_id), []).append(binder)
    return found


def _names(seen) -> dict:
    """`{coordonnée: nom affiché}` — les cards d'une même file lues ENSEMBLE (`element_entries` : leur vrai
    nom, d'après leurs provenances, en une requête) ; un lot et une ligne de registre par la lecture commune."""
    from wama.common.services.access_requests import _label
    from wama.common.services.batch_identity import element_entries, entry_label
    names, cards = {}, {}
    for coord, obj in seen.items():
        key, nature, _pk = coord
        if isinstance(obj, str):
            names[coord] = obj
        elif nature == ELEMENT and filing_registry(key) is None:
            cards.setdefault(key, []).append((coord, obj))
        else:
            names[coord] = _label(obj)
    for rows in cards.values():
        for (coord, obj), entry in zip(rows, element_entries([obj for _coord, obj in rows])):
            names[coord] = entry_label(entry) or _label(obj)
    return names


def contents(user, pk) -> list:
    """Ce que le classeur contient et que le compte VOIT, rangé par famille : `[{family, label,
    items: [{family, nature, element_id, label, url}]}]` — les sous-classeurs à part
    (`tree`). Un élément supprimé depuis n'y paraît plus."""
    from wama.common.services.journal import family_queue_url
    from wama.common.services.sharing import instance_page
    entries = [(e.family, e.nature, e.element_id)
               for e in readable_binder(user, pk).entries.exclude(family=BINDERS)]
    seen = resolve(user, entries)
    names, families, groups = _names(seen), {}, {}
    for coord in entries:
        obj = seen.get(coord)
        if obj is None:
            continue
        key, nature, element_id = coord
        family = families.get(key) or families.setdefault(key, filing_family(key))
        group = groups.setdefault(key, {'family': key, 'label': family.label, 'items': []})
        coded = isinstance(obj, str)
        if family.registry is None:
            url = family_queue_url(key, family.model)
        else:
            url = instance_page(family.model) if coded else instance_page(obj)
        group['items'].append({
            'family': key, 'nature': nature, 'element_id': element_id,
            'label': names[coord], 'url': url})
    return sorted(groups.values(), key=lambda g: g['label'].lower())


# ── Le filtre : il restreint l'AFFICHAGE, jamais un droit ────────────────────────────────────────

def set_filter(user, pk=None, *, surface: str = '') -> dict:
    """Ne montrer que ce que contient le classeur `pk`, sous-classeurs compris — sur la file `surface`,
    ou partout sans elle. `pk` vide LÈVE ce niveau ; `SHOW_ALL` sur une file : tout y montrer, même
    quand un filtre vaut partout."""
    from wama.common.utils.user_settings import clear_user_app_settings, save_user_app_settings
    name = FILTER_PAGE + surface if surface else FILTER_EVERYWHERE
    if surface and filing_family(surface) is None:
        raise BinderRefused("Cette page ne se filtre pas par classeur.")
    if pk in (None, ''):
        clear_user_app_settings(user, SETTINGS_APP, [name])
    elif str(pk) == str(SHOW_ALL):
        if not surface:
            raise BinderRefused("« Tout afficher » se choisit sur une page.")
        save_user_app_settings(user, SETTINGS_APP, {name: SHOW_ALL})
    else:
        save_user_app_settings(user, SETTINGS_APP, {name: binder_of(user, pk).pk})
    return current_filter(user, surface)


def current_filter(user, surface: str = '') -> dict:
    """Le filtre en vigueur : `{binder, name, level: 'page' | 'everywhere', includes: [classeurs]}`,
    `{}` sans filtre. La page passe devant ; un classeur supprimé ne filtre plus rien."""
    from wama.common.utils.user_settings import get_user_app_setting
    for level, name in (('page', FILTER_PAGE + surface if surface else ''),
                        ('everywhere', FILTER_EVERYWHERE)):
        chosen = get_user_app_setting(user, SETTINGS_APP, name) if name else None
        if chosen is None:
            continue
        if chosen == SHOW_ALL:
            return {}
        row = binders_of(user).filter(pk=chosen).first()
        if row is not None:
            return {'binder': row.pk, 'name': row.name, 'level': level,
                    'includes': sorted(with_descendants(user, row.pk))}
    return {}


def queue_state(user, surface: str = '') -> dict:
    """Ce que la page d'une file montre des classeurs, en UNE lecture : l'arbre, le filtre en vigueur, et
    ce que le compte a classé de cette file (`items`, `batches` : `{clé: [classeurs]}`) — la page n'a pas
    à dire quelles cards elle montre."""
    filed = {ELEMENT: {}, BATCH: {}}
    if surface:
        for nature, element_id, binder in (BinderEntry.objects
                                           .filter(binder__in=binders_of(user), family=surface)
                                           .values_list('nature', 'element_id', 'binder_id')):
            filed[nature].setdefault(element_id, []).append(binder)
    return {'binders': tree(user), 'filter': current_filter(user, surface),
            'items': filed[ELEMENT], 'batches': filed[BATCH]}
