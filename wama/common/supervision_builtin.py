"""Ce qui attend une décision dans le SUBSTRAT — poussé au registre de la supervision
(`common/supervision.py`) depuis `CommonConfig.ready()`, comme `registries_builtin` pour les
registres : les demandes portées par `ObjectGrant` (accès à une card, partage proposé, promotion
d'un élément d'auteur), la file de revue des souvenirs, et les sorties de rôle — celles que le
rôle déclare tranchables ici (une glu du bac à sable, après inspection), et celles qui ne
s'appliquent qu'au terminal.

Chaque lecteur est CELUI qui existe (`sharing.pending_requests`, la lecture de « Mes partages » ;
`store.review_queue`) et chaque geste le service que la page appelle déjà
(`access_requests.answer_any`) : rien n'est re-décidé ici."""
from .supervision import INSPECT, PAGE, TERMINAL, WORD, PendingKind, register


def _request_rows(user, offered: bool) -> list:
    """Les demandes ENTRANTES de `user` (`sharing.pending_requests`), d'une sorte : les partages
    qu'on lui PROPOSE, ou les demandes d'accès sur ses éléments."""
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import request_page_url
    from wama.common.services.sharing import pending_requests
    rows = []
    for found in pending_requests(user)[0]:
        if bool(found.get('verb')) != offered:
            continue
        grant = ObjectGrant(pk=found['id'])
        what = 'la propriété de ' if found['level'] == ObjectGrant(level=ObjectGrant.LEVEL_OWN).get_level_display() else ''
        said = (f"{found['who']} {found['verb']} {what}« {found['label']} »" if offered else
                f"{found['who']} demande « {found['level']} » sur « {found['label']} »")
        rows.append({'id': found['id'], 'label': said, 'detail': found.get('app') or '',
                     'since': found.get('created_at'), 'by': found.get('who') or '',
                     'inspect_url': request_page_url(grant)})
    return rows


def pending_access_requests(user) -> list:
    """Les demandes d'accès sur un élément dont `user` est le PROPRIÉTAIRE. Accepter une demande de
    propriété CÈDE l'élément : la ligne s'inspecte (son lien mène à la demande, où le
    consentement se valide)."""
    return _request_rows(user, offered=False)


def pending_share_offers(user) -> list:
    """Ce qu'on PROPOSE à `user` et qui attend sa réponse : un partage, un retrait, une protection à lever."""
    return _request_rows(user, offered=True)


def pending_promotions(user) -> list:
    """Les promotions au système demandées par un auteur — pour un administrateur, celui qui les
    tranche (`access_requests.answer_promotion`)."""
    from wama.accounts.permissions import is_admin_tier
    if not is_admin_tier(user):
        return []
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import _label, request_page_url, target
    rows = []
    for grant in (ObjectGrant.objects.filter(state=ObjectGrant.STATE_REQUESTED,
                                             level=ObjectGrant.LEVEL_SYSTEM)
                  .select_related('beneficiary')):
        obj = target(grant)
        if obj is not None:
            who = getattr(grant.beneficiary, 'username', '?')
            rows.append({'id': grant.pk, 'since': grant.created_at, 'by': who,
                         'label': f"{who} demande la promotion de « {_label(obj)} »",
                         'detail': obj._meta.verbose_name, 'inspect_url': request_page_url(grant)})
    return rows


def pending_protections(user) -> list:
    """Les protections que plus aucun compte ne tient et qu'on demande de lever — à un administrateur
    (`protection_requests`)."""
    from wama.common.services.access_requests import _label, request_page_url
    from wama.common.services.protection_requests import for_administrators
    return [{'id': grant.pk, 'since': grant.created_at, 'by': getattr(grant.granted_by, 'username', '?'),
             'label': f"{getattr(grant.granted_by, 'username', '?')} demande de lever la protection de « {_label(item)} »",
             'detail': item._meta.verbose_name, 'inspect_url': request_page_url(grant)}
            for grant, item in for_administrators(user)]


def decide_grant(user, item_id, accept: bool) -> dict:
    """Une ligne `ObjectGrant` — demande d'accès, promotion ou partage proposé : le service que la
    page de la demande appelle (`access_requests.answer_any`). Un consentement exigé ne se donne
    pas d'ici : la réponse renvoie à la page de la demande."""
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import (AccessRequestRefused, answer_any,
                                                      request_page_url)
    from wama.common.services.card_transfer import TransferConsentRequired
    from wama.common.services.sharing import RefusDePartage
    grant = ObjectGrant.objects.filter(pk=int(item_id)).first()
    if grant is None:
        return {'done': False, 'reason': 'demande introuvable'}
    try:
        return {'done': True, **answer_any(user, grant, accept)}
    except TransferConsentRequired as exc:
        return {'done': False, 'reason': 'un consentement est à valider sur la page de la demande',
                'inspect_url': request_page_url(grant), 'statement': exc.statement}
    except (AccessRequestRefused, RefusDePartage, PermissionError, ValueError) as exc:
        return {'done': False, 'reason': str(exc)}


def pending_memories(user) -> list:
    """La file de revue des souvenirs de `user` (`memory.store.review_queue`) — UNE ligne, son
    compte : un souvenir se valide sur sa page (un geste personnel, avec sa portée)."""
    from django.urls import reverse

    from wama.common.memory.store import review_queue
    count = review_queue(user).count()
    if not count:
        return []
    return [{'id': 'queue', 'can_decide': False, 'inspect_url': reverse('common:memories'),
             'label': '1 souvenir à valider' if count == 1 else f'{count} souvenirs à valider'}]


def role_output_reading(data: dict, name: str) -> tuple:
    """`(ce que la sortie ferait, sa commande complète, son chemin)` — lus à la déclaration de son rôle
    (`dev_tools.ROLES` : `explains`, `applies`). UNE lecture pour la ligne de la supervision et pour
    sa page d'inspection : elle était écrite deux fois, la seconde dans `common/views.py`."""
    from wama.common.services.dev_tools import OUTPUTS_PATH, ROLES

    from .supervision import _resolve
    spec, plan = ROLES.get(data.get('role')) or {}, {}
    if spec.get('explains'):
        try:
            plan = _resolve(spec['explains'])(data) or {}
        except Exception:
            import logging
            logging.getLogger(__name__).warning(
                "sortie de rôle %s : lecture de ce qu'elle ferait impossible", name, exc_info=True)
    shown = f'{OUTPUTS_PATH}{name}'
    command = (spec.get('applies') or '').replace('<sortie>', shown)
    return plan, (command.replace('<app>', plan['app']) if plan.get('app') else command), shown


def _role_output_rows(user, decided_here: bool) -> list:
    """Les sorties de rôle en attente, d'une sorte : celles qu'un geste DÉCLARÉ tranche ici
    (`ROLES[…]['decides']`), ou celles qui ne s'appliquent qu'au terminal. Les rôles concernés, leur
    commande, ce qu'elle ferait et leur geste se lisent à la déclaration des rôles
    (`dev_tools.ROLES`) : aucun n'est nommé ici. La DERNIÈRE sortie de chaque sujet seule (le nom
    sans son horodatage) : un rôle relancé remplace son brouillon précédent — mesuré le
    2026-12-02, 38 fichiers en attente pour une poignée de sujets.

    Chaque ligne dit CE QUE la commande ferait (`ROLES[…]['explains']`, la lecture des gardes de
    la commande elle-même) : quoi, dans quel fichier, de quelle app — et la commande complète.
    Une sortie que sa commande REFUSERAIT n'attend plus de décision : elle n'est pas montrée
    (2026-12-03, Fabien : « comment je sais ce que ça fait concrètement ? » — trois lignes
    disaient un nom de fichier et `<app>`, dont deux écrites pour des apps réelles, inapplicables)."""
    from wama.accounts.app_access import develops_by_share
    from wama.accounts.permissions import is_admin_tier, is_developer
    developer = is_admin_tier(user) or is_developer(user)
    if not (developer or develops_by_share(user)):
        return []
    import json

    from django.urls import reverse

    from wama.accounts.app_access import can_develop
    from wama.common.services.backend_proposals import outputs_dir, written_at
    from wama.common.services.dev_tools import ROLES
    rows, subjects = [], set()
    for role, spec in ROLES.items():
        if not spec.get('applies') or bool(spec.get('decides')) != decided_here:
            continue
        for path in sorted(outputs_dir().glob(f'{role}_*.json'), reverse=True):
            if path.name.endswith('.manifest.json'):
                continue
            stamp = written_at(path.name)
            subject = path.name[:-len(f'_{stamp}.json')] if stamp else path.name
            if subject in subjects:
                continue
            subjects.add(subject)
            try:
                data = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if data.get('status') != 'PENDING_HUMAN_VALIDATION' or data.get('mode') == 'read':
                continue                         # une réponse en lecture seule ne s'applique pas
            plan, line, _ = role_output_reading({**data, 'role': role}, path.name)
            if plan and not plan.get('applicable', True):
                continue                         # sa commande la refuserait : plus rien à décider
            if not developer and not (plan.get('app') and can_develop(user, plan['app'])):
                continue                         # un partage ne montre que ce qui touche SON app
            rows.append({'id': path.name,
                         # Qui tranche ICI : un administrateur, ou un développeur de l'app visée
                         # (la règle de `dev_sandbox`) ; le geste déclaré le revérifie.
                         'can_decide': decided_here and (
                             is_admin_tier(user) or bool(plan.get('app')
                                                         and can_develop(user, plan['app']))),
                         'inspect_url': reverse('common:role_output', args=[path.name]),
                         'label': plan.get('title') or f'{role} — {path.name}',
                         'detail': (f"{plan['summary']} — commande : {line}"
                                    if plan.get('summary') else line)})
    return rows


def pending_role_outputs(user) -> list:
    """Les sorties de rôle qui attendent d'être appliquées AU TERMINAL — vues ici, jamais
    appliquées (`_role_output_rows`)."""
    return _role_output_rows(user, decided_here=False)


def pending_role_proposals(user) -> list:
    """Les sorties de rôle qu'un geste DÉCLARÉ applique d'ici, après inspection (une glu du bac à
    sable — décision de Fabien, 2026-12-03)."""
    return _role_output_rows(user, decided_here=True)


def decide_role_proposal(user, item_id, accept: bool) -> dict:
    """Applique ou refuse une sortie de rôle par le geste que SON rôle déclare (`decides`)."""
    import json

    from wama.common.services.backend_proposals import outputs_dir
    from wama.common.services.dev_tools import ROLES

    from .supervision import _resolve
    from pathlib import Path
    path = outputs_dir() / Path(str(item_id)).name       # jamais un chemin hors d'outputs/
    try:
        role = json.loads(path.read_text(encoding='utf-8')).get('role')
    except (OSError, ValueError):
        return {'done': False, 'reason': f'sortie illisible : {item_id}'}
    gesture = (ROLES.get(role) or {}).get('decides')
    if not gesture:
        return {'done': False, 'reason': f"le rôle « {role} » ne se tranche pas ici"}
    return _resolve(gesture)(user, path.name, bool(accept))


register(PendingKind('promotion', 'Promotion au système', 'fa-arrow-up-from-bracket', WORD,
                     'wama.common.supervision_builtin:pending_promotions',
                     'wama.common.supervision_builtin:decide_grant'))
register(PendingKind('access_request', "Demande d'accès", 'fa-user-lock', INSPECT,
                     'wama.common.supervision_builtin:pending_access_requests',
                     'wama.common.supervision_builtin:decide_grant'))
register(PendingKind('share_offer', 'Proposition à votre réponse', 'fa-share-nodes', WORD,
                     'wama.common.supervision_builtin:pending_share_offers',
                     'wama.common.supervision_builtin:decide_grant'))
register(PendingKind('protection', 'Protection à lever', 'fa-lock-open', INSPECT,
                     'wama.common.supervision_builtin:pending_protections',
                     'wama.common.supervision_builtin:decide_grant', accept_label='Lever',
                     refuse_label='Garder'))
register(PendingKind('memory', 'Souvenirs à valider', 'fa-brain', PAGE,
                     'wama.common.supervision_builtin:pending_memories',
                     how='la page « Mes souvenirs » (valider, rejeter, décider de la portée)'))
register(PendingKind('role_output', 'Sortie de rôle à appliquer', 'fa-terminal', TERMINAL,
                     'wama.common.supervision_builtin:pending_role_outputs',
                     how="appliquer reste un geste du superviseur, au terminal (la commande est dite)"))
register(PendingKind('role_proposal', "Proposition d'un rôle", 'fa-puzzle-piece', INSPECT,
                     'wama.common.supervision_builtin:pending_role_proposals',
                     'wama.common.supervision_builtin:decide_role_proposal',
                     accept_label='Appliquer'))
