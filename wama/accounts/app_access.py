"""L'ACCÈS à une app par le PARTAGE : la décision, la demande, l'accord, le retrait (2026-11-02 ; modes le 2026-12-30).

LA RÈGLE (Fabien, 2026-12-30) : *« le plus simple est la surcharge des droits sur le cas spécifique que le partage
permet. En lecture seule, l'utilisateur peut utiliser mais pas modifier, en modification, il peut modifier l'app sous sa
propre version, en collaboration, il peut partager les modifications avec l'auteur du partage. »* Un partage ouvre donc
exactement ce que dit son MODE (`sharing.SHARE_MODES`, les mots des cards), pour CETTE app, quel que soit le niveau ou le
métier de la personne. Sans partage, rien ne change :
  - *« une seule règle partout, un dev ne voit que ses propres apps. Admin toutes »* (2026-11-02) ;
  - un compte sans niveau développeur ne voit du bac à sable que ce qu'on lui a partagé, et ses propres versions.
Elle remplace « aux devs seulement, pour le moment : utiliser/tester » (2026-11-02, `REMOVAL_LEDGER R337`).

| mode | l'app partagée | le développement |
|---|---|---|
| lecture | s'ouvre et s'utilise | non |
| modification | idem | sur SA version, née de l'app (`app_sandbox fork`) ; l'originale ne bouge pas |
| collaboration | idem | sur l'app elle-même, avec son auteur ; la retirer et la partager restent à lui |

La DÉCISION vit dans `permissions._app_accessible` (le point unique) ; elle lit ici les faits (`sandbox_facts`). Le DROIT
est une ligne `accounts.AccessGrant` — la demande et le droit sont la même ligne, comme pour une card partagée
(`common.services.access_requests`). Chaque geste prévient dans WAMA (`notify_in_app`) ; la page de la demande est celle
des demandes d'accès (`common/access_request.html`).

Une app PUBLIÉE (`common.services.published_apps`) se partage comme toute ligne d'auteur, à une unité, un projet, tous ou
une personne : elle ouvre l'app en LECTURE, à son adresse à elle.

Une CARD partagée suit la même règle à son échelle : elle s'ouvre à qui la reçoit même si son app lui est fermée, elle
et rien d'autre de l'app (`received_ids`, `opens_received`). En LECTURE, elle se voit, se télécharge et se copie ; la
changer ou la relancer demande un partage en modification ou en collaboration, et vaut tant qu'il dure (`_may_change`).
"""
import contextlib
import contextvars

from django.db import transaction
from django.utils import timezone

from wama.accounts.models import AccessGrant

KIND_APP = 'app'

#: Ce qu'un geste PRÊTE le temps qu'il dure : `(compte, apps)`. Un pipeline partagé tourne en entier chez qui le lance,
#: même quand une de ses apps lui est fermée (`studio.tasks`) ; ailleurs, elle le reste.
_LENT: contextvars.ContextVar = contextvars.ContextVar('wama_lent_apps', default=(None, frozenset()))


@contextlib.contextmanager
def lent(user, apps):
    """`with lent(user, apps):` — ces apps sont ouvertes à `user`, le temps du bloc."""
    token = _LENT.set((getattr(user, 'pk', None), frozenset(apps or ())))
    try:
        yield
    finally:
        _LENT.reset(token)


def lent_now(user) -> frozenset:
    pk, apps = _LENT.get()
    return apps if pk is not None and pk == getattr(user, 'pk', None) else frozenset()


READ, FORK, COLLABORATE = AccessGrant.LEVEL_READ, AccessGrant.LEVEL_FORK, AccessGrant.LEVEL_COLLABORATE


class AccessRefused(Exception):
    """Refus MOTIVÉ d'un geste sur une ligne `AccessGrant`, quelle que soit sa famille (une app
    ici, un rôle métier dans `accounts/role_requests.py`) : le motif est destiné
    à l'utilisateur."""


class AppAccessRefused(AccessRefused):
    """Refus MOTIVÉ : le motif est destiné à l'utilisateur."""


def request_summary(grant) -> dict:
    """Ce que la page d'une demande dit de celle-ci (`common/access_request.html`)."""
    return {'what': f"{_mode(grant.mode)['label']} de l'app « {app_title(grant.element_id)} » ({grant.element_id})",
            'label': app_title(grant.element_id), 'app': grant.element_id,
            'waiting': "du créateur de l'app ou d'un administrateur"}


# ── Les faits ──────────────────────────────────────────────────────────────────────────────────

def sandbox_owners() -> dict:
    """`{label: (développeurs…)}` des apps du registre des bacs à sable — son créateur puis ceux
    qui ont pris part à sa génération (`sandbox.entry_contributors`) ; `()` : ligne de commande.
    Une lecture du registre (mise en cache sur son horodatage, `sandbox.load_registry`)."""
    try:
        from wama.common.sandbox import entry_contributors, load_registry
        return {e.get('label'): tuple(entry_contributors(e)) for e in load_registry()
                if isinstance(e, dict) and e.get('label')}
    except Exception:
        return {}


def _live(user):
    return AccessGrant.in_force().filter(subject_type=AccessGrant.SUBJECT_USER, subject_id=user.pk, kind=KIND_APP,
                                         effect=AccessGrant.EFFECT_ALLOW)


def granted_apps(user, publications: bool = True) -> dict:
    """`{app: mode}` — les apps partagées avec `user` par une ligne en vigueur, le plus large de ses modes ; et, sauf
    `publications=False` (l'app elle-même, dans WAMA), celles qu'on lui a partagées PUBLIÉES : en lecture. Un partage s'adresse à un compte
    CONNECTÉ : rien à lire pour tout autre."""
    if not getattr(user, 'is_authenticated', False) or not getattr(user, 'pk', None):
        return {}
    found, ranks = {}, [READ, FORK, COLLABORATE]
    for app_id, level in _live(user).values_list('element_id', 'level'):
        mode = READ if level == AccessGrant.LEVEL_USE else level
        if mode in ranks and (app_id not in found or ranks.index(mode) > ranks.index(found[app_id])):
            found[app_id] = mode
    from wama.common.services.published_apps import opened_to
    for app_id in (*lent_now(user), *(opened_to(user) if publications else ())):
        found.setdefault(app_id, READ)
    return found


def sandbox_facts(user) -> tuple:
    """`(propriétaires, apps partagées avec user)` — ce que la décision lit ; `accessible_apps` le lit
    UNE fois pour une liste."""
    return sandbox_owners(), granted_apps(user)


def _is_author(user, app_id, owners) -> bool:
    """`user` est-il un auteur de cette app du bac à sable, au titre de développeur — ou parce qu'elle est SA version
    d'une app qu'on lui partageait en modification ? Le partage retiré, sa version lui reste."""
    from wama.accounts.permissions import is_developer
    if getattr(user, 'username', None) not in owners.get(app_id, ()):
        return False
    if is_developer(user):
        return True
    from wama.common.sandbox import own_versions
    return app_id in own_versions()


def sandbox_decision(user, app_id, owners, granted):
    """None si `app_id` n'est pas au bac à sable ; sinon la décision : un administrateur, toutes ;
    un développeur, celles qu'il a créées — seul ou avec d'autres ; toute personne, celles qu'on lui a
    partagées et ses propres versions ; personne d'autre."""
    if app_id not in owners:
        return None
    from wama.accounts.permissions import is_admin_tier
    return is_admin_tier(user) or app_id in granted or _is_author(user, app_id, owners)


# ── Qui partage, qui développe ─────────────────────────────────────────────────────────────────

def _is_sandbox(app_id) -> bool:
    return app_id in sandbox_owners()


def is_shareable(app_id) -> bool:
    """Une app se partage si elle est au bac à sable, ou au catalogue de WAMA."""
    from wama.common.app_registry import APP_CATALOG
    return _is_sandbox(app_id) or app_id in APP_CATALOG


def offered_modes(app_id) -> list:
    """Les modes de partage d'une app (`sharing.SHARE_MODES`). Une app de WAMA ne se modifie que par sa propre version au
    bac à sable : on n'y collabore pas, son code est celui de tout le monde."""
    from wama.common.services.sharing import SHARE_MODES
    return [m for m in SHARE_MODES if _is_sandbox(app_id) or m['key'] != COLLABORATE]


def _mode(key) -> dict:
    from wama.common.services.sharing import share_mode
    return share_mode(key)


#: Ce que chaque mode permet sur une APP, dit à qui le reçoit.
MAY = {
    READ: "vous pouvez l'ouvrir et l'utiliser",
    FORK: "vous pouvez l'ouvrir et l'utiliser, et la modifier sous votre propre version : l'originale ne bouge pas",
    COLLABORATE: "vous pouvez l'ouvrir, l'utiliser et la modifier avec son auteur ; la retirer et la partager restent à lui",
}


def developers_of(app_id) -> list:
    """Les comptes DÉVELOPPEURS d'une app du bac à sable (créateur d'abord), ceux qui existent."""
    from django.contrib.auth import get_user_model
    names = list(sandbox_owners().get(app_id) or ())
    found = {u.username: u for u in get_user_model().objects.filter(username__in=names)}
    return [found[n] for n in names if n in found]


def can_grant(user, app_id) -> bool:
    """PARTAGER une app : son auteur (un développeur qui l'est encore, ou la personne dont c'est la version), un
    administrateur. Une app de WAMA n'a pas d'auteur : un administrateur."""
    from wama.accounts.permissions import is_admin_tier
    if not getattr(user, 'pk', None) or not is_shareable(app_id):
        return False
    return is_admin_tier(user) or _is_author(user, app_id, sandbox_owners())


def can_develop(user, app_id) -> bool:
    """DÉVELOPPER une app du bac à sable (la régénérer, revenir en arrière, écrire sa glu) : son auteur, un
    administrateur, et qui la reçoit en COLLABORATION. La RETIRER reste à qui la partage (`can_grant`)."""
    if not _is_sandbox(app_id):
        return False
    return can_grant(user, app_id) or granted_apps(user).get(app_id) == COLLABORATE


def can_fork(user, app_id) -> bool:
    """Faire SA version d'une app : qui la reçoit en modification, et qui la développe déjà."""
    return is_shareable(app_id) and (granted_apps(user).get(app_id) == FORK or can_develop(user, app_id))


def develops_by_share(user) -> bool:
    """Une personne sans niveau développeur a-t-elle une app à faire évoluer — partagée en modification ou en
    collaboration, ou sa propre version ? C'est ce qui lui ouvre les outils du bac à sable, bornés à ces apps
    (`dev_tools.SHARED_TOOLS`)."""
    if not getattr(user, 'pk', None):
        return False
    from wama.common.sandbox import own_versions
    owners = sandbox_owners()
    return (any(mode != READ for mode in granted_apps(user).values())
            or any(user.get_username() in owners.get(label, ()) for label in own_versions()))


def record_participation(user, app_id) -> None:
    """Le compte qui fait évoluer une app du bac à sable y est NOMMÉ (décision de Fabien, 2026-11-02 : « si plusieurs
    utilisateurs participent à la génération d'une application, l'ensemble des utilisateurs doit apparaître »). Venu par
    un partage en collaboration, il est nommé sans devenir auteur : son droit reste le partage, et part avec lui."""
    from wama.common.sandbox import record_contributor
    shared = not can_grant(user, app_id) and granted_apps(user).get(app_id) == COLLABORATE
    record_contributor(app_id, getattr(user, 'username', ''), shared=shared)


def granters_of(app_id, like=None) -> list:
    """Ceux qu'une demande prévient : les auteurs de l'app, et les
    administrateurs — de la même sorte de compte que `like`, l'auteur de la demande
    (`administrators(like=…)`, 2026-12-24). Les auteurs de l'app ne sont pas filtrés : comme le propriétaire
    d'un élément partagé."""
    from wama.accounts.permissions import administrators
    found, owners = list(administrators(like=like)), sandbox_owners()
    for developer in reversed(developers_of(app_id)):
        if _is_author(developer, app_id, owners) and developer not in found:
            found.insert(0, developer)
    return found


def _check_beneficiary(user, app_id, mode=READ):
    """Une PERSONNE active, qui n'a pas déjà ce que `mode` donne."""
    from wama.accounts.permissions import _app_open_by_policy, is_admin_tier, is_guest_account
    if not is_shareable(app_id):
        raise AppAccessRefused(f"« {app_id} » n'est pas une app qui se partage")
    if mode not in [m['key'] for m in offered_modes(app_id)]:
        raise AppAccessRefused("une app de WAMA se partage en lecture ou en modification : elle ne se modifie que par une "
                               "version au bac à sable" if mode == COLLABORATE else f'mode de partage inconnu : {mode!r}')
    if not user.is_active or is_guest_account(user):
        raise AppAccessRefused("ce compte n'est pas celui d'une personne active")
    if is_admin_tier(user):
        raise AppAccessRefused('un administrateur a déjà accès à toutes les apps')
    if _is_author(user, app_id, sandbox_owners()):
        raise AppAccessRefused(f"« {app_id} » est déjà à {user.get_username()}")
    held = granted_apps(user, publications=False).get(app_id)
    if held == mode or (held is None and mode == READ and _app_open_by_policy(user, app_id, None, sandbox_owners())):
        raise AppAccessRefused(f"{user.get_username()} a déjà cet accès à « {app_id} »")


def find_beneficiary(text, user):
    """La personne à qui partager, par son identifiant ou son adresse e-mail — la règle des cards."""
    from wama.common.services.card_transfer import find_recipient
    from wama.common.services.sharing import RefusDePartage
    try:
        return find_recipient(text, user)
    except RefusDePartage as exc:
        raise AppAccessRefused("c'est vous" if 'déjà votre card' in str(exc) else str(exc))


def app_title(app_id) -> str:
    from wama.common.app_registry import app_identity
    return app_identity(app_id).get('label') or app_id


def request_url(grant) -> str:
    return f'/accounts/app-access/{grant.pk}/'


# ── Les gestes ─────────────────────────────────────────────────────────────────────────────────

def _pending(user, app_id):
    return AccessGrant.objects.filter(
        subject_type=AccessGrant.SUBJECT_USER, subject_id=user.pk, kind=KIND_APP,
        element_id=app_id, state=AccessGrant.STATE_REQUESTED).first()


def request_access(user, app_id, reason: str = '', mode: str = READ) -> AccessGrant:
    """Un développeur DEMANDE une app du bac à sable, dans un mode. Une demande déjà en attente est
    rendue, pas recréée. Ses auteurs et les administrateurs sont prévenus. (Qui n'est pas développeur ne sait pas ce
    que contient le bac à sable : on lui partage une app, il ne la demande pas.)"""
    from wama.accounts.permissions import is_developer
    from wama.common.utils.notifications import notify_in_app
    if not _is_sandbox(app_id):
        raise AppAccessRefused(f"« {app_id} » n'est pas une app du bac à sable")
    if not is_developer(user):
        raise AppAccessRefused("le bac à sable se demande quand on est développeur ; une de ses apps peut vous être "
                               "partagée par son auteur")
    _check_beneficiary(user, app_id, mode)
    grant = _pending(user, app_id)
    if grant is not None and grant.mode == mode:
        return grant
    if grant is not None:                       # il demande autre chose : la même demande, dans le nouveau mode
        grant.level, grant.reason = mode, (reason or '')[:2000] or grant.reason
        grant.save(update_fields=['level', 'reason'])
    else:
        grant = AccessGrant.objects.create(subject_type=AccessGrant.SUBJECT_USER, subject_id=user.pk,
                                           kind=KIND_APP, element_id=app_id, level=mode,
                                           reason=(reason or '')[:2000])
    notify_in_app(granters_of(app_id, like=user), 'access_request',
                  f"{user.get_username()} demande « {app_title(app_id)} »",
                  body=f"App du bac à sable — {_mode(mode)['label'].lower()}. Acceptez ou refusez la demande.",
                  url=request_url(grant), app=app_id)
    return grant


def grant_access(granter, app_id, beneficiary, expires_at=None, mode: str = READ) -> AccessGrant:
    """L'auteur ou un administrateur PARTAGE l'app avec une personne, dans un mode ; une demande en attente
    de cette personne est accordée par le même geste. Un partage déjà en vigueur dans un autre mode le remplace."""
    from wama.common.utils.notifications import notify_in_app
    if not can_grant(granter, app_id):
        raise AppAccessRefused("seuls les auteurs de l'app et les administrateurs la partagent")
    _check_beneficiary(beneficiary, app_id, mode)
    now, before = timezone.now(), granted_apps(beneficiary, publications=False).get(app_id)
    with transaction.atomic():
        # Changer de mode RETIRE l'ancienne ligne : la mémoire garde les deux, comme pour une card.
        _live(beneficiary).filter(element_id=app_id).update(state=AccessGrant.STATE_REVOKED, answered_at=now)
        grant = _pending(beneficiary, app_id) or AccessGrant(
            subject_type=AccessGrant.SUBJECT_USER, subject_id=beneficiary.pk, kind=KIND_APP, element_id=app_id)
        grant.level, grant.state, grant.granted_by, grant.answered_at = mode, AccessGrant.STATE_GRANTED, granter, now
        grant.expires_at = expires_at
        grant.save()
    said = MAY[mode][0].upper() + MAY[mode][1:]
    notify_in_app([beneficiary], 'access_granted',
                  f"{granter.get_username()} " + (f"change votre accès à « {app_title(app_id)} »" if before else
                                                  f"vous partage « {app_title(app_id)} »"),
                  body=f"{_mode(mode)['label']} : {said[0].lower()}{said[1:]}.", url=_app_url(app_id), app=app_id)
    return grant


def answer(granter, grant: AccessGrant, accept: bool, mode: str = '') -> dict:
    """L'auteur ou un administrateur accepte ou refuse une demande en attente — dans le mode demandé, ou celui qu'il
    choisit."""
    from wama.common.utils.notifications import notify_in_app
    if grant.kind != KIND_APP or not can_grant(granter, grant.element_id):
        raise AppAccessRefused("seuls les auteurs de l'app et les administrateurs répondent")
    if grant.state != AccessGrant.STATE_REQUESTED:
        raise AppAccessRefused('cette demande a déjà reçu une réponse')
    beneficiary = grant.subject_user()
    if beneficiary is None:
        raise AppAccessRefused("le compte demandeur n'existe plus")
    if accept:
        return {'state': grant_access(granter, grant.element_id, beneficiary, mode=mode or grant.mode).state}
    from wama.common.services.access_requests import close_request
    close_request(grant, granter, AccessGrant.STATE_REFUSED)
    notify_in_app([beneficiary], 'access_request_refused',
                  f"{granter.get_username()} a refusé votre demande",
                  body=f"« {app_title(grant.element_id)} » (bac à sable) reste fermée.",
                  url=request_url(grant), app=grant.element_id)
    return {'state': grant.state}


def revoke(granter, grant: AccessGrant) -> AccessGrant:
    """L'auteur ou un administrateur RETIRE un partage : effet immédiat (la décision lit
    les droits à chaque geste), un traitement déjà lancé va à son terme. La version que la personne s'est faite lui
    reste, comme pour une card."""
    from wama.common.sandbox import version_of
    from wama.common.utils.notifications import notify_in_app
    if grant.kind != KIND_APP or not can_grant(granter, grant.element_id):
        raise AppAccessRefused("seuls les auteurs de l'app et les administrateurs retirent un partage")
    if grant.state != AccessGrant.STATE_GRANTED:
        raise AppAccessRefused("cet accès n'est pas en vigueur")
    grant.state, grant.answered_at = AccessGrant.STATE_REVOKED, timezone.now()
    grant.save(update_fields=['state', 'answered_at'])
    beneficiary = grant.subject_user()
    if beneficiary is not None:
        own = version_of(beneficiary.get_username(), grant.element_id)
        notify_in_app([beneficiary], 'access_revoked',
                      f"{granter.get_username()} a retiré votre accès à « {app_title(grant.element_id)} »",
                      body="Un traitement déjà lancé va à son terme." + (f" Votre version ({own}) vous reste." if own else ''),
                      app=grant.element_id)
    return grant


def _app_url(app_id) -> str:
    from django.urls import NoReverseMatch, reverse
    from wama.common.app_registry import APP_CATALOG
    try:
        return reverse((APP_CATALOG.get(app_id) or {}).get('url_name') or f'{app_id}:index')
    except NoReverseMatch:
        return ''


# ── Une CARD reçue s'ouvre, son app restant fermée ─────────────────────────────────────────────

#: Le geste (`LineageLink.gesture`) d'une card née d'une app PRÊTÉE par un pipeline partagé : à qui l'a lancé, en lecture.
LENT_GESTURE = 'pipeline.lent'
#: Ce qu'on fait d'un élément sans se servir de son app : le retirer de sa file, le copier. Les vues des fabriques qui les
#: portent le disent par `needs_only_read` ; ici, leurs noms conventionnels, pour l'assistant.
KEPT_GESTURES = frozenset({'delete', 'duplicate', 'batch_delete', 'batch_duplicate'})


def _handed(user, app_id) -> dict:
    """`{type: {numéros}}` — ce qu'on lui a CÉDÉ dans cette app (`card_transfer.keep_handover`)."""
    from wama.common.models import ObjectGrant
    found = {}
    for object_type, pk in ObjectGrant.in_force().filter(
            object_type__startswith=f'{app_id}.', beneficiary=user, level=ObjectGrant.LEVEL_OWN,
            state=ObjectGrant.STATE_GRANTED).values_list('object_type', 'object_id'):
        found.setdefault(object_type, set()).add(pk)
    return found


def _drawn(user, model, pks=None) -> tuple:
    """`({le sien: {l'élément dont il l'a tiré}}, {ceux nés d'une app prêtée})` parmi les éléments de `user` (`pks` : ceux-là)."""
    from django.db.models import Q

    from wama.common.models import LineageLink
    mine = model._default_manager.filter(user=user, **({} if pks is None else {'pk__in': pks})).values_list('pk', flat=True)
    names = [str(pk) for pk in mine]
    sources, lent = {}, set()
    if names:
        app_id = model._meta.app_label
        for pk, source, relation in LineageLink.objects.filter(
                Q(relation__in=(LineageLink.RELATION_COPY, LineageLink.RELATION_FORK), source_app=app_id)
                | Q(relation=LineageLink.RELATION_OUTPUT, gesture=LENT_GESTURE), derived_app=app_id,
                derived_object_type__in=(model.__name__, model._meta.label), derived_object_id__in=names).values_list(
                'derived_object_id', 'source_object_id', 'relation'):
            if relation == LineageLink.RELATION_OUTPUT:
                lent.add(int(pk))
            elif str(source).isdigit():
                sources.setdefault(int(pk), set()).add(int(source))
    return sources, lent


def received_ids(user, app_id) -> dict:
    """`{modèle: {numéros}}` — ce qui, dans l'app `app_id`, s'ouvre à `user` par un partage bien que l'app lui soit
    fermée : les cards et les lots partagés avec lui (à lui, à son unité, à un projet, à tous), ce qu'il en a TIRÉ (sa
    version, sa copie ⧉), ce qu'un pipeline partagé lui a rendu, et ce qu'on lui a cédé. Une card qu'il a faite lui-même
    n'y est pas : un métier retiré ferme l'app et ce qu'il y avait fait."""
    from django.apps import apps
    from django.db.models import Q

    from wama.common.models import ScopedVisibility
    from wama.common.utils.batch_common import batch_model_for, numbers_by_lot
    from wama.common.utils.scoping import listable_by
    if not getattr(user, 'pk', None) or not apps.is_installed(f'wama.{app_id}') and app_id not in apps.app_configs:
        return {}
    models = [m for m in apps.get_app_config(app_id).get_models()
              if issubclass(m, ScopedVisibility) and hasattr(m._default_manager, 'visible_to')]
    if not models:
        return {}
    handed, found = _handed(user, app_id), {}
    for model in models:
        rows = model._default_manager
        opened = set(listable_by(rows.all(), user).exclude(user=user).values_list('pk', flat=True))
        links, lent = _drawn(user, model)
        others = set(rows.filter(pk__in=set().union(*links.values())).exclude(user=user).values_list('pk', flat=True))
        mine = lent | handed.get(model._meta.label, set())
        while more := {pk for pk, sources in links.items() if sources & (others | mine)} - mine:   # la copie de sa copie
            mine |= more
        opened |= set(rows.filter(user=user, pk__in=mine).values_list('pk', flat=True))
        if opened:
            found[model] = opened
    # Le lot de cards toutes ouvertes l'est aussi : celui où une copie, une version ou un résultat vient se ranger.
    for model in list(found):
        lot_model = batch_model_for(model)
        lots = numbers_by_lot(lot_model._default_manager.filter(user=user), model) if lot_model is not None else {}
        if closed := {lot for lot, inside in lots.items() if inside <= found[model]}:
            found.setdefault(lot_model, set()).update(closed)
    # Ce qui ne se partage pas soi-même mais se lit À TRAVERS un élément reçu (une exécution, par son pipeline).
    for model in apps.get_app_config(app_id).get_models():
        through = getattr(model, 'REACHED_THROUGH', '')
        parents = found.get(model._meta.get_field(through).related_model) if through else None
        if parents:
            # Et ce qu'il y a lancé lui-même sans l'enregistrer : un essai sur l'élément reçu.
            reached = Q(**{f'{through}__in': parents}) | Q(**{f'{through}__isnull': True, 'user': user})
            found[model] = set(model._default_manager.filter(reached).values_list('pk', flat=True))
    return found


def _may_change(user, row) -> bool:
    """Le partage permet-il de CHANGER ou de relancer cet élément reçu, son app étant fermée ? Celui d'un autre : en
    modification ou en collaboration. Le sien : cédé, ou tiré d'un élément qu'il peut encore changer — le partage retiré, sa
    version et ses copies lui restent, à lire. Une exécution suit ce qu'elle exécute ; son lot, chacune de ses cards."""
    from wama.common.models import owner_id_of
    from wama.common.utils.batch_common import batch_elements, surface_for_batch_model
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.common.utils.scoping import can_change
    through = getattr(type(row), 'REACHED_THROUGH', '')
    if through:
        reached = getattr(row, through)
        return row.user_id == user.pk and (reached is None or _may_change(user, reached))
    if owner_id_of(row) != user.pk:
        return can_change(user, row)
    if row.pk in _handed(user, row._meta.app_label).get(row._meta.label, ()):
        return True
    if surface := surface_for_batch_model(type(row)):
        inside = list(batch_elements(row, PreviewRegistry.get_model(surface)))
        return bool(inside) and all(_may_change(user, card) for card in inside)
    sources, _lent = _drawn(user, type(row), [row.pk])
    return any(_may_change(user, source) for source in type(row)._default_manager.filter(
        pk__in=sources.get(row.pk, set()) - {row.pk}))


def aimed_model(view, app_id):
    """Le modèle que désigne le numéro d'une adresse de cette app : celui que sa vue DÉCLARE (`element_model`, les fabriques
    communes le posent), sinon la card de l'app — comme `tool_api._aimed_model` pour l'assistant. None quand l'app a
    plusieurs modèles de card : la vue doit le dire."""
    from wama.common.utils.app_modes import surface_app
    from wama.common.utils.detail_registry import DetailRegistry
    declared = getattr(view, 'element_model', None)
    if declared is not None:
        return declared
    cards = {DetailRegistry.get(s)['model'] for s in DetailRegistry.registered_apps() if surface_app(s) == app_id}
    return cards.pop() if len(cards) == 1 else None


def opens_received(user, app_id, ids=None, change: bool = False, model=None) -> bool:
    """Un partage ouvre-t-il quelque chose de cette app FERMÉE à `user` ? `ids` : les numéros que vise le geste — chacun
    doit être celui d'un élément reçu ; None : une lecture (la page ne montre de toute façon que ce qu'il peut voir).
    `change` : le geste change ou relance l'élément (`_may_change`). `model` : ce que le geste vise, quand il le dit — deux
    modèles d'une app ont chacun leur numéro 12."""
    from wama.accounts.permissions import is_guest_account
    if is_guest_account(user):
        return False
    received = received_ids(user, app_id)
    if ids is None:
        return bool(received) and not change
    if model is not None:
        received = {model: received.get(model, set())}
    aimed = {pk: [m for m, known in received.items() if pk in known] for pk in ids}
    if not aimed or not all(aimed.values()):
        return False
    return not change or all(any(_may_change(user, row) for m in models for row in m._default_manager.filter(pk=pk))
                             for pk, models in aimed.items())


# ── Ce que les pages montrent ──────────────────────────────────────────────────────────────────

def grant_row(grant) -> dict:
    user = grant.subject_user()
    return {'id': grant.pk, 'app': grant.element_id, 'app_label': app_title(grant.element_id),
            'who': user.get_username() if user else f'#{grant.subject_id}',
            'mode': _mode(grant.mode), 'level': _mode(grant.mode)['label'], 'state': grant.state,
            'state_label': grant.get_state_display(), 'reason': grant.reason,
            'created_at': grant.created_at, 'since': grant.answered_at or grant.created_at,
            'expires_at': grant.expires_at, 'granted_by': (grant.granted_by.get_username()
                                                           if grant.granted_by else ''),
            'url': request_url(grant)}


def overview(user) -> dict:
    """Pour la page « Partages » : les apps que `user` PARTAGE (auteur, ou
    administrateur : toutes) et avec qui ; celles qu'on LUI a partagées ; les demandes à traiter et
    les siennes en attente."""
    from wama.accounts.permissions import is_admin_tier
    if not getattr(user, 'pk', None):
        return {'shared': [], 'received': [], 'incoming': [], 'outgoing': []}
    owners = sandbox_owners()
    rows = AccessGrant.objects.filter(kind=KIND_APP, subject_type=AccessGrant.SUBJECT_USER)
    live = AccessGrant.in_force().filter(kind=KIND_APP, subject_type=AccessGrant.SUBJECT_USER)
    mine = [a for a in owners if can_grant(user, a)]
    if is_admin_tier(user):
        mine += sorted(set(live.values_list('element_id', flat=True)) - set(mine))
    shared = []
    for app_id in mine:
        persons = [grant_row(g) for g in live.filter(element_id=app_id).order_by('created_at')]
        if persons:
            shared.append({'app': app_id, 'app_label': app_title(app_id), 'persons': persons,
                           'url': _app_url(app_id)})
    received = [{'app': g.element_id, 'app_label': app_title(g.element_id),
                 'owner': ', '.join(owners.get(g.element_id) or ()) or 'administration',
                 'grant': grant_row(g),
                 'url': _app_url(g.element_id)}
                for g in live.filter(subject_id=user.pk)]
    pending = rows.filter(state=AccessGrant.STATE_REQUESTED)
    return {'shared': shared, 'received': received,
            'incoming': [grant_row(g) for g in pending.filter(element_id__in=mine)],
            'outgoing': [grant_row(g) for g in pending.filter(subject_id=user.pk)]}


def share_count(app_id) -> int:
    """Combien de personnes ont un partage en vigueur de cette app."""
    return AccessGrant.in_force().filter(kind=KIND_APP, subject_type=AccessGrant.SUBJECT_USER, element_id=app_id).count()


def requestable_apps(user) -> list:
    """Les apps du bac à sable qu'un DÉVELOPPEUR peut demander (il ne les a pas), avec sa demande
    en attente s'il en a une — ce que le catalogue des apps lui montre fermées."""
    from wama.accounts.permissions import is_admin_tier, is_developer
    if not is_developer(user) or is_admin_tier(user):
        return []
    owners, granted = sandbox_facts(user)
    pending = dict(AccessGrant.objects.filter(
        subject_type=AccessGrant.SUBJECT_USER, subject_id=user.pk, kind=KIND_APP,
        state=AccessGrant.STATE_REQUESTED).values_list('element_id', 'pk'))
    return [{'app': a, 'app_label': app_title(a), 'owner': ', '.join(owners[a]) or 'administration',
             'pending': pending.get(a)}
            for a in sorted(owners) if not sandbox_decision(user, a, owners, granted)]


def share_state(user, app_id) -> dict:
    """Ce que la fiche d'une app dit de son partage à `user` (page Applications) : le mode qu'il a reçu, sa version,
    et s'il peut s'en faire une."""
    from wama.common.sandbox import version_of
    held = granted_apps(user, publications=False).get(app_id)
    own = version_of(getattr(user, 'username', ''), app_id)
    return {'mode': {**_mode(held), 'may': MAY[held]} if held else None, 'own_version': own,
            'own_version_url': _app_url(own) if own else '', 'may_fork': held == FORK and not own}
