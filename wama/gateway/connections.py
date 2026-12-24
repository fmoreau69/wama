"""Les CANAUX DE DISCUSSION reliés, dans « Mes connexions » (`accounts/connections.py`).

L'écran qui SCELLE l'appariement (`ROADMAP §19`) : le canal ne fait que proposer un code, c'est la
session authentifiée de la page qui détermine le compte lié. Le code d'une demande en attente n'est
donc jamais lu ici : seules les liaisons CONFIRMÉES se montrent.
"""
from django.urls import reverse

DESCRIPTION = 'Pilotez WAMA depuis une conversation.'


def channel_rows(user) -> list:
    from wama.accounts.connections import row

    from .models import CHANNEL_CHOICES, ChannelLink
    link_url = reverse('accounts:channel-link')
    links = list(ChannelLink.objects.filter(user=user).exclude(confirmed_at__isnull=True))
    rows = [row(link.pk, kind='Canal de discussion', label=link.get_channel_display(),
                state='connected', icon='fas fa-comments', description=DESCRIPTION,
                since=link.confirmed_at,
                facts=(('Identité', link.external_label or link.external_id),
                       ('Dernier message', link.last_seen_at.strftime('%d/%m/%Y %H:%M')
                        if link.last_seen_at else '')),
                gesture={'link_url': link_url, 'unlink_url': reverse('accounts:channel-unlink'),
                         'unlink': {'channel': link.channel, 'external_id': link.external_id}})
            for link in links]
    linked = {link.channel for link in links}
    return rows + [row(key, kind='Canal de discussion', label=label, state='available',
                       icon='fas fa-comments', description=DESCRIPTION,
                       gesture={'link_url': link_url})
                   for key, label in CHANNEL_CHOICES if key not in linked]
