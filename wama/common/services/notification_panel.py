"""Ce que le PANNEAU de la cloche montre d'une notification (`WAMA_COLLABORATION.md §2.3`,
2026-10-13, demande de Fabien : *« quand je clique sur la cloche, une petite fenêtre… je veux
pouvoir interagir avec les notifications directement dans la petite fenêtre »*).

Le navigateur ne connaît AUCUN type de notification : le serveur lui dit, pour chacune, son icône,
son ton et les gestes qu'elle offre — comme il lui dit déjà le son à jouer
(`utils.notifications.SOUND_BY_KIND`). Un type qui gagne un geste = une entrée dans
`ACTIONS_BY_KIND`, aucune ligne de JS.
"""
import re

from django.urls import reverse

#: Icône Font Awesome et ton (couleur de l'icône) par type. Un type absent prend la cloche.
STYLE_BY_KIND = {
    'job_done': ('fa-check-circle', 'success'),
    'job_failed': ('fa-times-circle', 'danger'),
    'worker_died': ('fa-server', 'warning'),
    'worker_tasks_interrupted': ('fa-exclamation-triangle', 'warning'),
    'environment_update_interrupted': ('fa-exclamation-triangle', 'warning'),
    # Une sauvegarde de la nuit manque encore après ses relances (`common.retry_backups`, 2026-12-28).
    'backup_incomplete': ('fa-database', 'warning'),
    # Une tâche demande un environnement déclaré mais pas construit : aux administrateurs, qui le
    # construisent (`environment_runner._announce_unbuilt`, 2026-12-08).
    'environment_unbuilt': ('fa-cubes', 'warning'),
    'access_request': ('fa-user-lock', 'info'),
    # Un compte créé à la première connexion attend sa validation (`accounts.moderation`).
    'account_pending': ('fa-user-clock', 'warning'),
    # La suppression d'un compte (`accounts.closure`, 2026-12-29) : finie, ou retenue par ce que personne ne reprend.
    'account_closed': ('fa-user-slash', 'success'),
    'account_closing_blocked': ('fa-user-slash', 'warning'),
    'account_review': ('fa-box-archive', 'warning'),
    'access_granted': ('fa-user-check', 'success'),
    'access_request_refused': ('fa-user-times', 'danger'),
    'access_revoked': ('fa-user-slash', 'warning'),
    'share_received': ('fa-share-alt', 'info'),
    'project_member': ('fa-diagram-project', 'info'),    # ajouté à un projet, rôle changé, retiré (`projects`, 2026-12-29)
    # Un partage PROPOSÉ qui attend l'accord de son destinataire (2026-12-01), puis la réponse à
    # son auteur (`access_requests.answer_offer`).
    'share_offered': ('fa-share-alt', 'info'),
    'share_accepted': ('fa-user-check', 'success'),
    'share_declined': ('fa-user-times', 'warning'),
    # Une personne en mode « Modification » a commencé SA version d'une card qu'on lui a partagée
    # (`forks.take`, 2026-12-28) : à son propriétaire.
    'own_version': ('fa-pen', 'info'),
    # Un propriétaire se DESSAISIT d'un élément partagé (2026-12-23, `card_transfer.relinquish`) :
    # la proposition de le reprendre, sa relance, son délai dépassé ; puis, à l'ancien propriétaire,
    # sa reprise ou son retour faute d'héritier.
    'ownership_offered': ('fa-hand-holding', 'info'),
    'ownership_reminder': ('fa-hand-holding', 'warning'),
    'ownership_expired': ('fa-hourglass-end', 'warning'),
    'ownership_taken': ('fa-user-check', 'success'),
    'ownership_returned': ('fa-arrow-rotate-left', 'warning'),
    'ownership_changed': ('fa-people-arrows', 'info'),
    # Le RETRAIT POUR TOUS d'un élément partagé (2026-12-23, `share_removal`) : la demande à chaque
    # partage, sa relance, l'arbitrage d'un administrateur ; puis, à son auteur, l'issue.
    'removal_requested': ('fa-trash-can-arrow-up', 'info'),
    'removal_reminder': ('fa-trash-can-arrow-up', 'warning'),
    'removal_arbitration': ('fa-scale-balanced', 'warning'),
    'removal_arbitration_reminder': ('fa-scale-balanced', 'warning'),
    'removal_done': ('fa-trash-can', 'success'),
    'removal_kept': ('fa-people-arrows', 'warning'),
    # La réponse à une demande de retrait — d'un partage (« Retirer le partage », niveau `unshare`)
    # ou pour tous —, à son auteur : QUI a répondu, ou tranché (2026-12-23, demande de Fabien).
    'removal_answered': ('fa-reply', 'info'),
    # Lever la protection qu'un autre tient (2026-12-29, `protection_requests`) : la demande, celle que
    # tranche un administrateur, et la réponse.
    'protection_requested': ('fa-lock-open', 'info'),
    'protection_arbitration': ('fa-scale-balanced', 'warning'),
    'protection_answered': ('fa-reply', 'info'),
    # La copie dans WAMA des fichiers de dossier connecté d'un élément partagé, en tâche de fond
    # (`sharing.copy_in_background`, 2026-12-22) : faite, ou ce qui ne s'est pas copié.
    'connected_copy_done': ('fa-cloud-arrow-down', 'success'),
    'connected_copy_failed': ('fa-triangle-exclamation', 'warning'),
    # « Demander la promotion » d'un élément d'auteur (`access_requests.request_promotion`,
    # 2026-10-20) : la demande aux administrateurs, puis la réponse à son auteur.
    'promotion_requested': ('fa-arrow-up-from-bracket', 'info'),
    'promotion_granted': ('fa-circle-check', 'success'),
    'promotion_refused': ('fa-arrow-rotate-left', 'warning'),
    # Des souvenirs attendent leur validation (`memory.store.announce_review`, 2026-12-02).
    'memory_review': ('fa-brain', 'info'),
    # Un agencement de page validé, à qui garde son propre agencement de la page
    # (`page_layouts.after_promotion`, 2026-12-06).
    'page_layout_validated': ('fa-table-columns', 'info'),
}
DEFAULT_STYLE = ('fa-bell', 'neutral')

_REQUEST_URL = re.compile(r'^/common/requests/(\d+)/$')


def _access_request_actions(notification, user) -> list:
    """« Accorder / Refuser » une demande d'accès — au PROPRIÉTAIRE de l'élément, tant que la
    demande attend. La réponse passe par la route de la page de la demande
    (`access_request_answer`), dont le contrat (`done`, `reason`, `consent_required` +
    `statement`) est celui que le panneau sait lire."""
    match = _REQUEST_URL.match(notification.url or '')
    if not match:
        return []
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import target
    grant = ObjectGrant.objects.filter(pk=int(match.group(1)),
                                       state=ObjectGrant.STATE_REQUESTED).first()
    obj = target(grant) if grant is not None else None
    if obj is None or getattr(obj, 'user_id', None) != user.pk:
        return []
    url = reverse('common:access_request_answer', args=[grant.pk])
    return [
        {'label': 'Accorder', 'icon': 'fa-check', 'tone': 'success',
         'post': url, 'data': {'accept': '1'}, 'done': 'Demande accordée'},
        {'label': 'Refuser', 'icon': 'fa-times', 'tone': 'danger',
         'post': url, 'data': {'accept': '0'}, 'done': 'Demande refusée'},
    ]


def _promotion_request_actions(notification, user) -> list:
    """« Valider / Refuser » une demande de PROMOTION — à un ADMINISTRATEUR, tant qu'elle attend
    (`access_requests.answer_promotion`). « Ouvrir » mène à la demande pour l'inspecter d'abord ;
    la réponse passe par la même route que la page."""
    match = _REQUEST_URL.match(notification.url or '')
    if not match:
        return []
    from wama.accounts.permissions import is_admin_tier
    from wama.common.models import ObjectGrant
    if not is_admin_tier(user):
        return []
    grant = ObjectGrant.objects.filter(pk=int(match.group(1)), level=ObjectGrant.LEVEL_SYSTEM,
                                       state=ObjectGrant.STATE_REQUESTED).first()
    if grant is None:
        return []
    url = reverse('common:access_request_answer', args=[grant.pk])
    return [
        {'label': 'Valider', 'icon': 'fa-check', 'tone': 'success',
         'post': url, 'data': {'accept': '1'}, 'done': 'Promotion validée'},
        {'label': 'Refuser', 'icon': 'fa-times', 'tone': 'danger',
         'post': url, 'data': {'accept': '0'}, 'done': 'Promotion refusée'},
    ]


def _share_offer_actions(notification, user) -> list:
    """« Accepter / Refuser » une proposition de partage — à son DESTINATAIRE, tant qu'elle attend
    (`access_requests.answer_offer`). La réponse passe par la route de la page de la demande."""
    match = _REQUEST_URL.match(notification.url or '')
    if not match:
        return []
    from wama.common.models import ObjectGrant
    grant = ObjectGrant.objects.filter(pk=int(match.group(1)), beneficiary=user,
                                       state=ObjectGrant.STATE_OFFERED).first()
    if grant is None:
        return []
    url = reverse('common:access_request_answer', args=[grant.pk])
    # La reprise d'un élément dont le propriétaire se dessaisit (niveau `own`, 2026-12-23), et le
    # consentement à son retrait pour tous (niveau `remove`) ou au retrait d'un partage (`unshare`).
    accepted, refused = {ObjectGrant.LEVEL_OWN: ('Reprise acceptée', 'Reprise refusée'),
                         ObjectGrant.LEVEL_REMOVE: ('Retrait accepté', 'Retrait refusé'),
                         ObjectGrant.LEVEL_UNSHARE: ('Retrait accepté', 'Retrait refusé'),
                         ObjectGrant.LEVEL_UNPROTECT: ('Protection levée', 'Protection gardée')}.get(
        grant.level, ('Partage accepté', 'Partage refusé'))
    return [
        {'label': 'Accepter', 'icon': 'fa-check', 'tone': 'success',
         'post': url, 'data': {'accept': '1'}, 'done': accepted},
        {'label': 'Refuser', 'icon': 'fa-times', 'tone': 'danger',
         'post': url, 'data': {'accept': '0'}, 'done': refused},
    ]


def _removal_arbitration_actions(notification, user) -> list:
    """« Retirer / Laisser » un retrait EN ARBITRAGE, « Lever / Garder » une protection que plus aucun
    compte ne tient (2026-12-29), « Effacer » un effacement RGPD à valider (2026-12-24 ; son refus,
    motivé, se donne sur la page de la demande) — à un autre administrateur
    que son auteur, tant qu'il attend (`share_removal.answer_removal`)."""
    match = _REQUEST_URL.match(notification.url or '')
    if not match:
        return []
    from wama.common.models import ObjectGrant
    from wama.common.services.share_removal import may_arbitrate
    grant = ObjectGrant.objects.filter(
        pk=int(match.group(1)), state=ObjectGrant.STATE_REQUESTED,
        level__in=(*ObjectGrant.REMOVAL_LEVELS, ObjectGrant.LEVEL_UNPROTECT)).first()
    if grant is None or not may_arbitrate(user, grant):
        return []
    url = reverse('common:access_request_answer', args=[grant.pk])
    if grant.level == ObjectGrant.LEVEL_ERASE:
        # Un refus d'effacement se MOTIVE (RGPD art. 12.4, `share_removal._answer_erasure`) : il se
        # donne sur la page de la demande, où le motif s'écrit — « Ouvrir » y mène.
        return [{'label': 'Effacer', 'icon': 'fa-check', 'tone': 'success',
                 'post': url, 'data': {'accept': '1'}, 'done': 'Effacement validé'}]
    if grant.level == ObjectGrant.LEVEL_UNPROTECT:
        accept, keep = ('Lever', 'Protection levée'), ('Garder', 'Protection gardée')
    else:
        accept, keep = ('Retirer', 'Retrait accordé'), ('Laisser', 'Retrait refusé')
    return [
        {'label': accept[0], 'icon': 'fa-check', 'tone': 'success',
         'post': url, 'data': {'accept': '1'}, 'done': accept[1]},
        {'label': keep[0], 'icon': 'fa-times', 'tone': 'danger',
         'post': url, 'data': {'accept': '0'}, 'done': keep[1]},
    ]


#: Les gestes qu'un type de notification offre dans le panneau : `fonction(notification, user)`
#: → `[{label, icon, tone, post, data, done}]`. Rien pour un type absent (Ouvrir, lu / non lu et
#: supprimer valent pour toutes).
ACTIONS_BY_KIND = {
    'access_request': _access_request_actions,
    'promotion_requested': _promotion_request_actions,
    'share_offered': _share_offer_actions,
    'ownership_offered': _share_offer_actions,
    'ownership_reminder': _share_offer_actions,
    'removal_requested': _share_offer_actions,
    'removal_reminder': _share_offer_actions,
    'removal_arbitration': _removal_arbitration_actions,
    'removal_arbitration_reminder': _removal_arbitration_actions,
    'erasure_requested': _removal_arbitration_actions,
    'erasure_reminder': _removal_arbitration_actions,
    'protection_requested': _share_offer_actions,
    'protection_arbitration': _removal_arbitration_actions,
}


def notification_actions(notification, user) -> list:
    builder = ACTIONS_BY_KIND.get(notification.kind)
    if builder is None:
        return []
    try:
        return builder(notification, user)
    except Exception:       # un geste qu'on ne sait pas calculer ne cache pas la notification
        return []


#: Ce que la cloche et la bulle montrent du texte ; la page des notifications le montre entier.
BODY_SHOWN_CHARS = 1500


def shown_body(notification) -> str:
    """Le texte d'une notification là où la place manque : borné, la coupure DITE avec l'endroit où
    lire la suite (2026-12-26 : la notification porte désormais un rapport entier)."""
    from wama.common.utils.text_cut import cut_text
    return cut_text(notification.body, BODY_SHOWN_CHARS,
                    lambda left: f'{left} caractères de plus : page Notifications')


def notification_payload(notification, user) -> dict:
    """La notification telle que le panneau la rend : texte, état, style, gestes."""
    icon, tone = STYLE_BY_KIND.get(notification.kind, DEFAULT_STYLE)
    body = shown_body(notification)
    return {
        'id': notification.pk,
        'kind': notification.kind,
        'title': notification.title,
        'body': body,
        # Le texte ENTIER, quand ce qui est montré ne l'est pas : c'est lui que « Copier » emporte.
        **({'whole_body': notification.body} if body != (notification.body or '') else {}),
        'app': notification.app,
        # « Ouvrir » passe par la route qui MARQUE LUE avant de mener au lien (2026-10-07).
        'open_url': (reverse('common:notification_open', args=[notification.pk])
                     if notification.url else ''),
        'created_at': notification.created_at.isoformat() if notification.created_at else '',
        'read': notification.read_at is not None,
        'icon': icon,
        'tone': tone,
        'actions': notification_actions(notification, user),
    }


#: Ce que le panneau de la cloche montre au plus (la page complète en garde 200).
PANEL_MAX = 50


def notification_list(user, *, unread_only: bool = False, limit: int = 20, only=None) -> dict:
    """Les notifications de `user`, les plus récentes d'abord : `{'unread', 'total', 'items'}`.
    Une lecture pour le panneau de la cloche (`views.api_notifications_list`) et pour
    l'assistant (`tool_api.list_my_notifications`, 2026-10-14) — ils montrent la même chose.
    `limit` est borné à `PANEL_MAX` ; `only` : cette notification-là, seule."""
    from wama.common.models import Notification
    mine = Notification.objects.filter(recipient=user, **({'pk': only} if only else {}))
    unread = mine.filter(read_at__isnull=True)
    shown = unread if unread_only else mine
    limit = max(1, min(PANEL_MAX, int(limit or 20)))
    rows = list(shown.order_by('-created_at', '-pk')[:limit])
    return {'unread': unread.count(), 'total': shown.count(),
            'items': [notification_payload(n, user) for n in rows]}
