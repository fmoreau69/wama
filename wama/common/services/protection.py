"""La PROTECTION d'un élément — ce qui vaut pour lui, d'où que cela vienne (`ROADMAP §16.4bis`).

Décisions de Fabien du 2026-12-28. Deux niveaux : « Verrouillée » — ni partage, ni sortie de WAMA, ni
lecture par Claude, sans un geste explicite — et « Données sensibles » — tout cela, et aucun modèle au-delà
d'un hébergement SOUVERAIN. Elle ne se règle pas dans le compte : elle s'ajoute à lui, le plus strict gagne.

LA RÈGLE, lue à chaque fois et jamais recopiée d'un élément à l'autre :
  • ce qui CONTIENT un élément le protège : son lot, un classeur, un projet — on ne la lève que là ;
  • ce dont un élément est TIRÉ le protège (`LineageLink` : copie, version, piste, « Envoyer vers », asset,
    document du RAG, souvenir) — elle se lève pour LUI, par le propriétaire de la source, quand le
    traitement a retiré ce qui était sensible ;
  • la plus stricte gagne.
Sortir d'un contenant ne lève rien : la protection reste alors sur l'élément (`keep_on_leaving`), et lever
est toujours un geste nommé. Une source supprimée protège encore ce qu'on en a tiré.

Ce que chaque famille OFFRE se déclare : les deux niveaux pour ce qui porte des données (cards, lots, médias,
et les familles dont le registre le dit, `Registry.protection`), le verrou seul pour un savoir-faire.
"""
from __future__ import annotations

import logging
from functools import lru_cache

from wama.common.utils.request_memo import memo_per_page

logger = logging.getLogger(__name__)

LOCKED, SENSITIVE = 'locked', 'sensitive'
RANK = {'': 0, LOCKED: 1, SENSITIVE: 2}
LABELS = {LOCKED: 'Verrouillée', SENSITIVE: 'Données sensibles'}
MEANS = {
    LOCKED: "ni partage, ni sortie de WAMA, ni lecture par Claude sans votre accord",
    SENSITIVE: "comme « Verrouillée », et aucun modèle au-delà d'un hébergement souverain",
}

#: Combien de générations d'une filiation on remonte (une boucle de données s'arrête là).
MAX_DEPTH = 16


class ProtectionRefused(Exception):
    """Un geste que la protection n'admet pas — le message est la phrase à montrer."""

    def __init__(self, message, status: int = 403):
        super().__init__(message)
        self.status = status


# ── Ce que chaque famille offre ─────────────────────────────────────────────────────────────────

@lru_cache(maxsize=None)
def _surfaces_of(model) -> tuple:
    """Les surfaces de file dont `model` est l'élément ou le lot : `((surface, nature), …)`."""
    from wama.common.models import BinderEntry
    from wama.common.utils.batch_common import batch_model_for
    from wama.common.utils.preview_registry import PreviewRegistry
    found = []
    for key in PreviewRegistry.list_registered():
        element = PreviewRegistry.get_model(key)
        if element is model:
            found.append((key, BinderEntry.NATURE_ELEMENT))
        elif element is not None and batch_model_for(element) is model:
            found.append((key, BinderEntry.NATURE_BATCH))
    return tuple(found)


@lru_cache(maxsize=None)
def _family_levels() -> dict:
    """`{label du modèle: niveaux}` des familles de registre qui DÉCLARENT une protection."""
    from wama.common.registries import REGISTRIES
    return {r.owner_model: r.protection for r in REGISTRIES.values() if r.protection}


def offered_levels(obj) -> tuple:
    """Les niveaux que `obj` (une ligne, ou un modèle) peut porter ; vide : il ne se protège pas."""
    from wama.common.models import Project
    model = obj if isinstance(obj, type) else type(obj)
    if model is Project or _surfaces_of(model):
        return (LOCKED, SENSITIVE)
    if isinstance(obj, type):
        return _family_levels().get(model._meta.label, ())
    from wama.common.registries import family_of
    family = family_of(obj)
    return family.protection if family is not None else ()


# ── Lire ────────────────────────────────────────────────────────────────────────────────────────

def _key(obj) -> tuple:
    from wama.common.services.process_runs import address
    return tuple(address(obj).values())


def _id(key) -> str:
    return ':'.join(key)


def _by_type(keys) -> dict:
    grouped: dict = {}
    for app, object_type, object_id in keys:
        grouped.setdefault((app, object_type), set()).add(object_id)
    return grouped


def _q(keys, prefix=''):
    from django.db.models import Q
    where = Q(pk__in=[])
    for (app, object_type), ids in _by_type(keys).items():
        where |= Q(**{f'{prefix}app': app, f'{prefix}object_type': object_type,
                      f'{prefix}object_id__in': sorted(ids)})
    return where


def _load(keys) -> dict:
    """`{clé: instance}` des éléments encore vivants — une lecture par modèle."""
    from django.apps import apps
    found = {}
    for (app, object_type), ids in _by_type(keys).items():
        try:
            model = apps.get_model(app, object_type)
            rows = model._default_manager.filter(pk__in=ids)
            found.update({(app, object_type, str(row.pk)): row for row in rows})
        except (LookupError, ValueError):                     # une jumelle retirée, une clé illisible
            continue
    return found


#: Les souvenirs d'avant la marche D12 nomment leur discussion autrement que l'adresse commune.
SOURCE_ALIASES = {('assistant', 'conversation'): ('common', 'Conversation')}


def _memory_source(app, object_type, object_id) -> tuple:
    return (*SOURCE_ALIASES.get((app, object_type), (app, object_type)), str(object_id))


def _account(path) -> str:
    """Le compte dont le dossier range un fichier de `media/`, ou ''."""
    parts = str(path).split('/')
    return parts[1] if parts[0] == 'users' and len(parts) > 2 else ''


def _home(path) -> tuple:
    """`(compte, app)` du dossier qui range un fichier de `media/` (`media_paths.app_media_dir`)."""
    parts = str(path).split('/')
    return (parts[1], parts[2]) if parts[0] == 'users' and len(parts) > 3 else ('', '')


def _homes_of(paths) -> dict:
    """`{chemin: [éléments]}` — à QUI est un fichier : aux assets qui le portent, et à la card chez qui il est
    rangé — celle dont il est le résultat, sinon la plus ancienne quand plusieurs y pointent. Une card qui s'en
    sert ailleurs (la copie d'un destinataire) ne protège pas l'original : elle n'est pas chez elle dans ce dossier."""
    from wama.common.models import owner_id_of
    from wama.common.utils.file_references import _rows_listing, card_files, file_field_models, path_list_fields
    from wama.media_library.models import UserAsset
    found: dict = {}
    if not paths:
        return found
    for asset in UserAsset.objects.filter(file__in=sorted(paths)):
        found.setdefault(asset.file.name, []).append(asset)
    by_app: dict = {}
    for path in paths:
        owner, app = _home(path)
        if app:
            by_app.setdefault(app, set()).add(path)
    cards: dict = {}
    for model, fields in file_field_models():
        wanted = by_app.get(model._meta.app_label)
        if not wanted or model is UserAsset or not offered_levels(model):
            continue
        for field in fields:
            for card in model._default_manager.filter(**{f'{field.name}__in': sorted(wanted)}):
                cards.setdefault(getattr(card, field.name).name, []).append(card)
    for app, wanted in by_app.items():
        listed = [(m, name) for m, name in path_list_fields() if m._meta.app_label == app and offered_levels(m)]
        hits = [(model, pk, value) for model, _n, pk, value, _i in _rows_listing(wanted, fields=listed)] if listed else ()
        for card in _load({(model._meta.app_label, model._meta.object_name, str(pk)) for model, pk, _v in hits}).values():
            for path in wanted & {p for _f, p in card_files(card)}:
                cards.setdefault(path, []).append(card)
    for path, carriers in cards.items():
        own = {_key(card): card for card in carriers if str(owner_id_of(card)) == _home(path)[0]}
        if own:
            made = _maker(path, list(own.values())) if len(own) > 1 else None
            found.setdefault(path, []).append(made or min(own.values(), key=lambda c: (
                str(getattr(c, 'created_at', '') or ''), str(c.pk))))
    return found


def _maker(path, carriers):
    """Celle de ces cards dont `path` est le résultat, si une seule l'est : une card plus ancienne a pu le prendre
    pour entrée depuis."""
    from wama.common.utils.provenance import is_own_result
    makers = [card for card in carriers if is_own_result(card, path)]
    return makers[0] if len(makers) == 1 else None


class _Graph:
    """Ce qui protège des éléments : leurs contenants et leurs sources, remontés d'un bloc.

    `marked` : les tables où il existe au moins une marque. Un contenant ou un fichier n'est cherché que si
    quelque chose pourrait y être marqué : une file sans protection coûte une requête."""

    def __init__(self, marked):
        self.marked = marked
        self.objects: dict = {}                              # clé -> instance vivante
        self.holders: dict = {}                              # clé -> contenants (clés)
        self.sources: dict = {}                              # clé, ou chemin -> sources (clés, chemins)
        self.rows: dict = {}                                 # clé -> ElementProtection
        self.found: dict = {}                                # clé, ou chemin -> {qui porte la marque: niveau}

    def grow(self, objects, paths=()):
        self.objects.update({_key(obj): obj for obj in objects})
        keys, waiting = set(self.objects), {str(p) for p in paths if p}
        done_keys, done_paths = set(), set()
        for _depth in range(MAX_DEPTH):
            keys -= done_keys
            waiting -= done_paths
            if not keys and not waiting:
                break
            done_keys |= keys
            done_paths |= waiting
            self.objects.update(_load({k for k in keys if k not in self.objects}))
            alive = [self.objects[k] for k in keys if k in self.objects]
            self._contain(alive)
            self._descend(keys, waiting, alive)
            reached = [node for start in (*keys, *waiting)
                       for node in (*self.holders.get(start, ()), *self.sources.get(start, ()))]
            keys = {n for n in reached if isinstance(n, tuple)}
            waiting = {n for n in reached if isinstance(n, str)}
        from wama.common.models import ElementProtection
        for row in ElementProtection.objects.filter(_q(done_keys)):
            self.rows[(row.app, row.object_type, row.object_id)] = row
        return self._settle(done_keys | done_paths)

    def _settle(self, nodes):
        """Fait descendre chaque marque jusqu'à ce que plus rien ne change : une boucle de données (une card
        tirée d'une card qui en est tirée) s'y arrête d'elle-même, quel que soit l'élément lu en premier."""
        lifted = {node: dict(row.lifted or {}) for node, row in self.rows.items()}
        self.found = {node: {node: self.rows[node].level} if node in self.rows and self.rows[node].level else {}
                      for node in nodes}
        moving = True
        while moving:
            moving = False
            for node in nodes:
                mine, away = self.found[node], lifted.get(node, {})
                for source in self.sources.get(node, ()):
                    for key, level in self.found.get(source, {}).items():
                        if key not in mine and RANK[level] > RANK[away.get(_id(key), '')]:
                            mine[key] = level
                            moving = True
                for holder in self.holders.get(node, ()):
                    for key, level in self.found.get(holder, {}).items():
                        if key not in mine:
                            mine[key] = level
                            moving = True
        return self

    # Ce qui CONTIENT : le lot, le classeur, le projet.
    def _contain(self, objects):
        self._lots(objects)
        if ('common', 'Binder') in self.marked or ('common', 'Project') in self.marked:
            self._binders(objects)
        if ('common', 'Project') in self.marked:
            self._projects(objects)

    def _hold(self, obj, holder):
        self.objects.setdefault(_key(holder), holder)
        self.holders.setdefault(_key(obj), set()).add(_key(holder))

    def _lots(self, objects):
        from wama.common.models import BinderEntry
        from wama.common.utils.batch_common import batch_of, prefetch_batches
        cards = [obj for obj in objects
                 if any(nature == BinderEntry.NATURE_ELEMENT for _s, nature in _surfaces_of(type(obj)))]
        prefetch_batches(cards)
        for card in cards:
            lot = batch_of(card)
            if lot is not None:
                self._hold(card, lot)

    def _binders(self, objects):
        from django.db.models import Q

        from wama.common.models import BinderEntry, owner_id_of
        from wama.common.utils.scoping import can_view
        wanted: dict = {}
        for obj in objects:
            for family, nature in _filing_families(obj):
                wanted.setdefault((family, nature), {})[str(obj.pk)] = obj
        where = Q(pk__in=[])
        for (family, nature), held in wanted.items():
            where |= Q(family=family, nature=nature, element_id__in=list(held))
        owners: dict = {}
        for entry in BinderEntry.objects.filter(where).select_related('binder'):
            obj = wanted[(entry.family, entry.nature)][entry.element_id]
            owner = owner_id_of(obj)
            # Classer l'élément d'un autre ne le protège pas chez lui : il faut que son propriétaire
            # soit celui du classeur, ou le voie. Un élément du SYSTÈME n'en a pas : rien ne le protège ainsi pour tous.
            if entry.binder.user_id != owner:
                if owner not in owners:
                    from django.contrib.auth import get_user_model
                    owners[owner] = get_user_model().objects.filter(pk=owner).first()
                if owners[owner] is None or not can_view(entry.binder, owners[owner]):
                    continue
            self._hold(obj, entry.binder)

    def _projects(self, objects):
        from wama.common.models import Binder, Project, ScopedVisibility
        by_id, by_code = {}, {}
        for obj in objects:
            if getattr(obj, 'visibility', '') == ScopedVisibility.VIS_PROJECT:
                if getattr(obj, 'scope_project_id', None):
                    by_id.setdefault(obj.scope_project_id, []).append(obj)
                elif isinstance(getattr(obj, 'scope_project', None), str) and obj.scope_project:
                    by_code.setdefault(obj.scope_project, []).append(obj)      # un manifeste
            if isinstance(obj, Binder) and obj.kind == 'project' and obj.subject:
                by_code.setdefault(obj.subject, []).append(obj)
        if not by_id and not by_code:
            return
        from django.db.models import Q
        for project in Project.objects.filter(Q(pk__in=list(by_id)) | Q(code__in=list(by_code))):
            for obj in (*by_id.get(project.pk, ()), *by_code.get(project.code, ())):
                self._hold(obj, project)

    # Ce dont il est TIRÉ : les liens, les fichiers qu'il porte et à qui ils sont, la source d'un souvenir.
    def _descend(self, keys, paths, alive):
        from django.db.models import Q

        from wama.common.models import LineageLink, MemoryItem
        from wama.common.utils.file_references import card_files
        where = _q(keys, 'derived_')
        if paths:
            where |= Q(derived_path__in=sorted(paths))
        for link in LineageLink.objects.filter(where):
            start = ((link.derived_app, link.derived_object_type, link.derived_object_id)
                     if link.derived_object_id else link.derived_path)
            source = ((link.source_app, link.source_object_type, link.source_object_id)
                      if link.source_object_id else link.source_path)
            if source and source != start:
                self.sources.setdefault(start, set()).add(source)
        for path, carriers in _homes_of(paths).items():
            for carrier in carriers:
                self.objects.setdefault(_key(carrier), carrier)
                self.sources.setdefault(path, set()).add(_key(carrier))
        for obj in alive:
            if isinstance(obj, MemoryItem) and obj.source_object_id:
                self.sources.setdefault(_key(obj), set()).add(
                    _memory_source(obj.source_app, obj.source_object_type, obj.source_object_id))
            # Une seconde card sur le même fichier ne porte aucun lien : c'est le fichier qui la relie.
            if offered_levels(type(obj)):
                self.sources.setdefault(_key(obj), set()).update(path for _f, path in card_files(obj))

    def of(self, node) -> dict:
        """`{clé qui porte la marque: niveau}` — tout ce qui protège `node`."""
        return dict(self.found.get(node, {}))

    def held(self, node, models=()) -> dict:
        """La part de `of` qui vient de ses CONTENANTS (de ceux de ces `models` ou de ces contenants-là, s'il y en a)."""
        found: dict = {}
        wanted = {(model._meta.app_label, model._meta.object_name) if isinstance(model, type) else _key(model)
                  for model in models}
        for holder in self.holders.get(node, ()):
            if wanted and holder[:2] not in wanted and holder not in wanted:
                continue
            found.update(self.of(holder))
        found.pop(node, None)
        return found


@lru_cache(maxsize=None)
def _registry_families(label) -> tuple:
    from wama.common.registries import REGISTRIES
    return tuple(r.key for r in REGISTRIES.values() if r.share_modes and r.owner_model == label)


def _filing_families(obj) -> list:
    """Sous quelles familles `obj` se classe dans un classeur (`BinderEntry.family`, `nature`)."""
    from wama.common.models import BinderEntry
    return [*_surfaces_of(type(obj)),
            *((key, BinderEntry.NATURE_ELEMENT) for key in _registry_families(type(obj)._meta.label))]


@memo_per_page
def _marked() -> set:
    from wama.common.models import ElementProtection
    return set(ElementProtection.objects.exclude(level='').order_by()
               .values_list('app', 'object_type').distinct())


def any_marked() -> bool:
    """Une protection est-elle posée quelque part dans WAMA ? Sans elle, rien d'autre n'est à lire."""
    return bool(_marked())


def _graph(objects, paths=()):
    marked = _marked()
    return _Graph(marked).grow(objects, paths) if marked else None


def strictest(levels) -> str:
    return max(levels, key=lambda level: RANK.get(level, 0), default='')


def levels_of(items) -> dict:
    """`{pk (texte): niveau}` des éléments PROTÉGÉS parmi `items` (d'un même modèle) — un nombre de
    requêtes qui ne grandit pas avec eux ; aucune marque dans WAMA : une seule."""
    items = [item for item in items or () if getattr(item, 'pk', None) is not None]
    graph = _graph(items) if items else None
    if graph is None:
        return {}
    levels = {str(item.pk): strictest(graph.of(_key(item)).values()) for item in items}
    return {pk: level for pk, level in levels.items() if level}


def level_of(item) -> str:
    """Le niveau qui VAUT pour `item` : '' , `locked` ou `sensitive`."""
    if item is None or getattr(item, 'pk', None) is None:
        return ''
    return levels_of([item]).get(str(item.pk), '')


def strictest_of(items) -> str:
    """Le niveau le plus strict parmi des éléments de tous modèles."""
    items = [item for item in items or () if getattr(item, 'pk', None) is not None]
    graph = _graph(items) if items else None
    return strictest(strictest(graph.of(_key(item)).values()) for item in items) if graph else ''


def protected_elements(items) -> list:
    """`[(élément, niveau)]` — ceux de `items`, de tous modèles, qu'une protection couvre."""
    items = [item for item in items or () if getattr(item, 'pk', None) is not None]
    graph = _graph(items) if items else None
    if graph is None:
        return []
    levels = [(item, strictest(graph.of(_key(item)).values())) for item in items]
    return [(item, level) for item, level in levels if level]


def _as_filed(path) -> str:
    """Un chemin relatif à `media/` tel que la base l'écrit : sans détour (`a/../a`, `//`), et dans la casse du
    disque — un disque Windows ouvre le même fichier sous toutes ses graphies."""
    import os
    import posixpath

    from django.conf import settings
    path = posixpath.normpath(str(path).replace('\\', '/')).lstrip('/')
    here, parts = str(settings.MEDIA_ROOT), []
    if path.startswith('..') or not os.path.exists(os.path.join(here, path)):
        return path
    for part in path.split('/'):
        try:
            names = os.listdir(here)
        except OSError:
            return path
        part = part if part in names else next((n for n in names if n.lower() == part.lower()), part)
        parts.append(part)
        here = os.path.join(here, part)
    return '/'.join(parts)


def level_of_path(path) -> str:
    """Le niveau d'un FICHIER de `media/` : celui de l'élément qui le porte, ou dont il est sorti. La card d'un
    AUTRE compte qui s'en sert ne le protège pas chez son propriétaire, qui n'y pourrait rien."""
    marked = _marked()
    if not path or not marked:
        return ''
    from wama.common.models import owner_id_of
    from wama.common.utils.file_references import direct_references, relative_to_media
    path = _as_filed(relative_to_media(path) or str(path))
    keys = {(*ref['label'].split('.', 1), str(ref['pk'])) for ref in direct_references(path)}
    carriers = [obj for obj in _load(keys).values() if _account(path) and str(owner_id_of(obj)) == _account(path)]
    graph = _Graph(marked).grow(carriers, [path])
    return strictest([*graph.of(path).values(),
                      *(level for obj in carriers for level in graph.of(_key(obj)).values())])


def levels_of_paths(paths, chunk=500) -> dict:
    """`{chemin: niveau}` des fichiers protégés de `paths`, par ce dont ils sont tirés."""
    paths, marked, found = sorted(set(paths)), _marked(), {}
    for start in range(0, len(paths) if marked else 0, chunk):
        part = paths[start:start + chunk]
        graph = _Graph(marked).grow([], part)
        found.update({path: level for path in part if (level := strictest(graph.of(path).values()))})
    return found


def named_element(app, object_type, object_id):
    """L'élément désigné comme une notification le fait (app, nom de classe, clé), ou None."""
    if not object_id or not object_type:
        return None
    return next((row for label in dict.fromkeys((app, 'common', 'media_library')) if label
                 for row in _load({(label, object_type, str(object_id))}).values()), None)


def level_of_named(app, object_type, object_id) -> str:
    return level_of(named_element(app, object_type, object_id)) if _marked() else ''


def holds_others(obj) -> bool:
    """`obj` est un CONTENANT (un lot, un classeur, un projet), pas une donnée."""
    from wama.common.models import Binder, BinderEntry, Project
    return isinstance(obj, (Binder, Project)) or any(
        nature == BinderEntry.NATURE_BATCH for _surface, nature in _surfaces_of(type(obj)))


def elements_of(user, coords) -> dict:
    """`{(famille, nature, clé): objet}` — ce que le compte VOIT parmi ces coordonnées et qui se protège : les
    familles classables (`binders.resolve`), un classeur, un projet, un média de la médiathèque."""
    from wama.common.models import Binder, BinderEntry, Project
    from wama.common.services.binders import BINDERS, FilingFamily, resolve
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.common.utils.scoping import listable_by
    coords = [(str(f), n or BinderEntry.NATURE_ELEMENT, str(i)) for f, n, i in coords]
    found = resolve(user, coords)
    for family in {f for f, n, _i in coords if n == BinderEntry.NATURE_ELEMENT}:
        ids = [i for f, n, i in coords if f == family and n == BinderEntry.NATURE_ELEMENT and (f, n, i) not in found]
        keys = [i for i in ids if i.isdigit()]
        if family == 'projects':
            from django.db.models import Q

            from wama.accounts.permissions import is_admin_tier
            seen = Q(owner_id=user.pk) | Q(lead_id=user.pk) | Q(memberships__user_id=user.pk)
            if is_admin_tier(user):                 # leurs comptes n'existent plus : un administrateur reprend la main
                seen |= Q(owner=None, lead=None)
            rows = {str(p.pk): p for p in Project.objects.filter(seen, pk__in=keys).distinct()}
        elif family == BINDERS:
            rows = {str(b.pk): b for b in listable_by(Binder.objects.filter(pk__in=keys), user)}
        elif ids and family in PreviewRegistry.list_registered():
            rows = FilingFamily(family, family, model=PreviewRegistry.get_model(family)).visible(
                user, BinderEntry.NATURE_ELEMENT, ids)
        else:
            continue
        found.update({(family, BinderEntry.NATURE_ELEMENT, i): row for i, row in rows.items()})
    return {coord: obj for coord, obj in found.items() if not isinstance(obj, str) and offered_levels(obj)}


# ── Dire ────────────────────────────────────────────────────────────────────────────────────────

def _named(obj, key, user) -> str:
    from wama.common.models import Binder, Project, owner_id_of
    if obj is None:
        return 'un élément supprimé'
    if owner_id_of(obj) not in (None, getattr(user, 'pk', None)):
        return "un élément d'un autre compte"
    if isinstance(obj, Binder):
        return f'votre classeur « {obj.name} »'
    if isinstance(obj, Project):
        return f'le projet « {obj.name} »'
    from wama.common.services.access_requests import _label
    return _label(obj)


READING_LIST_ASKED = 'protected_files:asked'

#: Comment un élément protégé se nomme HORS de WAMA (un courriel, un canal de discussion).
UNNAMED = 'un élément protégé'


DECIDED_IN_WAMA = ("un élément protégé se partage, se cède ou se libère dans WAMA, où la personne le confirme : un programme "
                   "extérieur ne le décide pas")


def told_of(objects) -> str:
    """Ce qu'on DIT de la protection d'un ensemble qu'on va partager ou céder (le premier est ce que le geste
    vise), ou '' : « cet élément est protégé (« Verrouillée ») »."""
    objects = list(objects)
    held = protected_elements(objects)
    if not held:
        return ''
    label = LABELS[strictest(level for _item, level in held)]
    if any(item is objects[0] for item, _level in held):
        return f'cet élément est protégé (« {label} »)'
    return f"{len(held)} élément{'s' if len(held) > 1 else ''} de cet ensemble {'sont protégés' if len(held) > 1 else 'est protégé'} (« {label} »)"


def held_by_another(user, objects) -> str:
    """Pourquoi `user` ne peut ni partager ni céder ces éléments, ou '' : l'un d'eux est TIRÉ d'un élément
    protégé dont il n'est pas le propriétaire. Copier la card verrouillée d'un autre n'en donne pas le droit."""
    objects = list(objects)
    graph = _graph(objects) if objects else None
    if graph is None:
        return ''
    for obj in objects:
        key = _key(obj)
        for mark in set(graph.of(key)) - set(graph.held(key)) - {key}:
            if not _may_lift(user, graph, mark):
                return ("cet élément est tiré d'un élément protégé qui n'est pas à vous : seul son propriétaire "
                        "peut le partager, ou lever sa protection")
    return ''


def held_back(objects, through) -> set:
    """Les clés `(label, pk)` de ceux de `objects` qu'un partage de `through` (un classeur) ne peut pas EMPORTER :
    protégés par autre chose que lui. Ce que lui seul protège suit : son partage a déjà nommé le verrou."""
    objects = list(objects)
    graph = _graph(objects) if objects else None
    if graph is None:
        return set()
    mine = _key(through)
    return {(obj._meta.label, obj.pk) for obj in objects if set(graph.of(_key(obj))) - {mine}}


def describe(item, user) -> dict:
    """Ce que la page, le volet et l'assistant DISENT de la protection de `item`, pour `user` :
    `{level, label, own, from: [{name, level, holds}], offered, can_set, ask}` — `holds` : elle vient d'un
    CONTENANT, et ne se lève que là ; `ask` : ce qu'un autre en tient, à lui demander (`protection_requests`)."""
    from wama.common.models import owner_id_of
    from wama.common.services.protection_requests import offer
    graph, key = _graph([item]), _key(item)
    found = graph.of(key) if graph is not None else {}
    held = graph.held(key) if graph is not None else {}
    level = strictest(found.values())
    return {
        'level': level, 'label': LABELS.get(level, ''), 'means': MEANS.get(level, ''),
        'own': found.get(key, ''),
        'from': [{'name': _named(graph.objects.get(k), k, user), 'level': lv, 'label': LABELS[lv],
                  'holds': k in held} for k, lv in sorted(found.items()) if k != key],
        'offered': [{'level': lv, 'label': LABELS[lv], 'means': MEANS[lv]} for lv in offered_levels(item)],
        'can_set': _may_set(user, item, owner_id_of(item)),
        'ask': offer(item, user, graph),
    }


# ── Poser, lever ────────────────────────────────────────────────────────────────────────────────

def _may_set(user, item, owner_id) -> bool:
    from wama.common.models import Project
    pk = getattr(user, 'pk', None)
    if pk is None or not offered_levels(item):
        return False
    return owner_id == pk or (isinstance(item, Project) and item.lead_id == pk)


def set_level(user, item, level: str) -> dict:
    """Pose `level` sur `item` ('' : ne plus le protéger) et rend `describe`. Son propriétaire seul.

    Plus bas que ce qui le CONTIENT : refusé, cela se lève sur le contenant. Plus bas que ce dont il est
    TIRÉ : levé pour lui, si toutes ces sources sont à `user`."""
    from django.db import transaction

    from wama.common.models import ElementProtection, owner_id_of
    from wama.common.services.protection_context import a_person_decides
    level = level or ''
    if level not in RANK:
        raise ProtectionRefused(f"Niveau de protection inconnu : {level}.", status=400)
    if level and level not in offered_levels(item):
        raise ProtectionRefused(f"« {LABELS[level]} » ne s'applique pas à cet élément.", status=400)
    if not _may_set(user, item, owner_id_of(item)):
        raise ProtectionRefused("Seul le propriétaire d'un élément règle sa protection.")
    key = _key(item)
    with transaction.atomic():
        row, _born = ElementProtection.objects.select_for_update().get_or_create(
            app=key[0], object_type=key[1], object_id=key[2])
        lifted = dict(row.lifted or {})
        graph = _graph([item])
        if graph is not None:
            above = {k: lv for k, lv in graph.of(key).items() if k != key and RANK[lv] > RANK[level]}
            held = graph.held(key)
            if RANK[strictest(graph.of(key).values())] > RANK[level] and not a_person_decides():
                raise ProtectionRefused(DECIDED_IN_WAMA[0].upper() + DECIDED_IN_WAMA[1:] + '.')
            for source, given in above.items():
                name = _named(graph.objects.get(source), source, user)
                if source in held:
                    raise ProtectionRefused(
                        f"Cet élément est protégé par ce qui le contient ({name}) : levez la protection "
                        "là, ou sortez-en l'élément puis levez-la ici.", status=409)
                if not _may_lift(user, graph, source):
                    raise ProtectionRefused(
                        f"Cet élément est tiré d'un autre, protégé ({name}) : seul son propriétaire peut "
                        "lever cette protection — « Demander à la lever », dans « Protection ».")
                lifted[_id(source)] = given
        if level or lifted:
            row.level, row.lifted, row.set_by = level, lifted, user
            row.save()
        else:
            row.delete()
    settle_requests()
    logger.info('[protection] %s -> %s par %s', _id(key), level or 'aucune', getattr(user, 'pk', None))
    transaction.on_commit(_refresh_reading_list, robust=True)
    return describe(item, user)


def _refresh_reading_list():
    """Une demande à la fois : la tâche qui part lira toute la base (`tasks.write_protected_files_task`)."""
    from django.core.cache import cache

    from wama.common.tasks import write_protected_files_task
    if cache.add(READING_LIST_ASKED, 1, 60):
        write_protected_files_task.delay()


def settle_requests() -> None:
    """Une protection vient de changer : une fois le geste acquis, les demandes qu'il a réglées se ferment. Un seul
    balayage pour une sélection entière, hors de sa transaction : il ne peut ni la retenir ni l'annuler."""
    from django.db import connection, transaction

    from wama.common.services.protection_requests import close_settled
    if not any(entry[1] is close_settled for entry in connection.run_on_commit):
        transaction.on_commit(close_settled, robust=True)


def _may_lift(user, graph, source) -> bool:
    from wama.common.models import owner_id_of
    obj = graph.objects.get(source)
    if obj is not None:
        return _may_set(user, obj, owner_id_of(obj))
    return graph.rows[source].set_by_id == user.pk            # la source n'est plus là : qui l'a marquée


def tie(derived, relation, user=None, gesture='') -> int:
    """`derived` a été fait de ce que le travail en cours a lu de protégé : des liens de filiation le disent, et
    la protection le suit. Rend leur nombre."""
    from wama.common.services import lineage
    from wama.common.services.protection_context import bearers
    own, written = _key(derived), 0
    held = bearers()
    alive = _load({node for node in held if isinstance(node, tuple) and node != own})
    for node in held:
        if isinstance(node, str) or node in alive:
            lineage.record(derived, relation=relation, user=user, gesture=gesture,
                           **({'path': node} if isinstance(node, str) else {'source': alive[node]}))
            written += 1
    return written


# ── La garder quand l'élément quitte ce qui le protégeait ───────────────────────────────────────

def _write_own(item, level, set_by_id):
    from django.db import transaction

    from wama.common.models import ElementProtection
    key = _key(item)
    with transaction.atomic():
        row, _born = ElementProtection.objects.select_for_update().get_or_create(
            app=key[0], object_type=key[1], object_id=key[2], defaults={'set_by_id': set_by_id})
        if RANK[level] > RANK[row.level]:
            row.level, row.set_by_id = level, set_by_id
            row.save()


def keep_on_leaving(items, *holders) -> int:
    """Ces éléments vont QUITTER un contenant ou disparaître : la protection qu'ils en tenaient se pose sur
    eux. À appeler AVANT le geste. `holders` : les modèles des contenants quittés (un lot, `Binder`, `Project`), ou
    CE contenant quand l'élément reste dans d'autres ; sans eux, tous. Rend combien l'ont gardée."""
    items = [item for item in items or () if getattr(item, 'pk', None) is not None]
    graph = _graph(items) if items else None
    kept = 0
    for item in items if graph is not None else ():
        held = graph.held(_key(item), holders)
        level = strictest(held.values())
        if not level:
            continue
        marker = next(k for k, lv in held.items() if lv == level)
        offered = offered_levels(item)
        if not offered:
            continue
        _write_own(item, level if level in offered else offered[-1], graph.rows[marker].set_by_id)
        kept += 1
    return kept


def _contents(holder) -> list:
    """Les éléments qu'un contenant (lot, classeur, projet) tient lui-même."""
    from django.apps import apps

    from wama.common.models import Binder, BinderEntry, Project, ScopedVisibility
    from wama.common.utils.batch_common import batch_elements
    from wama.common.utils.preview_registry import PreviewRegistry
    if isinstance(holder, Project):
        found = []
        for model in apps.get_models():
            names = {field.name for field in model._meta.concrete_fields}
            if {'visibility', 'scope_project'} <= names and offered_levels(model):
                field = model._meta.get_field('scope_project')
                found += model._default_manager.filter(
                    visibility=ScopedVisibility.VIS_PROJECT,
                    scope_project=holder if field.is_relation else holder.code)
        return found + list(Binder.objects.filter(kind='project', subject=holder.code))
    if isinstance(holder, Binder):
        from wama.common.services.binders import BINDERS, filing_family
        by_family: dict = {}
        for entry in holder.entries.all():
            by_family.setdefault((entry.family, entry.nature), []).append(entry.element_id)
        found = []
        for (key, nature), ids in by_family.items():
            family = filing_family(key) if key != BINDERS else None
            model = (Binder if key == BINDERS else None if family is None else
                     family.batch_model if nature == BinderEntry.NATURE_BATCH else family.model)
            if model is not None:
                found += _load((model._meta.app_label, model._meta.object_name, i) for i in ids).values()
        return found
    return [obj for surface, nature in _surfaces_of(type(holder)) if nature == BinderEntry.NATURE_BATCH
            for obj in batch_elements(holder, PreviewRegistry.get_model(surface))]


def _at_removal(sender, instance, **kwargs):
    """Un élément protégé disparaît : ce qu'il contenait garde sa protection, et ce qu'on a tiré de lui
    aussi — y compris quand c'est son lot ou son classeur qui le protégeait."""
    if not offered_levels(sender) or not _marked():
        return
    keep_on_leaving(_contents(instance))
    _keep_for_what_was_drawn(instance)


def _keep_for_what_was_drawn(instance):
    """L'élément emporte ses propres liens (`lineage.forget`) : ce qui le protégeait s'écrit sur SA marque,
    qui lui survit — ce qu'on en a tiré la lit encore, et la lève qui pouvait la lever."""
    from wama.common.models import ElementProtection, LineageLink, owner_id_of
    from wama.common.services import lineage
    from wama.common.utils.file_references import card_files, direct_references
    graph, key = _graph([instance]), _key(instance)
    found = graph.of(key)
    level = strictest(found.values())
    if not level:
        return
    above = {k: lv for k, lv in found.items() if k != key}
    if above:
        source = next((k for k, lv in found.items() if lv == level and k != key), None)
        if source is not None and RANK[level] > RANK[found.get(key, '')]:
            obj = graph.objects.get(source)
            owner = owner_id_of(obj) if obj is not None else None
            _write_own(instance, level, owner or graph.rows[source].set_by_id)
        # Ce qui avait déjà été levé pour un résultat le reste.
        for row in ElementProtection.objects.filter(lifted__has_key=_id(next(iter(above)))):
            if (RANK[found.get(key, '')] <= RANK[row.lifted.get(_id(key), '')]
                    and all(RANK[lv] <= RANK[row.lifted.get(_id(k), '')] for k, lv in above.items())):
                row.lifted = {**row.lifted, _id(key): level}
                row.save(update_fields=['lifted', 'updated_at'])
    # Ce qui est né d'un de ses fichiers, ou s'en sert, ne le nomme que par ce fichier, qui part avec lui.
    mine = {path for _field, path in card_files(instance)}
    held = [path for path, carriers in _homes_of(mine).items() if key in map(_key, carriers)]
    links = list(LineageLink.objects.filter(source_path__in=held, source_object_id=''))
    users = {(li.derived_app, li.derived_object_type, li.derived_object_id) for li in links if li.derived_object_id}
    users |= {(*ref['label'].split('.', 1), str(ref['pk'])) for path in held for ref in direct_references(path)}
    said = {'relation': LineageLink.RELATION_INPUT, 'source': instance, 'gesture': 'protection.source_removed'}
    for obj in _load(users - {key}).values():
        if offered_levels(type(obj)):
            lineage.record(obj, **said)
    for path in {li.derived_path for li in links if li.derived_path}:
        lineage.record(None, derived_path=path, **said)


def keep_replaced(derived, paths) -> None:
    """`derived` change d'entrée : ce qu'elle a DÉJÀ rendu vient encore de celle d'avant. Une card sans résultat
    ne garde rien."""
    if not paths or not _marked() or not offered_levels(derived) or not _has_results(derived):
        return
    from wama.common.models import LineageLink
    app, object_type, object_id = _key(derived)
    graph = _graph([], paths)
    for source in {node for path in paths for node in graph.of(path)} - {_key(derived)}:
        LineageLink.objects.get_or_create(
            source_app=source[0], source_object_type=source[1], source_object_id=source[2], source_path='',
            derived_app=app, derived_object_type=object_type, derived_object_id=object_id, derived_path='',
            relation=LineageLink.RELATION_INPUT, defaults={'gesture': 'protection.source_replaced'})


def _has_results(card) -> bool:
    from wama.common.services.send_to import sorties_de
    from wama.common.utils.detail_registry import DetailRegistry
    surface = DetailRegistry.surface_of(type(card))
    return bool(getattr(card, 'kept_outputs', None) or (surface and sorties_de(surface, card)))


def copy_lifts(source, copy) -> None:
    """La copie d'un élément libéré d'une protection héritée l'est aussi : c'est la même donnée."""
    from wama.common.models import ElementProtection
    if not _marked():
        return
    kept = ElementProtection.objects.filter(_q({_key(source)})).first()
    if kept is None or not kept.lifted:
        return
    app, object_type, object_id = _key(copy)
    ElementProtection.objects.get_or_create(app=app, object_type=object_type, object_id=object_id,
                                            defaults={'lifted': kept.lifted, 'set_by_id': kept.set_by_id})


def forget_the_dead() -> int:
    """Retire les marques des éléments DISPARUS dont rien n'est tiré : sans elles, une file sans protection
    retrouve son chemin court. Rend leur nombre."""
    from wama.common.models import ElementProtection, LineageLink, MemoryItem
    rows = {(row.app, row.object_type, row.object_id): row for row in ElementProtection.objects.all()}
    dead = set(rows) - set(_load(rows))
    if not dead:
        return 0
    drawn = {tuple(row) for row in LineageLink.objects.filter(_q(dead, 'source_')).values_list(
        'source_app', 'source_object_type', 'source_object_id')}
    drawn |= {_memory_source(*row) for row in MemoryItem.objects.filter(
        source_object_id__in=[k[2] for k in dead]).values_list('source_app', 'source_object_type', 'source_object_id')}
    return ElementProtection.objects.filter(pk__in=[rows[k].pk for k in dead - drawn]).delete()[0]


def follow_removals(model) -> None:
    """Les éléments de `model` laissent leur protection en partant. Modèle par modèle, jamais sans `sender` : un
    récepteur général ôterait à Django la suppression directe de TOUTES les tables. Une app l'obtient en
    déclarant sa surface (`queue_duplication.follow_deletions`)."""
    from django.db.models.signals import pre_delete
    pre_delete.connect(_at_removal, sender=model, dispatch_uid=f'element_protection_{model._meta.label}')


def connect_signals():
    """Les projets et les familles de registre, une fois tous les modèles chargés."""
    from django.apps import apps

    import wama.common.registries_builtin  # noqa: F401 — déclare les registres
    from wama.common.models import Project
    for model in {Project, *(apps.get_model(label) for label in _family_levels())}:
        follow_removals(model)
