"""SUPPRIMER UN COMPTE, avec des choix — ce qu'il contient ne part plus d'un seul coup (2026-12-29).

Demande de Fabien : *« à la suppression du compte, il faudrait des choix de suppression de ce que contient le
compte […] en s'appuyant et en réutilisant les mécanismes et choix déjà en place par ailleurs »* ; et, dès le
2026-12-09 : *« vider tout ce qui lui appartient, sauf ce qu'il a partagé, qui reviendra aux personnes avec qui
les éléments ont été partagés »*. Jusque-là, `user.delete()` effaçait tout par cascade : le partagé compris, sans
prévenir personne, les fichiers laissés sur le disque, et un modèle ou un manifeste privé devenu SYSTÈME.

Aucun geste neuf ici : chaque élément part par CELUI de sa famille, comme si son propriétaire l'avait retiré.
  • ce qui est PARTAGÉ change de propriétaire (`card_transfer.relinquish_element` / `relinquish_lot`, la décision
    que lit aussi la purge des durées de conservation) : un héritier l'ACCEPTE — d'où une suppression en deux
    temps, le compte restant fermé tant qu'une réponse est attendue ;
  • le reste est EXAMINÉ par un administrateur ou un responsable de son unité (il ne bouge pas : la page de revue,
    `closure_review`, le garde ou le rejette élément par élément), TRANSFÉRÉ à une personne (`transfer_card` /
    `transfer_lot`) ou SUPPRIMÉ (`batch_views.discard_entry`, `ownership.remove_row`), au choix de l'administrateur ;
  • ce que l'on ne peut ni céder ni transférer RESTE, et le compte avec lui, jusqu'à ce qu'un administrateur
    choisisse de l'effacer aussi (`force`, pour les seules raisons `FORCED`) ; un lot se juge alors card par card ;
  • une famille « à son auteur » (`registries.OWNED`) dit ce qu'elle devient (`Registry.when_account_closes`) : un
    classeur — avec ce qu'il range — et un document du RAG suivent le choix ; une discussion s'examine, et ne se
    transfère que sur un accord exprès (`personal`) ; un souvenir s'examine et ne se transfère jamais. Le reste part
    avec le compte, comme ses réglages, ses profils et ses clés. Ceux à qui c'était partagé en personne sont prévenus ;
  • ses apps du bac à sable et ses projets S'EXAMINENT avec le reste quand plus personne n'en répond (`closure_holdings`) ;
    sans examen, une app passe à cette personne, sinon à ses autres développeurs, sinon aux administrateurs
    (`sandbox.replace_contributor`) ; un projet dont il était le seul membre suit le choix, tout autre reste à ses membres
    et un administrateur en propose la propriété.

L'état vit dans les réglages durables du compte (`user_settings`, clé `accounts.closure`) : aucune table. `advance`
est REJOUABLE — la tâche lancée par le geste, puis chaque nuit après les délais des reprises — et ne traite que
ce qui reste. Réactiver le compte annule tout (`cancel`)."""
from __future__ import annotations

import logging
import os
from collections import Counter, deque
from datetime import timedelta
from pathlib import Path
from typing import NamedTuple

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from wama.common.utils.media_paths import copies_undone_on_failure

logger = logging.getLogger(__name__)

#: La clé a changé avec le choix « examiner » (`closing` avant) : un worker resté sur l'ancien code, pour qui tout
#: choix inconnu voulait dire « supprimer », ne lit pas ces choix-ci.
APP, KEY = 'accounts', 'closure'
ERASE, TRANSFER, REVIEW = 'erase', 'transfer', 'review'
CHOICES = {REVIEW: "Faire examiner par une personne", TRANSFER: "Transférer à une personne", ERASE: "Supprimer"}
#: Les choix qui désignent quelqu'un.
TO_SOMEONE = (REVIEW, TRANSFER)
CLOSED_KIND, BLOCKED_KIND = 'account_closed', 'account_closing_blocked'

#: Pourquoi un élément reste, clé → ce qu'on en dit à l'administrateur. Jamais le nom de l'élément : il ne voit
#: pas ce qui est privé.
LEFT_REASONS = {
    'person': "contiennent la voix ou le visage d'une personne : ils ne changent pas de propriétaire sans l'accord du leur",
    'protected': "sont protégés : ils ne changent pas de propriétaire sans l'accord du leur",
    'unmovable': "ne se transfèrent pas d'un compte à l'autre (une session du Lab)",
    'nobody': "sont partagés, et personne ne les a repris",
    'twin': "existent déjà à l'identique chez la personne désignée",
    'installed': "sont des modèles installés : désinstallez-les d'abord, ou transférez-les",
    'running': "sont en cours de traitement : ils seront repris cette nuit, une fois finis",
    'restart': "attend la relance de WAMA : une application retirée y est encore chargée",
    'recipient': "attendent un destinataire : la personne désignée n'a plus de compte actif",
    'failed': "n'ont pas pu être traités (le détail est au journal du serveur)",
}
#: Ce que « effacer aussi » efface : ce que PERSONNE ne peut reprendre. Un échec, un destinataire parti ou un
#: traitement en cours se retente ; ils n'effacent rien.
FORCED = ('person', 'protected', 'unmovable', 'nobody', 'twin')
GONE, GIVEN, WAITING, TO_REVIEW = 'gone', 'given', 'waiting', 'to_review'
#: Ce que décide qui examine (`closure_review`) ; '' : personne n'a encore décidé.
KEEP, REJECT = 'keep', 'reject'
#: Rien ne se lance sur un compte fermé : « en cours » passé ce délai, le traitement est mort avec son worker.
RUN_AT_MOST = timedelta(days=2)


class ClosureRefused(ValueError):
    """La suppression d'un compte ne se fait pas : le motif, pour l'administrateur."""


class Entry(NamedTuple):
    """Ce qui part d'un bloc : un lot, une card seule, un asset — ou une ligne de catalogue (`row`)."""
    target: object
    model: type
    is_lot: bool = False
    is_row: bool = False

    def objects(self) -> list:
        from wama.common.services.card_transfer import _ceded_objects
        return _ceded_objects(self.target, None if self.is_row else self.model)


# ── Ce que contient un compte ────────────────────────────────────────────────────────────────────

def element_models() -> list:
    """Chaque modèle dont une ligne est un ÉLÉMENT de travail à son `user` : les sources du journal (cards de
    toutes les apps, sessions du Lab, exécutions du Studio), et ceux qui déclarent leur propre retrait
    (`discard` : un asset de la médiathèque). Une app neuve y entre sans une ligne."""
    from django.apps import apps

    from wama.common.services.journal import sources
    found = [s.model for s in sources() if s.champ_user == 'user']
    found += [m for m in apps.get_models()
              if hasattr(m, 'discard') and any(f.name == 'user' for f in m._meta.concrete_fields) and m not in found]
    gone = removed_apps()
    return [m for m in found if m._meta.app_label not in gone]


def _tables() -> set:
    from django.db import connection
    return set(connection.introspection.table_names())


def removed_apps() -> set:
    """Les apps RETIRÉES depuis que ce processus a démarré (`app_sandbox remove`) : leur code y est encore chargé, leurs tables
    et leurs données ne sont plus. Rien à y céder ni à y supprimer — et aucun compte ne se supprime avant la relance, la
    cascade de Django cherchant encore ses lignes dans ces tables."""
    from django.apps import apps
    from wama.common.sandbox import LABEL_RE
    twins = [m for m in apps.get_models() if LABEL_RE.match(m._meta.app_label) and m._meta.managed]
    tables = _tables() if twins else set()
    return {m._meta.app_label for m in twins if m._meta.db_table not in tables}


def _families(provenance: str) -> list:
    from wama.common.registries import REGISTRIES
    return [r for r in REGISTRIES.values() if r.provenance == provenance]


def _family_model(registry):
    from wama.common.registries import family_rows
    return family_rows(registry).model


def _family_owned(registry, account):
    from wama.common.models import owner_field_of
    from wama.common.registries import family_rows
    rows = family_rows(registry)
    return rows.filter(**{owner_field_of(rows.model): account})


def catalogue_rows(account) -> list:
    """Les lignes de catalogue dont il est l'AUTEUR (familles « système et auteurs » : skills, thèmes, modèles…), et
    tout manifeste à lui : sans auteur, elles deviendraient SYSTÈME. Le manifeste d'un projet suit son projet."""
    from wama.common.models import Manifest
    from wama.common.registries import MIXED
    rows = [row for registry in _families(MIXED) for row in _family_owned(registry, account)]
    seen = {(type(row), row.pk) for row in rows}
    return rows + [m for m in Manifest.objects.filter(owner=account).exclude(manifest_kind='project')
                   if (Manifest, m.pk) not in seen]


def personal_rows(account, plan: dict) -> list:
    """Les éléments « à leur auteur » que le choix concerne (`Registry.when_account_closes`) : examinés avec le reste, ou
    remis à la personne désignée ; [] quand le choix est de supprimer : ils partent avec le compte."""
    from wama.common.registries import ASKED, FOLLOWS, OWNED
    choice = plan.get('choice')
    if choice not in TO_SOMEONE:
        return []
    found = []
    for registry in _families(OWNED):
        fate = registry.when_account_closes
        if fate == FOLLOWS:
            found += _family_owned(registry, account)
        elif choice == REVIEW:
            found += _examined(registry, account)
        elif fate == ASKED and plan.get('personal'):
            found += _readable(registry, account)
    return found


def _examined(registry, account) -> list:
    """Ce qu'une famille `ASKED` ou `EXAMINED` donne à examiner ; de la seconde, son modèle le dit (`worth_examining`)."""
    from wama.common.registries import ASKED, EXAMINED
    if registry.when_account_closes == ASKED:
        return _readable(registry, account, protected=True)
    if registry.when_account_closes != EXAMINED:
        return []
    rows = _family_owned(registry, account)
    return list(rows.model.worth_examining(rows))


def _readable(registry, account, protected: bool = False) -> list:
    """Ce qu'on donne à lire d'une famille `ASKED` : ce que son auteur VOIT dans sa page (une discussion ; pas un fil
    d'API, ni celui d'un salon). `protected` : ce qu'il a protégé aussi, qu'un administrateur seul examine."""
    from wama.common.services import binders
    from wama.common.services.protection import protected_elements
    family = binders.filing_family(registry.key)
    if family is None:
        return []
    rows = list(family.visible(account, binders.ELEMENT, _family_owned(registry, account).values_list('pk', flat=True)).values())
    if protected:
        return rows
    held = {o.pk for o, _level in protected_elements(rows)}
    return [row for row in rows if row.pk not in held]


def entries(account, plan: dict) -> list:
    """Tout ce qui se cède, se transfère ou se supprime : les lots, les éléments seuls, les lignes de catalogue, et ce
    qui est à leur auteur quand quelqu'un le reçoit."""
    from wama.common.utils.batch_common import batch_elements, batch_model_for, prefetch_elements
    found = []
    for model in element_models():
        lot_model, inside = batch_model_for(model), set()
        lots = list(lot_model._default_manager.filter(user=account)) if lot_model is not None else []
        prefetch_elements(lots, model)
        for lot in lots:
            inside |= {e.pk for e in batch_elements(lot, model)}
            found.append(Entry(lot, model, is_lot=True))
        found += [Entry(e, model) for e in _alone(model, account).exclude(pk__in=inside)]
    return found + [Entry(row, type(row), is_row=True) for row in catalogue_rows(account) + personal_rows(account, plan)]


def _alone(model, account):
    """Les lignes de `model` à `account` qui sont un élément à elles seules : pas la part d'une autre ligne du même modèle
    (`PART_OF`, une exécution de lot du Studio et celles de ses éléments), qui la suit."""
    rows, whole = model._default_manager.filter(user=account), getattr(model, 'PART_OF', '')
    return rows.filter(**{f'{whole}__isnull': True}) if whole else rows


def movable(model) -> bool:
    """Un élément d'un modèle que le transfert connaît : il porte une portée (`ScopedVisibility`), ou dit lui-même ce qui le
    suit (`change_hands` : une exécution du Studio). Les fichiers d'une session du Lab vivent dans des lignes que le
    transfert ne suit pas."""
    from wama.common.models import Manifest, ScopedVisibility
    return issubclass(model, (ScopedVisibility, Manifest)) or hasattr(model, 'change_hands')


def _family_name(model) -> str:
    from wama.common.app_registry import app_identity
    from wama.common.services.journal import sources
    from wama.common.utils.preview_registry import PreviewRegistry
    key = PreviewRegistry.key_of(model) or next((s.app for s in sources() if s.model is model), '')
    return app_identity(key or model._meta.app_label)['label']


def _tally(label: str, rows: list) -> dict:
    """Des COMPTES sur `rows`, jamais un nom : ce qui est partagé, et ce qui ne changera pas de mains. Un élément
    protégé ET partagé se reprend : sa protection le suit."""
    from wama.common.services.card_transfer import _shared_among
    from wama.common.services.protection import protected_elements
    from wama.common.services.sharing import consent_subject
    shared = {(type(o), o.pk) for o in _shared_among(rows)}
    held = {(type(o), o.pk) for o, _level in protected_elements(rows)} - shared
    held |= {(type(o), o.pk) for o in rows if consent_subject(o) or not movable(type(o))}
    return {'label': label, 'total': len(rows), 'shared': len(shared), 'held': len(held)}


def home_of(account_id) -> Path:
    return Path(settings.MEDIA_ROOT) / 'users' / str(int(account_id))


def _home_files(account_id):
    for folder, _dirs, names in os.walk(home_of(account_id)):
        for name in names:
            yield Path(folder) / name


def inventory(account, admin=None) -> dict:
    """Ce que contient `account`, en COMPTES par famille — la fenêtre de suppression et l'outil de l'assistant. `admin` :
    qui la lit, proposé pour examiner quand l'unité du compte n'a pas de responsable."""
    from wama.common.models import Project
    from wama.common.registries import ASKED, EXAMINED, OWNED
    from wama.common.sandbox import apps_developed_by
    from wama.common.services.card_transfer import _shared_among
    from wama.common.services.protection import protected_elements

    from .closure_holdings import alone_in
    from .closure_review import review_url, suggested
    families = [_tally(_family_name(model), rows) for model in element_models()
                if (rows := list(_alone(model, account)))]
    by_label = {}
    for row in catalogue_rows(account):
        by_label.setdefault(_row_family(row), []).append(row)
    families += [_tally(label, rows) for label, rows in by_label.items()]
    size = files = 0
    for path in _home_files(account.pk):
        try:
            size += path.lstat().st_size
            files += 1
        except OSError:
            continue
    plan = plan_of(account)
    total = {key: sum(f[key] for f in families) for key in ('total', 'shared', 'held')}
    return {'username': account.get_username(), 'families': families, **total,
            'personal': [{'label': r.label, 'total': len(rows), 'shared': len(_shared_among(rows)),
                          'held': len(protected_elements(rows)), 'becomes': r.when_account_closes,
                          **({'examined': len(_examined(r, account))} if r.when_account_closes in (ASKED, EXAMINED) else {})}
                         for r in _families(OWNED) if (rows := list(_family_owned(r, account)))],
            'projects': Project.objects.filter(owner=account).count(), 'projects_alone': alone_in(account),
            'apps': len(apps_developed_by(account.get_username())), 'reviewer': suggested(account, admin),
            'files': files, 'size_mb': round(size / 1024 ** 2, 1),
            'closing': bool(plan), 'choice': plan.get('choice', ''), 'waiting': plan.get('waiting', 0),
            'to_review': plan.get('to_review', 0),
            'review_url': review_url(account.pk) if plan.get('choice') == REVIEW else '',
            'left': _left_lines(plan.get('left') or {})}


def _row_family(row) -> str:
    from wama.common.registries import family_of
    registry = family_of(row)
    return registry.label if registry is not None else 'Manifestes'


def _left_lines(left: dict) -> list:
    return [{'count': n, 'reason': LEFT_REASONS.get(key, LEFT_REASONS['failed'])} for key, n in left.items() if n]


# ── L'état ───────────────────────────────────────────────────────────────────────────────────────

def plan_of(account) -> dict:
    """Ce qui a été choisi pour un compte en cours de suppression ; {} pour tout autre."""
    from wama.common.utils.user_settings import get_user_app_setting
    return get_user_app_setting(account, APP, KEY) or {}


def _keep(account, plan: dict) -> None:
    from wama.common.utils.user_settings import save_user_app_settings
    save_user_app_settings(account, APP, {KEY: plan})


def closing_accounts() -> list:
    from wama.common.utils.user_settings import setting_holders
    return [account for account in setting_holders(APP, KEY) if plan_of(account)]


def refusal(admin, account) -> str:
    """Pourquoi `admin` ne supprime pas `account`, ou ''."""
    from .permissions import is_admin_tier, is_guest_account
    if not is_admin_tier(admin):
        return "Supprimer un compte est réservé à un administrateur."
    if account.pk == admin.pk:
        return "Vous ne pouvez pas vous supprimer vous-même."
    if is_guest_account(account):
        return f"Le compte {account.get_username()} est un compte de service : il ne se supprime pas."
    return ''


def _recipient(account, text: str):
    from wama.common.services.card_transfer import find_recipient
    from wama.common.services.sharing import RefusDePartage
    try:
        found = find_recipient(text, None)
    except RefusDePartage as exc:
        raise ClosureRefused(str(exc)) from exc
    if found.pk == account.pk:
        raise ClosureRefused("Le destinataire ne peut pas être le compte que vous supprimez.")
    return found


def close(admin, account, choice: str, recipient: str = '', force: bool = False, personal: bool = False) -> dict:
    """Le geste de l'administrateur : le compte est FERMÉ aussitôt, son choix est gardé, et le travail part en
    tâche (`common.close_account`) — des centaines de cards ne tiennent pas dans une requête. Refaire le geste sur
    un compte déjà en cours change le choix (ce que personne n'a repris). `recipient` : qui reçoit, ou qui est
    prévenu d'examiner — par défaut un responsable de son unité, sinon `admin`. `force` et `personal` (lui remettre aussi
    les discussions) ne valent que pour un transfert ou une suppression : qui examine décide lui-même de chaque élément.
    Lève `ClosureRefused`."""
    from .closure_review import may_review, suggested
    if reason := refusal(admin, account):
        raise ClosureRefused(reason)
    if choice not in CHOICES:
        raise ClosureRefused(f"Choix inconnu : {', '.join(CHOICES)}.")
    if choice == REVIEW and not (recipient or '').strip():
        recipient = suggested(account, admin)
    heir = _recipient(account, recipient) if choice in TO_SOMEONE else None
    if choice == REVIEW and not may_review(heir, account):
        raise ClosureRefused(f"{heir.get_username()} n'est ni administrateur ni responsable de l'unité de ce compte.")
    with transaction.atomic():
        # Verrouillé : un passage en cours réécrit le plan en finissant, il effacerait ce choix-ci (`advance`).
        if not get_user_model().objects.select_for_update(no_key=True).filter(pk=account.pk).exists():
            raise ClosureRefused("Ce compte est déjà supprimé.")
        before = plan_of(account)
        account.refresh_from_db(fields=['is_active'])
        if account.is_active:
            account.is_active = False
            account.save(update_fields=['is_active'])
        same = choice == REVIEW == before.get('choice') and before.get('recipient') == heir.pk
        _keep(account, {'choice': choice, 'recipient': getattr(heir, 'pk', None),
                        'force': bool(force) and choice != REVIEW, 'personal': bool(personal) and choice == TRANSFER,
                        **({key: before[key] for key in ('told', 'told_of', 'recalled', 'to_review', 'reserved') if key in before} if same else {}),
                        'by': admin.pk, 'since': before.get('since') or timezone.now().isoformat()})
        transaction.on_commit(lambda: _launch(account.pk), robust=True)
    logger.info('[comptes] suppression de %s demandée par %s (%s%s)', account.get_username(),
                admin.get_username(), choice, ', tout' if force else '')
    return {'username': account.get_username(), 'choice': choice}


def _launch(account_id) -> None:
    from wama.common.tasks import close_account_task
    close_account_task.delay(account_id)


def resume(usernames) -> None:
    """Ce qui retenait le départ de ces comptes vient d'aboutir (le retrait d'une de leurs apps) : il reprend."""
    for account in closing_accounts():
        if account.get_username() in usernames:
            _launch(account.pk)


def cancel(account) -> bool:
    """Le compte est RÉACTIVÉ : sa suppression s'arrête là. Les reprises qu'ELLE proposait et qui sont encore sans
    réponse sont effacées — l'élément lui revient, ceux qu'on sollicitait sont prévenus, et pourront l'être de nouveau
    (une ligne « retirée » les écarterait : `card_transfer._stages`). Ce dont la personne s'était dessaisie elle-même
    avant suit son cours ; ce qui est déjà parti ne revient pas."""
    from wama.common.models import Notification, ObjectGrant, Project
    from wama.common.services.access_requests import _label, request_page_url, target
    from wama.common.services.card_transfer import _cession_lines
    from wama.common.utils.notifications import notify_in_app
    from wama.common.utils.user_settings import clear_user_app_settings
    plan = plan_of(account)
    if not plan:
        return False
    since = parse_datetime(plan['since'])
    with transaction.atomic():
        clear_user_app_settings(account, APP, [KEY])
        # Le cache, encore une fois validé : une lecture entre les deux y aurait remis l'ancien choix.
        transaction.on_commit(lambda: clear_user_app_settings(account, APP, [KEY]), robust=True)
        for line in (ObjectGrant.objects.filter(
                offered=True, level=ObjectGrant.LEVEL_OWN, state=ObjectGrant.STATE_OFFERED, granted_by=account,
                ).exclude(object_type=Project._meta.label)
                .select_related('beneficiary')):
            obj = target(line)
            if obj is not None and _cession_lines(obj).filter(created_at__lt=since).exists():
                continue                                       # sa propre cession, passée au suivant entre-temps
            Notification.objects.filter(recipient=line.beneficiary, url=request_page_url(line)).update(
                url='', read_at=timezone.now())
            line.delete()
            if obj is not None:
                notify_in_app([line.beneficiary], 'ownership_expired', f"« {_label(obj)} » n'est plus à reprendre",
                              body=f"{account.get_username()} le garde. Votre accès reste le même.")
    logger.info('[comptes] suppression de %s annulée : compte réactivé', account.get_username())
    return True


# ── Le travail ───────────────────────────────────────────────────────────────────────────────────

def _why(entry: Entry, exc=None) -> str:
    """La clé de `LEFT_REASONS` d'une entrée qui n'a pas pu changer de mains."""
    from wama.common.services.card_transfer import ALREADY_THEIRS, NO_HEIR
    from wama.common.services.protection import protected_elements
    from wama.common.services.sharing import consent_subject
    objects = entry.objects()
    if not movable(entry.model):
        return 'unmovable'
    if str(exc) in (NO_HEIR, ALREADY_THEIRS):
        return 'nobody' if str(exc) == NO_HEIR else 'twin'
    if any(consent_subject(o) for o in objects):
        return 'person'
    if protected_elements(objects):
        return 'protected'
    logger.warning('[comptes] %s#%s non traité : %s', entry.target._meta.label, entry.target.pk, exc)
    return 'failed'


def _cards(entry: Entry) -> list:
    """Les cards d'un lot, chacune une entrée ; [] pour tout autre."""
    return [Entry(card, entry.model) for card in entry.objects()[1:]] if entry.is_lot else []


def _follow(account, entry: Entry, plan: dict, heir, verdict: str, shared: bool = False) -> tuple:
    """Ce que personne n'a repris suit le choix : à examiner tant que personne n'a décidé (`verdict`), remis à `heir`, ou
    effacé. Rend ce que rend `_settle`."""
    if plan['choice'] == REVIEW and not verdict:
        return Counter({TO_REVIEW: 1}), []
    if plan['choice'] == ERASE or verdict == REJECT:
        size = max(1, len(_cards(entry)))
        return Counter({_erase(account, entry, shared): size}), []
    return _hand_over(account, entry, heir, plan, shared)


def _hand_over(account, entry: Entry, heir, plan: dict, shared: bool = False) -> tuple:
    """Transfère `entry` à `heir`, ses partages gardés. Rend, comme `_settle`, combien d'éléments par issue — `GIVEN`,
    `GONE` (effacés sur le choix exprès, `FORCED`), ou la raison qui les retient — et ce qui se juge à part."""
    reviewed = plan['choice'] == REVIEW
    cards, why = _cards(entry), _transfer(account, entry, heir, agreed=reviewed)
    if why != GIVEN and len(cards) > 1:
        return Counter(), cards
    if why in FORCED and plan.get('force') and not reviewed:   # garder n'efface jamais
        why = _erase(account, entry, shared)
    return Counter({why: max(1, len(cards))}), []


def _transfer(account, entry: Entry, heir, agreed: bool = False) -> str:
    """Le transfert d'UNE entrée : `GIVEN`, ou la raison qui la retient. `agreed` : `heir` est qui a examiné l'élément et
    décidé de le garder — protégé, il le reste chez lui, et l'accord s'écrit à SON nom. Personne ne consent à la
    place d'une autre pour sa voix ou son visage."""
    from wama.common.services.card_transfer import _shared_among, take_over, transfer_card, transfer_lot
    from wama.common.services.sharing import RefusDePartage, consent_subject
    if not movable(entry.model):
        return 'unmovable'
    if heir is None:
        return 'recipient'
    objects = entry.objects()
    shared = bool(_shared_among(objects))
    said = {'consent': True, 'agreed_by': heir} if agreed and not any(consent_subject(o) for o in objects) else {}
    try:
        with transaction.atomic():
            if entry.is_lot:
                transfer_lot(account, entry.target, entry.model, heir, keep_shares=True, **said)
            else:
                transfer_card(account, entry.target, heir, keep_shares=True, **said)
            if shared:
                take_over(account, heir, entry.target, objects,
                          f"le compte de {account.username} est supprimé, {heir.username} l'a reçu.")
    except RefusDePartage as exc:
        return _why(entry, exc)
    return GIVEN


def _erase(account, entry: Entry, shared: bool = False) -> str:
    """L'effacement d'une entrée, partagée ou non : `GONE`, ou `installed` — la ligne d'un modèle installé retirée
    seule, la synchronisation du catalogue la recréerait SYSTÈME, ses poids étant toujours là."""
    if entry.is_row and getattr(entry.target, 'is_downloaded', False):
        return 'installed'
    (_erase_shared if shared else _remove)(account, entry)
    return GONE


def _remove(account, entry: Entry) -> None:
    from wama.common.manifests.ownership import remove_row
    from wama.common.utils.batch_views import discard_entry
    if entry.is_row:
        remove_row(account, entry.target)
    elif type(entry.target)._default_manager.filter(pk=entry.target.pk).exists():
        discard_entry(entry.target, entry.model)


def _erase_shared(account, entry: Entry) -> None:
    """Ce qui est partagé et que rien ne peut faire changer de mains, effacé chez tout le monde — sur le choix
    EXPRÈS d'un administrateur ; ceux qui l'avaient en sont prévenus."""
    from wama.common.services.share_removal import erase
    if entry.is_row:
        return _remove(account, entry)
    erase(account, entry.target, entry.model, told=False,
          because="le compte de son propriétaire est supprimé, et personne ne pouvait le reprendre")


def _settle(account, entry: Entry, plan: dict, heir, verdict: str = '') -> tuple:
    """UNE entrée, par le geste de sa famille. Rend combien d'éléments par issue — `GONE`, `GIVEN`, `WAITING` (une
    réponse est attendue), `TO_REVIEW` (une décision l'est : une par entrée), ou la raison qui les retient
    (`LEFT_REASONS`) — et les entrées à juger À PART : les cards d'un lot qui ne part pas d'un bloc, chacune dans SA
    transaction (un échec n'annule pas les fichiers des autres). `verdict` : ce que `heir`, qui examine, a décidé."""
    from wama.common.models import normalize_job_status
    from wama.common.services.card_transfer import _cession_lines, relinquish_element, relinquish_lot
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.services.share_removal import _stop_first, erasure_pending
    from wama.common.services.sharing import RefusDePartage
    entry.target.refresh_from_db()                             # les cards lues d'avance (`entries`) se relisent ici
    size = max(1, len(_cards(entry)))
    if any(erasure_pending(o) for o in entry.objects()):
        return Counter({WAITING: size}), []                    # « Effacer partout (RGPD) » demandé : un admin y répond d'abord
    for element in entry.objects():
        _stop_first(element)
    entry.target.refresh_from_db()
    cards = _cards(entry)
    if _is_personal(entry):                                    # partagé ou non, il passe avec ses partages
        return _follow(account, entry, plan, heir, verdict)
    if (any(normalize_job_status(getattr(o, 'status', '')) in OPEN_STATES for o in entry.objects())
            and timezone.now() - parse_datetime(plan['since']) < RUN_AT_MOST):
        return Counter({'running': size}), []                  # une analyse du Lab, que ⏹ n'arrête pas d'ici
    try:
        report = (relinquish_lot(entry.target, entry.model) if entry.is_lot
                  else relinquish_element(entry.target))
    except RefusDePartage as exc:
        why = _why(entry, exc)
        # Une seule card retient tout le lot : chacune se juge. Refusé d'un bloc par tous, il reste entier : ses cards,
        # seules, seraient reproposées à ceux qui viennent de le refuser.
        if len(cards) > 1 and not (why == 'nobody' and _cession_lines(entry.target).exists()):
            return Counter(), cards
        if plan['choice'] == REVIEW:
            return _follow(account, entry, plan, heir, verdict, shared=True)
        if why == 'nobody' and plan['choice'] in TO_SOMEONE:
            return _hand_over(account, entry, heir, plan, shared=True)
        if why in FORCED and plan.get('force'):
            why = _erase(account, entry, shared=True)
        return Counter({why: size}), []
    if report is not None and not report.get('partial'):
        return Counter({WAITING: size}), []
    rest = len(_cards(entry)) if report is not None else size  # d'un lot partagé en partie, ce qui y reste
    ceded = Counter({WAITING: size - rest}) if size > rest else Counter()
    followed, apart = _follow(account, entry, plan, heir, verdict)
    return ceded + followed, apart


def settle_reviewed(account, entry: Entry, person, keep: bool, once_theirs) -> tuple:
    """La décision de `person`, qui examine, sur UNE entrée, dans sa transaction : gardée, elle passe à cette personne puis
    `once_theirs(entry)` l'ouvre à qui elle a choisi ; rejetée, elle s'efface. Un refus de l'ouvrir annule tout. Rend ce
    que rend `_settle` ; rien (`Counter(), []`) si l'entrée est déjà décidée ou si le compte n'est plus à examiner."""
    with copies_undone_on_failure(), transaction.atomic():
        plan = _plan_held(account)
        if plan.get('choice') != REVIEW or not _still_theirs(account, entry):
            return Counter(), []
        outcome, apart = _settle(account, entry, plan, person, KEEP if keep else REJECT)
        if outcome[GIVEN]:
            once_theirs(entry)
    return outcome, apart


def advance(account, again: bool = True) -> dict:
    """Traite tout ce qui reste de `account`, et le supprime quand plus rien n'attend. Rejouable : ce qui est parti
    ne se refait pas, ce qui attend une réponse ou une décision attend. Rend `{'gone', 'waiting', 'to_review', 'left',
    'deleted'}`."""
    account = get_user_model().objects.filter(pk=account.pk).first()
    if account is None or account.is_active or not plan_of(account):
        return {}
    done, given, plan, todo = Counter(), Counter(), True, deque(entries(account, plan_of(account)))
    while todo:
        entry, apart = todo.popleft(), []
        try:
            with copies_undone_on_failure(), transaction.atomic():
                # Deux passages en même temps (le geste, la nuit) : le second attend, puis relit — le choix aussi.
                plan = _plan_held(account)
                if not plan:
                    break                                      # réactivé, ou déjà supprimé, pendant le travail
                if not _still_theirs(account, entry):
                    continue
                heir = _heir(plan)
                outcome, apart = _settle(account, entry, plan, heir)
        except Exception:
            logger.exception('[comptes] %s#%s : non traité', entry.target._meta.label, entry.target.pk)
            outcome, apart = Counter({'failed': 1}), []
        todo.extend(apart)
        done += outcome
        if outcome[GIVEN]:
            given[heir.pk] += outcome[GIVEN]
    _tell_recipients(account, given)                           # même si le compte est rouvert : c'est à eux
    if not plan:
        return {}
    if plan_of(account).get('choice') == REVIEW:
        from .closure_holdings import counts
        to_decide, _reserved, offered = counts(account)
        done += Counter({TO_REVIEW: to_decide, WAITING: offered})
    left = {why: n for why, n in done.items() if why in LEFT_REASONS}
    summary = {'gone': done[GONE] + done[GIVEN], 'waiting': done[WAITING], 'to_review': done[TO_REVIEW],
               'left': left, 'deleted': False}
    if not (done[WAITING] or done[TO_REVIEW] or left) and removed_apps():
        summary['left'] = left = {'restart': 1}
    if not (done[WAITING] or done[TO_REVIEW] or left):
        try:
            if _finish(account):
                return {**summary, 'deleted': True}
        except Exception:
            logger.exception('[comptes] %s : la ligne du compte ne part pas', account.get_username())
            summary['left'] = left = {'failed': 1}             # dit à l'administrateur, pas seulement au journal
        if again and not left:                                 # un lot vidé card par card, ou un ajout de dernière heure
            more = advance(account, again=False)
            return {**more, 'gone': summary['gone'] + more['gone']} if more else summary
    with transaction.atomic():
        current = _plan_held(account)
        if current:
            _keep(account, {**current, 'waiting': done[WAITING], 'left': left})
    if current and left and left != (current.get('left') or {}):
        _tell_blocked(account, current, left)
    if current.get('choice') == REVIEW:
        from .closure_review import recount
        summary['to_review'] = recount(account)                # par élément de la page, pas par card d'un lot jugé
    return summary


def _plan_held(account) -> dict:
    """Le choix en vigueur, la ligne du compte VERROUILLÉE jusqu'à la fin de la transaction ; {} si le compte est
    rouvert ou n'est plus. Un choix que ce code ne connaît pas (écrit par un plus récent) arrête tout : effacer est un
    choix, jamais ce qui reste d'un autre."""
    holder = get_user_model().objects.select_for_update(no_key=True).filter(pk=account.pk, is_active=False).first()
    plan = plan_of(holder) if holder is not None else {}
    if plan and plan['choice'] not in CHOICES:
        logger.error('[comptes] %s : choix inconnu %r, rien n\'est fait', account.get_username(), plan['choice'])
        return {}
    return plan


def _heir(plan: dict):
    if plan['choice'] not in TO_SOMEONE:
        return None
    return get_user_model().objects.filter(pk=plan.get('recipient'), is_active=True).first()


def _still_theirs(account, entry: Entry) -> bool:
    from wama.common.models import owner_id_of
    row = type(entry.target)._default_manager.filter(pk=entry.target.pk).first()
    return row is not None and owner_id_of(row) == account.pk


def _finish(account) -> bool:
    """Plus rien à céder ni à supprimer : le compte part, puis ses fichiers. Faux s'il a été rouvert, supprimé par un
    autre passage, ou s'il lui reste quelque chose."""
    from wama.common.utils.notifications import notify_in_app

    from .closure_holdings import counts, settle as settle_projects
    username = account.get_username()
    with transaction.atomic():
        plan = _plan_held(account)
        if not plan or entries(account, plan) or (plan['choice'] == REVIEW and any(counts(account))):
            return False
        if plan['choice'] != REVIEW:
            settle_projects(account, _heir(plan) if plan['choice'] == TRANSFER else None)
        settle = _leave(account)
    settle()
    kept, stuck = forget_home(account.pk)
    # Examinées, ses apps ont déjà trouvé preneur : restent celles d'autres développeurs, où personne n'entre à sa place.
    apps = _hand_over_apps(username, _heir(plan) if plan['choice'] == TRANSFER else None)
    logger.info('[comptes] %s supprimé (%d fichier(s) gardé(s), %d en échec)', username, kept, stuck)
    admin = _asker(plan)
    if admin is not None:
        said = "Ce qu'il avait partagé est chez ceux qui l'ont repris ; le reste a suivi votre choix."
        if plan['choice'] == REVIEW:
            said = "Ce qu'il avait partagé est chez ceux qui l'ont repris ; le reste a été examiné, gardé ou rejeté."
        if plan.get('force'):
            said += " Ce que personne ne pouvait reprendre est effacé."
        if apps:
            said += f" {apps}"
        if kept:
            said += f" {kept} fichier(s) restent sur le disque : des éléments d'autres comptes s'en servent."
        if stuck:
            said += f" {stuck} fichier(s) n'ont pas pu être supprimés : le relevé des fichiers inutilisés les montrera."
        notify_in_app([admin], CLOSED_KIND, f"Le compte {username} est supprimé", body=said, url=_page())
    return True


def _is_personal(entry: Entry) -> bool:
    from wama.common.registries import OWNED, family_of
    registry = family_of(entry.target) if entry.is_row else None
    return registry is not None and registry.provenance == OWNED


def _hand_over_apps(username: str, heir) -> str:
    """Ses apps du bac à sable changent de développeur ; rend la phrase qui le dit, '' s'il n'en avait pas. Un
    héritier qui n'est pas développeur ne reçoit que les versions qu'il s'était faites d'apps partagées
    (`app_access` : une version est à la personne, développeur ou non)."""
    from wama.common.sandbox import replace_contributor

    from .app_access import sandbox_owners
    from .permissions import is_developer
    name = heir.get_username() if heir is not None else ''
    try:
        labels = replace_contributor(username, name, develops=bool(name and is_developer(heir)))
    except OSError:
        logger.exception('[comptes] apps du bac à sable de %s : registre non écrit', username)
        return f"Ses apps du bac à sable portent encore son nom : le registre n'a pas pu être écrit."
    if not labels:
        return ''
    owners = sandbox_owners()
    alone = [label for label in labels if not owners.get(label)]
    received = any(name in owners.get(label, ()) for label in labels)
    said = f"Ses apps du bac à sable ({', '.join(labels)}) sont à leurs autres développeurs" + (f", dont {name}." if received else '.')
    return said if not alone else (f"Ses apps du bac à sable sans autre développeur ({', '.join(alone)}) sont aux "
                                   "administrateurs : à promouvoir ou à retirer.")


def delete_account(account) -> int:
    """La ligne du compte part (ce qui lui reste, par cascade), puis ses fichiers. Rend le nombre de fichiers
    GARDÉS parce qu'un élément d'un autre compte les désigne. Aussi la fin d'une identité de visiteur
    (`visitors.purge_expired`)."""
    account_id = account.pk
    with transaction.atomic():
        settle = _leave(account)
    settle()
    return forget_home(account_id)[0]


def _leave(account):
    """La ligne du compte part SANS rien emporter de ce qui est aux autres (à appeler dans une transaction) : ses
    éléments personnels partagés se retirent par leur geste, ce qu'on lui proposait de reprendre passe à la personne
    suivante, les lignes des cards qu'il a cédées suivent leur propriétaire. Rend ce qui reste à régler une fois la
    ligne partie : les retraits pour tous qui n'attendaient plus que lui."""
    from wama.common.manifests.ownership import remove_row
    from wama.common.models import ObjectGrant, Project
    from wama.common.registries import OWNED
    from wama.common.services.access_requests import answer_any
    from wama.common.services.card_transfer import _shared_among
    from wama.common.services.share_removal import removals_awaiting
    for registry in _families(OWNED):
        for row in _shared_among(list(_family_owned(registry, account))):
            remove_row(account, row)
    for offer in (ObjectGrant.objects.filter(beneficiary=account, offered=True, level=ObjectGrant.LEVEL_OWN,
                                             state=ObjectGrant.STATE_OFFERED).exclude(object_type=Project._meta.label)):
        _quietly(lambda offer=offer: answer_any(account, offer, False), offer)
    settle = removals_awaiting(account)
    _follow_cards(account)
    get_user_model().objects.get(pk=account.pk).delete()
    return lambda: _quietly(settle, account)


def _quietly(gesture, about) -> None:
    """Un geste chez un AUTRE qui échoue se journalise : il n'empêche pas le compte de partir."""
    try:
        with transaction.atomic():
            gesture()
    except Exception:
        logger.exception('[comptes] %s#%s : suite non réglée', about._meta.label, about.pk)


#: Les lignes qui PORTENT une card (son entrée, d'où elle vient) et nomment le compte qui les a écrites : la cascade
#: les retirerait à la card, même passée à un autre.
ROWS_OF_A_CARD = ('common.InputProvenance', 'common.ElementInput')


def _follow_cards(account) -> None:
    """Les lignes des cards que `account` a cédées ou transférées passent au propriétaire de la card."""
    from django.apps import apps

    from wama.common.models import owner_field_of
    for label in ROWS_OF_A_CARD:
        rows = apps.get_model(label).objects.filter(user=account)
        for app, object_type in rows.order_by().values_list('app', 'object_type').distinct():
            try:
                model = apps.get_model(app, object_type)
            except LookupError:
                continue                                       # l'app n'est plus installée
            here, owner = rows.filter(app=app, object_type=object_type), owner_field_of(model)
            for pk, owner_id in model._default_manager.filter(
                    pk__in=list(here.values_list('object_id', flat=True))).exclude(
                    **{owner: account}).exclude(**{owner: None}).values_list('pk', f'{owner}_id'):
                here.filter(object_id=pk).update(user_id=owner_id)


def forget_home(account_id, chunk: int = 500) -> tuple:
    """Supprime les fichiers de `users/<id>/` que plus RIEN ne désigne — à appeler une fois le compte parti. Rend
    `(gardés, en échec)`."""
    from wama.common.utils.file_references import referenced_outside
    root, paths, kept, stuck = Path(settings.MEDIA_ROOT), list(_home_files(account_id)), 0, 0
    cited = _cited_in_rows(account_id) if paths else set()
    for start in range(0, len(paths), chunk):
        part = {path.relative_to(root).as_posix(): path for path in paths[start:start + chunk]}
        used = referenced_outside(part, set()) | cited
        for name, path in part.items():
            if name in used:
                kept += 1
                continue
            try:
                path.unlink()
            except OSError as exc:
                logger.warning('[comptes] fichier %s non supprimé : %s', name, exc)
                stuck += 1
    for folder, _dirs, _names in os.walk(home_of(account_id), topdown=False):
        try:
            os.rmdir(folder)                                   # un dossier qui garde un fichier reste
        except OSError:
            continue
    return kept, stuck


def _cited_in_rows(account_id) -> set:
    """Les fichiers de `users/<id>/` cités DANS un champ JSON d'un élément ou d'une ligne de catalogue d'un autre — le
    graphe d'un pipeline du Studio —, que l'index des fichiers ne lit pas."""
    from django.db.models import JSONField, TextField
    from django.db.models.functions import Cast

    from wama.common.registries import CARRIED
    prefix = f'users/{int(account_id)}/'

    def strings(value):
        if isinstance(value, dict):
            value = list(value.values())
        if isinstance(value, (list, tuple)):
            for inner in value:
                yield from strings(inner)
        elif isinstance(value, str) and prefix in value:
            yield value[value.index(prefix):]
    models = {*element_models(), *(_family_model(r) for provenance in CARRIED for r in _families(provenance))}
    found = set()
    for model in models:
        for field in (f.name for f in model._meta.concrete_fields if isinstance(f, JSONField)):
            for value in (model._default_manager.annotate(said=Cast(field, TextField()))
                          .filter(said__contains=prefix).values_list(field, flat=True)):
                found.update(strings(value))
    return found


def _tell_recipients(account, given: Counter) -> None:
    """Une notification pour tout ce qu'une personne vient de recevoir, pas une par élément."""
    from wama.common.utils.notifications import notify_in_app
    for person in get_user_model().objects.filter(pk__in=given):
        notify_in_app([person], 'card_transferred', f"{given[person.pk]} élément(s) de {account.get_username()} sont à vous",
                      body="Son compte est fermé, et un administrateur vous les a transférés, avec leurs fichiers.")


def _asker(plan: dict):
    return get_user_model().objects.filter(pk=plan.get('by'), is_active=True).first()


def _page() -> str:
    from django.urls import reverse
    return reverse('accounts:user-management')


def _tell_blocked(account, plan: dict, left) -> None:
    from wama.common.utils.notifications import notify_in_app
    from .permissions import administrators
    admin = _asker(plan)
    lines = ' '.join(f"{row['count']} élément(s) {row['reason']}." for row in _left_lines(left))
    notify_in_app([admin] if admin is not None else administrators(like=account), BLOCKED_KIND,
                  f"Suppression du compte {account.get_username()} : un choix à faire",
                  body=f"{lines} Rouvrez « Supprimer » sur sa ligne pour les transférer ou les effacer.", url=_page())


def advance_all() -> dict:
    """Chaque nuit, après les délais des reprises : ce qui a reçu sa réponse avance. Un compte qui résiste n'arrête
    pas les autres."""
    done = {'closing': 0, 'deleted': 0}
    for account in closing_accounts():
        done['closing'] += 1
        try:
            done['deleted'] += bool(advance(account).get('deleted'))
        except Exception:
            logger.exception('[comptes] suppression de %s interrompue', account.get_username())
    from .closure_review import remind
    done['reminded'] = remind()
    return done
