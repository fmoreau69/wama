"""
Tag d'inclusion `{% refresh_button "cle" %}` — l'héritage du mécanisme, côté gabarit.

Une page catalogue nomme la CLÉ de son registre et reçoit le bon rendu : un bouton si le registre
s'actualise, une mention « toujours à jour » s'il est DÉRIVÉ. C'est ce qui empêche la huitième page
de recopier le bouton de la septième — et surtout ce qui empêche de coller un bouton menteur sur
une page qui recalcule déjà à chaque affichage.
"""
from django import template

from ..registries import (CELERY, DERIVED, EXECUTIONS, NATURES, REGISTRIES, execution_of,
                          is_authorized, synchronize)

register = template.Library()


@register.simple_tag(takes_context=True)
def page_heading(context, title='', icon=''):
    """`{label, icon}` de la page servie : ceux de son ENTRÉE DE MENU (`page_entry`, lue par
    la route de la requête) — l'en-tête commun et le titre de l'onglet les lisent, aucun gabarit ne
    les recopie (2026-10-16). Un titre ou une icône PASSÉ explicitement l'emporte : une page hors
    menu (la lecture d'un doc, titrée par le doc lu) dit le sien. '' quand rien ne le déclare —
    `tests_catalog_heading` exige qu'aucune page catalogue n'en soit là. `adds` : son « + » (`common/additions.py`).
    `registry` : le registre que la page montre, lu lui aussi de la route (`Registry.url_name`, 2026-12-30) — son bouton
    d'actualisation et ses scènes en viennent ; une page qui en montre plusieurs dit le sien (`registre`).
    `trail` : d'où l'on vient, `[{label, url}]` — la page dont une page hors menus se déclare OUVERTE
    (`register_opened_page(parent=…)`), pour qui peut l'ouvrir, puis ce que la vue y ajoute (`trail`, les classeurs
    parents d'un classeur)."""
    from ..additions import of_page
    from ..app_registry import page_entry
    from .wama_bricks import title_adds
    match = getattr(context.get('request'), 'resolver_match', None)
    route = getattr(match, 'view_name', '') or ''
    page = page_entry(route) or {}
    return {'label': title or page.get('label', ''), 'icon': icon or page.get('icon', ''),
            'registry': next((r.key for r in REGISTRIES.values() if route and r.url_name == route), ''),
            'adds': title_adds(context, of_page(route)),
            'trail': _origin(page.get('parent', ''), context.get('request')) + list(context.get('trail') or [])}


def _origin(parent, request) -> list:
    """`[{label, url}]` de la page du menu `parent`, d'où la page servie s'ouvre ; [] pour qui ne peut pas l'ouvrir."""
    from django.urls import reverse

    from wama.accounts.permissions import can_open_page

    from ..app_registry import account_page_of
    page, user = account_page_of(parent), getattr(request, 'user', None)
    if page is None or user is None:
        return []
    url = reverse(page['url_name'])
    return [{'label': page['label'], 'url': url}] if can_open_page(user, page['access'], url) else []


@register.simple_tag
def list_sorts(declared=None):
    """Les tris d'une page de liste (2026-12-30) : ceux que sa vue déclare, sinon les deux que toute liste a — l'ordre où
    la page la sert, et le nom (`wama-filter-bar.js` les lit de la tuile elle-même). `()` : elle ne se trie pas."""
    from ..services.journal import TRIS
    if declared == ():                # une liste qui ne se trie pas (le calendrier, un tableau de réglages)
        return ()
    return declared or [('order:asc', 'Ordre de la page'), ('name:asc', TRIS['name'])]


@register.simple_tag(takes_context=True)
def scene_button(context, registry_key, css_class='btn btn-outline-primary btn-sm'):
    """Les scènes 3D d'une page de registre (`scenes.registry_scenes`) : la « Constellation » de ses éléments
    quand il en DÉCLARE une, et la vue d'ensemble de ce qui entre dans WAMA, ouverte sur lui — rien pour qui ne
    peut pas les ouvrir. Une page de registre n'écrit donc jamais ses boutons : elle les reçoit des déclarations."""
    from django.utils.html import format_html_join

    from ..scenes import openable_url, registry_scenes
    user = getattr(context.get('request'), 'user', None)
    return format_html_join('', '<a class="{}" href="{}" title="{}"><i class="fas fa-circle-nodes me-1"></i>{}</a>', (
        (css_class, url, scene.description, label) for scene, url, label in registry_scenes(registry_key)
        if user is not None and openable_url(scene.key, user)))


@register.inclusion_tag('common/_catalog_refresh.html', takes_context=True)
def refresh_button(context, key, reload_page=True):
    """Rend le contrôle d'actualisation du registre `key`.

    `reload_page` : la page se recharge après succès. Vrai par défaut — la plupart des catalogues
    rendent leur contenu côté serveur, donc un compte-rendu sans rechargement laisserait des
    chiffres périmés à l'écran, ce qui est pire que pas de bouton.
    """
    registry = REGISTRIES.get(key)
    if registry is None:
        # On le DIT au lieu de rendre du vide : une clé fautive doit se voir à l'écran, sinon le
        # bouton manquant passe pour une décision.
        return {'error': f"registre « {key} » inconnu", 'registry': None}
    # ⚠ Point de RESYNCHRONISATION entre processus. Gunicorn tourne à 4 workers : un registre en
    # mémoire actualisé dans l'un laisse les trois autres périmés, et l'utilisateur verrait son
    # total changer d'un rechargement à l'autre. Une lecture Redis ici suffit à l'éviter, et le
    # rechargement n'a lieu que si quelqu'un a réellement actualisé.
    synchronize(key)

    user = getattr(context.get('request'), 'user', None)
    execution = execution_of(registry)
    return {
        'error': '',
        'registry': registry,
        'key': key,
        'derived': registry.nature == DERIVED,
        'nature_label': NATURES.get(registry.nature, ''),
        'execution_label': EXECUTIONS.get(execution, ''),
        'in_background': execution == CELERY,
        'allowed': is_authorized(registry, user),
        'reload_page': '1' if reload_page else '0',
    }
