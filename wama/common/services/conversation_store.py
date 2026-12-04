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
import uuid
from contextlib import contextmanager

from django.db import transaction

from wama.common.models import Conversation, ConversationTurn

logger = logging.getLogger(__name__)

#: Tours renvoyés au moteur par défaut (10 échanges). Le moteur retronque de son côté ;
#: cette borne-ci évite de charger un fil entier depuis la base à chaque message.
MAX_TOURS = 20


def thread(user, surface: str = 'web', thread_key: str = '') -> Conversation:
    """Le fil de cet utilisateur pour cette surface — créé au besoin."""
    conversation, _ = Conversation.objects.get_or_create(
        user=user, surface=surface, thread_key=(thread_key or '')[:255])
    return conversation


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
def record_exchange(conversation, message: str, resultat: dict) -> None:
    """
    Enregistre le tour utilisateur ET la réponse de l'assistant, en une transaction.

    Les deux ensemble, jamais séparément : un fil où la question est enregistrée mais pas
    la réponse (ou l'inverse) désaligne tout l'historique servi ensuite au modèle.

    Best-effort côté appelant : si le store est indisponible, la conversation doit
    continuer — l'assistant qui répond compte plus que la trace de sa réponse.
    """
    if conversation is None:
        return

    ConversationTurn.objects.create(
        conversation=conversation, role='user', content=message or '')
    ConversationTurn.objects.create(
        conversation=conversation, role='assistant',
        content=resultat.get('response', '') or '',
        tool_steps=resultat.get('tool_steps') or [],
        model=(resultat.get('model') or '')[:120],
        # Durées mesurées par `conversation_turn` — absentes d'un résultat venu d'ailleurs.
        seconds_to_first_text=(resultat.get('timing') or {}).get('first_text'),
        seconds_total=(resultat.get('timing') or {}).get('total'),
    )
    conversation.titre_auto(message)
    # `updated_at` porte l'ordre d'affichage de la liste des conversations : le toucher
    # explicitement, car créer des tours ne modifie pas le fil lui-même.
    conversation.save(update_fields=['updated_at'])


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
    from wama.tool_api import tool_role

    for turn in conversation.turns.filter(role='assistant').order_by('-created_at', '-pk')[:limite]:
        for step in reversed(turn.tool_steps or []):
            tool = str((step or {}).get('tool') or '')
            if tool == 'charger_competence':
                return str(((step or {}).get('args') or {}).get('domaine') or '')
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


def conversations_of(user, limite: int | None = 50, surface: str = '') -> list:
    """Fils d'un utilisateur, le plus récemment actif d'abord (liste d'UI) — ceux d'une surface si elle
    est nommée ; `limite=None` : tous. Un fil sans titre n'a encore reçu aucun message : il ne se liste pas."""
    threads = Conversation.objects.filter(user=user).exclude(title='')
    return list((threads.filter(surface=surface) if surface else threads)[:limite])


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
    return (Conversation.objects.filter(user=user, surface=surface, thread_key=thread_key)
            .values_list('title', flat=True).first() or '')


# ── Le tour EN COURS d'une discussion ─────────────────────────────────────────────────────────

#: Au-delà, un tour resté marqué « en cours » n'est plus attendu (serveur relancé en pleine réponse).
#: Ce n'est pas la durée permise d'un tour (`pending_actions.TURN_TTL_S`) : c'est ce qu'on laisse
#: l'écran attendre une réponse qui ne viendra peut-être pas.
RUNNING_TTL_S = 15 * 60


def _running_key(user, thread_key: str, surface: str) -> str:
    return f'assistant_running:{user.pk}:{surface}:{thread_key}'


def running_message(user, thread_key: str = '', surface: str = 'web') -> str | None:
    """La question à laquelle l'assistant répond EN CE MOMENT dans cette discussion, sinon None."""
    from django.core.cache import cache
    return (cache.get(_running_key(user, thread_key, surface)) or {}).get('message')


@contextmanager
def turn_running(user, thread_key: str, message: str, surface: str = 'web'):
    """Le temps d'un tour, la discussion dit qu'il COURT (2026-12-04) : quittée ou rechargée en pleine
    réponse, la page y remontre la question et l'attente — le fil n'est écrit qu'à la fin du tour. Un
    tour qui en remplace un autre garde sa marque ; un serveur relancé la laisse expirer."""
    from django.core.cache import cache
    key = _running_key(user, thread_key, surface)
    mark = {'message': message, 'turn': uuid.uuid4().hex}
    cache.set(key, mark, RUNNING_TTL_S)
    try:
        yield
    finally:
        if (cache.get(key) or {}).get('turn') == mark['turn']:
            cache.delete(key)


#: Les gestes sur ses discussions : le menu du chat et l'outil de l'assistant, une seule fonction.
THREAD_ACTIONS = ('new', 'open', 'rename', 'delete')


def act_on_thread(user, action: str, thread_key: str = '', title: str = '',
                  surface: str = 'web') -> str:
    """Joue un geste sur une discussion de `user` et rend la clé du fil ensuite OUVERT.

    `new` ouvre une discussion vierge (l'ancienne est gardée) ; `open` y revient ; `rename` et `delete`
    ne changent pas le fil ouvert — supprimer celui-là le laisse ouvert et VIERGE, comme « Effacer ».
    ValueError (phrase montrée) : geste inconnu, discussion qui n'est pas la sienne, titre vide."""
    if action not in THREAD_ACTIONS:
        raise ValueError(f"Geste inconnu : {action}")
    if action == 'new':
        return remember_open(user, uuid.uuid4().hex[:12], surface)
    current = open_key(user, surface)
    thread_key = (thread_key or '')[:MAX_KEY]
    mine = Conversation.objects.filter(user=user, surface=surface, thread_key=thread_key)
    if not mine.exists() and not (action == 'open' and thread_key in ('', current)):
        raise ValueError("Cette discussion n'existe plus.")
    if action == 'open':
        return remember_open(user, thread_key, surface)
    if action == 'rename':
        title = ' '.join((title or '').split())[:200]
        if not title:
            raise ValueError("Un titre est nécessaire.")
        mine.update(title=title)            # sans toucher `updated_at` : renommer n'est pas parler
    else:
        clear_thread(user, surface=surface, thread_key=thread_key)
    return current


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
    """
    from django.core.cache import cache

    from wama.common.services import pending_actions
    cache.delete(_running_key(user, thread_key or '', surface))
    pending_actions.forget(user, pending_actions.thread_of(surface, thread_key))
    n, _ = Conversation.objects.filter(
        user=user, surface=surface, thread_key=(thread_key or '')[:255]).delete()
    return n > 0
