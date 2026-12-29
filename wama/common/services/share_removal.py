"""Le RETRAIT d'un partage, ou d'un élément pour tous ceux qui l'ont reçu — marche M2 de
`WAMA_COLLABORATION §4.8` (2026-12-23), et le retrait d'UN partage, sur accord lui aussi.

Décisions de Fabien du 2026-12-23 : *supprimer, pour le propriétaire, ne retire que SON accès*
(marche M1, `card_transfer` § « SE DESSAISIR ») ; retirer l'élément AUSSI chez ceux qui l'ont reçu
(« Supprimer pour tous… », niveau `remove`) est un geste EXPLICITE, une DEMANDE à laquelle chaque
partage consent, pris séparément (jamais leur union). Le soir même : *« l'accord aussi pour Retirer le
partage »* — retirer un partage en vigueur (le « retirer » d'une personne, « Retirer le partage », une
portée qu'on resserre) est la même demande (niveau `unshare`) ; accordée, elle retire ce partage-là et
l'élément reste à son propriétaire. Une proposition encore sans réponse se retire toujours aussitôt :
rien n'était vu.
  • un partage à un NIVEAU (portée unité, projet, public) consent par ses RESPONSABLES (marche M3,
    `accounts.permissions.level_managers` : ceux de l'unité ou de sa parente la plus proche, le
    responsable du projet), à défaut par un administrateur. Pour un retrait pour tous, il parle pour
    les membres du niveau, y compris ceux qui l'avaient reçu personnellement (« le niveau tient la
    priorité ») ; le retrait d'un partage ne retire que la portée. Le propriétaire qui est lui-même
    responsable du niveau en est la voix : il n'a pas à se demander son propre accord ;
  • chaque personne hors du niveau consent elle-même.
Un REFUS, ou le silence au-delà du délai (`share_answer_days`, relance à `share_reminder_days`), fait
d'une demande à une personne un LITIGE : un administrateur tranche (« le retrait non consenti passe à
un administrateur » ; jamais « le silence vaut accord », écarté par le concile). L'arbitrage a son
délai (`share_arbitration_days`, 30 jours, relance des administrateurs à `share_reminder_days`) : sans
décision, le retrait est REFUSÉ et l'accès reste. Le niveau qui refuse ou se tait garde l'élément.
Chaque réponse est dite à l'auteur de la demande, avec le NOM de qui a répondu ou tranché.

Retrait pour tous, quand plus rien n'attend : retiré chez tous → l'élément est SUPPRIMÉ, par le geste
de retrait de sa file (`batch_views.discard_entry`) ; gardé par certains → son propriétaire s'en
DESSAISIT (M1), la reprise leur est proposée.

La demande est une ligne `ObjectGrant` (`offered`, son auteur en `granted_by`) posée sur l'ENTRÉE
visée, comme la cession de M1 : la même page, la même réponse (`access_requests.answer_offer`), la même
cloche. Un retrait pour tous sort l'élément de la file de son propriétaire tant qu'il attend
(`ObjectGrant.relinquished_ids`) ; le retrait d'un partage, non. `answered_at` d'une ligne passée en
arbitrage date ce passage, d'où part le délai de l'arbitre.

L'EFFACEMENT RGPD (2026-12-24, décision de Fabien ; niveau `erase`) : le propriétaire demande
l'effacement de SON élément — ni accord des destinataires, ni héritier, ni dessaisissement. UN
administrateur le valide (le premier qui répond) dans le mois du RGPD (`erasure_answer_days`, relance
à `share_reminder_days`) ; au-delà, il se fait. Il se fait aussitôt quand son propriétaire est
administrateur, quand l'élément n'est plus partagé, ou quand personne d'autre ne s'en est servi
(`used_by_others`). Effacé (`erase`) : la card ou le lot, leurs versions et traces, les documents du
RAG tirés de lui chez tout le monde et les fichiers qu'il possède partent ; chacun de ceux qui l'avaient
est prévenu. Restent les lignes de partage closes (qui, quand — aucun contenu), pour un litige.
"""
import logging
import os
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from wama.common.services.card_transfer import place_of

logger = logging.getLogger(__name__)

REQUEST_KIND, REMINDER_KIND = 'removal_requested', 'removal_reminder'
ARBITRATION_KIND, ANSWERED_KIND = 'removal_arbitration', 'removal_answered'
ARBITRATION_REMINDER_KIND = 'removal_arbitration_reminder'
#: L'effacement RGPD : à valider (administrateurs), sa relance, son issue pour son auteur.
ERASURE_KIND, ERASURE_REMINDER_KIND = 'erasure_requested', 'erasure_reminder'
ERASURE_DONE_KIND, ERASURE_REFUSED_KIND = 'erasure_done', 'erasure_refused'
#: Une demande au nom d'un NIVEAU sans responsable : elle va aux administrateurs — de la famille des
#: arbitrages (dans WAMA seulement, par défaut), le premier qui répond tranche pour tous.
LEVEL_ADMIN_KIND = 'removal_level_admin'


def may_arbitrate(user, grant) -> bool:
    """Un ADMINISTRATEUR tranche un retrait en arbitrage, ou valide un effacement — jamais son
    auteur, ni la personne qu'il vise : on ne tranche pas son propre litige. LA règle, lue par la
    réponse, la page de la demande et les boutons de la cloche."""
    from wama.accounts.permissions import is_admin_tier
    return (is_admin_tier(user)
            and getattr(user, 'pk', None) not in (grant.granted_by_id, grant.beneficiary_id))


def _remove():
    from wama.common.models import ObjectGrant
    return ObjectGrant.LEVEL_REMOVE


def _lines(obj, level=None):
    """Les demandes de retrait (`level` : `remove` par défaut) posées sur `obj`, quel qu'en soit
    l'état."""
    from wama.common.models import ObjectGrant
    return ObjectGrant.objects.filter(object_type=obj._meta.label, object_id=obj.pk, offered=True,
                                      level=level or ObjectGrant.LEVEL_REMOVE)


def _open(lines):
    from wama.common.models import ObjectGrant
    return lines.filter(state__in=(ObjectGrant.STATE_OFFERED, ObjectGrant.STATE_REQUESTED))


def removal_pending(obj) -> bool:
    """Le retrait pour tous de `obj` attend-il encore une réponse (d'un partage ou d'un arbitre) ?"""
    return _open(_lines(obj)).exists()


def unshare_pending(obj) -> list:
    """Les demandes de retrait d'un PARTAGE de `obj` qui attendent encore (d'un partage ou d'un
    arbitre)."""
    from wama.common.models import ObjectGrant
    return list(_open(_lines(obj, ObjectGrant.LEVEL_UNSHARE)).select_related('beneficiary'))


def pending_state(entry) -> dict:
    """Ce qui ATTEND sur `entry`, pour sa tuile de la page Partages (2026-12-23, Fabien : « page
    Partages : élément en retrait ») : `{'label': phrase ou '', 'removal': un retrait pour tous
    attend, 'cancellable': une demande de retrait se reprend (`cancel_request`)}` — un retrait pour
    tous (réponses reçues / attendues, arbitrage), un dessaisissement (M1, reprise proposée à qui),
    un retrait de la portée demandé au niveau."""
    from wama.common.models import ObjectGrant
    from wama.common.services.card_transfer import _cession_lines
    erasure = _open(_lines(entry, ObjectGrant.LEVEL_ERASE)).first()
    if erasure is not None:
        return {'label': "Effacement (RGPD) demandé — en attente d'un administrateur",
                'removal': True, 'cancellable': True}
    removal = list(_lines(entry))
    if removal:
        opened = [g for g in removal if g.state in (ObjectGrant.STATE_OFFERED,
                                                    ObjectGrant.STATE_REQUESTED)]
        if opened:
            # La demande EN COURS seule : une demande d'avant s'est close avant qu'elle ne parte, ses
            # lignes ont répondu avant la première ouverte. Une ligne par personne sollicitée : un
            # niveau compte pour UNE réponse.
            start = min(g.created_at for g in opened)
            current = [g for g in removal if g in opened or (g.answered_at and g.answered_at >= start)]
            parties = {(g.visibility or g.beneficiary_id) for g in current}
            waiting = {(g.visibility or g.beneficiary_id) for g in opened}
            label = (f"Retrait pour tous en attente — {len(parties) - len(waiting)}/{len(parties)} "
                     "réponse(s)")
            if any(g.state == ObjectGrant.STATE_REQUESTED for g in opened):
                label += " · en arbitrage"
            return {'label': label, 'removal': True, 'cancellable': True}
    cession = _cession_lines(entry).filter(state=ObjectGrant.STATE_OFFERED).select_related(
        'beneficiary').first()
    if cession is not None:
        return {'label': ("Vous vous en dessaisissez — reprise proposée à "
                          f"{_person_for_owner([entry], cession.beneficiary)}"),
                'removal': False, 'cancellable': False}
    if any(g.visibility for g in unshare_pending(entry)):
        return {'label': "Retrait du partage au niveau demandé", 'removal': False,
                'cancellable': True}
    return {'label': '', 'removal': False, 'cancellable': False}


def _objects(entry, element_model) -> list:
    """L'entrée et, pour un LOT, ses éléments — ce que le retrait touche ensemble."""
    from wama.common.utils.batch_common import batch_elements, batch_model_for
    if element_model is not None and type(entry) is batch_model_for(element_model):
        return [entry, *batch_elements(entry, element_model)]
    return [entry]


def _scope_objects(entry, element_model) -> list:
    """Ce qui porte la PORTÉE de `entry` : un lot et ses éléments, ou une card et son lot — les deux
    écritures de `sharing.partager` / `partager_lot`."""
    from wama.common.utils.batch_common import batch_of
    objects = _objects(entry, element_model)
    if len(objects) == 1:
        lot = batch_of(entry)
        if lot is not None:
            objects.append(lot)
    return objects


def _element_model(grant):
    from wama.common.utils.preview_registry import PreviewRegistry
    return PreviewRegistry.get_model(grant.surface) if grant.surface else None


def _level_voice(owner, entry) -> tuple[bool, list, bool]:
    """Qui répond AU NOM DU NIVEAU de `entry` : `(le propriétaire en est la voix, à qui demander,
    ce sont ses responsables)`. Un propriétaire responsable du niveau n'a pas à se demander son
    accord ; un ADMINISTRATEUR non plus, pour aucun niveau (Fabien, 2026-12-23 : « un administrateur
    n'a pas besoin de validation, c'est lui qui valide »). Sinon le niveau répond par ses responsables,
    à défaut par les administrateurs — le premier qui répond tranche pour tous."""
    from wama.accounts.permissions import is_admin_tier, level_managers
    users, managers = level_managers(entry, like=owner)
    if is_admin_tier(owner) or (managers and any(u.pk == owner.pk for u in users)):
        return True, [], managers
    return False, [u for u in users if u.pk != owner.pk], managers


def _voice_note(owner) -> str:
    """Pourquoi le geste du propriétaire suffit au nom du niveau."""
    from wama.accounts.permissions import is_admin_tier
    return "vous êtes administrateur" if is_admin_tier(owner) else "vous en êtes responsable"


#: Ce qui dit qu'une personne s'est SERVIE d'un élément reçu (journal des faits, `run_outcome`) :
#: elle l'a téléchargé, corrigé, relancé, réglé ou déposé. Un résultat produit, un échec ou une
#: suppression ne disent rien d'elle.
USED_SIGNALS = ('telecharge', 'corrige', 'relance', 'regle', 'depose')


def _uses(objects) -> tuple:
    """Les traces d'USAGE de `objects` (une entrée et ses éléments) : `(faits, gestes, versions)`, trois
    requêtes — le journal des faits (`RunOutcome`, ses gestes d'usage), l'historique des gestes
    d'une card (`CardGesture`) et la filiation d'une version (`LineageLink`, mode « Modification » : le geste
    s'écrit chez elle, l'originale n'en garde aucune trace, 2026-12-28). Se servir du CONTENU qu'un élément emporte (un classeur, 2026-12-26),
    c'est se servir de lui."""
    from django.db.models import Q
    from wama.common.models import CardGesture, LineageLink, RunOutcome
    from wama.common.services import lineage
    from wama.common.services.sharing import content_of
    keys: dict = {}
    everything = []
    for o in objects:
        module = content_of(o)
        for each in (o, *(module.carried_objects(o) if module is not None else ())):
            keys.setdefault(each._meta.object_name, set()).add(each.pk)
            everything.append(each)
    runs, gestures = Q(pk__in=[]), Q(pk__in=[])
    for name, pks in keys.items():
        runs |= Q(object_type=name, object_id__in=pks)
        gestures |= Q(object_type=name, object_id__in=[str(pk) for pk in pks])
    return (RunOutcome.objects.filter(runs, signal__in=USED_SIGNALS),
            CardGesture.objects.filter(gestures),
            lineage.issued_from(everything).filter(relation=LineageLink.RELATION_FORK))


def used_by(objects, person) -> bool:
    """`person` s'est-elle servie de `objects` (une entrée et ses éléments) ? Lu dans les journaux
    qui existent (`_uses`), jamais deviné (Fabien, 2026-12-23 : l'accord ne se demande que pour
    reprendre à une personne ce qu'elle a déjà utilisé ; « autant commencer le plus léger
    possible »). Ouvrir un aperçu n'est tracé nulle part : ce n'est pas un usage ici."""
    if person is None or not objects:
        return False
    return any(traces.filter(user=person).exists() for traces in _uses(objects))


def used_by_others(objects, owner) -> bool:
    """Quelqu'un d'AUTRE que `owner` s'est-il servi de `objects` ? (`_uses`) — sinon son effacement
    RGPD n'enlève rien à personne et se fait aussitôt (2026-12-24)."""
    if not objects:
        return False
    return any(q.exclude(user_id=owner.pk).filter(user__isnull=False).exists()
               for q in _uses(objects))


def copies_by_others(objects, owner) -> list:
    """Les COPIES que d'AUTRES ont faites à partir de `objects` (une entrée et ses éléments) — et les
    copies de ces copies : « Dupliquer » une card reçue, « Envoyer vers » une autre app. Retrouvées
    par la PROVENANCE de leurs fichiers (`InputProvenance`, `kind='app'` : la copie garde l'adresse du
    fichier d'origine, `queue_duplication._copy_files_to`, `media_paths.copy_into_app_input`), lue
    par son index inverse (`provenance.referenced_by`) — et par la FILIATION (`_copies_by_link`,
    2026-12-27) : une copie sans fichier n'a pas de provenance. Une entrée de la table commune des ports
    se retrouve aussi (`port_fields.copy_inputs` écrit sa provenance sous `port_provenance_field`,
    2026-12-24), et l'oublie quand elle est remplacée (`port_fields.forget_port_provenance`).
    La recherche ne part que des fichiers que l'effacement LIBÈRE (`released_files.freed_by`) : un
    fichier qu'une autre card garde (sa propre copie, qui le partage) n'emporte pas les copies faites
    depuis elle (relecture du 2026-12-24). Une copie appartient à un autre que celui dont elle copie,
    et jamais à celui qui efface — les siennes restent à lui, à tout étage. Décision de Fabien du
    2026-12-24 : l'effacement RGPD propose de les emporter."""
    from django.apps import apps
    from wama.common.models import owner_id_of
    from wama.common.services.released_files import freed_by
    from wama.common.utils.provenance import referenced_by
    from wama.common.services.forks import holders_of
    seen = {(o._meta.label, o.pk) for o in objects}
    found = []
    frontier = [(objects, owner.pk)]
    while frontier:
        sources, source_owner = frontier.pop()
        # Celles qui DÉSIGNENT les fichiers de `sources` (les versions, 2026-12-28), puis l'index inverse des
        # provenances (`provenance.referenced_by`), chemin par chemin.
        holders = holders_of(sources, kept_by=(source_owner, owner.pk))
        named = [(c._meta.app_label, c._meta.object_name, c.pk) for c in holders]
        named += [(r.app, r.object_type, r.object_id) for rel in freed_by(sources, along=holders)
                  for r in referenced_by('app', rel) if r.user_id != source_owner]
        for app, object_type, pk in named + _copies_by_link(sources):
            try:
                model = apps.get_model(app, object_type)
            except LookupError:
                continue
            if (model._meta.label, pk) in seen:
                continue
            seen.add((model._meta.label, pk))
            copy = model._default_manager.filter(pk=pk).first()
            holder = owner_id_of(copy) if copy is not None else None
            if holder is None or holder in (source_owner, owner.pk):
                continue
            found.append(copy)
            frontier.append(([copy], holder))
    return found


def _copies_by_link(sources) -> list:
    """`[(app, type, clé)]` — les cards que la FILIATION dit copiées de `sources` et que les fichiers ne
    disent pas (`ROUTE §10.7.17`, marche ④) : celle dont l'ENTRÉE est le résultat d'une de ces cards (le
    lien part quand l'entrée est remplacée, `provenance.sync_input_lineage`), et la copie d'une card SANS
    fichier d'entrée. Une card qui en a un se lit par ses fichiers : sa copie dont l'entrée a été
    remplacée n'en est plus une."""
    from django.db.models import Q
    from wama.common.models import LineageLink
    from wama.common.services import lineage
    from wama.common.utils.file_references import card_files
    from wama.common.utils.port_fields import input_rows
    from wama.common.utils.provenance import is_own_result
    bare = [s for s in sources if not input_rows(s)
            and all(is_own_result(s, name) for _field, name in card_files(s))]
    # La version d'une personne en « Modification » désigne les fichiers MÊMES de l'originale : son lien le dit.
    links = lineage.issued_from(sources).filter(
        relation__in=(LineageLink.RELATION_INPUT, LineageLink.RELATION_FORK))
    if bare:
        links = links | lineage.issued_from(bare).filter(
            Q(relation=LineageLink.RELATION_COPY) | Q(relation=LineageLink.RELATION_EXTRACT))
    return [(link.derived_app, link.derived_object_type, int(link.derived_object_id))
            for link in links.order_by('pk') if link.derived_object_id.isdigit()]


def _level_answerer(managers: bool) -> str:
    return ("ses responsables répondent" if managers else
            "un administrateur répond — le premier qui répond tranche pour tous (le niveau n'a pas "
            "de responsable)")


def _outside_level(owner, entry, objects) -> list:
    """Les personnes qui ont reçu `entry` et que sa portée ne couvre pas, dans l'ordre de partage."""
    from wama.common.models import ScopedVisibility
    from wama.common.services.card_transfer import _covered_by_level, _persons_in_force
    persons = _persons_in_force(objects, exclude=owner)
    if getattr(entry, 'visibility', ScopedVisibility.VIS_PRIVATE) != ScopedVisibility.VIS_PRIVATE:
        persons = [p for p in persons if not _covered_by_level(entry, p)]
    return persons


def _parties(owner, entry, objects) -> list:
    """Les PARTAGES qui doivent consentir à un retrait pour tous, chacun séparément :
    `[(portée ou '', [User, …], responsables)]` — le niveau quand l'élément a une portée (ses
    responsables, à défaut les administrateurs ; vide si le propriétaire en est la voix), puis chaque
    personne que cette portée ne couvre pas et qui s'en est SERVIE (`used_by`) : celle qui ne s'en
    est pas servie le perd sans qu'on lui demande (`request_removal`)."""
    from wama.common.models import ScopedVisibility
    scope = getattr(entry, 'visibility', ScopedVisibility.VIS_PRIVATE)
    parties = []
    if scope != ScopedVisibility.VIS_PRIVATE:
        speaks, users, managers = _level_voice(owner, entry)
        parties.append((scope, None if speaks else users, managers))
    return parties + [('', [p], False) for p in _outside_level(owner, entry, objects)
                      if used_by(objects, p)]


def _days(key=None):
    from wama.accounts import limits
    return limits.general_rule(key or limits.SHARE_ANSWER_DAYS)


def _what(grant) -> str:
    """Ce que demande la ligne, dans une phrase : « le retrait pour tous », « le retrait de son
    partage » ou « l'effacement (RGPD) »."""
    from wama.common.models import ObjectGrant
    return {ObjectGrant.LEVEL_REMOVE: "le retrait pour tous",
            ObjectGrant.LEVEL_ERASE: "l'effacement (RGPD)"}.get(grant.level,
                                                                "le retrait de son partage")


def _who(user) -> str:
    return (user.get_full_name() or user.username) if user is not None else '?'


HIDDEN_PERSON = "une personne qui l'a reçu"


def _person_for_owner(objects, person) -> str:
    """`person`, nommée pour le PROPRIÉTAIRE de `objects` — sauf quand son partage lui a été TRANSMIS
    avec l'élément (`access_requests.transmitted` : l'héritier ne sait pas qui l'a reçu, 2026-12-23)."""
    from django.db.models import Q
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import transmitted
    q = Q(pk__in=[])
    for o in objects:
        q |= Q(object_type=o._meta.label, object_id=o.pk)
    lines = ObjectGrant.objects.filter(q, beneficiary=person, level__in=ObjectGrant.VISIBLE_LEVELS)
    by_label = {o._meta.label: o for o in objects}
    if any(transmitted(g, by_label.get(g.object_type, objects[0])) for g in lines):
        return HIDDEN_PERSON
    return _who(person)


def _tell_arbiters(grant, obj, why: str, *, reminder: bool = False) -> int:
    """Un retrait non consenti passe à un administrateur : chacun est prévenu, sauf l'auteur de la
    demande et la personne concernée — on ne tranche pas son propre litige. UN ARBITRAGE PAR
    DOSSIER (Fabien, 2026-12-23, idée du concile) : un administrateur qui a déjà, non lue, la
    notification d'arbitrage de cet élément n'en reçoit pas une de plus ; le premier qui tranche
    tranche le dossier (`answer_removal`). Rend combien."""
    from wama.accounts.permissions import administrators
    from wama.common.services.access_requests import _label, request_page_url
    from wama.common.models import ObjectGrant
    from wama.common.services.sharing import _family_label, _tell_person
    erasure = grant.level == ObjectGrant.LEVEL_ERASE
    days = _days(_arbitration_key(grant))
    kind = ((ERASURE_REMINDER_KIND if reminder else ERASURE_KIND) if erasure
            else ARBITRATION_REMINDER_KIND if reminder else ARBITRATION_KIND)
    if erasure:
        title = f"Effacement (RGPD) de « {_label(obj)} » à valider"
        body = (f"{_family_label(obj)}. {_who(grant.granted_by)}, son propriétaire, en demande "
                f"l'effacement partout : chez ceux qui l'ont reçu, dans le RAG, avec ses fichiers. "
                "Valider l'efface ; refuser le lui laisse. Sans décision sous "
                f"{days} jours, l'effacement se fait (le RGPD donne un mois pour répondre).")
    else:
        title = f"Retrait de « {_label(obj)} » à trancher"
        body = (f"{_family_label(obj)}. {_who(grant.granted_by)} en a demandé "
                f"{_what(grant)} à {_who(grant.beneficiary)}, qui {why}. Accepter le lui "
                f"retire ; refuser le lui laisse. Sans décision sous {days} jours, le "
                "retrait est refusé.")
    told = 0
    waiting = set(_notifications_of(obj).filter(kind=kind, read_at__isnull=True)
                  .values_list('recipient_id', flat=True))
    for admin in administrators(like=grant.granted_by):
        if may_arbitrate(admin, grant) and admin.pk not in waiting:
            _tell_person(admin, kind, ("Rappel : " if reminder else "") + title, body,
                         request_page_url(grant), obj)
            told += 1
    return told


def _arbitration_key(grant=None):
    """Le délai de l'administrateur : celui d'un effacement (`erasure_answer_days`), sinon celui d'un
    arbitrage."""
    from wama.accounts import limits
    from wama.common.models import ObjectGrant
    if grant is not None and grant.level == ObjectGrant.LEVEL_ERASE:
        return limits.ERASURE_ANSWER_DAYS
    return limits.SHARE_ARBITRATION_DAYS


def _escalate(grant, obj, why: str) -> None:
    """Une demande à une personne passe à l'ARBITRAGE : son passage est daté (`answered_at`), d'où
    part le délai de l'arbitre, et les administrateurs sont prévenus."""
    from wama.common.models import ObjectGrant
    grant.state, grant.answered_at = ObjectGrant.STATE_REQUESTED, timezone.now()
    grant.save(update_fields=['state', 'answered_at'])
    _tell_arbiters(grant, obj, why)


def _ask(user, entry, surface, level, persons, scope, request_text, *, managers=True) -> list:
    """Pose une demande (`level` : `remove` ou `unshare`) à chacun de `persons` — au nom du niveau
    `scope`, ou en son nom propre — et les prévient. Un niveau sans responsable (`managers` faux)
    s'adresse aux administrateurs, comme un arbitrage (`LEVEL_ADMIN_KIND` : sa famille de
    notifications dit si l'e-mail part). Rend les lignes."""
    from wama.common.models import ObjectGrant, scope_ids
    from wama.common.services.access_requests import request_page_url
    from wama.common.services.sharing import _tell_person
    unit_id, project_id = scope_ids(entry)
    rows = []
    for person in persons:
        # Un compte désactivé ne peut répondre : sa demande va d'emblée à l'arbitrage.
        waiting = scope or person.is_active
        row = ObjectGrant.objects.create(
            object_type=entry._meta.label, object_id=entry.pk, surface=surface,
            beneficiary=person, level=level, offered=True,
            state=ObjectGrant.STATE_OFFERED if waiting else ObjectGrant.STATE_REQUESTED,
            answered_at=None if waiting else timezone.now(),
            granted_by=user, visibility=scope,
            scope_org_unit_id=unit_id if scope else None,
            scope_project_id=project_id if scope else None)
        if not waiting:
            _tell_arbiters(row, entry, "a un compte désactivé")
        else:
            title, body = request_text
            _tell_person(person, REQUEST_KIND if managers or not scope else LEVEL_ADMIN_KIND,
                         title, body, request_page_url(row), entry)
        rows.append(row)
    return rows


def _own_gesture_only(entry) -> None:
    """Un élément qui EMPORTE un contenu (un classeur, 2026-12-26) ne se retire ni ne s'efface pour tous :
    « ce qu'il contient » s'y lirait, et rien de son contenu ne doit partir avec lui."""
    from wama.common.services.sharing import RefusDePartage, content_of
    if content_of(entry) is not None:
        raise RefusDePartage("il se supprime par son propre geste : ses partages se retirent avec lui, et "
                             "ce qu'il contient reste où il est")


def request_removal(user, entry, element_model) -> dict:
    """Le propriétaire de `entry` (un lot de `element_model`, ou une card seule) demande son
    RETRAIT POUR TOUS : une demande par partage (`_parties`), chacun prévenu. Rend
    `{'removal_requested': True, 'parties', 'message'}` ; lève `RefusDePartage` en disant pourquoi
    rien n'est demandé. Une cession en attente (M1) est retirée : ce geste la remplace."""
    from wama.common.models import ObjectGrant, owner_id_of
    from wama.common.services.access_requests import _label, withdraw_offers
    from wama.common.services.card_transfer import _cession_lines, _shared_now
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.services.sharing import RefusDePartage, _family_label, scope_label
    from wama.common.services.card_transfer import leave_lot
    from wama.common.utils.batch_common import batch_model_for
    from wama.common.utils.preview_registry import PreviewRegistry
    if owner_id_of(entry) is None or owner_id_of(entry) != getattr(user, 'pk', None):
        raise RefusDePartage("seul son propriétaire en demande le retrait pour tous")
    _own_gesture_only(entry)
    objects = _objects(entry, element_model)
    if removal_pending(entry):
        return {'removal_requested': True, 'already': True, 'parties': [],
                'message': "Son retrait pour tous attend déjà des réponses."}
    if not _shared_now(objects):
        raise RefusDePartage("il n'est partagé avec personne : sa 🗑 le supprime")
    if any(getattr(o, 'status', '') in OPEN_STATES for o in objects):
        raise RefusDePartage("traitement en cours : arrêtez-le d'abord")
    parties = _parties(user, entry, objects)
    if any(scope and users == [] for scope, users, _m in parties):
        raise RefusDePartage("personne d'autre que vous ne peut répondre au nom du niveau qui l'a "
                             "reçu (ni responsable, ni administrateur)")
    # Celles qui ne s'en sont pas servies le perdent sans qu'on leur demande (prévenues).
    quiet = [p for p in _outside_level(user, entry, objects) if not used_by(objects, p)]
    surface = PreviewRegistry.key_of(element_model) if element_model is not None else ''
    label, family, days = _label(entry), _family_label(entry), _days()
    names, immediate = [], []
    with transaction.atomic():
        withdraw_offers(_cession_lines(entry))
        # Les retraits de PARTAGE qui attendaient (arbitrage compris) : le retrait pour tous les
        # remplace.
        _open(_lines(entry, ObjectGrant.LEVEL_UNSHARE)).update(state=ObjectGrant.STATE_REVOKED,
                                                                answered_at=timezone.now())
        if element_model is not None and type(entry) is not batch_model_for(element_model):
            leave_lot(entry, user)           # une card d'un lot de plusieurs : elle seule part
        for person in quiet:
            _withdraw_person(objects, person, user, told=True)
            immediate.append(_person_for_owner(objects, person))
        for scope, users, managers in parties:
            if scope and users is None:
                # Le propriétaire parle pour le niveau (responsable, ou administrateur) : son geste suffit.
                _withdraw_level(entry, objects, user)
                immediate.append(f"{scope_label(entry)} ({_voice_note(user)})")
                continue
            names.append(scope_label(entry) if scope else _person_for_owner(objects, users[0]))
            if scope:
                text = (f"{_who(user)} demande à retirer « {label} » du niveau",
                        f"{family}. Il est partagé à « {scope_label(entry)} » : "
                        f"{_level_answerer(managers)} au nom du niveau. Accepter le retire à tout le "
                        "niveau, membres qui l'avaient reçu personnellement compris ; refuser le "
                        f"laisse au niveau. Sans réponse sous {days} jours, le niveau le garde.")
            else:
                text = (f"{_who(user)} demande à retirer « {label} » pour tous",
                        f"{family}. Il vous est partagé, et ne vous sera retiré qu'avec votre "
                        "accord. Acceptez pour le retirer de chez vous ; refusez, et un "
                        f"administrateur tranchera. Sans réponse sous {days} jours, la demande "
                        "passe aussi à un administrateur.")
            _ask(user, entry, surface, ObjectGrant.LEVEL_REMOVE, users, scope, text,
                 managers=managers)
    logger.info('[removal] %s#%s : %s demande le retrait pour tous (%s)', entry._meta.label,
                entry.pk, user.username, ', '.join(names))
    settle = not removal_pending(entry)
    if settle:                                # personne n'avait à répondre : il part aussitôt
        _settle(user, entry, element_model)
    done = (f" Retiré aussitôt à {', '.join(immediate)}." if immediate else '')
    return {'removal_requested': True, 'parties': names + immediate, 'requested': names,
            'withdrawn_now': immediate,
            'message': (f"Demande de retrait envoyée à {len(names)} partage(s). Il quitte "
                        f"{place_of(entry)} ; il sera supprimé quand chacun aura consenti — sinon il "
                        "restera chez ceux qui le gardent." + done) if not settle else
                       "Personne n'avait à y consentir : il est retiré pour tous." + done}


def scope_covers(wide, narrow) -> bool:
    """La portée `wide` montre-t-elle à tous ceux que `narrow` couvre ? Des `(portée, unité, projet)` : la même,
    le public, ou une unité parente de l'autre (une unité hérite à ses sous-unités)."""
    from wama.common.models import OrgUnit, ScopedVisibility
    (visibility, unit_id, project_id), (current, cur_unit, cur_project) = wide, narrow
    if visibility == ScopedVisibility.VIS_PUBLIC:
        return True
    if visibility != current:
        return False
    if visibility == ScopedVisibility.VIS_UNIT:
        unit = OrgUnit.objects.filter(pk=cur_unit).first() if cur_unit else None
        return (unit is not None and str(unit_id or '').isdigit()
                and int(unit_id) in unit.self_and_ancestor_ids())
    return visibility != ScopedVisibility.VIS_PROJECT or str(project_id or '') == str(cur_project or '')


def drops_level(entry, visibility, unit_id=None, project_id=None) -> bool:
    """Poser la portée `visibility` sur `entry` RETIRE-t-il le partage de son niveau actuel ? Non
    pour la même portée, pour public (qui couvre tout), ni pour une unité parente de l'actuelle (qui
    la couvre) — `scope_covers` ; oui pour revenir au privé ou pour une autre portée — le niveau qui l'a reçu y
    consent d'abord (2026-12-23)."""
    from wama.common.models import ScopedVisibility, scope_ids
    current = getattr(entry, 'visibility', ScopedVisibility.VIS_PRIVATE)
    return (current != ScopedVisibility.VIS_PRIVATE
            and not scope_covers((visibility or ScopedVisibility.VIS_PRIVATE, unit_id, project_id),
                                 (current, *scope_ids(entry))))


#: Pourquoi une portée ne se remplace pas d'un geste par une plus étroite (`drops_level`).
ASK_LEVEL_FIRST = ("le niveau qui l'a reçu consent d'abord à son retrait : « Retirer le partage », puis "
                   "partagez au nouveau niveau")


def request_unshare(user, entry, element_model, *, persons=None, level=False) -> dict:
    """Le propriétaire de `entry` (une card, ou un lot de `element_model`) RETIRE des partages
    (2026-12-23, décision de Fabien : « l'accord aussi pour Retirer le partage ») : `persons` (des
    comptes ; None = tous ceux qui l'ont reçu) et, avec `level`, sa portée. Une proposition encore
    sans réponse se retire aussitôt ; un partage en vigueur reçoit une demande d'accord (niveau
    `unshare`) ; le niveau pour lequel le propriétaire parle (responsable, ou administrateur) se
    retire aussitôt, comme le partage d'une personne qui ne s'en est pas servie (`used_by`, prévenue).
    Rend `{'withdrawn': n retirés aussitôt, 'unshare_requested': bool, 'parties': [noms],
    'message'}` ; lève `RefusDePartage` en disant pourquoi rien ne se fait."""
    from django.db.models import Q
    from wama.common.models import ObjectGrant, ScopedVisibility, owner_id_of
    from wama.common.services.access_requests import _label, withdraw_offers
    from wama.common.services.card_transfer import _persons_in_force
    from wama.common.services.sharing import RefusDePartage, _family_label, scope_label
    from wama.common.utils.preview_registry import PreviewRegistry
    if owner_id_of(entry) is None or owner_id_of(entry) != getattr(user, 'pk', None):
        raise RefusDePartage("seul le propriétaire retire un partage")
    if removal_pending(entry):
        raise RefusDePartage("son retrait pour tous attend déjà des réponses")
    # Les droits d'une PERSONNE se lisent sur l'entrée (et les éléments d'un lot) : celui du lot d'une
    # card part avec elle quand plus rien d'autre ne lui est partagé (`access_requests.revoke`). La
    # PORTÉE, elle, se pose sur la card ET son lot.
    objects = _objects(entry, element_model)
    q = Q(pk__in=[])
    for o in objects:
        q |= Q(object_type=o._meta.label, object_id=o.pk)
    if persons is None:
        persons = _persons_in_force(objects, exclude=user)
        offered = ObjectGrant.objects.filter(q, beneficiary__isnull=False,
                                             state=ObjectGrant.STATE_OFFERED,
                                             level__in=ObjectGrant.VISIBLE_LEVELS)
    else:
        offered = ObjectGrant.objects.filter(q, beneficiary__in=persons,
                                             state=ObjectGrant.STATE_OFFERED,
                                             level__in=ObjectGrant.VISIBLE_LEVELS)
    surface = PreviewRegistry.key_of(element_model) if element_model is not None else ''
    label, family, days = _label(entry), _family_label(entry), _days()
    pending = unshare_pending(entry)
    asked = {(g.beneficiary_id, bool(g.visibility)) for g in pending}
    names, immediate, withdrawn = [], [], 0
    with transaction.atomic():
        withdrawn += withdraw_offers(offered)       # rien n'était vu : retirées aussitôt
        scope = getattr(entry, 'visibility', ScopedVisibility.VIS_PRIVATE)
        if level and scope != ScopedVisibility.VIS_PRIVATE and not any(v for _b, v in asked):
            speaks, users, managers = _level_voice(user, entry)
            if speaks:
                _withdraw_scope(_scope_objects(entry, element_model), user)
                withdrawn += 1
                immediate.append(f"{scope_label(entry)} ({_voice_note(user)})")
            elif not users:
                raise RefusDePartage("personne d'autre que vous ne peut répondre au nom du niveau "
                                     "qui l'a reçu (ni responsable, ni administrateur)")
            else:
                names.append(scope_label(entry))
                _ask(user, entry, surface, ObjectGrant.LEVEL_UNSHARE, users, scope,
                     (f"{_who(user)} demande à retirer « {label} » du partage au niveau",
                      f"{family}. Il est partagé à « {scope_label(entry)} » : "
                      f"{_level_answerer(managers)} au nom du niveau. Accepter retire ce partage "
                      "(l'élément reste à son propriétaire, et à qui l'a reçu personnellement) ; "
                      f"refuser le laisse au niveau. Sans réponse sous {days} jours, le niveau le "
                      "garde."), managers=managers)
        for person in persons:
            if (person.pk, False) in asked or person.pk == user.pk:
                continue
            if not ObjectGrant.in_force().filter(q, beneficiary=person,
                                                 level__in=ObjectGrant.VISIBLE_LEVELS).exists():
                continue                            # rien en vigueur : la proposition est retirée
            if not used_by(objects, person):
                # Elle ne s'en est pas servie : retiré sans lui demander, elle en est prévenue.
                _withdraw_person(objects, person, user, told=True)
                withdrawn += 1
                immediate.append(_person_for_owner(objects, person))
                continue
            names.append(_person_for_owner(objects, person))
            _ask(user, entry, surface, ObjectGrant.LEVEL_UNSHARE, [person], '',
                 (f"{_who(user)} demande à vous retirer « {label} »",
                  f"{family}. Il vous est partagé, et ne vous sera retiré qu'avec votre accord. "
                  "Acceptez, et il vous est retiré ; refusez, et un administrateur tranchera. "
                  f"Sans réponse sous {days} jours, la demande passe aussi à un administrateur."))
    logger.info('[unshare] %s#%s : %s retire %s (aussitôt : %s)', entry._meta.label, entry.pk,
                user.username, ', '.join(names) or '—', ', '.join(immediate) or withdrawn)
    requested = names
    done = f" Retiré aussitôt à {', '.join(immediate)}." if immediate else ''
    if requested:
        message = (f"Demande de retrait envoyée à {', '.join(requested)} : le partage reste en place "
                   "jusqu'à son accord." + done)
    elif immediate:
        message = "Partage retiré." + done
    elif withdrawn:
        message = "Partage retiré."
    elif pending:
        message = "Ce retrait attend déjà une réponse."
    else:
        message = "Rien à retirer."
    return {'withdrawn': withdrawn, 'unshare_requested': bool(requested),
            'parties': names + immediate, 'message': message}


def request_unshare_of_grant(user, grant) -> dict:
    """« Retirer » UN droit d'une personne (la page Partages, `api_grant_revoke`) : le même geste que
    `request_unshare` sur l'élément qu'il vise."""
    from wama.common.services.access_requests import AccessRequestRefused, target
    obj = target(grant)
    if obj is None or grant.beneficiary_id is None:
        raise AccessRequestRefused("ce droit ne vise plus d'élément à retirer")
    return request_unshare(user, obj, _element_model(grant), persons=[grant.beneficiary])


#: Les notifications qui DEMANDENT quelque chose à propos d'un retrait : elles se lisent closes quand
#: la demande l'est (annulée par son auteur, tranchée par un autre).
ASKING_KINDS = (REQUEST_KIND, REMINDER_KIND, LEVEL_ADMIN_KIND, ARBITRATION_KIND,
                ARBITRATION_REMINDER_KIND, ERASURE_KIND, ERASURE_REMINDER_KIND)


def _read_asking(obj, people) -> int:
    """Marque LUES les notifications qui demandaient une réponse sur `obj` à `people` (ids) : la
    demande ne se répond plus. Rend combien."""
    if not people:
        return 0
    return _notifications_of(obj).filter(
        kind__in=ASKING_KINDS, read_at__isnull=True, recipient_id__in=list(people)).update(
        read_at=timezone.now())


def cancel_request(user, entry, element_model=None, *, person=None) -> dict:
    """« ANNULER LA DEMANDE » (2026-12-23, décision de Fabien) : l'AUTEUR d'une demande de retrait
    — pour tous, ou d'un partage — la reprend tant qu'elle attend (réponse ou arbitrage). Ses lignes
    se closent (`revoked`), ceux qu'elle sollicitait sont prévenus et leurs notifications de demande
    se lisent closes ; un retrait pour tous rend l'élément à la file de son propriétaire. `person` :
    la seule demande faite à cette personne. Rend `{'cancelled': n, 'message'}` ; lève
    `RefusDePartage` quand rien n'attend."""
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import _label
    from wama.common.services.sharing import RefusDePartage, _family_label
    from wama.common.utils.notifications import notify_in_app
    lines = (_open(_lines(entry)) | _open(_lines(entry, ObjectGrant.LEVEL_UNSHARE))
             | _open(_lines(entry, ObjectGrant.LEVEL_ERASE))).filter(granted_by=user)
    if person is not None:
        lines = lines.filter(beneficiary=person, visibility='')
    rows = list(lines.select_related('beneficiary'))
    if not rows:
        raise RefusDePartage("aucune demande de retrait de votre part n'attend sur cet élément")
    asked = {g.beneficiary_id for g in rows if g.beneficiary_id}
    erasing = any(g.level == ObjectGrant.LEVEL_ERASE for g in rows)
    with transaction.atomic():
        ObjectGrant.objects.filter(pk__in=[g.pk for g in rows]).update(
            state=ObjectGrant.STATE_REVOKED, answered_at=timezone.now())
        _read_asking(entry, asked)
        if erasing:
            _close_admin_notices(entry, (ERASURE_KIND, ERASURE_REMINDER_KIND))
    told = [g.beneficiary for g in rows
            if g.beneficiary is not None and g.beneficiary.pk != user.pk and g.beneficiary.is_active]
    if told:
        notify_in_app(list({u.pk: u for u in told}.values()), 'removal_cancelled',
                      f"{_who(user)} a annulé sa demande de retrait de « {_label(entry)} »",
                      body=f"{_family_label(entry)} : vous n'avez plus à y répondre ; rien ne change.",
                      url=element_url(entry), app=entry._meta.app_label, item=entry)
    for_all = any(g.level in (ObjectGrant.LEVEL_REMOVE, ObjectGrant.LEVEL_ERASE) for g in rows)
    logger.info('[removal] %s#%s : %s annule %d demande(s) de retrait', entry._meta.label,
                entry.pk, user.username, len(rows))
    return {'cancelled': len(rows),
            'message': (f"Demande annulée : il revient dans {place_of(entry)}, rien n'est effacé."
                        if erasing else
                        f"Demande annulée : il revient dans {place_of(entry)}, rien n'est retiré."
                        if for_all else "Demande annulée : le partage reste en place.")}


def _notifications_of(*objects):
    """Les notifications qui DÉSIGNENT `objects` : leur app (rangée par `notify_in_app` sous
    `surface_app`), leur type et leur clé. L'app compte — une jumelle (`converter_01`) porte les
    mêmes noms de classes que son app et des clés qui se recouvrent (relecture du 2026-12-24)."""
    from django.db.models import Q

    from wama.common.models import Notification
    from wama.common.utils.app_modes import surface_app
    designated = Q(pk__in=[])
    for o in objects:
        designated |= Q(app=surface_app(o._meta.app_label), object_type=type(o).__name__,
                        object_id=str(o.pk))
    return Notification.objects.filter(designated)


def _close_admin_notices(obj, kinds) -> int:
    """Le dossier est clos (tranché, annulé) : les notifications `kinds` encore non lues sur `obj`
    se lisent closes chez TOUS les administrateurs — ils n'ont plus rien à faire."""
    return _notifications_of(obj).filter(kind__in=kinds, read_at__isnull=True).update(
        read_at=timezone.now())


def party_label(grant, obj, viewer) -> str:
    """Le PARTAGE que vise une demande de retrait, tel que `viewer` peut le lire : « le niveau … »,
    ou la personne — sauf pour l'auteur de la demande quand le partage de cette personne lui a été
    TRANSMIS (`access_requests.transmitted` : il ne sait pas qui l'a reçu, 2026-12-23)."""
    from wama.common.services.sharing import scope_label
    if grant.visibility:
        return f"le niveau « {scope_label(obj)} »" if obj is not None else 'le niveau'
    if obj is not None and getattr(viewer, 'pk', None) == grant.granted_by_id:
        return _person_for_owner([obj], grant.beneficiary)
    return _who(grant.beneficiary)


def request_removal_of_element(element) -> dict:
    """Le retrait pour tous d'une card, par son ENTRÉE de file (son lot quand elle y est seule) —
    l'entrée que M1 cède (`card_transfer._entry_to_cede`)."""
    from wama.common.models import owner_id_of
    from wama.common.services.card_transfer import _entry_to_cede
    from django.contrib.auth import get_user_model
    owner = get_user_model().objects.filter(pk=owner_id_of(element)).first()
    return request_removal(owner, _entry_to_cede(element), type(element))


def _stale(grant, obj) -> bool:
    """La demande ne vaut plus : l'élément a changé de main depuis (son auteur n'en est plus le
    propriétaire) — personne ne peut plus y répondre."""
    from wama.common.models import owner_id_of
    return grant.granted_by_id is None or owner_id_of(obj) != grant.granted_by_id


def _withdraw_person(objects, person, owner, *, by=None, why='', told=False) -> None:
    """Retire à `person` ses droits de lecture sur `objects` et son rangement ; prévenue quand
    c'est un arbitre qui a tranché (`by`, nommé), ou quand on le lui retire sans lui demander
    (`told` : elle ne s'en était pas servie, `used_by`) — pas quand elle a consenti elle-même. Les
    lignes que ses droits couvraient au lot ou à ses éléments partent avec eux
    (`access_requests.revoke`, accord donné)."""
    from django.db.models import Q
    from wama.common.models import ObjectGrant, ReceivedEntry
    from wama.common.services.access_requests import _label, revoke
    from wama.common.utils.notifications import notify_in_app
    q = Q(pk__in=[])
    for o in objects:
        q |= Q(object_type=o._meta.label, object_id=o.pk)
    for line in ObjectGrant.in_force().filter(q, beneficiary=person,
                                              level__in=ObjectGrant.VISIBLE_LEVELS):
        line.refresh_from_db(fields=['state'])
        if line.state == ObjectGrant.STATE_GRANTED:
            revoke(owner, line, notify=False, consented=True)
    ReceivedEntry.objects.filter(q, recipient=person).delete()
    if by is not None and by.pk != person.pk:
        notify_in_app([person], 'access_revoked',
                      f"« {_label(objects[0])} » vous a été retiré",
                      body=(f"{_who(owner)} {why} ; {_who(by)}, administrateur, l'a tranché."),
                      url='', app=objects[0]._meta.app_label, item=objects[0])
    elif told:
        notify_in_app([person], 'access_revoked',
                      f"{_who(owner)} vous a retiré « {_label(objects[0])} »",
                      body=("Vous ne vous en étiez pas servi : il vous est retiré sans demande. "
                            "Il reste à son propriétaire."),
                      url='', app=objects[0]._meta.app_label, item=objects[0])


def _withdraw_scope(objects, owner, through=None) -> None:
    """La PORTÉE retirée : chacun de `objects` qui la porte redevient privé — et l'élément qui porte
    une personne (une voix) garde la trace du RETRAIT de son consentement, comme le faisait
    `sharing.partager` avant que le retrait passe par ici (M3 ; trou vu le 2026-12-25)."""
    from wama.common.models import ScopedVisibility
    from wama.common.services.sharing import (_porte_la_visibilite, _poser, _record_consent,
                                              consent_subject)
    from wama.common.services.card_transfer import lots_kept_true
    objects = list(objects)
    with lots_kept_true(objects, owner):             # une sœur de lot peut rester ouverte
        for o in objects:
            if _porte_la_visibilite(o) and getattr(o, 'visibility', '') != ScopedVisibility.VIS_PRIVATE:
                _poser(o, ScopedVisibility.VIS_PRIVATE, None, None, owner, through=through)
                subject = consent_subject(o)
                if subject:
                    _record_consent(owner, o, ScopedVisibility.VIS_PRIVATE, None, None, subject)


def _withdraw_level(entry, objects, owner) -> None:
    """Le NIVEAU consent au retrait pour tous : sa portée est retirée (l'élément redevient privé, lot
    et cards), et les membres qu'il couvrait perdent aussi ce qu'ils avaient reçu personnellement — il
    parlait pour eux. Lus AVANT de retirer la portée, qui les désigne."""
    from wama.common.services.card_transfer import _covered_by_level, _persons_in_force
    covered = [p for p in _persons_in_force(objects, exclude=owner) if _covered_by_level(entry, p)]
    for person in covered:
        _withdraw_person(objects, person, owner)
    _withdraw_scope(objects, owner)


def _tell_requester(grant, obj, by, accept: bool, arbitrated: bool, kept: bool) -> None:
    """Dire à l'auteur de la demande QUI a répondu, et ce qu'il en reste (2026-12-23, Fabien :
    « donner l'information de qui partage, retire un partage, transfère la propriété »)."""
    from wama.common.services.access_requests import _label
    from wama.common.services.sharing import _family_label
    from wama.common.utils.notifications import notify_in_app
    owner = grant.granted_by
    if owner is None:
        return
    party = party_label(grant, obj, owner)
    # Le libellé d'un NIVEAU commence une phrase ; un identifiant de personne garde sa casse.
    if grant.visibility:
        party = party[:1].upper() + party[1:]
    what = "son retrait pour tous" if grant.level == _remove() else "le retrait de ce partage"
    if arbitrated:
        title = (f"{_who(by)}, administrateur, a {'accordé' if accept else 'refusé'} {what} "
                 f"de « {_label(obj)} »")
    elif accept:
        title = f"{party} a accepté {what} de « {_label(obj)} »"
    elif kept:
        title = f"{party} garde « {_label(obj)} »"
    else:
        title = f"{party} a refusé {what} de « {_label(obj)} »"
    if grant.visibility and not arbitrated:
        title += f" — répondu par {_who(by)}" if by is not None else f" — sans réponse sous {_days()} jours"
    body = f"{_family_label(obj)}. " + (
        "Ce partage est retiré." if accept else
        "Un administrateur tranchera." if not (kept or arbitrated) else "Le partage reste en place.")
    notify_in_app([owner], ANSWERED_KIND, title, body=body, url=element_url(obj),
                  app=obj._meta.app_label, item=obj)


def element_url(obj) -> str:
    """Le lien d'une notification qui parle de `obj` : la page de sa famille, sinon la file de son
    app (`notifications._job_url`) — une card ou un lot n'avait aucun lien dans les issues d'un
    retrait (relu le 2026-12-23)."""
    from wama.common.utils.notifications import _job_url
    try:
        return _job_url(obj, obj._meta.app_label) or ''
    except Exception:                       # un lien manquant ne doit jamais bloquer une réponse
        return ''


def answer_removal(user, grant, accept: bool, reason: str = '') -> dict:
    """Répondre à une demande de retrait (`access_requests.answer_offer` l'y renvoie) : son
    DESTINATAIRE tant qu'elle est proposée, un ADMINISTRATEUR une fois en arbitrage. Accepter retire
    le partage qu'elle vise ; une personne qui refuse passe à l'arbitrage, un niveau qui refuse le
    garde. L'auteur est prévenu de QUI a répondu. Un retrait pour tous, quand plus rien n'attend, se
    règle (`_settle`)."""
    from wama.common.models import ObjectGrant, scope_ids
    from wama.common.services.access_requests import (AccessRequestRefused, close_request, target,
                                                      withdraw_offers)
    if grant.level == ObjectGrant.LEVEL_ERASE:
        return _answer_erasure(user, grant, accept, reason)
    with transaction.atomic():
        grant = ObjectGrant.objects.select_for_update().get(pk=grant.pk)
        if grant.state == ObjectGrant.STATE_OFFERED:
            if grant.beneficiary_id != getattr(user, 'pk', None):
                raise AccessRequestRefused('seul son destinataire répond à cette demande')
        elif grant.state == ObjectGrant.STATE_REQUESTED:
            if not may_arbitrate(user, grant):
                raise AccessRequestRefused("seul un autre administrateur, ni son auteur ni la personne "
                                           "qu'il vise, tranche ce retrait")
        else:
            raise AccessRequestRefused('cette demande a déjà reçu une réponse')
        obj, owner = target(grant), grant.granted_by
        if obj is None or _stale(grant, obj):
            raise AccessRequestRefused("l'élément n'est plus à retirer")
        element_model = _element_model(grant)
        for_all = grant.level == ObjectGrant.LEVEL_REMOVE
        level = bool(grant.visibility)
        if level and not for_all and (grant.visibility, grant.scope_org_unit_id,
                                      grant.scope_project_id) != (obj.visibility, *scope_ids(obj)):
            # La portée a changé depuis la demande (élargie entre-temps) : celle qui y répondrait
            # n'est plus celle qu'on avait demandée — la demande se clôt, rien n'est retiré.
            close_request(grant, owner, ObjectGrant.STATE_REVOKED)
            withdraw_offers(_lines(obj, grant.level).filter(visibility=grant.visibility))
            return {'state': grant.state, 'stale': True}
        # Le retrait d'une PORTÉE se pose sur la card ET son lot ; tout le reste se lit sur l'entrée
        # (`request_unshare`).
        objects = (_scope_objects(obj, element_model) if level and not for_all
                   else _objects(obj, element_model))
        arbitrated = grant.state == ObjectGrant.STATE_REQUESTED
        # UN ARBITRAGE PAR DOSSIER (Fabien, 2026-12-23, idée du concile) : la décision de l'arbitre
        # vaut pour les autres personnes de la même demande encore en arbitrage sur cet élément —
        # celles qu'il peut trancher (`may_arbitrate`).
        siblings = ([g for g in _lines(obj, grant.level).filter(
            state=ObjectGrant.STATE_REQUESTED, visibility='', granted_by_id=grant.granted_by_id)
            .exclude(pk=grant.pk).select_related('beneficiary') if may_arbitrate(user, g)]
            if arbitrated else [])
        for line in (grant, *siblings):
            _decide(user, line, obj, owner, objects, accept, arbitrated, level, for_all)
        if level:                                              # un responsable a parlé pour le niveau
            peers = (_lines(obj, grant.level).filter(visibility=grant.visibility,
                                                     state=ObjectGrant.STATE_OFFERED)
                     .exclude(pk=grant.pk))
            # Le premier qui répond tranche pour tous : la demande ne se répond plus chez les autres.
            _read_asking(obj, set(peers.values_list('beneficiary_id', flat=True)))
            withdraw_offers(peers)
        if arbitrated and not _lines(obj, grant.level).filter(
                state=ObjectGrant.STATE_REQUESTED).exists():
            # Le dossier est tranché : les autres administrateurs n'ont plus rien à faire.
            _close_admin_notices(obj, (ARBITRATION_KIND, ARBITRATION_REMINDER_KIND))
        settle = for_all and not removal_pending(obj)
    for line in (grant, *siblings):
        _tell_requester(line, obj, user, accept, arbitrated, kept=level and not accept)
    logger.info('[removal] %s#%s : %s %s %s (%s%s)', obj._meta.label, obj.pk, user.username,
                'accepte' if accept else 'refuse', grant.level, 'niveau' if level else 'personne',
                f", et {len(siblings)} autre(s) du dossier" if siblings else '')
    if settle:
        _settle(owner, obj, element_model)
    return {'state': grant.state, 'decided': 1 + len(siblings)}


def _decide(user, grant, obj, owner, objects, accept: bool, arbitrated: bool, level: bool,
            for_all: bool) -> None:
    """La réponse à UNE ligne de demande (dans la transaction de `answer_removal`). `granted_by`
    reste l'AUTEUR de la demande (la file de son propriétaire la lit) : qui a répondu se dit au
    journal et dans les notifications."""
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import close_request
    why = "en avait demandé " + _what(grant)
    if accept:
        if level and for_all:
            _withdraw_level(obj, objects, owner)
        elif level:
            _withdraw_scope(objects, owner)
        else:
            _withdraw_person(objects, grant.beneficiary, owner,
                             by=user if arbitrated else None, why=why)
        close_request(grant, owner, ObjectGrant.STATE_GRANTED)
    elif level or arbitrated:
        close_request(grant, owner, ObjectGrant.STATE_REFUSED)
        if arbitrated and grant.beneficiary_id:
            # Qui a tranché se dit aussi à la personne qui garde son accès.
            from wama.common.services.access_requests import _label
            from wama.common.utils.notifications import notify_in_app
            notify_in_app([grant.beneficiary], ANSWERED_KIND, f"Vous gardez « {_label(obj)} »",
                          body=(f"Son propriétaire en avait demandé {_what(grant)} ; "
                                f"{_who(user)}, administrateur, l'a refusé."),
                          url=element_url(obj), app=obj._meta.app_label, item=obj)
    else:
        _escalate(grant, obj, "a refusé")                      # un LITIGE : un administrateur tranche


def _settle(owner, entry, element_model) -> None:
    """Plus rien n'attend : retiré chez tous, l'élément est SUPPRIMÉ ; gardé par certains, son
    propriétaire s'en DESSAISIT (M1) — prévenu dans les deux cas."""
    from wama.common.services.access_requests import _label
    from wama.common.services.card_transfer import _relinquish, _shared_now
    from wama.common.services.sharing import RefusDePartage, _family_label
    from wama.common.utils.batch_views import discard_entry
    from wama.common.utils.notifications import notify_in_app
    label, family = _label(entry), _family_label(entry)
    if not _shared_now(_objects(entry, element_model)):
        discard_entry(entry, element_model)
        notify_in_app([owner], 'removal_done', f"« {label} » est retiré pour tous",
                      body=f"{family} : chaque partage y a consenti, il est supprimé.", url='',
                      app=entry._meta.app_label, item=entry)
        return
    try:
        report = _relinquish(entry, element_model)
    except RefusDePartage as refusal:
        notify_in_app([owner], 'ownership_returned', f"« {label} » reste partagé, et vous revient",
                      body=(f"{family} : tous n'ont pas consenti à son retrait, et il ne peut changer "
                            f"de main ({refusal}). Il est de nouveau dans {place_of(entry)}."),
                      url=element_url(entry), app=entry._meta.app_label, item=entry)
        return
    if (report or {}).get('partial'):         # un lot partagé en partie : le reste, lui, est retiré
        discard_entry(entry, element_model)
    notify_in_app([owner], 'removal_kept', f"« {label} » reste chez ceux qui le gardent",
                  body=(f"{family} : tous n'ont pas consenti à son retrait. "
                        f"{(report or {}).get('message') or 'Vous vous en dessaisissez.'}"),
                  url='', app=entry._meta.app_label, item=entry)


def removals_awaiting(person):
    """Le compte `person` va être supprimé : rend le geste qui, une fois sa ligne partie, règle (`_settle`) les retraits
    pour tous qui n'attendaient plus que lui — sa réponse part avec lui, rien d'autre ne les réveillerait."""
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import target
    asked = {(g.object_type, g.object_id): (g.granted_by, target(g), _element_model(g)) for g in _open(
        ObjectGrant.objects.filter(beneficiary=person, offered=True, level=ObjectGrant.LEVEL_REMOVE)
        .select_related('granted_by'))}

    def settle():
        for owner, obj, model in asked.values():
            if owner is not None and obj is not None and not removal_pending(obj):
                _settle(owner, obj, model)
    return settle


def removal_deadlines(now=None) -> dict:
    """Le passage de nuit (`card_transfer.answer_deadlines`), pour les deux demandes de retrait :
    une demande sans réponse est relancée une fois après `share_reminder_days` ; après
    `share_answer_days`, celle d'une PERSONNE passe à l'arbitrage, celle d'un NIVEAU se clôt (le
    niveau garde le partage). Un ARBITRAGE sans décision relance les administrateurs une fois après
    `share_reminder_days` et, après `share_arbitration_days`, le retrait est REFUSÉ : l'accès reste,
    l'auteur et la personne sont prévenus. Rend les comptes."""
    from wama.accounts import limits
    from wama.common.models import Notification, ObjectGrant
    from wama.common.services.access_requests import (_label, close_request, request_page_url,
                                                      target, withdraw_offers)
    from wama.common.services.sharing import _tell_person
    from wama.common.utils.notifications import notify_in_app
    now = now or timezone.now()
    days, arbitration = _days(), _days(limits.SHARE_ARBITRATION_DAYS)
    remind = limits.general_rule(limits.SHARE_REMINDER_DAYS)
    done = {'removal_reminded': 0, 'removal_escalated': 0, 'removal_kept_by_level': 0,
            'arbitration_reminded': 0, 'arbitration_expired': 0, 'erasure_reminded': 0,
            'erasure_done': 0}
    to_settle = {}
    waiting = (ObjectGrant.objects.filter(offered=True, level__in=ObjectGrant.REMOVAL_LEVELS,
                                          state=ObjectGrant.STATE_OFFERED)
               .select_related('beneficiary', 'granted_by').order_by('created_at'))
    for grant in waiting:
        grant.refresh_from_db(fields=['state'])
        if grant.state != ObjectGrant.STATE_OFFERED:
            continue                              # close avec son niveau plus haut dans la boucle
        obj, url = target(grant), request_page_url(grant)
        if obj is None:
            continue                              # l'élément a disparu : `forget_orphans` la clôt
        if _stale(grant, obj):                    # il a changé de main : plus personne n'y répond
            close_request(grant, grant.granted_by, ObjectGrant.STATE_REVOKED)
            continue
        if now - grant.created_at >= timedelta(days=days):
            with transaction.atomic():
                if grant.visibility:
                    close_request(grant, grant.granted_by, ObjectGrant.STATE_REVOKED)
                    withdraw_offers(_lines(obj, grant.level).filter(visibility=grant.visibility))
                    done['removal_kept_by_level'] += 1
                else:
                    _escalate(grant, obj, f"n'a pas répondu sous {days} jours")
                    done['removal_escalated'] += 1
            if grant.visibility:
                _tell_requester(grant, obj, None, False, False, kept=True)
            to_settle[(obj._meta.label, obj.pk)] = (grant, obj)
        elif (now - grant.created_at >= timedelta(days=remind) and not Notification.objects.filter(
                recipient=grant.beneficiary, kind=REMINDER_KIND, url=url).exists()):
            left = days - (now - grant.created_at).days
            _tell_person(grant.beneficiary, REMINDER_KIND,
                         f"Rappel : retirer « {_label(obj)} » ?",
                         f"{_who(grant.granted_by)} en demande {_what(grant)}. Sans réponse sous "
                         f"{left} jour(s), "
                         + ("le niveau le garde." if grant.visibility
                            else "un administrateur tranchera."), url, obj)
            done['removal_reminded'] += 1
    # Les ARBITRAGES : leur délai part de leur passage à l'arbitre (`answered_at`).
    disputed = (ObjectGrant.objects.filter(offered=True, level__in=ObjectGrant.REMOVAL_LEVELS,
                                           state=ObjectGrant.STATE_REQUESTED)
                .select_related('beneficiary', 'granted_by').order_by('created_at'))
    for grant in disputed:
        obj, url = target(grant), request_page_url(grant)
        if obj is None:
            continue
        if _stale(grant, obj):
            close_request(grant, grant.granted_by, ObjectGrant.STATE_REVOKED)
            continue
        since = grant.answered_at or grant.created_at
        if grant.level == ObjectGrant.LEVEL_ERASE:
            if now - since >= timedelta(days=_days(limits.ERASURE_ANSWER_DAYS)):
                # Le mois du RGPD est passé sans décision : l'effacement se fait — c'est le droit de
                # la personne qui l'a demandé, pas l'accord d'un tiers (2026-12-24). Un échec laisse
                # la demande ouverte (tout est annulé) : le passage suivant le reprend.
                try:
                    done['erasure_done'] += _expire_erasure(grant, obj)
                except Exception:
                    logger.exception("[erasure] %s#%s : effacement à l'échéance en échec, repris au "
                                     "prochain passage", obj._meta.label, obj.pk)
            elif now - since >= timedelta(days=remind) and not Notification.objects.filter(
                    kind=ERASURE_REMINDER_KIND, url=url).exists():
                done['erasure_reminded'] += bool(_tell_arbiters(grant, obj, '', reminder=True))
            continue
        if now - since >= timedelta(days=arbitration):
            with transaction.atomic():
                if not _still_requested(grant):
                    continue                      # un administrateur vient de trancher
                close_request(grant, grant.granted_by, ObjectGrant.STATE_REFUSED)
            title = (f"Retrait de « {_label(obj)} » refusé : aucun administrateur ne l'a tranché "
                     f"sous {arbitration} jours")
            # Chacun lit ce qu'il peut savoir : l'auteur ne voit pas le nom d'un partage transmis.
            if grant.granted_by is not None:
                who = party_label(grant, obj, grant.granted_by)
                notify_in_app([grant.granted_by], ANSWERED_KIND, title,
                              body=(f"L'accès reste à {who} ; le silence ne vaut jamais accord."),
                              url=element_url(obj), app=obj._meta.app_label, item=obj)
            if grant.beneficiary is not None:
                notify_in_app([grant.beneficiary], ANSWERED_KIND, title,
                              body="Vous gardez votre accès ; le silence ne vaut jamais accord.",
                              url=element_url(obj), app=obj._meta.app_label, item=obj)
            done['arbitration_expired'] += 1
            if grant.level == ObjectGrant.LEVEL_REMOVE:
                to_settle[(obj._meta.label, obj.pk)] = (grant, obj)
        elif now - since >= timedelta(days=remind):
            if not Notification.objects.filter(kind=ARBITRATION_REMINDER_KIND, url=url).exists():
                done['arbitration_reminded'] += bool(_tell_arbiters(
                    grant, obj, "n'a pas consenti", reminder=True))
    for grant, obj in to_settle.values():
        if (grant.level == ObjectGrant.LEVEL_REMOVE and not removal_pending(obj)
                and grant.granted_by is not None):
            _settle(grant.granted_by, obj, _element_model(grant))
    return done


# ── L'EFFACEMENT RGPD (2026-12-24) ───────────────────────────────────────────────────────────

def _still_requested(grant) -> bool:
    """La ligne attend-elle ENCORE un administrateur ? Relue SOUS VERROU, dans la transaction de
    l'appelant : un administrateur a pu répondre pendant le passage de nuit, et sa réponse
    (`_answer_erasure`, `answer_removal`) verrouille la même ligne — le passage ne l'écrase jamais."""
    from wama.common.models import ObjectGrant
    return (ObjectGrant.objects.select_for_update()
            .filter(pk=grant.pk, state=ObjectGrant.STATE_REQUESTED).exists())


def _expire_erasure(grant, obj) -> bool:
    """L'échéance d'un effacement sans décision : il se fait, en UNE transaction avec la clôture de
    sa demande — sauf si un administrateur a répondu entre-temps. Rend `True` si l'élément est effacé."""
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import close_request
    with transaction.atomic():
        if not _still_requested(grant):
            return False
        close_request(grant, grant.granted_by, ObjectGrant.STATE_GRANTED)
        _close_admin_notices(obj, (ERASURE_KIND, ERASURE_REMINDER_KIND))
        erase(grant.granted_by, obj, _element_model(grant), expired=True,
              copies=getattr(grant, 'with_copies', False), drawn=getattr(grant, 'with_drawn', False),
              asked_at=grant.created_at)
    return True


def _drawn(owner, objects, before=None) -> list:
    """Ce que `owner` a tiré de `objects` et que la case « effacer aussi » emporterait
    (`lineage.left_to`) : ses cards et ses assets. `before` : tiré avant cette date — une demande qui a
    attendu n'emporte que ce qu'elle nommait, pas ce qui est né depuis."""
    from wama.common.services.lineage import left_to
    return left_to(owner, objects, before=before)


def _cards(objects) -> list:
    """Les seules CARDS de `objects` : un asset part par le geste de la médiathèque."""
    from wama.common.utils.batch_views import element_declaration
    return [o for o in objects if element_declaration(type(o)) is not None]


def erasure_drawn(user, entry, element_model) -> list:
    """Les noms de ce que `user` a tiré de `entry` — la case « effacer aussi » de « Effacer partout »
    les liste, [] pour qui n'en est pas le propriétaire (2026-12-27)."""
    from wama.common.models import owner_id_of
    from wama.common.services.lineage import left_names
    if element_model is None or owner_id_of(entry) != getattr(user, 'pk', None):
        return []
    return left_names(_drawn(user, _objects(entry, element_model)))


def erasure_copies(user, entry, element_model, drawn: bool = False, before=None) -> int:
    """Combien de copies faites par d'autres l'effacement de `entry` emporterait, sa case cochée
    (`copies_by_others`) — ce que la page « Partages » et l'outil de l'assistant disent AVANT le geste.
    `drawn` : celles faites de ce que son propriétaire en a tiré (jusqu'à `before`, le jour d'une demande
    qui attend : `_drawn`) comptent aussi, si ça part avec lui.
    0 pour qui n'en est pas le propriétaire, et pour un élément qui n'est ni une card ni un lot."""
    from wama.common.models import owner_id_of
    if element_model is None or owner_id_of(entry) != getattr(user, 'pk', None):
        return 0
    objects = _objects(entry, element_model)
    return len(copies_by_others(objects + (_cards(_drawn(user, objects, before=before)) if drawn else []), user))


def erasure_kept(user, entry, element_model) -> str:
    """Ce que l'effacement — ou le retrait pour tous — de `entry` laisse à son propriétaire
    (`lineage.left_to`), dit AVANT le geste ; '' quand rien ne reste."""
    from wama.common.models import owner_id_of
    from wama.common.services.lineage import left_text, left_to
    if element_model is None or owner_id_of(entry) != getattr(user, 'pk', None):
        return ''
    return left_text(left_to(user, _objects(entry, element_model)))


def erasure_pending(obj) -> bool:
    """L'effacement RGPD de `obj` attend-il la validation d'un administrateur ?"""
    from wama.common.models import ObjectGrant
    return _open(_lines(obj, ObjectGrant.LEVEL_ERASE)).exists()


def request_erasure(user, entry, element_model, copies: bool = True, drawn: bool = False) -> dict:
    """Le propriétaire de `entry` (une card, ou un lot de `element_model`) en demande l'EFFACEMENT
    RGPD (art. 17) — partout, sans l'accord de ceux qui l'ont reçu (décision de Fabien du
    2026-12-24). Aussitôt quand il est administrateur, quand l'élément n'est plus partagé, ou quand
    personne d'autre ne s'en est servi (`used_by_others`) ; sinon UNE demande, qu'un administrateur
    valide (`answer_removal`) — l'élément quitte sa file en attendant. `copies` : emporter aussi les
    copies faites par d'autres (`copies_by_others`, case cochée par défaut, décision de Fabien du
    2026-12-24) — une copie compte comme un usage par autrui : un administrateur valide. `drawn` :
    emporter aussi ce que l'auteur en a TIRÉ (`_drawn`, case décochée par défaut, décision de Fabien du
    2026-12-27) — si quelqu'un d'autre s'en est servi, un administrateur valide aussi. Rend
    `{'erasure_requested', 'erased', 'copies', 'drawn', 'message'}` ; lève `RefusDePartage` en disant pourquoi
    rien n'est demandé."""
    from wama.accounts.permissions import is_admin_tier
    from wama.common.models import ObjectGrant, owner_id_of
    from wama.common.services.card_transfer import _shared_now
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.services.sharing import RefusDePartage
    from wama.common.utils.preview_registry import PreviewRegistry
    if owner_id_of(entry) is None or owner_id_of(entry) != getattr(user, 'pk', None):
        raise RefusDePartage("seul son propriétaire en demande l'effacement")
    _own_gesture_only(entry)
    if element_model is None:
        raise RefusDePartage("l'effacement RGPD vise une card ou un lot : cet élément se supprime "
                             "par son propre geste")
    if erasure_pending(entry):
        return {'erasure_requested': True, 'already': True, 'erased': False,
                'message': "Son effacement attend déjà la validation d'un administrateur."}
    objects = _objects(entry, element_model)
    if any(getattr(o, 'status', '') in OPEN_STATES for o in objects):
        raise RefusDePartage("traitement en cours : arrêtez-le d'abord")
    admin, shared = is_admin_tier(user), _shared_now(objects)
    mine = _drawn(user, objects) if drawn else []
    found = len(copies_by_others([*objects, *_cards(mine)], user)) if copies else 0
    used = ((shared and used_by_others(objects, user))
            or (bool(mine) and _shared_now(mine) and used_by_others(mine, user)))
    if admin or not (found or used):
        report = erase(user, entry, element_model, copies=bool(found), drawn=bool(mine))
        why = ("vous êtes administrateur" if admin else "il n'est plus partagé" if not shared
               else "personne d'autre ne s'en était servi")
        return {'erasure_requested': True, 'erased': True, **report,
                'message': f"Effacé partout ({why})." + (f" {report['kept']}" if (mine or not copies) and report['kept'] else '')}
    with transaction.atomic():
        grant = ObjectGrant.objects.create(
            object_type=entry._meta.label, object_id=entry.pk,
            surface=PreviewRegistry.key_of(element_model), beneficiary=None,
            level=ObjectGrant.LEVEL_ERASE, offered=True, state=ObjectGrant.STATE_REQUESTED,
            answered_at=timezone.now(), granted_by=user, with_copies=bool(copies),
            with_drawn=bool(drawn))
    told = _tell_arbiters(grant, entry, '')
    logger.info('[erasure] %s#%s : %s demande l\'effacement (RGPD), %d administrateur(s) prévenu(s)',
                entry._meta.label, entry.pk, user.username, told)
    days = _days(_arbitration_key(grant))
    with_them = (f" avec les {found} copie(s) faites par d'autres" if found else '')
    if mine:
        with_them += f"{' et' if with_them else ' avec'} les {len(mine)} élément(s) que vous en avez tirés"
    # Sans administrateur pour la valider, la demande reste posée : son échéance l'exécute — le droit
    # de la personne ne dépend pas de l'existence d'un tiers.
    return {'erasure_requested': True, 'erased': False, 'copies': found, 'drawn': len(mine),
            'message': ((f"Demande d'effacement envoyée aux administrateurs : il quitte {place_of(entry)}, et "
                         f"sera effacé partout{with_them} dès qu'un administrateur l'aura validé (au "
                         f"plus tard sous {days} jours).") if told else
                        (f"Aucun administrateur ne peut valider cette demande : il quitte {place_of(entry)}, "
                         f"et sera effacé partout{with_them} sous {days} jours."))}


def _answer_erasure(user, grant, accept: bool, reason: str = '') -> dict:
    """Un ADMINISTRATEUR valide (ou refuse) un effacement RGPD : le premier qui répond décide.
    Validé, l'élément est effacé (`erase`, ses copies avec lui si la demande le dit) ; refusé, il
    revient dans la file de son propriétaire, prévenu de qui l'a refusé et POURQUOI : un refus exige
    son motif (`reason`, RGPD art. 12.4 — gardé sur la demande, `ObjectGrant.reason`)."""
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import (AccessRequestRefused, _label, close_request,
                                                      target)
    from wama.common.services.sharing import _family_label
    from wama.common.utils.notifications import notify_in_app
    with transaction.atomic():
        grant = ObjectGrant.objects.select_for_update().get(pk=grant.pk)
        if grant.state != ObjectGrant.STATE_REQUESTED:
            raise AccessRequestRefused('cette demande a déjà reçu une réponse')
        if not may_arbitrate(user, grant):
            raise AccessRequestRefused("seul un administrateur, autre que son auteur, valide cet "
                                       "effacement")
        obj, owner = target(grant), grant.granted_by
        if obj is None or _stale(grant, obj):
            raise AccessRequestRefused("l'élément n'est plus à effacer")
        reason = (reason or '').strip()
        if not accept and not reason:
            raise AccessRequestRefused("donnez le motif du refus : son auteur le reçoit (un refus "
                                       "d'effacement se motive, RGPD art. 12.4)")
        close_request(grant, owner, ObjectGrant.STATE_GRANTED if accept else ObjectGrant.STATE_REFUSED)
        if not accept:
            grant.reason = reason
            grant.save(update_fields=['reason'])
        _close_admin_notices(obj, (ERASURE_KIND, ERASURE_REMINDER_KIND))
        # Validé, l'effacement se fait dans la même transaction : un échec laisse la demande ouverte,
        # jamais « accordée » sur un élément encore là.
        report = (erase(owner, obj, _element_model(grant), by=user,
                        copies=getattr(grant, 'with_copies', False),
                        drawn=getattr(grant, 'with_drawn', False),
                        asked_at=grant.created_at) if accept else None)
    logger.info('[erasure] %s#%s : %s %s l\'effacement', obj._meta.label, obj.pk, user.username,
                'valide' if accept else 'refuse')
    if accept:
        return {'state': grant.state, **report}
    notify_in_app([owner], ERASURE_REFUSED_KIND,
                  f"{_who(user)}, administrateur, a refusé l'effacement de « {_label(obj)} »",
                  body=f"{_family_label(obj)} : il est de nouveau dans {place_of(obj)}. Motif : {reason}",
                  url=element_url(obj), app=obj._meta.app_label, item=obj)
    return {'state': grant.state, 'erased': False}


def erase(owner, entry, element_model, *, by=None, expired=False, copies=False, drawn=False,
          origin: str = '', stopped: bool = False, told: bool = True, asked_at=None, because: str = '') -> dict:
    """EFFACER `entry` partout (2026-12-24) : les demandes qui l'attendaient se closent ; chacun de
    ceux qui l'avaient le perd et en est prévenu ; les documents du RAG tirés de lui partent chez
    tout le monde (`memory.index.erase_items_from_rag`) ; l'entrée part par le geste de retrait de
    sa file (`batch_views.discard_entry` : versions, traces, partages clos) et les fichiers qu'elle
    POSSÉDAIT sont supprimés (`released_files.delete_released`), pas seulement libérés. `by` :
    l'administrateur qui l'a validé ; `expired` : faute de décision dans le délai.

    Ce qui nommait l'élément part aussi (2026-12-24) : les fichiers versés au RAG POUR EUX-MÊMES
    (`erase_items_from_rag(paths=…)`), le texte de ses fichiers gardé par « Garder aussi dans mon
    RAG » (`owner=…`, 2026-12-25) et les notifications qui le désignaient, chez tout le monde
    (`_forget_notifications`) — seuls restent les avis de cet effacement. `copies` : les copies faites
    par d'autres (`copies_by_others`) sont effacées ensuite, chacune par ce même geste, au nom de
    l'élément d'origine (`origin`) ; une copie qui résiste se dit au journal ; `stopped` : la copie
    était en cours, son traitement a été arrêté (`_erase_copies`). `drawn` : ce que `owner` en avait tiré
    est effacé ensuite, chacun par ce même geste (`_erase_drawn`, 2026-12-27) ; `told=False` : l'un
    d'eux — l'avis de l'élément d'origine le compte, son propriétaire n'en reçoit pas un par piste.
    `because` : pourquoi, quand ce n'est pas une demande RGPD (le compte de son propriétaire est supprimé).
    `asked_at` : le jour de la demande — ce qui a été tiré de lui depuis reste, et se dit. Rend
    `{'erased', 'persons', 'rag_documents', 'files', 'copies', 'drawn', 'kept'}` — `kept` : la phrase de
    ce que `owner` en avait tiré et garde (`lineage.left_to`), dite aussi dans son avis."""
    from wama.common.memory.index import erase_items_from_rag
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import _label, withdraw_offers
    from wama.common.services.card_transfer import _cession_lines, _persons_in_force
    from wama.common.services.forks import holders_of
    from wama.common.services.lineage import left_text
    from wama.common.services.released_files import delete_released, freed_by
    from wama.common.services.sharing import _family_label
    from wama.common.services.card_transfer import leave_lot
    from wama.common.utils.batch_common import batch_model_for
    from wama.common.utils.batch_views import discard_entry
    from wama.common.utils.media_paths import copies_undone_on_failure
    from wama.common.utils.notifications import notify_in_app
    from wama.common.utils.queue_duplication import bring_home
    label, family, app = _label(entry), _family_label(entry), entry._meta.app_label
    with copies_undone_on_failure(), transaction.atomic():
        withdraw_offers(_cession_lines(entry))
        opened = (_open(_lines(entry)) | _open(_lines(entry, ObjectGrant.LEVEL_UNSHARE)))
        _read_asking(entry, set(opened.values_list('beneficiary_id', flat=True)) - {None})
        opened.update(state=ObjectGrant.STATE_REVOKED, answered_at=timezone.now())
        _close_admin_notices(entry, ASKING_KINDS)
        if type(entry) is not batch_model_for(element_model):
            leave_lot(entry, owner)          # une card d'un lot de plusieurs : elle seule part
        objects = _objects(entry, element_model)
        made = _drawn(owner, objects)            # avant : ses liens disent ce qui en vient
        mine = _drawn(owner, objects, before=asked_at) if drawn else []
        named = {(type(o), o.pk) for o in mine}
        others = copies_by_others([*objects, *_cards(mine)], owner) if copies else []
        persons = _persons_in_force(objects, exclude=owner)
        for person in persons:
            _withdraw_person(objects, person, owner)
        _withdraw_scope(objects, owner)
        # Les versions des autres DÉSIGNENT ces fichiers : elles partent aussi (`copies`), ou reçoivent d'abord les leurs —
        # l'élément s'efface en entier dans les deux cas.
        served, brought = 0, {}
        for card in holders_of(objects, kept_by=(owner.pk,)) if not copies else ():
            served += 1
            bring_home(card, copied=brought)
        files = freed_by(objects, along=others)
        kept = left_text([o for o in made if (type(o), o.pk) not in named])
        if served:
            kept = (f"{kept} " if kept else '') + (f"{served} card(s) d'autres personnes, nées de votre partage, en gardent "
                                                   "le contenu : vous aviez choisi de les leur laisser.")
        # Le texte gardé par « Garder aussi dans mon RAG » part aussi (Q1, 2026-12-25) : lu sur
        # ses fichiers, avant qu'ils partent.
        rag = erase_items_from_rag(objects, paths=files, owner=owner)
        _forget_notifications(objects)
        discard_entry(entry, element_model)
    # Les fichiers en DERNIER, la base déjà effacée : un fichier qui résiste se dit au journal, il ne
    # fait pas revenir un élément à moitié effacé (`delete_released` revérifie qu'aucune card ne
    # s'en sert).
    # Un asset a supprimé le sien par son propre geste (`UserAsset.discard`) : on compte ce qui n'est plus là.
    # Après les copies : une version désigne les fichiers de l'originale jusqu'à ce qu'elle parte.
    erased_copies = _erase_copies(others, label)
    try:
        if files:
            delete_released(owner, paths=files)
    except Exception:
        logger.exception('[erasure] %s#%s : fichiers non supprimés (%s)', entry._meta.label, entry.pk,
                         ', '.join(map(str, files)))
    deleted = [f for f in files if not os.path.lexists(os.path.join(settings.MEDIA_ROOT, f))]
    erased_mine, resisting = _erase_drawn(owner, mine) if drawn else (0, [])
    if resisting:
        kept = (f"{kept} " if kept else '') + (
            f"{len(resisting)} élément(s) que vous en avez tirés n'ont pas pu être effacés : "
            f"{', '.join(resisting[:3])}{' …' if len(resisting) > 3 else ''}.")
    asker = (f"l'auteur de « {origin} », dont c'était une copie" if origin else "son propriétaire")
    asked = because or f"{asker} en a demandé l'effacement (RGPD)"
    if persons:
        notify_in_app(persons, 'access_revoked', f"« {label} » a été effacé",
                      body=(f"{family} : {asked}. Il n'existe plus "
                            "dans WAMA."), url='', app=app)
    if origin:
        # Une COPIE effacée avec son origine : son titulaire n'a rien demandé, il en est prévenu.
        # Son titre la nomme comme son titulaire la connaît (relecture du 2026-12-24 : il ne nommait
        # que l'original).
        notify_in_app([owner], 'access_revoked',
                      f"« {label} », votre copie de « {origin} », a été effacée",
                      body=(f"{family} : « {label} » était une copie de « {origin} », dont l'auteur a "
                            "demandé l'effacement (RGPD), copies comprises. Elle n'existe plus dans "
                            "WAMA." + (" Son traitement en cours a été arrêté." if stopped else '')
                        + (f' {kept}' if kept else '')),
                      url='', app=app)
        return {'erased': True, 'persons': len(persons), 'rag_documents': rag,
                'files': len(deleted), 'copies': 0, 'drawn': 0, 'kept': kept}
    how = (f"validé par {_who(by)}, administrateur" if by is not None
           else "faute de décision d'un administrateur dans le délai" if expired else "")
    # Une copie qui a résisté se DIT (relecture du 2026-12-24) : elle reste chez son titulaire.
    left = len(others) - erased_copies
    resisted = (f" {left} copie(s) n'ont pas pu être effacées : elles restent chez leur titulaire."
                if left else '')
    with_mine = f"{erased_mine} élément(s) que vous en aviez tirés, " if erased_mine else ''
    if told:
        notify_in_app([owner], ERASURE_DONE_KIND, f"« {label} » est effacé partout",
                      body=(f"{family} : effacé" + (f" ({how})" if how else '') + f" — chez "
                            f"{len(persons)} personne(s) qui l'avaient reçu, {erased_copies} copie(s) "
                            f"faite(s) par d'autres, {with_mine}{rag} document(s) du RAG, "
                            f"{len(deleted)} fichier(s). "
                            "Seule reste la trace de ses partages (qui, quand), sans contenu." + resisted
                            + (f' {kept}' if kept else '')),
                      url='', app=app)
    logger.info('[erasure] %s#%s effacé (%s) : %d personne(s), %d copie(s), %d document(s) RAG, '
                '%d fichier(s)', entry._meta.label, entry.pk, how or 'aussitôt', len(persons),
                erased_copies, rag, len(deleted))
    return {'erased': True, 'persons': len(persons), 'rag_documents': rag, 'files': len(deleted),
            'copies': erased_copies, 'drawn': erased_mine, 'kept': kept,
            **({'copies_left': left} if left else {})}


def _stop_first(element) -> bool:
    """Arrête `element` s'il est en attente ou EN COURS, par le geste ⏹ (`item_views.stop_element`) — sa
    tâche ne survit pas à son effacement ; vrai si quelque chose a été arrêté. La tâche n'est tuée qu'à la
    VALIDATION de la transaction (`stop_instance`) : un élément qui résiste garde la sienne (relecture
    du 2026-12-24). PENDING est l'état d'une card neuve ou dupliquée, au repos : elle n'a rien en cours
    sauf si une tâche lui est confiée (seconde relecture du 2026-12-24)."""
    from wama.common.models import JOB_PENDING
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.utils.item_views import stop_element
    before = getattr(element, 'status', '')
    busy = before in OPEN_STATES or (before == JOB_PENDING and bool(getattr(element, 'task_id', None)))
    return busy and stop_element(element) != before


def _erase_drawn(owner, mine) -> tuple:
    """Efface ce que `owner` avait tiré d'un élément effacé (la case du geste, 2026-12-27) : une card par
    le geste d'effacement (partagée comprise — « partout » le vaut aussi pour elle), un asset par le
    retrait de la médiathèque, ses documents du RAG avec lui. Chacun dans sa transaction : ce qui résiste
    se dit et n'arrête pas les autres. Rend `(combien sont partis, [noms de ce qui reste])`."""
    from wama.common.memory.index import erase_items_from_rag
    from wama.common.models import owner_id_of
    from wama.common.services.lineage import left_names
    from wama.common.utils.batch_views import element_declaration
    from wama.media_library.models import UserAsset
    from wama.media_library.services import delete_asset, freed_file
    done, resisting = 0, []
    for before in mine:
        model, [name] = type(before), left_names([before])
        obj = model._default_manager.filter(pk=before.pk).first()       # parti avec un autre
        if obj is None or owner_id_of(obj) != owner.pk:
            continue
        try:
            with transaction.atomic():
                if element_declaration(model) is not None:
                    _stop_first(obj)
                    erase(owner, obj, model, told=False)
                elif isinstance(obj, UserAsset):
                    erase_items_from_rag([obj], paths=[p for p in [freed_file(obj)] if p], owner=owner)
                    _forget_notifications([obj])
                    delete_asset(obj)
                else:
                    resisting.append(name)
                    continue
            done += 1
        except Exception:
            logger.exception('[erasure] %s, tiré de l\'élément effacé, non effacé', name)
            resisting.append(name)
    return done, resisting


def _erase_copies(copies, origin: str) -> int:
    """Efface chacune des `copies` d'un élément effacé (`copies_by_others`) par le geste d'effacement,
    au nom de son titulaire, chacune dans sa transaction : une copie qui résiste se dit au journal et
    n'arrête pas les autres. La dernière trouvée d'abord : une version part avant la copie dont elle désigne les
    fichiers. Rend combien sont parties."""
    from django.contrib.auth import get_user_model
    from wama.common.models import owner_id_of
    done = 0
    for copy in reversed(copies):
        holder = get_user_model().objects.filter(pk=owner_id_of(copy)).first()
        if holder is None:
            continue
        try:
            with transaction.atomic():
                # Une copie en cours s'arrête d'abord, et son titulaire le lit.
                erase(holder, copy, type(copy), origin=origin, stopped=_stop_first(copy))
            done += 1
        except Exception:
            logger.exception('[erasure] copie %s#%s de « %s » non effacée', copy._meta.label, copy.pk,
                             origin)
    return done


def _forget_notifications(objects) -> int:
    """Efface les notifications qui DÉSIGNENT `objects` (son app, son type, son numéro), chez tout le
    monde : leur titre nomme un élément effacé, le résumé du lendemain les citerait encore et leur
    lien mène à une page vide (relecture du 2026-12-24). Les avis de l'effacement, écrits après, ne
    désignent plus l'élément. Rend combien."""
    return _notifications_of(*objects).delete()[0] if objects else 0
