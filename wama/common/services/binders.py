"""
Les CLASSEURS — ranger des éléments de WAMA sans les déplacer (`WAMA_COLLABORATION §4.9`, décisions de
Fabien des 2026-12-21 et 2026-12-24). Étape 1 : les classeurs PERSONNELS.

Un classeur RANGE, un lot TRAITE. Classer n'écrit qu'un LIEN (`BinderEntry`) : l'élément reste dans sa
file ou sur sa page, il peut être dans plusieurs classeurs, l'en retirer ne le supprime pas, supprimer
le classeur non plus — et classer n'accorde aucun droit à personne.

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

logger = logging.getLogger(__name__)

#: La famille des classeurs eux-mêmes : la clé de leur registre.
BINDERS = 'binders'
ELEMENT, BATCH = BinderEntry.NATURE_ELEMENT, BinderEntry.NATURE_BATCH

#: Où le FILTRE se retient (`user_settings`) : pour tout WAMA, et pour une file (décision D6 du
#: 2026-12-17 — le plus précis gagne).
SETTINGS_APP, FILTER_EVERYWHERE, FILTER_PAGE = 'binders', 'filter', 'filter:'
#: « Tout afficher » choisi sur UNE page : il passe devant le filtre de tout WAMA.
SHOW_ALL = 0


class BinderRefused(Exception):
    """Refus MOTIVÉ — le motif est destiné à l'utilisateur ; `status` est le code HTTP de la vue."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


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


def _parents(user) -> dict:
    """`{classeur: classeur qui le contient}` — une requête."""
    mine = binders_of(user)
    return {int(child): parent for child, parent in
            BinderEntry.objects.filter(binder__in=mine, family=BINDERS)
            .values_list('element_id', 'binder_id') if child.isdigit()}


def tree(user) -> list:
    """Les classeurs du compte dans l'ordre de l'ARBRE (chacun après celui qui le contient) :
    `{pk, name, tone, kind, kind_label, icon, parent, depth, count, path}`. `count` : ce qui y est classé et que le compte voit
    encore, hors sous-classeurs — un élément supprimé n'est plus compté."""
    from .binder_kinds import FREE, kind_of
    rows = {b.pk: b for b in binders_of(user)}
    filed = [(e.binder_id, (e.family, e.nature, e.element_id)) for e in
             BinderEntry.objects.filter(binder__in=list(rows)).exclude(family=BINDERS)]
    seen = resolve(user, [coord for _binder, coord in filed])
    counts: dict = {}
    for binder, coord in filed:
        counts[binder] = counts.get(binder, 0) + (coord in seen)
    parents = {child: parent for child, parent in _parents(user).items()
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
                          'depth': depth, 'count': counts.get(pk, 0), 'path': ' › '.join(here)})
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


def create(user, name, *, parent=None, tone: str = '') -> Binder:
    """Un classeur neuf, rangé dans `parent` s'il est donné. Sans teinte choisie, la moins employée."""
    from django.db import transaction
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
            BinderEntry.objects.create(binder=holder, family=BINDERS, element_id=str(row.pk))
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


def move(user, pk, parent=None) -> Binder:
    """Ranger le classeur dans `parent`, ou à la racine : il quitte celui qui le contenait. Jamais dans
    lui-même ni dans un de ceux qu'il contient."""
    from django.db import transaction
    row = binder_of(user, pk)
    holder = binder_of(user, parent) if parent else None
    with transaction.atomic():
        # Sous VERROU des classeurs du compte : deux déplacements croisés au même instant (A dans B, B
        # dans A) passaient chacun le contrôle, et les deux sortaient de l'arbre.
        list(binders_of(user).select_for_update().order_by('pk').values_list('pk', flat=True))
        if holder is not None and holder.pk in with_descendants(user, row.pk):
            raise BinderRefused(f"« {row.name} » ne peut pas entrer dans un classeur qu'il contient.")
        BinderEntry.objects.filter(family=BINDERS, element_id=str(row.pk)).delete()
        if holder is not None:
            BinderEntry.objects.create(binder=holder, family=BINDERS, element_id=str(row.pk))
    return row


def delete(user, pk) -> dict:
    """Supprimer LE classeur : ce qu'il contenait reste où il vit, et ses sous-classeurs remontent d'un
    cran — rien d'autre que le rangement ne disparaît."""
    from django.db import transaction
    row = binder_of(user, pk)
    holder = _parents(user).get(row.pk)
    inside = [entry.element_id for entry in row.entries.filter(family=BINDERS)]
    with transaction.atomic():
        BinderEntry.objects.filter(family=BINDERS, element_id=str(row.pk)).delete()
        row.delete()
        if holder:
            BinderEntry.objects.bulk_create(
                [BinderEntry(binder_id=holder, family=BINDERS, element_id=i) for i in inside])
    return {'name': row.name, 'raised': len(inside)}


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
        return FilingFamily(key, app_identity(model._meta.app_label)['label'], model=model,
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


def file(user, pk, coords) -> dict:
    """CLASSER ces éléments : `{added, already}`. Un élément que le compte ne voit pas est refusé, et
    rien n'est classé ; un classeur se range par `move`."""
    from django.db import transaction
    binder = binder_of(user, pk)
    coords = [(str(f), n or ELEMENT, str(i)) for f, n, i in coords]
    if not coords:
        raise BinderRefused("Rien à classer.")
    if any(family == BINDERS for family, _n, _i in coords):
        raise BinderRefused("Un classeur se déplace, il ne se classe pas comme un élément.")
    seen = resolve(user, coords)
    if any(c not in seen for c in coords):
        raise BinderRefused("Élément introuvable, ou qui ne se classe pas.", status=404)
    added = 0
    with transaction.atomic():
        for family, nature, element_id in dict.fromkeys(coords):
            _row, born = BinderEntry.objects.get_or_create(
                binder=binder, family=family, nature=nature, element_id=element_id)
            added += born
    return {'added': added, 'already': len(set(coords)) - added}


def unfile(user, pk, coords) -> int:
    """RETIRER ces éléments du classeur — le lien seul part ; rend combien l'étaient."""
    binder = binder_of(user, pk)
    removed = 0
    for (family, nature), ids in _by_family(coords).items():
        if family == BINDERS:
            raise BinderRefused("Un classeur se déplace, il ne se retire pas comme un élément.")
        removed += binder.entries.filter(family=family, nature=nature, element_id__in=ids).delete()[0]
    return removed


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
               for e in binder_of(user, pk).entries.exclude(family=BINDERS)]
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
