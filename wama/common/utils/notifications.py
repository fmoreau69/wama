"""
Notifications utilisateur (email) — brique commune, métadonnée/préférence-driven.

`notify_job_end(item, app_id, app_label, item_name, success, ...)` est LE point de fin d'un
traitement (squelette de tâche commun, signal de l'imager) : e-mail et notification dans WAMA
au propriétaire selon ses préférences, puis aux collaborateurs — **fail-safe** (n'interrompt
jamais la tâche). `notify_job` n'en est que le canal e-mail. Le transport email est piloté par
`settings` (SMTP UGE / console).
"""
import logging

logger = logging.getLogger(__name__)

#: Délai MAXIMAL d'un échange SMTP (secondes). « Fail-safe » ne suffit pas : sans délai, un
#: serveur qui ne répond plus fait attendre l'envoi INDÉFINIMENT — une exception ne vient jamais.
#: Vécu le 2026-09-29 : le worker gpu, bloqué 4 h dans la notification de fin d'une card
#: (connexion SMTP établie, aucune réponse), n'a plus rien traité. `settings.EMAIL_TIMEOUT`
#: prime s'il est posé.
SMTP_TIMEOUT_SECONDS = 30


def notify_emails(recipients, subject, body, html=None):
    """Envoie un email à une liste d'ADRESSES (pas forcément des Users) — ex. modérateurs.
    Fail-safe (jamais d'exception), transport piloté par settings. Point d'envoi commun.
    Répondre à un mail de WAMA écrit au support (`WAMA_SUPPORT_EMAIL`) : l'expéditeur est un
    no-reply.

    Rend True seulement si le message est PARTI (2026-10-20). Il rendait True dès qu'il avait
    essayé : `fail_silently` fait rendre 0 au transport quand le serveur refuse, et une demande de
    modération perdue (compte d'envoi sans mot de passe) se journalisait « envoyée »."""
    try:
        recipients = list(dict.fromkeys(e for e in (recipients or []) if e))
        if not recipients:
            return False
        from django.core.mail import EmailMultiAlternatives, get_connection
        from django.conf import settings
        support = getattr(settings, 'WAMA_SUPPORT_EMAIL', '') or ''
        timeout = getattr(settings, 'EMAIL_TIMEOUT', None) or SMTP_TIMEOUT_SECONDS
        msg = EmailMultiAlternatives(subject, body,
                                     getattr(settings, 'DEFAULT_FROM_EMAIL', None), recipients,
                                     reply_to=[support] if support else None,
                                     connection=get_connection(fail_silently=True, timeout=timeout))
        if html:
            msg.attach_alternative(html, 'text/html')
        if msg.send(fail_silently=True):
            return True
        logger.warning("notify_emails : « %s » n'est pas parti (serveur d'envoi injoignable ou "
                       "refus — réglages WAMA_EMAIL_*)", subject)
        return False
    except Exception as e:  # pragma: no cover
        logger.warning("notify_emails a échoué : %s", e)
        return False


def notify_user(user, subject, body, html=None):
    """Envoie un email à l'utilisateur si une adresse est disponible. Fail-safe (jamais d'exception)."""
    return notify_emails([getattr(user, 'email', '') or ''], subject, body, html)


#: Ce que fait une famille par e-mail (réglage d'instance, page « Seuils et limites ») : rien,
#: aussitôt, ou dans le RÉSUMÉ DU JOUR (2026-12-24, décision de Fabien).
EMAIL_NEVER, EMAIL_NOW, EMAIL_DIGEST = 0, 1, 2
EMAIL_MODES = ((EMAIL_NEVER, "Pas d'e-mail"), (EMAIL_NOW, 'Aussitôt'),
               (EMAIL_DIGEST, 'Dans le résumé du jour'))


class NotificationFamily:
    """Une FAMILLE de notifications : ce qu'elle regroupe (ses types, `Notification.kind`) et le
    réglage d'instance qui dit si elle part AUSSI par e-mail (Fabien, 2026-12-23 : « un gestionnaire
    des cas d'envoi de notifications » sur la page « Seuils et limites », une ligne par famille) —
    aussitôt, ou dans le résumé du jour (2026-12-24). La notification DANS WAMA part toujours ;
    l'e-mail seulement si la famille l'envoie ET si la personne en reçoit (son profil, `notify_email`,
    reste au-dessus ; `notify_digest` y fait tout passer au résumé). Le réglage se déclare dans
    `settings.py` (`WAMA_NOTIFY_EMAIL_<CLÉ>`, un `EMAIL_MODES`), comme tout réglage d'instance : la
    page lit `accounts.limits`, qui dérive une ligne de chaque famille. `digest` faux : la famille
    n'a pas de résumé (l'exploitation part à des adresses fonctionnelles, pas à des comptes)."""
    __slots__ = ('key', 'label', 'help', 'kinds', 'digest', 'mailed_by_caller')

    def __init__(self, key, label, help, kinds, digest=True, mailed_by_caller=False):
        self.key, self.label, self.help, self.kinds = key, label, help, tuple(kinds)
        # `mailed_by_caller` : son e-mail « aussitôt » est écrit par son appelant (`notify_job`, plus
        # riche et filtré par le profil), pas par `notify_in_app`.
        self.digest, self.mailed_by_caller = digest, mailed_by_caller

    @property
    def modes(self) -> tuple:
        """Les choix de son réglage d'e-mail."""
        return EMAIL_MODES if self.digest else EMAIL_MODES[:2]

    @property
    def setting(self) -> str:
        return f'WAMA_NOTIFY_EMAIL_{self.key.upper()}'


#: LES familles, dans l'ordre de la page. Un type de notification neuf qui peut partir par e-mail
#: se range dans l'une d'elles (garde : `tests_notification_families`). Tous les e-mails portent
#: « [WAMA] » en tête du sujet : un filtre de messagerie sur ce préfixe les range à part.
NOTIFICATION_FAMILIES = (
    NotificationFamily('shares', "Partages reçus",
                       "Un élément qu'on vous partage, ou qu'on vous propose de recevoir ; un projet où l'on vous ajoute.",
                       ('share_received', 'share_offered', 'project_member')),
    NotificationFamily('requests', "Demandes à répondre",
                       "Une demande qui attend votre réponse : retirer un partage, reprendre un "
                       "élément dont son propriétaire se dessaisit, répondre au nom d'un niveau, lever une "
                       "protection que vous tenez.",
                       ('removal_requested', 'ownership_offered', 'protection_requested')),
    NotificationFamily('reminders', "Relances",
                       "Une demande restée sans réponse, relancée une fois.",
                       ('removal_reminder', 'ownership_reminder')),
    NotificationFamily('arbitrations', "Arbitrages",
                       "Pour les administrateurs : un retrait refusé ou resté sans réponse, à "
                       "trancher — un seul arbitrage par élément —, un effacement RGPD à valider, une "
                       "protection que plus aucun compte ne tient, la suppression d'un compte que "
                       "quelque chose retient.",
                       ('removal_arbitration', 'removal_arbitration_reminder', 'removal_level_admin',
                        'erasure_requested', 'erasure_reminder', 'protection_arbitration',
                        'account_closing_blocked', 'account_review')),
    NotificationFamily('outcomes', "Issues",
                       "La réponse à une demande, un partage retiré, un élément qui revient.",
                       ('removal_answered', 'removal_done', 'removal_kept', 'ownership_returned',
                        'access_revoked', 'removal_cancelled', 'share_expired', 'erasure_done',
                        'erasure_refused', 'protection_answered')),
    NotificationFamily('jobs', "Fins de traitement",
                       "Un traitement terminé ou en échec — sur une card à soi ou en collaboration "
                       "(chaque personne choisit en plus, dans son profil, lesquelles elle reçoit).",
                       ('job_done', 'job_failed'), mailed_by_caller=True),
    NotificationFamily('operations', "Exploitation",
                       "Pour l'équipe technique : un service arrêté, une décision d'infrastructure "
                       "à prendre — envoyé aux adresses fonctionnelles (wama-admin, wama-dev).",
                       (), digest=False),
)
#: `{type: famille}` — un type absent n'appartient à aucune famille (l'appelant décide).
FAMILY_OF_KIND = {kind: family for family in NOTIFICATION_FAMILIES for kind in family.kinds}
OPERATIONS_FAMILY = 'operations'


def family_email_mode(kind: str = '', *, family: str = '') -> int:
    """Ce que la famille de `kind` (ou `family`) fait par e-mail — un `EMAIL_MODES` : le réglage
    d'instance (`accounts.limits`, page « Seuils et limites »), sinon celui de `settings.py`. Un type
    d'aucune famille : aussitôt — c'est son appelant qui décide (une annonce de suppression, un compte
    activé)."""
    found = (next((f for f in NOTIFICATION_FAMILIES if f.key == family), None) if family
             else FAMILY_OF_KIND.get(kind))
    if found is None:
        return EMAIL_NOW
    try:
        from wama.accounts.limits import NOTIFY_EMAIL_PREFIX, general_rule
        mode = int(general_rule(NOTIFY_EMAIL_PREFIX + found.key) or 0)
    except Exception as e:  # pragma: no cover — un réglage illisible n'arrête aucun envoi
        logger.warning("family_email_mode(%s) : réglage illisible (%s)", found.key, e)
        return EMAIL_NOW
    return mode if mode in dict(found.modes) else EMAIL_NOW


def family_sends_email(kind: str = '', *, family: str = '') -> bool:
    """La famille de `kind` (ou `family`) envoie-t-elle l'e-mail AUSSITÔT ? (l'exploitation, qui part
    à des adresses fonctionnelles)."""
    return family_email_mode(kind, family=family) == EMAIL_NOW


def email_mode(user, kind: str) -> str:
    """Comment `user` reçoit par e-mail une notification de type `kind` : `'now'` (aussitôt),
    `'digest'` (dans son résumé du jour) ou `''` (pas d'e-mail). Son profil reste au-dessus : sans
    `notify_email`, rien ; avec `notify_digest`, tout ce que sa famille envoie passe au résumé — un
    type d'aucune famille n'a pas de résumé, son appelant l'envoie."""
    profile = getattr(user, 'profile', None)
    if profile is not None and not getattr(profile, 'notify_email', True):
        return ''
    mode = family_email_mode(kind)
    if mode == EMAIL_NEVER:
        return ''
    if mode == EMAIL_DIGEST or (kind in FAMILY_OF_KIND and getattr(profile, 'notify_digest', False)
                                and FAMILY_OF_KIND[kind].digest):
        return 'digest'
    return 'now'


def wants_email(user, kind: str) -> bool:
    """`user` reçoit-il AUSSITÔT par e-mail une notification de type `kind` ? (`email_mode`)"""
    return email_mode(user, kind) == 'now'


#: Le RÉSUMÉ DU JOUR (2026-12-24, décision de Fabien ; idée du concile, `WAMA_COLLABORATION §4.8`) :
#: un e-mail par personne, chaque matin à l'heure réglée (`accounts.limits.NOTIFY_DIGEST_HOUR`), qui
#: reprend les notifications restées NON LUES dans WAMA, que son `email_mode` mettait au résumé et
#: qu'aucun résumé n'a encore portées (`Notification.emailed_at`, marquée APRÈS l'envoi réussi — un
#: échec les garde pour le suivant, un changement d'heure ne les renvoie pas). Une notification déjà
#: lue n'y entre pas : elle a été vue ; plus vieille que `DIGEST_MAX_AGE_DAYS`, elle n'y entre plus.
DIGEST_MAX_AGE_DAYS = 7
DIGEST_SENT_KEY = 'notifications:digest_sent:{day}'
DIGEST_LOCK_KEY = 'notifications:digest_running'


def digest_entries(user, now=None) -> list:
    """Les notifications qui entrent dans le résumé du jour de `user` (les plus anciennes d'abord)."""
    from datetime import timedelta

    from django.utils import timezone

    from wama.common.models import Notification
    now = now or timezone.now()
    rows = Notification.objects.filter(
        recipient=user, read_at__isnull=True, emailed_at__isnull=True, kind__in=list(FAMILY_OF_KIND),
        created_at__gt=now - timedelta(days=DIGEST_MAX_AGE_DAYS), created_at__lte=now,
    ).order_by('created_at')
    return [n for n in rows if email_mode(user, n.kind) == 'digest']


def outside_words(note, title, body) -> tuple:
    """`(titre, texte)` d'une notification telle qu'elle SORT de WAMA (courriel, canal) : le nom d'un élément
    protégé et ce qu'on en dit restent dedans (`services/protection`)."""
    from wama.common.services.protection import UNNAMED, level_of_named
    if not level_of_named(note.app, note.object_type, note.object_id):
        return title, body
    return f"Une notification au sujet d'{UNNAMED}", "Elle se lit dans WAMA."


def digest_text(user, entries) -> str:
    """Le corps du résumé : les notifications rangées par famille, chacune avec son lien."""
    from wama.common.services.navigation import absolute_url
    lines = [f"Bonjour {user.username},", "",
             f"Voici ce qui vous attend dans WAMA ({len(entries)} notification(s) non lue(s)) :"]
    for family in NOTIFICATION_FAMILIES:
        mine = [n for n in entries if n.kind in family.kinds]
        if not mine:
            continue
        lines += ["", f"{family.label} :"]
        for n in mine:
            link = absolute_url(n.url) if n.url else ''
            title, _body = outside_words(n, n.title, '')
            lines.append(f"  • {title}" + (f" — {link}" if link else ''))
    lines += ["", "Ces notifications restent dans WAMA (cloche de l'en-tête). Votre profil règle ce "
              "résumé ; « Seuils et limites », ce qu'y met chaque famille.", "", "— WAMA"]
    return "\n".join(lines)


def send_daily_digests(now=None, *, force=False) -> dict:
    """Envoie le résumé du jour à chaque personne qui en a un — une fois par jour, au premier passage
    À OU APRÈS l'heure réglée (la tâche passe toutes les heures, `common.send_notification_digests` :
    une heure manquée — worker arrêté — se rattrape au passage suivant) ; le jour n'est marqué fait
    qu'à la FIN du passage, et un verrou écarte un second passage simultané. `force` : maintenant,
    sans regarder l'heure ni le jour (commande, test). Rend `{'digests_sent', 'notifications'}`."""
    from django.contrib.auth import get_user_model
    from django.core.cache import cache
    from django.utils import timezone

    from wama.accounts.limits import NOTIFY_DIGEST_HOUR, general_rule
    from wama.common.models import Notification
    now = now or timezone.now()
    done = {'digests_sent': 0, 'notifications': 0}
    day_key = DIGEST_SENT_KEY.format(day=timezone.localtime(now).date().isoformat())
    if not force:
        if timezone.localtime(now).hour < int(general_rule(NOTIFY_DIGEST_HOUR)) or cache.get(day_key):
            return done                                      # pas encore l'heure, ou déjà fait
        if not cache.add(DIGEST_LOCK_KEY, 1, 3600):
            return done                                      # un autre passage envoie
    from datetime import timedelta
    try:
        recipients = set(Notification.objects.filter(
            read_at__isnull=True, emailed_at__isnull=True, kind__in=list(FAMILY_OF_KIND),
            created_at__gt=now - timedelta(days=DIGEST_MAX_AGE_DAYS)).values_list('recipient_id', flat=True))
        for user in get_user_model().objects.filter(pk__in=recipients, is_active=True).exclude(email=''):
            entries = digest_entries(user, now)
            if not entries:
                continue
            if notify_user(user, f"[WAMA] Résumé du jour — {len(entries)} notification(s)",
                           digest_text(user, entries)):
                Notification.objects.filter(pk__in=[n.pk for n in entries]).update(
                    emailed_at=timezone.now())
                done['digests_sent'] += 1
                done['notifications'] += len(entries)
        if not force:
            cache.set(day_key, 1, 26 * 3600)
    finally:
        if not force:
            cache.delete(DIGEST_LOCK_KEY)
    return done


#: Les types de notification qui SONNENT dans WAMA, et le son de chacun (2026-10-06, décision de
#: Fabien : les fins de traitement seulement — ce sont celles qu'on attend ; une demande d'accès
#: ou la mort d'un worker restent muettes). Lu par la route que relève la cloche du web
#: (`common.views.api_notifications_recent`) : le navigateur JOUE ce que dit le serveur, il ne
#: connaît aucun type. Un nouveau type sonore = une entrée ici.
SOUND_BY_KIND = {'job_done': 'done', 'job_failed': 'failed'}


def notification_sound(notification, user) -> str:
    """Le son d'une notification pour cet utilisateur : `'done'`, `'failed'`, ou `''` (muette —
    type non sonore, ou son coupé dans son profil)."""
    profile = getattr(user, 'profile', None)
    if profile is None or not getattr(profile, 'notify_sound', True):
        return ''
    return SOUND_BY_KIND.get(getattr(notification, 'kind', ''), '')


#: `app` des notifications de fin de tâche de DÉVELOPPEMENT (élément `DevJob`, id de fiche).
#: Domicile commun aux deux côtés de la frontière §16 : le serveur de dev l'écrit
#: (`dev_tools.notify_finished_jobs`), la passerelle la reconnaît (`gateway.core`) sans
#: importer `dev_tools`.
DEV_JOB_APP = 'dev'
DEV_JOB_TYPE = 'DevJob'


def notify_in_app(users, kind, title, body='', url='', *, app='', item=None, object_type='',
                  object_id='', emailed: bool = False):
    """Crée une notification DANS WAMA pour chaque utilisateur (`common.Notification`, badge de
    l'en-tête + page `/common/notifications/`). Fail-safe ; rend le nombre créé.

    `app` + `item` : l'ÉLÉMENT dont elle parle (convention `RunOutcome` — type = nom de classe).
    `object_type` + `object_id` : le même élément quand il n'est pas un modèle Django — une tâche
    de développement, désignée par son identifiant de fiche (`dev_tools`, 2026-10-12).
    `emailed` : son e-mail est déjà parti (`notify_job`) — le résumé du jour ne la reprendra pas,
    même si la personne y passe ensuite sa famille (relecture du 2026-12-24).
    """
    try:
        from django.utils import timezone

        from wama.common.models import Notification
        from wama.common.utils.app_modes import surface_app
        # La clé d'un domaine (`enhancer.audio`) range l'APP : le domaine se lit sur l'élément
        # (`object_type`) — `ROUTE §10.6 4.5`, D1 du 2026-12-14.
        element = {'app': surface_app(app or ''),
                   'object_type': type(item).__name__ if item is not None else object_type,
                   'object_id': (str(getattr(item, 'pk', '') or '') if item is not None
                                 else str(object_id or ''))}
        sent = timezone.now() if emailed else None
        rows = [Notification(recipient=u, kind=kind, title=title[:255], body=body or '',
                             url=url or '', emailed_at=sent, **element)
                for u in (users or []) if getattr(u, 'pk', None)]
        Notification.objects.bulk_create(rows)
    except Exception as e:  # pragma: no cover
        logger.warning("notify_in_app a échoué : %s", e)
        return 0
    _mail_now(rows, kind, title, body)
    return len(rows)


def _mail_now(rows, kind, title, body) -> None:
    """L'e-mail AUSSITÔT d'une notification écrite dans WAMA — décidé ICI pour tout type d'une
    famille (`email_mode`), jamais par chaque appelant (relecture du 2026-12-24 : une famille réglée
    sur « aussitôt » n'envoyait rien quand son appelant ne passait pas par `sharing._tell_person`).
    Le résumé du jour reprend, lui, ce que `email_mode` y met ; une notification envoyée ici est
    marquée (`emailed_at`) : passer ensuite sa famille au résumé ne la renvoie pas."""
    from django.utils import timezone

    from wama.common.models import Notification
    family = FAMILY_OF_KIND.get(kind)
    if family is None or family.mailed_by_caller:
        return
    for row in rows:
        try:
            if email_mode(row.recipient, kind) != 'now':
                continue
            said, text = outside_words(row, title, body)
            if notify_user(row.recipient, f"[WAMA] {said}", text or said) and row.pk:
                Notification.objects.filter(pk=row.pk).update(emailed_at=timezone.now())
        except Exception as e:  # pragma: no cover — un e-mail perdu n'efface pas la notification
            logger.warning("notification %s : e-mail non envoyé (%s)", kind, e)


def notify_in_app_grouped(users, kind, title, body='', url='', *, create: bool = True,
                          **element) -> int:
    """UNE notification NON LUE par destinataire et par type : la suivante la MET À JOUR (titre,
    texte, lien) au lieu de s'empiler — pour une FILE qui grossit ou se vide (« 4 souvenirs à
    valider », décision de Fabien du 2026-12-02 : une notification groupée). Une fois lue, la
    suivante en crée une neuve. `create` faux : seulement mettre à jour celle qui attend (la file
    a DIMINUÉ — rien de neuf à annoncer) ; un titre VIDE la clôt (la file est vide : elle passe
    lue). Rend le nombre de notifications CRÉÉES ; fail-safe comme `notify_in_app`."""
    try:
        from django.utils import timezone

        from wama.common.models import Notification
        fresh = []
        for user in (users or []):
            if not getattr(user, 'pk', None):
                continue
            waiting = Notification.objects.filter(recipient=user, kind=kind, read_at__isnull=True)
            if not title:
                waiting.update(read_at=timezone.now())
            elif not waiting.update(title=title[:255], body=body or '', url=url or '') and create:
                fresh.append(user)
        return notify_in_app(fresh, kind, title, body, url, **element)
    except Exception as e:  # pragma: no cover
        logger.warning("notify_in_app_grouped a échoué : %s", e)
        return 0


def infrastructure_admins():
    """Les comptes qui administrent l'infrastructure : ceux qui GÈRENT le model manager (même
    point de décision que ses gestes, `can_manage_registries` — 2026-10-13 : le lire est ouvert
    à tout compte depuis qu'il est une page des Registres, le gérer reste aux développeurs)."""
    from django.contrib.auth import get_user_model
    from wama.accounts.permissions import can_manage_registries
    return [u for u in get_user_model().objects.filter(is_active=True)
            if can_manage_registries(u)]


#: Niveau de compte de chaque audience du staff, et le réglage de son adresse fonctionnelle.
STAFF_AUDIENCES = {
    'admin': ('admin', 'WAMA_ADMIN_EMAILS'),
    'dev': ('developpeur', 'WAMA_DEV_EMAILS'),
}


def staff_emails(audiences=('admin', 'dev')):
    """Adresses d'envoi pour une ou plusieurs audiences du staff : l'adresse FONCTIONNELLE
    déclarée (`WAMA_ADMIN_EMAILS`, `WAMA_DEV_EMAILS` — alias wama-admin@ / wama-dev@) ; à défaut,
    l'adresse de chaque compte actif de ce niveau (`user_tier`). Sans doublon."""
    from django.conf import settings
    from django.contrib.auth import get_user_model
    from wama.accounts.permissions import user_tier
    out = []
    for audience in audiences:
        tier, setting = STAFF_AUDIENCES[audience]
        declared = list(getattr(settings, setting, []) or [])
        if declared:
            out += declared
            continue
        out += [u.email for u in get_user_model().objects.filter(is_active=True).exclude(email='')
                if user_tier(u) == tier]
    return list(dict.fromkeys(out))


def notify_admins(kind, subject, body, url='', audiences=('admin', 'dev')):
    """Prévient le staff technique DANS WAMA (chaque compte qui administre l'infrastructure, du
    niveau d'une des `audiences`) et par e-mail (adresses fonctionnelles des `audiences`, cf.
    `staff_emails`). Une alerte d'exploitation (worker mort) concerne admins ET développeurs ; une
    décision qui n'appartient qu'aux administrateurs (construire un environnement, 2026-12-08) ne
    prévient qu'eux — `audiences=('admin',)`, aux deux canaux. Fail-safe ; rend
    (notifications créées, e-mail envoyé)."""
    try:
        from wama.accounts.permissions import user_tier
        tiers = {STAFF_AUDIENCES[audience][0] for audience in audiences}
        admins = [u for u in infrastructure_admins() if user_tier(u) in tiers]
        emails = staff_emails(audiences)
    except Exception as e:  # pragma: no cover
        logger.warning("notify_admins : destinataires illisibles (%s)", e)
        return 0, False
    created = notify_in_app(admins, kind, subject, body, url)
    sent = (notify_emails(emails, f"[WAMA] {subject}", body)
            if family_sends_email(family=OPERATIONS_FAMILY) else False)
    return created, sent


def _job_title(app_label, item_name, success):
    """Le titre d'une fin de traitement — UN libellé, pour le propriétaire comme pour ceux qui
    collaborent (et pour le fil d'un canal, qui le relaie)."""
    return f"{app_label} — « {item_name} » {'terminé' if success else 'a échoué'}"


def _job_url(item, app_id=''):
    """La page de file de l'élément : `journal.family_queue_url` (le domicile commun du journal, du
    calendrier et de l'échange de l'assistant) — celle de l'app, sinon celle de l'app qui porte
    son modèle, sinon la racine de son paquet. Un élément partageable hors des files (un document
    du RAG) a la page de sa famille (`sharing.instance_page`, le registre qui le déclare)."""
    from wama.common.services.journal import family_queue_url
    from wama.common.services.sharing import instance_page
    return instance_page(item) or family_queue_url(app_id, type(item))


def _mailed_words(item, item_name, success, detail) -> tuple:
    """`(nom, succès, détail)` pour l'e-mail d'une fin : un élément protégé n'y est pas nommé."""
    from wama.common.services.protection import UNNAMED, level_of
    return (UNNAMED, success, '') if level_of(item) else (item_name, success, detail)


def notify_job_collaborators(item, app_label, item_name, success, detail='', app_id=''):
    """La fin d'un traitement, aussi pour ceux qui COLLABORENT sur l'élément (E3, décision de
    Fabien 2026-10-03 : *« la relance reste celle de la card, la fin est notifiée aux deux »*). Le
    propriétaire l'est par `notify_job_end` ; chaque collaborateur reçoit la notification dans
    WAMA, et l'e-mail selon SES préférences. Fail-safe ; rend le nombre de collaborateurs prévenus."""
    try:
        from wama.common.services.access_requests import collaborators_of
        people = [u for u in collaborators_of(item) if u.pk != getattr(item, 'user_id', None)]
        if not people:
            return 0
        # L'e-mail d'abord : la notification de qui l'a reçu naît marquée (`emailed`).
        words = _mailed_words(item, item_name, success, detail)
        mailed = {p.pk for p in people if notify_job(p, app_label, *words)}
        for emailed in (True, False):
            group = [p for p in people if (p.pk in mailed) is emailed]
            if group:
                notify_in_app(group, 'job_done' if success else 'job_failed',
                              _job_title(app_label, item_name, success),
                              body=(detail or '') + ("\n" if detail else '') +
                                   "Card en collaboration : le résultat est aussi celui de son propriétaire.",
                              url=_job_url(item, app_id), app=app_id, item=item, emailed=emailed)
        return len(people)
    except Exception as e:  # pragma: no cover
        logger.warning("notify_job_collaborators a échoué : %s", e)
        return 0


def notify_job_end(item, app_id, app_label, item_name, success, detail='', *, user=None):
    """LA fin d'un traitement — le point unique des tâches (squelette commun, signal de l'imager).

    Pour le PROPRIÉTAIRE : l'e-mail (`notify_job`, préférences `notify_email` + `notify_on`) et,
    depuis le 2026-10-06, la notification DANS WAMA (`notify_on` seul, `wants_in_app_notification`)
    — jusque-là seuls les collaborateurs la recevaient : le propriétaire n'avait que l'e-mail, et
    sans SMTP, rien. Elle DÉSIGNE l'élément (`app`, `item`) : c'est ce que relève la passerelle de
    canaux pour poster la fin dans le fil d'où la tâche a été demandée (`ROADMAP §19.2`).
    Puis ceux qui COLLABORENT (E3). Fail-safe : une notification ne fait jamais échouer une tâche.
    `user` : le destinataire d'un élément qui ne nomme pas son propriétaire — une installation
    (`InstallEvent` vaut pour l'instance) est notifiée à qui l'a demandée (2026-11-06).
    """
    try:
        user = user or getattr(item, 'user', None)
        mailed = notify_job(user, app_label, *_mailed_words(item, item_name, success, detail))
        profile = getattr(user, 'profile', None)
        if profile is not None and profile.wants_in_app_notification(success):
            notify_in_app([user], 'job_done' if success else 'job_failed',
                          _job_title(app_label, item_name, success), body=detail or '',
                          url=_job_url(item, app_id), app=app_id, item=item, emailed=bool(mailed))
        notify_job_collaborators(item, app_label, item_name, success, detail=detail or '',
                                 app_id=app_id)
    except Exception as e:  # pragma: no cover
        logger.warning("notify_job_end a échoué : %s", e)


def notify_job(user, app_label, item_name, success, detail='', url=''):
    """
    Notifie la fin (ou l'échec) d'un traitement, en respectant les préférences du profil.
    - app_label : nom lisible de l'app (ex. « Transcriber »).
    - item_name : nom de l'élément traité.
    - success   : bool.
    - detail    : message court (ex. résumé / cause d'échec).
    - url       : lien absolu vers le résultat (optionnel).
    """
    try:
        if user is None or not getattr(user, 'is_authenticated', True):
            return False
        prof = getattr(user, 'profile', None)
        if prof is None or not prof.wants_notification(success):
            return False
        # Aussitôt seulement : au résumé du jour, la notification dans WAMA y entrera.
        if email_mode(user, 'job_done' if success else 'job_failed') != 'now':
            return False

        state = 'terminé' if success else 'a échoué'
        subject = f"[WAMA] {app_label} — « {item_name} » {state}"
        lines = [
            f"Bonjour {getattr(user, 'username', '')},",
            "",
            f"Votre traitement {app_label} pour « {item_name} » {state}.",
        ]
        if detail:
            lines += ["", detail]
        if url:
            lines += ["", f"Résultat : {url}"]
        lines += ["", "— WAMA"]
        body = "\n".join(lines)
        return notify_user(user, subject, body)
    except Exception as e:  # pragma: no cover
        logger.warning("notify_job a échoué : %s", e)
        return False
