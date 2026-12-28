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


@register.simple_tag
def brick_name(key):
    """Son nom, tel que sa déclaration le dit : le titre d'un gabarit ne le recopie pas."""
    from wama.common.surfaces import BRICKS
    return BRICKS[key].name


@register.simple_tag(takes_context=True)
def may_request_access(context):
    """Reste-t-il à cette personne un métier ou une application à DEMANDER (`accounts.access_options`) ?"""
    from wama.accounts.access_options import may_ask
    return may_ask(context.get('user'))


@register.inclusion_tag('common/_brick_title_actions.html')
def brick_title_actions(key, hook='', when=True):
    """Le « + » et l'icône vers la page de la brique `key` ; `hook` : l'attribut par lequel le script de la
    page prend le « + » (`data-binder-new`, `id="btnAddMount"`), écrit dans le gabarit ; `when` : faux, le « + »
    n'est pas là — rien à ajouter pour ce compte."""
    from wama.common.surfaces import BRICKS
    brick = BRICKS[key]
    route, _, query = (brick.page[0] if brick.page else '').partition('?')
    return {'adds': brick.adds if when else '', 'hook': mark_safe(hook), 'page_label': brick.page[1] if route else '',
            'page_url': reverse(route) + (f'?{query}' if query else '') if route else ''}
