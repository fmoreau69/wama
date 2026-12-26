"""
Store de conversation — l'historique de l'assistant, côté SERVEUR.

CE QU'IL REMPLACE. Jusqu'ici l'historique vivait chez le client : `localStorage` côté web
(perdu en changeant de navigateur, invisible depuis un autre appareil) et un dictionnaire
en mémoire du process côté passerelle (perdu à chaque redémarrage, non partagé entre
process). Un même utilisateur ne pouvait donc ni reprendre une conversation ailleurs, ni
en tenir plusieurs de front. Cf. `ROADMAP.md` §19.5.

⚠ Livré le 20/08 mais adopté par la seule passerelle Discord jusqu'au 2026-09-15 : la page web
gardait son `localStorage` et l'API son historique fourni par le client (mesuré par la
cartographie de l'assistant, `WAMA_LLM.md`). Depuis, le web (surface `web`) et l'API (surface `api`,
sauf client qui fournit son `history`) passent par `conversation_turn`.

CE QUI NE CHANGE PAS — et c'est délibéré. `run_assistant_turn` continue d'accepter un
`history` explicite : le moteur reste une fonction sans état, testable sans base de
données, et les clients qui gèrent eux-mêmes leur historique (un script, un harnais) ne
sont pas cassés. Le store est une COUCHE AU-DESSUS, jamais une dépendance du moteur.

UN FIL = `(user, surface, thread_key)`. C'est la clé que la passerelle possède déjà
(`gateway/core.py::_thread_key`) : un DM Discord, un salon Matrix et un onglet de navigateur
sont trois fils distincts, sans que le moteur ait à en connaître l'existence.
"""
from __future__ import annotations

import logging
import os
import socket
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar

from django.db import transaction

from wama.common.models import Conversation, ConversationTurn

logger = logging.getLogger(__name__)

#: Tours renvoyés au moteur par défaut (10 échanges). Le moteur retronque de son côté ;
#: cette borne-ci évite de charger un fil entier depuis la base à chaque message.
MAX_TOURS = 20


def thread(user, surface: str = 'web', thread_key: str = '', shared: bool = False) -> Conversation:
    """Le fil de cet utilisateur pour cette surface — créé au besoin. Une clé `#<numéro>` (`ref_of`)
    reprend un fil du compte né ailleurs (`find`). `shared` : le lieu est lu par d'autres (un salon) —
    son fil est le sien, jamais un renvoi, et il le RETIENT (`Conversation.shared`)."""
    found = None if shared else find(user, surface, thread_key)
    if found is not None:
        return found
    conversation, _ = Conversation.objects.get_or_create(
        user=user, surface=surface, thread_key=(thread_key or '')[:MAX_KEY],
        defaults={'shared': shared})
    if shared and not conversation.shared:
        # Un fil de salon d'avant la marque (2026-12-06) la prend à son premier message.
        conversation.shared = True
        conversation.save(update_fields=['shared'])
    return conversation


# ── LE MÊME FIL PARTOUT (2026-12-06, `ROADMAP §19.5` marche 2) ──────────────────────────────
# Un fil appartient au COMPTE ; chaque lieu (le web, le message privé d'un canal) retient celui qui
# y est ouvert (`open_key`) et peut reprendre un fil né ailleurs, désigné par son NUMÉRO (`#43`).
# Chaque tour garde OÙ il a été dit (`ConversationTurn.place`) : la fin d'une tâche revient là où
# elle a été demandée, et un canal y poste à l'adresse de ce tour, plus à la clé du fil. Un fil né
# dans un salon (`Conversation.shared`) ne se liste ni ne se reprend ailleurs (décision b).

#: Ce qui désigne, dans une surface, le fil d'une autre : son numéro.
REF = '#'


def ref_of(conversation) -> str:
    return f'{REF}{conversation.pk}'


def _ref_pk(thread_key: str):
    key = thread_key or ''
    return int(key[1:]) if key.startswith(REF) and key[1:].isdigit() else None


def find(user, surface: str = 'web', thread_key: str = ''):
    """Le fil que cette clé désigne pour cette surface, sans le créer, sinon None : le sien, ou — par
    son numéro, depuis un lieu où l'on converse — une discussion du compte née ailleurs
    (`discussion`). Un numéro qui ne désigne plus rien (fil effacé ailleurs) redevient une clé de la
    surface : la discussion y reste ouverte et VIERGE, comme une discussion effacée au web. L'API
    n'est pas un lieu de discussion : ses clés restent les siennes, même écrites `#<n>`."""
    pk = _ref_pk(thread_key)
    if pk is not None and surface in discussion_surfaces():
        found = _discussions(user).filter(pk=pk).first()
        if found is not None:
            return found
    return Conversation.objects.filter(user=user, surface=surface,
                                       thread_key=(thread_key or '')[:MAX_KEY]).first()


def identity(user, surface: str = 'web', thread_key: str = '') -> tuple:
    """`(surface, clé)` du fil que la clé désigne — ce qui range un accord en attente
    (`pending_actions.thread_of`) : il suit le FIL, d'un lieu à l'autre. Inchangé pour une clé de la
    surface ; best-effort, comme le magasin pour un tour."""
    try:
        found = find(user, surface, thread_key) if _ref_pk(thread_key) is not None else None
    except Exception:
        logger.exception("[conversation_store] fil %r introuvable — accord rangé à sa clé", thread_key)
        found = None
    return (found.surface, found.thread_key) if found is not None else (surface, thread_key or '')


def place_of(surface: str, address: str = '') -> str:
    """OÙ un tour est dit : la surface, et pour un canal l'adresse où poster (`discord:<id>`)."""
    return f'{surface}:{address}' if address else surface


def said_on(surface: str):
    """Les tours DITS sur cette surface (filtre de `ConversationTurn`) — ceux d'avant la marque
    (`place` vide) l'ont été là où leur fil est né."""
    from django.db.models import Q
    return (Q(place=surface) | Q(place__startswith=f'{surface}:')
            | Q(place='', conversation__surface=surface))


def address_of(turn) -> str:
    """Où poster ce qui répond à ce tour sur son canal : l'adresse de son lieu, sinon la clé du fil
    (un tour d'avant la marque, dit là où son fil est né)."""
    return turn.place.partition(':')[2] if turn.place else turn.conversation.thread_key


def discussion_surfaces() -> tuple:
    """Les surfaces où une PERSONNE converse et peut reprendre ses fils : le web et les canaux
    (`gateway.core.CHANNELS`). L'API sert des clients, pas une conversation qu'on reprend."""
    from wama.gateway.core import CHANNELS
    return ('web', *CHANNELS)


def discussion_rows():
    """Les fils qu'on reprend d'un lieu à l'autre, de TOUS les comptes : nés au web ou en message
    privé d'un canal, jamais dans un salon (décision b). La seule définition d'une discussion — celles
    d'un compte (`_discussions`), la page des discussions (`user_discussions.visible_discussions`) et
    le compte du registre en dérivent (relecteur neuf du 2026-12-23 : elle était recopiée deux fois)."""
    return Conversation.objects.filter(surface__in=discussion_surfaces(), shared=False)


def listed(rows):
    """Sans les fils encore vierges (pas de titre) : ce que montrent le menu, la page et le registre."""
    return rows.exclude(title='')


def _discussions(user):
    """Les discussions où `user` ÉCRIT (`discussion_rows`) — liste, numéro, clé `#<n>` : la page des
    discussions et l'assistant la lisent (`user_discussions.writable`), sans la redécider.

    Aujourd'hui l'auteur seul : une discussion partagée se LIT (`share_modes` du registre
    `discussions` : lecture). ⏳ Les discussions À PLUSIEURS s'ouvriront ICI, par la règle commune
    d'écriture (`scoping.can_edit` : l'auteur ou un collaborateur accordé) — avec ce qui manque encore
    pour qu'un second auteur y parle : chaque tour dit QUI l'a dit, un seul tour à la fois par
    discussion (`turn_running` est rangé par compte), et le retrait réservé à l'auteur
    (`clear_thread` → `ownership.remove_row`) — `ROADMAP §19.5`, marche 3."""
    return discussion_rows().filter(user=user)


def discussions_of(user) -> list:
    """Les discussions du compte, reprises partout ; la plus récemment active d'abord, sans les
    fils vierges."""
    return list(listed(_discussions(user)))


def discussion(user, number):
    """La discussion du compte que ce numéro désigne (`#43` ou `43`, celui de `discussions_of`),
    sinon None."""
    wanted = str(number or '').strip().lstrip(REF)
    return listed(_discussions(user)).filter(pk=int(wanted)).first() if wanted.isdigit() else None


def key_in(conversation, surface: str, user=None) -> str:
    """La clé qui désigne ce fil DANS cette surface, pour `user` : la sienne, ou son numéro s'il est
    né ailleurs — ou s'il est à un AUTRE compte (2026-12-23) : sa clé ne désigne un fil que pour son
    auteur (`find`), un autre qui y parlerait l'ouvrirait vierge. `user` absent : l'auteur."""
    own = user is None or conversation.user_id == getattr(user, 'pk', None)
    return conversation.thread_key if own and conversation.surface == surface else ref_of(conversation)


def place_label(conversation, surface: str) -> str:
    """D'où vient un fil né ailleurs (« Discord »), '' pour un fil de la surface."""
    return '' if conversation.surface == surface else conversation.get_surface_display()


def answering(user, conversation) -> bool:
    """L'assistant y répond EN CE MOMENT, pour `user`, dans un lieu : la supprimer perdrait sa réponse
    (`record_exchange` écrit l'échange à la fin du tour). La règle de TOUT retrait d'une discussion
    (`user_discussions.delete` : la page, `manage_registry_entry`) — relecteur neuf du 2026-12-23 :
    elle ne vivait que dans un outil."""
    return any(running_message(user, key_in(conversation, surface, user), surface) is not None
               for surface in discussion_surfaces())


def in_use(user, conversation) -> bool:
    """Ouvert dans un lieu, ou l'assistant y répond (`answering`) : l'effacer depuis l'assistant
    perdrait ce qui s'y écrit."""
    if answering(user, conversation):
        return True
    for surface in discussion_surfaces():
        opened = open_key(user, surface)
        if opened == key_in(conversation, surface, user) or _ref_pk(opened) == conversation.pk:
            return True
    return False


# ── Le LIEU qui parle, pour les outils du tour ────────────────────────────────────────────────
# Les outils des discussions (`tool_api.list_my_discussions`…) agissent là où l'on parle : un
# « reprends la discussion sur X » dit en message privé reprend le fil DANS le message privé.
# Posé par `conversation_turn` le temps du tour, comme son tour l'est (`pending_actions.in_turn`).

_speaking: ContextVar = ContextVar('wama_assistant_place', default=None)


@contextmanager
def speaking(surface: str, thread_key: str = '', shared: bool = False):
    token = _speaking.set((surface, thread_key or '', shared))
    try:
        yield
    finally:
        _speaking.reset(token)


def speaking_place(user) -> tuple:
    """`(surface, clé du fil, partagé)` du tour en cours — hors d'un tour, la discussion ouverte au web."""
    return _speaking.get() or ('web', open_key(user, 'web'), False)


def history(conversation, limite: int = MAX_TOURS) -> list:
    """
    Les derniers tours du fil, au format attendu par `run_assistant_turn`.

    Rend les tours dans l'ORDRE CHRONOLOGIQUE même si on n'en prend que la fin : une
    conversation servie à l'envers produit des réponses incohérentes, et le défaut est
    difficile à voir depuis l'extérieur.

    ⚠⚠ UN TOUR D'ASSISTANT PORTE SES `tool_steps` (2026-10-05). Jusque-là seul le TEXTE
    repartait : dans l'historique du modèle, chaque « c'est terminé » passé apparaissait comme
    une réponse donnée SANS outil — l'exemple même de ce qu'il ne doit pas faire, resservi à
    chaque tour. Mesuré sur le fil Discord n° 11 : le même modèle (`deepseek-v4-flash`) et le
    même message appellent l'outil sans historique et inventent tout avec lui. Le moteur
    (`assistant_engine._sanitize_history`) déplie ces étapes sous la forme de la boucle.
    """
    if conversation is None:
        return []
    derniers = list(conversation.turns.order_by('-created_at', '-pk')[:limite])
    tours = []
    for t in reversed(derniers):
        tour = {'role': t.role, 'content': t.content}
        if t.role == 'assistant' and t.tool_steps:
            tour['tool_steps'] = t.tool_steps
        tours.append(tour)
    return tours


@transaction.atomic
def record_exchange(conversation, message: str, resultat: dict, place: str = '') -> None:
    """
    Enregistre le tour utilisateur ET la réponse de l'assistant, en une transaction.

    Les deux ensemble, jamais séparément : un fil où la question est enregistrée mais pas
    la réponse (ou l'inverse) désaligne tout l'historique servi ensuite au modèle.

    `place` : OÙ l'échange a été dit (`place_of`) — vide, là où le fil est né.

    Best-effort côté appelant : si le store est indisponible, la conversation doit
    continuer — l'assistant qui répond compte plus que la trace de sa réponse.
    """
    if conversation is None:
        return

    place = (place or '')[:300]
    ConversationTurn.objects.create(
        conversation=conversation, role='user', content=message or '', place=place)
    ConversationTurn.objects.create(
        conversation=conversation, role='assistant',
        content=resultat.get('response', '') or '',
        tool_steps=resultat.get('tool_steps') or [],
        model=(resultat.get('model') or '')[:120],
        # Durées mesurées par `conversation_turn` — absentes d'un résultat venu d'ailleurs.
        seconds_to_first_text=(resultat.get('timing') or {}).get('first_text'),
        seconds_total=(resultat.get('timing') or {}).get('total'),
        place=place,
    )
    conversation.titre_auto(message)
    # `updated_at` porte l'ordre d'affichage de la liste des conversations : le toucher
    # explicitement, car créer des tours ne modifie pas le fil lui-même.
    conversation.save(update_fields=['updated_at'])


#: Messages rappelés au plus par ↑ dans une discussion (Fabien, 2026-12-25).
SENT_LIMIT = 100
#: Ce que les boutons d'une demande d'accord envoient (`wama-assistant-chat.js::offerApproval`).
APPROVAL_CLICKS = ('oui', 'non')


def sent_messages(conversation, limit: int = SENT_LIMIT) -> list:
    """Ce que l'utilisateur a ENVOYÉ dans cette discussion, du plus ancien au plus récent, tel qu'il
    l'avait tapé : `[{'text', 'files', 'at'}]` (`files` : les chemins joints ; `at` : millisecondes, la
    page y range ses envois restés sans réponse). Lu par ↑ / ↓ du chat (`wama-assistant-chat.js`). Une
    fin de tâche racontée au fil n'est pas un envoi, ni un clic sur Confirmer ou Annuler."""
    if conversation is None:
        return []
    from wama.common.services.assistant_engine import typed_message
    from wama.common.services.job_follow_ups import NOTICE_PREFIX
    rows = (conversation.turns.filter(role='user').exclude(content__startswith=NOTICE_PREFIX)
            .order_by('-created_at', '-pk').values_list('content', 'created_at'))
    sent = []
    for content, at in rows.iterator(chunk_size=limit):
        text, files = typed_message(content)
        if (text or files) and text not in APPROVAL_CLICKS:
            sent.append({'text': text, 'files': files, 'at': int(at.timestamp() * 1000)})
        if len(sent) == limit:                  # compté APRÈS le tri : les accords ne prennent pas la place
            break
    return sent[::-1]


def last_loaded_domain(conversation, limite: int = MAX_TOURS) -> str:
    """Domaine chargé au cours du fil (`charger_competence`, du plus récent au plus ancien), ou ''.

    Sert au domaine de DÉVELOPPEMENT (2026-09-22) : une fois la compétence dev chargée, les
    tours suivants du MÊME fil restent bridés aux modèles de niveau dev sans que la surface ait
    à le redire — le modèle a choisi une fois, le fil s'en souvient.

    ⚠⚠ MAIS LE SOUVENIR S'ARRÊTE QUAND LA CONVERSATION QUITTE LE CODE (2026-09-23, demande de
    Fabien). Sans cette sortie, le souvenir n'en était pas un : c'était un verrou. Cas mesuré —
    un `charger_competence('dev')` le 22/09 à 10:22 (question « Modification du code WAMA »,
    parfaitement légitime) bridait encore, LE LENDEMAIN, un « anonymise ma photo » : modèle de
    niveau dev (23 Go) tiré sur 3,6 Go libres, `DEV_QUALITY_INTENT=100` qui fait cesser le
    budget de borner, réflexion activée — et un tour si long que gunicorn rendait un 504.
    *Un état qu'aucun geste ne peut quitter n'est pas une mémoire, c'est un piège.*

    LE SIGNAL DE SORTIE EST DÉRIVÉ, pas listé : un outil de la TRIADE d'app (`add_` / `start_` /
    `get_*_status`) dit que l'utilisateur SE SERT de WAMA au lieu d'en écrire le code. On
    remonte donc le fil du plus récent au plus ancien et le premier des deux signaux rencontré
    l'emporte — une compétence rechargée reprend la main au tour suivant, sans rien redéclarer.
    """
    if conversation is None:
        return ''
    from wama.common.utils.assistant_skills import program_driven_by
    from wama.tool_api import tool_role

    for turn in conversation.turns.filter(role='assistant').order_by('-created_at', '-pk')[:limite]:
        for step in reversed(turn.tool_steps or []):
            tool = str((step or {}).get('tool') or '')
            if tool == 'charger_competence':
                return str(((step or {}).get('args') or {}).get('domaine') or '')
            # Un programme externe PILOTÉ dans le fil (2026-12-25) : son socle, chargé ou non ce jour-là.
            if driven := program_driven_by(tool):
                return driven.key
            if tool_role(tool) in ('add', 'start', 'status'):
                return ''
    return ''


#: Ce qu'un tour porte à la place d'un modèle quand AUCUN modèle n'a répondu : la fin d'une tâche
#: racontée par WAMA (`job_follow_ups.record`). Une surface le montre comme la source de la bulle,
#: jamais comme « le modèle en cours » (2026-11-12 : il restait affiché sous la zone de saisie).
NOTICE_SOURCE = 'notification WAMA'


def display_entries(conversation, limite: int = 60) -> list:
    """Les derniers tours du fil au format d'AFFICHAGE d'une surface : les étapes d'outils
    précèdent la réponse, comme au moment où elle a été reçue.

    [{'type': 'user'|'assistant'|'tool_steps', 'content'?, 'steps'?, 'model'?, 'notice'?}]
    `notice` : la bulle vient d'une notification de WAMA, pas d'un modèle (`NOTICE_SOURCE`).
    """
    if conversation is None:
        return []
    entries = []
    derniers = list(conversation.turns.order_by('-created_at', '-pk')[:limite])
    for t in reversed(derniers):
        if t.role == 'assistant' and t.tool_steps:
            entries.append({'type': 'tool_steps', 'steps': t.tool_steps})
        entry = {'type': t.role, 'content': t.content}
        if t.role == 'assistant' and t.model:
            entry['model'] = t.model
            if t.model == NOTICE_SOURCE:
                entry['notice'] = True
        entries.append(entry)
    return entries


# ── PLUSIEURS DISCUSSIONS (2026-12-04, `ROADMAP §19.5`, marche 1 : au web) ────────────────────
# Fabien : « un menu déroulant avec toutes les discussions d'un utilisateur et la possibilité
# d'entamer de nouvelles discussions ». Le store les tenait déjà ; le web écrivait toujours dans le
# fil à clé vide. Chaque LIEU retient le fil qui y est OUVERT, pour le compte : la même discussion
# s'ouvre à l'accueil, au volet et sur un autre appareil. Une discussion neuve n'est qu'une clé tant
# que rien n'y est dit : aucune ligne vide.

#: Clé de fil la plus longue que porte le modèle.
MAX_KEY = 255


def _open_setting(surface: str) -> str:
    return f'open_thread_{surface}'


def open_key(user, surface: str = 'web') -> str:
    """La clé du fil OUVERT de ce compte sur cette surface ('' = le fil d'origine)."""
    from wama.common.utils.user_settings import get_user_app_setting
    if not getattr(user, 'is_authenticated', False):
        return ''
    return str(get_user_app_setting(user, 'assistant', _open_setting(surface)) or '')[:MAX_KEY]


def remember_open(user, thread_key: str, surface: str = 'web') -> str:
    """Retient le fil ouvert — celui qu'on choisit, et celui où l'on vient d'écrire."""
    from wama.common.utils.user_settings import save_user_app_settings
    thread_key = (thread_key or '')[:MAX_KEY]
    if thread_key != open_key(user, surface):
        save_user_app_settings(user, 'assistant', {_open_setting(surface): thread_key})
    return thread_key


def title_of(user, thread_key: str = '', surface: str = 'web') -> str:
    found = find(user, surface, thread_key)
    return found.title if found is not None else ''


# ── Le tour EN COURS d'une discussion ─────────────────────────────────────────────────────────

#: Au-delà, un tour resté marqué « en cours » n'est plus attendu (serveur relancé en pleine réponse).
#: Ce n'est pas la durée permise d'un tour (`pending_actions.TURN_TTL_S`) : c'est ce qu'on laisse
#: l'écran attendre une réponse qui ne viendra peut-être pas.
RUNNING_TTL_S = 15 * 60
#: La LISTE des marques vit plus longtemps que leurs signes : c'est elle qui retrouve la question d'un
#: tour tué avec son serveur (`record_lost_turns`), quand la page revient après la relance.
MARKS_TTL_S = 24 * 3600


def _running_key(user, thread_key: str, surface: str) -> str:
    """Où se rangent les tours qui courent dans une discussion : au FIL que la clé désigne
    (`identity`), pas au lieu d'où l'on parle — comme l'accord en attente. Un fil du web repris en
    message privé a deux clés (la sienne, son numéro `#43`) : rangé par lieu, le tour de l'un
    n'était pas vu de l'autre, et le même concile pouvait y repartir (2026-12-26)."""
    surface, thread_key = identity(user, surface, thread_key)
    return f'assistant_running:{user.pk}:{surface}:{thread_key}'


def running_turns(user, thread_key: str = '', surface: str = 'web') -> list:
    """Les tours qui COURENT dans cette discussion, du plus ancien au plus récent — chacun
    `{'message', 'turn', 'started', 'doing', 'since', 'wave'}` (`doing` : ce qu'il fait en ce moment,
    dit par le moteur — `note_running` ; `wave` : un concile y tourne). Vide le plus souvent, un seul
    d'ordinaire ; deux quand un message est parti pendant une réponse (le serveur finit l'ancienne)."""
    return _marks(_running_key(user, thread_key, surface))


def _doing_key(turn: str) -> str:
    return f'assistant_doing:{turn}'


def _shown_key(turn: str) -> str:
    return f'assistant_shown:{turn}'


#: Pendant qu'un tour écrit, ce qu'il a déjà montré se range au plus à ce rythme (secondes).
SHOWN_EVERY_S = 0.5


def keep_shown(on_event):
    """L'écouteur d'un tour en flux, qui RETIENT ce qu'il montre : `{'said', 'steps'}` — le texte déjà
    écrit et les outils déjà joués. Rend `on_event` tel quel hors d'un tour marqué.

    Le fil n'est écrit qu'à la fin du tour, et ces fragments ne vivaient que dans la page qui les
    recevait : quittée après un premier message de l'assistant, la discussion rouverte n'en montrait
    plus que la question (Fabien, 2026-12-26). Rangé À PART du signe de vie (`_doing_key`), que les
    couloirs d'un concile réécrivent en même temps ; écrit au plus toutes les `SHOWN_EVERY_S` pendant
    que le modèle écrit, et à chaque autre événement (un outil, une phrase de progression) — ce qui
    le prolonge aussi pendant une longue attente. Jamais une raison d'échouer."""
    slot = _running.get()
    if not slot:
        return on_event
    shown, written = {'said': '', 'steps': []}, [float('-inf')]

    def listener(event):
        kind = event.get('type')
        if kind == 'delta':
            shown['said'] += event.get('text') or ''
        elif kind == 'step':
            shown['steps'].append(event.get('step'))
        if (shown['said'] or shown['steps']) and (
                kind != 'delta' or time.monotonic() - written[0] >= SHOWN_EVERY_S):
            written[0] = time.monotonic()
            try:
                from django.core.cache import cache
                cache.set(_shown_key(slot[1]), dict(shown), RUNNING_TTL_S)
            except Exception:
                logger.debug("[conversation] texte du tour en cours non rangé", exc_info=True)
        on_event(event)
    return listener


def shown_by(mark: dict) -> dict:
    """Ce qu'un tour qui court a DÉJÀ montré (`keep_shown`) : `{'said', 'steps'}`, vide s'il n'a encore
    rien écrit ou si sa surface ne lit pas le flux."""
    from django.core.cache import cache
    return cache.get(_shown_key(mark.get('turn'))) or {}


def _stored(key: str) -> list:
    """Les marques rangées sous `key` dont le tour donne encore SIGNE DE VIE, chacune avec ce signe
    (`(marque, signe)`). Le signe d'un tour est SA clé (`_doing_key`), posée à son départ, prolongée à
    chacune de ses phrases et retirée à sa fin : un tour tué sans sa fin (serveur relancé en pleine
    réponse) cesse d'être cru quand elle expire — jamais prolongé par les tours suivants de la
    discussion, qui réécrivent la liste (relecture à neuf du 2026-12-25 : sa marque vivait tant
    qu'on écrivait dans la discussion, et chaque tour s'entendait dire qu'un autre courait). La règle
    de `task_progress` : on ne croit « en cours » que ce qui donne encore signe de vie."""
    from django.core.cache import cache
    marks = cache.get(key) or []
    marks = list(marks) if isinstance(marks, list) else [marks]
    signs = [(mark, cache.get(_doing_key(mark.get('turn')))) for mark in marks]
    return [(mark, sign) for mark, sign in signs if sign and not _killed(mark)]


def _killed(mark) -> bool:
    """PREUVE que ce tour est mort avec son processus (serveur relancé en pleine réponse) : il tournait
    sur cette machine, dans un processus qui n'existe plus (`process_control.process_identity` : un numéro
    réattribué ne le fait pas revivre). Une autre machine, une marque sans identité, un processus qu'on ne
    sait pas lire (None) : on ne conclut pas — une vraie réponse arriverait après « elle s'est perdue ».
    Un autre espace de pid sous le même nom de machine est une distribution relancée : ses tours sont morts."""
    from wama.common.utils.process_control import process_identity
    born = mark.get('process')
    if not born or mark.get('host') != socket.gethostname():
        return False
    now = process_identity(mark.get('pid'))
    return now is not None and now != born


def _alive(mark) -> bool:
    """PREUVE que le processus de ce tour vit encore : celui de la marque, sur cette machine
    (`_killed`, lu dans l'autre sens). Une autre machine, une marque sans identité : pas de preuve."""
    from wama.common.utils.process_control import process_identity
    born = mark.get('process')
    return bool(born and mark.get('host') == socket.gethostname()
                and process_identity(mark.get('pid')) == born)


def _kept(key: str, without: str = '') -> list:
    """Les marques à réécrire : celles des tours vivants, et celles des tours tués dont la question
    reste à rendre au fil (`record_lost_turns`) — sauf celle du tour `without`.

    Vivant : son signe n'a pas expiré, OU son processus vit (`_alive`). Un tour muet plus longtemps
    que son signe (un seul appel de modèle de plus d'un quart d'heure) perdait sa marque dès qu'un
    autre tour de la discussion réécrivait la liste : à sa phrase suivante son signe revenait, pas
    sa marque — plus rien ne disait qu'il courait (2026-12-26). La marque gardée ne se MONTRE
    toujours que par son signe (`_stored`) : une marque que sa fin n'a pas su retirer reste muette."""
    from django.core.cache import cache
    marks = cache.get(key) or []
    marks = list(marks) if isinstance(marks, list) else [marks]
    return [mark for mark in marks if mark.get('turn') != without
            and (_killed(mark) or _alive(mark) or cache.get(_doing_key(mark.get('turn'))))]


#: Ce que le fil garde d'un tour tué avec son serveur : la question ne disparaît plus (Fabien, 2026-12-25 :
#: « je dois copier/coller mes précédents messages en cas d'erreur »).
LOST_TURN_NOTE = ("⚠ WAMA a été relancé pendant cette réponse : elle s'est perdue, et ce qu'elle avait "
                  "commencé a pu s'arrêter en route. Renvoyez le message pour la reprendre (↑ dans la "
                  "zone de saisie le rappelle).")


def record_lost_turns(user, thread_key: str = '', surface: str = 'web') -> int:
    """Écrit au fil les questions dont le tour est mort avec son serveur ; rend leur nombre. L'échange
    n'entre au fil qu'à la fin d'un tour (`record_exchange`, question et réponse ensemble) : un tour tué
    n'y laissait rien. Appelée quand la discussion se relit et quand un tour y commence."""
    from datetime import datetime, timezone

    from django.core.cache import cache
    key = _running_key(user, thread_key, surface)
    if not any(_killed(mark) for mark in _kept(key)):
        return 0
    written = 0
    with _one_writer(key):
        kept = _kept(key)
        lost = [mark for mark in kept if _killed(mark)]
        conversation = find(user, surface, thread_key) if lost else None
        for mark in lost if conversation is not None else ():       # effacée depuis : rien à rendre
            started = datetime.fromtimestamp(mark.get('started') or 0, tz=timezone.utc)
            if conversation.turns.filter(role='user', content=mark.get('message') or '',
                                         created_at__gte=started).exists():
                continue                        # tué APRÈS avoir écrit sa réponse
            record_exchange(conversation, mark.get('message') or '',
                            {'response': LOST_TURN_NOTE, 'model': NOTICE_SOURCE},
                            place=mark.get('place') or '')
            written += 1
        # Les marques ne partent qu'APRÈS l'écriture : une base qui tombe ici les laisse à la fois suivante.
        cache.set(key, [mark for mark in kept if mark not in lost], MARKS_TTL_S)
    return written


def _marks(key: str) -> list:
    """Les tours VIVANTS rangés sous `key`, chacun avec ce qu'il dit faire. Ce que le tour dit est
    rangé À PART, par tour (`_doing_key`) : les couloirs d'un concile l'écrivent en même temps, et
    réécrire la liste à chaque phrase aurait pu effacer la marque d'un tour qui démarre."""
    return [{**mark, **sign} for mark, sign in _stored(key)]


def _one_writer(key: str):
    """UNE écriture à la fois de la liste des marques d'une discussion : un tour qui s'ouvre pendant
    qu'un autre se ferme relisait la liste d'avant, et l'un effaçait la marque de l'autre. La règle
    commune d'une entrée de cache relue puis réécrite (`cache_entry.one_writer` : attente bornée —
    une seconde, un tour ne se bloque jamais pour sa marque —, verrou retiré par celui qui le tient,
    écriture sans lui dite au journal)."""
    from wama.common.utils.cache_entry import one_writer
    return one_writer(key, what="marques d'une discussion")


def running_message(user, thread_key: str = '', surface: str = 'web') -> str | None:
    """La question à laquelle l'assistant répond EN CE MOMENT dans cette discussion, sinon None —
    la plus récente quand deux tours y courent."""
    marks = running_turns(user, thread_key, surface)
    return marks[-1].get('message') if marks else None


#: Le tour en cours de CE fil d'exécution : `(clé de la marque, tour)` — ce que `note_running` met à
#: jour. Un fil lancé par le tour (les couloirs d'un concile) le reçoit par `running_slot`.
_running: ContextVar = ContextVar('wama_assistant_running', default=None)


@contextmanager
def turn_running(user, thread_key: str, message: str, surface: str = 'web', place: str = ''):
    """Le temps d'un tour, la discussion dit qu'il COURT (2026-12-04) : quittée ou rechargée en pleine
    réponse, la page y remontre la question et l'attente — le fil n'est écrit qu'à la fin du tour. Un
    serveur relancé laisse la marque expirer.

    Les tours d'une discussion s'y RANGENT (2026-12-25) : un message envoyé pendant une réponse lance
    un second tour, et le serveur finit le premier (`WAMA_LLM`, règle de la voix). La marque du
    second effaçait celle du premier, puis s'effaçait à sa fin : plus rien ne disait que la première
    réponse arrivait encore — elle ne se montrait qu'au rechargement. Chaque tour retire la SIENNE.

    Posée par le MOTEUR (`assistant_engine.conversation_turn`, le point commun à toutes les
    surfaces), jamais par une surface : Discord et l'API (fil tenu côté serveur) rangent leurs tours
    comme la page. Retirer la marque n'est jamais une raison de perdre la réponse : un cache qui
    tombe PENDANT le tour se dit au journal, la marque s'éteint d'elle-même (`_stored`)."""
    from django.core.cache import cache

    from wama.common.utils.process_control import process_identity
    key = _running_key(user, thread_key, surface)
    try:
        record_lost_turns(user, thread_key, surface)        # avant d'être lu par ce tour
    except Exception:
        logger.exception("[conversation] question d'un tour tué non rendue au fil")
    now = time.time()
    mark = {'message': message, 'turn': uuid.uuid4().hex, 'started': now,
            'place': place or surface, 'host': socket.gethostname(),
            'pid': os.getpid(), 'process': process_identity(os.getpid())}
    sign = _doing_key(mark['turn'])
    cache.set(sign, {'doing': '', 'since': now, 'wave': False}, RUNNING_TTL_S)
    with _one_writer(key):
        cache.set(key, [*_kept(key), mark], MARKS_TTL_S)
    token = _running.set((key, mark['turn']))
    try:
        yield
    finally:
        _running.reset(token)
        try:
            cache.delete(sign)          # plus de signe : `_stored` ne rend plus sa marque
            cache.delete(_shown_key(mark['turn']))
            with _one_writer(key):
                left = _kept(key, without=mark['turn'])
                if left:
                    cache.set(key, left, MARKS_TTL_S)
                else:
                    cache.delete(key)
        except Exception:
            logger.warning("[conversation] marque d'un tour non retirée", exc_info=True)


def running_slot():
    """Le repère du tour en cours, à passer à un fil d'exécution qu'il lance (`note_running(slot=)`)."""
    return _running.get()


def note_running(doing: str, *, wave: bool | None = None, slot=None) -> None:
    """Le tour dit CE QU'IL FAIT (« j'attends l'avis de trois agents », 2026-12-25) : lu par la page
    qui attend sa réponse et par le tour suivant de la même discussion (`other_turns`). Sans tour
    marqué (un test, une surface qui ne marque pas), rien. Jamais une raison d'échouer.

    Un tour qui parle reste MARQUÉ : son signe de vie est prolongé à chaque phrase (`RUNNING_TTL_S`
    — un concile de treize minutes approchait le quart d'heure au bout duquel il expire), le sien
    seul (`_stored`)."""
    slot = slot or _running.get()
    if not slot:
        return
    try:
        from django.core.cache import cache
        key, turn = slot
        said = cache.get(_doing_key(turn)) or {}
        cache.set(_doing_key(turn), {
            'doing': str(doing or '')[:300], 'since': time.time(),
            'wave': bool(said.get('wave')) if wave is None else bool(wave)}, RUNNING_TTL_S)
        cache.touch(key, MARKS_TTL_S)
    except Exception:
        pass


def other_turns(slot=None) -> list:
    """Les AUTRES tours qui courent dans la discussion du tour en cours — ceux qu'un message parti
    pendant leur réponse n'a pas arrêtés. Vide hors d'un tour marqué."""
    slot = slot or _running.get()
    if not slot:
        return []
    try:
        key, turn = slot
        return [mark for mark in _marks(key) if mark.get('turn') != turn]
    except Exception:
        return []


def claim_wave(doing: str, slot=None) -> list:
    """Le tour en cours PREND la vague de sa discussion : rend les vagues que d'AUTRES tours y
    tiennent — vide, la sienne est marquée (`wave`, et `doing` dit) ; sinon rien n'est écrit, et
    l'appelant refuse la sienne. Lire puis marquer se fait sous le verrou de la liste
    (`_one_writer`) : deux tours arrivés au même instant lisaient chacun « aucune vague en cours »
    avant que l'autre pose la sienne (2026-12-26). Hors d'un tour marqué, ou cache en panne : vide —
    la vague part, jamais une raison d'échouer."""
    slot = slot or _running.get()
    if not slot:
        return []
    try:
        with _one_writer(slot[0]):
            waves = [mark for mark in other_turns(slot) if mark.get('wave')]
            if not waves:
                note_running(doing, wave=True, slot=slot)
        return waves
    except Exception:
        logger.warning("[conversation] vague non rangée", exc_info=True)
        return []


def describe_running(mark: dict) -> str:
    """Un tour qui court, en une phrase — depuis quand, et ce qu'il fait s'il l'a dit."""
    from wama.common.utils.durations import format_elapsed
    waited = format_elapsed(time.time() - (mark.get('started') or time.time())) or "quelques secondes"
    said = f"depuis {waited}"
    doing = (mark.get('doing') or '').strip()
    return f"{said} — {doing}" if doing else said


#: Les gestes sur ses discussions : le menu du chat et l'outil de l'assistant, une seule fonction.
THREAD_ACTIONS = ('new', 'open', 'rename', 'delete')


def act_on_thread(user, action: str, thread_key: str = '', title: str = '',
                  surface: str = 'web') -> str:
    """Joue un geste sur une discussion de `user` et rend la clé du fil ensuite OUVERT.

    `new` ouvre une discussion vierge (l'ancienne est gardée) ; `open` y revient ; `rename` et `delete`
    ne changent pas le fil ouvert — supprimer celui-là le laisse ouvert et VIERGE, comme « Effacer ».
    Un fil né ailleurs se désigne par son numéro (`key_in`, marche 2).
    ValueError (phrase montrée) : geste inconnu, discussion qui n'est pas la sienne, titre vide."""
    if action not in THREAD_ACTIONS:
        raise ValueError(f"Geste inconnu : {action}")
    if action == 'new':
        return remember_open(user, uuid.uuid4().hex[:12], surface)
    current = open_key(user, surface)
    thread_key = (thread_key or '')[:MAX_KEY]
    mine = find(user, surface, thread_key)
    if mine is None and not (action == 'open' and thread_key in ('', current)):
        raise ValueError("Cette discussion n'existe plus.")
    if action == 'open':
        return remember_open(user, key_in(mine, surface, user) if mine is not None else thread_key, surface)
    if action == 'rename':
        rename(mine, title)
    else:
        clear_thread(user, surface=surface, thread_key=thread_key)
    return current


def rename(conversation, title: str) -> str:
    """Donne ce titre à la discussion — le menu du chat, l'assistant et la page des discussions
    (`user_discussions.rename`), un seul geste. ValueError (phrase montrée) : titre vide."""
    title = ' '.join((title or '').split())[:200]
    if not title:
        raise ValueError("Un titre est nécessaire.")
    # Sans toucher `updated_at` : renommer n'est pas parler.
    Conversation.objects.filter(pk=conversation.pk).update(title=title)
    return title


def clear(user, conversation_id: int) -> bool:
    """
    Supprime UN fil — uniquement l'un des SIENS.

    Le filtre porte sur `user` autant que sur l'identifiant : sans lui, un identifiant
    deviné suffirait à effacer la conversation de quelqu'un d'autre.
    """
    n, _ = Conversation.objects.filter(pk=conversation_id, user=user).delete()
    return n > 0


def clear_thread(user, surface: str = 'web', thread_key: str = '') -> bool:
    """
    Supprime le fil NOMMÉ `(user, surface, thread_key)` — le geste « Effacer » du chat web et
    « !oublier » d'un canal (2026-10-05), un seul domicile pour les deux.

    POURQUOI UN TEL GESTE : un fil dans lequel une fabrication est entrée la resservait au
    modèle à chaque tour (fil Discord n° 11, `WAMA_LLM.md` §2026-10-05). L'historique assaini
    rend la récidive improbable ; repartir d'un fil vierge reste le remède sûr, et il doit être
    à la portée de l'utilisateur, pas seulement d'un administrateur en base.
    ⚠ La trace part avec le fil : c'est ce que fait déjà « Effacer » côté web. Et ce qui attendait un
    accord sur ce fil (`pending_actions`) : un « oui » tapé ensuite exécuterait une action dont la
    demande a disparu de l'écran. Et la marque du tour en cours : sa question reviendrait au fil vidé.
    Un fil né ailleurs, repris ici par son numéro (marche 2), est celui qui part : c'est lui qui s'y
    affichait. Et il part par le RETRAIT de toute famille à auteur (`ownership.remove_row`,
    2026-12-23) : une discussion partagée clôt ses partages, et ceux qui la lisaient en sont prévenus.
    """
    from django.core.cache import cache

    from wama.common.manifests.ownership import remove_row
    from wama.common.services import pending_actions
    cache.delete(_running_key(user, thread_key or '', surface))
    pending_actions.forget(user, pending_actions.thread_of(*identity(user, surface, thread_key)))
    found = find(user, surface, thread_key)
    if found is None:
        return False
    forget_side_state(found)
    remove_row(user, found)
    return True


def forget_side_state(conversation):
    """Ce qui vit À CÔTÉ d'une discussion pour son auteur, dans chaque lieu où elle s'ouvre : l'accord
    qu'elle attendait (`pending_actions`) — un « oui » tapé ensuite exécuterait une demande disparue —
    et la marque d'un tour fini. Appelé avant son retrait, par qui que ce soit (son auteur, ou un
    administrateur depuis la page : relecteur neuf du 2026-12-23, l'accord de l'auteur survivait)."""
    from django.core.cache import cache

    from wama.common.services import pending_actions
    author = conversation.user
    for surface in discussion_surfaces():
        key = key_in(conversation, surface, author)
        cache.delete(_running_key(author, key, surface))
        pending_actions.forget(author, pending_actions.thread_of(*identity(author, surface, key)))
