"""Reprendre un appel à une source externe après une panne PASSAGÈRE — une règle, tous les appelants.

POURQUOI (2026-11-17, demande de Fabien : « une nouvelle tentative automatique à l'installation […]
avec une courte pause pour ne pas surcharger les requêtes vers les sources »). L'installation de
`FluidVoice-Labs/fluid-speech-pro` a échoué en 0,9 s : le Hub n'a pas répondu à cet instant, la
librairie a cherché une copie locale (`LocalEntryNotFoundError`), et l'utilisateur a reçu un échec ;
la même demande, refaite à la main trois minutes plus tard, a téléchargé les 17 fichiers. Trois
boucles de reprise existaient déjà, chacune à sa façon — une seule tentative sur un 429 du Hub
(`prospector._hub_call`), cinq attentes croissantes sur un 429 (`asr_eval_corpus.with_retry`) —, et
aucune pour les pilotes d'installation.

CE QUI SE REPREND — une panne de la SOURCE ou du chemin, jamais une faute de la demande :
  • une connexion impossible, coupée ou trop lente (`requests`, `urllib3`, `httpx`, les erreurs
    d'E/S de socket) ;
  • `LocalEntryNotFoundError` du Hub : la librairie la lève quand le Hub n'a pas répondu ET qu'aucune
    copie locale n'existe — c'est une panne réseau sous un autre nom ;
  • une réponse 408, 425, 429, 500, 502, 503, 504.
Un 401/403 (accès refusé), un 404 (dépôt absent), une empreinte fausse ne se reprennent pas : la
même demande rendrait la même réponse.

LA PAUSE — courte, croissante, et celle que la source DEMANDE quand elle en dit une : `RETRY_WAITS_S`
(10 s puis 30 s : trois tentatives en tout, ~40 s d'attente au pire) ; un 429 qui porte
`Retry-After` attend ce délai, plafonné à `MAX_WAIT_S`. Une pause de plus ne rend pas service à une
source en panne longue : au-delà, l'échec se DIT, avec sa raison.
"""
import itertools
import logging
import time

logger = logging.getLogger(__name__)

#: Attentes entre deux tentatives, dans l'ordre (s) — leur nombre est celui des REPRISES.
RETRY_WAITS_S = (10, 30)
#: Plafond de l'attente que la source demande (`Retry-After`).
MAX_WAIT_S = 60
#: Attentes LONGUES d'un corpus tiré FICHIER PAR FICHIER d'une source qui limite le nombre d'appels
#: (le Hub : un 429 dès le 2ᵉ fichier le 2026-09-29, jeton compris ; au 172ᵉ de FLORES+ le
#: 2026-12-20) — sa fenêtre se compte en minutes. `asr_eval_corpus`, `datasets.acquire`, et depuis le
#: 2026-12-30 les installations de modèles (`model_installer.retrying`, `rate_waits`).
RATE_LIMIT_WAITS_S = (60, 120, 180, 240)
#: Statuts HTTP d'une source passagèrement indisponible ou saturée.
TRANSIENT_STATUSES = frozenset({408, 425, 429, 500, 502, 503, 504})
#: Ce qu'un échec dit du MODÈLE, pas de la source — quel que soit le statut qui le porte. Ollama coupe
#: un modèle qui répète le même passage (« token repeat limit reached ») et le rend en HTTP 500 :
#: la même demande rebouclerait, la reprendre attend pour rien (jusqu'à 10 min par phrase pour
#: translategemma en-pl, le 2026-12-25 ; Fabien : « il faut corriger »). C'est un résultat du modèle.
#: Un modèle DISTANT qui tourne en boucle est arrêté par le client (`litellm`, « The model is repeating the
#: same chunk », en HTTP 500 lui aussi) quand sa réponse est lue EN FLUX (2026-12-27).
MODEL_ENDLESS_TEXT = "ne s'arrête pas d'écrire"
MODEL_ANSWER_SIGNATURES = ('token repeat limit', 'repeating the same chunk', MODEL_ENDLESS_TEXT)
#: Un modèle LOCAL qui n'a pas répondu dans son délai (`llm_utils.local_error_text`) : il se RELANCE
#: comme une panne passagère — la machine était peut-être prise —, mais le délai encore dépassé après
#: toutes les relances est un échec du MODÈLE (décision de Fabien, 2026-12-27). Ollama arrêté, lui, reste
#: une panne : aucun modèle n'en répond (`LOCAL_DOWN_TEXT`).
LOCAL_TIMEOUT_TEXT = "le modèle local n'a pas répondu dans son délai"
LOCAL_DOWN_TEXT = "Ollama ne répond pas sur cette machine"
#: … et son flux clos sans le message de fin : ce qui est arrivé n'est pas la réponse.
LOCAL_CUT_TEXT = f"{LOCAL_DOWN_TEXT} (réponse interrompue avant sa fin)"
#: Classes d'erreur d'une connexion (par NOM : `requests`, `urllib3`, `httpx` et `huggingface_hub`
#: ne s'importent pas tous partout, et la lecture ne doit rien importer).
TRANSIENT_ERRORS = frozenset({
    'ConnectionError', 'ConnectTimeout', 'ReadTimeout', 'Timeout', 'TimeoutError',
    'ChunkedEncodingError', 'ProtocolError', 'RemoteDisconnected', 'IncompleteRead',
    'NewConnectionError', 'MaxRetryError', 'ProxyError', 'SSLError',
    'ConnectError', 'ReadError', 'WriteError', 'RemoteProtocolError', 'PoolTimeout',
    'ConnectionResetError', 'ConnectionAbortedError', 'ConnectionRefusedError', 'BrokenPipeError',
    'LocalEntryNotFoundError',
})


def _chain(exc):
    """L'erreur et celles qu'elle enveloppe (`__cause__`, `__context__`), sans boucle."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        yield exc
        exc = exc.__cause__ or exc.__context__


def status_of(exc):
    """Le statut HTTP que porte l'erreur (ou celle qu'elle enveloppe), sinon None."""
    for link in _chain(exc):
        status = getattr(getattr(link, 'response', None), 'status_code', None)
        if status is None:
            status = getattr(link, 'status_code', None)
        if isinstance(status, int):
            return status
    return None


def model_answer(text: str) -> bool:
    """L'échec que dit `text` est-il ce que le MODÈLE a rendu (`MODEL_ANSWER_SIGNATURES`) ?"""
    text = (text or '').lower()
    return any(signature in text for signature in MODEL_ANSWER_SIGNATURES)


def replied(text: str) -> bool:
    """L'échec que dit `text` est-il une RÉPONSE du modèle, à garder comme telle — une boucle
    (`model_answer`), un refus écrit, une réponse vide (`TranslatorService`) ? Ni une panne, ni un refus de
    la source ou de WAMA, ni une erreur de la machine (mémoire de la carte) : ceux-là se redemandent."""
    from wama.common.utils.llm_utils import EMPTY_RESPONSE_ERROR
    if transient_text_reason(text) or source_refused(text) or held_back(text):
        return False
    return model_answer(text) or any(said in (text or '') for said in (
        'refus du modèle', 'réponse vide', EMPTY_RESPONSE_ERROR))


def transient_reason(exc) -> str:
    """Pourquoi l'échec est PASSAGER (« HTTP 503 », « ConnectTimeout »), ou '' s'il ne l'est pas.
    Ce que le modèle a rendu ne l'est jamais (`model_answer`), puis un statut HTTP tranche : une 404
    enveloppée dans une erreur de connexion reste une 404."""
    if any(model_answer(str(link)) for link in _chain(exc)):
        return ''
    status = status_of(exc)
    if status is not None:
        return f'HTTP {status}' if status in TRANSIENT_STATUSES else ''
    for link in _chain(exc):
        for klass in type(link).__mro__:
            if klass.__name__ in TRANSIENT_ERRORS:
                return type(link).__name__
    return ''


def transient_text_reason(text: str) -> str:
    """Pourquoi l'échec que DIT `text` est passager, ou '' — la même règle que `transient_reason`, lue
    dans un échec déjà ÉCRIT (une notification de fin, la dernière ligne d'un journal), où l'erreur
    n'est plus qu'un texte. D'abord ce que WAMA écrit lui-même d'un fournisseur saturé ou en panne
    (`llm_utils.provider_error_text`, son verdict déjà rendu) ; puis, comme `transient_reason`, le
    STATUT HTTP tranche — le premier que dit le texte, sous les formes « HTTP 503 », « status 503 »,
    « Error code: 429 » ; sans statut, le nom d'une erreur de connexion. La supervision le lit pour
    proposer de RETENTER (`WAMA_APP_GENERATION_ROUTE §10.8.5`)."""
    import re

    from wama.common.utils.llm_utils import PROVIDER_RATE_LIMITED_TEXT, PROVIDER_UNAVAILABLE_TEXT
    text = text or ''
    if model_answer(text):
        # Plusieurs modèles ont échoué (« a : … ; b : … », `TranslatorService.translate`) : la boucle de l'un
        # ne dit rien de la panne des autres, qui se relance (relecture à neuf du 2026-12-27).
        others = [part for part in text.split(' ; ') if not model_answer(part)]
        return transient_text_reason(' ; '.join(others)) if others else ''
    for phrase in (PROVIDER_UNAVAILABLE_TEXT, PROVIDER_RATE_LIMITED_TEXT, LOCAL_DOWN_TEXT, LOCAL_TIMEOUT_TEXT):
        if phrase in text:
            return phrase
    found = re.search(r'\b(?:HTTP|status(?: code)?|[Ee]rror code)[ :]*(\d{3})\b', text)
    if found:
        return f'HTTP {found.group(1)}' if int(found.group(1)) in TRANSIENT_STATUSES else ''
    return next((name for name in sorted(TRANSIENT_ERRORS) if re.search(rf'\b{name}\b', text)), '')


def held_back(text: str) -> bool:
    """L'échec que dit `text` est-il un refus de WAMA LUI-MÊME — la part du plafond de la clé qu'il garde
    aux échanges pendant un travail de fond (`source_quota.background_room`), une clé absente, un accès que
    sa garde n'ouvre pas (`llm_utils.CALL_NOT_SENT_TEXT`) ? L'appel n'est pas parti :
    ce n'est ni un échec du modèle, ni une indisponibilité de sa source, et le plafond qui le cause est
    celui du JOUR — aucune reprise dans la minute ne l'ouvre (relecture à neuf du 2026-12-26 : la vague
    Ministral de la nuit, 1 012 refus en dix secondes, comptés comme des pannes d'Albert)."""
    from wama.common.services.source_quota import LEFT_TO_EXCHANGES
    from wama.common.utils.llm_utils import CALL_NOT_SENT_TEXT, PROVIDER_KEY_MISSING_TEXT
    return any(said in (text or '') for said in (LEFT_TO_EXCHANGES, CALL_NOT_SENT_TEXT,
                                                 PROVIDER_KEY_MISSING_TEXT))


def source_refused(text: str) -> bool:
    """L'échec que dit `text` est-il un REFUS du fournisseur qui ne tient pas au modèle — la clé refusée,
    le modèle inconnu chez lui (`llm_utils.provider_error_text`), le crédit épuisé (HTTP 402) ? Il ne
    passe pas tout seul (aucune reprise), mais ce n'est pas une réponse du modèle : sa source en répond (relecture à neuf du
    2026-12-26 — une clé révoquée en pleine vague rangeait la paire à chrF 0, au compte du modèle)."""
    from wama.common.utils.llm_utils import PROVIDER_KEY_REFUSED_TEXT, PROVIDER_UNKNOWN_MODEL_TEXT
    return any(said in (text or '') for said in (PROVIDER_KEY_REFUSED_TEXT, PROVIDER_UNKNOWN_MODEL_TEXT,
                                                 '(HTTP 402)'))


def failed_retries() -> int:
    """Combien de fois un échec PASSAGER se relance à la fin d'une passe — le réglage d'instance
    `failed_retries` de la page « Seuils et limites » (décision de Fabien, 2026-12-25 : « réglage du
    nombre de relances sur la page des réglages, seuils et limites […] par défaut 3 relances maximum
    par échec »). 0 = aucune relance."""
    try:
        from wama.accounts.limits import FAILED_RETRIES, general_rule
        return max(0, int(general_rule(FAILED_RETRIES)))
    except Exception:  # noqa: BLE001 — sans base (un script), le réglage d'instance
        from django.conf import settings
        return max(0, int(getattr(settings, 'WAMA_FAILED_RETRIES', 3) or 0))


def ends_after(deadline, seconds: float = 0) -> bool:
    """Ce qui durerait `seconds` finirait après `deadline` (un instant conscient) ; faux sans échéance.
    `deadline` peut être la QUESTION elle-même (`f(seconds) -> bool`) : une passe qui s'arrête aussi quand
    une personne attend la carte (`task_skeleton.TurnToGive`)."""
    from datetime import datetime, timedelta, timezone
    if callable(deadline):
        return bool(deadline(seconds))
    return deadline is not None and datetime.now(timezone.utc) + timedelta(seconds=seconds) > deadline


def retry_rounds(keys, attempt, failure_of, *, label: str = '', rounds=None,
                 waits=RATE_LIMIT_WAITS_S, on_round=None, deadline=None, retry_if=None) -> dict:
    """Refaire, à la FIN d'une passe, les éléments d'un ensemble — phrases d'un banc, pages, problèmes,
    cards d'un lot — tombés sur une panne PASSAGÈRE, par tours espacés : une règle, tout WAMA
    (décision de Fabien, 2026-12-25 : « un mécanisme universel, commun, servi partout et réutilisable
    dans les lots de tâches d'un utilisateur aussi »). Né dans le banc de traduction le même jour.

    `keys` : les éléments de la passe, dans leur ordre ; `failure_of(clé) -> str` : le texte de son
    échec, '' s'il a réussi — relu après chaque tour ; `attempt(clé)` : le rejoue (il range son
    résultat lui-même). Un échec se reprend s'il est PASSAGER (`transient_text_reason` : fournisseur
    saturé ou injoignable, délai, 5xx) — ce que le MODÈLE a rendu (un refus, une boucle) ne se reprend
    jamais. Un tour par relance (`rounds`, défaut : `failed_retries()`), après l'attente de `waits`
    (le dernier délai se répète : une panne dure des minutes, une reprise immédiate tomberait dedans).
    `on_round(tour, tours, n, attente)` : ce que l'appelant DIT pendant l'attente.

    Rend `{'retried': [clés reprises], 'recovered': [reprises qui ont réussi], 'attempts': {clé:
    tentatives en échec}, 'provider': {clé: tentatives tombées sur une panne PASSAGÈRE}, 'failed':
    {clé: échec restant}, 'unavailable': [clés dont l'échec restant est une panne passagère],
    'rounds': tours joués}` — la connaissance des échecs se GARDE (Fabien, même jour : « conserver la
    connaissance des échecs pour ajouter une mesure de nombre d'échecs des modèles »), qu'ils aient été
    rattrapés ou non. Une panne du FOURNISSEUR n'est pas un échec du MODÈLE (Fabien, 2026-12-26 :
    « surement pas un échec de traduction ») : `provider` et `unavailable` la mettent à part — la
    disponibilité de la source, pas la qualité du modèle ; et un résultat que la panne a empêché de
    produire ne se range pas (`unavailable`, à relancer). Un refus de la source qui ne tient pas au
    modèle (`source_refused` : la clé, le modèle inconnu chez elle) y va aussi, sans reprise — il ne
    passe pas tout seul. Un modèle LOCAL en délai (`LOCAL_TIMEOUT_TEXT`) se reprend, mais n'y va jamais :
    encore en délai au dernier tour, c'est son échec. Un refus de WAMA lui-même (`held_back` : le
    plafond du jour de la clé, gardé aux échanges) n'est pas un appel : il ne compte ni en `attempts` ni
    en `provider`, ne se reprend pas dans la passe, et ses clés vont en `held` — sans résultat, à
    relancer quand le plafond se rouvre.
    `deadline` : aucune relance ne part après elle ; les échecs passagers qu'elle empêche de reprendre
    vont en `left` (2026-12-28) — un délai local compris : il n'a pas eu ses tours, il ne juge rien.
    `retry_if(texte) -> bool` : la règle de l'appelant à la place de « passager », comme dans `with_retries`
    — une sauvegarde incomplète se refait quelle qu'en soit la cause (`beat_chain.redo_incomplete`)."""
    rounds = failed_retries() if rounds is None else max(0, int(rounds))
    keys = list(keys)

    def again_later(text):
        if retry_if is not None:
            return bool(retry_if(text))
        return bool(transient_text_reason(text)) and not held_back(text)

    def lost(text):
        # La SOURCE en répond : une panne passagère, ou un refus qui ne tient pas au modèle (la clé, le
        # modèle inconnu chez elle) — celui-là ne se reprend pas, mais il ne se range pas non plus.
        if LOCAL_TIMEOUT_TEXT in text:
            return False
        return (bool(transient_text_reason(text)) or source_refused(text)) and not held_back(text)
    attempts = {key: 1 for key in keys if failure_of(key) and not held_back(failure_of(key))}
    provider = {key: 1 for key in attempts if lost(failure_of(key) or '')}
    retried, played, cut = [], 0, False
    for index in range(rounds):
        again = [key for key in keys if again_later(failure_of(key) or '')]
        if not again:
            break
        wait = waits[min(index, len(waits) - 1)] if waits else 0
        if ends_after(deadline, wait):
            cut = True
            break
        logger.info('[network_retry] %s : %d élément(s) en échec passager, tour %d/%d dans %g s',
                    label, len(again), index + 1, rounds, wait)
        if on_round is not None:
            on_round(index + 1, rounds, len(again), wait)
        if wait:
            time.sleep(wait)
        for key in again:
            if ends_after(deadline):
                cut = True
                break
            if key not in retried:
                retried.append(key)
            attempt(key)
            failure = failure_of(key)
            if failure and not held_back(failure):
                attempts[key] = attempts.get(key, 1) + 1
                if lost(failure):
                    provider[key] = provider.get(key, 0) + 1
        played += 1
        if cut:
            break
    failed = {key: failure_of(key) for key in keys if failure_of(key)}
    return {'retried': retried, 'recovered': [key for key in retried if key not in failed],
            'attempts': attempts, 'provider': provider, 'failed': failed,
            'unavailable': [key for key, failure in failed.items() if lost(failure)],
            'held': [key for key, failure in failed.items() if held_back(failure)],
            'left': [key for key, failure in failed.items() if cut and again_later(failure)],
            'rounds': played}


def asked_wait_s(exc):
    """L'attente que la source DEMANDE (`Retry-After`, en secondes), plafonnée — None si elle ne dit rien."""
    for link in _chain(exc):
        headers = getattr(getattr(link, 'response', None), 'headers', None) or {}
        try:
            value = headers.get('Retry-After') or headers.get('retry-after')
            if value is not None:
                return min(max(float(value), 1.0), MAX_WAIT_S)
        except (TypeError, ValueError, AttributeError):
            continue
    return None


def with_retries(call, label: str, *, waits=RETRY_WAITS_S, on_retry=None, retry_if=None,
                 max_wait_s: float = MAX_WAIT_S, rate_waits=None):
    """`call()`, repris après chaque attente de `waits` tant que l'échec est PASSAGER ; la dernière
    erreur remonte telle quelle (l'appelant garde sa politique d'échec et ses messages).

    `on_retry(attempt, total, wait_s, reason)` : ce que l'appelant DIT pendant l'attente (la mesure
    d'une installation, la sortie d'une commande). `retry_if(exc) -> str` : une règle plus étroite que
    `transient_reason` (le seul 429, par exemple) ; elle rend la raison, ou '' pour ne pas reprendre.
    `max_wait_s` : le plafond de l'attente que la source demande (`Retry-After`).
    `rate_waits` : les attentes d'un 429, quand elles ne sont pas celles d'une panne — une installation de
    vingt fichiers a été abandonnée au quinzième après quarante secondes (2026-12-30, seize Go).
    `call` doit rendre une valeur MATÉRIALISÉE : un générateur dont la requête part à l'itération
    échappe à la reprise."""
    judge = retry_if or transient_reason
    for attempt in itertools.count(1):
        try:
            return call()
        except Exception as exc:
            pauses = rate_waits if rate_waits and status_of(exc) == 429 else waits
            total = len(pauses) + 1
            reason = judge(exc) if attempt < total else ''
            if not reason:
                raise
            asked = asked_wait_s(exc)
            wait = min(asked, max_wait_s) if asked else pauses[attempt - 1]
            logger.info('[network_retry] %s : échec passager (%s) — tentative %d/%d dans %g s',
                        label, reason, attempt + 1, total, wait)
            if on_retry is not None:
                on_retry(attempt + 1, total, wait, reason)
            time.sleep(wait)
