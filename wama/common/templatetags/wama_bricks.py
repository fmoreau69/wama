"""Ce que le TITRE d'une brique offre, lu à sa déclaration (`surfaces.UIBrick.adds`, `.page`)."""
from django import template
from django.urls import reverse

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


def title_adds(context, keys) -> dict:
    """Le « + » d'un titre : ce que ce compte peut ajouter parmi `keys` (`_title_adds.html`) ; {} : pas de « + »."""
    offers = context.get('wama_additions')
    offers = {row['key']: row for row in (offers() if callable(offers) else offers or ())}
    found = [offers[key] for key in keys if key in offers]
    return {'keys': ' '.join(row['key'] for row in found), 'many': len(found) > 1,
            'title': ' · '.join(row['label'] for row in found)} if found else {}


@register.inclusion_tag('common/_brick_title_actions.html', takes_context=True)
def brick_title_actions(context, key):
    """Le « + » et l'icône vers la page de la brique `key`, tels qu'elle les déclare."""
    from wama.common.surfaces import BRICKS
    brick = BRICKS[key]
    route, _, query = (brick.page[0] if brick.page else '').partition('?')
    return {'adds': title_adds(context, brick.adds), 'page_label': brick.page[1] if route else '',
            'page_url': reverse(route) + (f'?{query}' if query else '') if route else ''}
