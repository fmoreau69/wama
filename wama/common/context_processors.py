"""
Context processors du socle commun.

`volet_defaut` garantit que `volet` est TOUJOURS un dict complet dans les gabarits, y compris
pour les pages qui ne déclarent rien — c'est ce qui rend le défaut « les trois sections »
sûr sans obliger les 10 apps à écrire quoi que ce soit. Une page du COMPTE n'a pas ce défaut
(2026-10-20). Voir `wama/common/utils/volet.py`.
"""
from __future__ import annotations

from wama.common.utils.volet import VOLET_DEFAUT


def volet_defaut(request):
    """Déclaration de volet par DÉFAUT ; une vue qui passe `volet` la remplace (elle est
    empilée au-dessus du contexte des processors).

    Une page du COMPTE (`app_registry.register_account_page` : journal, partages, notifications,
    catalogues…) n'a PAS de défaut : elle déclare les sections qu'elle remplit, et sans
    déclaration elle n'en a aucune (Fabien, 2026-10-20 : « on met les champs en fonction du
    contenu de la page, pas de champ par défaut »). Les pages d'APP gardent les trois sections,
    que `app_modern_base.html` remplit : elles n'ont rien à écrire."""
    from functools import lru_cache, partial

    from wama.common.additions import offered
    from wama.common.app_registry import account_page_of, page_entry
    from wama.common.utils.volet import (DEFAULT_OPACITY, VOLET_AUCUN, brick_opacity, declared_opacity_css,
                                         layout_config, page_controls_config)
    match = getattr(request, 'resolver_match', None)
    url_name = getattr(match, 'view_name', '') if match is not None else ''
    # La disposition du volet en briques (2026-10-28) : une fonction, que le gabarit n'appelle
    # (et ne fait lire en base) que pour un volet rendu et disposable. Les contrôles de page
    # (2026-10-29) : une fonction aussi, lue par la page de base. Lue deux fois (la largeur des volets
    # avant le premier rendu, la grille ensuite), la disposition ne se calcule qu'une.
    page = account_page_of(url_name)
    from wama.common.services import published_apps
    shown = published_apps.current(request)
    if shown is None:
        published_apps.leave(request)
    return {'volet': VOLET_AUCUN if page else VOLET_DEFAUT,
            # L'app PUBLIÉE dans laquelle s'affiche la page (2026-12-30) : le cadre de WAMA n'y est pas, sauf à qui la
            # modifie, qui y choisit son thème.
            'published_app': shown,
            'published_themes': partial(published_apps.theme_choices, getattr(request, 'user', None)),
            # Ce que la zone centrale d'une page contient (2026-12-30) : ses pièces communes s'y marquent
            # (`common/_brick_mark.html`). Les pièces d'une file, elles, se marquent d'elles-mêmes.
            'page_contains': (page_entry(url_name) or {}).get('centre') or (),
            # L'allure des briques, cadenas fermé (2026-12-26) : posée sur `<html>` par la page de base.
            'brick_opacity': (shown.row.theme.get('brick_opacity', DEFAULT_OPACITY) if shown
                              else brick_opacity(getattr(request, 'user', None))),
            'default_brick_opacity': DEFAULT_OPACITY,
            # … et celles que des briques déclarent, pour une page qui n'est pas montée (2026-12-31).
            'declared_opacity_css': declared_opacity_css(),
            'panel_layout': lru_cache(maxsize=1)(partial(layout_config, request)),
            # Ce que ce compte peut AJOUTER (2026-12-29) : lu par les titres, l'en-tête et `wama-additions.js`.
            'wama_additions': lru_cache(maxsize=1)(partial(offered, getattr(request, 'user', None))),
            'page_controls': partial(page_controls_config, request)}


def unread_notifications(request):
    """Nombre de notifications NON LUES du compte connecté — le badge de l'en-tête
    (`WAMA_COLLABORATION.md §2.3`). Une requête indexée (`recipient`, `read_at`) ; fail-safe."""
    user = getattr(request, 'user', None)
    if user is None or not getattr(user, 'is_authenticated', False):
        return {'unread_notifications': 0}
    try:
        from wama.common.models import Notification
        return {'unread_notifications': Notification.objects.filter(
            recipient=user, read_at__isnull=True).count()}
    except Exception:
        return {'unread_notifications': 0}


def theme(request):
    """Le THÈME de la page (`common/themes.py`), posé par `base.html` sur `<html>` : ses tokens
    (`wama-theme.css`) et le mode de Bootstrap en découlent. Lu sur toute page, sans compte aussi.
    `theme_choice` est le choix du compte (« Automatique » compris) ; `theme_declared`, ce que
    `wama-theme.js` lit pour résoudre « Automatique » avant le premier rendu. `theme_logos` : les
    thèmes qui ont un logo, tous posés dans la barre du haut — la feuille ne montre que celui du
    thème actif, qui peut changer sans recharger (Profil, « Automatique »). `theme_font_sheets` :
    les feuilles des polices que les chartes font servir (`themes.font_stylesheets`).
    `theme_generated_css` : le bloc GÉNÉRÉ d'un thème personnalisé choisi — ses graines, ou celles
    de la charte choisie (`themes.account_generated_css`). `identity_css` : les couleurs d'identité
    DÉRIVÉES des types de modèles (`theme_generator.model_type_css`, 2026-11-09), les mêmes sous
    tous les thèmes."""
    from wama.common import theme_generator as derived
    from wama.common import themes as declared
    from wama.common.themes import THEMES, declared_for_pages, resolve, theme_choice
    user = getattr(request, 'user', None)
    # Une app PUBLIÉE montre le thème figé avec elle, pas celui du compte.
    from wama.common.services.published_apps import current
    shown = current(request)
    choice, frozen_css = declared.frozen_choice(shown.row.theme) if shown else (theme_choice(user), None)
    generated = getattr(declared, 'account_generated_css', None)
    identity = getattr(derived, 'model_type_css', None)
    return {'theme': resolve(choice), 'theme_choice': choice,
            'theme_declared': declared_for_pages(choice),
            # `getattr` : un worker recyclé peut lire ce module neuf avec un `themes` déjà importé
            # d'avant `Theme.logo` (vécu le 2026-10-19 : toutes les pages en 500 jusqu'au rechargement)
            'theme_logos': [t for t in THEMES if getattr(t, 'logo', '')],
            'theme_font_sheets': getattr(declared, 'font_stylesheets', list)(),
            'theme_generated_css': frozen_css if shown else generated(user, choice) if generated else '',
            'identity_css': identity() if identity else ''}


def public_address(request):
    """L'adresse PUBLIQUE de l'instance (`settings.WAMA_PUBLIC_URL`, lue par
    `navigation.absolute_url` et rien d'autre), '' si elle n'est pas déclarée. `base.html` la
    donne à la capture caméra / micro (`common/js/wama-capture.js`), qui la cite à qui est en http
    — jusqu'au 2026-10-26 une adresse écrite en dur dans le JS, fausse sur toute autre instance."""
    from wama.common.services.navigation import absolute_url
    return {'wama_public_url': absolute_url('')}


#: Ce que voit un visiteur sans compte : pas d'avatar (la vocalisation exige un compte).
_AVATAR_ABSENT = {'available': False, 'enabled': False, 'collapsed': False, 'voice': False,
                  'compact_chat': False}


def assistant_avatar(request):
    """Préférence d'AVATAR de l'assistant, lue sur TOUTE page.

    Le conteneur de l'avatar vit dans `base.html` (`common/_assistant_avatar.html`) depuis le
    2026-09-22 — il faut donc que chaque page sache s'il doit s'afficher, et replié ou non.
    Source = les réglages DURABLES de l'assistant (`assistant_settings`, brique `user_settings`),
    les MÊMES que le modèle et le curseur : une préférence de plus, pas un mécanisme de plus.
    `available` = un compte connecté (l'anonyme n'a ni voix ni avatar) ; `enabled` est VRAI par
    défaut (décision de Fabien, 22/09) ; `collapsed` est le repli choisi.
    Fail-safe : une panne du store rend l'avatar absent, jamais une page en erreur.
    """
    user = getattr(request, 'user', None)
    if user is None or not getattr(user, 'is_authenticated', False):
        return {'assistant_avatar': _AVATAR_ABSENT}
    try:
        from wama.common.services.assistant_engine import assistant_settings
        prefs = assistant_settings(user)
        # Le mini-chat du volet (22/09) est rendu PARTOUT sauf sur l'accueil, qui porte le chat
        # complet : deux chats sur la même page se disputeraient le même fil.
        match = getattr(request, 'resolver_match', None)
        on_home = bool(match and getattr(match, 'url_name', '') == 'home' and not match.namespace)
        return {'assistant_avatar': {'available': True,
                                     'enabled': bool(prefs.get('avatar', True)),
                                     'collapsed': bool(prefs.get('avatar_collapsed', False)),
                                     'voice': bool(prefs.get('voice', True)),
                                     'compact_chat': not on_home}}
    except Exception:
        return {'assistant_avatar': _AVATAR_ABSENT}


def demo_replay(request):
    """La DÉMONSTRATION de cette page (`?demo=`, `services/demo_replay.py`), None ailleurs : `base.html` n'en monte
    le lecteur que là."""
    from wama.common.services.demo_replay import page_payload
    return {'wama_demo': page_payload(request)}
