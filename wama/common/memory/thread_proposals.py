"""
Propositions de SOUVENIRS à la fin d'un échange (`WAMA_HARNESS §9`, E2 — décision de Fabien du
2026-12-01 : « si ce n'est pas trop énervant à l'usage et pas trop sollicitant »).

Un NOUVEAU producteur, pas une redite : `remember_fact` écrit ce que l'utilisateur DEMANDE de
retenir, `store.merge` fusionne des souvenirs qui existent déjà. Ici, une fois l'échange retombé
(`IDLE`), le modèle de conversation DU COMPTE relit ce qui vient d'être dit et propose au plus
`MAX_PROPOSALS` faits durables — souvent aucun. Ce qui est discret par construction :
  - rien dans le fil, aucune question : les propositions arrivent dans « Mes souvenirs », section
    « À valider », comme celles de `remember_fact` (la file du compte, `store.review_queue`) ;
  - la gouvernance de `WAMA_MEMORY §6` sans exception : provenance `assistant`, NON approuvé donc
    invisible au rappel, privé, `embed=False` (§5bis) — c'est le propriétaire qui valide (E1) ;
  - un réglage du compte la coupe (`assistant.memory_proposals`, schéma de l'assistant) ;
  - un compte de test ne déclenche rien (`accounts.permissions.account_kind`).

QUAND : une passe périodique (`common.propose_thread_memories`, toutes les `IDLE`) prend les SÉANCES
retombées — un tour que rien n'a suivi pendant `IDLE`, même si le fil a repris depuis (2026-12-03 :
jugée au dernier tour du FIL, une séance reprise entre 30 et 60 min plus tard n'était jamais relue —
20 silences réels sur 105) — DEPUIS la dernière séance relue (`read_through`). Ce repère remplace une
fenêtre d'horloge (2026-12-04) : une passe en retard ou expirée derrière un long traitement, WAMA
arrêté, ou plus de séances que le plafond d'une passe, et des séances étaient perdues ou relues deux
fois. Ce qu'elle relit : la séance seule, donc un fil repris des jours plus tard n'est pas relu en
entier.
"""
from __future__ import annotations

import json
import logging
from datetime import timedelta

logger = logging.getLogger(__name__)

#: Un échange est « retombé » après ce silence ; c'est aussi la période de la passe.
IDLE = timedelta(minutes=30)
#: Au plus — et zéro est la réponse normale.
MAX_PROPOSALS = 3
#: Ce que le modèle relit de la séance : les derniers tours, chacun borné, le tout borné.
MAX_TURNS = 20
TURN_CHARS = 1500
SESSION_CHARS = 12000
#: Souvenirs déjà connus montrés au modèle, pour qu'il ne les repropose pas — les REJETÉS compris.
KNOWN_SHOWN = 40
MAX_CONTENT_CHARS = 500
#: Un appel ne tient pas le worker indéfiniment (relecture du 2026-12-01) : la passe tourne sur la
#: file GPU, et le modèle du compte peut être distant — le worker attendrait alors le réseau.
CALL_TIMEOUT_S = 120
#: Réflexion COMPRISE : un modèle de raisonnement dont la source n'a pas mesuré comment la couper
#: (`ExternalSource.lowest_reasoning_effort`) la dépense ici. À 600, `deepseek-v4-flash` rendait une
#: réponse VIDE à chaque lecture réelle (mesuré le 2026-12-03 : E2 n'avait rien proposé en deux jours).
CALL_MAX_TOKENS = 4096

#: Le réglage du compte qui coupe les propositions (`wama/assistant/params.py`).
SETTING = 'memory_proposals'

INSTRUCTIONS = (
    "You read the end of a conversation between a user of WAMA (a media and data platform of a "
    "research laboratory) and its assistant. Propose at most {max} facts worth REMEMBERING about "
    "this user for future conversations: who they are, their work and projects, their stable "
    "preferences about how WAMA or the assistant should work, decisions they took.\n"
    "Rules:\n"
    "- Only what the USER said or explicitly confirmed — never a claim of the assistant alone.\n"
    "- Durable only: nothing about the one-off request itself, nothing temporary.\n"
    "- Never secrets, passwords, keys, health or other sensitive personal data, nothing about "
    "third parties.\n"
    "- Nothing already in the KNOWN list below (kept or rejected by the user), even reworded.\n"
    "- Each fact is ONE self-contained sentence in the user's language, with the names it needs.\n"
    "- An empty list is the normal answer.\n"
    "Answer with JSON only: [{{\"content\": \"...\", \"kind\": \"{kinds}\", "
    "\"subject\": \"one or two words\"}}]"
)


def _kinds() -> list:
    """Les genres de souvenir que le modèle DÉCLARE (`MemoryItem.KIND_CHOICES`)."""
    from wama.common.models import MemoryItem
    return [k for k, _ in MemoryItem.KIND_CHOICES]


def enabled_for(user) -> bool:
    """Le compte veut-il des propositions ? Jamais pour un compte de test ni un visiteur."""
    from wama.accounts.permissions import account_kind, is_guest_account
    if user is None or account_kind(user) == 'test' or is_guest_account(user):
        return False
    from wama.common.services.assistant_engine import assistant_settings
    # Le défaut vient du schéma (`assistant_settings` le complète) : jamais recopié ici.
    return bool(assistant_settings(user)[SETTING])


def session_turns(conversation, until=None) -> list:
    """Les tours de la SÉANCE qui finit à `until` (défaut : la dernière du fil) : les derniers, sans
    silence de plus de `IDLE` entre deux."""
    turns = conversation.turns.order_by('-created_at', '-pk')
    if until is not None:
        turns = turns.filter(created_at__lte=until)
    turns = list(turns[:MAX_TURNS])
    session = []
    for turn in turns:
        if session and session[-1].created_at - turn.created_at > IDLE:
            break
        session.append(turn)
    return list(reversed(session))


#: Le repère des passes (cache) : la fin de la dernière séance relue. Perdu avec le cache, il repart
#: d'une période ; un arrêt plus long que `MAX_LATE` ne fait pas relire des semaines d'échanges.
READ_THROUGH = 'common.propose_thread_memories.read_through'
MAX_LATE = timedelta(days=1)


def read_through(now=None):
    """L'instant jusqu'où les séances ont été relues."""
    from django.core.cache import cache
    from django.utils import timezone
    now = now or timezone.now()
    return max(cache.get(READ_THROUGH) or now - 2 * IDLE, now - MAX_LATE)


def mark_read_through(moment) -> None:
    from django.core.cache import cache
    cache.set(READ_THROUGH, moment, None)


def due_sessions(now=None) -> list:
    """`(fil, fin de séance)` des séances retombées depuis `read_through`, dans l'ordre de leur fin :
    un tour que rien n'a suivi pendant `IDLE`."""
    from django.utils import timezone

    from wama.common.models import ConversationTurn
    now = now or timezone.now()
    ends, previous = [], None
    for turn in (ConversationTurn.objects.filter(created_at__gt=read_through(now), created_at__lte=now)
                 .select_related('conversation__user')
                 .order_by('conversation_id', 'created_at', 'pk').iterator()):
        if previous is not None and (previous.conversation_id != turn.conversation_id
                                     or turn.created_at - previous.created_at > IDLE):
            ends.append(previous)
        previous = turn
    if previous is not None:
        ends.append(previous)
    return sorted(((turn.conversation, turn.created_at) for turn in ends
                   if turn.created_at <= now - IDLE), key=lambda due: due[1])


def _known(user) -> list:
    """Ce que le compte a déjà — validé, en attente, ou REJETÉ (invalidé : `store.forget`) —, pour
    ne rien reproposer. Un rejet qui reviendrait reformulé serait exactement le « sollicitant »
    que la décision exclut."""
    from wama.common.models import MemoryItem
    return list(MemoryItem.objects.filter(user=user)
                .order_by('-pk').values_list('content', flat=True)[:KNOWN_SHOWN])


def _messages(turns, known) -> list:
    # La FIN de la séance d'abord : la borne coupait les derniers tours, ceux qui décident.
    text, used = [], 0
    for turn in reversed(turns):
        line = f"{turn.role.upper()}: {(turn.content or '')[:TURN_CHARS]}"
        if used + len(line) > SESSION_CHARS:
            break
        text.insert(0, line)
        used += len(line)
    known_block = '\n'.join(f"- {k}" for k in known) or '(none)'
    return [{'role': 'system', 'content': INSTRUCTIONS.format(max=MAX_PROPOSALS,
                                                              kinds='|'.join(_kinds()))},
            {'role': 'user', 'content': f"KNOWN:\n{known_block}\n\nCONVERSATION:\n"
                                        + '\n\n'.join(text)}]


def parse(answer: str) -> list:
    """Les propositions lisibles d'une réponse : une liste JSON, chaque entrée avec un `content`
    non vide et un `kind` déclaré au modèle ; au plus `MAX_PROPOSALS`. Rien d'autre ne passe."""
    from wama.common.models import MemoryItem
    kinds = set(_kinds())
    text = answer or ''
    start, end = text.find('['), text.rfind(']')
    try:
        data = json.loads(text[start:end + 1]) if 0 <= start < end else None
    except ValueError:
        data = None
    if data is None:
        # Dit, comme un échec d'appel : un modèle qui ne rend jamais de liste se confondrait avec un
        # modèle qui n'a rien à proposer (sans le texte : c'est l'échange de quelqu'un).
        logger.warning("[memory] propositions illisibles : pas de liste JSON (%s caractères)", len(text))
        return []
    out = []
    for entry in data if isinstance(data, list) else ():
        if not isinstance(entry, dict):
            continue
        content = ' '.join(str(entry.get('content') or '').split())[:MAX_CONTENT_CHARS]
        kind = str(entry.get('kind') or MemoryItem.KIND_SEMANTIC).strip().lower()
        if not content or kind not in kinds:
            continue
        out.append({'content': content, 'kind': kind,
                    'subject': ' '.join(str(entry.get('subject') or '').split())[:128]})
    return out[:MAX_PROPOSALS]


def _chat(user, messages) -> tuple:
    """Le modèle de conversation DU COMPTE — son réglage, sinon le tirage « auto » de l'assistant
    (`resolve_turn_model` : ses clés, son profil cloud) —, appelé par sa clé de catalogue."""
    from wama.common.services.assistant_engine import resolve_turn_model, turn_model_key
    from wama.common.utils.llm_utils import STEADY_TEMPERATURE, chat_with_catalog_model
    provider, model = resolve_turn_model(user)
    key = turn_model_key(provider, model)
    if not key or key.startswith('claude_code:'):
        return None, f"aucun modèle appelable hors du fil ({provider or '?'})"
    return chat_with_catalog_model(key, messages, user=user, think=False,
                                   temperature=STEADY_TEMPERATURE, timeout=CALL_TIMEOUT_S,
                                   num_predict=CALL_MAX_TOKENS)


def propose(conversation, *, until=None, chat=None) -> list:
    """Les souvenirs PROPOSÉS pour la séance de `conversation` qui finit à `until` (défaut : la
    dernière) — `MemoryItem` écrits non approuvés (souvent aucun). `chat(user, messages) -> (texte,
    erreur)` : le modèle du compte par défaut."""
    user = conversation.user
    if not enabled_for(user):
        return []
    # Une discussion protégée borne le modèle qui la relit, et ses souvenirs en gardent la protection.
    from wama.common.services.protection_context import scope
    with scope(conversation):
        return _propose(conversation, user, until, chat)


def _propose(conversation, user, until, chat) -> list:
    from wama.common.memory.store import remember
    from wama.common.models import MemoryItem
    turns = session_turns(conversation, until)
    if not any(t.role == 'user' and (t.content or '').strip() for t in turns):
        return []
    answer, error = (chat or _chat)(user, _messages(turns, _known(user)))
    if error:
        # WARNING : une lecture qui échoue à chaque fois rend le même compte qu'une lecture sans rien à
        # proposer (`proposed: 0`) — c'est ainsi que la panne du 01 au 03/12 est passée inaperçue.
        logger.warning("[memory] propositions du fil #%s : %s", conversation.pk, error)
        return []
    written = []
    for proposal in parse(answer):
        item = remember(proposal['content'], kind=proposal['kind'],
                        provenance=MemoryItem.PROV_ASSISTANT, user=user,
                        subject=proposal['subject'], source_app='assistant',
                        source_object_type='conversation', source_object_id=conversation.pk,
                        embed=False)
        if item is not None and item.approved_at is None:
            written.append(item)
    return written
