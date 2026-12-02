"""Les LIMITES d'un compte — durées de conservation, nombre de versions, demain les quotas — et les
règles qu'un administrateur IMPOSE (décision de Fabien, 2026-12-02 : « fixer les durées de
rétention, les quotas, les limites globalement ou par entité (y compris projet) ou par utilisateur
[…] si je fixe la règle globalement, pouvoir surcharger avec une règle par entité puis par
utilisateur »). Domaine : `PROFILES_PERMISSIONS.md §3`.

RIEN DE NEUF DANS LE MODÈLE. Le sujet d'une règle et sa précédence — du moins au plus spécifique —
sont ceux décidés au §8.2 et portés par `AccessGrant` : rôle, unité, projet, personne ; s'y ajoute
« tout le monde ». SEULES LES EXCEPTIONS sont stockées (`UsageLimit`) : pas de ligne = la règle du
niveau au-dessus.

TROIS VALEURS À NE PAS CONFONDRE, toutes lues ici :
  • le CHOIX de la personne : son champ de profil, du même nom que la limite (0 = sans limite) ;
  • la RÈGLE imposée (`rule_for`) : la plus spécifique qui la concerne ;
  • la valeur EFFECTIVE (`effective`) : la plus stricte des deux. Une personne peut donc se limiter
    davantage, jamais dépasser ce qui lui est imposé ; une règle à 0 LÈVE celle du niveau au-dessus.

⚠ UNE RÈGLE PLUS STRICTE NE S'APPLIQUE PAS TOUT DE SUITE. Ces limites EFFACENT, chaque nuit
(`common.services.retention`). Le choix de la personne vaut accord ; une règle imposée, non. Elle
prévient d'abord chaque compte touché et ne prend effet qu'après le préavis
(`WAMA_RETENTION_NOTICE_DAYS`) — quelle qu'en soit la cause : règle posée, resserrée, RETIRÉE
(la générale, plus stricte, reprend), changement d'unité. `settle` tient ce passage, chaque nuit ;
tout ce qui efface lit `applied`, jamais `effective`. Une règle plus large vaut aussitôt.

AJOUTER UNE LIMITE (un quota) = une entrée de `LIMITS`, et son champ de profil si la personne peut
la choisir : la page des limites, la carte du profil et l'assistant la lisent d'ici.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

MEDIA_DAYS, TEMP_DAYS, KEPT_VERSIONS = 'media_retention_days', 'temp_retention_days', 'kept_versions'


@dataclass(frozen=True)
class Limit:
    """Une limite : sa clé (le nom de son champ de profil), ce qu'elle borne, son unité.
    `setting` : le réglage d'instance qui vaut règle générale tant qu'aucune n'est posée ici."""
    key: str
    label: str
    unit: str
    help: str
    setting: str = ''


LIMITS = {limit.key: limit for limit in (
    Limit(MEDIA_DAYS, 'Cards des applications et leurs fichiers', 'jours',
          "Au-delà, la card et ses fichiers sont supprimés.", setting='WAMA_MAX_RETENTION_DAYS'),
    Limit(TEMP_DAYS, 'Dossier temporaire', 'jours',
          "Au-delà, les fichiers du dossier temporaire qu'aucune card n'utilise sont supprimés.",
          setting='WAMA_MAX_RETENTION_DAYS'),
    Limit(KEPT_VERSIONS, "Versions gardées d'une card", 'versions',
          "Au-delà, le contenu des versions les plus anciennes est supprimé à la version suivante ; "
          "les versions publiées sont toujours gardées."),
)}

#: Le sujet « tout le monde » — les quatre autres sont ceux d'`AccessGrant`.
EVERYONE = 'everyone'
#: Le préfixe, chez `UserAppSetting`, de ce qui est EN VIGUEUR pour un compte (`settle`).
STATE_APP, STATE_PREFIX = 'accounts', 'limit:'
NOTICE_KIND = 'limit_imposed'


class LimitRefused(Exception):
    """Une règle refusée, avec sa raison lisible."""


# ── Comparer : 0 = sans limite ──────────────────────────────────────────────────────────────────

def strictest(*values) -> int:
    """La plus stricte de ces valeurs (0 = sans limite)."""
    return min((int(v) for v in values if v), default=0)


def widest(values) -> int:
    """La plus large de ces valeurs (0 = sans limite)."""
    values = [int(v or 0) for v in values]
    return 0 if not values or 0 in values else max(values)


def is_stricter(value, than) -> bool:
    return bool(value) and (not than or value < than)


# ── Les règles imposées ─────────────────────────────────────────────────────────────────────────

def load_rules() -> dict:
    """`{(sujet, id): {clé: valeur}}` de toutes les règles — lues une fois par passe."""
    from .models import UsageLimit
    rules = {}
    for kind, pk, key, value in UsageLimit.objects.values_list('subject_type', 'subject_id', 'key',
                                                               'value'):
        rules.setdefault((kind, pk), {})[key] = value
    return rules


def _levels(user, kinds):
    """`(sujet, ids)` qui couvrent `user`, du plus au moins spécifique : lui, ses projets, son unité
    puis ses parents, ses rôles métier. Un niveau qu'aucune règle ne vise ne coûte pas de requête."""
    from wama.common.models import OrgUnit, profile_org_codes, user_projects

    from .models import AccessGrant
    from .permissions import GROUP_PREFIX
    yield AccessGrant.SUBJECT_USER, [user.pk]
    if AccessGrant.SUBJECT_PROJECT in kinds:
        yield AccessGrant.SUBJECT_PROJECT, sorted(user_projects(user))
    if AccessGrant.SUBJECT_ORGUNIT in kinds:
        codes = profile_org_codes(getattr(user, 'profile', None))
        for unit in OrgUnit.local().filter(code__in=codes):
            for ancestor in reversed(unit.ancestors()):
                yield AccessGrant.SUBJECT_ORGUNIT, [ancestor.pk]
    if AccessGrant.SUBJECT_ROLE in kinds:
        yield AccessGrant.SUBJECT_ROLE, [g.pk for g in user.groups.all()
                                         if g.name.startswith(GROUP_PREFIX)]


def general_rule(key: str, rules=None) -> int:
    """La règle qui vaut pour tout le monde : celle posée ici, sinon le réglage d'instance."""
    from django.conf import settings
    rules = load_rules() if rules is None else rules
    posed = rules.get((EVERYONE, 0), {}).get(key)
    if posed is not None:
        return posed
    return int(getattr(settings, LIMITS[key].setting, 0) or 0) if LIMITS[key].setting else 0


def rule_for(user, key: str, rules=None) -> int:
    """La règle IMPOSÉE à `user` : la plus spécifique qui le concerne, sinon la générale. Plusieurs
    au même niveau (deux projets, deux rôles) : la plus large, comme les droits se cumulent."""
    rules = load_rules() if rules is None else rules
    for kind, ids in _levels(user, {kind for kind, _pk in rules}):
        posed = [rules[(kind, pk)][key] for pk in ids if key in rules.get((kind, pk), {})]
        if posed:
            return widest(posed)
    return general_rule(key, rules)


# ── Ce qui vaut pour un compte ──────────────────────────────────────────────────────────────────

def own_choice(user, key: str) -> int:
    """Ce que la personne a choisi dans son profil ; 0 si cette limite ne se choisit pas."""
    return int(getattr(getattr(user, 'profile', None), key, 0) or 0)


def _is_account(user) -> bool:
    return bool(getattr(user, 'pk', None)) and bool(getattr(user, 'is_authenticated', False))


def effective(user, key: str, rules=None) -> int:
    """La limite de `user` : la plus stricte de son choix et de la règle imposée (0 = aucune)."""
    if not _is_account(user):
        return 0
    return strictest(own_choice(user, key), rule_for(user, key, rules))


def _state(user, key: str) -> dict:
    from wama.common.utils.user_settings import get_user_app_setting
    return get_user_app_setting(user, STATE_APP, STATE_PREFIX + key) or {}


def applied(user, key: str, rules=None) -> int:
    """La limite qui EFFACE aujourd'hui : le choix de la personne, et la règle imposée SI son préavis
    est écoulé — sinon celle qui valait avant. Tout ce qui supprime lit cette valeur."""
    if not _is_account(user):
        return 0
    rule = rule_for(user, key, rules)
    in_force = int(_state(user, key).get('applied') or 0)
    return strictest(own_choice(user, key), in_force if is_stricter(rule, in_force) else rule)


def _accounts():
    """Les comptes qui ont un profil, avec ce que `rule_for` et `own_choice` en lisent."""
    from django.contrib.auth import get_user_model
    return (get_user_model().objects.filter(profile__isnull=False).select_related('profile')
            .prefetch_related('groups').order_by('username'))


def by_user(key: str, reader=None, only=None) -> dict:
    """`{id du compte: valeur}` des comptes à limite FINIE, règles lues une fois. `reader` :
    `applied` (défaut, ce qui efface) ou `effective` (ce qui vaudra). `only` : ce seul compte, relu
    en base — l'instance de l'appelant peut porter un profil plus vieux que le dernier réglage."""
    rules = load_rules()
    accounts = _accounts() if only is None else _accounts().filter(pk=getattr(only, 'pk', None))
    found = {user.pk: (reader or applied)(user, key, rules) for user in accounts}
    return {pk: value for pk, value in found.items() if value}


def notice_days() -> int:
    from django.conf import settings
    return max(0, int(getattr(settings, 'WAMA_RETENTION_NOTICE_DAYS', 3) or 0))


def settle(now=None) -> int:
    """Fait avancer les préavis, une fois par nuit AVANT toute purge : une règle plus stricte que
    celle en vigueur prévient le compte et attend ; son préavis écoulé, elle s'applique. Rend le
    nombre de comptes prévenus."""
    from django.utils import timezone

    from wama.common.utils.user_settings import save_user_app_settings
    now = now or timezone.now()
    rules, told = load_rules(), 0
    for user in _accounts():
        fresh = {}
        for key in LIMITS:
            state, rule = _state(user, key), rule_for(user, key, rules)
            in_force, pending = int(state.get('applied') or 0), int(state.get('pending') or 0)
            if not is_stricter(rule, in_force):
                new = {'applied': rule}
            else:
                since = datetime.fromisoformat(state['since']) if pending and state.get('since') else None
                # Resserrée pendant le préavis : il repart, la personne n'avait pas lu ce chiffre.
                if since is None or is_stricter(rule, pending):
                    since = now
                    if is_stricter(rule, own_choice(user, key)):
                        fresh[key] = rule
                new = ({'applied': rule} if now - since >= timedelta(days=notice_days())
                       else {'applied': in_force, 'pending': rule, 'since': since.isoformat()})
            if new != (state or {'applied': 0}):
                save_user_app_settings(user, STATE_APP, {STATE_PREFIX + key: new})
        if fresh and user.is_active:
            _announce(user, fresh, now)
            told += 1
    return told


def _announce(user, fresh: dict, now) -> None:
    """Prévient `user` des règles qui vont s'appliquer à lui : dans WAMA toujours (elle précède une
    suppression), par e-mail s'il en reçoit."""
    from django.urls import reverse
    from django.utils import timezone

    from wama.common.utils.notifications import notify_in_app, notify_user
    starts = timezone.localtime(now + timedelta(days=notice_days())).strftime('%d/%m/%Y')
    lines = '\n'.join(f"- {LIMITS[key].label} : {describe(key, value)}. {LIMITS[key].help}"
                      for key, value in fresh.items())
    body = (f"À partir du {starts}, l'administration de WAMA applique à votre compte :\n{lines}\n"
            "Téléchargez ou rangez dans la médiathèque (elle n'est jamais purgée) ce que vous "
            "souhaitez garder.")
    title = f"Conservation de vos données limitée à partir du {starts}"
    notify_in_app([user], NOTICE_KIND, title, body, url=reverse('accounts:profile'), app='accounts')
    if getattr(user.profile, 'notify_email', False):
        notify_user(user, f"[WAMA] {title}", f"Bonjour {user.username},\n\n{body}\n\n— WAMA")


# ── Lire et poser (page des limites, profil, assistant) ─────────────────────────────────────────

def describe(key: str, value) -> str:
    """« 30 jours », « sans limite »."""
    return f"{int(value)} {LIMITS[key].unit}" if value else 'sans limite'


def profile_rows(user) -> list:
    """Les limites telles que la carte du profil les montre : le choix de la personne, et ce qu'un
    administrateur lui impose."""
    from .models import UserProfile
    rules = load_rules()
    names = {f.name for f in UserProfile._meta.concrete_fields}
    rows = []
    for limit in LIMITS.values():
        rule = rule_for(user, limit.key, rules)
        rows.append({'key': limit.key, 'label': limit.label, 'unit': limit.unit, 'help': limit.help,
                     'choice': own_choice(user, limit.key), 'choosable': limit.key in names,
                     'rule': rule, 'rule_text': describe(limit.key, rule) if rule else ''})
    return rows


def _subjects() -> list:
    """`[(sujet, libellé, [(id, libellé, détail, chaîne des sujets au-dessus)])]` de tout ce qu'une
    règle peut viser, du moins au plus spécifique."""
    from django.contrib.auth.models import Group

    from wama.common.models import OrgUnit, Project

    from .models import AccessGrant
    from .permissions import GROUP_PREFIX, ROLES
    roles = [(g.pk, ROLES.get(g.name[len(GROUP_PREFIX):], g.name), '', ())
             for g in Group.objects.filter(name__startswith=GROUP_PREFIX).order_by('name')]
    units = []
    for unit in OrgUnit.local().select_related('parent'):
        above = unit.ancestors(include_self=False)
        units.append((unit.pk, unit.name, ' → '.join(u.name for u in above),
                      tuple((AccessGrant.SUBJECT_ORGUNIT, u.pk) for u in reversed(above))))
    units.sort(key=lambda row: (row[2] + ' → ' + row[1]).lower())
    projects = [(p.pk, p.name, p.code, ()) for p in Project.objects.all()]
    people = [(u.pk, u.username, u.profile.org_entity_label(), None)
              for u in _accounts()]
    return [(EVERYONE, 'Tout le monde', [(0, 'Tout le monde', '', ())]),
            (AccessGrant.SUBJECT_ROLE, 'Rôles métier', roles),
            (AccessGrant.SUBJECT_ORGUNIT, 'Entités', units),
            (AccessGrant.SUBJECT_PROJECT, 'Projets', projects),
            (AccessGrant.SUBJECT_USER, 'Comptes', people)]


def table() -> list:
    """Toutes les règles, section par section : pour chaque sujet et chaque limite, la valeur POSÉE
    (None = aucune) et celle dont il HÉRITE. Un rôle ou un projet hérite de la générale ; une entité,
    de ses parents ; un compte, de tout ce qui le couvre."""
    from .models import AccessGrant
    rules = load_rules()
    accounts = {u.pk: u for u in _accounts()}

    def inherited(kind, pk, above, key):
        if kind == AccessGrant.SUBJECT_USER:
            return rule_for(accounts[pk], key, {k: v for k, v in rules.items() if k != (kind, pk)})
        if kind == EVERYONE:
            return general_rule(key, {})
        posed = next((rules[s][key] for s in above if key in rules.get(s, {})), None)
        return general_rule(key, rules) if posed is None else posed

    return [{'kind': kind, 'label': label, 'rows': [
        {'id': pk, 'label': name, 'detail': detail, 'cells': [
            {'key': key, 'value': rules.get((kind, pk), {}).get(key),
             'inherited': describe(key, inherited(kind, pk, above, key))} for key in LIMITS]}
        for pk, name, detail, above in rows]} for kind, label, rows in _subjects()]


def _number(value) -> int:
    """Une valeur de limite saisie, 0 = sans limite. Lève `LimitRefused`."""
    try:
        value = int(value or 0)
    except (TypeError, ValueError):
        raise LimitRefused("Un nombre entier est attendu (0 = sans limite).") from None
    if not 0 <= value <= 2_000_000_000:
        raise LimitRefused("Un nombre positif est attendu (0 = sans limite).")
    return value


def choose(user, values: dict) -> dict:
    """La personne CHOISIT ses limites (`{clé: nombre}`, 0 = sans limite) ; une clé absente garde sa
    valeur. Rend `{clé: valeur effective}` — la règle imposée reste appliquée. Lève `LimitRefused`."""
    from .models import UserProfile
    profile, _created = UserProfile.objects.get_or_create(user=user)
    names = {f.name for f in UserProfile._meta.concrete_fields} & set(LIMITS)
    if unknown := set(values) - names:
        raise LimitRefused(f"Limite inconnue ou fixée par l'administration : {', '.join(sorted(unknown))}")
    chosen = {key: _number(value) for key, value in values.items()}
    for key, value in chosen.items():
        setattr(profile, key, value)
    if chosen:
        profile.save(update_fields=list(chosen))
    user.profile = profile
    return {key: effective(user, key) for key in LIMITS if key in names}


def set_rule(admin, subject_type: str, subject_id, key: str, value) -> dict:
    """Pose (nombre, 0 = sans limite) ou RETIRE (None ou '') la règle `key` d'un sujet. Rend
    `{'value', 'notice_days'}`. Lève `LimitRefused` — le droit d'écrire est à l'appelant (admin)."""
    from .models import UsageLimit
    if key not in LIMITS:
        raise LimitRefused(f"Limite inconnue : {key}")
    known = {kind: {row[0] for row in rows} for kind, _label, rows in _subjects()}
    subject_id = _number(subject_id)
    if subject_id not in known.get(subject_type, ()):
        raise LimitRefused("Sujet inconnu.")
    value = None if value is None or value == '' else _number(value)
    target = {'subject_type': subject_type, 'subject_id': subject_id, 'key': key}
    if value is None:
        UsageLimit.objects.filter(**target).delete()
    else:
        UsageLimit.objects.update_or_create(**target, defaults={'value': value, 'set_by': admin})
    logger.info("[limits] %s : %s sur %s #%s = %s", admin, key, subject_type, subject_id, value)
    return {'value': value, 'notice_days': notice_days()}
