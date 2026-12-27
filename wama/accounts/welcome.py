"""
L'accueil d'un NOUVEL utilisateur : une fenêtre à étapes, à sa première connexion (2026-12-27,
intention de Fabien du 2026-12-26 — `PROFILES_PERMISSIONS.md §1.12`).

Elle ÉTEND le panneau des données d'annuaire (`directory_consent`, 2026-11-25) : une seule fenêtre,
dont ce panneau est une étape. Elle ne garde aucun réglage à elle — chaque étape montre un contrôle
qui existe déjà (la bascule d'une application, la demande d'un métier, le thème du profil).

Deux états DISTINCTS, deux réponses :
  - la PRÉSENTATION (`waiting`) : posée à la toute première connexion, levée quand la personne
    termine ou passe ; un compte d'avant ce mécanisme n'a rien à voir et n'est pas interrompu ;
  - les DONNÉES D'ANNUAIRE (`directory_consent.pending`) : passer la présentation n'y répond pas,
    la fenêtre revient alors avec cette seule étape.

Ajouter une étape = une entrée de `STEPS` et son gabarit.
"""
from wama.common.utils.user_settings import (clear_user_app_settings, get_user_app_setting,
                                             save_user_app_settings)

from . import directory_consent

#: Où l'état se garde : un réglage de compte (`common.UserAppSetting`), présent TANT QUE la
#: présentation attend. Son absence est le cas ordinaire — aucune ligne à semer.
SETTING_APP, SETTING_NAME = 'accounts', 'welcome_waiting'

#: Les étapes, dans l'ordre où elles se montrent. `applies` : pour qui l'étape existe ; `question` :
#: elle attend sa PROPRE réponse, et se montre donc même quand la présentation est passée.
STEPS = (
    {'key': 'start', 'label': 'Bienvenue', 'icon': 'fa-hand-sparkles',
     'template': 'accounts/welcome/_start.html'},
    {'key': 'directory', 'label': 'Mes données', 'icon': 'fa-address-card',
     'template': 'accounts/welcome/_directory.html',
     'applies': directory_consent.applies, 'question': directory_consent.pending},
    {'key': 'apps', 'label': 'Mes applications', 'icon': 'fa-table-cells-large',
     'template': 'accounts/welcome/_apps.html'},
    {'key': 'look', 'label': 'Mes préférences', 'icon': 'fa-sliders',
     'template': 'accounts/welcome/_look.html'},
)


def waiting(user) -> bool:
    """La présentation attend-elle encore cette personne ?"""
    return bool(get_user_app_setting(user, SETTING_APP, SETTING_NAME, False))


def greet(user) -> None:
    """La toute première connexion d'une PERSONNE : la présentation l'attend. À appeler AVANT
    `login()`, qui date la connexion — un compte déjà venu ne la reçoit pas."""
    from .permissions import account_kind
    if user.last_login is None and account_kind(user) == 'person':
        save_user_app_settings(user, SETTING_APP, {SETTING_NAME: True})


def dismiss(user) -> None:
    """La personne a terminé ou passé la présentation. Ne répond PAS aux données d'annuaire."""
    clear_user_app_settings(user, SETTING_APP, [SETTING_NAME])


def pending(user) -> bool:
    """La fenêtre doit-elle s'ouvrir à cette connexion ?"""
    return waiting(user) or directory_consent.pending(user)


def steps(user, *, again: bool = False) -> list:
    """Les étapes à montrer : toutes tant que la présentation attend (ou quand la personne la
    rouvre, `again`), sinon les seules questions restées sans réponse. [] : rien à montrer."""
    everything = again or waiting(user)
    return [step for step in STEPS
            if step.get('applies', lambda _user: True)(user)
            and (everything or step.get('question', lambda _user: False)(user))]


def app_choices(user) -> list:
    """Les applications que la personne PEUT ouvrir, groupées comme le menu :
    `[{'meta', 'apps': [{id, label, icon, color, description, subscribed}]}]` — le droit d'abord
    (`accessible_apps`), la préférence ensuite (`subscriptions`). Les apps d'essai du bac à sable
    n'y sont pas : elles se demandent."""
    from wama.common.app_registry import app_identity, get_app_groups
    from wama.common.services.subscriptions import masques

    from .permissions import accessible_apps, all_gated_apps
    allowed, hidden = set(accessible_apps(user, all_gated_apps())), masques(user, 'app')

    def row(key):
        identity = app_identity(key)
        return {'id': key, 'subscribed': key not in hidden,
                **{name: identity[name] for name in ('label', 'icon', 'color', 'description')}}

    groups = []
    for group in get_app_groups():
        rows = [row(name) for name, entry in group['apps']
                if name in allowed and not entry.get('sandbox')]
        rows += [row(link['gate']) for link in group['links']
                 if link.get('gate') in allowed and not link.get('nav_hide')]
        if rows:
            groups.append({'meta': group['meta'], 'apps': rows})
    return groups
