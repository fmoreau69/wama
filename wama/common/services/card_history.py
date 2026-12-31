"""
L'HISTORIQUE d'une card — `card.version.historique` (`WAMA_COLLABORATION §7.0bis`, décisions de
Fabien du 2026-12-08/09). UNE liste par card et par version, dans l'ordre du temps, quel que soit le
lieu du geste : la table `CardGesture`.

DEUX NOTIONS, JAMAIS MÉLANGÉES : une VERSION est un état gardé de la card (`revisions`), elle n'entre
jamais ici ; l'historique, ce sont les GESTES, défaits un à un (↶ ↷, Ctrl+Z / Ctrl+Y).

DÉFAIRE NE RETIRE RIEN : le geste passe à `undone`, rétablir le refait. Seul un geste NEUF sur la même
CIBLE efface ce qu'on y avait défait — les autres cibles gardent le leur. Défaire et rétablir se font
  • sur toute la card : le dernier geste dans le temps (Ctrl+Z / Ctrl+Y) ;
  • sur UNE cible (les boutons d'une piste) : le dernier geste de cette cible. Les cibles sont
    indépendantes, et aucun geste fait après celui-là ne porte sur la même : rien ne se casse ailleurs.
Un geste d'un AUTRE compte (une card en collaboration) ne se défait qu'après confirmation.

L'ÉTAT EFFECTIF d'une cible reste là où ses lecteurs le lisent ; défaire ou rétablir le RECONSTRUIT
depuis sa base et ses gestes faits, rejoués dans l'ordre (`_rebuild`) :
  • une piste de RÉGLAGE (`setting:<réglage>`) : `setting_tracks.rebuild` — la courbe est la base
    (`SettingTrack.history['base']`) rejouée par ses gestes ;
  • une piste d'un FICHIER D'ENTRÉE (`<place>.<piste>`) : `media_marks.rebuild_card_track` — la liste
    de gestes de la ligne d'emploi de son port, que lit tout ce qui lit la piste.
  • le champ qu'une PAGE D'ÉDITION écrit (`edit:<champ>`, étape 3, 2026-12-10) : chaque enregistrement
    de la page est un geste, rangé en DIFFÉRENCE (`text_patch` : la seule plage changée, pas une
    copie) ; défaire réécrit l'état d'avant par l'écriture même de la page (`surface_views.
    write_edited`), sans rien reconstruire depuis une base — la différence se vérifie d'abord sur
    l'état présent (`patch_text`), et un champ réécrit hors de l'historique (un process relancé) refuse
    de se défaire plutôt que d'abîmer le texte.
  • les RÉGLAGES d'une card (`settings`, 2026-12-27) : chaque enregistrement est un geste, ses valeurs avant
    et après (`setting_changes`) ; défaire réécrit celles d'avant, et l'étape que le changement avait
    périmée ne l'est plus.

Une table absente (migration `common/0066` pas encore passée) : les gestes s'appliquent comme avant,
sans historique, et défaire le dit (`ready`).
"""
from __future__ import annotations

import logging

from wama.common.services.process_runs import address

logger = logging.getLogger(__name__)

#: Les LIEUX d'un geste, et ce qu'une ligne de l'historique en dit.
PLACES = {
    'preview': "Aperçu",
    'edit': "Page d'édition",
    'direct': "Direct",
    'assistant': "Assistant",
    'studio': "Studio",
    'admin': "Administration",
    'settings': "Réglages",
    'batch': "Réglages du lot",
    'migrated': "Avant l'historique",
    'original': "L'originale",
    'taken': "Version reprise",
    'source': "Réglages de la card source",
}
#: Le lieu d'un geste DESCENDU de l'originale dans la version d'une personne (`fork_follow`, 2026-12-28) : fait par
#: quelqu'un d'autre, ailleurs — il est figé, ↶ ne défait que ce que la personne a fait chez elle.
ORIGINAL = 'original'
#: Le lieu de ce que le propriétaire a REPRIS de la version d'un autre (`fork_review.take_back`) : ses réglages sont un geste
#: à lui, qu'il défait ; les gestes que la version portait (pistes, texte corrigé) arrivent figés, sous leur auteur.
TAKEN = 'taken'
#: Le lieu d'un réglage qu'une variation reçoit de sa source (`derived_cards.settings_follow`).
SOURCE = 'source'
#: Les lieux qu'une PAGE peut dire d'elle-même ; les autres se posent côté serveur (l'assistant, le
#: Studio, l'adoption) — une page ne se fait pas passer pour eux.
PAGE_PLACES = ('preview', 'edit', 'direct')
#: Combien une ligne de l'historique en montre, au plus, par lecture.
PAGE = 200


#: La cible d'un champ écrit par une page d'édition : `edit:<champ>`.
EDIT_PREFIX = 'edit:'


def edit_target(field: str) -> str:
    return f'{EDIT_PREFIX}{field}'


def _digest(text: str) -> str:
    import hashlib
    return hashlib.sha1(text.encode('utf-8')).hexdigest()[:16]


def changed_span(before: str, after: str) -> tuple:
    """La seule plage qui change entre deux textes, préfixe et suffixe communs retirés : `(début, fin dans before,
    fin dans after)`. Par moitiés, pas lettre à lettre : une longue transcription se compare à chaque
    enregistrement, et mille fois quand on rejoue son historique (2026-12-31). Pure."""
    def shared(limit, same):
        low, high = 0, limit
        while low < high:
            middle = (low + high + 1) // 2
            if same(low, middle):
                low = middle
            else:
                high = middle - 1
        return low
    n, m = len(before), len(after)
    start = shared(min(n, m), lambda low, high: before[low:high] == after[low:high])
    end = shared(min(n, m) - start, lambda low, high: before[n - high:n - low] == after[m - high:m - low])
    return start, n - end, m - end


def text_patch(before: str, after: str) -> dict:
    """La DIFFÉRENCE entre deux textes, réversible : la seule plage qui change (`changed_span`) et l'empreinte
    des deux états, qui vérifie qu'on l'applique au bon texte. Pure."""
    start, end_b, end_a = changed_span(before, after)
    return {'at': start, 'old': before[start:end_b], 'new': after[start:end_a],
            'sha': [_digest(before), _digest(after)]}


def patch_text(text: str, patch: dict, *, undo: bool) -> str:
    """`text` défait (`undo`) ou refait par la différence `patch` — `None` quand `text` n'est pas
    l'état que la différence attend (le champ a changé hors de l'historique). Pure."""
    expected, other = (1, 0) if undo else (0, 1)
    sha = patch.get('sha') or ['', '']
    if _digest(text) != sha[expected]:
        return None
    at = int(patch.get('at') or 0)
    here, there = (patch.get('new', ''), patch.get('old', '')) if undo else (patch.get('old', ''),
                                                                              patch.get('new', ''))
    if text[at:at + len(here)] != here:
        return None
    out = text[:at] + there + text[at + len(here):]
    return out if _digest(out) == sha[other] else None


def page_place(asked, default: str = 'preview') -> str:
    """Le lieu d'un geste reçu d'une page : celui qu'elle dit, s'il est l'un des siens ; `default`
    sinon — l'aperçu pour la zone temporelle, qui ne le dit pas (vu au navigateur le 2026-12-09)."""
    return asked if asked in PAGE_PLACES else default


_READY = False


def ready() -> bool:
    """La table de l'historique (`common/0066`) est-elle en base ? Seul un OUI se retient : un
    processus qui a démarré avant la relance la verra dès qu'elle a joué la migration."""
    global _READY
    if not _READY:
        try:
            from django.db import connection

            from wama.common.models import CardGesture
            with connection.cursor() as cursor:
                _READY = CardGesture._meta.db_table in connection.introspection.table_names(cursor)
        except Exception:
            return False
    return _READY


class NeedsConfirm(Exception):
    """Le geste à défaire (ou à rétablir) est celui d'un AUTRE compte : à confirmer
    (`WAMA_COLLABORATION §3bis.1`, le mode collaboration)."""

    def __init__(self, message: str, authors):
        super().__init__(message)
        self.authors = list(authors)


def _refused(message: str):
    from wama.common.utils.media_marks import EditRefused
    return EditRefused(message)


def _rows(card, version: int = 0):
    from wama.common.models import CardGesture
    return CardGesture.objects.filter(**address(card), version=version)


def _next(card, version: int = 0) -> int:
    from django.db.models import Max
    return (_rows(card, version).aggregate(top=Max('acted'))['top'] or 0) + 1


def _user(user):
    return user if getattr(user, 'is_authenticated', False) and getattr(user, 'pk', None) else None


def record(card, target: str, gesture: dict, *, user=None, place: str = '', version: int = 0):
    """Range un geste FAIT sur la cible `target` — ce qu'on y avait défait ne se rétablit plus (les
    autres cibles gardent le leur). À appeler dans la transaction de l'écriture, la card verrouillée.
    Un geste descendu de l'originale (`ORIGINAL`) entre FIGÉ, et laisse rétablir ce que la personne a défait.
    Rend la ligne, None quand la table n'est pas encore là."""
    from wama.common.models import CardGesture
    if not ready():
        return None
    descended = place == ORIGINAL
    if not descended:
        _rows(card, version).filter(target=target, state=CardGesture.UNDONE).delete()
    rank = _next(card, version)
    made = CardGesture.objects.create(
        **address(card), version=version, seq=rank, acted=rank, target=target,
        place=place if place in PLACES else '', user=_user(user), gesture=gesture,
        **({'state': CardGesture.FROZEN} if descended else {}))
    if not version:
        from wama.common.services import fork_follow
        fork_follow.told_to_others(card, user)          # les pages ouvertes de ceux qui la partagent la relisent
    return made


#: Ce que l'historique garde de gestes FAITS par cible (Fabien, 2026-12-09 : « 1000 gestes me
#: semble bien suffisant ») : au-delà, le plus ancien se FIGE — il reste dans l'état de la card, il
#: ne se défait plus. Une piste de réglage le fond dans sa base (`setting_tracks._recorded`), une
#: piste de fichier le garde en tête de sa liste (`freeze_oldest`). La même limite pour toutes.
LIMIT = 1000


def done(card, target: str, version: int = 0) -> list:
    """Les gestes FAITS de la cible, figés compris, dans l'ordre : ce que sa reconstruction rejoue.
    `[]` sans table."""
    from wama.common.models import CardGesture
    if not ready():
        return []
    return list(_rows(card, version).filter(target=target,
                                            state__in=(CardGesture.FROZEN, CardGesture.DONE))
                .order_by('seq').values_list('gesture', flat=True))


def prune(card, target: str, keep, version: int = 0) -> int:
    """Retire de l'historique les gestes de la cible que `keep(geste)` ne garde pas — ceux d'une
    piste de fichier posés sur un fichier remplacé, qui n'ont plus d'objet. Rend leur nombre."""
    from wama.common.models import CardGesture
    if not ready():
        return 0
    gone = [pk for pk, gesture in _rows(card, version).filter(target=target).values_list('pk', 'gesture')
            if not keep(gesture)]
    if gone:
        CardGesture.objects.filter(pk__in=gone).delete()
    return len(gone)


def freeze_oldest(card, target: str, limit: int = None, version: int = 0) -> int:
    """Au-delà de `limit` (`LIMIT`) gestes faits sur la cible, les plus anciens se FIGENT : ils restent
    rejoués (`done`), ils ne se défont plus — l'historique GLISSE au lieu de refuser le geste neuf.
    Rend le nombre de gestes figés."""
    from wama.common.models import CardGesture
    if not ready():
        return 0
    limit = LIMIT if limit is None else limit
    made = _rows(card, version).filter(target=target, state=CardGesture.DONE)
    over = made.count() - limit
    if over <= 0:
        return 0
    oldest = list(made.order_by('seq').values_list('pk', flat=True)[:over])
    return CardGesture.objects.filter(pk__in=oldest).update(state=CardGesture.FROZEN)


def drop_oldest(card, target: str, limit: int = None, version: int = 0) -> list:
    """Au-delà de `limit` (`LIMIT`) gestes faits sur la cible, retire de l'historique les plus
    anciens — ceux qu'une piste de réglage FOND dans sa base. Rend leurs gestes, dans l'ordre (rien
    sous la limite : un compte, pas une lecture des gestes)."""
    from wama.common.models import CardGesture
    if not ready():
        return []
    limit = LIMIT if limit is None else limit
    made = _rows(card, version).filter(target=target, state=CardGesture.DONE)
    over = made.count() - limit
    if over <= 0:
        return []
    oldest = list(made.order_by('seq')[:over])
    CardGesture.objects.filter(pk__in=[row.pk for row in oldest]).delete()
    return [row.gesture for row in oldest]


def counts(card, version: int = 0) -> dict:
    """`{cible: {'undo': n, 'redo': m}}` — combien de gestes chaque cible peut défaire et rétablir.
    UNE requête ; `{}` sans table ni geste."""
    from django.db.models import Count

    from wama.common.models import CardGesture
    if not ready() or getattr(card, 'pk', None) is None:
        return {}
    out = {}
    try:
        for target, state, n in (_rows(card, version).values_list('target', 'state')
                                 .annotate(n=Count('id')).order_by()):
            if state == CardGesture.FROZEN:
                continue                    # figé : ni à défaire, ni à rétablir
            line = out.setdefault(target, {'undo': 0, 'redo': 0})
            line['undo' if state == CardGesture.DONE else 'redo'] += n
    except Exception:
        logger.warning("[card_history] historique de %s illisible", address(card), exc_info=True)
    return out


def edited_fields(card) -> set:
    """Les champs qu'une page d'édition a écrits — gestes figés et défaits compris (`counts` ne dit pas les figés)."""
    if not ready():
        return set()
    return {target[len(EDIT_PREFIX):] for target in
            _rows(card).filter(target__startswith=EDIT_PREFIX).values_list('target', flat=True).distinct()}


def step(card, *, redo: bool = False, target: str = None, count: int = 1, every: bool = False,
         user=None, confirm: bool = False, version: int = 0, beyond: int = None) -> dict:
    """DÉFAIRE (ou, `redo`, RÉTABLIR) — sur toute la card, ou sur la seule cible `target` : `count`
    gestes, ou tous (`every`). Défaire prend le geste fait le plus récemment (fait ou rétabli),
    rétablir le geste défait le plus récemment. Chaque cible touchée est reconstruite une fois.
    `beyond` (le rang `seq` d'un geste, `go_to`) : défaire ne prend que les gestes faits APRÈS lui,
    rétablir que les gestes défaits jusqu'à lui compris.
    Lève `EditRefused` (rien à faire, table absente) ou `NeedsConfirm` (un geste d'un autre
    compte, sans `confirm`), sans rien avoir changé. Rend `{'action', 'count', 'targets', 'counts'}`."""
    from django.db import transaction

    from wama.common.models import CardGesture
    if not ready():
        raise _refused("L'historique des cards attend la relance de WAMA (migration `common/0066`).")
    wanted, flipped = ((CardGesture.UNDONE, CardGesture.DONE) if redo
                       else (CardGesture.DONE, CardGesture.UNDONE))
    from wama.common.utils import media_marks
    # Un champ que la page d'édition a écrit, RÉÉCRIT depuis hors de l'historique (une relance passée
    # sans la question de l'étape 6 : « Lancer la file », un lot, l'assistant) : ses gestes ne s'y
    # appliquent plus. Ils se FIGENT d'abord, dans leur propre transaction — l'historique glisse, il ne
    # bloque jamais (Fabien, 2026-12-09) : Ctrl+Z passe au geste suivant au lieu de buter sur eux.
    with transaction.atomic():
        type(card).objects.select_for_update().filter(pk=card.pk).first()
        rewritten_fields = _settle_rewritten(card, version)
    with transaction.atomic():
        type(card).objects.select_for_update().filter(pk=card.pk).first()
        # Les gestes rangés HORS de l'historique (avant lui) y entrent d'abord, sous ce verrou : sans
        # eux, reconstruire leur piste les perdrait (relecture du 2026-12-09).
        diverged = media_marks.adopt_stored(card) if not version else set()
        rows = _rows(card, version).filter(state=wanted)
        if target:
            rows = rows.filter(target=target)
        if beyond is not None:
            rows = rows.filter(seq__lte=beyond) if redo else rows.filter(seq__gt=beyond)
        rows = rows.select_related('user').order_by('-acted')
        picked = list(rows if every else rows[:max(1, int(count or 1))])
        if not picked:
            what = "à rétablir" if redo else "à défaire"
            said = (f"Aucun geste {what} sur la piste « {target} »." if target
                    else f"Aucun geste {what} sur cette card.")
            if rewritten_fields:
                raise _refused(f"« {rewritten_fields[0]} » a été réécrit depuis ce geste (un process relancé, une "
                               f"autre écriture) : ses gestes restent dans l'historique, figés — ils ne se "
                               f"défont plus sans abîmer ce qui a changé.")
            # Ce qui reste appliqué sans se défaire : les gestes FIGÉS (au-delà de `LIMIT`).
            frozen = _rows(card, version).filter(state=CardGesture.FROZEN)
            frozen = (frozen.filter(target=target) if target else frozen).count() if not redo else 0
            if frozen:
                said += (f" {frozen} geste(s) plus ancien(s) restent appliqués, figés : ils ne se "
                         f"défont plus (au-delà de {LIMIT} gestes, ou reçus par une card extraite "
                         f"à sa naissance).")
            raise _refused(said)
        stuck = sorted({row.target for row in picked} & diverged)
        if stuck:
            raise _refused(f"La piste « {stuck[0]} » porte des gestes rangés hors de l'historique "
                           f"qui ne le prolongent pas : rien ne s'y défait, pour ne rien perdre.")
        me = getattr(_user(user), 'pk', None)
        others = sorted({row.user.username for row in picked
                         if row.user_id and row.user_id != me})
        if others and not confirm:
            verb = "Rétablir" if redo else "Défaire"
            raise NeedsConfirm(f"{verb} un geste de {', '.join(others)} ?", others)
        # Le champ d'une PAGE D'ÉDITION : ses différences appliquées dans l'ordre des gestes pris, sur
        # l'état PRÉSENT, et vérifiées avant que rien ne change (`surface_views.stepped_value`).
        edits = {}
        for row in picked:
            if row.target.startswith(EDIT_PREFIX):
                edits.setdefault(row.target, []).append(row.gesture)
        from wama.common.services import setting_changes
        changes = [row.gesture for row in picked if row.target == setting_changes.TARGET]
        changes = setting_changes.stepped(card, changes, undo=not redo) if changes else {}
        rewritten = []
        if edits:
            from wama.common import surface_views
            rewritten = [surface_views.stepped_value(card, target[len(EDIT_PREFIX):], gestures,
                                                     undo=not redo)
                         for target, gestures in edits.items()]
        rank = _next(card, version)
        touched = []
        for row in picked:
            row.state, row.acted = flipped, rank
            rank += 1
            row.save(update_fields=['state', 'acted'])
            if row.target not in touched:
                touched.append(row.target)
        for one in touched:
            _rebuild(card, one, version)
        for found, field, value in rewritten:
            surface_views.write_edited(found, card, field, value, user, record=False)
        if changes:
            setting_changes.write(card, changes)
    if not version and touched != [setting_changes.TARGET]:      # une coupe, une image clé : les réglages, `write` l'a fait
        from wama.common.services.process_pipeline import settle_card
        settle_card(type(card)._base_manager.get(pk=card.pk))
    if not redo and not version:
        from wama.common.services import fork_follow
        fork_follow.given_back(card, picked)       # son propre geste défait : ce qu'il touchait suit de nouveau l'originale
    if not version:
        from wama.common.services.fork_follow import told_to_others
        told_to_others(card, user)
    return {'action': 'redo' if redo else 'undo', 'count': len(picked), 'targets': touched,
            'counts': counts(card, version), 'settled': rewritten_fields,
            **({'settings_changed': setting_changes.by_setting(changes)} if changes else {})}


def go_to(card, seq: int, *, user=None, confirm: bool = False, version: int = 0) -> dict:
    """Le CLIC SUR UNE LIGNE de la liste — le fonctionnement habituel des historiques des logiciels
    audiovisuels (Fabien, 2026-12-21) : la card revient à l'état juste APRÈS le geste `seq`. Les gestes
    faits après lui se défont, les gestes défaits jusqu'à lui se rétablissent ; un geste figé reste ce
    qu'il est. Les gestes d'un autre compte se confirment d'abord, avant que rien ne change
    (`NeedsConfirm`). Rien à faire (la card y est déjà) : `EditRefused`. Rend `{'action': 'to', 'seq',
    'undone', 'redone', 'targets', 'counts'}`, plus `warning` quand le second pas est refusé."""
    from wama.common.models import CardGesture
    from wama.common.utils.media_marks import EditRefused
    if not ready():
        raise _refused("L'historique des cards attend la relance de WAMA (migration `common/0066`).")
    seq = int(seq)
    rows = _rows(card, version)
    if not rows.filter(seq=seq).exists():
        raise _refused(f"Aucun geste n° {seq} sur cette card.")
    later = rows.filter(state=CardGesture.DONE, seq__gt=seq)
    earlier = rows.filter(state=CardGesture.UNDONE, seq__lte=seq)
    if not later.exists() and not earlier.exists():
        raise _refused("La card est déjà à cet état.")
    me = getattr(_user(user), 'pk', None)
    others = sorted({row.user.username for row in (later | earlier).select_related('user')
                     if row.user_id and row.user_id != me})
    if others and not confirm:
        raise NeedsConfirm(f"Revenir sur des gestes de {', '.join(others)} ?", others)
    undone = redone = None
    warning = ''
    if later.exists():
        undone = step(card, every=True, user=user, confirm=True, version=version, beyond=seq)
    if earlier.exists():
        try:
            redone = step(card, redo=True, every=True, user=user, confirm=True, version=version, beyond=seq)
        except EditRefused as refused:
            # Les deux pas ne tiennent pas dans UNE transaction : défaire a pu réécrire le fichier d'un
            # champ texte, qu'aucun retour arrière de la base ne rend (relecture du 2026-12-21). Le
            # premier pas fait, le second refusé : la card est où le premier l'a menée, et on le DIT
            # au lieu d'un refus qui cacherait l'état réel.
            if undone is None:
                raise
            warning = (f"{undone.get('count', 0)} geste(s) défait(s), mais les gestes à rétablir ne l'ont "
                       f"pas été : {refused}")
    touched = list(dict.fromkeys([*(undone or {}).get('targets', ()), *(redone or {}).get('targets', ())]))
    settings = {**(undone or {}).get('settings_changed', {}), **(redone or {}).get('settings_changed', {})}
    return {'action': 'to', 'seq': seq, 'undone': (undone or {}).get('count', 0),
            'redone': (redone or {}).get('count', 0), 'targets': touched, 'counts': counts(card, version),
            'settled': [*(undone or {}).get('settled', ()), *(redone or {}).get('settled', ())],
            **({'settings_changed': settings} if settings else {}),
            **({'warning': warning} if warning else {})}


def _settle_rewritten(card, version: int = 0) -> list:
    """Fige les gestes des champs écrits par une page d'édition (`edit:<champ>`) que le prochain pas
    ne saurait plus appliquer — le champ réécrit depuis hors de l'historique (`surface_views.
    stepped_value` le dit), ou la page qui l'écrivait disparue : le geste fait le plus récent (pour
    défaire) et le geste défait le plus récent (pour rétablir) sont essayés sur l'état présent, rien
    n'est écrit. Rend les champs réglés ainsi (`settle`). À appeler sous le verrou de la card."""
    from wama.common.models import CardGesture
    from wama.common.utils.media_marks import EditRefused
    if not ready():
        return []
    from wama.common.services import setting_changes
    settings = ["Réglages"] if not version and setting_changes.settle(card) else []
    last = {}
    for row in (_rows(card, version).filter(target__startswith=EDIT_PREFIX,
                                            state__in=(CardGesture.DONE, CardGesture.UNDONE))
                .order_by('acted')):
        last.setdefault(row.target, {})[row.state] = row
    if not last:
        return settings
    from wama.common import surface_views
    gone = []
    for target, held in last.items():
        for state, undo in ((CardGesture.DONE, True), (CardGesture.UNDONE, False)):
            row = held.get(state)
            if row is None:
                continue
            try:
                surface_views.stepped_value(card, target[len(EDIT_PREFIX):], [row.gesture], undo=undo)
            except EditRefused:
                gone.append(target)
                break
            except ValueError:
                continue                    # la page refuse la valeur : `step` le dira, rien à figer
    if gone:
        settle(card, gone, version=version)
    return [target[len(EDIT_PREFIX):] for target in gone] + settings


def _rebuild(card, target: str, version: int = 0) -> None:
    """L'état effectif de la cible reconstruit depuis sa base et ses gestes faits. Une piste de
    fichier qui n'a plus de quoi se reconstruire (son entrée retirée) n'a rien à montrer : le pas se
    fait quand même — sans quoi le geste le plus récent de la card bloquerait Ctrl+Z pour de bon
    (relecture du 2026-12-09)."""
    from wama.common.services import setting_changes, setting_tracks
    if target.startswith(EDIT_PREFIX) or target == setting_changes.TARGET:
        return                              # réécrit par `step` (`write_edited`, `setting_changes.write`)
    from wama.common.services import added_parts
    from wama.common.utils import media_marks
    gestures = done(card, target, version)
    if target.startswith(added_parts.START_TARGET):
        first = _rows(card, version).filter(target=target).order_by('seq').values_list('gesture', flat=True).first()
        added_parts.rebuild_start(card, target, gestures, first)
        return
    if setting_tracks.owns(target):
        setting_tracks.rebuild(card, target, gestures)
        return
    try:
        media_marks.rebuild_card_track(card, target, gestures)
    except media_marks.EditRefused as gone:
        logger.info("[card_history] piste %s de %s non reconstruite : %s", target, address(card), gone)


def gesture_name(gesture: dict) -> str:
    """Le nom du geste rangé (`add`, `mask`, `write`…) : celui d'une marque est dans son `edit`."""
    if not isinstance(gesture, dict):
        return ''
    inner = gesture.get('edit')
    return str(gesture.get('gesture') or (inner.get('gesture') if isinstance(inner, dict) else '') or '')


def target_labels(card) -> dict:
    """Ce qu'une ligne de l'historique dit de sa CIBLE, `{cible: libellé}` — le nom que la piste porte
    là où on la voit (`media_marks.card_tracks` : une piste déclarée par l'app, celle d'un fichier
    d'entrée « <piste> — <place> », une piste de réglage) ; le champ qu'écrit une page d'édition par
    son nom de champ (`edit:<champ>`). Une cible qu'on ne sait plus nommer garde sa clé. Ne lève jamais :
    l'historique se lit même quand une piste ne se lit plus."""
    from wama.common.utils.media_marks import card_tracks
    try:
        out = {track.key: str(track.label) for track in card_tracks(card)}
    except Exception:
        logger.info("[card_history] pistes de %s illisibles : cibles nommées par leur clé", address(card))
        out = {}
    meta = getattr(card, '_meta', None)
    for field in (meta.concrete_fields if meta is not None else ()):
        out.setdefault(edit_target(field.name), str(field.verbose_name))
    from wama.common.services import added_parts
    for part in added_parts.parts_of(card) if meta is not None else ():
        out[f'{added_parts.START_TARGET}{part.pk}'] = f'Départ de « {part.derived_label} »'
    return out


def said_of(card, row, *, removed: bool = False) -> str:
    """Un geste en une phrase courte, hors de la liste (la page « Partages ») : un réglage changé dit ses
    valeurs, un autre geste dit sa cible — et ce qu'il a écrit, à qui peut corriger (`removed`, comme `entries`)."""
    from wama.common.services import setting_changes
    if row.target == setting_changes.TARGET:
        return setting_changes.sentence(setting_changes.what_changed(card, row.gesture)) or 'Réglages'
    label, written = target_labels(card).get(row.target, row.target), edit_said(row.gesture) if removed else ''
    return f'{label} : {written}' if written else label


def edit_said(gesture) -> str:
    """Ce qu'un enregistrement d'une page d'édition a changé, en une phrase (`edit_authors.sentence`) : gardée avec
    le geste depuis le 2026-12-31 ; relue de sa différence pour un geste d'avant, quand c'est un texte."""
    if not isinstance(gesture, dict) or 'patch' not in gesture:
        return ''
    if 'said' in gesture:
        return str(gesture['said'] or '')
    if gesture.get('kind') != 'text':
        return ''
    from wama.common.services.edit_authors import sentence
    return sentence(gesture['patch'].get('old', ''), gesture['patch'].get('new', ''))


def entries(card, version: int = 0, limit: int = PAGE, offset: int = 0, *, removed: bool = False) -> dict:
    """L'historique de la card tel qu'un écran le liste — du plus récent au plus ancien : pour chaque
    geste son rang, sa cible et ce qu'elle se nomme (`target_labels`), son lieu, son auteur, sa date,
    son état et son nom. C'est ce qui RELIE chaque geste de la liste UNIQUE à la zone où il a été fait
    (`WAMA_COLLABORATION §7.0bis`, décision 2 : « chaque ligne dit OÙ le geste a été fait »). Un réglage
    changé dit en plus ses valeurs, avant → après (`said`) ; un passage écrit aussi, avec `removed` seulement : ce
    qu'on a retiré d'un texte ne se dit qu'à qui peut le corriger. Rend
    `{'entries', 'total', 'undo', 'redo'}` ; une liste vide sans table."""
    found = totals(card, version)
    if not found['total']:
        return {'entries': [], **found}
    rows = _rows(card, version)
    out = []
    labels = target_labels(card)
    from wama.common.services import setting_changes
    from wama.common.services.edit_authors import author_of
    schema = None
    for row in rows.select_related('user').order_by('-seq')[offset:offset + max(1, limit)]:
        told = {}
        if row.target == setting_changes.TARGET:
            schema = setting_changes._schema(card) if schema is None else schema
            told = setting_changes.said(card, row.gesture, schema)
        elif row.target.startswith(EDIT_PREFIX):
            told = {'said': edit_said(row.gesture)} if removed else {}
        out.append({'seq': row.seq, 'target': row.target,
                    'target_label': told.get('label') or labels.get(row.target, row.target),
                    **({'said': told['said']} if told.get('said') else {}),
                    'place': row.place,
                    'place_label': PLACES.get(row.place, ''), 'by': row.user.username if row.user_id else '',
                    'author': author_of(row.user_id, row.place, row.gesture),
                    'at': row.created_at.isoformat(timespec='seconds') if row.created_at else '',
                    'state': row.state, 'gesture': gesture_name(row.gesture)})
    return {'entries': out, **found}


def totals(card, version: int = 0) -> dict:
    """`{'total', 'undo', 'redo'}` de l'historique de la card : combien de gestes, combien se défont
    (faits), combien se rétablissent (défaits) — sans lire les lignes ; des zéros sans table."""
    from wama.common.models import CardGesture
    if not ready() or getattr(card, 'pk', None) is None:
        return {'total': 0, 'undo': 0, 'redo': 0}
    rows = _rows(card, version)
    return {'total': rows.count(), 'undo': rows.filter(state=CardGesture.DONE).count(),
            'redo': rows.filter(state=CardGesture.UNDONE).count()}


def _moved(source, target_card):
    """`(cible, geste) -> geste` : un geste d'une piste de fichier désigne, sur la copie, le fichier qu'elle porte."""
    from wama.common.utils.media_marks import PLACE_SEP, use_files
    before, after = use_files(source), use_files(target_card)

    def moved(target, gesture):
        place = target.split(PLACE_SEP, 1)[0]
        if (isinstance(gesture, dict) and before.get(place) and gesture.get('file') == before[place]
                and after.get(place) and after[place] != before[place]):
            return dict(gesture, file=after[place])
        return gesture
    return moved


def descend(source, target_card, targets, *, place: str = '') -> int:
    """L'état de ces cibles vient de descendre de l'originale `source` : leurs gestes, sur la version `target_card`,
    sont désormais les siens — figés, au lieu `place` (`ORIGINAL`), à leur date et sous leur auteur. À appeler sous le verrou
    de la version. Rend leur nombre."""
    from wama.common.models import CardGesture
    targets = list(targets)
    if not ready() or not targets:
        return 0
    _rows(target_card).filter(target__in=targets).delete()
    kept = list(_rows(source).filter(target__in=targets).exclude(state=CardGesture.UNDONE).order_by('seq'))
    moved, rank = _moved(source, target_card), _next(target_card)

    def signed(row):                                # son lieu devient celui de la descente : l'assistant se dit à part
        gesture = moved(row.target, row.gesture)
        return ({**gesture, 'by_assistant': True} if row.place == 'assistant' and row.target.startswith(EDIT_PREFIX)
                else gesture)
    made = CardGesture.objects.bulk_create([
        CardGesture(**address(target_card), version=0, seq=rank + n, acted=rank + n, target=row.target,
                    place=place or ORIGINAL, user_id=row.user_id, state=CardGesture.FROZEN,
                    gesture=signed(row)) for n, row in enumerate(kept)])
    _dated(made, [row.created_at for row in kept])
    return len(made)


def copy(source, target_card) -> int:
    """La copie d'une card (`duplicate_instance`) porte le même historique que sa source — on défait
    sur la copie ce qu'on aurait défait sur la source, comme ses pistes. Un geste d'une piste de
    fichier désigne SON fichier : recopié sous un autre nom (la copie d'une card reçue, une colonne),
    le geste suit le nouveau, comme la liste de l'emploi (`port_fields.copy_inputs`) — sans quoi la
    copie compterait chaque geste deux fois (relecture du 2026-12-09). La copie n'a aucune VERSION
    (`duplicate_instance`) : seul l'historique de la card telle qu'elle est la suit ; et le geste d'un
    champ écrit (`edit:<champ>`) ne la suit que si le champ y est le même — un résultat vidé par la
    copie (elle rejoue tout) n'a plus de quoi se défaire (2026-12-12). Ne lève jamais."""
    from wama.common.models import CardGesture
    if not ready():
        return 0
    try:
        moved = _moved(source, target_card)

        from wama.common.services.added_parts import START_TARGET

        def same(target):
            if target.startswith(START_TARGET):        # les parties ajoutées restent à l'original : la copie n'en a pas
                return False
            if not target.startswith(EDIT_PREFIX):
                return True
            field = target[len(EDIT_PREFIX):]
            return getattr(target_card, field, None) == getattr(source, field, None)

        kept = [row for row in CardGesture.objects.filter(**address(source), version=0) if same(row.target)]
        dates = [row.created_at for row in kept]     # un geste garde sa date : elle se montre (2026-12-27)
        rows = [CardGesture(**address(target_card), version=0, seq=row.seq, acted=row.acted,
                            target=row.target, place=row.place, user_id=row.user_id,
                            state=row.state, gesture=moved(row.target, row.gesture))
                for row in kept]
        _dated(CardGesture.objects.bulk_create(rows), dates)
        return len(rows)
    except Exception:
        logger.warning("[card_history] historique de %s non recopié", address(source), exc_info=True)
        return 0


def forget(card, prefix: str = '', version: int = None) -> int:
    """La card disparaît : son historique aussi, celui de ses versions compris — ou, avec `prefix`,
    celui de ses cibles qui commencent ainsi ; avec `version`, celui de cette version seule (0 : la
    card telle qu'elle est). Rend le nombre de gestes retirés."""
    from wama.common.models import CardGesture
    if not ready():
        return 0
    rows = CardGesture.objects.filter(**address(card))
    if version is not None:
        rows = rows.filter(version=version)
    if prefix:
        rows = rows.filter(target__startswith=prefix)
    deleted, _detail = rows.delete()
    return deleted


# ── Étape 4 (2026-12-12) : chaque VERSION porte l'historique de ses modifications ─────────────────
#
# `card.version.historique` (Fabien, 2026-12-08) : « changer de version reprend l'historique de CETTE
# version : on ne perd rien ». La version 0 est la card telle qu'elle est ; une version GARDÉE
# (`revisions.keep_version`, numéro de sa révision) emporte une copie de l'historique de ce qu'elle
# garde, et sa reprise le rend.

def carried(target: str) -> bool:
    """La cible est-elle de celles qu'une VERSION emporte et rend : une piste de réglage, un champ
    qu'une page d'édition écrit, ses réglages (2026-12-27) — ce que `revisions.keep_version` garde. Les pistes des FICHIERS
    D'ENTRÉE restent à la card, comme ses fichiers d'entrée (`revisions._restored_facts`) : leurs gestes
    ne changent pas avec la version reprise."""
    from wama.common.services.setting_changes import TARGET
    from wama.common.services.setting_tracks import TRACK_PREFIX
    return str(target).startswith((TRACK_PREFIX, EDIT_PREFIX)) or target == TARGET


def _carried_rows(card, version: int):
    from django.db.models import Q

    from wama.common.services.setting_changes import TARGET
    from wama.common.services.setting_tracks import TRACK_PREFIX
    return _rows(card, version).filter(Q(target__startswith=TRACK_PREFIX) | Q(target=TARGET)
                                       | Q(target__startswith=EDIT_PREFIX))


def _dated(made, dates) -> None:
    """Rend à des gestes recopiés leur DATE : `auto_now_add` a posé l'instant de la copie."""
    from wama.common.models import CardGesture
    for new, date in zip(made, dates):
        new.created_at = date
    if made and all(new.pk for new in made):
        CardGesture.objects.bulk_update(made, ['created_at'])


def _copied(card, rows, version: int, *, seq: int = 0, acted: int = 0) -> int:
    """Recopie `rows` sous la `version` de la card, rangs décalés de `seq` / `acted`, chaque geste
    gardant son auteur, son lieu, son état et sa DATE."""
    from wama.common.models import CardGesture
    made = CardGesture.objects.bulk_create([
        CardGesture(**address(card), version=version, seq=row.seq + seq, acted=row.acted + acted,
                    target=row.target, place=row.place, user_id=row.user_id, state=row.state,
                    gesture=row.gesture) for row in rows])
    _dated(made, [row.created_at for row in rows])
    return len(made)


def keep(card, number: int, settings=None) -> int:
    """La version `number` de la card EMPORTE l'historique de ce qu'elle garde (`carried`) : une copie,
    la card garde le sien. `settings` : les réglages dont la version garde la piste (`kept['tracks']` —
    les pistes SUIVIES, `setting_tracks.tracks_of`) ; les gestes d'une autre piste (coupée, vide) ne
    partent pas avec elle, sa reprise n'aurait pas de piste où les rejouer. None : toutes. Garder de
    nouveau la même version remplace sa copie. À appeler sous le verrou de `keep_version`, dans un point
    de sauvegarde : un échec ici ne défait pas la version. Rend le nombre de gestes emportés ; ne lève
    jamais."""
    from django.db import transaction

    from wama.common.services.setting_tracks import TRACK_PREFIX
    if not ready() or not number or getattr(card, 'pk', None) is None:
        return 0
    try:
        with transaction.atomic():
            _rows(card, number).delete()
            rows = [row for row in _carried_rows(card, 0).order_by('seq')
                    if settings is None or not row.target.startswith(TRACK_PREFIX)
                    or row.target[len(TRACK_PREFIX):] in settings]
            return _copied(card, rows, number)
    except Exception:
        logger.warning("[card_history] historique de %s non gardé avec la version %s", address(card),
                       number, exc_info=True)
        return 0


def held(card, number: int) -> list:
    """Les gestes que la version `number` emporte, lus MAINTENANT — ce que `take` rendra, quand la
    reprise garde d'abord l'état présent et que la limite de versions du compte peut écarter celle
    qu'on reprend (`revisions.apply_limit`, et son historique avec elle)."""
    if not ready() or not number or getattr(card, 'pk', None) is None:
        return []
    return list(_carried_rows(card, number).order_by('seq'))


def take(card, number: int, rows: list = None) -> int:
    """La card REPREND la version `number` : l'historique de ce que la version rend devient le sien —
    celui qu'elle portait sur ces cibles part (il vit dans la version gardée de cet état, quand la
    reprise l'a gardé d'abord, `keep_present`). Les gestes repris passent APRÈS ceux qui restent (les
    pistes des fichiers d'entrée), dans leur ordre : Ctrl+Z défait d'abord le dernier geste de la
    version. Une version gardée avant l'étape 4 n'a pas d'historique : la card repart sans. À appeler
    sous le verrou de la reprise, AVANT de reconstruire quoi que ce soit. `rows` : ses gestes lus
    d'avance (`held`). Rend le nombre de gestes repris."""
    from django.db.models import Max
    if not ready() or not number or getattr(card, 'pk', None) is None:
        return 0
    rows = held(card, number) if rows is None else rows
    _carried_rows(card, 0).delete()
    tops = _rows(card, 0).aggregate(seq=Max('seq'), acted=Max('acted'))
    return _copied(card, rows, 0, seq=tops['seq'] or 0, acted=tops['acted'] or 0)


# ── Étape 6 (2026-12-12) : prévenir à la relance ─────────────────────────────────────────────────
#
# Fabien, 2026-12-09 : « l'historique se garde à la relance ; chaque geste porte sa cible, croisée avec
# `ProcessSpec.outputs`, et WAMA prévient et propose la remise à zéro ciblée » — de ce que touche ce
# process seul, ou de lui et de tous ceux qu'il périme.

def regenerated(card, process: str = '', keep_upstreams: bool = False) -> dict:
    """Les cibles de l'historique de la card qu'une relance RÉGÉNÈRE : le champ écrit par une page
    d'édition (`edit:<champ>`) qu'un process réécrit — ses sorties déclarées (`ProcessSpec.outputs`).
    Les process que la relance JOUE sont ceux que le lanceur jouera (`AppPipeline.steps_to_run`, la
    même décision : la card entière rejoue ce qui n'est plus à jour et son aval, le ▶ d'un process
    rejoue lui et ses amonts périmés). `now` : les sorties de ces process (sans pipeline déclaré, tout
    champ écrit, ce sont ses résultats) ; `stale` : celles des process EN AVAL d'un process relancé
    seul, qu'il périme sans les refaire. Les pistes de réglage et des fichiers d'entrée ne sont pas
    des sorties : leurs gestes restent valables. Chaque cible avec le nombre de gestes faits ou défaits
    qu'elle porte ; `{'now': [], 'stale': []}` sans table ni geste. ⚠ Lu AVANT le geste : « Enregistrer
    et relancer » enregistre ensuite ses réglages, qui peuvent restreindre ce que la relance rejoue.
    `keep_upstreams` (2026-12-24) : l'utilisateur a répondu que le ▶ de `process` ne rejoue pas ses
    amonts périmés (`AppPipeline.upstream_question`) — leurs sorties ne sont alors pas réécrites."""
    from django.db.models import Count

    from wama.common.models import CardGesture
    out = {'now': [], 'stale': []}
    if not ready() or getattr(card, 'pk', None) is None:
        return out
    held = dict(_rows(card, 0).filter(target__startswith=EDIT_PREFIX,
                                      state__in=(CardGesture.DONE, CardGesture.UNDONE))
                .values_list('target').annotate(n=Count('id')).order_by())
    if not held:
        return out
    from wama.common.services.process_pipeline import pipeline_of
    pipeline = pipeline_of(card)
    now, stale = set(), set()
    if pipeline is None:
        now = {target[len(EDIT_PREFIX):] for target in held}
    else:
        try:
            run = pipeline.steps_to_run(card, pipeline.requested_model(card), only=process or None,
                                        **({'keep_upstreams': True} if process and keep_upstreams else {}))
        except (KeyError, ValueError):
            return out                      # un process inconnu, ou sans objet pour cette card
        now = {field for spec in run for field in spec.outputs}
        if process:
            # L'aval de ce qui est joué, de proche en proche, par ce que chaque process LIT
            # (`read_upstreams`) : il se périme, il ne se refait pas.
            played = {spec.key for spec in run}
            later = set()
            grown = True
            while grown:
                grown = False
                for spec in pipeline.applicable(card):
                    if (spec.key not in played | later
                            and set(pipeline.read_upstreams(spec, card)) & (played | later)):
                        later.add(spec.key)
                        grown = True
            stale = {field for spec in pipeline.applicable(card) if spec.key in later
                     for field in spec.outputs} - now

    def label(field):
        try:
            return str(card._meta.get_field(field).verbose_name)
        except Exception:
            return field

    for key, fields in (('now', now), ('stale', stale)):
        out[key] = [{'target': edit_target(field), 'field': field, 'label': label(field),
                     'count': held[edit_target(field)]}
                    for field in sorted(fields) if edit_target(field) in held]
    return out


def settle(card, targets, *, user=None, confirm: bool = True, version: int = 0) -> int:
    """La REMISE À ZÉRO ciblée, avant une relance qui réécrit ces cibles : leurs gestes faits se
    FIGENT (ils restent dans la liste, ils ne se défont plus — le texte qu'ils ont écrit va être
    remplacé, la différence ne s'appliquerait plus), leurs gestes défaits partent (rien à rétablir sur
    un contenu régénéré). Le reste de l'historique ne bouge pas : Ctrl+Z ne bute plus sur eux. Seules
    des cibles de champ écrit (`edit:`) se règlent ainsi. `confirm=False` : des gestes d'un autre compte
    lèvent `NeedsConfirm` sans rien changer, comme les défaire (décision 3 du 2026-12-09). Rend le
    nombre de gestes touchés."""
    from wama.common.models import CardGesture
    targets = [t for t in (targets or ()) if str(t).startswith(EDIT_PREFIX)]
    if not ready() or not targets:
        return 0
    rows = _rows(card, version).filter(target__in=targets)
    if not confirm:
        me = getattr(_user(user), 'pk', None)
        others = sorted(set(rows.filter(state__in=(CardGesture.DONE, CardGesture.UNDONE))
                            .exclude(user_id=None).exclude(user_id=me)
                            .values_list('user__username', flat=True)))
        if others:
            raise NeedsConfirm(f"Figer les gestes de {', '.join(others)} ?", others)
    return _frozen(rows)


def _frozen(rows) -> int:
    """Les gestes faits de `rows` se FIGENT, les gestes défaits partent : rend leur nombre."""
    from wama.common.models import CardGesture
    frozen = rows.filter(state=CardGesture.DONE).update(state=CardGesture.FROZEN)
    dropped, _detail = rows.filter(state=CardGesture.UNDONE).delete()
    return frozen + dropped


def freeze(card, version: int = 0) -> int:
    """La card REPART À NEUF (2026-12-14, la card extraite de segments, `media_marks.
    extract_segments`) : tout ce qu'elle porte reste appliqué — figé —, rien ne se défait ni ne se
    rétablit en deçà. Rend le nombre de gestes touchés ; 0 sans table."""
    if not ready():
        return 0
    return _frozen(_rows(card, version))


def gestures_by_version(card) -> dict:
    """`{numéro de version: nombre de gestes}` des versions gardées de la card — ce que le volet
    « Versions » dit de chacune. `{}` sans table."""
    from django.db.models import Count
    if not ready() or getattr(card, 'pk', None) is None:
        return {}
    from wama.common.models import CardGesture
    return dict(CardGesture.objects.filter(**address(card), version__gt=0).values_list('version')
                .annotate(n=Count('id')).order_by())


# ── La migration `common/0066` : des arguments tout en données (les modèles de la migration) ──

def adopt_existing(gestures, setting_tracks_model, users) -> int:
    """Les historiques propres des pistes de réglage (`SettingTrack.history`, `{base, done, undone}`)
    passent dans l'historique de leur card : les gestes faits dans leur ordre, puis les défaits dans
    l'ordre de leur liste (son DERNIER était le premier à rétablir : il reçoit le plus grand `acted`) ;
    la piste ne garde que sa BASE. Rend le nombre de gestes adoptés."""
    names = {}
    adopted = 0
    tops = {}
    for track in setting_tracks_model.objects.exclude(history__isnull=True).order_by('id'):
        held = track.history or {}
        made, undone = list(held.get('done') or ()), list(held.get('undone') or ())
        card = (track.app, track.object_type, track.object_id)
        rank = tops.get(card)
        if rank is None:
            from django.db.models import Max
            rank = gestures.objects.filter(app=track.app, object_type=track.object_type,
                                           object_id=track.object_id, version=0) \
                .aggregate(top=Max('acted'))['top'] or 0
        target = f'setting:{track.name}'
        rows = []
        for state, edits in (('done', made), ('undone', undone)):
            for edit in edits:
                rank += 1
                login = edit.get('by') if isinstance(edit, dict) else None
                if login and login not in names:
                    names[login] = users.objects.filter(username=login).values_list('pk', flat=True).first()
                rows.append(gestures(app=track.app, object_type=track.object_type,
                                     object_id=track.object_id, version=0, seq=rank, acted=rank,
                                     target=target, place='migrated', user_id=names.get(login),
                                     state=state, gesture=edit))
        gestures.objects.bulk_create(rows)
        adopted += len(rows)
        tops[card] = rank
        track.history = {'base': list(held['base']) if 'base' in held else list(track.keys or [])}
        track.save(update_fields=['history'])
    return adopted


#: Le nom d'une ligne née d'un ENREGISTREMENT de l'ancienne fenêtre « Versions » des pages d'édition
#: (`adopt_saved_states`) : elle remplace un état par le suivant, comme le geste d'une page.
SAVED_STATE = 'saved_state'


def _surface_key(app: str, field: str) -> str:
    """La page d'édition de l'app qui écrit `field` — celle qu'un geste d'écriture nomme pour se rejouer."""
    from wama.common.surfaces import surfaces_of
    return next((found.key for found in surfaces_of(app)
                 if field in found.fields or field in found.also_edits), '')


def _state_texts(card, revs, field: str, media_root: str) -> dict:
    """`{empreinte ou numéro: texte}` des états du champ que la card peut encore relire : la copie gardée
    d'une révision (`kept_outputs`), le fichier présent, ou la valeur qu'une révision garde elle-même."""
    import json
    import os

    from wama.common.surface_views import _file_text
    from wama.common.utils.provenance import sha256_of
    texts = {}
    paths = [e.get('path') for e in (getattr(card, 'kept_outputs', None) or []) if e.get('field') == field]
    present = getattr(getattr(card, field, None), 'name', '') or ''
    # Le titre vient du fichier vivant : une copie gardée se nomme `<nom>.r3.mid` (`surface_revision_value`).
    title = os.path.splitext(os.path.basename(present))[0]
    for rel in [*paths, present]:
        full = os.path.join(media_root, rel) if rel else ''
        if full and os.path.exists(full):
            texts[sha256_of(full)] = _file_text(full, title=title)
    by_number = {r.number: r for r in revs}
    for rev in revs:
        for out in rev.outputs or []:
            if out.get('field') != field:
                continue
            source = by_number.get(out.get('value_from')) if 'value_from' in out else rev
            held = next((o for o in (source.outputs if source else []) or []
                         if o.get('field') == field and 'value' in o), None)
            if held is not None:
                value = held['value']
                texts[('n', rev.number)] = value if isinstance(value, str) else json.dumps(
                    value, ensure_ascii=False, sort_keys=True)
    return texts


def _state_of(rev, field: str, texts: dict):
    """Le texte de l'état du champ que la révision `rev` désigne, None s'il ne se relit plus."""
    out = next((o for o in rev.outputs or [] if o.get('field') == field), None)
    if out is None:
        return None
    if ('n', rev.number) in texts:
        return texts[('n', rev.number)]
    return texts.get(out.get('sha256') or '')


def adopt_saved_states(gestures, revisions, apps, media_root: str) -> dict:
    """Les ENREGISTREMENTS de l'ancienne fenêtre « Versions » des pages d'édition (les révisions « corrigé à
    la main ») deviennent chacun UNE ligne « état enregistré » de l'historique de leur card (décision (4)
    de Fabien, 2026-12-09) : elle remplace l'état d'avant par le sien — défaire rend l'un, rétablir l'autre,
    comme le geste d'une page. Les lignes prennent la date de leur enregistrement et passent AVANT les gestes
    déjà rangés (plus récents : la table date du 2026-12-09) ; la chaîne se vérifie en la défaisant depuis
    l'état présent. Un état que plus rien ne relit, ou une chaîne que l'état présent ne prolonge pas (un
    process a réécrit le champ depuis), laisse ses lignes FIGÉES — gardées dans la liste, plus défaisables —
    ou, sans état d'avant, la card telle qu'elle est (dit dans le rapport). Les révisions portées partent,
    avec les copies qu'elles seules gardaient. Rend `{ported, frozen, skipped, files}`."""
    import os

    report = {'ported': 0, 'frozen': 0, 'skipped': [], 'files': []}
    manual = revisions.objects.filter(origin='manual')
    cards = sorted(set(manual.values_list('app', 'object_type', 'object_id')))
    for app_id, object_type, object_id in cards:
        model = next((m for m in apps.get_models() if m.__name__ == object_type
                      and m._meta.app_label == app_id), None) or next(
            (m for m in apps.get_models() if m.__name__ == object_type), None)
        card = model.objects.filter(pk=object_id).first() if model is not None else None
        if card is None:
            report['skipped'].append((app_id, object_id, 'card disparue'))
            continue
        revs = list(revisions.objects.filter(app=app_id, object_type=object_type, object_id=object_id)
                    .order_by('number'))
        fields = sorted({o.get('field') for r in revs if r.origin == 'manual' for o in r.outputs or []
                         if o.get('field')})
        address_of = dict(app=app_id, object_type=object_type, object_id=str(object_id), version=0)
        for field in fields:
            key = _surface_key(app_id, field)
            existing = gestures.objects.filter(**address_of, target=edit_target(field))
            if not key or existing.exists():
                report['skipped'].append((app_id, object_id, field, 'page introuvable' if not key
                                          else 'champ déjà dans l’historique'))
                continue
            touching = [r for r in revs if any(o.get('field') == field for o in r.outputs or [])]
            texts = _state_texts(card, revs, field, media_root)
            lines, broken = [], ''
            for before, rev in zip([None, *touching], touching):
                if rev.origin != 'manual':
                    continue
                old = _state_of(before, field, texts) if before is not None else None
                new = _state_of(rev, field, texts)
                if old is None or new is None:
                    broken = 'état illisible'
                    break
                if old != new:
                    lines.append((rev, text_patch(old, new), isinstance(new, str)))
            if broken:
                report['skipped'].append((app_id, object_id, field, broken))
                continue
            # La chaîne se défait-elle depuis l'état présent ? Sinon le champ a été réécrit depuis.
            from wama.common.surface_views import _file_text, _history_text
            value = getattr(card, field, None)
            rel = getattr(value, 'name', None)
            if rel is None:                          # un champ de donnée : sa valeur telle quelle
                present = _history_text(value if value is not None else {})
            else:
                full = os.path.join(media_root, rel) if rel else ''
                present = _file_text(full) if full and os.path.exists(full) else None
            text, frozen = present, False
            for _rev, patch, _kind in reversed(lines):
                text = patch_text(text, patch, undo=True) if text is not None else None
                if text is None:
                    frozen = True
                    break
            n = len(lines)
            if n:
                from django.db.models import F
                gestures.objects.filter(app=app_id, object_type=object_type, object_id=str(object_id)) \
                    .update(seq=F('seq') + n, acted=F('acted') + n)
            for rank, (rev, patch, is_text) in enumerate(lines, start=1):
                row = gestures.objects.create(
                    **address_of, seq=rank, acted=rank, target=edit_target(field), place='migrated',
                    user_id=rev.user_id, state='frozen' if frozen else 'done',
                    gesture={'gesture': SAVED_STATE, 'surface': [app_id, key],
                             'kind': 'text' if is_text else 'json', 'patch': patch})
                gestures.objects.filter(pk=row.pk).update(created_at=rev.created_at)
            report['frozen' if frozen else 'ported'] += n
            # Les révisions portées partent, et les copies qu'elles seules gardaient.
            numbers = {rev.number for rev in touching if rev.origin == 'manual'}
            entries = list(getattr(card, 'kept_outputs', None) or [])
            gone = [e for e in entries if e.get('revision') in numbers]
            if gone:
                card.kept_outputs = [e for e in entries if e.get('revision') not in numbers]
                card.save(update_fields=['kept_outputs'])
                still = {e.get('path') for e in card.kept_outputs}
                for entry in gone:
                    full = os.path.join(media_root, entry.get('path') or '')
                    if entry.get('path') and entry['path'] not in still and os.path.isfile(full):
                        os.remove(full)
                        report['files'].append(entry['path'])
            revisions.objects.filter(app=app_id, object_type=object_type, object_id=object_id,
                                     number__in=numbers).delete()
    return report


def give_back(gestures, setting_tracks_model) -> None:
    """Le chemin inverse de `adopt_existing` : chaque piste de réglage reprend ses gestes."""
    for track in setting_tracks_model.objects.all():
        rows = gestures.objects.filter(app=track.app, object_type=track.object_type,
                                       object_id=track.object_id, target=f'setting:{track.name}')
        if not rows.exists():
            continue
        held = dict(track.history or {})
        held['done'] = [r.gesture for r in rows.filter(state='done').order_by('seq')]
        held['undone'] = [r.gesture for r in rows.filter(state='undone').order_by('acted')]
        track.history = held
        track.save(update_fields=['history'])
