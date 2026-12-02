"""
L'ACCORD de l'utilisateur avant une action de l'assistant — le chantier 2 de `WAMA_HARNESS §9`
(« la marque d'ÉCRITURE, et l'approbation qu'elle déclenche »), décidé par Fabien le 2026-12-01 :
les DESTRUCTIONS et les écritures DURABLES attendent son accord ; sur un canal sans bouton, il
répond « oui » ou « non » (sur le web, deux boutons qui envoient ces mots).

POURQUOI. Jusque-là, un geste « à confirmer » se jouait en deux appels du MODÈLE : le premier
recevait le refus `_unconfirmed`, le second repassait `confirm=true` — c'est le modèle qui
remplissait l'argument, pas l'utilisateur qui confirmait (`WAMA_HARNESS §9`, chantier 2 :
« `clear_my_queue(confirm)` n'est pas une approbation »).

CE QUE FAIT LA BOUCLE (`assistant_engine.run_assistant_turn`) :
  - elle retire `confirm` des arguments du modèle — il ne peut plus approuver lui-même ;
  - un outil MARQUÉ (`tool_effect(..., approval=True)`, toute destruction par défaut) n'est pas
    exécuté : l'action est GARDÉE ici ;
  - un outil qui répond lui-même « à confirmer » (`_unconfirmed`, marque `awaiting_confirmation`
    — sa règle propre, parfois conditionnelle : `free_memory(action='gc')` n'en demande pas) est
    gardé de même.
Le modèle reçoit `awaiting_user_approval` : il dit l'action en une phrase et demande « oui » ou
« non ». La réponse suivante de l'utilisateur, lue par `conversation_turn` AVANT le modèle :
« oui » exécute l'action gardée (avec `confirm=True` pour l'outil qui le prend), « non » l'annule,
TOUTE AUTRE demande l'annule aussi et suit son cours.

LE MAGASIN : une action par compte et par fil, dans le cache (aucune migration — même parti que la
progression des files), `TTL_S` au plus ; un jeton à usage unique ; reprise impossible par un
autre compte (la clé porte le compte). Rien n'est gardé pour un compte anonyme.
"""
from __future__ import annotations

import json
import logging
import re
import time
import unicodedata
import uuid

logger = logging.getLogger(__name__)

#: Durée de garde d'une action en attente (secondes) : au-delà, « oui » ne l'exécute plus.
TTL_S = 15 * 60
#: Les réponses qui DÉCIDENT — listes fermées, rien d'autre n'est lu comme un accord.
YES = frozenset({'oui', 'yes', 'ok', 'confirme', 'confirmer', 'je confirme', "d'accord", 'dac',
                 'vas-y', 'go', 'valide', 'oui confirme', 'oui vas-y'})
NO = frozenset({'non', 'no', 'annule', 'annuler', 'stop', 'non merci'})
#: Longueur gardée du résumé d'une action (ce que la surface affiche au-dessus des boutons).
SUMMARY_CHARS = 300


def _key(user, thread: str) -> str:
    return f'assistant_pending:{user.pk}:{thread}'


def thread_of(surface: str, thread_key: str = '') -> str:
    """L'identité d'un fil pour le magasin — la même que celle du store (`surface`, `thread_key`)."""
    return f'{surface or "web"}:{thread_key or ""}'


def decision(message: str) -> str | None:
    """'yes', 'no', ou None — la réponse de l'utilisateur lue dans une liste FERMÉE, à la casse,
    aux accents et à la ponctuation de fin près. Rien n'est deviné : « oui mais… » n'en est pas une."""
    text = unicodedata.normalize('NFC', ' '.join((message or '').split())).casefold()
    text = re.sub(r'[\s.!?…]+$', '', text).replace('’', "'")
    if text in YES:
        return 'yes'
    if text in NO:
        return 'no'
    return None


def summary_of(tool: str, args: dict, refusal: dict | None = None) -> str:
    """Ce que l'action FERAIT, en une ligne : le geste que l'outil a nommé dans son refus
    (`_unconfirmed` : « Supprimer le pipeline #3… ») ; sinon l'outil et ses arguments."""
    said = str((refusal or {}).get('error') or '').split(' : geste à confirmer')[0].strip()
    if said:
        return said[:SUMMARY_CHARS]
    shown = json.dumps(args or {}, ensure_ascii=False, default=str)
    return f"{tool}({shown})"[:SUMMARY_CHARS]


def hold(user, thread: str, tool: str, args: dict, *, relay: str = 'registry',
         refusal: dict | None = None) -> dict:
    """GARDE l'action, sans l'exécuter, et rend le résultat d'outil que le modèle lit. `relay` :
    'registry' (la porte `execute_tool`) ou 'dev' (la surface de développement)."""
    from django.core.cache import cache

    if not getattr(user, 'is_authenticated', False):
        return {'error': "Action à confirmer : réservée aux utilisateurs identifiés."}
    action = {'token': uuid.uuid4().hex, 'tool': tool, 'args': dict(args or {}), 'relay': relay,
              'summary': summary_of(tool, args, refusal), 'at': time.time()}
    cache.set(_key(user, thread), action, TTL_S)
    return {'awaiting_user_approval': True, 'action': action['summary'],
            'token': action['token'],
            'next_step': ("NOT done yet: this action waits for the user's agreement. Say in one "
                          "sentence what it will do, then ask the user to answer « oui » or « non ». "
                          "Do not call the tool again and do not claim it is done.")}


def pending(user, thread: str) -> dict | None:
    """L'action gardée de ce fil, encore valable, ou None."""
    from django.core.cache import cache

    if not getattr(user, 'is_authenticated', False):
        return None
    action = cache.get(_key(user, thread))
    if not action or time.time() - action.get('at', 0) > TTL_S:
        return None
    return action


def drop(user, thread: str) -> None:
    from django.core.cache import cache
    if getattr(user, 'is_authenticated', False):
        cache.delete(_key(user, thread))


def answer(user, thread: str, message: str) -> dict | None:
    """La réponse de l'utilisateur à l'action gardée de ce fil, AVANT le modèle :
      - aucune action gardée → None (le tour suit son cours) ;
      - « oui » → l'action est exécutée, le tour rend `{response, tool_steps}` ;
      - « non » → annulée, le tour le dit ;
      - toute autre demande → l'action est annulée en silence, None (le tour suit son cours).
    Le jeton est consommé dans tous les cas : un second « oui » n'exécute rien."""
    action = pending(user, thread)
    if action is None:
        return None
    drop(user, thread)
    said = decision(message)
    if said is None:
        logger.info("[pending] action %s annulée par une autre demande", action['tool'])
        return None
    if said == 'no':
        return {'success': True, 'response': f"Annulé : {action['summary']}.", 'tool_steps': [],
                'approval': {'decision': 'no', 'action': action['summary']}}
    return _run(user, action)


def _run(user, action: dict) -> dict:
    """Exécute l'action ACCORDÉE, par la même porte que la boucle, et rend le tour qui le dit."""
    from wama.common.services import tool_trace

    tool, args = action['tool'], dict(action['args'])
    started = time.monotonic()
    try:
        if action.get('relay') == 'dev':
            from wama.common.services import mcp_client
            result = mcp_client.call_dev_tool(user, tool, {**args, 'confirm': True})
        else:
            from wama.tool_api import TOOL_REGISTRY, execute_tool, takes_confirm
            if takes_confirm(TOOL_REGISTRY.get(tool)):
                args['confirm'] = True
            result = execute_tool(tool, args, user, model_call=True)
    except Exception as exc:
        logger.exception("[pending] %s impossible", tool)
        result = {'error': f"{tool} impossible : {exc}"}
    step = tool_trace.step(tool, args, result, started=started, approved=True)
    error = tool_trace.result_error(result)
    response = (f"⚠ Accordé, mais l'action a échoué : {error}" if error
                else f"Fait : {action['summary']}.")
    return {'success': True, 'response': response, 'tool_steps': [step],
            'approval': {'decision': 'yes', 'action': action['summary'], 'ok': not error}}
