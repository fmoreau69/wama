"""DEMANDER un niveau d'accès sur une card reçue — et y RÉPONDRE (2026-10-03, décision de Fabien).

*« Si c'est une card partagée, une ligne permettant les demandes d'appropriation par niveau de
partage : elle affiche l'état coché (lecture seule par exemple) ; s'il coche "demande de
modification", notification à l'utilisateur qui a partagé ; idem pour la collaboration. »* Et :
*« modes grisés, et oui pour la demande de propriété »*.

La demande vit dans `common.ObjectGrant` — *la demande ET le droit sont la même ligne*
(`WAMA_COLLABORATION §4.3`) : `requested`, puis `granted` ou `refused` par le propriétaire.

Ce qui s'accorde : la PROPRIÉTÉ — l'accepter déclenche « Transférer à… » (`card_transfer`, ses gardes et son
consentement compris) — et les MODES de `sharing.SHARE_MODES`, collaboration (2026-10-03) et modification
(2026-12-28). Un mode déclaré `available=False` est refusé ici avec son motif : une demande que le
propriétaire ne pourrait pas accorder serait un faux choix.

Coordonnées : celles du partage (`surface` + pk + `nature` élément | lot). Prévenir : une
notification DANS WAMA (`notify_in_app`) — la cloche de l'en-tête et la fenêtre en bas à droite.
"""
from django.db import transaction
from django.utils import timezone

from wama.common.models import ObjectGrant, owner_id_of


class AccessRequestRefused(Exception):
    """Refus MOTIVÉ : le motif est destiné à l'utilisateur."""


def _mode(key):
    from wama.common.services.sharing import SHARE_MODES
    return next((m for m in SHARE_MODES if m['key'] == key), None)


def target_of(obj):
    """(object_type, object_id) d'une card ou d'un lot."""
    return obj._meta.label, obj.pk


def entry_of(obj):
    """L'ENTRÉE de file d'un élément : son lot, ou lui-même sans lot (un lot est sa propre entrée).
    La COLLABORATION se donne à l'entrée — la même unité que le partage et le rangement : une card
    d'un lot partagé se partage avec son lot."""
    from wama.common.utils.batch_common import batch_of
    try:
        lot = batch_of(obj)
    except Exception:
        lot = None
    return lot or obj


def still_sees(obj, person) -> bool:
    """`person` voit-elle `obj` par ce qu'il lui RESTE : un autre partage à son nom, ou une portée qui la couvre
    (un projet, une unité, le public) ? Lu après un retrait, pour ne pas annoncer un accès perdu qui demeure."""
    return type(obj)._default_manager.visible_to(person).filter(pk=obj.pk).exists()


def _granted(user, objects, level):
    from django.db.models import Q
    if not getattr(user, 'pk', None):
        return None
    q = Q()
    for o in objects:
        q |= Q(object_type=o._meta.label, object_id=o.pk)
    return ObjectGrant.in_force().filter(q, beneficiary=user, level=level).first()


def collaboration_grant(user, obj):
    """Le droit de COLLABORER de `user` sur cet élément (accordé, non expiré), lu sur l'élément ET
    sur son entrée — ou None. C'est la lecture que fait `scoping.editable_or_404`."""
    entry = entry_of(obj)
    objects = [obj] if entry is obj else [obj, entry]
    return _granted(user, objects, ObjectGrant.LEVEL_COLLABORATE)


def cards_worked_on(user, lot) -> tuple:
    """`(celles de `lot` où `user` collabore, celles qu'il a en « Modification », celles qu'il voit)`, en
    identifiants — trois ensembles vides si `lot` n'est pas un lot, ou s'il ne fait que tout y lire. Le lot ne dit
    un droit que si TOUTES ses cards le donnent (`card_transfer.align_lot`) : ceci dit lesquelles."""
    from wama.common.services.card_transfer import lots_among, seen_by
    from wama.common.utils.batch_common import batch_elements
    for _lot, model in lots_among([lot]):
        given: dict = {}
        for pk, level in ObjectGrant.in_force().filter(
                object_type=model._meta.label, beneficiary=user,
                level__in=(ObjectGrant.LEVEL_FORK, ObjectGrant.LEVEL_COLLABORATE)).values_list('object_id', 'level'):
            given.setdefault(level, set()).add(pk)
        if given and set().union(*given.values()) & (inside := {card.pk for card in batch_elements(lot, model)}):
            seen = set(seen_by(user, model, inside))
            shared = given.get(ObjectGrant.LEVEL_COLLABORATE, set()) & seen
            return shared, (given.get(ObjectGrant.LEVEL_FORK, set()) & seen) - shared, seen
    return set(), set(), set()


def record_collaborator_gesture(user, obj, signal: str, detail=None) -> None:
    """Le geste d'un COLLABORATEUR sur la card d'un autre, au journal des faits (`RunOutcome`) —
    E3 (« le journal garde qui a relancé ») et E4 (« le dernier enregistrement gagne, TRACÉ »).
    Rien n'est noté pour le propriétaire : c'est le partage qui rend la question « qui ? » utile.
    Best-effort : une trace manquée ne fait jamais échouer le geste."""
    if getattr(obj, 'user_id', None) == getattr(user, 'pk', None):
        return
    try:
        from wama.common.services.run_outcome import record
        record(obj._meta.app_label, obj, signal, user=user,
               detail={'collaborator': True, 'owner_id': getattr(obj, 'user_id', None),
                       **(detail or {})})
    except Exception:
        pass


def people_at(obj, *levels) -> dict:
    """`{personne: le plus large de `levels` qu'elle a}` sur cet élément (droit accordé sur lui ou sur son entrée ;
    d'un LOT, sur l'une de ses cards — cherché seulement s'il est partagé : sa ligne suit celles de ses cards)."""
    from django.db.models import Q
    from wama.common.services.card_transfer import lots_among
    from wama.common.utils.batch_common import batch_elements
    entry = entry_of(obj)
    q = Q(object_type=obj._meta.label, object_id=obj.pk)
    if entry is not obj:
        q |= Q(object_type=entry._meta.label, object_id=entry.pk)
    elif ObjectGrant.in_force().filter(q, level__in=ObjectGrant.VISIBLE_LEVELS, beneficiary__isnull=False).exists():
        for lot, model in lots_among([obj]):
            q |= Q(object_type=model._meta.label, object_id__in=[c.pk for c in batch_elements(lot, model)])
    held = ObjectGrant.in_force().filter(q, level__in=levels, beneficiary__isnull=False)
    return dict(sorted(held.values_list('beneficiary_id', 'level'),
                       key=lambda row: ObjectGrant.VISIBLE_LEVELS.index(row[1])))


def collaborators_of(obj) -> list:
    """Les personnes qui COLLABORENT sur cet élément (`people_at`)."""
    from django.contrib.auth import get_user_model
    return list(get_user_model().objects.filter(pk__in=people_at(obj, ObjectGrant.LEVEL_COLLABORATE)))


def pending_for(user, obj) -> dict:
    """{niveau: id de la demande} des demandes EN ATTENTE de `user` sur cet élément."""
    object_type, object_id = target_of(obj)
    return dict(ObjectGrant.objects.filter(
        beneficiary=user, object_type=object_type, object_id=object_id,
        state=ObjectGrant.STATE_REQUESTED).values_list('level', 'pk'))


def access_state(user, obj) -> dict:
    """Ce que le menu « Mon accès » d'une card REÇUE affiche : le mode courant (coché), les modes
    déclarés (grisés s'ils n'existent pas encore), et les demandes déjà en attente."""
    from wama.common.services.reception import owner_label
    from wama.common.services.sharing import CURRENT_SHARE_MODE, SHARE_MODES
    from wama.common.services.forks import fork_grant, held
    mode = (ObjectGrant.LEVEL_COLLABORATE if collaboration_grant(user, obj) is not None
            else ObjectGrant.LEVEL_FORK if fork_grant(user, obj) is not None else CURRENT_SHARE_MODE['key'])
    own = held(user, obj) if mode == ObjectGrant.LEVEL_FORK else None
    pending = pending_for(user, obj)
    entry = entry_of(obj)
    if entry is not obj:                       # une demande de collaboration vise l'entrée
        pending.update({k: v for k, v in pending_for(user, entry).items() if k not in pending})
    return {
        'owner': owner_label(obj),
        'mode': mode,
        # Un accès comprend ceux d'en dessous : ils ne se demandent pas.
        'modes': [dict(m) for m in SHARE_MODES[[m['key'] for m in SHARE_MODES].index(mode):]],
        'pending': pending,
        'own_version': own.pk if own is not None else None,
    }


def request_access(user, obj, level: str, surface: str = '') -> ObjectGrant:
    """`user` DEMANDE `level` sur `obj` (une card ou un lot qu'on lui a partagé). Une demande déjà
    en attente n'est pas recréée : elle est rendue. Le propriétaire est prévenu dans WAMA."""
    from wama.common.services.reception import NotReceived, _check_received
    from wama.common.utils.notifications import notify_in_app
    if level != ObjectGrant.LEVEL_OWN:
        mode = _mode(level)
        if mode is None:
            raise AccessRequestRefused('niveau inconnu')
        if not mode['available']:
            raise AccessRequestRefused(f"le mode « {mode['label']} » n'existe pas encore")
    try:
        _check_received(user, obj)
    except NotReceived as exc:
        raise AccessRequestRefused(str(exc)) from exc
    if level in (ObjectGrant.LEVEL_FORK, ObjectGrant.LEVEL_COLLABORATE):
        from wama.common.services.forks import fork_grant
        if collaboration_grant(user, obj) is not None:
            raise AccessRequestRefused('vous collaborez déjà sur cet élément')
        if level == ObjectGrant.LEVEL_FORK and fork_grant(user, obj) is not None:
            raise AccessRequestRefused('vous avez déjà cet élément en modification')
        obj = entry_of(obj)                    # un mode se donne à l'ENTRÉE (le lot)
    object_type, object_id = target_of(obj)
    existing = ObjectGrant.objects.filter(beneficiary=user, object_type=object_type,
                                          object_id=object_id, level=level,
                                          state=ObjectGrant.STATE_REQUESTED).first()
    if existing is not None:
        return existing
    grant = ObjectGrant.objects.create(object_type=object_type, object_id=object_id,
                                       surface=surface, beneficiary=user, level=level)
    what = ('en devenir propriétaire' if level == ObjectGrant.LEVEL_OWN
            else 'travailler sur sa propre version (mode « Modification »)' if level == ObjectGrant.LEVEL_FORK
            else f"collaborer (mode « {_mode(level)['label']} »)")
    notify_in_app([obj.user], 'access_request',
                  f"{user.username} demande à {what}",
                  body=f"« {_label(obj)} » ({obj._meta.app_label}). Acceptez ou refusez la demande.",
                  url=f'/common/requests/{grant.pk}/')
    return grant


def target(grant):
    """L'élément que vise une demande, ou None s'il a disparu."""
    from django.apps import apps
    try:
        model = apps.get_model(grant.object_type)
    except (LookupError, ValueError):
        return None
    return model._default_manager.filter(pk=grant.object_id).first()


#: Les modes qui s'accordent sur demande et s'écrivent sur les cards (`card_transfer.settle_right`).
SETTLED = (ObjectGrant.LEVEL_FORK, ObjectGrant.LEVEL_COLLABORATE)


def answer(owner, grant: ObjectGrant, accept: bool, consent: bool = False) -> dict:
    """Le PROPRIÉTAIRE accepte ou refuse. Accepter la propriété CÈDE l'élément au demandeur
    (`card_transfer`) — ses gardes valent : rien en cours, consentement si l'élément porte une
    personne (`TransferConsentRequired` remonte, la page le fait valider). Rend un compte-rendu."""
    from wama.common.services.card_transfer import transfer_card, transfer_lot
    from wama.common.utils.batch_common import batch_model_for_app
    from wama.common.utils.notifications import _job_url, notify_in_app
    from wama.common.utils.preview_registry import PreviewRegistry
    obj = target(grant)
    if obj is None:
        raise AccessRequestRefused("l'élément demandé n'existe plus")
    if owner_id_of(obj) != owner.pk:
        raise AccessRequestRefused('seul le propriétaire répond à une demande')
    if grant.state != ObjectGrant.STATE_REQUESTED:
        raise AccessRequestRefused('cette demande a déjà reçu une réponse')
    report, worked = {}, []
    if accept:
        mode = _mode(grant.level)
        if grant.level == ObjectGrant.LEVEL_OWN:
            is_lot = batch_model_for_app(grant.surface) is type(obj) if grant.surface else False
            if is_lot:
                report = transfer_lot(owner, obj, PreviewRegistry.get_model(grant.surface),
                                      grant.beneficiary, consent=consent)
            else:
                report = transfer_card(owner, obj, grant.beneficiary, consent=consent)
        elif mode is None or not mode['available']:
            raise AccessRequestRefused("ce mode n'existe pas encore : la demande ne peut être accordée")
        elif grant.level in SETTLED:
            from wama.common.services.card_transfer import seen_in
            if not seen_in(obj, grant.beneficiary):
                raise AccessRequestRefused(f"« {_label(obj)} » n'est plus partagé avec {grant.beneficiary.username} : "
                                           "partagez-le d'abord, puis acceptez la demande")
    with transaction.atomic():
        grant.state = ObjectGrant.STATE_GRANTED if accept else ObjectGrant.STATE_REFUSED
        grant.granted_by = owner
        grant.answered_at = timezone.now()
        grant.save(update_fields=['state', 'granted_by', 'answered_at'])
        if accept and grant.level in SETTLED:
            from wama.common.services import fork_follow
            from wama.common.services.card_transfer import settle_right
            from wama.common.services.sharing import follow_content
            worked = settle_right(grant, obj, owner)
            follow_content(obj, grant.beneficiary)
            fork_follow.right_given([obj])
    if not accept:
        notify_in_app([grant.beneficiary], 'access_request_refused',
                      f"{owner.username} a refusé votre demande",
                      body=f"« {_label(obj)} » ({obj._meta.app_label}) reste à {owner.username}.",
                      url=_job_url(obj))
    elif grant.level in SETTLED:
        notify_in_app([grant.beneficiary], 'access_granted',
                      f"{owner.username} vous a accordé la {_mode(grant.level)['label'].lower()}",
                      body=(f"« {_label(obj if len(worked) > 1 else target(grant) or obj)} » ({obj._meta.app_label})"
                            + (f", les {len(worked)} cards que vous en voyez" if len(worked) > 1 else '')
                            + f" : {_mode(grant.level)['may']}."),
                      url=_job_url(obj))
    return {'state': grant.state, **report}


def answer_any(user, grant: ObjectGrant, accept: bool, consent: bool = False,
               reason: str = '') -> dict:
    """RÉPONDRE à une ligne `ObjectGrant`, quelle que soit sa nature — la MARQUE décide : un partage
    PROPOSÉ se tranche par son destinataire (`answer_offer`), une PROMOTION par un administrateur
    (`answer_promotion`), une demande d'accès par le propriétaire (`answer`). Un service, lu par la
    page de la demande (`views.api_access_request_answer`), la supervision
    (`supervision_builtin.decide_grant`) et, par elle, l'assistant (`tool_api.decide_pending`) — ce
    choix vivait dans la vue (2026-12-02). Lève les refus motivés de chaque geste. `reason` : le
    motif de la réponse, qu'exige le refus d'un effacement RGPD (`share_removal._answer_erasure`)."""
    if getattr(grant, 'offered', False):
        return answer_offer(user, grant, accept, reason=reason)
    if grant.level == ObjectGrant.LEVEL_SYSTEM:
        try:
            return answer_promotion(user, grant, accept)
        except (PermissionError, ValueError) as exc:
            raise AccessRequestRefused(str(exc)) from exc
    return answer(user, grant, accept, consent=consent)


def withdraw_offers(lines) -> int:
    """Retire les PROPOSITIONS encore sans réponse parmi `lines` (`ObjectGrant`) — l'auteur les
    reprend, ou l'élément disparaît : elles ne se répondent plus. LA clôture d'une proposition,
    pour « retirer » (`revoke`, `share_removal.request_unshare`) et le retrait d'un document du RAG."""
    return lines.filter(state=getattr(ObjectGrant, 'STATE_OFFERED', 'offered')).update(
        state=ObjectGrant.STATE_REVOKED, answered_at=timezone.now())


def _shares_in_force(lines):
    """Parmi `lines`, les droits de LECTURE en vigueur, comme toute lecture des partages
    (`VISIBLE_LEVELS`) : une promotion ACCORDÉE (`level='system'`, à l'auteur) est la trace d'une
    décision, pas un partage — la réécrire « revoked » la perdrait, et préviendrait son auteur à tort
    (relecteur neuf)."""
    return lines.filter(pk__in=ObjectGrant.in_force().values('pk'), level__in=ObjectGrant.VISIBLE_LEVELS)


def open_lines(lines):
    """Parmi `lines` (`ObjectGrant`), celles qu'un élément qui disparaît doit CLORE (`close_lines`) :
    les partages en vigueur, les propositions et les demandes encore sans réponse."""
    from django.db.models import Q
    return lines.filter(Q(pk__in=_shares_in_force(lines).values('pk'))
                        | Q(state__in=(ObjectGrant.STATE_REQUESTED, ObjectGrant.STATE_OFFERED)))


def close_lines(lines, by=None) -> int:
    """CLÔT les lignes d'un élément qui disparaît : partages en vigueur, propositions et demandes
    sans réponse passent « retirées » — et RESTENT : un litige ou une demande RGPD se lit sur elles
    (décision de Fabien et avis du concile du 2026-12-23, `WAMA_COLLABORATION §4.8`). Ne prévient
    personne : `close_all` le fait quand l'élément se lit encore ; le balayage de nuit
    (`process_runs.forget_orphans`), quand il ne se lit plus. Rend le nombre de lignes closes."""
    now = timezone.now()
    closed = _shares_in_force(lines).update(state=ObjectGrant.STATE_REVOKED, answered_at=now)
    closed += withdraw_offers(lines)
    closed += lines.filter(state=ObjectGrant.STATE_REQUESTED).update(
        state=ObjectGrant.STATE_REVOKED, granted_by=by, answered_at=now)
    return closed


def close_all(obj, by=None) -> int:
    """L'élément DISPARAÎT (son auteur ou un administrateur le retire) : tout ce qui le visait se
    clôt — les droits et portées en vigueur sont retirés, les propositions et les demandes encore
    sans réponse (accès, promotion) aussi (`close_lines`) — et chaque personne qui y avait un droit
    est prévenue (écart 6 de `WAMA_COLLABORATION §4.8`, 2026-12-07 : le retrait d'une ligne laissait
    ses partages en vigueur, et le RAG les retirait sans prévenir). Appelé AVANT que la ligne parte :
    son nom et sa famille se lisent encore. `by` vide (2026-12-23) : le retrait d'une card ou d'un lot
    (`sharing.forget`), où l'auteur du geste n'est pas connu. Rend le nombre de lignes closes."""
    from wama.common.services.sharing import _family_label, instance_page
    from wama.common.utils.notifications import notify_in_app
    object_type, object_id = target_of(obj)
    lines = ObjectGrant.objects.filter(object_type=object_type, object_id=object_id)
    persons = [g.beneficiary for g in _shares_in_force(lines).select_related('beneficiary')
               if g.beneficiary_id and g.beneficiary_id != getattr(by, 'pk', None)]
    label, family, page = _label(obj), _family_label(obj), instance_page(obj)
    closed = close_lines(lines, by)
    if persons:
        notify_in_app(persons, 'access_revoked',
                      f"{by.get_username()} a retiré « {label} »" if by else f"« {label} » a été retiré",
                      body=f"{family} : il n'existe plus, il n'est donc plus partagé avec vous.",
                      url=page)
    return closed


def answer_offer(user, grant: ObjectGrant, accept: bool, reason: str = '') -> dict:
    """Le DESTINATAIRE d'une proposition de partage l'accepte ou la refuse (2026-12-01, décision
    de Fabien : « une notification avec acceptation ») — le miroir de `answer`, où c'est le
    propriétaire qui répond à une demande. Accepter met la ligne EN VIGUEUR (`granted`) : l'élément
    lui est partagé à cet instant ; refuser la clôt. Son auteur est prévenu dans les deux cas.

    La ligne est relue VERROUILLÉE : un retrait concurrent de son auteur l'emporte, jamais une
    acceptation qui l'écraserait. L'auteur doit encore posséder l'élément. L'écriture est celle de
    toute réponse (`close_request`), son auteur gardé comme `granted_by` : c'est lui qui accorde."""
    from wama.common.services.sharing import _family_label, instance_page
    from wama.common.utils.notifications import notify_in_app
    if grant.level == ObjectGrant.LEVEL_OWN:
        # La PROPRIÉTÉ d'un élément dont le propriétaire se dessaisit (2026-12-23, marche M1) :
        # l'accepter le cède, la refuser passe au suivant (`card_transfer.answer_cession`).
        # Un PROJET a la sienne (2026-12-29) : proposée à un membre, sans suivant.
        from wama.common.models import Project
        from wama.common.services.card_transfer import answer_cession
        if grant.object_type == Project._meta.label:
            from wama.common.services.projects import answer_transfer
            return answer_transfer(user, grant, accept)
        return answer_cession(user, grant, accept)
    if grant.level in getattr(ObjectGrant, 'REMOVAL_LEVELS', ('remove',)):
        # Le RETRAIT POUR TOUS d'un élément partagé (2026-12-23, marche M2), et le RETRAIT D'UN PARTAGE
        # (`unshare`, le même soir) : son destinataire, ou un administrateur en arbitrage, y consent ou
        # non (`share_removal.answer_removal`).
        from wama.common.services.share_removal import answer_removal
        return answer_removal(user, grant, accept, reason=reason)
    from wama.common.services import protection_requests
    if grant.level == protection_requests.LEVEL:
        return protection_requests.answer(user, grant, accept)
    with transaction.atomic():
        grant = ObjectGrant.objects.select_for_update().get(pk=grant.pk)
        if not grant.offered or grant.state != ObjectGrant.STATE_OFFERED:
            raise AccessRequestRefused('cette proposition a déjà reçu une réponse')
        if grant.beneficiary_id != getattr(user, 'pk', None):
            raise AccessRequestRefused('seul son destinataire répond à une proposition')
        obj = target(grant)
        if obj is None or owner_id_of(obj) != grant.granted_by_id:
            raise AccessRequestRefused("l'élément proposé n'est plus à partager")
        if accept and grant.expires_at is not None and grant.expires_at <= timezone.now():
            raise AccessRequestRefused("l'échéance de ce partage est passée")
        close_request(grant, grant.granted_by,
                      ObjectGrant.STATE_GRANTED if accept else ObjectGrant.STATE_REFUSED)
        if accept:
            from wama.common.services.binder_sharing import accepted
            accepted(obj, user)
    if grant.granted_by_id:
        notify_in_app([grant.granted_by], 'share_accepted' if accept else 'share_declined',
                      f"{user.username} a {'accepté' if accept else 'refusé'} votre proposition",
                      body=f"« {_label(obj)} » ({_family_label(obj)}).",
                      url=instance_page(obj) or request_page_url(grant))
    return {'state': grant.state}


def _covered_lines(grant, obj):
    """Les lignes que `grant` entraîne avec lui (même personne, en vigueur, quel qu'en soit le mode : un lot peut
    dire « lecture » d'une card où l'on collabore, `card_transfer.align_lot`) : sur un
    LOT, celles de ses éléments ; sur un ÉLÉMENT, celle de son lot — si aucun autre élément du lot
    ne reste partagé à cette personne. C'est le miroir du partage, qui écrit aux deux niveaux
    (`sharing.share_with_person`) : retirer l'un sans l'autre laisserait un lot vide, ou une card
    lisible par son adresse et absente de la file."""
    from django.db.models import Q
    from wama.common.utils.batch_common import batch_elements, batch_model_for
    from wama.common.utils.preview_registry import PreviewRegistry
    # Un droit donné par un classeur n'entraîne que ceux du même classeur, un partage direct que les siens.
    same = ObjectGrant.in_force().filter(beneficiary_id=grant.beneficiary_id, level__in=ObjectGrant.VISIBLE_LEVELS,
                                         through_binder_id=grant.through_binder_id).exclude(pk=grant.pk)
    element_model = PreviewRegistry.get_model(grant.surface) if grant.surface else None
    if element_model is not None and type(obj) is batch_model_for(element_model):
        ids = [e.pk for e in batch_elements(obj, element_model)]
        return list(same.filter(Q(object_type=element_model._meta.label, object_id__in=ids)
                                | Q(object_type=obj._meta.label, object_id=obj.pk)))
    lot, here = entry_of(obj), Q(object_type=obj._meta.label, object_id=obj.pk)
    others = [e.pk for e in batch_elements(lot, type(obj)) if e.pk != obj.pk] if lot is not obj else []
    if lot is obj or (others and same.filter(object_type=obj._meta.label, object_id__in=others).exists()):
        return list(same.filter(here))
    return list(same.filter(here | Q(object_type=lot._meta.label, object_id=lot.pk)))


#: Ce que dit le refus de retirer un partage TRANSMIS (`transmitted`).
TRANSMITTED_REFUSAL = ("partage transmis par l'ancien propriétaire : il ne se retire qu'avec l'accord "
                       "de qui l'a reçu — « Retirer pour tous » le lui demande")


def transmitted(grant, obj) -> bool:
    """Ce droit à une PERSONNE a-t-il été TRANSMIS avec l'élément — accordé par un propriétaire
    d'avant (`granted_by`), l'élément ayant depuis changé de main (`card_transfer`, cession gardant
    les partages) ? Décision de Fabien du 2026-12-23 : l'héritier hérite d'une OBLIGATION, pas d'un
    pouvoir — il ne voit pas qui l'a reçu, et ne le retire qu'avec son accord (`share_removal`)."""
    return bool(grant.beneficiary_id and grant.granted_by_id
                and grant.granted_by_id != owner_id_of(obj))


def revoke(owner, grant: ObjectGrant, *, notify: bool = True, consented: bool = False) -> ObjectGrant:
    """Le PROPRIÉTAIRE retire un droit (E5, décision de Fabien 2026-10-03) : effet IMMÉDIAT sur les
    gestes suivants (les contrôles lisent les droits à chaque geste), un traitement déjà lancé va à
    son terme, le bénéficiaire est prévenu (`notify`). Les lignes que le droit couvrait au lot ou à
    ses éléments partent avec lui (`_covered_lines`).

    Depuis le 2026-12-23 (décision de Fabien : « l'accord aussi pour Retirer le partage »), un droit
    EN VIGUEUR ne se retire plus d'un geste du propriétaire : celui-ci DEMANDE son retrait
    (`share_removal.request_unshare`), et c'est cette fonction qui l'applique une fois l'accord donné
    (`consented`) — un droit transmis compris. Seule une proposition sans réponse se retire sans
    accord."""
    from wama.common.utils.notifications import _job_url, notify_in_app
    obj = target(grant)
    if obj is None or owner_id_of(obj) != owner.pk:
        raise AccessRequestRefused('seul le propriétaire retire un droit')
    if grant.state == getattr(ObjectGrant, 'STATE_OFFERED', 'offered'):
        # Une PROPOSITION encore sans réponse (2026-12-01) : elle se retire, rien n'était vu.
        withdraw_offers(ObjectGrant.objects.filter(pk=grant.pk))
        grant.refresh_from_db()
        return grant
    if grant.state != ObjectGrant.STATE_GRANTED:
        raise AccessRequestRefused("ce droit n'est pas en vigueur")
    if transmitted(grant, obj) and not consented:
        raise AccessRequestRefused(TRANSMITTED_REFUSAL)
    now, lot = timezone.now(), entry_of(obj)
    with transaction.atomic():
        if lot is not obj:
            from wama.common.services.card_transfer import align_lot, carry_rights
            # Ce que le lot seul donnait reste aux autres cards — pas à celle qu'on lui retire.
            carry_rights([lot], type(obj), taken=(grant.beneficiary_id, obj.pk))
        covered = _covered_lines(grant, obj)
        grant.state = ObjectGrant.STATE_REVOKED
        grant.answered_at = now
        grant.save(update_fields=['state', 'answered_at'])
        ObjectGrant.objects.filter(pk__in=[g.pk for g in covered]).update(
            state=ObjectGrant.STATE_REVOKED, answered_at=now)
        if lot is not obj:
            align_lot(lot, type(obj), owner)      # une card de moins : le lot ne dit que ce qu'il en reste
        from wama.common.services.sharing import follow_content
        follow_content(obj, grant.beneficiary)    # un classeur : ce qu'il donnait à cette personne suit
    if notify:
        notify_in_app([grant.beneficiary], 'access_revoked',
                      f"{owner.username} a retiré votre droit de {grant.get_level_display().lower()}",
                      body=(f"« {_label(obj)} » ({obj._meta.app_label}) : "
                            + ("vous la voyez encore, sans pouvoir la modifier. "
                               if still_sees(obj, grant.beneficiary)
                               else "elle n'est plus partagée avec vous. ")
                            + "Un traitement déjà lancé va à son terme."),
                      url=_job_url(obj))
    return grant


# ── La PROMOTION au système d'un élément d'auteur (`ROADMAP §29` étape 6a, 2026-10-20) ─────────
# Demande de Fabien : *« des boutons de modération, avec notification systématique aux
# administrateurs pour se rendre directement à la demande, l'inspecter, puis la valider ou la
# refuser — quelque chose d'universel, uniforme et aligné sur le fonctionnement de WAMA »*.
# C'est le circuit des demandes d'accès, à une différence près : la demande est tranchée par un
# ADMINISTRATEUR (décision b), pas par le propriétaire. Même ligne (`ObjectGrant`, niveau
# `system`), même page (`/common/requests/<pk>/`), mêmes boutons dans la cloche. Les familles se
# lisent aux registres portés (`sharing.catalogue_owned_rows`) : aucune n'est nommée ici.

def promotion_family(row):
    """Le registre porté de la ligne, si elle peut devenir système (propriétaire facultatif) ;
    None sinon — une fonction d'utilisateur, au propriétaire obligatoire, entre au catalogue CODE
    par un geste de développement, pas par une promotion."""
    from django.core.exceptions import FieldDoesNotExist
    from wama.common.registries import family_of
    registry = family_of(row)                 # par sa table, et par son kind pour un manifeste
    if registry is None:
        return None
    try:
        return registry if type(row)._meta.get_field('owner').null else None
    except FieldDoesNotExist:                 # une instance (`user`) n'est pas un élément d'auteur
        return None


def pending_promotion(row):
    """La demande de promotion EN ATTENTE de cette ligne, ou None."""
    object_type, object_id = target_of(row)
    return ObjectGrant.objects.filter(object_type=object_type, object_id=object_id,
                                      level=ObjectGrant.LEVEL_SYSTEM,
                                      state=ObjectGrant.STATE_REQUESTED).first()


def promotion_validators(like=None) -> list:
    """Les comptes qui VALIDENT une promotion : les administrateurs — la demande n'arrive qu'à
    ceux qui peuvent y répondre. La lecture commune (`permissions.administrators`), celle de la
    modération des comptes aussi depuis l'unification du 2026-10-21. `like` : l'auteur de la
    demande — seuls les administrateurs de sa sorte de compte (2026-12-24)."""
    from wama.accounts.permissions import administrators
    return administrators(like=like)


def request_page_url(grant) -> str:
    from django.urls import reverse
    return reverse('common:access_request', args=[grant.pk])


def request_promotion(user, row) -> ObjectGrant:
    """L'AUTEUR demande que sa ligne devienne système ; les administrateurs de sa sorte de compte
    sont prévenus (`promotion_validators(like=…)`), la notification mène à la demande. Une demande
    déjà en attente est rendue, pas recréée."""
    from wama.common.utils.notifications import notify_in_app
    registry = promotion_family(row)
    if registry is None:
        raise AccessRequestRefused("cet élément ne devient pas système par une promotion")
    if row.owner_id is None:
        raise AccessRequestRefused("cet élément est déjà système")
    if row.owner_id != getattr(user, 'pk', None):
        raise AccessRequestRefused("seul son auteur demande sa promotion")
    from wama.common.services.protection import told_of
    if told := told_of([row]):
        raise AccessRequestRefused(f"{told} : levez sa protection avant de le proposer à tous")
    existing = pending_promotion(row)
    if existing is not None:
        return existing
    object_type, object_id = target_of(row)
    grant = ObjectGrant.objects.create(object_type=object_type, object_id=object_id,
                                       beneficiary=user, level=ObjectGrant.LEVEL_SYSTEM)
    notify_in_app(promotion_validators(like=user), 'promotion_requested',
                  f"{user.get_username()} demande la promotion de « {_label(row)} »",
                  body=(f"{registry.label} : le rendre système le partage à tous, sans "
                        "propriétaire ; son auteur reste cité. Inspectez puis validez ou refusez."),
                  url=request_page_url(grant))
    return grant


def answer_promotion(admin, grant: ObjectGrant, accept: bool) -> dict:
    """Un ADMINISTRATEUR valide (l'élément devient système, `ownership.promote_element`) ou refuse
    (il reste à son auteur). L'auteur est prévenu dans les deux cas."""
    from wama.accounts.permissions import is_admin_tier
    from wama.common.manifests.ownership import promote_element
    from wama.common.utils.notifications import notify_in_app
    if not is_admin_tier(admin):
        raise AccessRequestRefused("seul un administrateur tranche une promotion")
    if grant.level != ObjectGrant.LEVEL_SYSTEM:
        raise AccessRequestRefused("ce n'est pas une demande de promotion")
    if grant.state != ObjectGrant.STATE_REQUESTED:
        raise AccessRequestRefused('cette demande a déjà reçu une réponse')
    row = target(grant)
    if row is None:
        raise AccessRequestRefused("l'élément demandé n'existe plus")
    if accept:
        promote_element(admin, row)            # ferme la demande (`close_promotion`)
        grant.refresh_from_db()
    else:
        close_request(grant, admin, ObjectGrant.STATE_REFUSED)
        notify_in_app([grant.beneficiary], 'promotion_refused',
                      f"{admin.get_username()} a refusé la promotion de « {_label(row)} »",
                      body="L'élément reste à vous, avec sa portée.",
                      url=request_page_url(grant))
    return {'state': grant.state}


def close_promotion(row, admin) -> None:
    """L'élément vient de devenir système (« Valider » ici, ou « Rendre système » sur sa page) :
    sa demande en attente est ACCORDÉE et son auteur prévenu."""
    from wama.common.utils.notifications import notify_in_app
    grant = pending_promotion(row)
    if grant is None:
        return
    close_request(grant, admin, ObjectGrant.STATE_GRANTED)
    notify_in_app([grant.beneficiary], 'promotion_granted',
                  f"« {_label(row)} » est devenu système",
                  body=f"Validé par {admin.get_username()} ; vous restez cité comme auteur.",
                  url=request_page_url(grant))


def close_request(grant, by, state) -> None:
    """RÉPONDRE à une demande : son état, qui a répondu, quand — l'écriture de toute ligne de
    demande, qu'elle porte sur une card (`common.ObjectGrant`) ou sur un élément du catalogue (une
    app du bac à sable, un rôle métier : `accounts.AccessGrant`) ; les deux modèles partagent ce
    vocabulaire pour que la demande et sa réponse soient le même geste (2026-11-26 : `role_requests`
    et `app_access` la recopiaient)."""
    grant.state, grant.granted_by, grant.answered_at = state, by, timezone.now()
    grant.save(update_fields=['state', 'granted_by', 'answered_at'])


def _label(obj) -> str:
    """Le nom d'un élément dans une notification ou une page. Un LOT (la cible d'une collaboration)
    se dit par son TITRE — « lot « interview_03.wav » (3 cards) », le titre de sa card mère
    (`batch_identity`, 2026-10-19) —, sinon « lot #N (k cards) » ; le libellé d'une card y
    donnait « #N », illisible."""
    from wama.common.services.card_transfer import _label as transfer_label
    from wama.common.services.sharing import element_family
    # Un élément de FAMILLE (skill, prononciation, agencement…) se dit par son nom, sinon comme son
    # modèle se nomme (« ENA_CASA (fr) ») — ce que « Mes partages » en disait avant la modale.
    if element_family(obj) is not None:
        return str(getattr(obj, 'name', '') or obj)
    named = any(getattr(obj, n, None) for n in ('name', 'filename', 'input_filename'))
    if not named and hasattr(obj, 'total'):        # un lot : un total, pas de nom de fichier
        from wama.common.services.batch_identity import identity_of
        total = getattr(obj, 'total', None)
        title = identity_of(obj).get('title')
        return ((f"lot « {title} »" if title else f"lot #{obj.pk}")
                + (f" ({total} card{'s' if total and total > 1 else ''})" if total is not None else ''))
    return transfer_label(obj)
