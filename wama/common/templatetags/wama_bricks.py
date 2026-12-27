"""Ce que le TITRE d'une brique offre, lu à sa déclaration (`surfaces.UIBrick.adds`, `.page`)."""
from django import template
from django.urls import reverse
from django.utils.safestring import mark_safe

register = template.Library()


@register.simple_tag
def brick_color(key):
    """La couleur de l'icône de son titre, celle de sa page au menu (`UIBrick.color`)."""
    from wama.common.surfaces import BRICKS
    return BRICKS[key].color


@register.inclusion_tag('common/_brick_title_actions.html')
def brick_title_actions(key, hook=''):
    """Le « + » et l'icône vers la page de la brique `key` ; `hook` : l'attribut par lequel le script de la
    page prend le « + » (`data-binder-new`, `id="btnAddMount"`), écrit dans le gabarit."""
    from wama.common.surfaces import BRICKS
    brick = BRICKS[key]
    route, _, query = (brick.page[0] if brick.page else '').partition('?')
    return {'adds': brick.adds, 'hook': mark_safe(hook), 'page_label': brick.page[1] if route else '',
            'page_url': reverse(route) + (f'?{query}' if query else '') if route else ''}
