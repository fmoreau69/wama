"""
L'ACCORD de l'utilisateur avant une action de l'assistant — le chantier 2 de `WAMA_HARNESS §9`
(« la marque d'ÉCRITURE, et l'approbation qu'elle déclenche »), décidé par Fabien le 2026-12-01 :
les DESTRUCTIONS et les écritures DURABLES attendent son accord ; sur un canal sans bouton, il
répond « oui » ou « non » (sur le web, deux boutons).

POURQUOI. Jusque-là, un geste « à confirmer » se jouait en deux appels du MODÈLE : le premier
recevait le refus `_unconfirmed`, le second repassait `confirm=true` — c'est le modèle qui
remplissait l'argument, pas l'utilisateur qui confirmait.

UNE PORTE, `gate` : tout outil demandé par un MODÈLE de l'assistant y passe — la boucle
(`assistant_engine.run_assistant_turn`, registre et relais de développement) et les outils que
Claude Code appelle par MCP quand c'est l'assistant qui l'a lancé (`TURN_HEADER`, posé par
`claude_code.wama_mcp_config`, lu par `mcp_server`). Elle retire `confirm` des arguments, garde
l'action d'un outil MARQUÉ (`tool_effect(approval=…, when=…)`), et celle d'un outil qui répond
lui-même « à confirmer » (`_unconfirmed`, marque `awaiting_confirmation`). Un client extérieur de
l'API ou du MCP n'y passe pas : il répond de l'accord de SON utilisateur.

LES TROIS TEMPS (refondus le 2026-12-03, relecture à neuf : un « oui » pouvait exécuter une action
que l'écran ne montrait pas) :
  1. GARDER — l'action va au BROUILLON du tour en cours (`in_turn`). Sans tour (API sans fil,
     tâche détachée, sous-agent) rien n'est gardé : c'est un refus, parce que personne ne pourrait
     répondre.
  2. ARMER — une fois la réponse du tour prête, `arm` range TOUTES les actions du tour sous un
     jeton, et la réponse les montre (`notice`). Un tour en échec, ou dépassé par un message plus
     récent, n'arme rien.
  3. RÉPONDRE — le message suivant prend le groupe (`take`), quoi qu'il dise : « oui » l'exécute en
     entier, « non » l'annule, toute autre demande l'annule et le dit. Un bouton porte le jeton de
     SON groupe : périmé, il n'exécute rien et n'annule rien.

LE MAGASIN : le cache (aucune migration — même parti que la progression des files), `TTL_S` pour
répondre, `KEPT_S` pour s'entendre dire qu'il est trop tard ; la prise est atomique (`cache.add`) : deux « oui » simultanés n'exécutent qu'une fois.
"""
from __future__ import annotations

import json
import logging
import re
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar

logger = logging.getLogger(__name__)

#: Durée de garde d'un groupe d'actions (secondes) : au-delà, « oui » ne l'exécute plus.
TTL_S = 15 * 60
#: Le groupe reste LISIBLE plus longtemps : un « oui » tardif s'entend dire qu'il arrive trop tard, au
#: lieu d'aller au modèle sans contexte (relecture du 2026-12-04).
KEPT_S = 24 * 3600
#: Un tour ne dure pas plus : son brouillon et sa marque de « dernier tour » s'effacent ensuite.
TURN_TTL_S = 2 * 3600
#: Actions gardées au plus dans un tour.
MAX_ACTIONS = 10
#: Les mots qui DÉCIDENT, et ceux qui peuvent les entourer. Listes FERMÉES : un seul autre mot
#: (« oui mais renomme-le ») et ce n'est plus une réponse, c'est une autre demande.
YES = frozenset({'oui', 'yes', 'ok', 'confirme', 'confirmer', 'valide', 'go', 'vas-y', "d'accord",
                 'dac'})
NO = frozenset({'non', 'no', 'annule', 'annuler', 'stop'})
POLITE = frozenset({'je', 'merci', 'stp', 'svp', 'bien', 'sûr'})
#: Longueur montrée d'UNE valeur d'argument ; au-delà, sa taille est dite.
VALUE_CHARS = 300
#: Outil EXTERNE (`mcp_external`) : ses arguments se montrent EN ENTIER — du code qui s'exécutera sur la
#: machine ne s'approuve pas sur ses 300 premiers caractères. Au-delà, l'appel est refusé, pas tronqué.
WHOLE_CHARS = 6000

#: Les avis que WAMA SEULE écrit. Un modèle qui les relit dans le fil les recopie (`without_notices`).
WAITING_MARK = '⏳ **En attente de votre accord**'
GRANTED_MARK = '✔ **Avec votre accord**'
FAILED_MARK = '⚠ **Accordé, mais refusé ou en échec**'
_COPIED_NOTICE = re.compile(r'^[> \t]*(?:' + '|'.join(
    re.escape(mark).replace(r'\*\*', r'\**') for mark in (WAITING_MARK, GRANTED_MARK, FAILED_MARK)) + ')',
    re.MULTILINE)
#: Ce que lit l'utilisateur quand le modèle n'a écrit QUE de tels avis, sans aucune action derrière.
NOTHING_BEHIND = ("_L'assistant a annoncé une action sans la préparer : rien n'attend votre accord et rien "
                  "n'a été fait. Reformulez votre demande._")

#: L'en-tête HTTP par lequel le MCP de WAMA sait qu'un client a été lancé par l'assistant, et pour
#: quel tour. Sa PRÉSENCE suffit à passer la porte ; une valeur `NO_TURN` n'a personne pour répondre.
TURN_HEADER = 'X-WAMA-Turn'
NO_TURN = 'none'

#: Le tour en cours dans ce fil d'exécution (`conversation_turn`), None hors d'un tour.
_turn: ContextVar = ContextVar('wama_assistant_turn', default=None)

#: Ce que lit le modèle quand personne ne peut donner l'accord.
NOBODY_TO_ASK = ("{what} : cette action demande l'accord de l'utilisateur, que cette session ne peut "
                 "pas recueillir. Rien n'a été fait : dis-le dans ta réponse, avec l'action voulue.")


def thread_of(surface: str, thread_key: str = '') -> str:
    """L'identité d'un fil pour le magasin — la même que celle du store (`surface`, `thread_key`)."""
    return f'{surface or "web"}:{thread_key or ""}'


def _group_key(user, thread: str) -> str:
    return f'assistant_pending:{user.pk}:{thread}'


def _latest_key(user, thread: str) -> str:
    return f'assistant_latest_turn:{user.pk}:{thread}'


def _draft_key(user, turn: str, slot: int) -> str:
    return f'assistant_draft:{user.pk}:{turn}:{slot}'


def _known(user) -> bool:
    return bool(getattr(user, 'is_authenticated', False))


# ── Le tour ──────────────────────────────────────────────────────────────────────────────────

def begin(user, thread: str) -> str | None:
    """Un message part sur ce fil : son tour devient le DERNIER — un tour plus ancien encore en
    train de répondre n'armera plus rien."""
    from django.core.cache import cache
    if not _known(user):
        return None
    turn = uuid.uuid4().hex
    cache.set(_latest_key(user, thread), turn, TURN_TTL_S)
    return turn


def forget(user, thread: str) -> None:
    """Le fil s'efface : ce qui y attendait un accord aussi, tour en cours compris."""
    take(user, thread)
    begin(user, thread)


@contextmanager
def in_turn(turn: str | None):
    """Le temps où les actions demandées par un modèle vont au brouillon de `turn` — jamais au-delà :
    un fil d'exécution du serveur sert ensuite une autre requête."""
    token = _turn.set(turn)
    try:
        yield
    finally:
        _turn.reset(token)


def current_turn() -> str | None:
    return _turn.get()


# ── 1. Garder ────────────────────────────────────────────────────────────────────────────────

def _without_confirm(args) -> dict:
    return {k: v for k, v in (args or {}).items() if k != 'confirm'}


def _shown(value) -> str:
    if isinstance(value, bool):
        return 'oui' if value else 'non'
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    text = ' '.join(text.split())
    return text if len(text) <= VALUE_CHARS else f"{text[:VALUE_CHARS]}… ({len(text)} caractères)"


def _computed(value) -> str:
    """Une valeur que l'OUTIL a calculée (`found`) : ce que WAMA dit de l'action — gardes touchées, tests,
    cible. Montrée en entier : coupée à `VALUE_CHARS`, l'explication d'une modification de code perdait
    ses avertissements dans 120 propositions sur 135 (huitième relecture à neuf, 2026-12-26)."""
    if isinstance(value, bool):
        return _shown(value)
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    text = ' '.join(text.split())
    return text if len(text) <= WHOLE_CHARS else f"{text[:WHOLE_CHARS]}… ({len(text)} caractères)"


def _whole(value) -> str:
    """Une valeur ENTIÈRE, lignes gardées : un bloc de code pour un texte de plusieurs lignes, dont la
    clôture dépasse toute suite d'accents graves du texte (il ne peut pas en sortir)."""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    if '\n' not in text:
        return text
    fence = '`' * max(3, 1 + max((len(run) for run in re.findall('`+', text)), default=0))
    return '\n'.join(['', *('  ' + line for line in (fence, *text.splitlines(), fence)), ''])


def summary_of(tool: str, args: dict, gesture: str = '', found: dict = None, show=None) -> str:
    """Ce que l'utilisateur APPROUVE, en une ligne : le geste, PUIS les arguments exacts qui seront
    exécutés. Le geste seul (« Désinstaller le modèle ») laissait au modèle le soin de nommer la
    cible — et sa phrase peut différer de ce qui part (relecture du 2026-12-03). `found` : la cible
    que l'outil a CALCULÉE (les comptes d'une unité, leur nombre), moins ce que disent les arguments."""
    args = args or {}
    told = {str(v) for v in args.values()}
    computed = {k: v for k, v in (found or {}).items() if str(v) not in told}
    target = ' · '.join(f"{k} : {(show or (_computed if k in computed else _shown))(v)}"
                        for k, v in {**args, **computed}.items() if v not in (None, '', [], {}))
    return f"{gesture or tool} — {target}" if target else (gesture or tool)


def hold(user, tool: str, args: dict, *, turn: str | None, relay: str = 'registry',
         gesture: str = '', found: dict = None, reads: bool = False) -> dict:
    """GARDE l'action au brouillon du tour, sans l'exécuter, et rend ce que le modèle lit. `relay` :
    'registry' (la porte `execute_tool`), 'dev' (la surface de développement) ou 'external' (un
    programme tiers, `mcp_external` : l'appel est montré en entier, ou refusé s'il est trop long). `reads` :
    l'accord demandé est celui de LIRE un élément verrouillé (`protected_reading`)."""
    from django.core.cache import cache

    from wama.common.services import protection_context

    summary = summary_of(tool, args, gesture, found, show=_whole if relay == 'external' else None)
    if relay == 'external' and len(summary) > WHOLE_CHARS:
        return {'error': f"{tool} : appel trop long pour être relu avant accord ({len(summary)} "
                         f"caractères, {WHOLE_CHARS} au plus). Rien n'a été fait : découpe-le."}
    if not _known(user) or not turn or turn == NO_TURN:
        return {'error': NOBODY_TO_ASK.format(what=summary)}
    action = {'tool': tool, 'args': dict(args or {}), 'relay': relay, 'summary': summary,
              'reader': protection_context.reader(), 'reads': reads}
    for slot in range(MAX_ACTIONS):
        if cache.get(_draft_key(user, turn, slot)) == action:
            break                                   # le même appel refait dans le tour : une action
        if cache.add(_draft_key(user, turn, slot), action, TURN_TTL_S):
            break
    else:
        return {'error': f"{summary} : déjà {MAX_ACTIONS} actions en attente d'accord dans ce tour. "
                         "Celle-ci n'est pas gardée."}
    return {'awaiting_user_approval': True, 'action': summary,
            'next_step': ("NOT done yet: WAMA shows this action under your answer and runs it only "
                          "if the user answers « oui ». Do not call the tool again, do not pass "
                          "`confirm`, and do not claim it is done. If other actions are needed for "
                          "the same request, call them now: one « oui » covers them all.")}


def gate(user, tool: str, args, run, *, turn: str | None, relay: str = 'registry') -> dict:
    """LA porte d'un outil demandé par un modèle de l'assistant : `run(args)` l'exécute, sauf s'il
    lui faut l'accord de l'utilisateur — l'action est alors gardée. Les deux façons de le dire :
    la MARQUE de l'outil, pour ceux qui n'ont pas de `confirm` ; le refus `_unconfirmed`, pour
    ceux qui savent quand il leur en faut un (parfois selon leurs arguments)."""
    if relay == 'external':
        # Les arguments partent tels quels : `confirm` n'a pas de sens particulier chez un tiers.
        # Le mode auto (2026-12-25) : l'accord se juge sur l'APPEL, arguments compris (`approval_reasons`),
        # et l'action gardée dit POURQUOI elle attend (« touche .remove ») — un compte sans droit n'attend
        # rien, `call_tool` le refuse en le disant.
        from wama.common.services import mcp_external
        reasons = mcp_external.approval_reasons(user, tool, args) if mcp_external.allowed(user) else []
        if reasons:
            return hold(user, tool, dict(args or {}), turn=turn, relay=relay,
                        gesture=f"{tool} (accord demandé : {'; '.join(reasons)})")
        return run(dict(args or {}))
    args = _without_confirm(args)
    if relay == 'registry':
        from wama.accounts.permissions import tool_accessible
        from wama.tool_api import TOOL_REGISTRY, effect_of, held_args, takes_confirm
        # Un outil que le compte ne peut pas appeler n'attend aucun accord : la porte commune le
        # refuse tout de suite, en disant pourquoi.
        if not takes_confirm(TOOL_REGISTRY.get(tool)) and tool_accessible(user, tool):
            held = held_args(tool, args, user)
            if held is not None:
                return hold(user, tool, held, turn=turn, relay=relay,
                            gesture=(effect_of(tool) or {}).get('gesture') or '')
    result = run(args)
    if isinstance(result, dict) and result.get('awaiting_confirmation'):
        found = {k: v for k, v in result.items()
                 if k not in ('error', 'awaiting_confirmation', 'gesture', 'reads_protected')}
        return hold(user, tool, args, turn=turn, relay=relay, gesture=result.get('gesture') or '',
                    found=found, reads=bool(result.get('reads_protected')))
    return result


# ── 2. Armer ─────────────────────────────────────────────────────────────────────────────────

def _draft(user, turn: str) -> list:
    from django.core.cache import cache
    actions = []
    for slot in range(MAX_ACTIONS):
        action = cache.get(_draft_key(user, turn, slot))
        if action is None:
            break
        actions.append(action)
        cache.delete(_draft_key(user, turn, slot))
    return actions


def arm(user, thread: str, turn: str | None) -> dict | None:
    """Range les actions du tour sous UN jeton, en attente de la réponse de l'utilisateur ; None
    quand le tour n'en a gardé aucune. Un tour DÉPASSÉ (un message plus récent est parti) n'arme
    rien et le dit (`overtaken`) : son avis arriverait après une autre conversation."""
    from django.core.cache import cache
    if not turn or not _known(user):
        return None
    actions = _draft(user, turn)
    if not actions:
        return None
    if cache.get(_latest_key(user, thread)) != turn:
        return {'overtaken': True, 'actions': actions}
    group = {'token': uuid.uuid4().hex, 'actions': actions, 'at': time.time()}
    cache.set(_group_key(user, thread), group, KEPT_S)
    return group


def drop_draft(user, turn: str | None) -> None:
    """Un tour en échec : son avis ne s'affichera pas, ses actions ne s'arment pas."""
    if turn and _known(user):
        _draft(user, turn)


def _brief(action: str) -> str:
    """L'action NOMMÉE : son explication entière vient d'être lue dans la question (essai du 2026-12-26 :
    tout le texte revenait au-dessus de la réponse). Un bloc de code s'arrête AVANT sa clôture : coupé
    dedans, il laissait la suite du fil en code."""
    kept = re.split(r'\s*`{3,}', action, maxsplit=1)[0][:VALUE_CHARS].rstrip()
    return action if kept == action.rstrip() else f'{kept}…'


def _lines(actions) -> str:
    return '\n'.join(f"- {a['summary']}" for a in actions)


def _named(actions) -> str:
    """`_lines`, chaque action seulement nommée."""
    return '\n'.join(f"- {_brief(a['summary'])}" for a in actions)


def notice(group: dict) -> str:
    """Ce que la réponse DIT des actions gardées, quoi qu'ait écrit le modèle — un contrôle, comme
    l'avis des refus (`assistant_engine._refusals_notice`), jamais une consigne."""
    if group.get('overtaken'):
        return ("_Non exécuté (vous aviez envoyé un autre message entre-temps) :_\n"
                + _lines(group['actions']))
    return (f"{WAITING_MARK} — rien n'est fait tant que vous n'avez pas répondu "
            f"« oui » dans les {TTL_S // 60} minutes (« non » ou toute autre demande l'annule) :\n"
            f"{_lines(group['actions'])}")


def without_notices(text: str) -> str:
    """Le texte du MODÈLE sans les avis qu'il recopie du fil (Blender, 2026-12-24 : la demande d'accord
    s'affichait deux fois). Un avis recopié peut aussi mentir — un accord demandé que rien n'attend, une
    action dite faite : seule WAMA les écrit. Part avec l'avis ce qui le compose (liste, lignes en
    retrait, bloc de code) ; la phrase suivante reste."""
    if not _COPIED_NOTICE.search(text or ''):
        return text or ''
    kept, inside, fence = [], False, ''
    for line in text.splitlines():
        bare = line.strip()
        if not fence and _COPIED_NOTICE.match(line):
            inside = True
            continue
        if inside:
            ticks = re.match('`{3,}', bare)
            if fence:
                if ticks and bare == ticks.group() and len(bare) >= len(fence):
                    fence = ''
                continue
            if ticks:
                fence = ticks.group()
                continue
            if not bare or line[0].isspace() or bare.startswith(('- ', '* ')):
                continue
            inside = False
        kept.append(line)
    return '\n'.join(kept).strip()


def public(group: dict | None) -> dict | None:
    """Ce que la surface reçoit pour ses boutons : le jeton du groupe et les actions montrées."""
    if not group or group.get('overtaken'):
        return None
    return {'token': group['token'], 'actions': [a['summary'] for a in group['actions']]}


# ── 3. Répondre ──────────────────────────────────────────────────────────────────────────────

def decision(message: str) -> str | None:
    """'yes', 'no', ou None. Chaque mot doit être de la liste FERMÉE, à la casse et à la ponctuation
    près (« Oui, vas-y. », la forme que rend la dictée) ; rien n'est deviné."""
    text = (message or '').casefold().replace('’', "'").replace('vas y', 'vas-y')
    words = re.sub(r'[.,;:!?…]+', ' ', text).split()
    said = [w for w in words if w not in POLITE]
    if said and all(w in YES for w in said):
        return 'yes'
    if said and all(w in NO for w in said):
        return 'no'
    return None


def waiting(user, thread: str) -> dict | None:
    """Le groupe en attente sur ce fil, encore valable, ou None — sans le prendre."""
    from django.core.cache import cache
    if not _known(user):
        return None
    group = cache.get(_group_key(user, thread))
    if not group or time.time() - group.get('at', 0) > TTL_S:
        return None
    return group


def expired(user, thread: str) -> dict | None:
    """Le groupe resté SANS réponse au-delà de `TTL_S`, retiré du magasin, ou None."""
    from django.core.cache import cache
    group = cache.get(_group_key(user, thread)) if _known(user) else None
    if not group or time.time() - group.get('at', 0) <= TTL_S:
        return None
    cache.delete(_group_key(user, thread))
    return group


def late_note(group: dict) -> str:
    return (f"_Trop tard : votre accord était attendu dans les {TTL_S // 60} minutes. Rien n'a été fait ; "
            f"redemandez-le si vous le voulez toujours :_\n{_named(group['actions'])}")


def stale_button(token: str) -> str:
    """Ce que lit l'utilisateur d'un bouton qui ne vaut plus. Une demande DÉJÀ RÉPONDUE (un autre
    onglet, un message) a pu être exécutée : « rien n'a été exécuté » y serait faux."""
    from django.core.cache import cache
    if cache.get(f'assistant_answered:{token}'):
        return ("Cette demande d'accord n'est plus en attente, elle a déjà reçu une réponse : ce clic "
                "n'a rien ajouté. Le fil dit ce qui a été fait ou annulé.")
    return "Cette demande d'accord n'est plus en attente : rien n'a été exécuté."


def take(user, thread: str) -> dict | None:
    """PREND le groupe en attente : il ne servira plus, quoi que dise le message. Une seule prise
    réussit (`cache.add` sur son jeton), deux réponses simultanées n'exécutent donc qu'une fois."""
    from django.core.cache import cache
    group = waiting(user, thread)
    if group is None or not cache.add(f"assistant_answered:{group['token']}", 1, KEPT_S):
        return None
    cache.delete(_group_key(user, thread))
    return group


def run_group(user, group: dict) -> list:
    """Exécute les actions ACCORDÉES, dans l'ordre, par la même porte que la boucle (droits
    revérifiés) et avec les arguments MONTRÉS ; rend leurs étapes pour la trace."""
    return [_run(user, action) for action in group['actions']]


def _run(user, action: dict) -> dict:
    """Son résultat ira au modèle qui l'a demandée : ce que celui-ci peut en lire vaut encore ici, et l'accord
    donné pour LIRE un élément verrouillé ne vaut que pour cette lecture."""
    from contextlib import nullcontext

    from wama.common.services import protection_context
    with (protection_context.reading_as(action.get('reader') or ''),
          protection_context.agreed() if action.get('reads') else nullcontext()):
        return _executed(user, action)


def _executed(user, action: dict) -> dict:
    from wama.common.services import tool_trace

    tool, args = action['tool'], dict(action['args'])
    started = time.monotonic()
    try:
        if action.get('relay') == 'dev':
            from wama.common.services import mcp_client
            result = mcp_client.call_dev_tool(user, tool, {**args, 'confirm': True})
        elif action.get('relay') == 'external':
            from wama.common.services import mcp_external
            result = mcp_external.call_tool(user, tool, args, approved=True)
        else:
            from wama.tool_api import TOOL_REGISTRY, execute_tool, takes_confirm
            if takes_confirm(TOOL_REGISTRY.get(tool)):
                args['confirm'] = True
            result = execute_tool(tool, args, user, model_call=True)
    except Exception as exc:
        logger.exception("[pending] %s impossible", tool)
        result = {'error': f"{tool} impossible : {exc}"}
    return tool_trace.step(tool, args, result, started=started, approved=True,
                           action=action['summary'])


def report(steps: list) -> str:
    """Ce qui a été demandé AVEC l'accord, par la trace : l'échec est un échec, et rien ici ne dit
    « fait » — une installation ou une tâche de fond n'est que lancée à cet instant."""
    from wama.common.services import tool_trace
    lines = []
    for step in steps:
        error = tool_trace.result_error(step.get('result'))
        action = _brief(step['action'])
        lines.append(f"{FAILED_MARK} : {action} — {error}" if error else f"{GRANTED_MARK} : {action}")
    return '\n'.join(lines)


def cancelled_note(group: dict) -> str:
    return f"_Annulé, rien n'a été fait :_\n{_named(group['actions'])}"


#: Dit au MODÈLE, à la suite du message de l'utilisateur.
GRANTED_PROMPT = (
    "[WAMA] The user agreed and WAMA has just run the action(s) above, with the results shown. "
    "WAMA already tells the user what was granted: do not repeat it. Say what the results mean — a "
    "started background task is STARTED, not finished —, then go on with what you had announced if "
    "a step is left. Do not run these actions again.")
CANCELLED_PROMPT = (
    "[WAMA] The action(s) that were waiting for the user's agreement are CANCELLED and were NOT run, "
    "because this message is not a plain « oui »:\n{actions}\nIf the message still asks for them, "
    "possibly changed, call the tool again.")
