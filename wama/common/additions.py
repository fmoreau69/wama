"""CE QUI S'AJOUTE dans WAMA, dit une fois (2026-12-29, `WAMA_VOLETS §3-ter`, `decision:menu-faire-entrer`).

Un AJOUT : un nom, une icône, la page où il se fait. Qui le propose n'écrit que sa clé — un registre (`Registry.adds`),
une brique (`UIBrick.adds`), une page du compte sans registre (`register_account_page(adds=…)`) — et son titre porte le
même « + » ; le menu « + » de l'en-tête offre ceux qui ont un `group`, l'assistant les ouvre par `open_page`. Un seul
geste les ouvre tous (`wama-additions.js`) : ce que la page a sous la main (un script, un formulaire marqué
`data-addition-form`), sinon la page qui l'a, par son adresse `#add=<clé>`.

Ce qui est RÉSERVÉ (modèles, librairies, comptes, serveurs MCP) n'est pas un ajout : il s'installe par sa route.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

#: Les groupes du menu de l'en-tête, dans l'ordre où il les montre.
GROUPS = ('files', 'binders', 'knowledge', 'connections', 'workshop')


@dataclass(frozen=True)
class Addition:
    key: str
    #: Ce que l'ajout FAIT : le titre du « + », la ligne du menu.
    label: str
    icon: str
    #: La route de la page où il se fait.
    page: str
    #: L'accès de cette page (`app_registry.ACCOUNT_PAGE_ACCESS`), jugé par `permissions.can_open_page`.
    access: str = 'account'
    #: Son groupe au menu de l'en-tête ; vide : offert par le titre de sa page ou de sa brique, pas par ce menu.
    group: str = ''
    #: Le geste qu'un script enregistre (`WamaAdditions.on`), quand ce n'est pas la clé, et ce qu'il reçoit.
    opener: str = ''
    args: dict = field(default_factory=dict, hash=False)
    #: `user -> bool` : reste-t-il quelque chose à ajouter, pour ce compte ?
    when: Optional[Callable] = None


ADDITIONS: dict[str, Addition] = {}


def register(addition: Addition) -> Addition:
    if addition.key in ADDITIONS:
        raise ValueError(f"ajout '{addition.key}' déjà déclaré")
    if addition.group and addition.group not in GROUPS:
        raise ValueError(f"groupe '{addition.group}' inconnu (attendu : {', '.join(GROUPS)})")
    ADDITIONS[addition.key] = addition
    return addition


def _may_ask(user) -> bool:
    from wama.accounts.access_options import may_ask
    return may_ask(user)


def _may_create_app(user) -> bool:
    from wama.accounts.permissions import is_developer
    return is_developer(user)


def _may_publish(user) -> bool:
    from wama.common.services.published_apps import may_publish
    return may_publish(user)


def _register_all() -> None:
    from wama.common.services.binder_kinds import KINDS
    for row in (
            Addition('my_files', 'Déposer des fichiers, un dossier ou une adresse', 'fa-file-arrow-up', 'home',
                     access='public', group='files'),
            Addition('media', 'Ajouter à la médiathèque', 'fa-photo-film', 'media_library:index', group='files'),
            Addition('binder', 'Nouveau classeur', 'fa-folder-plus', 'common:binders', group='binders'),
            # Un classeur né avec son type, pour chaque type qui se crée (`binder_kinds`) : « Nouveau projet ».
            *(Addition(key, kind.create_label.rstrip('…'), kind.icon, 'common:binders', group='binders', opener='binder',
                       args={'kind': key}) for key, kind in KINDS.items() if kind.create),
            Addition('rag', 'Confier un document à mon RAG', 'fa-brain', 'common:rag', group='knowledge'),
            Addition('dataset', "Déposer le manifeste d'un jeu de données", 'fa-file-circle-plus', 'common:datasets_catalog',
                     group='knowledge'),
            Addition('folder', 'Connecter un dossier distant ou du réseau, sans copie', 'fa-folder-tree',
                     'accounts:connections', group='connections'),
            Addition('service', "Relier un service ou une clé d'API", 'fa-plug', 'accounts:connections', group='connections'),
            Addition('skill', 'Écrire un skill', 'fa-wand-magic-sparkles', 'common:skills_catalog', group='workshop'),
            Addition('pronunciation', 'Ajouter une prononciation', 'fa-volume-high', 'common:pronunciations_catalog',
                     group='workshop'),
            Addition('theme', 'Importer une charte graphique', 'fa-palette', 'accounts:profile', group='workshop'),
            Addition('sandbox_app', 'Créer une application au bac à sable', 'fa-flask', 'common:apps_catalog',
                     group='workshop', when=_may_create_app),
            Addition('published_app', 'Publier une application', 'fa-window-maximize', 'common:published_apps_catalog',
                     group='workshop', when=_may_publish),
            Addition('access', "Demander un métier ou une application que vous n'avez pas", 'fa-key', 'common:apps_catalog',
                     when=_may_ask)):
        register(row)


_register_all()


def offered(user) -> list:
    """Ce que `user` peut ajouter, dans l'ordre des groupes : `[{key, label, icon, group, url, opener, args}]`.
    Rien pour qui n'est pas une personne connectée."""
    from django.urls import reverse

    from wama.accounts.middleware import is_visitor
    from wama.accounts.permissions import accessible_apps, all_gated_apps, can_open_page
    if is_visitor(user):
        return []
    allowed, rank = set(accessible_apps(user, all_gated_apps())), {group: i for i, group in enumerate(GROUPS)}
    out = []
    for row in sorted(ADDITIONS.values(), key=lambda a: rank.get(a.group, len(rank))):
        page = reverse(row.page)
        if can_open_page(user, row.access, page, allowed) and (row.when is None or row.when(user)):
            out.append({'key': row.key, 'label': row.label, 'icon': row.icon, 'group': row.group,
                        'url': f'{page}#add={row.key}', 'opener': row.opener or row.key, 'args': row.args})
    return out


def of_page(url_name: str) -> tuple:
    """Les clés qu'offre le titre de la page servie par `url_name` : celles de ses registres et de sa page
    (celle du compte, ou d'une app : `page_entry`)."""
    from wama.common.app_registry import page_entry
    from wama.common.registries import REGISTRIES
    if not url_name:
        return ()
    keys = [key for r in REGISTRIES.values() if r.url_name == url_name for key in r.adds]
    return tuple(dict.fromkeys(keys + list((page_entry(url_name) or {}).get('adds', ()))))
