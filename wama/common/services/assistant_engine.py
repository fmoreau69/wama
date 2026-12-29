"""
Moteur de l'assistant IA — boucle agentique multi-surface (chantier « passerelle de canaux », étape 0).

POURQUOI CE MODULE. Jusqu'au 2026-08-20 la boucle agentique vivait dans `wama/views.py`
(`_chat_with_ollama`), enfermée dans une vue session+CSRF : seule la page web pouvait
converser avec l'assistant. Les canaux tiers (bot Matrix/Tchap, Discord — cible de la
passerelle) exigent le même cerveau derrière une surface token (`/api/v1/assistant/chat/`).
L'extraction suit la règle de centralisation : UN moteur, N surfaces clientes (vue web,
API v1, adaptateurs de canaux à venir).

CE QUE L'EXTRACTION REMPLACE :
  • `views._chat_with_ollama` — déplacée ici À COMPORTEMENT CONSTANT (mêmes prompts, même
    résolution rôle→tier par le catalogue, même bascule de contexte, mêmes options Ollama).
  • `views._chat_with_claude` — SUPPRIMÉE : elle appelait le SDK `anthropic` en direct avec
    un modèle FIGÉ (`claude-sonnet-4-20250514`, périmé) et SANS outils. Les fournisseurs
    cloud passent désormais par `llm_chat()` (LiteLLM, brique commune) et profitent de la
    MÊME boucle à outils que le chemin local. Un nom de modèle en dur dans un chemin
    d'appel est le piège qu'avait documenté `_route_model_by_context` (retiré le 2026-12-24,
    `REMOVAL_LEDGER R321`).

CE QUI EST VOLONTAIREMENT DIFFÉRÉ (décision Fabien 2026-08-20) : la persistance de
conversation. L'historique est fourni PAR LE CLIENT à chaque tour (localStorage côté web,
store du bot côté canal) — la jonction avec la brique mémoire/RAG (`common/memory/`,
chantier en cours dans une autre instance) se fera quand elle aura livré, sans changer
la signature : `history` deviendra simplement résoluble côté serveur.

Sécurité : `history` est ASSAINI (rôles user/assistant seulement) — un client token ne
peut pas injecter de tour `system`.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time

from django.conf import settings

from wama.common.services import tool_trace
from wama.common.services.mcp_external import one_session_per_turn
from wama.common.services.protection_context import (
    SENSITIVE, bearers, hosting_of, keeps_reader, note, read_by, reader, said_on_a_surface, surface_hosting)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Prompts système
# ---------------------------------------------------------------------------

#: `{LANGUE}` est résolu par `_language_instruction()` depuis le profil de l'utilisateur.
#: Avant le 2026-08-20 la langue était ÉCRITE EN DUR (« in French ») : un utilisateur dont le
#: profil dit `en` recevait quand même du français, et `preferred_language` — pourtant respecté
#: par le synthesizer et la pipeline de prompts — n'avait aucun effet ici. Le durcissement
#: devenait structurant depuis l'extraction « UN cerveau, N surfaces » : la consigne vaut pour
#: TOUTES les surfaces (web, API, futurs bots), pas seulement la page d'accueil.
WAMA_SYSTEM_PROMPT = """You are a helpful assistant for WAMA (Web App for Multimodal Automation), a Django-based web application for media processing including video anonymization, audio transcription, voice synthesis, image generation, and image/video enhancement. Answer questions concisely and helpfully in {LANGUE}."""


def _language_instruction(user) -> str:
    """Nom ANGLAIS de la langue de réponse (le prompt système est rédigé en anglais).

    Source = `UserProfile.preferred_language`, comme `prompt_pipeline` et `app_metadata` —
    surtout PAS une nouvelle préférence. Utilisateur inconnu ou langue non répertoriée →
    français, qui était le comportement en dur jusqu'ici : on ne change rien pour les
    utilisateurs dont le profil dit déjà `fr` (c'est le défaut du modèle).
    """
    from wama.common.tts.constants import LANGUAGE_NAMES_EN
    langue = getattr(getattr(user, 'profile', None), 'preferred_language', None) or 'fr'
    return LANGUAGE_NAMES_EN.get(langue, 'French')

#: ⚠ « Les faits viennent des outils » (2026-10-11, fil web n° 32). Une règle disait ici « question
#: ou information → répondre directement, sans outil » : elle contredisait `search_docs` (« à
#: appeler AVANT de répondre ») et le skill de rôle. Mesuré : invité à se présenter, l'assistant a
#: affirmé l'anonymisation « en toute conformité avec la protection des données » — écrit nulle
#: part, inventé. Et deux tours « je vais chercher le fichier » sans aucun appel ont fini le tour.
WAMA_TOOLS_PROMPT = """
You can interact with WAMA applications by calling tools.
When you need to perform an action, output ONLY the JSON tool call on a single line, with NO surrounding text:
{"tool": "<name>", "args": {<arguments>}}

{TOOLS}

Rules:
- Make ONE tool call per turn. Wait for the result before calling another tool.
- When the user asks you to perform an action (add a file, launch processing, etc.), use the tools.
- FACTS COME FROM TOOLS. When the user asks about WAMA itself — what it can do, how an app works, what is finished or not yet, or asks you to present WAMA — call `search_docs` first and answer from what it returns, naming the document. For what the user told you before, or about their own work, call `memory_recall`. Answer without tools only when the reply needs no fact about WAMA or about the user's work (greetings, rephrasing, general knowledge).
- Never state that a feature is finished, certified or compliant (GDPR, security, accessibility…) unless a tool result says so.
- NEVER ANNOUNCE AN ACTION YOU DO NOT TAKE. If your reply says you will search, check, save, open or launch something, the matching tool call must be IN that same reply — a sentence such as « je vais chercher le fichier » without the call ends your turn and nothing happens.
- Always confirm what you did after tool calls.
- Some actions (deletions, installations, sharing, rights…) wait for the user's agreement: call the
  tool ONCE, without `confirm`, even where its description says otherwise. WAMA shows the action and
  runs it when the user answers « oui ». Never ask for that agreement before calling the tool.
- Respond in {LANGUE}.
- AN add_* TOOL QUEUES, IT DOES NOT RUN. Its result carries `status: queued` and `next_step`: you MUST then call that start_* tool in the same turn. Until you do, nothing is processing — never say « la tâche a été lancée », and never report a result you have not read in a get_*_status result.
- COMPLETION NOTIFICATION: After starting a task (any start_* tool), automatically call the corresponding get_*_status tool. If the task is already SUCCESS/done, immediately report the result with the file URL/preview link. If still RUNNING/PENDING, tell the user the task has started and that WAMA will notify them when it ends (a notification appears in WAMA), and that they can ask "quel est le statut ?" to check progress.
- OUTPUT LINKS: When a get_*_status result shows status="SUCCESS" or status="done" and contains output_url / audio_url / output_urls / video_url, ALWAYS include these links in your response using Markdown format: [📥 Télécharger](URL) or [🖼️ Voir l'image](URL).
- QUALITY LEVEL: when an add_* result carries `quality_level`, tell the user the task was queued at that level, e.g. « niveau Équilibré (55) — réglable par le curseur Rapide ↔ Qualité de l'assistant ». It is the user's own slider setting, applied to the task for them.
- NEVER INVENT A LINK. A URL may appear in your answer ONLY if it is copied character for character from a tool result you received in THIS conversation. If you do not have such a result, call the matching get_*_status tool and wait for it — never write a plausible-looking address (example.com, a path you guessed, a filename you rebuilt).
- NEVER CLAIM YOU CANNOT DO SOMETHING THAT A TOOL IN THE LIST ABOVE DOES. Check the list first. If a tool exists and fails, report WHAT FAILED, quoting the error message returned by the tool — do not turn a failure into « je ne peux pas » or « cela dépasse mes capacités ». A wrong refusal costs the user more than an error message.

File search strategy:
- When the user names a file, call find_user_files with words of its name: it searches the temporary folder, every app's inputs and outputs, the user's connected folders (local, network, cloud) and their media library. Use the returned `path` as-is.
- Use list_user_files only to show the content of one folder the user points at.
- When the user references an asset from the médiathèque (e.g. "ma voix X", "l'image Y"), use list_media_assets to find it.
- If several files match, list them and ask which one. If none matches, say where you searched; if `incomplete` names folders, say they could not be searched to the end. Then tell the user they can deposit the file through the File Manager (/filemanager/) or the application page.
"""

#: Consigne ajoutée SUR LES SURFACES DE CANAL seulement (Discord, Matrix…). Sans elle, le
#: modèle répondait « je ne peux pas envoyer de fichiers par Discord » — faux : la passerelle
#: JOINT au message les sorties trouvées dans les résultats d'outils du tour
#: (`gateway/core.py::_produced_files` → `Reply.files` → `discord.File`). Mesuré le 2026-09-23
#: sur un échange réel : l'utilisateur a demandé trois fois son fichier, a reçu trois refus et
#: un lien INVENTÉ (`https://example.com/…`), alors que le canal savait le lui envoyer.
#: ⚠ Un lien `/media/…` est protégé par session : hors WAMA il ne s'ouvre pas — la pièce
#: jointe n'est donc pas un confort, c'est le SEUL chemin de récupération dans un canal.
CHANNEL_FILES_PROMPT = """
Channel surface ({SURFACE}):
- Files are ATTACHED to your reply automatically. Every /media/… output URL found in the tool results of THIS turn is uploaded to the conversation by the gateway — you have nothing to call for that.
- So NEVER answer that you cannot send a file here. To send the result of a task, call the matching get_*_status tool in this turn: its output_url makes the file travel with your answer. Then simply say the file is attached.
- DO NOT paste the /media/… path in your answer: it needs a browser session, so it is dead text here. The gateway adds the real download link itself, next to the file it uploads. Just say the file is attached.
- A task created or started from THIS conversation reports back here by itself: when it ends, the gateway posts its result in this conversation, with the file. So for a task still running, say: « Le résultat sera posté ici dès la fin. »
"""

#: Consigne ajoutée SUR LA SURFACE WEB seulement : l'assistant y a une VOIX et un AVATAR, et il
#: ne le savait pas. Mesuré le 2026-10-03 sur un échange réel (fil #16) : à « je n'entends pas ta
#: vocalisation » il a répondu « je communique uniquement par écrit » et a proposé le
#: Synthesizer, puis l'Avatarizer — les seuls objets « voix » et « avatar » que son prompt
#: nommait (des OUTILS qui fabriquent des fichiers). Ce n'était pas une invention du modèle :
#: rien, ni le préambule, ni le skill de rôle, ni le bloc d'outils, ne décrivait la surface.
#: Même nature que `CHANNEL_FILES_PROMPT` : dire à l'assistant ce que SA surface fait pour lui.
#: L'ÉTAT (voix active ou coupée, avatar affiché ou non) vient des réglages durables de
#: l'assistant — ceux que lit le navigateur (`context_processors.assistant_avatar`) —, pour
#: qu'il puisse répondre « ta voix est coupée » plutôt que de deviner.
WEB_VOICE_PROMPT = """
Web surface:
- Your written answers are READ ALOUD to the user by WAMA's built-in voice, and lip-synced by the 3D avatar shown in the right panel. The browser does this by itself: you call nothing for it.
- Current state for this user: voice {VOICE}, avatar {AVATAR}. The user switches the voice with the speaker button of the chat (🔊 on / 🔇 muted), and the avatar with the avatar button next to it.
- So NEVER answer that you only communicate in writing or that you have no voice or no avatar. If the user cannot hear you, give them the state above and point to the speaker button.
- The Synthesizer and the Avatarizer are NOT your voice: they produce FILES (an audio file, a talking-avatar video) from a text the user provides. Offer them only when the user wants such a file.
- To take the user to an application page, call `open_page`: the browser opens it by itself once your answer has been written and read aloud, and this conversation follows on the new page. Never just give a link here.
"""

#: Surfaces où la réponse est vocalisée par le navigateur (`wama-assistant-voice.js`). Les canaux
#: publient du texte et des fichiers ; l'API rend du JSON à un client qui en fait ce qu'il veut.
_SPOKEN_SURFACES = ('web',)


def web_voice_prompt(user, surface: str) -> str:
    """La consigne de voix et d'avatar de la surface web, avec l'état de CET utilisateur —
    '' hors surface vocalisée ou sans compte (l'anonyme n'a ni voix ni avatar)."""
    if surface not in _SPOKEN_SURFACES or user is None or not getattr(user, 'is_authenticated', False):
        return ''
    prefs = assistant_settings(user)
    return (WEB_VOICE_PROMPT
            .replace('{VOICE}', 'ON' if prefs.get('voice', True) else 'MUTED by the user')
            .replace('{AVATAR}', 'shown' if prefs.get('avatar', True) else 'hidden by the user'))


def surface_attaches_files(surface: str) -> bool:
    """La réponse de cette surface est-elle publiée par un ADAPTATEUR qui joint les fichiers ?

    LA LISTE N'EST PAS ICI : elle est déclarée par la passerelle (`gateway.core.CHANNELS`),
    qui est ce qui joint. Le moteur la LIT — il ne la redéclare pas, sinon le jour où un
    adaptateur Matrix arrive, l'assistant continuerait d'affirmer à ses utilisateurs qu'il ne
    peut pas leur envoyer de fichier. (`Conversation.SURFACES` répond à une autre question :
    quelles surfaces existent — web et api comprises, qui ne joignent rien.)

    Passerelle absente ou non installée : `False`, donc aucune promesse faite à l'utilisateur.
    """
    try:
        from wama.gateway.core import CHANNELS
    except Exception:          # pragma: no cover — WAMA tourne sans la passerelle
        return False
    return surface in CHANNELS


# ---------------------------------------------------------------------------
# Résolution du modèle
# ---------------------------------------------------------------------------

# Rôles de la surface chat → TIER de résolution (llm_utils.modele_par_tier — LE point
# unique existant, mécanique du describer depuis le 2026-08-04). Plus de table de tags :
# elle mourait au premier remplacement de modèle (qwen3.5:35b-a3b → qwen3.6:35b, leçon du
# 2026-08-12, cf. check_model_declarations). `priority` exprime une préférence nominale
# (jamais un tag épinglé) ; prefer_loaded=False = intention de GABARIT explicite (le rôle
# 'dev' veut le tier heavy, pas le petit modèle déjà en mémoire).
#: Anciens RÔLES de chat. Ils désignaient un GABARIT de modèle (`_ROLE_TIER`) — ce que le curseur
#: commun Rapide ↔ Qualité exprime désormais, sur une échelle continue au lieu de six paliers
#: nommés. Un client qui en envoie encore un est traité comme « auto » : le prendre pour un nom de
#: modèle enverrait « fast » à Ollama, qui n'a pas ce modèle.
_LEGACY_ROLES = ('fast', 'ultra_fast', 'dev', 'coder', 'architect', 'debug')

#: Fournisseurs traités par le chemin LOCAL (Ollama direct, usage tokens compris).
_LOCAL_PROVIDERS = ('wama-dev-ai', 'ollama')

#: Nom de fournisseur côté surface chat → nom attendu par `llm_chat()`/LiteLLM.
_PROVIDER_ALIAS = {'claude': 'anthropic'}

#: Fournisseurs servis par l'ABONNEMENT du titulaire (CLI Claude Code headless), et non
#: par une API facturée. Réservés aux administrateurs/développeurs — la garde est posée
#: dans `run_assistant_turn`, passage obligé des trois surfaces.
#: ⚠ NE PAS confondre avec `claude` (= API Anthropic, FACTURÉE au token). Les deux parlent
#: au même modèle par deux canaux de facturation opposés ; c'est la confusion que la
#: session du 31/08 a dû lever, et le libellé d'UI doit la lever aussi.
_SUBSCRIPTION_PROVIDERS = ('claude-abo',)

#: Fournisseur DISTANT de la surface chat → source `external_sources` qui porte sa clé
#: (2026-09-15). C'est la seule table à la main qui reste : elle traduit les noms historiques
#: de la surface ; tout le reste (libellé, hébergement, coût, modèles) se lit de la source et
#: du catalogue.
PROVIDER_SOURCES = {'albert': 'albert', 'claude': 'anthropic', 'claude-abo': 'claude_code'}

#: Source du CATALOGUE → fournisseur du moteur : c'est ce qui permet de ne choisir qu'un MODÈLE et
#: d'en dériver le fournisseur. Toute source `llm` du registre y est, sous son propre nom
#: (2026-10-07, ILaaS) — avant, seules les sources de la table ci-dessus l'étaient, et un modèle
#: d'une source déclarée mais absente de la table (`ilaas:*`) retombait sur le moteur LOCAL
#: (`.get(source, 'wama-dev-ai')`). La table ne garde que les noms HISTORIQUES de la surface.
from wama.common import external_sources as _external_sources  # noqa: E402 (module feuille)

SOURCE_PROVIDERS = {'ollama': 'ollama',
                    **{s.key: s.key for s in _external_sources.SOURCES if s.kind == 'llm'},
                    **{source: provider for provider, source in PROVIDER_SOURCES.items()}}




def turn_model_key(provider, llm_model) -> str:
    """Clé de CATALOGUE du modèle d'un tour (`albert:…`, `ollama:…`) — '' sans modèle nommé."""
    if not llm_model:
        return ''
    # La conversion est celle de la brique commune (`model_keys.catalog_key`) : un modèle déjà
    # donné en clé entière est rendu tel quel, un identifiant nu reçoit sa source.
    from wama.common.utils.model_keys import catalog_key
    source = 'ollama' if provider in _LOCAL_PROVIDERS else PROVIDER_SOURCES.get(provider, provider)
    return catalog_key(llm_model, source)


def _takes_pictures(user, provider: str, llm_model) -> bool:
    """Une image peut-elle être JOINTE à un message de ce tour ? Le modèle doit VOIR (drapeau `vision` du
    catalogue), et l'image pouvoir partir : la porte de confidentialité ne lit pas les images
    (`privacy/gate.py`), donc un distant n'en reçoit que si l'utilisateur lui envoie tout tel quel.
    L'abonnement tourne sa propre boucle, en texte. Sinon l'image est décrite en LOCAL."""
    if provider in _SUBSCRIPTION_PROVIDERS or not llm_model:
        return False
    try:
        from wama.common.privacy.gate import privacy_gate
        from wama.model_manager.models import AIModel
        key = turn_model_key(provider, llm_model)
        row = AIModel.objects.filter(model_key=key).first()
        return (bool(row and (row.capabilities or {}).get('vision'))
                and (provider in _LOCAL_PROVIDERS or privacy_gate(user, key.partition(':')[0]) is None))
    except Exception:
        logger.debug("[ai_chat] vision de %s inconnue", llm_model, exc_info=True)
        return False


#: Dit au modèle qui prend le relais sans pouvoir recevoir l'image jointe à un résultat.
_PICTURE_GONE = (" [WAMA] The picture that came with this result is not available to you: call the tool "
                 "again to have it described.")


#: Préfixe de la clé d'ESTIMATION d'un tour d'assistant dans l'ETA commune
#: (`eta_estimator`, une ligne par clé et par matériel). Distincte de la clé du modèle :
#: celle-ci porte déjà son débit au JETON (banc), qu'une durée de tour écraserait.
TURN_ETA_PREFIX = 'assistant-turn:'

#: En dessous, pas de décompte : la réponse arrive avant qu'on ait le temps de le lire.
TURN_ETA_MIN_SECONDS = 2.0


def expected_wait(model_key: str) -> float:
    """Attente APPRISE avant le premier texte d'un tour par ce modèle, en secondes — 0 tant
    que rien n'a été mesuré (aucun a priori : un décompte inventé serait pire que pas de
    décompte) ou quand elle est trop courte pour être annoncée."""
    if not model_key:
        return 0.0
    try:
        from wama.model_manager.services.eta_estimator import estimate
        # `model_loaded=True` est ici un SAVOIR, pas une supposition : l'attente apprise d'un tour
        # contient déjà le chargement des tours à froid (`_learn_wait` ne le sépare pas) — l'ajouter
        # selon le gouverneur le compterait deux fois.
        seconds = estimate(TURN_ETA_PREFIX + model_key, size=1, unit='item',
                           model_loaded=True, fallback_seconds=0)
    except Exception:
        return 0.0
    return seconds if seconds >= TURN_ETA_MIN_SECONDS else 0.0


def _learn_wait(model_key: str, seconds: float, user) -> None:
    """Verse l'attente MESURÉE d'un tour à l'ETA commune (moyenne mobile, par matériel ;
    un compte de test n'apprend rien — c'est `record_run` qui l'écarte)."""
    if not model_key or seconds is None:
        return
    try:
        from wama.model_manager.services.eta_estimator import record_run
        record_run(TURN_ETA_PREFIX + model_key, size=1, unit='item',
                   process_seconds=seconds, load_seconds=None, user=user)
    except Exception:
        logger.debug('[ai_chat] attente du tour non apprise', exc_info=True)


def assistant_settings(user) -> dict:
    """Réglages DURABLES de l'assistant pour `user` (brique commune `user_settings`, app
    `assistant`), complétés par les défauts DÉRIVÉS de son schéma."""
    from wama.assistant.params import USER_SETTINGS_DEFAULTS
    from wama.common.utils.user_settings import get_user_app_settings
    if user is None or not getattr(user, 'is_authenticated', False):
        return dict(USER_SETTINGS_DEFAULTS)
    return get_user_app_settings(user, 'assistant', USER_SETTINGS_DEFAULTS)


def check_chat_model(user, model_key: str) -> tuple:
    """Un modèle de conversation est-il CHOISISSABLE par `user` ? `(None, 0)` si oui, sinon
    `(message, statut HTTP)`.

    Domicile unique de la validation (catalogue, puis clés d'API de l'utilisateur pour un modèle
    distant) : la vue des réglages, l'API et la commande `!modele` de la passerelle la partagent —
    refuser ici évite d'enregistrer un choix que chaque tour refuserait ensuite. « auto » passe.

    La règle est celle de la LISTE des modèles de conversation lançables
    (`development_models.launchable`, que lisent aussi les arbitres proposés — `_named_like`) : la
    porte en admettait davantage (mesuré le 2026-12-26 sur le catalogue : 162 lignes d'une AUTRE
    catégorie — vision, voix, diffusion, musique, OCR… — passaient pour un modèle de conversation,
    aucun modèle de conversation n'était hors de la liste). Ici, seulement la RAISON d'un refus.
    """
    from wama.common.utils.auto_model import is_auto
    model_key = (model_key or '').strip()
    if is_auto(model_key):
        return None, 0
    from wama.model_manager.models import AIModel
    from wama.model_manager.services.cloud_models import allowed_cloud_keys
    row = AIModel.objects.filter(model_key=model_key, is_available=True).first()
    if row is None:
        return f"Modèle inconnu du catalogue : {model_key}", 400
    opened = allowed_cloud_keys(user, automatic=False) if row.execution == 'cloud' else set()
    if row.execution == 'cloud' and model_key not in opened:
        # La raison PRÉCISE quand le profil en donne une (`cloud_models.cloud_refusal` : « 100 %
        # local », ou le plafond d'hébergement que la source dépasse) — le message commun faisait
        # conclure à une clé manquante devant un compte dont la clé était bonne (2026-12-25).
        try:
            from wama.model_manager.services.cloud_models import cloud_refusal
            precise = cloud_refusal(user, model_key.partition(':')[0])
        except Exception:
            logger.debug("[ai_chat] raison du refus non précisée", exc_info=True)
            precise = ''
        return (precise or "Ce modèle distant n'est pas ouvert par vos clés d'API, ou votre profil "
                           "est en « 100 % local »."), 403
    from wama.common.services.development_models import launchable
    if not launchable(opened, user, key=model_key):
        return _not_launchable_reason(row, user), 400
    return None, 0


def not_installed_reason(row, user) -> str:
    """Le refus d'un modèle ABSENT, pour les surfaces sans modale (`!modele`, l'API) : ce que la page
    demande au moment du choix (« Installer » ou « Choisir un autre modèle », Fabien, 2026-12-26), dit
    en une phrase — l'installer par l'assistant pour qui en a le droit. Le modèle d'avant reste choisi."""
    from wama.accounts.permissions import can_manage_registries
    how = (f"demandez à l'assistant de l'installer (« cherche et installe {row.name} »)"
           if can_manage_registries(user) else "demandez à un développeur de l'installer")
    return (f"{row.model_key} n'est pas installé : {how}, ou choisissez un autre modèle. "
            "Le modèle actuel reste choisi.")


def _not_launchable_reason(row, user=None) -> str:
    """Pourquoi une ligne du catalogue n'est pas un modèle de conversation LANÇABLE — les champs que
    lit `development_models.launchable`, dans l'ordre où ils se disent à une personne. Une ligne
    que le compte ne voit pas se dit comme une ligne inconnue : le refus ne la révèle pas."""
    from wama.common.services.development_models import CHAT_MODEL_TYPE
    if row.model_type != CHAT_MODEL_TYPE:
        return (f"{row.model_key} n'est pas un modèle de conversation (son type : "
                f"« {row.model_type} »).")
    if row.is_proposed:
        return f"{row.model_key} est proposé au catalogue, pas encore validé."
    if row.execution != 'cloud' and not row.is_downloaded:
        return not_installed_reason(row, user)
    return f"Modèle inconnu du catalogue : {row.model_key}"


def set_chat_model(user, model_key: str) -> dict:
    """Change le modèle de conversation de `user` — le réglage durable `assistant.model`.

    ⚠ Ne touche NI au fil NI à son historique : le moteur est sans état et résout son modèle à
    CHAQUE tour (`resolve_turn_model`), donc le tour suivant continue la même conversation avec
    le nouveau modèle. Le réglage vaut pour toutes les surfaces du compte (web, API, canaux).
    Rend `{'model': clé}` ou `{'error': message, 'status': code}`.
    """
    from wama.common.utils.auto_model import AUTO, is_auto
    from wama.common.utils.user_settings import save_user_app_settings
    model_key = (model_key or '').strip()
    error, code = check_chat_model(user, model_key)
    if error:
        return {'error': error, 'status': code}
    chosen = AUTO if is_auto(model_key) or not model_key else model_key
    save_user_app_settings(user, 'assistant', {'model': chosen})
    return {'model': chosen}


#: Combien de temps l'assistant GARDE le modèle qu'il a tiré (`kept_turn_model`). Décision de
#: Fabien du 2026-12-24 : *« c'est surtout là que les modèles doivent rester les mêmes pour des
#: questions de performance et rapidité de réponse »*. Mesuré le jour même : sans modèle chargé, le
#: lot de l'assistant d'un compte réel gardait qwen3.8 (20,02 Go) ou non selon ce que la carte pouvait
#: libérer à l'instant (`responsive_lot` → `fits_alone`, 2 Go de marge) — 1 tirage sur 10, puis 10
#: sur 10, au même curseur. Une journée au plus : un tirage fait dans un creux de la carte ne fixe
#: pas le petit modèle pour toujours.
KEPT_TURN_MODEL_SECONDS = 24 * 3600


def _kept_turn_key(user, family, intent) -> str:
    """La clé du modèle gardé : par compte, par famille de domaine (le code ne tire pas comme la
    conversation) et par curseur (le déplacer, c'est demander un autre modèle). Sans compte : le
    SYSTÈME, sous sa propre clé (2026-12-25) — un visiteur jamais sous la sienne."""
    owner = 'system' if user is None else (getattr(user, 'pk', None) or 'visitor')
    return f'assistant:kept_turn_model:{owner}:{family or "general"}:{intent}'


def kept_turn_model(key: str) -> str:
    """Le modèle que l'assistant a tiré sous `key` (cache PARTAGÉ : web, API, canaux, workers),
    '' s'il n'en garde aucun."""
    from django.core.cache import cache
    try:
        return cache.get(key) or ''
    except Exception:  # noqa: BLE001 — un cache muet ne coupe pas l'assistant : il retire
        logger.debug('[ai_chat] modèle gardé illisible', exc_info=True)
        return ''


def keep_turn_model(key: str, model_key: str) -> None:
    """Retient `model_key` comme le modèle tiré sous `key`, pour `KEPT_TURN_MODEL_SECONDS`."""
    from django.core.cache import cache
    try:
        cache.set(key, model_key, KEPT_TURN_MODEL_SECONDS)
    except Exception:  # noqa: BLE001
        logger.debug('[ai_chat] modèle gardé non retenu', exc_info=True)


def resolve_turn_model(user, provider=None, model=None, domain=None, quality_intent=None,
                       report=None) -> tuple:
    """(fournisseur, modèle) d'un tour — le fournisseur SE DÉRIVE du modèle, comme partout
    ailleurs dans WAMA (« le MODÈLE porte son moteur »).

    Ordre : ce que la SURFACE impose (API, test) > le RÉGLAGE durable de l'utilisateur > le
    TIRAGE « auto » commun (`auto_model.resolve_model_choice` : domaine déclaré par le schéma de
    l'assistant, curseur de qualité, VRAM libre, modèles distants que SES clés ouvrent). Un modèle
    TIRÉ est GARDÉ tant qu'il reste admissible (`kept_turn_model`, 2026-12-24) : le tirage ne se
    refait que s'il sort du lot (plancher, panne, plus servi sans attendre), si le curseur change,
    ou au bout de `KEPT_TURN_MODEL_SECONDS`.

    `quality_intent` : le curseur de CE tirage, à la place du réglage du compte ; `report` : rempli
    par le tirage — les deux pour la photo des tirages (`draw_snapshot`, 2026-12-16).

    Catalogue muet (première installation, model_manager indisponible) : repli sur le chemin
    local historique, jamais une erreur — un assistant qui ne répond plus vaut moins qu'un
    assistant qui répond avec le modèle par défaut d'Ollama.
    """
    from wama.common.utils.auto_model import AUTO, is_auto, resolve_model_choice

    if model in _LEGACY_ROLES:
        model = None
    if provider:
        return provider, model
    reglages = assistant_settings(user)
    cle = model or reglages.get('model') or AUTO
    # ⚠ Le BRIDAGE du domaine de développement (22/09 : modèle de niveau dev imposé, réflexion
    # forcée) est LEVÉ le 2026-10-12 — décision de Fabien : « il valait tant qu'on n'avait pas
    # d'API souveraine ; maintenant qu'on a Albert et ILaaS, on peut le lever ». Mesuré le même
    # jour (fil Discord #43) : un seul `dev_run_role` faisait passer la conversation d'Albert
    # (quelques secondes) au modèle local de niveau dev, réflexion imposée — 2 min 49 au premier
    # appel, puis un délai dépassé. La conversation garde désormais SON modèle ; le niveau dev
    # reste exigé là où le code s'ÉCRIT : les rôles wama-dev-ai, en tâche de fond
    # (`development_models.development_model`, lu par `role_utils.resolve_model`).
    if is_auto(cle):
        try:
            from wama.common.services.development_models import agent_draw
            from wama.common.utils.assistant_skills import resolve_domain
            # Le DOMAINE d'intervention déclare la compétence à privilégier (dev → 'coding') :
            # le tirage classe alors sur CE sous-indice de banc quand tout le lot le porte.
            family = resolve_domain(domain).benchmark_family or None
            # « Cloud si WAMA est saturé » (2026-12-14) : ses distants entrent au lot du plancher,
            # et le tirage ne les retient que si le modèle local tiré est saturé
            # (`auto_model.relieved_by_cloud`) — la lecture commune `agent_draw`.
            # Tour CONNECTÉ = tour OUTILLÉ : le tirage est borné au plancher de l'assistant
            # outillé (`development_models.AGENT_CODING_FLOOR`, 29/09) — sous lui, le modèle
            # annonce des tâches qu'il n'a pas lancées (mesuré sur Discord, 22, 23 et 27/09).
            floor, lot, kept_key = {}, [], ''
            intent = reglages.get('quality_intent') if quality_intent is None else quality_intent
            # SANS COMPTE (le SYSTÈME), la même lecture (décision de Fabien du 2026-12-25 : « aligne
            # aussi le tirage du tour système ») : il sautait `agent_draw`, donc son plancher et le lot
            # « servi sans attendre », et ne gardait pas son modèle. `agent_draw(None)` lit les clés
            # d'instance partagées (ILaaS) ; le modèle gardé l'est sous la clé « system ».
            lot, cloud, saturation = agent_draw(user)
            relief_only = set(saturation) - set(cloud)
            kept_key = _kept_turn_key(user, family, intent)
            kept = kept_turn_model(kept_key)
            # Un local gardé ne ferme pas la porte à un distant admis du lot : « un distant admis
            # gagne sur un local » (2026-12-24) vaut aussi pour le modèle gardé.
            remote_waits = kept not in cloud and any(k in cloud for k in lot)
            if kept and kept in lot and kept not in relief_only and not remote_waits:
                # L'assistant GARDE le modèle qu'il a tiré tant qu'il reste admissible (au
                # plancher, pas en panne, servi sans attendre : `responsive_lot`) — décision de
                # Fabien du 2026-12-24. Les distants « si saturé » restent pour la relève.
                floor['candidates'] = [kept] + [k for k in lot if k in relief_only]
                if report is not None:
                    report['kept'] = kept
            elif lot:
                floor['candidates'] = lot
            else:
                logger.warning("[ai_chat] aucun modèle au plancher de l'assistant outillé — "
                               "tirage non borné, le contrôle de sortie reste seul garde")
            if report is not None:
                floor['report'] = report
            cle = resolve_model_choice(AUTO, app_id='assistant', requires=['completion'],
                                       quality_intent=intent,
                                       benchmark_family=family,
                                       cloud_keys=cloud, saturation_keys=saturation,
                                       user=user, **floor) or ''
            # Retenu : un modèle du lot, jamais un distant pris pour la seule relève d'une saturation
            # (le tour suivant revient au local dès qu'elle passe).
            if kept_key and cle in lot and cle not in relief_only:
                keep_turn_model(kept_key, cle)
        except Exception:
            logger.debug('[ai_chat] tirage automatique indisponible', exc_info=True)
            cle = ''
    if not cle:
        return 'wama-dev-ai', None
    source, _, model_id = str(cle).partition(':')
    return SOURCE_PROVIDERS.get(source, 'wama-dev-ai'), (model_id or None)


#: Fraction de la fenêtre annoncée qu'on s'autorise à remplir : l'estimation en caractères est
#: grossière et le prompt système s'ajoute au fil de la conversation.
_MARGE_CONTEXTE = 0.6


def _window_chars(model_key: str, downloaded: bool = False) -> int | None:
    """La fenêtre de contexte du modèle `model_key` du catalogue, en caractères (`context_length`
    × 4 × `_MARGE_CONTEXTE`), LOCAL OU DISTANT ; None quand le catalogue ne la connaît pas (ILaaS
    n'en publie pas). La fenêtre d'un distant est lue depuis le 2026-12-14 dans la liste de son
    fournisseur (`cloud_models.list_remote_models`)."""
    try:
        from wama.model_manager.models import AIModel
        rows = AIModel.objects.filter(model_key=model_key)
        m = (rows.filter(is_downloaded=True) if downloaded else rows).first()
        ctx = (m.capabilities or {}).get('context_length') if m else None
        if ctx:
            return int(ctx * 4 * _MARGE_CONTEXTE)
    except Exception:
        logger.debug("[ai_chat] fenêtre de contexte indisponible pour %s", model_key, exc_info=True)
    return None


def _build_wama_context(user) -> str:
    """
    Build a short WAMA status string to inject into the system prompt.
    Tells the assistant about current queue state without revealing sensitive data.
    """
    try:
        from wama.common.app_registry import APP_CATALOG, app_identity
        from wama.common.utils.app_modes import surface_app
        from wama.common.utils.detail_registry import DetailRegistry
        lines = []
        # Les ÉLÉMENTS que WAMA déclare (`DetailRegistry` : une surface par modèle d'élément, le
        # domaine audio de l'enhancer compris), hors jumelles de bac à sable (2026-11-17). Une
        # liste écrite ici à la main appelait `get_model('wama.<app>', …)` — un label POINTÉ, donc
        # `LookupError` à chaque app, avalée : l'assistant lisait toujours « files vides » ; elle
        # nommait aussi `Generation` pour l'imager et ignorait cinq apps et le domaine audio.
        for surface in DetailRegistry.registered_apps():
            owner = surface_app(surface)
            if owner not in APP_CATALOG or (APP_CATALOG.get(owner) or {}).get('sandbox'):
                continue
            app_label = app_identity(surface)['label']
            try:
                model = DetailRegistry.get(surface)['model']
                if not {'user', 'status'} <= {f.name for f in model._meta.fields}:
                    continue
                from wama.common.services.process_runs import OPEN_STATES
                pending = model.objects.filter(user=user, status='PENDING').count()
                running = model.objects.filter(user=user, status__in=[*OPEN_STATES, 'processing']).count()
                # `ERROR`/`error` retirés le 2026-09-18 : mesuré à zéro ligne sur les 18 modèles
                # portant un `status`. `failed` reste — c'est le vocabulaire vivant du Lab.
                failed  = model.objects.filter(user=user, status__in=['FAILURE', 'failed']).count()
                if pending or running or failed:
                    parts = []
                    if pending: parts.append(f"{pending} en attente")
                    if running: parts.append(f"{running} en cours")
                    if failed:  parts.append(f"{failed} en erreur")
                    lines.append(f"  - {app_label}: {', '.join(parts)}")
            except Exception:
                pass
        if lines:
            return "\n\nÉtat actuel des files WAMA (utilisateur connecté):\n" + "\n".join(lines)
        return "\n\nToutes les files WAMA sont vides pour cet utilisateur."
    except Exception:
        return ""


def _context_chars(messages: list) -> int:
    """La taille d'une conversation en caractères — l'estimation que la bascule compare à la
    fenêtre (~4 caractères par jeton)."""
    return sum(len(m.get('content', '')) for m in messages)


def _wider_model(user, model_key: str, needed: int, domain=None) -> tuple | None:
    """(fournisseur, modèle) qui RELAIE un tour TIRÉ, local ou distant, dont la conversation (`needed` caractères)
    dépasse la fenêtre de `model_key` : le tirage du tour REJOUÉ (`resolve_model_choice`, même lot
    au plancher de l'assistant outillé, mêmes distants ouverts par le profil, même domaine et même
    curseur), borné aux modèles dont la fenêtre CONNUE tient la conversation. None sans candidat :
    le tour garde son modèle, et le fournisseur dira la conversation trop longue.

    BASCULE DE FENÊTRE, côté DISTANT (2026-12-14). Décidée par Fabien le 2026-09-23 « en local et
    sur le cloud » (`WAMA_HARNESS §9` chantier 1) ; seule la borne des résultats d'outils l'avait
    été pour les deux, la bascule restait sous `if local`. Un local et un distant se jugent ici à la
    même fenêtre, lue au catalogue (`_window_chars`). Depuis le 2026-12-24 (`REMOVAL_LEDGER R321`),
    c'est la SEULE bascule de fenêtre, appelée par `_window_relay` pour un modèle tiré : un modèle
    choisi garde son modèle. Sans compte (le SYSTÈME, `user=None`), la même bascule, sur
    ce que ses clés d'instance partagées ouvrent (`allowed_cloud_keys(None)`, ILaaS) — décision de
    Fabien du 2026-12-24 : le tour sans compte tirait ILaaS sans pouvoir en sortir quand il sature."""
    try:
        from wama.common.services.development_models import agent_draw
        from wama.common.utils.assistant_skills import resolve_domain
        from wama.common.utils.auto_model import AUTO, resolve_model_choice
        # Le lot du TOUR (`agent_draw`, distants « si saturé » compris — revérification du
        # 2026-12-15 : le relais tirait sans eux, le tour avec).
        lot, cloud, saturation = agent_draw(user)
        lot = [key for key in lot
               if key != model_key
               and (_window_chars(key, downloaded=key.startswith('ollama:')) or 0) >= needed]
        if not [key for key in lot if key not in saturation]:
            return None
        key = resolve_model_choice(AUTO, app_id='assistant', requires=['completion'],
                                   quality_intent=assistant_settings(user).get('quality_intent'),
                                   benchmark_family=resolve_domain(domain).benchmark_family or None,
                                   cloud_keys=cloud, saturation_keys=saturation, user=user,
                                   candidates=lot) or ''
    except Exception:
        logger.debug('[ai_chat] relais de fenêtre indisponible', exc_info=True)
        return None
    source, _, model_id = str(key).partition(':')
    return (SOURCE_PROVIDERS.get(source, 'wama-dev-ai'), model_id) if model_id else None


# ---------------------------------------------------------------------------
# Appels LLM
# ---------------------------------------------------------------------------

#: Position NOMMÉE du curseur Rapide ↔ Qualité à partir de laquelle la RÉFLEXION du modèle
#: (`think`, Ollama) est demandée — la déclinaison à paliers commune (`preset_key_for_intent` :
#: fast 15 / balanced 50 / quality 85), pas un seuil de plus. MESURÉ le 2026-09-22 sur
#: `qwen3.5:4b` chaud, même message : 12,7 s avec réflexion (1 908 jetons dont 7 354 caractères
#: de « pensée » pour 244 de réponse) contre 2,4 s sans — ×5. Le défaut du curseur (50,
#: « balanced ») reste donc SANS réflexion ; qui pousse vers « Qualité » la retrouve. Vérifié le
#: même jour : un modèle SANS la capacité `thinking` (glm-ocr) accepte `think:false` sans erreur.
THINKING_PRESET = 'quality'


def thinking_wanted(quality_intent) -> bool:
    """La réflexion du modèle est-elle demandée pour ce réglage de curseur ?"""
    from wama.common.utils.auto_model import preset_key_for_intent
    try:
        return preset_key_for_intent(quality_intent) == THINKING_PRESET
    except Exception:
        return False


#: Le cran du curseur où « auto » propose les SOUS-AGENTS — celui de la réflexion : deux leviers
#: d'EFFORT, une seule intention (`WAMA_HARNESS §7.4` étape 5, décision de Fabien du 29/10).
DELEGATION_PRESET = THINKING_PRESET


def delegation_wanted(settings: dict) -> bool:
    """Les sous-agents sont-ils proposés au modèle ? Le geste commun « auto + curseur + manuel » :
    « toujours » et « jamais » tranchent, « auto » suit le curseur Rapide ↔ Qualité. C'est ensuite
    le MODÈLE qui décide d'y recourir, selon la tâche (règles d'effort de `delegate`).

    L'ancien interrupteur (booléen, jusqu'au 29/10 au soir) : allumé vaut « toujours » ; éteint
    était son défaut, il vaut « auto » — « jamais » n'existait pas, personne ne l'a choisi. Une
    valeur inconnue vaut « auto », comme la voix du composer (`vocals.normalize`)."""
    from wama.assistant.params import SUB_AGENTS_ALWAYS, SUB_AGENTS_NEVER
    from wama.common.utils.auto_model import preset_key_for_intent
    choice = (settings or {}).get('sub_agents')
    if choice is True or choice == SUB_AGENTS_ALWAYS:
        return True
    if choice == SUB_AGENTS_NEVER:
        return False
    try:
        return preset_key_for_intent((settings or {}).get('quality_intent')) == DELEGATION_PRESET
    except Exception:
        return False


#: Le plafond d'UNE réponse du modèle, réflexion comprise, en jetons. Un tour du concile lit le
#: sien à la page des limites (`accounts.limits.COUNCIL_REPLY_TOKENS`, 2026-12-14) ; 0 = sans plafond.
REPLY_TOKENS = 4096


def _ollama_call(messages: list, ollama_model: str, think: bool = None, on_delta=None,
                 temperature: float | None = None, seed: int | None = None,
                 top_p: float | None = None, reply_tokens: int = REPLY_TOKENS) -> tuple:
    """
    Low-level Ollama POST.

    `reply_tokens` : le plafond de la réponse (`REPLY_TOKENS`) ; 0 = sans plafond (-1 pour Ollama).

    `think` : None = défaut du modèle (réflexion ON pour les modèles qui la portent) ; False la
    coupe ; True la demande. Dérivé du curseur par `thinking_wanted`, jamais figé ici.

    `temperature` : le réglage de l'utilisateur (`assistant/params.py`) ; None = celle du MODÈLE,
    rien n'est envoyé. C'était 0,7 imposé jusqu'au 2026-10-21 — contre l'éditeur de gemma4 et
    qwen3.5, qui publient 1 — et réglable nulle part. `seed`, `top_p` (2026-10-22) : même règle.

    `on_delta(fragment)` : si fourni, chaque fragment est remis à l'appelant au fil de l'eau —
    levier 5 de `WAMA_LLM §1bis`. La réponse est demandée en flux DANS TOUS LES CAS (cf. le
    corps) : sans écouteur, les fragments sont jetés et seul le texte entier revient.

    Returns:
        (text: str, usage: dict) on success
        (None, error_dict) on failure
    """
    import httpx

    # Résolution par la BRIQUE COMMUNE, comme les 8 autres consommateurs d'Ollama
    # (`llm_utils`, `memory/embed`, `model_registry`, `vision_probe`…). Elle détecte WSL2 et
    # calcule la passerelle de l'hôte Windows toute seule.
    #
    # ⚠ Le repli codé en dur sur `127.0.0.1` était juste en apparence : sous WSL2 cette adresse
    # désigne la VM, pas l'hôte où tourne Ollama. L'assistant ne fonctionnait donc que parce que
    # `start_wama_prod.sh:44` exporte `OLLAMA_HOST` — n'importe quel autre contexte (commande de
    # gestion, cron, test, shell) tombait sur un 503, alors que tous les autres appelants
    # marchaient partout. Constaté le 2026-08-21 en testant l'assistant hors du script.
    # ⚠ On lit l'ENV, pas `settings.OLLAMA_HOST` : ce réglage vaut
    # `os.environ.get('OLLAMA_HOST', 'http://127.0.0.1:11434')` (settings.py:661), donc il n'est
    # JAMAIS vide — un `or` dessus retomberait toujours sur le mauvais défaut au lieu de laisser
    # la brique répondre. Une valeur explicitement exportée continue de gagner.
    from wama.common.utils.ollama_host import measured_load, ollama_base

    ollama_host = (os.environ.get('OLLAMA_HOST') or ollama_base()).rstrip('/')
    ollama_url = f"{ollama_host}/api/chat"

    # TOUJOURS EN FLUX, avec ou sans écouteur (2026-10-12, fil Discord #43). Sans flux, le délai
    # de 180 s du client plafonnait la génération ENTIÈRE, réflexion comprise : un tour local de
    # niveau dev (réflexion imposée, `DEV_QUALITY_INTENT`) mourait sur « délai dépassé » après
    # 3 min pile — mesuré à 15:17→15:20 dans les journaux d'Ollama —, alors que le MÊME tour sur
    # le web, en flux, n'était coupé que par 180 s de SILENCE. Le flux ne coûte rien de visible :
    # sans écouteur, les fragments sont simplement jetés, et le texte rendu est le même.
    payload = {
        "model": ollama_model,
        "messages": messages,
        "options": {"num_predict": reply_tokens or -1,
                    **({"temperature": temperature} if temperature is not None else {}),
                    **({"seed": int(seed)} if seed is not None else {}),
                    **({"top_p": top_p} if top_p is not None else {})},
        "stream": True,
    }
    if think is not None:
        payload["think"] = bool(think)
    try:
        # Le tour GARDE le modèle (aucun `keep_alive` : le défaut d'Ollama) — son chargement se
        # mesure à la carte et rend son empreinte au catalogue (2026-10-20).
        return measured_load(ollama_model, lambda: _ollama_stream(
            ollama_url, payload, on_delta or (lambda _fragment: None)))
    except httpx.ConnectError as e:
        # Le RÉGLAGE (sans la réécriture WSL2) — c'est lui que l'utilisateur peut corriger.
        from wama.common.external_sources import base_url
        host_cfg = base_url('ollama')
        _note_local_outage(e, ollama_model)
        return None, {
            'error': (
                f'Ollama inaccessible à {ollama_url}. '
                f'Vérifiez que Ollama est démarré (ollama serve) et que OLLAMA_HOST '
                f'pointe sur la bonne adresse (actuel : {host_cfg}).'
            ),
            'status': 503,
        }
    except httpx.TimeoutException as e:
        # En flux, ce délai mesure un SILENCE de 180 s (aucun fragment, réflexion comprise) — pas
        # une génération longue : chargement du modèle, ou GPU tenu par une autre tâche.
        _note_local_outage(e, ollama_model)
        return None, {'error': "Ollama : aucune réponse depuis 3 min. Le modèle est peut-être "
                               "en cours de chargement, ou le GPU occupé par une autre tâche.",
                      'status': 504}
    except Exception as e:
        logger.error(f"Ollama error: {e}")
        return None, {'error': f'Ollama error: {e}', 'status': 500}


def _note_local_outage(exc, ollama_model: str | None) -> None:
    """Un tour LOCAL sans réponse se note comme la panne d'un distant, par la note commune
    (`llm_utils.note_provider_failure`, qui classe l'échec : connexion refusée → Ollama entier,
    silence → le modèle seul). Le relais (`_failover_target`) la lit et le lot de l'assistant
    (`development_models.responsive_lot`) écarte le modèle le temps de la note (décision de Fabien du
    2026-12-21 : un tour local mort sur 180 s de silence finissait en erreur, sans relais). Le flux
    de ce tour (`_ollama_stream`) est le seul appel à Ollama qui ne passe pas par `ollama_chat`."""
    from wama.common.utils.llm_utils import note_provider_failure
    note_provider_failure('ollama', exc, 0.0, None, str(ollama_model or ''))


#: Les erreurs de l'analyseur d'appels d'outil d'OLLAMA (son format natif gemma4 : `call:<nom>{…}`),
#: mesurées le 2026-12-09 au navigateur (`gemma4:12b`, tours 1116, 1118, 1126) : le modèle a
#: commencé un appel dans sa forme native, mal écrit, et Ollama coupe le tour au lieu de rendre le
#: texte. C'est un APPEL MAL FORMÉ, pas une panne du fournisseur — la boucle le traite comme tel.
_OLLAMA_CALL_PARSE_ERROR = re.compile(r"expected .*(?:'call:'|tool call)")


def _ollama_error(body: str, status: int) -> dict:
    """L'erreur d'un tour Ollama ; `malformed_call` quand c'est son analyseur d'appels d'outil qui
    a refusé ce que le modèle écrivait (`_OLLAMA_CALL_PARSE_ERROR`)."""
    error = {'error': f'Ollama error: {body}', 'status': status}
    if _OLLAMA_CALL_PARSE_ERROR.search(body or ''):
        error['malformed_call'] = True
    return error


def _ollama_stream(ollama_url: str, payload: dict, on_delta) -> tuple:
    """Un tour Ollama EN FLUX : les fragments partent à `on_delta` au fil de l'eau, et la
    fonction rend le même couple `(texte complet, usage)` que la voie synchrone — l'appelant
    n'a donc rien d'autre à changer, et la boucle à outils continue de raisonner sur un texte
    entier.

    ⚠ Le texte accumulé ici est le texte BRUT : c'est l'appelant qui décide ce qui s'AFFICHE
    (un appel d'outil et un bloc de réflexion n'ont rien à faire à l'écran) — cf. `_TokenGate`.
    """
    import httpx

    chunks, usage, done = [], {'input_tokens': 0, 'output_tokens': 0}, False
    with httpx.Client(timeout=180.0, trust_env=False) as client:
        with client.stream('POST', ollama_url, json=payload) as resp:
            if resp.status_code != 200:
                resp.read()
                return None, _ollama_error(resp.text, resp.status_code)
            for line in resp.iter_lines():
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:      # ligne partielle : Ollama émet un JSON par ligne
                    continue
                if data.get('error'):
                    # Une erreur EN COURS de flux (2026-12-14) : la ligne n'a pas de `message`, et
                    # elle était sautée — le texte partiel revenait comme une réponse complète.
                    return None, _ollama_error(json.dumps({'error': data['error']}), 500)
                fragment = (data.get('message') or {}).get('content') or ''
                if fragment:
                    chunks.append(fragment)
                    on_delta(fragment)
                if data.get('done'):
                    done = True
                    usage = {'input_tokens': data.get('prompt_eval_count', 0),
                             'output_tokens': data.get('eval_count', 0)}
                    from wama.common.utils.ollama_host import learn_load
                    learn_load(payload.get('model'), data)
    if not done:
        # Clos sans le message de fin (2026-12-27) : Ollama s'est arrêté en route — la même règle que
        # `llm_utils._stream_chat`, le début reçu n'est pas une réponse.
        from wama.common.utils.network_retry import LOCAL_CUT_TEXT
        return None, _ollama_error(LOCAL_CUT_TEXT, 503)
    return ''.join(chunks), usage


class _TokenGate:
    """Décide, AU FIL DE L'EAU, ce qu'un fragment a le droit de montrer à l'écran.

    Trois choses arrivent par le même canal et une seule doit s'afficher :
      • la RÉFLEXION du modèle (`<think>…</think>`) — elle vaut 7 354 caractères pour 244 de
        réponse sur un tour mesuré : l'afficher noierait la réponse ;
      • un APPEL D'OUTIL (`{"tool": …}`) — c'est un ordre, pas une phrase ; l'afficher ferait
        lire du JSON à l'utilisateur, puis disparaître ;
      • la RÉPONSE, la seule attendue.

    ⚠ La décision doit se prendre SANS attendre la fin, sinon il n'y a plus de flux. D'où
    l'attente prudente au DÉBUT de chaque itération : tant que le premier caractère utile n'est
    pas connu, on retient. Un `{` ouvre un appel d'outil et ferme le robinet pour cette
    itération entière ; tout autre caractère l'ouvre définitivement. C'est décidable sur UN
    caractère, et c'est ce qui rend le filtre possible en flux.
    """

    def __init__(self, emit):
        self._emit = emit
        self._buffer = ''
        self._decided = False
        self._muted = False
        self._in_think = False

    def feed(self, fragment: str) -> None:
        self._buffer += fragment
        if self._in_think:
            fin = self._buffer.find('</think>')
            if fin < 0:
                return
            self._buffer = self._buffer[fin + len('</think>'):]
            self._in_think = False
        if not self._decided:
            rest = self._buffer.lstrip()
            if rest.startswith('<think>'):
                self._in_think = True
                self._buffer = rest[len('<think>'):]
                return self.feed('')
            # `<` seul peut être le début de `<think>` : on attend d'en savoir plus.
            if not rest or (rest[0] == '<' and not rest.startswith('<think>')
                            and len(rest) < len('<think>')):
                return
            self._decided = True
            self._muted = rest[0] == '{'
            self._buffer = rest
        if self._muted or not self._buffer:
            return
        # Robinet OUVERT — mais un appel d'outil peut encore SUIVRE une phrase d'annonce
        # (« Je vérifie vos fichiers. {"tool": …} » — mesuré le 2026-10-04 sur un modèle
        # distant : le JSON partait à l'écran, et la voix l'aurait lu). On laisse donc passer le
        # texte jusqu'à une accolade, et l'on retient celle-ci le temps de savoir : dès que ce
        # qui la suit est l'ouverture d'un appel d'outil, le reste de l'itération est muet.
        while self._buffer:
            brace = self._buffer.find('{')
            if brace < 0:
                self._emit(self._buffer)
                self._buffer = ''
                return
            if brace > 0:
                self._emit(self._buffer[:brace])
                self._buffer = self._buffer[brace:]
            compact = ''.join(self._buffer.split())
            if compact.startswith(self.TOOL_CALL_OPENING):
                self._muted = True
                self._buffer = ''
                return
            if self.TOOL_CALL_OPENING.startswith(compact):
                return                      # pas encore assez de caractères pour trancher
            self._emit(self._buffer[0])     # une accolade ordinaire : elle passe
            self._buffer = self._buffer[1:]

    #: Ouverture d'un appel d'outil, blancs retirés (`_parse_tool_call` lit ce format).
    TOOL_CALL_OPENING = '{"tool"'

    def close(self) -> None:
        """Fin d'itération : ce qui restait en attente part, sauf si l'itération était muette."""
        if self._decided and not self._muted and self._buffer:
            self._emit(self._buffer)
        self._buffer = ''


def _claude_code_call(messages: list, user=None, model: str = '', wama_tools: bool = True) -> tuple:
    """
    Un tour SUR L'ABONNEMENT, via le CLI Claude Code headless.

    ⚠⚠ CE QU'IL FAUT SAVOIR AVANT DE S'EN SERVIR — deux propriétés qui ne se voient pas :

    1. **`claude -p` est SANS ÉTAT.** Chaque appel est un process NEUF, sans mémoire du
       précédent : `demander()` fait un `subprocess.run`, jamais un `--resume`. L'historique
       est donc replié dans le prompt ici — sinon l'assistant serait amnésique d'un message
       à l'autre alors que la surface affiche un fil continu.
    2. **Le coût dépend du CACHE, pas du nombre d'appels** (mesuré le 31/08, cf.
       `claude_code.py`) : le cache de prompt (TTL 1 h) traverse les invocations, donc un
       appel à cache chaud coûte ~0,03 $ contre ~0,54 $ à froid. Ce qui coûte est le premier
       appel après une heure de silence — pas le fait d'enchaîner. ⚠ `--resume` a été testé
       pour amortir ce coût et **réfuté** : la session reprise construit un préfixe différent
       et rate le cache partagé (0,39 $, soit douze fois un appel frais à cache chaud).

    ⚠ DEUX jeux d'outils se superposent sur ce chemin, et c'est à connaître. La boucle
    agentique de `run_assistant_turn` reste CÂBLÉE pour tous les fournisseurs — le prompt
    d'outils est injecté et un appel émis serait exécuté. Mais Claude Code tourne SA propre
    boucle et rend un texte final. Depuis le 2026-10-23, cette boucle-là voit les outils de WAMA :
    le CLI reçoit la surface `wama` du serveur MCP (`claude_code.prepare`, `--mcp-config`), pour le
    compte de l'utilisateur et par la porte `execute_tool` — un « ajoute ce fichier à l'imager »
    s'exécute donc DANS l'appel, comme chez les autres fournisseurs (ROADMAP §8d 5). Jusque-là il
    ne voyait que ses propres outils (lecture du dépôt).
    """
    from wama.common.services.claude_code import ClaudeCodeIndisponible, demander

    morceaux = []
    for tour in messages or []:
        contenu = (tour.get('content') or '').strip()
        if not contenu:
            continue
        role = tour.get('role')
        if role == 'system':
            morceaux.append(contenu)
        elif role == 'assistant':
            morceaux.append(f"[Assistant] {contenu}")
        else:
            morceaux.append(f"[Utilisateur] {contenu}")

    # Le MODÈLE choisi au sélecteur (`claude_code:opus` → `opus`) part au CLI ; jusqu'au
    # 2026-10-04 il était abandonné ici — « le modèle porte son moteur » s'arrêtait à la porte.
    try:
        # Sans outil (`wama_tools=False`, l'arbitre d'un council) : ni la surface MCP de WAMA, ni
        # outil autorisé — il juge ce qu'on lui donne. Seules les lectures que le CLI s'accorde
        # sans permission restent possibles ; aucune écriture, aucune action dans WAMA.
        resultat = demander('\n\n'.join(morceaux), user=user, model=model or '',
                            **({} if wama_tools else {'outils': (), 'mcp': False}))
    except ClaudeCodeIndisponible as e:
        return None, {'error': str(e), 'status': 503}

    if not resultat.get('success'):
        return None, {'error': resultat.get('error', 'échec inconnu'), 'status': 502}

    # `cost_usd` est un ÉQUIVALENT-API rapporté par le CLI, PAS un débit : sur abonnement la
    # dépense s'impute au crédit inclus. Remonté quand même — c'est le bon indicateur
    # RELATIF pour comparer deux tâches, et le seul signal que ce chemin n'est pas gratuit.
    # `model_used` : le modèle RÉELLEMENT servi (lu dans la réponse du CLI) — l'étiquette du
    # tour le montre, un alias ou « défaut » ne disant pas quelle version a répondu.
    return resultat.get('texte', ''), {'input_tokens': 0, 'output_tokens': 0,
                                       'cost_usd': resultat.get('cout_usd'),
                                       'model_used': resultat.get('modele') or ''}


def _llm_call(messages: list, llm_model: str | None, provider: str, user=None,
              think: bool = None, on_delta=None, tools: list | None = None,
              rate_limit_wait: bool = True, temperature: float | None = None,
              seed: int | None = None, top_p: float | None = None,
              wama_tools: bool = True, reply_tokens: int = REPLY_TOKENS) -> tuple:
    """
    Un tour de LLM, quel que soit le fournisseur.

    `think` (réflexion du modèle) vient du curseur de l'utilisateur, local comme distant.
    Chemin local (`wama-dev-ai`/`ollama`) : `_ollama_call` — usage tokens compris.
    Chemin cloud : `llm_chat()` (LiteLLM, brique commune), qui ne traduit `think=False` que pour un
    modèle dont la source déclare l'effort qui coupe la réflexion (2026-11-02) ; l'abonnement ne
    le reçoit pas (le CLI ne le prend pas). Le modèle par défaut du fournisseur
    vient de `llm_chat` (jamais figé ici). L'usage n'est pas remonté par `llm_chat` (contrat
    (text, err)) → compté à 0, assumé tant que le besoin ne l'exige pas.

    Clé d'un fournisseur déclaré dans `external_sources` (Albert, API Anthropic) : celle de
    l'UTILISATEUR, jamais la clé d'instance du `.env` (décision de Fabien du 15/09 — quotas
    répartis) ; l'abonnement suit la même règle (jeton personnel, `claude_code.demander`). Sans
    utilisateur (`user=None`), la clé d'instance sert. Les fournisseurs sans source déclarée
    (OpenAI…) lisent encore l'environnement.

    `tools` : la déclaration NATIVE des outils (`_native_tool_specs`), pour un fournisseur déclaré
    qui l'accepte — son appel revient dans la forme texte que la boucle lit déjà.

    `rate_limit_wait` : faux quand le tour peut BASCULER (modèle tiré, `_failover_target`) — un
    429 échoue alors sans l'attente d'une minute.

    `temperature` : le réglage de l'utilisateur, None = celle du modèle — transmise à tout
    fournisseur sauf l'abonnement (le CLI ne la prend pas ; sa fiche le dit, `params` vide).
    `seed`, `top_p` (2026-10-22) : la même règle — `llm_chat` ne les envoie qu'où la fiche les dit.

    `wama_tools` : faux pour un tour SANS AUCUN outil (l'arbitre d'un council) — sur l'abonnement,
    le CLI ne reçoit alors pas la surface MCP de WAMA ; ailleurs, la boucle n'annonce déjà rien.

    `reply_tokens` : le plafond d'une réponse (`REPLY_TOKENS`), 0 = sans plafond — ni local ni
    distant n'en reçoit alors (l'abonnement n'en reçoit jamais).

    Returns:
        (text, usage_dict) on success · (None, error_dict) on failure. Distant : `usage_dict` porte
        `cut: True` quand la réponse s'est arrêtée au plafond de longueur (`llm_chat(outcome=…)`).
    """
    if provider in _LOCAL_PROVIDERS:
        # Flux LOCAL : `_ollama_stream`. Le flux d'un fournisseur DÉCLARÉ (Albert, API
        # Anthropic) passe plus bas par `chat_with_source(on_delta=…)` depuis le 2026-10-04.
        # Seul l'abonnement Claude Code reste synchrone : il lance un process qui finit avant
        # de parler.
        return _ollama_call(messages, llm_model, think=think, on_delta=on_delta,
                            temperature=temperature, seed=seed, top_p=top_p,
                            reply_tokens=reply_tokens)

    if provider in _SUBSCRIPTION_PROVIDERS:
        return _claude_code_call(messages, user=user, model=llm_model or '', wama_tools=wama_tools)

    from wama.common import external_sources
    from wama.common.utils.llm_utils import chat_with_source, llm_chat
    llm_provider = _PROVIDER_ALIAS.get(provider, provider)
    outcome = {}
    # Fournisseur DÉCLARÉ (source `llm` : Albert, API Anthropic…) → clé personnelle exigée.
    source = external_sources.by_key().get(llm_provider)
    # ⚠ Un fournisseur NON déclaré (`openai`, `mistral`…) n'a ni clé personnelle ni garde « 100 %
    # local » : pour un utilisateur, LiteLLM se serait replié sur la clé d'instance de
    # l'environnement (trou mesuré par la cartographie du 15/09, atteignable par l'API v1). Il est
    # refusé ; sans utilisateur (rôles en ligne de commande), le chemin d'instance reste ouvert.
    if (user is not None and getattr(user, 'is_authenticated', False)
            and (source is None or source.kind != 'llm')):
        return None, {'error': f"Fournisseur « {provider} » non déclaré dans WAMA : choisissez un "
                               "fournisseur proposé par le sélecteur.", 'status': 400}
    if source and source.kind == 'llm':
        # Fournisseur déclaré : la brique COMMUNE (garde + clé de l'utilisateur), partagée avec les
        # apps qui appellent un LLM par une clé de catalogue (`chat_with_catalog_model`, 2026-10-01).
        from wama.model_manager.services.cloud_models import CloudAccessRefused
        try:
            text, err = chat_with_source(source.key, llm_model, messages, user=user,
                                         num_predict=reply_tokens or None, think=think,
                                         timeout=180.0,
                                         on_delta=on_delta, tools=tools,
                                         rate_limit_wait=rate_limit_wait,
                                         temperature=temperature, seed=seed, top_p=top_p,
                                         outcome=outcome)
        except CloudAccessRefused as e:
            return None, {'error': str(e), 'status': e.status}
    else:
        # Non déclaré : seulement sans utilisateur (refusé plus haut sinon) — clé d'instance.
        text, err = llm_chat(messages, model=llm_model, provider=llm_provider,
                             num_predict=reply_tokens or None, think=think, timeout=180.0,
                             temperature=temperature,
                             seed=seed, top_p=top_p, outcome=outcome)
    if text is None:
        from wama.common.utils.llm_utils import EMPTY_RESPONSE_ERROR
        if err == EMPTY_RESPONSE_ERROR:
            # Répondu SANS texte n'est pas une panne : la boucle le traite comme une réponse vide
            # (un nouvel essai). Jusqu'au 2026-10-10, un 502 terminait le tour.
            return '', {'input_tokens': 0, 'output_tokens': 0}
        return None, {'error': err or 'LLM error', 'status': 502, **outcome}
    # `cut` : la réponse s'est arrêtée au plafond de 4 096 jetons (réflexion comprise) — le tour
    # demande la suite (`run_assistant_turn`).
    return text, {'input_tokens': 0, 'output_tokens': 0, **outcome}


def _provider_source(provider) -> str:
    """Source du CATALOGUE d'un fournisseur de tour (`ollama` pour le local) — sens inverse de
    `SOURCE_PROVIDERS`, la règle de `turn_model_key`."""
    return 'ollama' if provider in _LOCAL_PROVIDERS else PROVIDER_SOURCES.get(provider, provider)


def _turn_is_drawn(user, provider, model) -> bool:
    """Le modèle du tour est-il TIRÉ (« auto ») plutôt que CHOISI ? Mêmes règles que
    `resolve_turn_model` : ce que la surface impose, sinon le réglage durable de l'utilisateur."""
    if provider:
        return False
    from wama.common.utils.auto_model import AUTO, is_auto
    if model in _LEGACY_ROLES:
        model = None
    return is_auto(model or assistant_settings(user).get('model') or AUTO)


def _failover_target(user, provider, domain, tried, model=None) -> tuple | None:
    """Après un échec du tour : (motif, fournisseur, modèle) de RELAIS quand le fournisseur — ou son
    seul `model` — vient d'être noté saturé (`llm_chat` pose la note : limite de débit, panne),
    None sinon.

    BASCULE SUR PANNE (`ROADMAP §8d` étape 2, 2026-10-13 — conception de la session « bascule
    entre clouds », décisions de Fabien du 13/10) : le relais est le TIRAGE COMMUN REJOUÉ — la
    note écarte déjà la source à l'admission (`allowed_cloud_keys`) —, jamais une liste écrite à
    la main ; `tried` (les sources déjà essayées dans le tour) interdit d'y revenir. Le tour
    l'emploie quand son modèle est TIRÉ ; un modèle CHOISI ne bascule pas seul, le relais est
    alors PROPOSÉ (le choix manuel est un consentement explicite).

    `tried` : les MODÈLES déjà essayés dans le tour (clés de catalogue). Jusqu'au 2026-12-19 c'étaient
    les fournisseurs, et une panne notait le fournisseur entier : chez ILaaS, un modèle arrêté faisait
    finir le tour en erreur pendant que quatre autres tournaient. Désormais (décision de Fabien :
    « il faut essayer jusqu'à retrouver un modèle qui tourne »), un fournisseur qui RÉPOND par une
    panne n'a que ce modèle noté (`llm_utils.provider_saturation`), le tirage rejoué peut rendre un
    autre de ses modèles, et seul un modèle déjà essayé arrête le relais.

    Le LOCAL bascule aussi depuis le 2026-12-21 (décision de Fabien) : Ollama silencieux 180 s, ou
    injoignable, pose la même note (`_note_local_outage`) — deux tours sur `qwen4:latest` finissaient
    en erreur pendant qu'Albert et ILaaS répondaient.

    Sans compte (le SYSTÈME, `user=None`), la même bascule, sur
    ce que ses clés d'instance partagées ouvrent (`allowed_cloud_keys(None)`, ILaaS) — décision de
    Fabien du 2026-12-24 : le tour sans compte tirait ILaaS sans pouvoir en sortir quand il sature."""
    if provider in _SUBSCRIPTION_PROVIDERS:
        return None
    from wama.common.services.source_quota import saturation_reason
    reason = saturation_reason(user, _provider_source(provider), model or '')
    if not reason:
        return None
    from wama.common.utils.auto_model import AUTO
    new_provider, new_model = resolve_turn_model(user, None, AUTO, domain=domain)
    if turn_model_key(new_provider, new_model) in tried:
        return None
    return reason, new_provider, new_model


def _twin_target(user, provider, tried, model=None) -> tuple | None:
    """La bascule d'un modèle CHOISI (décision de Fabien, 2026-12-23) : (motif, fournisseur, modèle)
    du MÊME modèle servi ailleurs (`auto_model.chosen_model_relays`) quand le fournisseur — ou son
    seul `model` — vient d'être noté saturé, hors des modèles déjà essayés (`tried`) ; None sinon —
    le relais par un AUTRE modèle reste alors PROPOSÉ (`_failover_target`). Sans compte (le SYSTÈME, `user=None`), la même bascule, sur
    ce que ses clés d'instance partagées ouvrent (`allowed_cloud_keys(None)`, ILaaS) — décision de
    Fabien du 2026-12-24 : le tour sans compte tirait ILaaS sans pouvoir en sortir quand il sature."""
    if not model or provider in _SUBSCRIPTION_PROVIDERS:
        return None
    from wama.common.services.source_quota import saturation_reason
    reason = saturation_reason(user, _provider_source(provider), model or '')
    if not reason:
        return None
    from wama.common.utils.auto_model import chosen_model_relays
    for key in chosen_model_relays(turn_model_key(provider, model), user)[1:]:
        if key not in tried:
            return (reason, *_lane_of(key))
    return None


def _has_twin(user, provider, model) -> bool:
    """Le modèle choisi du tour est-il servi ailleurs aussi, pour ce compte ? Alors son appel n'attend
    pas une limite de débit : son jumeau le relaie (`_twin_target`)."""
    if provider in _SUBSCRIPTION_PROVIDERS:
        return False
    from wama.common.utils.auto_model import chosen_model_relays
    return len(chosen_model_relays(turn_model_key(provider, model), user)) > 1





def _route_asked_language(model_key: str, messages: list, user, asked_index: int, asked: str):
    """La demande du tour (`messages[asked_index]`), dans une langue que le modèle `model_key` gère
    — LOCAL OU DISTANT (2026-12-22, décision de Fabien : « on passe par les langues des modèles »,
    pas par une traduction systématique vers l'anglais ; le concile en hérite, chaque membre étant
    un tour de ce moteur sur SON modèle).

    Intention (KIND 'intent', §2bis.4 / §16.6) : la pipeline de prompts commune décide, sur les
    langues que le catalogue porte pour CE modèle (`lang_routing`). Un modèle qui gère la langue,
    ou qui ne déclare rien → la demande part telle quelle, AUCUN appel ni chargement de traducteur.
    Routé depuis la demande TELLE QUE TAPÉE (`asked`) : un relais vers un autre modèle repart
    d'elle, pas de la traduction faite pour le précédent.

    Jusqu'au 2026-12-22, le seul modèle local passait par là (« cloud : sans objet — les modèles
    frontière sont multilingues ») : les modèles distants n'avaient alors aucune langue au
    catalogue ; ils les portent depuis (carte du Hub du dépôt servi, famille déclarée)."""
    try:
        from wama.common.utils.app_metadata import process_prompt_for
        routed = process_prompt_for('assistant', 'message', asked, user=user, model_id=model_key)
        messages[asked_index]['content'] = routed or asked
    except Exception:
        messages[asked_index]['content'] = asked


def _accepts_native_tools(source, model: str | None) -> bool:
    """Ce MODÈLE de la source a-t-il été mesuré avec les outils déclarés nativement ? Sans
    modèle nommé, c'est le modèle par défaut de la source qui répond (préfixe de protocole ôté)."""
    model_id = source.catalogue_model_id(model or source.default_model or '')
    return bool(model_id) and model_id in (source.native_tools or ())


def _reads_the_index(source, model: str | None) -> bool:
    """Ce modèle appelle-t-il ses outils aussi sûrement par l'index du prompt seul (mesuré) ?"""
    return source.catalogue_model_id(model or source.default_model or '') in (source.tools_from_index or ())


def _native_tool_specs(user, provider: str, dev_tools: list, model: str | None = None,
                       names=None) -> list | None:
    """Les outils de l'assistant au format standard (`tools=`), pour un modèle d'un fournisseur
    DÉCLARÉ qui en a besoin (`ExternalSource.native_tools`, liste de modèles MESURÉS, hors ceux que
    l'index du prompt suffit à servir, `tools_from_index`) — None sinon.

    POURQUOI (2026-10-11) : gpt-oss (Albert) appelle ses outils par un canal à part. Non déclarés,
    le serveur rangeait l'appel dans le raisonnement, sans son nom : réponse vide environ 2 fois
    sur 3 au premier appel (rejeu du fil n° 37). Déclarés, l'appel revient nommé.
    Depuis le 2026-12-25, les NOMS seuls : les schémas entiers doublaient la liste du prompt (262 000
    caractères) et débordaient la fenêtre de gemma. L'index du prompt dit le reste, pour tout modèle.
    `names` : les seuls outils permis au tour (un sous-agent) ; None = tous."""
    from wama.common import external_sources
    source = external_sources.by_key().get(_PROVIDER_ALIAS.get(provider, provider))
    if (user is None or source is None or not _accepts_native_tools(source, model)
            or _reads_the_index(source, model)):
        return None
    return native_tool_list(user, dev_tools, names=names)


def native_tool_list(user, dev_tools: list = (), names=None) -> list:
    """Les outils déclarés (`tools=`) à un modèle qui perd un appel non déclaré : leur NOM, celui des
    outils que le compte peut appeler puis celui des outils relayés — l'index du prompt porte leurs
    arguments, `describe_tools` leur mode d'emploi. Publique pour la MESURE
    (`llm_gateway_check --tools`, 2026-10-23) : on éprouve un modèle avec la liste même qu'il recevra,
    avant de le déclarer. `names` : comme `build_tools_list`."""
    from wama.tool_api import DESCRIBE_TOOL, callable_tools
    declared = [n for n in callable_tools(user) if names is None or n in names]
    asked = {'names': {'type': 'array', 'items': {'type': 'string'}}}
    return [{'type': 'function', 'function': {
        'name': name, 'description': '',
        'parameters': {'type': 'object', 'properties': asked if name == DESCRIBE_TOOL else {}}}}
        for name in [*declared, *(tool['name'] for tool in dev_tools)]]


# ---------------------------------------------------------------------------
# Préchauffage — ce que le PREMIER tour d'un processus payait seul
# ---------------------------------------------------------------------------
#
# Mesuré le 2026-10-04 dans un processus neuf (venv sur `/mnt/d`) : `import litellm` 17,8 à
# 19,5 s, puis 8 à 10 s de plus au premier tour — l'index du catalogue des backends (5 s : il
# importe les modules de backends), le client MCP de la surface dev (4 s) et la liste d'outils
# (1 s). Le second tour du même processus : 0,6 s. Rien de tout cela ne dépend de l'utilisateur
# ni de la question : ce sont des caches de PROCESSUS, que le premier venu remplissait à ses
# frais — et chaque worker gunicorn recommençait après chaque relance ou recyclage.
#
# D'où ce geste, lancé EN ARRIÈRE-PLAN au démarrage de chaque worker (`gunicorn_conf.py`,
# `post_worker_init`) : le site sert tout de suite, et un tour arrivé pendant le préchauffage
# attend au pire ce qu'il aurait attendu sans lui (verrou d'import), jamais plus.

#: Le seul module que le tour importe à la demande et qu'un processus de PRODUCTION ne charge pas
#: d'avance (`ROADMAP §16` : les outils de développement vivent dans leur propre processus).
_NEVER_PRELOADED = {'wama.common.services.dev_tools'}


#: Ce qu'un message traverse : le tour, sa porte d'accord, les outils, la passerelle, les fins de tâche.
_TURN_CODE = ('wama.common.services.assistant_engine', 'wama.common.services.pending_actions',
              'wama.tool_api', 'wama.gateway.core', 'wama.common.services.job_follow_ups')


def turn_modules() -> list:
    """Les modules de WAMA que le code d'un tour (`_TURN_CODE`) importe À LA DEMANDE (dans une fonction),
    lus dans ce code : une liste tenue à la main aurait oublié le prochain. Les outils en ajoutent une
    quarantaine, pour 0,8 s et 32 Mo (mesuré le 2026-12-04)."""
    import ast
    import importlib.util

    names = {}
    for module_name in _TURN_CODE:
        spec = importlib.util.find_spec(module_name)
        with open(spec.origin, encoding='utf-8') as source:
            tree = ast.parse(source.read())
        for node in ast.walk(tree):
            if not isinstance(node, ast.ImportFrom):
                continue
            module = importlib.util.resolve_name('.' * node.level + (node.module or ''), spec.parent)
            if module.split('.')[0] in ('wama', 'wama_lab', 'wama_data') and module not in _NEVER_PRELOADED:
                names.setdefault(module, set()).update(alias.name for alias in node.names)
    return sorted(names.items())


def _warm_turn_modules():
    # UN SEUL ÉTAT DU CODE par processus (2026-12-04). Un module importé au premier besoin se lit sur le
    # disque de CE moment-là : le bot Discord, lancé à 01:58, a chargé à 12:55 un `pending_actions`
    # modifié entre-temps, à côté de son ancien `tool_api` → « Une erreur interne est survenue » à
    # chaque outil (et déjà le 03/12 à 17:44). Chargés ensemble au démarrage, ils s'accordent.
    import importlib
    import pkgutil
    failed = []
    for module, names in turn_modules():
        try:
            loaded = importlib.import_module(module)
            inside = {m.name for m in pkgutil.iter_modules(getattr(loaded, '__path__', []))}
            for name in names & inside:
                if f'{module}.{name}' not in _NEVER_PRELOADED:
                    importlib.import_module(f'{module}.{name}')
        except Exception as e:
            failed.append(f'{module} ({e})')
    if failed:
        raise ImportError(' ; '.join(failed))


def _warm_app_pipelines():
    # Les PIPELINES déclarés des apps (`process_pipeline._load_declarations`) : toute page d'app
    # (bande des process) et toute surface d'édition les lisent, l'assistant aussi (nœuds du
    # studio). Les charger tire `studio.services.generic_runner`, qui dérive à son import les
    # ports de dix apps à travers l'inventaire des moteurs — mesuré le 2026-10-26 : 25,7 s sur
    # 27,4 s de la PREMIÈRE ouverture de la correction d'une transcription, 0,9 s ensuite
    # (7 978 `stat` sur `/mnt/d`). Le premier visiteur d'un worker neuf les payait.
    from wama.common.services import process_pipeline
    process_pipeline._load_declarations()


def _warm_litellm():
    import litellm  # noqa: F401
    # `litellm` charge le client OpenAI PARESSEUSEMENT, au premier appel d'un fournisseur
    # compatible (Albert) : 2,7 s de plus au premier tour, mesurées au profil après un import nu.
    import openai.resources  # noqa: F401


def _warm_backend_catalog():
    from wama.common.backends.manager import prime_catalog_index
    prime_catalog_index()


def _warm_backend_inventory():
    # La résolution d'un backend par sa clé (`manager.backend_instance_for_key`) lit l'inventaire
    # des backends : 2,4 s au premier appel d'un processus (mesuré le 2026-10-26, lectures de
    # fichiers sur /mnt/d), payées par la première PHRASE de la conversation vocale (`/api/stt/`,
    # écoute distante) comme par le premier tirage d'un outil qui lance un modèle.
    from wama.common.services.backend_inventory import resolvable_entries
    resolvable_entries()


def _warm_tools_prompt():
    from wama.tool_api import build_tools_index
    build_tools_index()


def _warm_dev_client():
    # Les seuls IMPORTS du client MCP (`mcp_client._run`) : aucune connexion n'est ouverte.
    import anyio  # noqa: F401
    from mcp import ClientSession  # noqa: F401
    from mcp.client.streamable_http import streamablehttp_client  # noqa: F401


#: Étapes du préchauffage, dans l'ordre du gain mesuré. Ajouter un cache de processus que le
#: premier tour remplit = ajouter une ligne ici. Les modules du tour d'abord (un seul état du code),
#: puis les pipelines : chaque PAGE d'app les lit, quand un tour d'assistant est plus rare.
WARM_UP_STEPS = (
    ('turn_modules', _warm_turn_modules),
    ('app_pipelines', _warm_app_pipelines),
    ('litellm', _warm_litellm),
    ('backend_catalog', _warm_backend_catalog),
    ('backend_inventory', _warm_backend_inventory),
    ('tools_prompt', _warm_tools_prompt),
    ('dev_client', _warm_dev_client),
)


def warm_up_in_background(log=logger, who: str = '', only=None) -> None:
    """`warm_up` dans un fil démon, dit au journal — pour un processus qui sert tout de suite (bot
    Discord, serveurs MCP) ; `only` : les seules étapes utiles à celui-ci. Le worker web a son propre
    fil (`gunicorn_conf.py`) : il ne doit pas importer ce module avant d'avoir rendu la main."""
    import threading

    def warm():
        from django.db import connections
        try:
            log.info('%sassistant préchauffé : %s', who, warm_up(only))
        finally:
            connections.close_all()                 # celle de CE fil : personne d'autre ne la rendrait
    threading.Thread(target=warm, name='wama-assistant-warm-up', daemon=True).start()


def warm_up(only=None) -> dict:
    """Remplit les caches de processus du tour d'assistant — `{étape: secondes | 'erreur : …'}`.

    Ne lève JAMAIS : un préchauffage qui échoue laisse le premier tour payer comme avant, il ne
    doit pas empêcher un worker de servir. ⚠ Il LIT la base (catalogue) : l'appelant qui le
    lance dans un fil d'arrière-plan referme la connexion de ce fil (`gunicorn_conf.py`) — pas
    ici, où la fermer couperait celle d'un appelant synchrone.
    """
    import time
    summary = {}
    for name, step in WARM_UP_STEPS:
        if only and name not in only:
            continue
        started = time.monotonic()
        try:
            step()
            summary[name] = round(time.monotonic() - started, 1)
        except Exception as e:
            summary[name] = f'erreur : {e}'
            logger.warning('[assistant] préchauffage « %s » impossible : %s', name, e)
    return summary


# ---------------------------------------------------------------------------
# Boucle agentique
# ---------------------------------------------------------------------------

def _strip_think_tags(text: str) -> str:
    """Remove <think>...</think> reasoning blocks emitted by thinking models."""
    return re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()


#: Longueur gardée de la description déclarée d'une page dans la ligne du prompt (`_page_line`).
PAGE_DESCRIPTION_CHARS = 240


def _page_line(user, page) -> str:
    """OÙ SE TROUVE l'utilisateur (2026-11-28, décision de Fabien du 25/11 — `WAMA_HARNESS §9`,
    S : « l'assistant doit toujours savoir sur quelle page l'utilisateur est […] il faut
    préciser les réponses, mais ne pas brider »). La surface poste l'adresse de la page ; la
    brique des pages la résout par les déclarations et le droit du compte (`navigation.page_at`)
    — on n'écrit ici que le libellé, la clé et la description DÉCLARÉS, jamais l'adresse reçue.
    '' sans page (canal, API sans page, accueil, page fermée au compte). En QUEUE de prompt, avec
    le dynamique : elle change quand l'utilisateur change de page."""
    if not user or not page:
        return ''
    try:
        from wama.common.services.navigation import page_at
        place = page_at(user, page)
    except Exception:
        logger.debug("[ai_chat] page de l'utilisateur non résolue", exc_info=True)
        return ''
    if not place:
        return ''
    where = f"« {place['label']} » (`{place['key']}`)"
    domain = place.get('domain')
    if domain:
        where += f", on its domain « {domain['label']} » (`{domain['id']}`)"
    # Les pages À PARAMÈTRE (2026-12-16) : l'onglet montré, le document lu — leurs noms DÉCLARÉS.
    tab = place.get('tab')
    if tab:
        where += f", on its tab « {tab['label']} » (`{tab['id']}`)"
    document = place.get('document')
    if document:
        where += f", reading the document « {document['label']} » (`{document['key']}`)"
    # Ce que la page FAIT, tel qu'elle le déclare : son domaine courant d'abord, sinon l'app.
    what = ' '.join(((domain or {}).get('description') or place.get('description') or '').split())
    if len(what) > PAGE_DESCRIPTION_CHARS:
        what = what[:PAGE_DESCRIPTION_CHARS].rsplit(' ', 1)[0] + '…'
    # L'élément que l'adresse désigne (2026-12-15) : la route déclarée et sa clé ; la surface de
    # détail où il se lit quand le registre la connaît (2026-12-16 — la clé de PAGE visait le
    # mauvais modèle sur un domaine qui a le sien) ; le nom de sa page d'édition quand c'en est une.
    element = place.get('element')
    if element:
        shown = f"its editing page « {element['page']} »" if element.get('page') else (
            f"route `{element['view']}`")
        what = (what + ' ' if what else '') + (
            f"The address designates #{element['id']} ({shown}): \"this "
            f"one\", \"this item\" likely mean it")
        if element.get('surface'):
            # Sur sa page d'édition, la clé EST celle de l'élément ; sur une autre route, peut-être.
            condition = '' if element.get('page') else "when the route is the item's own, "
            what += (f" — {condition}`get_item_detail(app='{element['surface']}', "
                     f"pk={element['id']})` reads it")
    return (f"\n\nWHERE THE USER IS: the WAMA page {where}"
            + (f" — {what}" if what else '')
            + ". Read \"here\", \"this page\", \"this app\", and a request that names no "
              "application, as being about this page: prefer its tools, its settings and its "
              "help. This only makes your answer more precise — a request about anything else "
              "is answered in full, with every tool."
            + _page_errors_note(user, page))


def _page_errors_note(user, page) -> str:
    """Ce que le navigateur a vu ÉCHOUER sur cette page ces dernières minutes (2026-12-01,
    `WAMA_HARNESS §9` T4) : le NOMBRE seul et l'outil qui les lit — jamais leur texte, qui reste
    une donnée d'outil. '' sans erreur récente."""
    try:
        from wama.common.services.page_errors import RECENT_S, recent
        count = len(recent(user, page=page, within_s=RECENT_S))
    except Exception:
        logger.debug("[ai_chat] erreurs de la page non lues", exc_info=True)
        return ''
    if not count:
        return ''
    # Sans `page` dans l'appel suggéré : le modèle ne reçoit jamais l'adresse (règle de
    # `_page_line`), il ne saurait pas la redire — les minutes suffisent, et chaque erreur rendue
    # nomme sa page (relevé par la relecture du 2026-12-01).
    return (f" The user's browser reported {count} error(s) on this page in the last "
            f"{RECENT_S // 60} minutes: if the request is about something that does not display, "
            f"load or react, call get_my_page_errors(minutes={RECENT_S // 60}) before guessing a "
            "cause.")


def _clock_line() -> str:
    """L'HEURE de WAMA, dans son fuseau (2026-10-30, fil Discord n° 43). Le modèle n'avait aucune
    horloge : interrogé sur l'ETA d'une tâche, il a lu `16:27:57+00:00` comme « 16h27 » à 17 h
    (heure d'hiver de Paris) — l'utilisateur a dû demander si WAMA était à l'heure. Placée en
    QUEUE de prompt, avec le dynamique : elle change à chaque tour. Les heures des résultats
    d'outils sont rendues dans ce même fuseau (`tool_api._local_times`)."""
    from django.utils import timezone
    now = timezone.localtime()
    return (f"\n\nCURRENT TIME: {now:%Y-%m-%d %H:%M} ({timezone.get_current_timezone_name()}, "
            f"UTC{now:%z}). Times in tool results are in this time zone: say them as they are.")


#: Les symboles que les modèles écrivent en notation MATHÉMATIQUE LaTeX au milieu d'une phrase
#: (`$\rightarrow$`, `$\times$`, `$\geq$`), et leur caractère. Mesuré le 2026-10-29 sur Discord
#: (gemma-4-31b par Albert et ILaaS, tours 612 → 632) : « Prompt $\rightarrow$ Scénario ». Aucune
#: surface ne rend le LaTeX — ni le chat web (`toHtml`), ni Discord, ni Matrix, ni la voix —, le
#: lecteur voyait donc le code. Un symbole hors de cette table laisse le passage intact.
_MATH_SYMBOLS = {
    'rightarrow': '→', 'to': '→', 'leftarrow': '←', 'gets': '←', 'leftrightarrow': '↔',
    'Rightarrow': '⇒', 'implies': '⇒', 'Leftarrow': '⇐', 'Leftrightarrow': '⇔', 'iff': '⇔',
    'longrightarrow': '⟶', 'longleftarrow': '⟵', 'Longrightarrow': '⟹', 'mapsto': '↦',
    'uparrow': '↑', 'downarrow': '↓', 'nearrow': '↗', 'searrow': '↘',
    'times': '×', 'cdot': '·', 'div': '÷', 'pm': '±', 'mp': '∓',
    'leq': '≤', 'le': '≤', 'geq': '≥', 'ge': '≥', 'neq': '≠', 'ne': '≠', 'approx': '≈',
    'sim': '∼', 'simeq': '≃', 'equiv': '≡', 'propto': '∝', 'll': '≪', 'gg': '≫',
    'infty': '∞', 'degree': '°', 'circ': '∘', 'ldots': '…', 'cdots': '⋯', 'dots': '…',
    'in': '∈', 'notin': '∉', 'subset': '⊂', 'subseteq': '⊆', 'cup': '∪', 'cap': '∩',
    'forall': '∀', 'exists': '∃', 'emptyset': '∅', 'checkmark': '✓', 'star': '⋆',
    'alpha': 'α', 'beta': 'β', 'gamma': 'γ', 'delta': 'δ', 'Delta': 'Δ', 'epsilon': 'ε',
    'lambda': 'λ', 'mu': 'μ', 'pi': 'π', 'sigma': 'σ', 'Sigma': 'Σ', 'theta': 'θ', 'omega': 'ω',
}
#: Un passage mathématique EN LIGNE : `$…$` sur une ligne (jamais `$$`), ou `\(…\)`.
_INLINE_MATH = re.compile(r'(?<![\\$])\$(?!\$)([^$\n]+?)(?<!\\)\$(?!\$)|\\\((.+?)\\\)')
_MATH_COMMAND = re.compile(r'\\([A-Za-z]+)\s*')
#: Le code n'est jamais touché : un bloc ``` ou un passage `…` peut montrer du LaTeX VOULU.
_CODE_SPAN = re.compile(r'```.*?```|`[^`\n]*`', re.DOTALL)


def _math_symbols_to_text(text: str) -> str:
    """Remplace un passage mathématique en ligne fait de SYMBOLES (`$\\rightarrow$`,
    `$x \\to y$`) par ses caractères (`→`, `x → y`).

    Ne touche que ce qui se lit sans ambiguïté : au moins une commande, TOUTES connues de
    `_MATH_SYMBOLS`, et ni accolade, ni indice, ni exposant — une vraie formule reste écrite
    telle quelle, et un montant (`5 $ et 10 $`) n'a pas de commande, il ne bouge pas. Le code
    (blocs et passages entre accents graves) n'est jamais modifié."""
    def replace(match):
        body = match.group(1) if match.group(1) is not None else match.group(2)
        commands = _MATH_COMMAND.findall(body)
        if (not commands or any(c not in _MATH_SYMBOLS for c in commands)
                or re.search(r'[{}^_\\]', _MATH_COMMAND.sub('', body))):
            return match.group(0)
        return _MATH_COMMAND.sub(lambda m: _MATH_SYMBOLS[m.group(1)] + ' ', body).strip()

    def written(segment):
        # …et, hors du code aussi, une heure écrite à moitié en horloge (`_hybrid_clock_to_clock`).
        return _hybrid_clock_to_clock(_INLINE_MATH.sub(replace, segment))

    parts, last = [], 0
    for code in _CODE_SPAN.finditer(text):
        parts.append(written(text[last:code.start()]))
        parts.append(code.group(0))
        last = code.end()
    parts.append(written(text[last:]))
    return ''.join(parts)


#: Une HEURE écrite à moitié en unités, à moitié en horloge (« 16 h 38:55 », 2026-12-24, fil Discord n° 43 :
#: qwen-3.8-27b lisant `2026-12-24T16:38:55+01:00`) — ni une heure (« 16:38:55 »), ni une durée dite (« 16 h
#: 38 min 55 s », `durations.format_duration`). Relevé de Fabien : « cet entre-deux est étrange ».
#: Bornes (relecteur neuf du 2026-12-24, qui a calculé cinq réécritures à tort) : une heure de 0 à 23 qui
#: commence un mot — ni la fin d'un nombre (« 1,5 h 30:00 »), ni un paramètre d'adresse (« t=1h02:03 »), ni
#: la borne d'une plage (« 9 h-12 h 14:00 ») — et que ne suit pas une plage (« 3h 10:05-10:20 »). ⚠ Reste
#: ambigu, et réécrit : une durée suivie d'une heure sans seconde (« il reste 2 h 15:30 »).
_HYBRID_CLOCK = re.compile(r'(?<![\w:,.=/&?\-–])([01]?\d|2[0-3])[ \u00a0\u202f]?h[ \u00a0\u202f]?'
                           r'([0-5]\d):([0-5]\d)(?![\d:\-–])')


def _hybrid_clock_to_clock(text: str) -> str:
    """« 16 h 38:55 » → « 16:38:55 » : la forme d'horloge, la seule des deux que le texte porte déjà à moitié."""
    return _HYBRID_CLOCK.sub(r'\1:\2:\3', text)


#: URL ou chemin média dans une réponse. S'arrête aux délimiteurs Markdown pour ne pas
#: avaler la parenthèse fermante d'un `[libellé](url)`.
_URL_IN_TEXT = re.compile(r'(?:https?://|/media/)[^\s)\]>"\'`]+')
#: Ce qui remplace un lien dont aucun outil n'a parlé. DIT, jamais effacé en silence.
_UNSOURCED_MARK = '(lien non vérifié — retiré)'


def _turn_sources(tool_steps: list, message: str = '') -> str:
    """Ce dont une réponse peut tirer un résultat : les résultats d'outils DE CE TOUR et le
    message de l'utilisateur — jamais l'historique (cf. `_strip_unsourced_urls`)."""
    # `default=str` : un résultat d'outil qui ne se sérialise pas ne fait pas tomber le TOUR (2026-12-24 : une
    # date en objet, trois réponses Discord perdues) — il se lit comme il s'écrirait.
    return json.dumps(tool_steps or [], ensure_ascii=False, default=str) + '\n' + (message or '')


def _strip_unsourced_urls(text: str, tool_steps: list, message: str = '',
                          removed: list = None) -> str:
    """Retire d'une réponse les URL dont AUCUN résultat d'outil de ce tour n'a parlé.

    ⚠⚠ POURQUOI UN CONTRÔLE, ET PAS UNE RÈGLE DE PROMPT (mesuré le 2026-09-23, DEUX FOIS).
    Le modèle local a annoncé une anonymisation « terminée avec succès » avec un lien
    `https://example.com/output/…` inventé — puis a RECOMMENCÉ après l'ajout de la règle
    « NEVER INVENT A LINK », dans un tour SANS AUCUN appel d'outil. La cause est mécanique :
    ses propres fabrications sont dans l'historique du fil, qui lui est resservi à chaque
    tour, et un modèle de 4 milliards de paramètres imite ce qu'il lit. *Une règle de prompt
    ne défait pas un exemple que l'on remet sous les yeux du modèle.*

    LES SOURCES ADMISES sont donc les résultats d'outils DE CE TOUR et le message de
    l'utilisateur — **jamais l'historique**, qui est précisément ce qui recycle le mensonge.
    Un lien légitime d'un tour précédent est retiré aussi : le remède est à portée du modèle
    (rappeler l'outil de statut), et dans un canal c'est la PIÈCE JOINTE qui compte.

    ⚠ Ne touche pas au reste du texte : le libellé d'un lien Markdown est conservé.

    `removed` : liste que l'appelant fournit pour RECEVOIR les URL retirées — c'est le signal
    du contrôle de tour inventé (`_invented_turn`), qui ne se lit pas dans le texte rendu.
    """
    if not text:
        return text
    sources = _turn_sources(tool_steps, message)

    if removed is None:
        removed = []

    # La MENTION elle-même, écrite par le modèle : il l'a RECOPIÉE d'un tour passé (mesuré le
    # 2026-10-05, fil Discord n° 11 — « 📥 Télécharger… (lien non vérifié — retiré) » sans
    # aucune adresse). Aucune URL à retirer, donc le contrôle de tour inventé restait muet :
    # la mention compte comme un lien retiré, puisque c'en est la trace.
    if _UNSOURCED_MARK in text:
        removed.append(_UNSOURCED_MARK)

    def _known(url):
        return url.rstrip('.,;:!?') in sources or url in sources

    def _in_markdown(match):
        label, url = match.group(1), match.group(2)
        if _known(url):
            return match.group(0)
        removed.append(url)
        return f'{label} {_UNSOURCED_MARK}'.strip()

    def _bare(match):
        url = match.group(0)
        if _known(url):
            return url
        removed.append(url)
        return _UNSOURCED_MARK

    text = re.sub(r'\[([^\]]*)\]\((' + _URL_IN_TEXT.pattern + r')\)', _in_markdown, text)
    text = _URL_IN_TEXT.sub(_bare, text)
    if removed:
        logger.warning("[ai_chat] %d lien(s) sans source retiré(s) de la réponse : %s",
                       len(removed), ', '.join(removed[:5]))
    return text


def _unsourced_job_ids(text: str, tool_steps: list, message: str = '') -> list:
    """Les identifiants de tâche de développement qu'une réponse cite sans qu'aucun résultat
    d'outil de ce tour ni le message n'en parle — le signal de `_invented_turn`, au même titre
    qu'un lien sans source.

    ⚠⚠ LE DÉFAUT MESURÉ (2026-11-01, fil Discord n° 43, `ilaas:qwen-3.6-35b-instruct`). Deux
    tours SANS AUCUN outil ont répondu par un objet JSON tiré de l'historique : « Statut » →
    `{"job_id": …, "status": "done"}` quatre minutes AVANT la fin réelle de la tâche, puis « je
    valide » → `{"job_id": …, "action": "validate_and_apply"}`, une action qui n'existe pas.
    Aucun lien, donc `_strip_unsourced_urls` restait muet."""
    if not text:
        return []
    from wama.common.services.dev_tools import JOB_ID_FORM
    sources = _turn_sources(tool_steps, message)
    return [job for job in dict.fromkeys(re.findall(rf'\b{JOB_ID_FORM}\b', text))
            if job not in sources]


#: Un CHAMP DE GABARIT laissé dans une réponse : `[Liste des discussions]`, `[Nom/Identité de
#: l'utilisateur]` — entre crochets, une majuscule puis au moins deux mots, aucun signe de code ou
#: de liste (`,=(){}"<>`), et ni lien (`](`), ni référence (`]:`), ni crochet qui suit.
_TEMPLATE_FIELD = re.compile(r'\[(\w[^\[\]\n,=(){}"<>]*\s[^\[\]\n,=(){}"<>]*)\](?![(:\[])')


def _template_placeholders(text: str, tool_steps: list, message: str = '') -> list:
    """Les champs de gabarit qu'une réponse rend À LA PLACE d'un résultat — le signal de
    `_invented_turn`, au même titre qu'un lien ou un identifiant de tâche sans source.

    ⚠⚠ LE DÉFAUT MESURÉ (2026-12-09, tours 1128 et 1130, `gemma4:12b` local, relevé par une
    session sœur) : « Affiche mon profil (utilise l'outil get_my_profile) » → « Identité : [Nom/
    Identité de l'utilisateur] », « Liste mes discussions » → « [Liste des discussions] », sans
    AUCUN appel d'outil. Ni lien ni identifiant : les deux contrôles voisins restaient muets.

    Le code (blocs et passages entre accents graves) n'est pas lu : `[a for a in b]` y est
    légitime. Un champ que le message ou un résultat d'outil porte n'est pas retenu."""
    if not text:
        return []
    sources = _turn_sources(tool_steps, message)
    prose = _CODE_SPAN.sub(' ', text)
    return [field for field in dict.fromkeys(_TEMPLATE_FIELD.findall(prose))
            if field[:1].isupper() and f'[{field}]' not in sources]


#: Le refus d'un outil qui ÉCRIT un fait qu'aucune source du tour ne porte — dit au modèle, qui
#: corrige son appel, et à l'utilisateur par la trace (`_refusals_notice`).
_UNSOURCED_FACTS_REFUSAL = (
    "Refusé avant exécution : {facts} n'apparai(ssen)t dans aucune source de ce tour (message de "
    "l'utilisateur, ses messages précédents, résultats d'outils). Ne l'invente pas : retire-le de "
    "l'appel, ou demande-le à l'utilisateur.")


def _unsourced_write_facts(tool_name: str, tool_args, tool_steps: list, message: str = '',
                           history: list = None) -> list:
    """Les faits vérifiables (année, adresse électronique, téléphone — `source_facts`) qu'un outil
    qui ÉCRIT recevrait sans qu'aucune source du tour ne les porte. Vide pour un outil qui lit.

    ⚠⚠ LE DÉFAUT MESURÉ (2026-11-01, card 399 du Writer) : l'assistant a lu un CV par le reader,
    puis a écrit la consigne de `add_to_writer_01` avec « Né en Avril 2002 », absent du PDF. Le
    Writer l'a mis en page. Les contrôles de sortie ne regardaient que la RÉPONSE (liens,
    identifiants de tâche) ; une donnée inventée partait dans les ARGUMENTS.

    LES SOURCES : les RÉSULTATS d'outils de ce tour (jamais leurs arguments, que le modèle a
    écrits — un appel refusé ne doit pas sourcer sa propre reprise), le message, et les messages
    PRÉCÉDENTS DE L'UTILISATEUR — ce qu'il a dit lui-même deux tours plus tôt est une source ;
    les réponses de l'assistant, non (règle de `_turn_sources`)."""
    from wama.common.utils.source_facts import unsourced_facts
    from wama.tool_api import WRITE, effect_of, tool_param_schema
    if (effect_of(tool_name) or {}).get('effect') != WRITE or not tool_args:
        return []
    # Un INSTANT que l'outil déclare (`type: datetime` à son schéma — l'heure d'une programmation)
    # n'est pas un fait de document : le modèle l'écrit depuis « demain soir » et l'horloge du
    # prompt, et ses chiffres passeraient pour une année ou un téléphone non sourcés (2026-11-18,
    # « 2026-11-19 22:00 » : `_YEAR` et `_PHONE` de `source_facts` le refusaient tous deux).
    if isinstance(tool_args, dict):
        moments = {p.get('name') for p in tool_param_schema(tool_name) if p.get('type') == 'datetime'}
        tool_args = {k: v for k, v in tool_args.items() if k not in moments}
        if not tool_args:
            return []
    sources = [json.dumps([step.get('result') for step in tool_steps or []], ensure_ascii=False,
                          default=str), message or '']
    sources += [turn['content'] for turn in history or []
                if isinstance(turn, dict) and turn.get('role') == 'user'
                and isinstance(turn.get('content'), str)]
    return unsourced_facts(json.dumps(tool_args, ensure_ascii=False, default=str), sources)


#: Ce que dit un tour inventé qu'aucun modèle plus fort ne peut reprendre. Remplace TOUTE la
#: réponse : un « c'est terminé » sans outil est faux en entier, pas seulement son lien.
_INVENTED_TURN_NOTICE = (
    "⚠ Je n'ai exécuté aucune action pendant ce tour : ma réponse citait un résultat qu'aucun "
    "outil n'a produit, elle a donc été retirée. Reformulez la demande (par exemple « lance "
    "l'anonymisation de ce fichier » ou « donne-moi le statut »), ou choisissez un modèle plus "
    "capable dans les réglages de l'assistant.")


def _invented_turn(user, message, *, provider, llm_model, local, etiquette, total_usage,
                   history, domain, surface, on_event, escalated_from, bounds, drawn=True):
    """Un tour SANS AUCUN appel d'outil dont la réponse citait un résultat (lien retiré par
    `_strip_unsourced_urls`) : le modèle a INVENTÉ une action. Contrôle, pas consigne (29/09).

    ⚠⚠ LE DÉFAUT MESURÉ (Discord, 27/09, fil 11). `qwen3.5:4b`, trois tours, zéro outil :
    « je lance », « la tâche 648 est terminée », un lien. Le filtre retirait bien le lien, mais
    le RESTE de la réponse partait — un faux « terminé » suivi d'un libellé mort, que
    l'utilisateur a pris pour un lien de téléchargement cassé. Retirer l'adresse ne suffit pas
    quand c'est la phrase entière qui est fausse.

    Le signal est MESURÉ, pas deviné dans la langue : aucun `tool_step` ET un lien sans source,
    ou un identifiant de tâche de développement sans source (`_unsourced_job_ids`, 2026-11-01),
    ou un champ de gabarit rendu à la place d'un résultat (`_template_placeholders`, 2026-12-14).
    Un tour sans outil qui ne cite aucun résultat (« bonjour », une explication) n'est pas visé.

    Remède, dans cet ordre : reprendre UNE fois le tour avec un modèle plus fort
    (`development_models.escalation_model`) ; sans lui, ou si la reprise invente aussi,
    dire qu'aucune action n'a été exécutée — jamais relayer la fabrication.

    `drawn` (2026-12-24, Fabien : « un modèle choisi manuellement, quel qu'il soit, doit rester le
    même ») : seul un modèle TIRÉ est repris par un autre ; un modèle CHOISI dit qu'aucune action
    n'a été exécutée, et l'avis invite à choisir un modèle plus capable — le choix reste à
    l'utilisateur (relevé par la revérification du jour : la reprise ne regardait pas le choix).

    `bounds` : les bornes du tour repris (outils permis, itérations, échéance, profondeur) — la
    reprise d'un sous-agent reste un sous-agent, avec les mêmes outils.
    """
    from wama.common.services.development_models import escalation_model

    source = 'ollama' if local else PROVIDER_SOURCES.get(provider, provider)
    current_key = f'{source}:{llm_model}' if llm_model else None
    logger.warning("[ai_chat] tour inventé (aucun outil, résultat cité) par %s%s",
                   etiquette, f" — reprise de {escalated_from}" if escalated_from else '')

    key = escalation_model(user, current_key) if escalated_from is None and drawn else None
    if key:
        src, _, model_id = str(key).partition(':')
        if on_event is not None:
            # Le web a déjà affiché la fabrication en flux : on DIT la reprise ; l'événement
            # `done` remplace ensuite la bulle par la réponse reprise.
            on_event({'type': 'delta',
                      'text': f"\n\n_⟳ Réponse sans source — reprise avec {model_id}…_\n\n"})
        retry = run_assistant_turn(user, message, provider=SOURCE_PROVIDERS.get(src, 'wama-dev-ai'),
                                   model=model_id or None, history=history, domain=domain,
                                   surface=surface, on_event=on_event, escalated_from=etiquette,
                                   **bounds)
        if 'error' not in retry:
            usage = retry.setdefault('usage', {})
            for k, v in total_usage.items():
                usage[k] = (usage.get(k) or 0) + (v or 0)
            retry['model'] = f"{retry.get('model', '')} · repris"
            retry.setdefault('invented_by', etiquette)
            return retry
        logger.warning("[ai_chat] reprise impossible (%s) — aveu", retry.get('error'))

    return {
        'success': True,
        'response': _INVENTED_TURN_NOTICE,
        'model': etiquette,
        'usage': total_usage,
        'tool_steps': [],
        'invented_by': etiquette,
    }


_POLL_AGAIN_NOTICE = ("Toujours en cours — déjà vérifié dans ce tour. Ne la suis plus : réponds "
                      "maintenant à l'utilisateur ; sa fin sera annoncée dans ce fil.")


def _already_polled(tool_steps: list, tool_name: str, tool_args: dict) -> bool:
    """Ce tour a-t-il DÉJÀ lu le statut de cette tâche de fond, encore en cours ?"""
    if tool_name != 'dev_job_status':
        return False
    job_id = (tool_args or {}).get('job_id')
    return any(step.get('tool') == 'dev_job_status'
               and (step.get('args') or {}).get('job_id') == job_id
               and isinstance(step.get('result'), dict)
               and step['result'].get('status') == 'running'
               for step in tool_steps)


def _engine(provider: str, llm_model: str | None, local: bool) -> dict:
    """Le modèle qui a RÉPONDU, en données — à côté de l'étiquette `model`, qui est un libellé.
    Une surface sans sélecteur (un canal) ne voyait rien de ce choix : Discord ne disait pas si
    Albert ou le modèle local avait répondu (fil #43, 2026-10-12)."""
    return {'provider': provider or '', 'model': llm_model or '', 'local': bool(local)}


def _parse_tool_call(text: str) -> dict | None:
    """
    Detect a JSON tool call in the LLM response.

    Expected format (on any line):
        {"tool": "tool_name", "args": {...}}

    Returns parsed dict or None.
    """
    # Strip reasoning tags first
    clean = _strip_think_tags(text)
    # Un DÉCODEUR JSON à partir de chaque `{"tool"` — pas un motif. Jusqu'au 2026-09-30 le motif
    # interdisait les accolades IMBRIQUÉES dans `args` (`\{[^{}]*\}`) : un outil dont un argument
    # est un objet — `dev_run_role(args={"catalog": …})`, la chaîne d'intégration de modèles — n'était
    # JAMAIS reconnu, et l'appel revenait à l'utilisateur comme du texte (vécu sur Albert).
    decoder = json.JSONDecoder()
    for start in re.finditer(r'\{\s*"tool"\s*:', clean):
        try:
            call, _ = decoder.raw_decode(clean, start.start())
        except json.JSONDecodeError:
            continue
        if not (isinstance(call, dict) and isinstance(call.get('tool'), str)):
            continue
        if isinstance(call.get('args'), dict):
            return call
        if 'args' not in call and len(call) > 1:
            # Forme À PLAT — les arguments à côté de `tool`, sans `args`. Mesurée le 2026-10-12
            # (Discord, fil #43) : Albert/deepseek a rendu `{"tool": "get_item_preview", "app":
            # "reader", "side": "result", "pk": 1335}` ; non reconnu, l'appel était AFFICHÉ à
            # l'utilisateur comme réponse. La forme est sans ambiguïté — tout ce qui n'est pas
            # `tool` est un argument — et la porte `execute_tool` valide ensuite comme toujours.
            # ⚠ Un `{"tool": "x"}` NU reste du texte (garde de `tests_tool_call_parsing`) : sans
            # argument, rien ne le distingue d'un exemple de format cité dans une phrase.
            return {'tool': call['tool'],
                    'args': {k: v for k, v in call.items() if k != 'tool'}}
    return None


def _bare_call(text: str, known) -> dict | None:
    """Une réponse qui n'est QU'UN appel sans argument — `{"tool": "<nom>"}`, rien autour — à un
    outil ANNONCÉ au tour : c'est un appel (`args` vide), pas du texte.

    ⚠⚠ LE DÉFAUT MESURÉ (2026-11-01, épreuve du Writer par l'assistant, `ilaas:qwen-3.6-35b`) :
    après `start_reader`, la réponse entière était `{"tool": "get_reader_status"}` — affichée à
    l'utilisateur comme réponse. `_parse_tool_call` laisse un appel nu en texte, à raison : « sans
    argument, rien ne le distingue d'un exemple de format cité dans une phrase ». Ici rien ne
    l'entoure et le nom est celui d'un outil du tour : ce n'est jamais un exemple. Un nom inconnu
    reste du texte (garde `tests_tool_call_parsing`)."""
    clean = _strip_think_tags(text or '').strip()
    if not (clean.startswith('{') and clean.endswith('}')):
        return None
    try:
        call = json.loads(clean)
    except ValueError:
        return None
    if isinstance(call, dict) and set(call) == {'tool'} and call['tool'] in known:
        return {'tool': call['tool'], 'args': {}}
    return None


_CALL_HEAD = re.compile(r'\{\s*"tool"\s*:\s*"([^"]+)"')


def _malformed_call(text: str, known) -> bool:
    """La réponse TENTE-t-elle un appel à un outil annoncé au tour, sans JSON lisible ?
    `{"tool": "<nom connu>"` y figure, et `_parse_tool_call` ne l'a pas lu. Un nom inconnu reste du
    texte (un exemple de format cité), comme pour `_bare_call`."""
    clean = _strip_think_tags(text or '')
    return any(name in known for name in _CALL_HEAD.findall(clean))


#: Appels d'outils dans UN tour. 5 jusqu'au 2026-10-05 : le parcours ordinaire d'une demande
#: (inspection → ajout → lancement → statut) en prend 4, une seule correction de réglage refusé
#: par le schéma épuisait la boucle avant la réponse (Discord, card #1036).
MAX_TOOL_ITERATIONS = 8
#: Lectures de mode d'emploi (`describe_tools`) qui ne comptent pas dans cette limite.
FREE_LOOKUPS = 3
#: Le dernier tour, quand la limite est atteinte : répondre, plus d'outil.
_TOOL_LIMIT_PROMPT = (
    "Limite d'appels d'outils atteinte pour ce tour. N'appelle plus aucun outil : réponds "
    "maintenant à l'utilisateur à partir des résultats ci-dessus — ce qui a été fait, ce qui "
    "reste en cours.")
#: Le dernier tour, quand l'ÉCHÉANCE du tour est passée (`deadline`, un sous-agent) : même geste.
_DEADLINE_PROMPT = (
    "Temps imparti à ce tour écoulé. N'appelle plus aucun outil : réponds maintenant à partir des "
    "résultats ci-dessus — ce qui a été trouvé, ce qui reste à vérifier.")
#: Profondeur d'agents, FIXÉE dans le code (`WAMA_HARNESS §7.4`, comme Codex et OpenCode) : le
#: tour de l'utilisateur est à 0, un sous-agent à 1, et un sous-agent ne délègue pas.
MAX_AGENT_DEPTH = 1
#: Le résultat d'un outil qu'un tour borné n'a pas reçu : refusé avant la porte, sans rien exécuter.
_TOOL_NOT_ALLOWED = "Outil non permis à ce tour : {tool}. Outils permis : ceux de la liste ci-dessus."

#: L'outil de DÉLÉGATION (`WAMA_HARNESS §7.4` étape 2, 2026-10-29) — un VERBE DE LA BOUCLE, aiguillé
#: par son nom comme les `dev_*`, et non un outil du registre : tout ce qui entre dans `TOOL_REGISTRY`
#: est servi aussi par MCP et `/api/v1/tools/`, où un appel hors d'un tour n'aurait pas de sens.
DELEGATE_TOOL = 'delegate'
#: Les bornes d'un sous-agent — des choix de départ, pas des mesures : moins d'itérations que le
#: parent (une tâche étroite), et une échéance qui borne le tour entier de l'utilisateur.
SUB_AGENT_MAX_ITERATIONS = 5
SUB_AGENT_SECONDS = 300
#: Le PLAFOND D'APPELS AU MODÈLE d'un tour (étape 3) passe par le nombre de délégations : un coût en
#: dollars n'est pas mesurable (le chemin cloud ne rapporte pas de coût), un nombre d'appels l'est.
#: Avec les bornes ci-dessus, un sous-agent fait au plus 7 appels : 5 itérations (une reprise de
#: réponse vide ou un relais en consomme une) et le dernier sans outil ; un tour INVENTÉ n'a fait
#: qu'un appel avant sa reprise unique, qui en fait 6. Donc au plus 6 × 7 appels de sous-agents
#: par tour, en plus des siens. 3 à l'étape 3 ; 6 depuis l'étape 4 — la cible de Fabien (29/10) :
#: un council de CINQ agents et son décideur. Une RELECTURE (`decide="review"`) n'est pas un
#: sous-agent — un tour par agent, `REVIEW_MAX_ITERATIONS` actions de lecture pour vérifier les faits
#: (2026-11-04) — : au plus 6 × 7 + 5 × 5 appels. Choix, non mesuré.
MAX_DELEGATIONS_PER_TURN = 6
_DELEGATIONS_EXHAUSTED = ("Plafond de {limit} sous-agents atteint pour ce tour : mène la suite toi-même "
                          "avec tes outils, ou réponds à partir des rapports déjà reçus.")
#: Un concile qui n'obtient qu'UN modèle au plancher (`_sub_agent_candidates(council=True)`) ne se
#: réunit pas : cinq avis d'un même modèle ne sont pas un concile (Fabien, 2026-12-07 : « ce qu'il
#: ne faut pas, c'est utiliser uniquement des modèles locaux » — sur cette machine, un seul couloir
#: local tient à la fois). Dit à l'utilisateur, jamais tu.
_COUNCIL_NEEDS_MODELS = ("Concile non réuni : il demande au moins deux modèles différents de niveau "
                         "suffisant, et ce compte n'en obtient qu'un ({lanes}). Les modèles distants "
                         "souverains (Albert, ILaaS) sont-ils admis par son profil (« Mon profil », "
                         "politique de nuage) et ses clés ? Réponds toi-même en le disant.")
#: Aucun modèle hors de ceux qui ont donné un avis pour arbitrer (`_decider_lane`), ou l'arbitre et
#: son remplaçant en échec. Le modèle du TOUR conclut alors lui-même : il le DIT (vécu le
#: 2026-12-08, session e7 — l'arbitre en échec était invisible dans l'assistant, sa conclusion
#: passait pour celle du concile).
#: Deux lecteurs, deux phrases (2026-12-26) : `decision.error` est lue par le LECTEUR (la page et le
#: document exporté la montrent telle quelle, `user_discussions.wave_sections`) — le fait seul ;
#: `decision.next_step` est la consigne au MODÈLE du tour, la convention des résultats d'outils.
#: Avant, la consigne (« Dis à l'utilisateur… ») s'imprimait dans le document.
_NO_ARBITER = "aucun arbitre disponible hors des modèles qui ont donné un avis"
_CONCLUDE_YOURSELF = ("Dis à l'utilisateur que le concile n'a pas rendu de conclusion, et pourquoi "
                      "(`error`) : celle que tu tires des rapports est la TIENNE (le modèle du tour), "
                      "pas celle du concile.")
#: L'arbitre NOMMÉ dans la demande (`decider` de la délégation, 2026-12-19 — `WAMA_QUALITE §10.13`
#: M9) que la porte commune refuse (`check_chat_model`) : le concile se tient avec l'arbitre tiré, et
#: le refus se DIT (le 19/12, « Qwen4 arbitre » avait été ignoré sans un mot).
_DECIDER_REFUSED = ("L'arbitre demandé ({key}) n'est pas retenu : {reason} L'arbitre a été tiré à "
                    "sa place. Dis-le à l'utilisateur.")
_ARBITER_FAILED = "arbitre en échec ({models}) : {error}"
#: L'arbitre NOMMÉ refusé AVANT la vague (2026-12-25, discussion n° 52 : neuf vagues de 7 à 13 min
#: tenues avec un arbitre tiré, la clé de l'abonnement n'ayant jamais été la bonne — le refus
#: n'arrivait qu'avec le résultat). Une fois par tour : la clé se corrige en une seconde, et un
#: second refus tient le concile avec l'arbitre tiré, comme avant (`_DECIDER_REFUSED`).
_DECIDER_REFUSED_FIRST = (
    "L'arbitre demandé ({key}) n'est pas retenu : {reason} Rien n'a été lancé. Arbitres ouverts à "
    "ce compte, par leur clé exacte : {open}. Rappelle `delegate` avec l'une de ces clés dans "
    "`decider`, ou sans `decider` pour un arbitre tiré — et dis à l'utilisateur lequel arbitre.")
#: Une délégation sans tâche (la vague la refuse entière avant de partir, un sous-agent seul aussi).
_TASK_REQUIRED = (f"{DELEGATE_TOOL} : `task` est requis — la tâche entière, compréhensible sans cette "
                  f"conversation.")
#: Le couloir dont le modèle n'a pas répondu à la tâche d'avant : ses tâches suivantes ne
#: l'attendent pas une seconde fois (même discussion : un local à charger, carte prise, a coûté
#: 180 s à CHACUNE de ses deux ou trois tâches).
_LANE_SILENT = "Sous-agent non lancé : {model} n'a pas répondu à la tâche précédente de son couloir."
#: Tous les avis rendus viennent d'UN modèle (les autres couloirs muets, leurs tâches reprises par
#: celui qui répond) : ce n'est PAS un concile — la règle de `_COUNCIL_NEEDS_MODELS` (Fabien,
#: 2026-12-07 : cinq avis d'un même modèle ne sont pas un concile), appliquée à ce que la vague a
#: RENDU et plus seulement à ce qu'elle a tiré. Ni relectures croisées (le modèle classerait ses
#: propres avis), ni arbitre, ni vote : les avis sont rendus, et le DISENT.
_ONE_MODEL_OPINIONS = (
    "Les {count} avis viennent d'un seul modèle ({model}) : les autres modèles n'ont pas répondu. "
    "Ce n'est pas un concile, qui en demande au moins deux : ni relectures croisées, ni arbitre, ni "
    "vote. Dis-le à l'utilisateur ; la conclusion que tu tires de ces avis est la TIENNE (le modèle "
    "du tour), pas celle d'un concile.")
#: La même chose dite au LECTEUR, là où une décision était demandée (`decision.error` : le document
#: exporté et la page la montrent telle quelle — jamais une consigne adressée au modèle).
_ONE_MODEL_NO_DECISION = ("les avis rendus ({count}) viennent d'un seul modèle ({model}) : ce n'est pas "
                          "un concile, aucune conclusion n'en est tirée")
#: Un seul modèle a rendu les avis, MAIS l'utilisateur a CHOISI un arbitre d'un autre modèle (nommé
#: dans la demande, ou son réglage `council_decider`) : celui-là conclut quand même — décision de
#: Fabien, 2026-12-26 (discussion n° 52 : neuf vagues, l'arbitre demandé n'a jamais conclu). Ce n'est
#: toujours pas un concile : ni relectures croisées (le modèle classerait ses propres avis), ni vote,
#: ni arbitre TIRÉ à sa place s'il échoue. Au modèle du tour (`one_model`) :
_ONE_MODEL_ARBITER = (
    "Les {count} avis viennent d'un seul modèle ({model}) : les autres modèles n'ont pas répondu. "
    "Ce n'est pas un concile, qui en demande au moins deux : ni relectures croisées, ni vote. "
    "L'arbitre que l'utilisateur a choisi ({arbiter}), d'un autre modèle, a lu ces avis : la "
    "conclusion (`decision`) est la sienne seule. Dis à l'utilisateur les deux : d'où viennent les "
    "avis, et qui conclut.")
#: … et au LECTEUR, avec la conclusion de l'arbitre (`decision.one_model`, `wave_sections`).
_ONE_MODEL_DECIDED = ("Les avis lus ({count}) viennent d'un seul modèle ({model}) : cette conclusion "
                      "est celle de l'arbitre choisi, pas celle d'un concile.")
#: L'arbitre choisi n'a PAS conclu (en échec, ou sans couloir) : les deux phrases ci-dessus
#: affirmeraient une conclusion qui n'existe pas, à côté de « conclus toi-même » (relecture à neuf du
#: 2026-12-26). Au modèle du tour, puis au lecteur (au-dessus de « Sans conclusion »).
_ONE_MODEL_ARBITER_FAILED = (
    "Les {count} avis viennent d'un seul modèle ({model}) : les autres modèles n'ont pas répondu. "
    "Ce n'est pas un concile, qui en demande au moins deux : ni relectures croisées, ni vote. "
    "L'arbitre que l'utilisateur a choisi ({arbiter}) n'a pas conclu (`decision.error`), et aucun "
    "autre n'est tiré à sa place. Dis-le à l'utilisateur ; la conclusion que tu tires de ces avis "
    "est la TIENNE (le modèle du tour), ni celle d'un concile, ni celle de l'arbitre.")
_ONE_MODEL_UNDECIDED = ("Les avis lus ({count}) viennent d'un seul modèle ({model}) : ce n'est pas un "
                        "concile, et l'arbitre choisi n'a pas conclu.")
#: Un autre tour de la MÊME discussion tient déjà une vague (un message envoyé pendant qu'elle
#: tourne lance un second tour, `WAMA_LLM` — règle de la voix) : une seconde vague se disputerait
#: les mêmes modèles. Refusée avec l'état de la première, que le modèle relaie.
_WAVE_ALREADY_RUNNING = (
    "Une vague de sous-agents tourne déjà dans cette discussion ({status}) : rien n'a été relancé. "
    "Sa réponse s'écrira dans ce fil à sa fin. Dis à l'utilisateur où elle en est, et réponds à "
    "son message sans la relancer.")
#: Des arguments que le fournisseur a rendus ILLISIBLES (`llm_utils.tool_call_text`, `_raw` : le
#: plus souvent un JSON coupé par la limite de longueur de la réponse).
_UNREADABLE_ARGS = (
    "Les arguments de `{tool}` sont illisibles ({chars} caractères reçus, JSON incomplet — souvent "
    "coupé par la limite de longueur de la réponse) : rien n'a été exécuté. Renvoie l'appel "
    "entier, en plus court.")
#: Appels aux arguments illisibles qu'un tour admet avant de CONCLURE (2026-12-26). Sans cette
#: borne, le même appel coupé repartait jusqu'à la limite d'appels du tour (`MAX_TOOL_ITERATIONS`) :
#: quatre de suite dans la discussion n° 52, chacun payé d'un appel au modèle, aucun exécuté.
UNREADABLE_CALLS_MAX = 2
#: Le dernier tour quand cette borne est atteinte : répondre, plus d'outil — et dire ce qui manque.
_UNREADABLE_STOP_PROMPT = (
    f"{UNREADABLE_CALLS_MAX} appels d'outil de suite sont arrivés avec des arguments illisibles "
    "(coupés) : rien n'a été exécuté par eux. N'appelle plus aucun outil : réponds maintenant à l'utilisateur à partir "
    "des résultats ci-dessus — ce qui a été fait, ce qui ne l'a pas été, et propose de reprendre "
    "la demande en plus court ou en plusieurs fois.")
#: Marque le résultat d'une vague arrêtée par `_DECIDER_REFUSED_FIRST` : la boucle y lit que ce refus
#: a déjà eu lieu dans le tour (une donnée, jamais la phrase à reconnaître).
DECIDER_RETRY = 'decider_retry'
#: L'arbitre en échec est remplacé UNE fois, comme un agent (`_replacement_lane`).
DECIDER_ATTEMPTS = 2
#: Ce que reçoit le sous-agent en tête de sa tâche : il rend un RAPPORT au parent, pas une réponse
#: à l'utilisateur, et ses liens restent soumis au même contrôle de source.
_SUB_AGENT_BRIEF = (
    "Tu es un sous-agent de l'assistant WAMA : tu ne parles pas à l'utilisateur. Mène la tâche "
    "ci-dessous avec tes outils de lecture, puis rends un rapport court et factuel : ce que tu as "
    "trouvé, avec ses sources (liens copiés des résultats d'outils), et ce qui reste incertain.\n\n"
    "Tâche : ")
#: Ce que reçoit un agent de COUNCIL (la même question à plusieurs agents, ou une décision commune) :
#: un AVIS, pas une enquête. Vécu le 2026-11-04 (council sur les pipelines imbriqués) : sous la
#: consigne ci-dessus, deux agents ont passé leurs cinq actions à chercher une section de doc, puis
#: rendu « je n'ai pas pu vérifier » — aucune position sur les sept questions posées.
_COUNCIL_AGENT_BRIEF = (
    "Tu es un agent d'un council de l'assistant WAMA : tu ne parles pas à l'utilisateur. D'autres "
    "agents reçoivent la même question ; vos avis seront relus, comparés et tranchés. Rends TON "
    "AVIS argumenté : ta position sur chaque point demandé, tes raisons, les risques que tu vois. "
    "Tes outils de lecture servent à VÉRIFIER un point précis, jamais à remplacer l'avis : la "
    "question expose ce qu'il faut pour juger ; si une source te manque, juge sur ce qu'elle "
    "expose et dis ce qui reste incertain. Cite les sources que tu as lues (liens copiés des "
    "résultats d'outils). Sois CONCIS — 800 mots au plus : ton avis sera relu avec ceux des "
    "autres, et une réponse trop longue est coupée.\n\nQuestion : ")
#: La RÈGLE de délégation, jointe aux règles du prompt d'outils quand les sous-agents sont proposés
#: (étape 5). Mesuré le 2026-10-29 (Albert `gpt-oss-120b`, trois questions) : avec les seules règles
#: d'effort dans la description de `delegate` — une ligne parmi 90 outils —, la question simple
#: n'a pas délégué (attendu), mais trois sous-questions indépendantes ont été traitées seules en cinq
#: appels, et une question de recherche ouverte sans council. Une consigne se lit dans les RÈGLES.
_DELEGATION_RULE = (
    "- SUB-AGENTS (`delegate`): when the request splits into INDEPENDENT sub-questions, give each "
    "one to a sub-agent in ONE `delegate` call with `tasks`, instead of searching for each in "
    "turn yourself. When it is an OPEN research or judgement question, gather a council: the same "
    "`task` to 3 to 5 `agents` of different competences, with decide=\"review\". A simple question "
    "needs no sub-agent.\n")
#: Les deux façons de CONCLURE une vague où plusieurs agents traitent la même question (étape 4) :
#: un VOTE, déterministe, pour une question fermée — le principe de `prospect_agents`, « pas besoin
#: d'un juge LLM pour une moyenne » — ; un DÉCIDEUR pour une question ouverte, qu'aucun vote ne
#: tranche. Sans `decide`, la vague rend ses rapports, et c'est l'assistant qui conclut.
#: Le troisième, `review`, est le LLM Council de Karpathy (`karpathy/llm-council`, lu dans son code
#: le 29/10, demande de Fabien) : avant le décideur, chaque agent CLASSE les avis anonymes des
#: autres, et le classement s'agrège en rang moyen. Deux écarts voulus : le rang qu'un agent donne
#: à SA réponse ne compte pas (un modèle préfère la sienne) ; le décideur reçoit le classement agrégé,
#: et tout reste anonyme pour lui (là-bas, il lit les noms des modèles).
DECISION_MODES = ('vote', 'synthesis', 'review')
#: Joint à la tâche de chaque votant : la ligne que le décompte lit, jamais le sens du texte.
_VOTE_SUFFIX = ("\n\nTermine ton rapport par une ligne seule : `VERDICT: <option>`, l'option étant "
                "exactement l'une de : {options}.")
#: L'écouteur d'un sous-agent et du décideur : il ne montre rien à personne, mais il fait passer
#: leurs appels au modèle EN FLUX. Mesuré le 2026-10-29 sur ILaaS (`qwen-3.8-27b`, deux passes) :
#: une requête MUETTE — sans flux, rien n'arrive avant la fin — est coupée vers 165-175 s
#: (« Connection error », par ILaaS ou par le proxy sur le chemin, non départagé) ; un flux a tenu
#: 197 s et rendu sa réponse entière. Le relevé du 15/10 (« ILaaS coupe vers 3 min 30 ») en était
#: la même trace, vue sur un rôle de développement.
_STREAM_ONLY = lambda event: None  # noqa: E731
_VERDICT_LINE = re.compile(r'^\W*VERDICT\W*:\s*(.+?)\W*$', re.IGNORECASE | re.MULTILINE)
#: Ce que reçoit le DÉCIDEUR : les avis ANONYMES et MÉLANGÉS (un juge LLM préfère son propre style
#: et le premier avis lu), l'obligation de citer l'avis qui fonde chaque point, et les désaccords
#: gardés visibles. Il n'a aucun outil : il juge ce qu'on lui donne, il ne refait pas l'enquête.
_DECIDER_BRIEF = (
    "Tu es le décideur d'un groupe d'agents : tu ne parles pas à l'utilisateur. Plusieurs agents "
    "ont traité la même question ; leurs avis, anonymes et dans un ordre quelconque, suivent. "
    "Tranche : rédige la réponse que le groupe soutient, en citant pour chaque point l'avis qui le "
    "fonde ([A], [B]…). Dis explicitement où les avis divergent et lequel tu retiens, et pourquoi. "
    "N'ajoute aucun fait qu'aucun avis n'apporte. Un point qu'aucun avis n'ARGUMENTE reste ouvert : "
    "dis-le, ne le tranche pas ; et si aucun avis n'apporte de matière, dis que le groupe n'a pas "
    "d'avis exploitable plutôt que de conclure.\n\nQuestion : {question}\n\n{opinions}{reviews}")
#: Ce que reçoit chaque RELECTEUR (`review`) : le format du classement est celui que la lecture
#: déterministe sait lire (`_RANKED_LABEL`), comme le `FINAL RANKING:` du LLM Council.
#: Depuis le 2026-11-04, le relecteur VÉRIFIE les faits (écart voulu au LLM Council, dont les
#: relecteurs n'ont pas d'outil) : à l'épreuve du council, l'avis classé premier par tous affirmait
#: une chose que la question même contredisait (« le run ne stocke pas le corps ») — sans outil ni
#: consigne, les relecteurs jugeaient la cohérence, pas l'exactitude.
_REVIEW_BRIEF = (
    "Tu relis les avis de plusieurs agents sur une même question : tu ne parles pas à "
    "l'utilisateur. VÉRIFIE d'abord leurs affirmations de FAIT — contre la question elle-même, "
    "puis, s'il le faut, avec tes outils de lecture : une affirmation que la question ou une source "
    "contredit est une faute, nomme-la. Puis, pour chaque avis, dis en une ou deux phrases ce "
    "qu'il fait bien et ce qu'il fait mal (exactitude, sources, raisonnement). Termine par ton "
    "classement, du meilleur au moins bon, EXACTEMENT sous cette forme, sans rien après :\n"
    "CLASSEMENT FINAL:\n1. Avis X\n2. Avis Y\n\nQuestion : {question}\n\n{opinions}")
#: Les actions d'un relecteur : assez pour vérifier deux ou trois faits, pas pour refaire l'enquête.
REVIEW_MAX_ITERATIONS = 3
_RANKING_MARK = re.compile(r'CLASSEMENT\s+FINAL\s*:', re.IGNORECASE)
_RANKED_LABEL = re.compile(r'\d+\s*[.)]\s*\W*Avis\s*\[?([A-Z])\]?', re.IGNORECASE)
_ANY_LABEL = re.compile(r'Avis\s*\[?([A-Z])\]?', re.IGNORECASE)


def _delegate_tool() -> tuple:
    """(ligne du prompt, déclaration native) de l'outil de délégation. Les domaines proposés sont
    tirés du registre, hors développement (un sous-agent ne reçoit aucun outil de dev)."""
    from wama.common.utils.assistant_skills import DOMAINES
    # Ni celles d'un programme externe : un sous-agent n'a aucun de ses outils.
    domains = [d.key for d in DOMAINES if not d.development and not d.program]
    description = (
        "Hand self-contained tasks to sub-agents: fresh context, read-only tools (web search and "
        "pages, WAMA docs, the user's memory, statuses). Each returns its report. SCALE THE EFFORT "
        "TO THE REQUEST: a simple question, or one tool call, needs no sub-agent — answer "
        "yourself; several INDEPENDENT sub-questions get one agent each; an open research or "
        "judgement question gets the same question from 3 to 5 agents of different competences "
        "with decide=\"review\"; a closed choice gets decide=\"vote\". Never launch a task (add_*, "
        "start_*) through a sub-agent: they only read. "
        f"`domain` sets an agent's competence: {', '.join(domains)}. Compose what the question "
        f"needs, at most {MAX_DELEGATIONS_PER_TURN} agents per turn, run at the same time on "
        "different models: INDEPENDENT tasks in `tasks` (a list of {\"task\", \"domain\"}); the "
        "SAME question to several agents with `task` + `agents` (a list of domains, repeat one to "
        "get several models). Then `decide` concludes for you: \"vote\" for a closed question "
        "(give `options`), \"synthesis\" for an open one (a decider reads the anonymised reports), "
        "\"review\" for a question worth a deep answer (each agent first ranks the others' "
        "anonymised reports, then the decider concludes with that ranking). A \"six hats\" "
        "council (De Bono) is agents facts, intuition, benefits, critique, ideas with "
        "decide=\"synthesis\" — the decider is the blue hat. When the user NAMES the model that "
        "must arbitrate, give its catalogue key in `decider` (find it with list_ai_models): it is "
        "honoured, or the result says why not — tell the user either way.")
    line = f"\n- {DELEGATE_TOOL}(task, domain, tasks, agents, decide, options, decider): {description}"
    task_property = {'type': 'string',
                     'description': 'The complete task, understandable without this conversation.'}
    domain_property = {'type': 'string', 'enum': domains}
    spec = {'type': 'function', 'function': {
        'name': DELEGATE_TOOL, 'description': description,
        'parameters': {'type': 'object', 'properties': {
            'task': task_property,
            'domain': domain_property,
            'tasks': {'type': 'array', 'items': {'type': 'object', 'required': ['task'],
                                                 'properties': {'task': task_property,
                                                                'domain': domain_property}}},
            'agents': {'type': 'array', 'items': domain_property},
            'decide': {'type': 'string', 'enum': list(DECISION_MODES)},
            'options': {'type': 'array', 'items': {'type': 'string'}},
            'decider': {'type': 'string',
                        'description': 'Catalogue key of the arbiter the user named, if any.'}}}}}
    return line, spec


def _chosen_decider_key(user, named: str = '') -> str:
    """Clé de l'arbitre CHOISI, '' en « auto » : celui que la DEMANDE nomme (`named`, validé par
    `_delegate_wave`), sinon le réglage de l'assistant (`council_decider`)."""
    from wama.common.utils.auto_model import is_auto
    if named:
        return named
    chosen = assistant_settings(user).get('council_decider') if user is not None else None
    return '' if is_auto(chosen) else str(chosen)


def _sub_agent_candidates(user, council: bool = False, decider: str = '') -> tuple:
    """(lot, clés distantes admises) d'un sous-agent : le lot de l'assistant outillé
    (`agent_candidates`) tel que l'admet le tirage automatique (`allowed_cloud_keys` — le profil dit
    jusqu'où une requête sort), l'abonnement retiré (sa boucle ignore les bornes d'un sous-agent).
    UNE lecture pour les couloirs, le décideur et le remplaçant.

    UN CONCILE (`council`) tire au plancher de niveau DÉVELOPPEMENT (`development_candidates`, le
    fichier qui dit ce qu'un modèle « vaut »), ses distants admis par le même plancher
    (`dev_cloud_keys`, les souverains d'abord) : aucun petit modèle parmi ses avis ni pour son
    arbitre (Fabien, 2026-12-07). L'arbitre CHOISI en est retiré : il ne donne jamais d'avis."""
    from wama.common.services import development_models
    excluded = {_provider_source(p) for p in _SUBSCRIPTION_PROVIDERS}
    if council:
        cloud = development_models.dev_cloud_keys(user)
        lot = development_models.development_candidates(user)
        chosen = _chosen_decider_key(user, decider)
        lot = [k for k in lot if k != chosen]
    else:
        # « Cloud si WAMA est saturé » (2026-12-14) : ses distants entrent au LOT, comme pour le
        # tour (`development_models.agent_draw`, la même lecture) ; le tirage ne les retient que si
        # le modèle local tiré est saturé (`_draw_key` → `auto_model.relieved_by_cloud`).
        lot, cloud, _saturated = development_models.agent_draw(user)
    return [k for k in lot if k.partition(':')[0] not in excluded], cloud


def _sub_agent_lanes(user, provider, llm_model, count: int, council: bool = False,
                     decider: str = '') -> list:
    """Les COULOIRS d'une vague de sous-agents (`WAMA_HARNESS §7.4` étape 2 bis, décision de Fabien
    du 29/10) : un par SERVEUR — une source du catalogue —, au plus `count`. Le premier est le
    modèle du tour ; les suivants sont le TIRAGE COMMUN rejoué en écartant les sources déjà prises,
    comme la bascule sur panne (`_failover_target`) : même lot (`agent_candidates`, au plancher de
    l'assistant outillé), même admission (`allowed_cloud_keys` — le profil dit jusqu'où une
    requête sort), jamais une liste écrite à la main. L'abonnement en est exclu : sa boucle ignore
    les bornes d'un sous-agent. Un serveur par couloir : deux modèles locaux DIFFÉRENTS ne se
    disputent jamais la carte (`§7.4`, « le parallèle, et comment se passe l'inférence »).

    QUAND LES SERVEURS SONT ÉPUISÉS (étape 4 : un council de cinq sur trois serveurs), les couloirs
    suivants prennent un AUTRE MODÈLE DISTANT — mesuré le 29/10 : trois modèles d'Albert en même
    temps, aucun refus. Jamais un second couloir LOCAL : deux modèles locaux en même temps se
    disputeraient la carte.

    UN COUNCIL (`council=True` : la même question à plusieurs agents) prend d'abord des DISTANTS ;
    le local ne le complète que s'ils ne suffisent pas (décision de Fabien du 29/10). Mesuré le jour
    même : le couloir local faisait toute la durée du council — 444 s contre 31-48 s, puis 739 s et
    une relecture de 304 s, tour de 1 176 s. Des tâches indépendantes, elles, gardent leur couloir
    local : il n'y retarde aucune décision commune. Depuis le 2026-12-21, le lot (`agent_draw`, borné
    par `development_models.responsive_lot`) ne porte plus de local À CHARGER quand un distant est
    admis : un couloir local de plus ne se tire alors que parmi les locaux déjà chargés.

    Local ou distant se lit au CATALOGUE (`cloud_models.is_cloud_key`, `AIModel.execution`), jamais
    au nom d'un serveur ; le tour, lui, l'est selon son fournisseur (`_LOCAL_PROVIDERS`).

    Un concile tire dans SON lot (`_sub_agent_candidates(council=True)`, sans petit modèle) : le
    modèle du tour n'y siège que s'il en fait partie.

    Rend [(fournisseur, modèle)] ; un seul couloir quand rien d'autre n'est admis (profil « 100 %
    local ») — la vague redevient alors séquentielle, sans erreur ; un concile, lui, le DIT
    (`_delegate_wave`, `_COUNCIL_NEEDS_MODELS`)."""
    parent = (provider, llm_model)
    if count <= 1 or user is None:
        return [parent]
    parent_local = provider in _LOCAL_PROVIDERS
    parent_key = turn_model_key(provider, llm_model)
    try:
        lot, cloud = _sub_agent_candidates(user, council=council, decider=decider)
    except Exception:
        logger.debug("[ai_chat] couloirs de sous-agents indisponibles — un seul", exc_info=True)
        return [parent]
    parent_sits = not council or (parent_key in lot and not parent_local)
    lanes = [parent] if parent_sits else []
    try:
        from wama.model_manager.services.cloud_models import is_cloud_key
        remote = {k for k in lot if is_cloud_key(k)}
        used_sources = {_provider_source(provider)} if lanes else set()
        used_keys = {turn_model_key(provider, llm_model)}
        intent = assistant_settings(user).get('quality_intent')

        def draw(candidates):
            key = _draw_key(user, candidates, cloud, intent)
            if key is None:
                return False
            used_sources.add(key.partition(':')[0])
            used_keys.add(key)
            lanes.append(_lane_of(key))
            return True

        while len(lanes) < count:
            fresh = [k for k in lot if k.partition(':')[0] not in used_sources
                     and (k in remote or not council)]
            candidates = fresh or [k for k in remote if k not in used_keys]
            if not candidates or not draw(candidates):
                break
        if council and len(lanes) < count:
            # Pas assez de distants : UN couloir local complète — celui du tour s'il est local et
            # au plancher du concile.
            if parent_local and parent_key in lot:
                lanes.append(parent)
            else:
                draw([k for k in lot if k not in remote and k not in used_keys])
    except Exception:
        logger.debug("[ai_chat] couloirs de sous-agents indisponibles — un seul", exc_info=True)
    return lanes or [parent]


def _decider_lane(user, provider, llm_model, exclude: set, failed=(),
                  decider: str = '') -> tuple | None:
    """(fournisseur, modèle) du DÉCIDEUR : le tirage commun au curseur « Qualité » sur les
    candidats du concile (`_sub_agent_candidates(council=True)`), HORS des modèles qui ont donné un
    avis (`exclude`) — un juge LLM favorise ses propres réponses —, et DISTANT quand il y en a (la
    règle du council, `_sub_agent_lanes`).

    🔴 Le principe de base du concile (Fabien, 2026-12-07) : l'arbitre n'est JAMAIS un modèle qui a
    donné un avis. Sans autre candidat, None — `_delegate_wave` le dit (`_NO_ARBITER`) ; le repli
    sur le modèle du tour, qui avait siégé, est retiré.

    Un arbitre CHOISI (`council_decider`, réglage de l'assistant, 2026-10-29) arbitre toujours :
    c'est le choix de l'utilisateur, et il ne siège pas (le lot du concile l'écarte). C'est ainsi
    que l'ABONNEMENT Claude arbitre — le tirage ne le retient jamais (l'admission automatique
    l'écarte, `cloud_models.allowed_cloud_keys`, 2026-11-06), les sous-agents l'excluent, et il y
    est appelé sans outil (`_synthesise` : tour sans outil → `wama_tools=False`).

    `failed` : les arbitres déjà en échec dans cette vague, choisi compris — le remplaçant se tire
    hors d'eux, comme le remplaçant d'un agent (2026-12-08).

    `decider` : l'arbitre que la DEMANDE nomme (2026-12-19, M9), déjà admis par `_delegate_wave` —
    il prime sur le réglage, pour cette vague seulement."""
    chosen = _chosen_decider_key(user, decider)
    if chosen and chosen not in failed:
        return _lane_of(chosen)
    try:
        from wama.model_manager.services.cloud_models import is_cloud_key
        lot, cloud = _sub_agent_candidates(user, council=True, decider=decider)
        others = [k for k in lot if k not in exclude and k not in failed]
        key = _draw_key(user, [k for k in others if is_cloud_key(k)] or others, cloud, 100)
        if key is not None:
            return _lane_of(key)
    except Exception:
        logger.debug("[ai_chat] tirage du décideur indisponible", exc_info=True)
    return None


def _reserved_arbiter(user, decide, named: str = '') -> str:
    """La clé de l'arbitre d'une vague qui CONCLUT (`synthesis`, `review`), tirée AVANT les couloirs
    et retirée du lot des avis, comme un arbitre choisi (`_sub_agent_candidates`). Rend `named`
    quand un arbitre est déjà choisi — par la demande ou le réglage `council_decider` — ou qu'il n'y
    a rien à conclure.

    Mesuré le 2026-12-20 (concile du cadre, compte de Fabien) : le lot du concile comptait cinq
    distants et un local ; les cinq chapeaux prenaient les cinq distants, l'arbitre tiré APRÈS les
    avis ne trouvait plus que le local, et la carte (23,6 Go sur 24 occupés) ne le chargeait pas en
    3 min — « Arbitre en échec », comme le 14/12. Un agent perdu coûte un avis sur cinq ; l'arbitre
    perdu, la conclusion. Sa place se réserve donc d'abord : le meilleur distant au curseur
    « Qualité » (la règle de `_decider_lane`), et le local complète les avis s'il le faut
    (`_sub_agent_lanes`). Sans distant, ou quand il ne resterait pas deux modèles pour les avis (un
    concile en demande deux, `_COUNCIL_NEEDS_MODELS`), rien n'est réservé : l'arbitre se tire après
    les avis, comme avant."""
    if decide not in ('synthesis', 'review') or user is None or _chosen_decider_key(user, named):
        return named
    try:
        from wama.model_manager.services.cloud_models import is_cloud_key
        lot, cloud = _sub_agent_candidates(user, council=True)
        remote = [k for k in lot if is_cloud_key(k)]
        if not remote or len(lot) < 3:
            return ''
        return _draw_key(user, remote, cloud, 100) or ''
    except Exception:
        logger.debug("[ai_chat] arbitre réservé indisponible", exc_info=True)
        return ''


def _draw_key(user, candidates: list, cloud, quality_intent) -> str | None:
    """La clé de catalogue que le TIRAGE COMMUN retient parmi `candidates`, None s'il n'en rend
    aucune — UNE lecture pour les couloirs, le décideur et le remplaçant d'un agent en panne."""
    if not candidates:
        return None
    from wama.common.utils.auto_model import AUTO, resolve_model_choice
    key = resolve_model_choice(AUTO, app_id='assistant', requires=['completion'],
                               quality_intent=quality_intent, cloud_keys=cloud, user=user,
                               candidates=candidates, saturation_keys=_saturation(user))
    return key if key and key in candidates else None


def _saturation(user) -> set:
    """Les distants que « cloud si WAMA est saturé » ouvre au compte quand le modèle local tiré est
    saturé (`cloud_models.saturation_cloud_keys`) — vide sans compte et à tout autre niveau."""
    if user is None:
        return set()
    from wama.model_manager.services.cloud_models import saturation_cloud_keys
    return saturation_cloud_keys(user)


def _lane_of(key: str) -> tuple:
    """(fournisseur, modèle) d'une clé de catalogue `<source>:<modèle>`."""
    source, _, model_id = str(key).partition(':')
    return SOURCE_PROVIDERS.get(source, source), model_id or None


def _replacement_lane(user, taken: set, council: bool = False, decider: str = '') -> tuple | None:
    """Le couloir qui REMPLACE un agent en panne ou sans réponse (2026-11-04, épreuve du council
    sur les pipelines imbriqués : deux agents sur cinq perdus — connexion coupée, « busy » —, un
    troisième sans réponse, et aucun remplacé). Le tirage commun rejoué AU MOMENT de la panne, donc
    après la note de saturation que `llm_chat` vient de poser, parmi les modèles DISTANTS que la
    vague n'a pas encore pris (`taken`). Sans distant libre, UN local — la règle même des couloirs
    (`_sub_agent_lanes` : le local complète quand les distants manquent), et seulement si la vague
    n'a encore aucun couloir local : un second disputerait la carte à celui qui tourne peut-être
    encore. Mesuré le 2026-12-13 : un compte dont le lot du concile compte autant de distants que
    de chapeaux perdait l'avis d'un agent en panne, faute de remplaçant. None s'il n'y en a pas.

    Jumelle de `_failover_target` (la bascule du TOUR), qui ne sert pas ici : un sous-agent a un
    modèle IMPOSÉ par son couloir, donc il ne bascule pas seul (`_turn_is_drawn`), et son relais
    doit éviter les modèles des AUTRES couloirs — ce que le tirage du tour ignore. Le remplaçant
    d'un agent de concile vient du lot du concile (`council`)."""
    if user is None:
        return None
    try:
        from wama.model_manager.services.cloud_models import is_cloud_key
        lot, cloud = _sub_agent_candidates(user, council=council, decider=decider)
        free = [k for k in lot if k not in taken]
        remote = [k for k in free if is_cloud_key(k)]
        local_lane = any(not is_cloud_key(k) for k in taken)
        key = _draw_key(user, remote or ([] if local_lane else free), cloud,
                        assistant_settings(user).get('quality_intent'))
    except Exception:
        logger.debug("[ai_chat] tirage d'un remplaçant indisponible", exc_info=True)
        return None
    return None if key is None else _lane_of(key)


def _tally(reports: list, options: list) -> dict:
    """Le VOTE : le décompte des lignes `VERDICT:` des rapports, sur les options données —
    déterministe, comme le jury de `prospect_agents` (`_consolider`). Une réponse hors options ou
    sans verdict est une ABSTENTION, comptée à part. Majorité stricte des voix exprimées, sinon
    pas de gagnant : une égalité se dit, elle ne se tranche pas au hasard."""
    by_key = {o.casefold(): o for o in options}
    counts, votes = {o: 0 for o in options}, []
    for report in reports:
        found = _VERDICT_LINE.findall(str(report.get('report') or ''))
        choice = by_key.get(found[-1].strip().strip('`*"\'').casefold()) if found else None
        votes.append(choice)
        if choice:
            counts[choice] += 1
    cast = sum(counts.values())
    best = max(counts, key=counts.get) if cast else None
    winner = best if best and counts[best] * 2 > cast else None
    return {'mode': 'vote', 'counts': counts, 'winner': winner,
            'agreement': round(counts[best] / cast, 2) if cast else 0.0,
            'abstentions': votes.count(None), 'votes': votes}


def _named_like(user, named: str, limit: int = 8) -> list:
    """Les clés d'arbitre OUVERTES au compte les plus proches de ce que la demande a nommé (« claude »,
    « claude-abo:opus-5-6 » → `claude_code:opus`) : les modèles de conversation LANÇABLES qu'il voit
    (`development_models.launchable` — locaux installés, distants que ses clés et son profil ouvrent
    au choix, `allowed_cloud_keys(automatic=False)` ; ni un modèle proposé non validé, ni une ligne
    qu'il ne voit pas), classés par le nombre de mots du nom donné qu'ils portent. Sans mot commun,
    le lot du concile."""
    try:
        from wama.common.services.development_models import launchable
        from wama.model_manager.services.cloud_models import allowed_cloud_keys
        words = {w for w in re.split(r'[^a-z0-9]+', str(named).lower()) if len(w) >= 3}
        scored = []
        for row in launchable(allowed_cloud_keys(user, automatic=False), user):
            key = row.model_key
            text = f'{key} {row.name}'.lower()
            score = sum(1 for w in words if w in text)
            if score:
                scored.append((-score, key))
        if scored:
            return [key for _, key in sorted(scored)[:limit]]
        return list(_sub_agent_candidates(user, council=True)[0])[:limit]
    except Exception:
        logger.debug("[ai_chat] arbitres ouverts non listés", exc_info=True)
        return []


def _delegate_wave(user, args: dict, *, provider, llm_model, depth, deadline, budget: int,
                   say=None, retry_decider: bool = False) -> tuple:
    """Une VAGUE de sous-agents : `task` seul, ou `tasks` (plusieurs tâches indépendantes). Chaque
    tâche prend un couloir (`_sub_agent_lanes`) ; les couloirs tournent EN MÊME TEMPS, les tâches
    d'un même couloir l'une après l'autre. Au-delà de `budget` (le reste du plafond du tour), les
    tâches ne partent pas, et le résultat le dit.

    COMPOSITION, PAS UN MODE (étape 4, décision de Fabien du 29/10 : « pas un council figé ») : la
    même question à plusieurs agents (`task` + `agents`, des domaines du registre — un domaine
    répété donne plusieurs modèles), puis `decide` conclut : un VOTE sur `options`, ou un DÉCIDEUR
    (`synthesis`), qui compte dans le plafond.

    Rend (résultat pour le MODÈLE, trace des sous-agents, usage). Le modèle ne lit que les
    RAPPORTS (et la décision) ; la trace garde, par sous-agent, sa tâche, son modèle, ses étapes et
    sa durée.

    `say(texte)` : la vague DIT où elle en est (agents lancés, chaque avis reçu, remplacement,
    relectures, arbitre) — `WAMA_HARNESS §9` chantier 4, « les étapes des sous-agents à l'écran ».
    `retry_decider` : un arbitre nommé refusé arrête la vague AVANT qu'elle parte, avec les clés
    ouvertes au compte (`_DECIDER_REFUSED_FIRST`) — l'appelant ne le demande qu'une fois par tour."""
    args = args or {}
    say = say or (lambda text: None)
    raw, agents = args.get('tasks'), args.get('agents')
    council = False
    if isinstance(raw, list) and raw:
        tasks = [t if isinstance(t, dict) else {'task': t} for t in raw]
    elif isinstance(agents, list) and agents:
        tasks = [{'task': args.get('task'), 'domain': agent} for agent in agents]
        council = True
    else:
        tasks = [args]
    decide = args.get('decide') or None
    # Un COUNCIL — la même question à plusieurs agents, ou une décision commune — prend d'abord
    # des modèles DISTANTS (`_sub_agent_lanes`).
    council = council or decide is not None
    options = [str(o).strip() for o in args.get('options') or () if str(o).strip()]
    if decide is not None and decide not in DECISION_MODES:
        return ({'error': f"{DELEGATE_TOOL} : `decide` vaut {' ou '.join(DECISION_MODES)}."}, [], {})
    if decide == 'vote' and len(options) < 2:
        return ({'error': f"{DELEGATE_TOOL} : un vote demande au moins deux `options`."}, [], {})
    if decide == 'vote':
        suffix = _VOTE_SUFFIX.format(options=' | '.join(options))
        tasks = [{**t, 'task': f"{str(t.get('task') or '').strip()}{suffix}"}
                 if str(t.get('task') or '').strip() else t for t in tasks]
    # Une tâche VIDE n'occupe ni couloir ni remplaçant : l'appel est refusé entier, tout de suite.
    if any(not str((t or {}).get('task') or '').strip() for t in tasks):
        return {'error': f"{_TASK_REQUIRED} Rien n'a été lancé."}, [], {}
    # L'arbitre NOMMÉ par la demande (M9) : admis par la porte commune, ou refusé en le disant.
    decider, decider_refused = _named_decider(user, args.get('decider'), decide)
    if decider_refused and retry_decider and decide in ('synthesis', 'review'):
        named = str(args.get('decider') or '').strip()
        return ({'error': _DECIDER_REFUSED_FIRST.format(
            key=named, reason=_refusal_reason(user, named, decide),
            open=', '.join(_named_like(user, named)) or 'aucun'), DECIDER_RETRY: True}, [], {})
    # L'arbitre que l'utilisateur a CHOISI (la demande, sinon son réglage) — lu AVANT la réserve, qui
    # pose à sa place un arbitre TIRÉ : lui seul conclut encore si un seul modèle rend les avis.
    chosen = _chosen_decider_key(user, decider) if decide in ('synthesis', 'review') else ''
    # Sinon, l'arbitre tiré a sa place RÉSERVÉE avant les couloirs (`_reserved_arbiter`).
    decider = _reserved_arbiter(user, decide, decider)
    # Le décideur est un sous-agent de plus : sa place se réserve avant la vague.
    room = max(budget - (decide in ('synthesis', 'review')), 0)
    kept, dropped = tasks[:room], tasks[room:]
    lanes = _sub_agent_lanes(user, provider, llm_model, len(kept), council=council, decider=decider)
    if council and len(kept) > 1 and len(set(lanes)) < 2:
        return ({'error': _COUNCIL_NEEDS_MODELS.format(
            lanes=', '.join(turn_model_key(*lane) or '?' for lane in lanes))}, [], {})
    assignment = [i % len(lanes) for i in range(len(kept))]

    # Les modèles que la vague a pris, et le verrou de leur liste : un agent en panne est REMPLACÉ
    # une fois (`_replacement_lane`), depuis le fil de son couloir.
    taken, lock = {turn_model_key(*lane) for lane in lanes}, threading.Lock()
    # Les couloirs dont le modèle n'a pas répondu, et le compte des tâches rendues (dit au fil).
    silent, done = set(), [0]
    models = ', '.join(dict.fromkeys(turn_model_key(*lane) or '?' for lane in lanes))
    if council and kept:
        arbiter = f" ; arbitre : {decider}" if decider and decide in ('synthesis', 'review') else ''
        say(f"Concile réuni : {len(kept)} avis demandés ({models}){arbiter}.")
    elif kept:
        say(f"{len(kept)} sous-agent(s) lancé(s) ({models}).")

    def answering_lane(own):
        """Un AUTRE couloir DISTANT de la vague dont le modèle répond encore : il reprend la tâche
        d'un couloir en échec quand aucun modèle neuf ne reste. Jamais un local : il ne reçoit pas
        deux appels à la fois (`_run_lanes`)."""
        try:
            from wama.model_manager.services.cloud_models import is_cloud_key
            return next((k for k, lane in enumerate(lanes)
                         if turn_model_key(*lane) not in silent | {own}
                         and is_cloud_key(turn_model_key(*lane))), None)
        except Exception:
            return None

    def attempt(i, lane):
        try:
            return _delegate(user, kept[i], provider=lane[0], llm_model=lane[1], depth=depth,
                             deadline=deadline, council=council)
        except Exception as e:
            # L'échec d'UN sous-agent est son rapport ; il ne fait pas tomber le tour.
            logger.exception("[ai_chat] sous-agent en panne")
            return {'error': f"Sous-agent en panne : {e}"}, [], {}

    def work(i, lane):
        started = time.monotonic()
        own = turn_model_key(*lane)
        if own in silent:
            result, steps, usage = {'error': _LANE_SILENT.format(model=own)}, [], {}
        else:
            result, steps, usage = attempt(i, lane)
        replaced = None
        if 'error' in result:
            with lock:
                # Muet = le MODÈLE n'a pas répondu (délai, panne). Une réponse vide à CETTE tâche
                # (`unanswered`) ne dit rien de la suivante : son couloir garde ses tâches.
                if not result.get('unanswered'):
                    silent.add(own)
                spare = _replacement_lane(user, taken, council=council, decider=decider)
                if spare is not None:
                    taken.add(turn_model_key(*spare))
                    lanes.append(spare)
                    assignment[i] = len(lanes) - 1      # sa relecture suit le remplaçant
                else:
                    # Aucun modèle neuf : un autre couloir de la vague, qui répond, reprend la tâche.
                    k = answering_lane(own)
                    if k is not None:
                        spare, assignment[i] = lanes[k], k
            if spare is not None:
                logger.info("[ai_chat] sous-agent remplacé : %s → %s", lane, spare)
                say(f"{own} n'a pas répondu : sa tâche est confiée à {turn_model_key(*spare)}.")
                replaced = result['error']
                result, steps, more = attempt(i, spare)
                _add_usage(usage, more)
                if 'error' in result and not result.get('unanswered'):
                    with lock:
                        silent.add(turn_model_key(*spare))
        seconds = round(time.monotonic() - started, 1)
        with lock:
            done[0] += 1
            count = done[0]
        from wama.common.utils.durations import format_elapsed
        took = format_elapsed(seconds) or "moins d'une seconde"
        say(f"{'Avis' if council else 'Rapport'} {count}/{len(kept)} "
            + (f"en échec ({own}, {took})." if 'error' in result
               else f"reçu ({result.get('model') or own}, {took})."))
        return result, steps, usage, seconds, replaced

    outcomes = _run_lanes(list(lanes), list(assignment), work)
    reports, trace, usage = [], [], {}
    for task_args, (result, steps, sub_usage, seconds, replaced) in zip(kept, outcomes):
        task = str(task_args.get('task') or '')
        reports.append({'task': task, **result})
        trace.append({'task': task, 'model': result.get('model', ''), 'steps': steps,
                      'seconds': seconds, **({'replaced': replaced} if replaced else {})})
        for key, value in sub_usage.items():
            usage[key] = (usage.get(key) or 0) + (value or 0)
        logger.info("[ai_chat] sous-agent : %s s, %s, outils %s, %s", seconds,
                    result.get('model', ''), [step['tool'] for step in steps],
                    'échec' if 'error' in result else 'rapport rendu')
    tool_result = {'reports': reports}
    if decider_refused:
        tool_result['decider_refused'] = decider_refused
    if dropped:
        tool_result['not_run'] = _DELEGATIONS_EXHAUSTED.format(limit=MAX_DELEGATIONS_PER_TURN)
    if not reports or all('error' in r for r in reports):
        # Aucun rapport : un REFUS, que la trace du tour dit (`_refusals_notice`).
        tool_result['error'] = (reports[0]['error'] if reports
                                else _DELEGATIONS_EXHAUSTED.format(limit=MAX_DELEGATIONS_PER_TURN))
        return tool_result, trace, usage
    opinions = [turn_model_key(*lanes[assignment[i]])
                for i, report in enumerate(reports) if 'error' not in report]
    lone_arbiter = ''
    if council and len(tasks) > 1 and len(set(opinions)) == 1:
        # Tous les avis RENDUS viennent d'un modèle (les autres muets, sans réponse, ou leurs tâches
        # reprises par lui) — un seul avis rendu sur plusieurs demandés compris : ils sont rendus,
        # sans conclusion « du concile » — ni relectures croisées, ni arbitre, ni vote. La borne est
        # ce qui a été DEMANDÉ (`tasks`, le budget du tour a pu n'en garder qu'une) : une tâche
        # demandée seule se conclut.
        # Une exception, DÉCIDÉE (`_ONE_MODEL_ARBITER`) : l'arbitre CHOISI par l'utilisateur, d'un
        # autre modèle que les avis, conclut — seul, sans relectures ni remplaçant tiré.
        lone_arbiter = chosen if chosen and chosen != opinions[0] else ''
        if not lone_arbiter:
            tool_result['one_model'] = _ONE_MODEL_OPINIONS.format(count=len(opinions),
                                                                  model=opinions[0])
            if decide:
                tool_result['decision'] = {'mode': decide, 'error': _ONE_MODEL_NO_DECISION.format(
                    count=len(opinions), model=opinions[0])}
            return tool_result, trace, usage
        tool_result['one_model'] = _ONE_MODEL_ARBITER.format(
            count=len(opinions), model=opinions[0], arbiter=lone_arbiter)
        say(f"Les {len(opinions)} avis viennent d'un seul modèle ({opinions[0]}) : pas de relectures "
            f"croisées, l'arbitre choisi ({lone_arbiter}) conclut seul.")
    if decide == 'vote':
        tool_result['decision'] = _tally(reports, options)
        return tool_result, trace, usage
    if decide in ('synthesis', 'review'):
        question = str(args.get('task') or '').strip() or '; '.join(r['task'] for r in reports)
        anonymised = _anonymise(reports)
        reviews, ranking = '', None
        if decide == 'review' and not lone_arbiter:
            say(f"{len(opinions)} avis reçus : relectures croisées en cours.")
            ranking, review_trace, review_usage = _peer_review(
                user, question, anonymised, lanes, assignment, depth=depth, deadline=deadline)
            trace.extend(review_trace)
            _add_usage(usage, review_usage)
            reviews = _reviews_block(review_trace, ranking)
        # L'arbitre n'est jamais un modèle qui a DONNÉ un avis : un couloir en panne ou sans
        # réponse, remplacé, n'en a pas donné (`assignment` suit le remplaçant). Vécu le
        # 2026-12-08 (session e7) : le couloir d'un agent sans réponse restait exclu, le dernier
        # distant libre avait siégé comme remplaçant, et l'arbitre tombait sur un local occupé.
        sat = {turn_model_key(*lanes[assignment[i]])
               for i, report in enumerate(reports) if 'error' not in report}
        # `errors` : l'échec de CHAQUE arbitre, le premier compris (le 2026-12-25, seule l'erreur
        # du remplaçant était dite — celle de l'arbitre choisi, la cause, restait au journal).
        failed, errors, decision = [], [], None
        # Un seul modèle a rendu les avis : l'arbitre CHOISI, et lui seul — s'il échoue, aucun
        # arbitre tiré ne conclut à sa place une vague qui n'est pas un concile.
        for _ in range(1 if lone_arbiter else DECIDER_ATTEMPTS):
            lane = (_lane_of(lone_arbiter) if lone_arbiter
                    else _decider_lane(user, provider, llm_model, sat, failed, decider))
            if lane is None:
                break
            say(f"L'arbitre ({turn_model_key(*lane)}) lit les avis et conclut.")
            decision, entry, decider_usage = _synthesise(
                user, question, anonymised, lane=lane,
                depth=depth, deadline=deadline, reviews=reviews)
            trace.append(entry)
            _add_usage(usage, decider_usage)
            if 'error' not in decision:
                break
            failed.append(turn_model_key(*lane))
            errors.append(f"{turn_model_key(*lane)} — {decision['error']}")
            say(f"Arbitre en échec ({turn_model_key(*lane)}).")
            logger.info("[ai_chat] décideur en échec : %s", lane)
        if decision is None:
            decision = {'error': _NO_ARBITER, 'next_step': _CONCLUDE_YOURSELF}
        elif 'error' in decision:
            decision = {'error': _ARBITER_FAILED.format(models=', '.join(failed),
                                                        error=' ; '.join(errors)),
                        'next_step': _CONCLUDE_YOURSELF}
        elif failed:
            decision['replaced'] = failed
            decision['replaced_errors'] = errors
        if lone_arbiter and 'error' in decision:
            tool_result['one_model'] = _ONE_MODEL_ARBITER_FAILED.format(
                count=len(opinions), model=opinions[0], arbiter=lone_arbiter)
            decision['one_model'] = _ONE_MODEL_UNDECIDED.format(count=len(opinions), model=opinions[0])
        elif lone_arbiter:
            decision['one_model'] = _ONE_MODEL_DECIDED.format(count=len(opinions), model=opinions[0])
        decision['mode'] = decide
        if ranking is not None:
            decision['ranking'] = ranking
        tool_result['decision'] = decision
    return tool_result, trace, usage


#: Ce que le tour dit quand il lance une vague, et quand un outil vient de rendre son résultat.
_WAVE_DRAWING = "Sous-agents : tirage des modèles."
_TOOL_RESULT_READ = "Je lis le résultat de {tool}."


def _turn_voice(on_event, depth: int = 0):
    """`say(texte, wave=None)` du tour : ce qu'il FAIT, dit pendant qu'il le fait (2026-12-25,
    demande de Fabien : « explique mieux ce qu'il fait plutôt que de rester muet » — discussion n° 52,
    jusqu'à 14 minutes sans un signe). Deux lecteurs, une seule phrase : la surface qui écoute le
    tour (événement `progress`) et la marque du tour en cours (`conversation_store.note_running`),
    que lisent la page rechargée et le tour SUIVANT de la même discussion. Un sous-agent ne dit
    rien : il écraserait la phrase du tour qui l'attend."""
    if depth:
        return lambda text, wave=None: None
    from wama.common.services import conversation_store
    slot = conversation_store.running_slot()

    def say(text: str, wave=None) -> None:
        conversation_store.note_running(text, wave=wave, slot=slot)
        if on_event is not None:
            try:
                on_event({'type': 'progress', 'text': text})
            except Exception:
                logger.debug("[ai_chat] progression non diffusée", exc_info=True)
    return say


def _readable_args(tool_name: str, args) -> tuple:
    """(arguments, nombre de caractères ILLISIBLES — 0 s'ils se lisent). Deux formes mesurées dans
    la discussion n° 52 (quatre appels de `delegate` rendus « `task` est requis ») : l'enveloppe
    répétée (`{"args": {…}}` ou `{"args": "<JSON>"}`), qui se déplie quand l'outil n'a pas de
    paramètre `args` ; et `_raw`, le JSON que le fournisseur n'a pas su lire
    (`llm_utils.tool_call_text`) — relu s'il se lit, sinon refusé en le DISANT
    (`_UNREADABLE_ARGS`) : l'erreur d'un outil sur des arguments absents n'apprenait rien."""
    def takes_args() -> bool:
        if tool_name == DELEGATE_TOOL:
            return False
        try:
            from wama.tool_api import TOOL_REGISTRY, _tool_signature
            return 'args' in _tool_signature(TOOL_REGISTRY[tool_name]).parameters
        except Exception:
            return True          # outil hors du registre (surface de développement, programme) : intact

    if isinstance(args, dict) and set(args) == {'args'} and not takes_args():
        inner = args['args']
        if isinstance(inner, str):
            try:
                inner = json.loads(inner)
            except ValueError:
                return args, len(args['args'])
        if isinstance(inner, dict):
            args = inner
    if isinstance(args, dict) and set(args) == {'_raw'}:
        raw = args['_raw']
        try:
            parsed = json.loads(raw) if isinstance(raw, str) else None
        except ValueError:
            parsed = None
        return (parsed, 0) if isinstance(parsed, dict) else (args, len(str(raw)))
    return args, 0


def _named_decider(user, value, decide) -> tuple:
    """(clé admise, refus dit) de l'arbitre que la DEMANDE nomme (`decider` de la délégation,
    2026-12-19 — `WAMA_QUALITE §10.13` M9). La porte est celle du choix d'un modèle de conversation
    (`check_chat_model` : le catalogue, les clés et le profil du compte), la même que le réglage
    `council_decider` ; un arbitre sans décision à rendre (`decide` absent ou vote) est refusé lui
    aussi. Rend ('', '') sans arbitre nommé."""
    key = str(value or '').strip()
    if not key:
        return '', ''
    reason = _refusal_reason(user, key, decide)
    return (key, '') if not reason else ('', _DECIDER_REFUSED.format(key=key, reason=reason))


def _refusal_reason(user, key: str, decide) -> str:
    """Pourquoi l'arbitre nommé `key` n'est pas retenu, '' s'il l'est : la porte commune
    (`check_chat_model`) et SA raison — celle que lisent aussi les réglages, l'API et `!modele`."""
    if decide not in ('synthesis', 'review'):
        return "seule une décision `synthesis` ou `review` a un arbitre."
    error, _code = check_chat_model(user, key)
    return error.rstrip('.') + '.' if error else ''


def _add_usage(total: dict, more: dict) -> None:
    for key, value in (more or {}).items():
        total[key] = (total.get(key) or 0) + (value or 0)


def _run_lanes(lanes: list, assignment: list, work) -> list:
    """Exécute `work(i, couloir)` pour chaque travail `i`, sur le couloir `assignment[i]` : les
    couloirs EN MÊME TEMPS (un fil chacun, ses connexions refermées), les travaux d'un même couloir
    l'un après l'autre — un serveur local ne reçoit jamais deux appels à la fois. UNE exécution pour
    la vague des sous-agents et pour leurs relectures. Rend les résultats dans l'ordre des travaux."""
    outcomes = [None] * len(assignment)
    queues = [[i for i, lane in enumerate(assignment) if lane == k] for k in range(len(lanes))]
    busy = [k for k, queue in enumerate(queues) if queue]

    def run_lane(k):
        try:
            for i in queues[k]:
                outcomes[i] = work(i, lanes[k])
        finally:
            if len(busy) > 1:
                from django.db import connections
                connections.close_all()

    if len(busy) > 1:
        # Chaque couloir tourne dans une COPIE du contexte du tour (2026-12-07, revérification) : un
        # fil d'exécution ne reçoit pas les `ContextVar` de celui qui le lance. Sans elle, un
        # sous-agent lancé depuis un salon perdait le LIEU qui parle (`conversation_store.speaking`)
        # et l'outil des discussions se croyait au web — il listait les discussions privées.
        import contextvars
        from concurrent.futures import ThreadPoolExecutor
        contexts = {k: contextvars.copy_context() for k in busy}     # copiés ICI, dans le tour
        with ThreadPoolExecutor(max_workers=len(busy), thread_name_prefix='wama-sub-agent') as pool:
            list(pool.map(lambda k: contexts[k].run(run_lane, k), busy))
    else:
        for k in busy:
            run_lane(k)
    return outcomes


def _anonymise(reports: list) -> dict:
    """Les rapports réussis, ANONYMES et MÉLANGÉS (un juge LLM préfère le premier avis lu) : une
    lettre par avis, la même pour les relecteurs et pour le décideur."""
    import random

    valid = [i for i, r in enumerate(reports) if 'error' not in r]
    random.shuffle(valid)
    letters = [chr(ord('A') + n) for n in range(len(valid))]
    # Un avis COUPÉ (`cut`) le dit à ses lecteurs : sa fin manque, il ne se juge pas comme complet.
    def head(letter, report):
        return f"Avis [{letter}]{_CUT_OPINION_MARK if report.get('cut') else ''} :"
    return {'letters': dict(zip(letters, valid)),
            'text': '\n\n'.join(f"{head(letter, reports[i])}\n{reports[i].get('report', '')}"
                                for letter, i in zip(letters, valid))}


_CUT_OPINION_MARK = " (COUPÉ à la limite de longueur : sa fin manque)"


def _parse_ranking(text: str, letters) -> list:
    """Le classement d'un relecteur : les lettres après `CLASSEMENT FINAL:` (sinon dans tout le
    texte), dans l'ordre, sans doublon, hors des lettres inconnues — la lecture du LLM Council
    (`parse_ranking_from_text`), qui, elle, gardait doublons et inconnues."""
    text = str(text or '')
    mark = _RANKING_MARK.search(text)
    section = text[mark.end():] if mark else text
    found = _RANKED_LABEL.findall(section) or _ANY_LABEL.findall(section)
    ranking = []
    for letter in (f.upper() for f in found):
        if letter in letters and letter not in ranking:
            ranking.append(letter)
    return ranking


def _aggregate_rankings(rankings: list, own: list, letters) -> list:
    """Le classement agrégé : le RANG MOYEN de chaque avis (plus bas = meilleur), comme le LLM
    Council (`calculate_aggregate_rankings`) — sauf le rang qu'un relecteur donne à SON avis (`own`),
    qui ne compte pas : les rangs se renumérotent sans lui. Un avis qu'un relecteur oublie ne reçoit
    rien de lui (pas de pénalité, comme là-bas). Déterministe."""
    positions = {letter: [] for letter in letters}
    for ranking, mine in zip(rankings, own):
        rank = 0
        for letter in ranking:
            if letter == mine:
                continue
            rank += 1
            positions[letter].append(rank)
    rows = [{'letter': letter, 'average_rank': round(sum(p) / len(p), 2) if p else None,
             'rankings': len(p)} for letter, p in positions.items()]
    return sorted(rows, key=lambda row: (row['average_rank'] is None, row['average_rank'] or 0,
                                         row['letter']))


def _peer_review(user, question: str, anonymised: dict, lanes: list, assignment: list, *,
                 depth, deadline) -> tuple:
    """La RELECTURE CROISÉE (`review`, le LLM Council) : chaque agent qui a rendu un avis le relit
    avec les autres, anonymes, et les classe — sur SON couloir (même modèle que son avis), en même
    temps que les autres couloirs. Il VÉRIFIE les faits avec les outils de lecture d'un sous-agent
    (profondeur + 1, `REVIEW_MAX_ITERATIONS` actions — 2026-11-04, `_REVIEW_BRIEF`). Rend
    (classement agrégé, trace, usage)."""
    letters = anonymised['letters']
    own_letter = {index: letter for letter, index in letters.items()}
    reviewers = sorted(letters.values())
    message = _REVIEW_BRIEF.format(question=question, opinions=anonymised['text'])

    def work(n, lane):
        started = time.monotonic()
        try:
            sub = run_assistant_turn(user, message, provider=lane[0], model=lane[1], history=[],
                                     surface='agent', depth=depth + 1,
                                     max_iterations=REVIEW_MAX_ITERATIONS,
                                     deadline=_sub_deadline(deadline), on_event=_STREAM_ONLY)
        except Exception as e:
            logger.exception("[ai_chat] relecteur en panne")
            sub = {'error': f"Relecteur en panne : {e}"}
        return sub, round(time.monotonic() - started, 1)

    outcomes = _run_lanes(lanes, [assignment[i] for i in reviewers], work)
    rankings, own, trace, usage = [], [], [], {}
    for index, (sub, seconds) in zip(reviewers, outcomes):
        ranking = [] if 'error' in sub else _parse_ranking(sub.get('response'), letters)
        rankings.append(ranking)
        own.append(own_letter[index])
        trace.append({'task': question, 'role': 'reviewer', 'model': sub.get('model', ''),
                      'own': own_letter[index], 'ranking': ranking,
                      'text': sub.get('response', '') if 'error' not in sub else sub['error'],
                      'steps': [], 'seconds': seconds})
        _add_usage(usage, sub.get('usage'))
    return _aggregate_rankings(rankings, own, letters), trace, usage


def _reviews_block(review_trace: list, ranking: list) -> str:
    """Ce que le décideur lit des relectures : chacune, anonyme, puis le classement agrégé."""
    texts = '\n\n'.join(f"Relecture {n} :\n{entry.get('text', '')}"
                        for n, entry in enumerate(review_trace, start=1))
    ranked = ' · '.join(f"[{row['letter']}] {row['average_rank']}" for row in ranking
                        if row['average_rank'] is not None)
    return (f"\n\nRelectures croisées des agents :\n\n{texts}\n\nClassement agrégé (rang moyen, "
            f"plus bas = meilleur) : {ranked or 'aucun classement lisible'}")


def _sub_deadline(deadline):
    """L'échéance d'un sous-agent : `SUB_AGENT_SECONDS`, bornée par celle du tour qui délègue."""
    sub_deadline = time.monotonic() + SUB_AGENT_SECONDS
    return sub_deadline if deadline is None else min(sub_deadline, deadline)


#: Les SUITES qu'un avis ou la conclusion du concile peut demander quand sa réponse est coupée
#: (2026-12-14 : une seule laissait des avis coupés au milieu d'une question).
COUNCIL_CONTINUATIONS = 3


def _council_reply(user) -> dict:
    """Le plafond et les suites d'une réponse du concile : la limite du compte, posée à la page des
    limites (`accounts.limits.COUNCIL_REPLY_TOKENS`, 0 = sans plafond)."""
    from wama.accounts import limits
    tokens = limits.effective(user, limits.COUNCIL_REPLY_TOKENS) if user is not None else REPLY_TOKENS
    return {'reply_tokens': tokens, 'cut_continuations': COUNCIL_CONTINUATIONS}


def _synthesise(user, question: str, anonymised: dict, *, lane, depth, deadline,
                reviews: str = '') -> tuple:
    """Le DÉCIDEUR d'une vague : un tour de la même boucle, sans aucun outil, qui lit les rapports
    réussis ANONYMES et MÉLANGÉS (`_anonymise`) — et les relectures croisées s'il y en a — et
    tranche. La correspondance lettre → agent reste dans la trace : le modèle du parent lit la
    décision, l'utilisateur peut voir qui a dit quoi.

    Rend (décision pour le MODÈLE, entrée de trace, usage)."""
    letters = anonymised['letters']
    started = time.monotonic()
    sub = run_assistant_turn(user, _DECIDER_BRIEF.format(question=question,
                                                         opinions=anonymised['text'],
                                                         reviews=reviews),
                             provider=lane[0], model=lane[1], history=[], surface='agent',
                             depth=depth + 1, allowed_tools=frozenset(),
                             # Un tour par suite possible : sans outil, rien d'autre ne les prend.
                             max_iterations=1 + COUNCIL_CONTINUATIONS,
                             deadline=_sub_deadline(deadline), on_event=_STREAM_ONLY,
                             **_council_reply(user))
    seconds = round(time.monotonic() - started, 1)
    entry = {'task': question, 'role': 'decider', 'model': sub.get('model', ''),
             'steps': sub.get('tool_steps') or [], 'seconds': seconds, 'letters': letters}
    logger.info("[ai_chat] décideur : %s s, %s, %s avis", seconds, sub.get('model', ''), len(letters))
    if 'error' in sub:
        return {'error': f"Décideur en échec : {sub['error']}"}, entry, sub.get('usage') or {}
    if sub.get('unanswered'):
        # Une réponse VIDE n'est pas une conclusion (comme un agent, `_delegate`).
        return ({'error': f"Décideur sans réponse : {sub.get('response', '')}"},
                entry, sub.get('usage') or {})
    return ({'text': sub.get('response', ''), 'model': sub.get('model', '')},
            entry, sub.get('usage') or {})


def _delegate(user, args: dict, *, provider, llm_model, depth, deadline,
              council: bool = False) -> tuple:
    """Un sous-agent : un tour de CETTE boucle, contexte neuf, profondeur + 1 (donc lecture seule,
    `sub_agent_tools`), synchrone — le parent attend son rapport. Le fournisseur et le modèle sont
    ceux de son COULOIR (`_delegate_wave`) : celui du tour, ou un autre serveur. Un agent de
    COUNCIL (`council`) reçoit la consigne d'un AVIS (`_COUNCIL_AGENT_BRIEF`), pas d'une enquête.

    Rend (résultat pour le MODÈLE, étapes du sous-agent pour la TRACE, usage) : le parent ne lit que
    le rapport, jamais les résultats d'outils du sous-agent — c'est l'isolation du contexte. Un tour
    sans réponse rédigée (`unanswered`) est un ÉCHEC, pas un rapport : il ne se relit ni ne se
    classe comme un avis (vécu le 2026-11-04 — l'avis « C » d'un council était cet avertissement)."""
    from wama.common.utils.assistant_skills import resolve_domain

    task = str((args or {}).get('task') or '').strip()
    if not task:
        return {'error': _TASK_REQUIRED}, [], {}
    domain = resolve_domain((args or {}).get('domain'))
    brief = _COUNCIL_AGENT_BRIEF if council else _SUB_AGENT_BRIEF
    sub = run_assistant_turn(user, brief + task, provider=provider, model=llm_model,
                             history=[], domain=None if domain.development else domain.key,
                             surface='agent', depth=depth + 1,
                             max_iterations=SUB_AGENT_MAX_ITERATIONS,
                             deadline=_sub_deadline(deadline), on_event=_STREAM_ONLY,
                             **(_council_reply(user) if council else {}))
    steps, usage = sub.get('tool_steps') or [], sub.get('usage') or {}
    if 'error' in sub:
        return {'error': f"Sous-agent en échec : {sub['error']}"}, steps, usage
    if sub.get('unanswered'):
        # `unanswered` : le modèle a RÉPONDU, vide — une donnée que lit la vague (`_delegate_wave` :
        # son couloir n'est pas muet), jamais la phrase à reconnaître.
        return ({'error': f"Sous-agent sans rapport : {sub.get('response', '')}",
                 'model': sub.get('model', ''), 'unanswered': True}, steps, usage)
    return ({'report': sub.get('response', ''), 'model': sub.get('model', ''),
             'tools_used': [step['tool'] for step in steps],
             **({'cut': True} if sub.get('cut') else {})}, steps, usage)
#: Si le modèle veut ENCORE un outil : la trace de ce qui a été exécuté, jamais l'appel brut.
_TOOL_LIMIT_NOTICE = (
    "⚠ J'ai atteint la limite d'actions pour ce tour sans pouvoir conclure.{done} Demandez-moi "
    "« quel est le statut ? » pour la suite.")
#: Ce qui remplace, dans l'historique, une réponse passée restée vide.
_HISTORY_EMPTY_PLACEHOLDER = "(Ce tour s'est terminé sans réponse rédigée.)"
#: Joint au nouvel essai d'une réponse VIDE : répondre, ou appeler l'outil par le format lu ici.
_EMPTY_ANSWER_RETRY_PROMPT = (
    "Ta réponse précédente était vide. Réponds maintenant à l'utilisateur, ou, pour appeler un "
    "outil, écris son appel JSON dans ta réponse : {\"tool\": \"<nom>\", \"args\": {…}}.")
#: Joint à la demande de SUITE d'une réponse coupée à la limite de longueur.
_CUT_CONTINUE_PROMPT = (
    "Ta réponse précédente a été coupée par la limite de longueur. Continue-la EXACTEMENT là où "
    "elle s'arrête — sans rien répéter, sans introduction — et termine-la.")
#: Joint à une réponse restée coupée après sa suite : ce qui manque se DIT, jamais en silence.
_CUT_NOTICE = "⚠ Réponse coupée par la limite de longueur du modèle : sa fin manque."
#: Joint au renvoi d'un appel d'outil illisible (JSON invalide).
_MALFORMED_CALL_PROMPT = (
    "Ton appel d'outil n'est pas un JSON valide (accolade, guillemet ou virgule manquants) : rien "
    "n'a été exécuté. Renvoie l'appel seul, en JSON valide : {\"tool\": \"<nom>\", \"args\": {…}} "
    "— ou réponds à l'utilisateur.")
#: Joint à une réponse qui n'a appelé AUCUN outil alors que le tour pilote un programme externe (Blender,
#: 2026-12-25 : « Je lance la suite… », « Réponds oui pour lancer » — et rien n'était lancé ni en attente ;
#: rejoué six fois sur gemma-4-31b, cinq annonces sans appel). Le modèle dit lui-même s'il fallait agir :
#: WAMA ne juge pas le sens de son texte.
_NO_ACTION_ANSWER = 'NO ACTION'
_PROGRAM_IDLE_PROMPT = (
    "[WAMA] You called no tool in this turn: nothing has been done in the program and nothing is waiting "
    "for the user's agreement. WAMA asks for that agreement itself, once the tool is called; never ask "
    "for it in your text. If the user asked for an action, call the tool now, for the first step only. "
    f"If no action was needed, answer exactly: {_NO_ACTION_ANSWER}")
#: Le modèle rappelé n'a ni appelé l'outil ni dit qu'il n'y avait rien à faire : le fait, par la trace.
_PROGRAM_IDLE_NOTICE = "_Aucune action n'a été faite dans le programme pendant cette réponse._"
#: Réponse finale VIDE, deux fois de suite : la trace de ce qui a été exécuté, jamais un vide.
_EMPTY_ANSWER_NOTICE = (
    "⚠ Le modèle n'a rédigé aucune réponse pour ce tour.{done} Reposez la question, ou "
    "demandez-moi « quel est le statut ? ».")
#: Joint à la réponse quand un outil appelé n'a JAMAIS réussi pendant le tour : le refus de WAMA,
#: dit par la trace et non par le modèle.
_REFUSALS_NOTICE = "⚠ Refusé par WAMA pendant ce tour — rien n'a été fait pour : {refusals}."
#: Un outil dont un appel a réussi PUIS dont le dernier a échoué : ce qui a réussi reste fait.
_LATE_FAILURES_NOTICE = ("⚠ Échec pendant ce tour, après un appel réussi du même outil — le "
                         "dernier appel n'a pas abouti pour : {failures}.")
#: Longueur d'un résultat d'outil d'un tour PASSÉ dans l'historique resservi : assez pour que le
#: modèle voie que la réponse venait d'un outil, pas assez pour noyer la fenêtre.
_HISTORY_RESULT_CHARS = 600
#: Le RAPPORT d'une tâche de développement raconté à un tour passé : borné, avec le geste qui donne
#: l'entier (`dev_read_report`). Il est entier au fil depuis le 2026-12-26 — trois des plus longs y
#: pesaient 66 000 caractères, resservis à chaque message.
_HISTORY_REPORT_CHARS = 4000
#: Suit la coupe d'une vague de sous-agents d'un tour passé : ce qui manque n'est pas perdu.
_HISTORY_WAVE_CUT = (" [coupé ici : {total} caractères au fil. Les rapports ENTIERS se rendent en "
                     "fichier par make_document(source='reports'), sans relancer les sous-agents.]")
#: Le « reste » d'un résultat borné PENDANT le tour (`_bounded_payload`) : rappeler l'outil plus
#: étroitement — sauf une vague de sous-agents, qu'on ne « rappelle » qu'en la relançant.
_BOUNDED_REST = "Pour le reste, rappelle l'outil avec un filtre, une limite ou un identifiant."
_BOUNDED_WAVE_REST = ("Ne relance PAS les sous-agents pour le reste : leurs rapports ENTIERS se rendent "
                      "en fichier par make_document(source='reports').")
#: Budget d'UN résultat d'outil renvoyé au MODÈLE pendant le tour (`WAMA_HARNESS §9` chantier 1).
#: Jusqu'au 2026-10-28 la boucle le réinjectait ENTIER : `get_item_detail` d'une transcription
#: pèse 61 642 caractères (mesuré le 22/09), renvoyés à CHAQUE itération suivante. Un FILET
#: au-dessus des bornes que les outils posent eux-mêmes (`get_item_result` 20 000, +20 % pour
#: l'enveloppe JSON, comme Codex) — 8 000 aurait coupé `read_web_page` à chaque appel (Fabien,
#: 28/10). Vaut en local comme sur le cloud ; la trace `tool_steps` garde tout (tranché le 23/09).
TOOL_RESULT_CHARS = 24_000
#: Fin conservée d'un résultat borné : `get_item_result` y range `truncated` et `total_chars`, qu'une
#: coupe du seul début ferait disparaître.
_TOOL_RESULT_TAIL = 4_000


#: Les outils qui préparent le modèle sans rien faire pour l'utilisateur : ni une action exécutée, ni un
#: exemple à lui resservir au tour suivant.
_LOOKUPS = ('describe_tools',)


def _nothing_done(tool_steps: list, also: tuple = ()) -> bool:
    """Le tour n'a-t-il encore RIEN interrogé ni fait — au plus lu un mode d'emploi (et ce que `also`
    nomme) ? Rien n'y source alors un numéro de tâche ni un fait sur les données de l'utilisateur."""
    return all(step.get('tool') in (*_LOOKUPS, *also) for step in tool_steps or ())


def _done_notice(tool_steps: list) -> str:
    """« Actions exécutées : … » par la trace — sans celles GARDÉES jusqu'à l'accord (`pending_actions`),
    que la réponse montre elle-même comme n'étant pas faites."""
    done = ', '.join(dict.fromkeys(step['tool'] for step in tool_steps or ()
                                   if not tool_trace.step_held(step)
                                   and step['tool'] not in _LOOKUPS))
    return f" Actions exécutées : {done}." if done else ''


def _refusals_notice(tool_steps: list) -> str:
    """L'échec d'un outil, par la TRACE du tour, jugé par APPEL : tout outil dont le DERNIER appel
    a rendu une erreur — '' sinon. Un outil qui a échoué puis réussi n'y figure pas. Deux phrases,
    parce que ce ne sont pas les mêmes faits : aucun appel n'a réussi (« rien n'a été fait »), ou
    un appel a réussi avant que le dernier échoue (ce qui a réussi reste fait).

    POURQUOI (2026-10-11, fil web n° 41) : deux fois de suite, gpt-oss (Albert) a répondu « a bien
    été installé » alors que chaque `install_model` du tour avait été refusé. Rien ne confrontait
    la réponse à la trace ; et un récit faux entre dans l'historique, qui le resservira. Contrôle
    sur la DONNÉE (le résultat des outils), jamais sur le sens du texte.

    Par APPEL depuis le 2026-11-28 (`WAMA_HARNESS §9`, C1) : la règle jugeait par OUTIL — un seul
    succès taisait tous les échecs suivants du même outil (mesuré le 18/11 : 3 tours sur 332).

    Deux étapes n'y comptent pas (2026-12-04) : celle GARDÉE jusqu'à l'accord — elle remplace l'essai
    refusé avant elle, sans être un succès —, et celle ACCORDÉE, dont `pending_actions.report` a déjà
    dit l'échec en tête de la réponse."""
    last_error, succeeded = {}, set()
    for step in tool_steps or []:
        if step.get('approved'):
            continue
        if tool_trace.step_held(step):
            last_error.pop(step['tool'], None)
            continue
        error = tool_trace.result_error(step.get('result'))
        if error:
            last_error[step['tool']] = str(error)
        else:
            succeeded.add(step['tool'])
            last_error.pop(step['tool'], None)

    def quoted(late: bool) -> str:
        # La longueur gardée d'un message d'erreur est celle de la trace (`tool_trace.ERROR_CHARS`).
        return ' ; '.join(f"{tool} (« {error[:tool_trace.ERROR_CHARS]} »)"
                          for tool, error in last_error.items() if (tool in succeeded) is late)

    refused, late = quoted(False), quoted(True)
    return '\n\n'.join(filter(None, (
        _REFUSALS_NOTICE.format(refusals=refused) if refused else '',
        _LATE_FAILURES_NOTICE.format(failures=late) if late else '')))
#: Ce qui remplace, dans l'historique, une réponse passée SANS outil qui citait un résultat.
_HISTORY_INVENTED_PLACEHOLDER = (
    "(Réponse retirée de l'historique : elle annonçait un résultat alors qu'aucun outil "
    "n'avait été appelé.)")


def _bounded_payload(payload: str, limit: int, rest: str = _BOUNDED_REST) -> str:
    """Un résultat trop long, borné en le DISANT : la taille d'origine en tête, puis le début et la
    fin. Le modèle sait qu'il ne voit qu'une partie et comment avoir le `rest`e (rappeler l'outil
    plus étroitement, par défaut) — une coupe muette le laisserait conclure sur un texte qu'il croit
    complet."""
    if len(payload) <= limit:
        return payload
    head, tail = payload[:limit - _TOOL_RESULT_TAIL], payload[-_TOOL_RESULT_TAIL:]
    return (f"[Résultat tronqué : {limit} caractères montrés sur {len(payload)}, le début et la "
            f"fin. {rest}]\n"
            f"{head}\n[… {len(payload) - limit} caractères omis …]\n{tail}")


def _load_dev_competence(user, message: str, domain, tool_steps: list, messages: list,
                         on_event=None) -> None:
    """Charge la compétence de DÉVELOPPEMENT dès qu'un outil `dev_*` est appelé sans elle
    (2026-10-30, décision de Fabien après le fil Discord n° 43 : « générer les backends via les
    mécanismes de WAMA » — le skill `dev` portait la chaîne d'intégration, mais le fil tournait en
    domaine général et l'assistant a improvisé avec Claude Code).

    Le même geste que le modèle aurait fait : `charger_competence(domaine='dev')`, joué par la
    boucle, à la trace comme toute étape — le fil s'en SOUVIENT donc (`last_loaded_domain`) et en
    sort comme d'habitude, au premier outil de la triade. Une fois par tour. Le prédicat est celui
    qui dit « cette étape fait entrer dans le code » (`development_models.is_development_step`),
    resté sans appelant quand la bascule de MODÈLE a été levée le 2026-10-12."""
    from wama.common.services.development_models import is_development_step
    from wama.common.utils.assistant_skills import DOMAINES, resolve_domain
    if resolve_domain(domain).development or any(
            step.get('tool') == 'charger_competence' and is_development_step(step)
            for step in tool_steps):
        return
    dev = next((d.key for d in DOMAINES if d.development), None)
    if dev is not None:
        _load_competence(dev, user, message, tool_steps, messages, on_event)


def _load_program_competence(tool_name: str, user, message: str, domain, tool_steps: list,
                             messages: list, on_event=None) -> None:
    """Le même geste pour un PROGRAMME externe (2026-12-25) : son socle
    (`assistant_skills.program_competences`), au premier appel d'un de ses outils, si le tour n'y est pas
    déjà et que le modèle ne l'a pas chargé. L'annonce demande de le charger AVANT d'agir ; ceci est le
    filet, et le fil s'en souvient : le tour suivant s'ouvre avec lui (`conversation_turn`)."""
    from wama.common.services import mcp_external
    from wama.common.utils.assistant_skills import program_competences
    base = next(iter(program_competences(mcp_external.program_of(tool_name))), None)
    if base is None or domain == base.key or any(
            step.get('tool') == 'charger_competence'
            and (step.get('args') or {}).get('domaine') == base.key for step in tool_steps):
        return
    _load_competence(base.key, user, message, tool_steps, messages, on_event)


def _drives_idly(domain, tool_steps: list, external_tools: list) -> bool:
    """Le tour pilote-t-il un programme externe OUVERT au compte sans en avoir appelé un seul outil — ni
    aucun autre ? Piloter : la compétence du tour, ou celle qu'il vient de charger, est la sienne."""
    from wama.common.utils.assistant_skills import resolve_domain
    if not _nothing_done(tool_steps, also=('charger_competence',)):
        return False
    keys = [domain, *((step.get('args') or {}).get('domaine') for step in tool_steps)]
    programs = {resolve_domain(key).program for key in keys if key} - {'', None}
    return bool(programs & {tool.get('source') for tool in external_tools})


def _load_competence(key: str, user, message: str, tool_steps: list, messages: list,
                     on_event=None) -> None:
    """`charger_competence(domaine=key)` joué par la BOUCLE : à la trace, dans l'échange, diffusé."""
    from wama.tool_api import execute_tool
    args = {'domaine': key, 'question': message or ''}
    started = time.monotonic()
    result = execute_tool('charger_competence', args, user, model_call=True)
    if 'error' in result:
        return
    tool_steps.append(tool_trace.step('charger_competence', args, result, started=started,
                                      automatic=True))
    if on_event is not None:
        on_event({'type': 'step', 'step': tool_steps[-1]})
    messages.append(_tool_result_message('charger_competence', result, limit=TOOL_RESULT_CHARS,
                                         announce=True))


def _tool_result_message(tool_name: str, tool_result, limit: int = None, *,
                         announce: bool = False) -> dict:
    """Le résultat d'un outil tel que le modèle le lit — UNE forme, dans la boucle du tour comme
    dans l'historique resservi (une forme différente ne serait pas reconnue comme un exemple).

    `announce` : la borne de la BOUCLE (`TOOL_RESULT_CHARS`), dite au modèle par
    `_bounded_payload`. L'historique garde sa coupe brute : à 600 caractères, l'en-tête en
    mangerait le tiers, et le modèle ne peut plus rappeler l'outil d'un tour passé — sauf une VAGUE
    de sous-agents (2026-12-25), dont les rapports entiers se rendent en fichier : sa coupe le dit
    (`_HISTORY_WAVE_CUT`), le modèle les croyait perdus et relançait le concile."""
    payload = json.dumps(tool_result, ensure_ascii=False, default=str)
    if limit and announce:
        payload = _bounded_payload(payload, limit, *(
            (_BOUNDED_WAVE_REST,) if tool_name == DELEGATE_TOOL else ()))
    elif limit and len(payload) > limit:
        payload = payload[:limit] + '…' + (
            _HISTORY_WAVE_CUT.format(total=len(payload)) if tool_name == DELEGATE_TOOL else '')
    return {"role": "user", "content": f"Résultat du tool {tool_name} : {payload}"}


def _add_tool_exchange(messages: list, step: dict, pictures: list | None = None) -> None:
    """Une étape jouée hors de la boucle (action accordée, vue prise par WAMA), telle que la boucle l'aurait
    écrite : l'appel, puis son résultat — et les images qui l'accompagnent, pour un modèle qui les voit."""
    messages.append({"role": "assistant", "content": json.dumps(
        {'tool': step['tool'], 'args': step['args']}, ensure_ascii=False, default=str)})
    messages.append({**_tool_result_message(step['tool'], step['result'], limit=TOOL_RESULT_CHARS,
                                            announce=True), **({'images': pictures} if pictures else {})})


def _sanitize_history(history, limit: int = 20) -> list:
    """
    Assainit l'historique fourni par le client : seuls les tours `user`/`assistant` à
    contenu textuel passent. Indispensable depuis que la boucle est exposée à une surface
    token (un client ne doit pas pouvoir injecter un tour `system`).

    `limit` borne les TOURS (10 échanges), avant dépliage des outils : borner après couperait
    un échange entre l'appel et son résultat.

    ⚠⚠ LES OUTILS D'UN TOUR PASSÉ SONT DÉPLIÉS (2026-10-05). Un tour d'assistant qui porte des
    `tool_steps` (store, `conversation_store.history`) est resservi comme la boucle l'a joué :
    l'appel `{"tool": …}`, son résultat (tronqué), puis la réponse. Sans cela, l'historique ne
    montrait que des réponses SANS outil, et le modèle les imitait — fil Discord n° 11 : le
    même modèle et le même message appellent l'outil sans historique, inventent tout avec lui
    (`WAMA_LLM.md` §2026-10-05). Un client qui fournit des `tool_steps` n'obtient rien de plus
    qu'en écrivant ce texte lui-même : ce sont des messages `user`/`assistant` ordinaires.

    Une réponse passée SANS outil qui porte la mention de lien retiré est une fabrication que
    le contrôle de sortie a déjà signalée : elle est remplacée par une note, pour ne plus servir
    de modèle (« ID 649 » du 05/10 = « 648 » du 27/09 + 1).
    """
    turns = [turn for turn in (history or [])
             if isinstance(turn, dict)
             and turn.get('role') in ('user', 'assistant')
             and isinstance(turn.get('content'), str)][-limit:]
    clean = []
    for turn in turns:
        content = turn['content']
        if turn['role'] == 'assistant':
            steps = [s for s in (turn.get('tool_steps') or [])
                     if isinstance(s, dict) and isinstance(s.get('tool'), str)
                     and s['tool'] not in _LOOKUPS]
            for step in steps:
                call = {'tool': step['tool'], 'args': step.get('args') or {}}
                clean.append({'role': 'assistant',
                              'content': json.dumps(call, ensure_ascii=False, default=str)})
                clean.append(_tool_result_message(step['tool'], step.get('result'),
                                                  limit=_HISTORY_RESULT_CHARS))
            if len(content) > _HISTORY_REPORT_CHARS:
                job = next(((s.get('args') or {}).get('job_id') for s in steps
                            if s['tool'] == 'dev_job_status' and s.get('automatic')), None)
                if job:
                    from wama.common.services.dev_tools import cut_with_notice
                    content = cut_with_notice(content, _HISTORY_REPORT_CHARS, job)
            if not steps and _UNSOURCED_MARK in content:
                content = _HISTORY_INVENTED_PLACEHOLDER
            if not content.strip():
                # Un tour resté VIDE (avant le contrôle du 2026-10-10) : resservi tel quel, il
                # laissait croire au modèle que la demande précédente attendait encore sa réponse.
                content = _HISTORY_EMPTY_PLACEHOLDER
        clean.append({'role': turn['role'], 'content': content})
    return clean


#: Ce que l'utilisateur DIT quand il dépose des fichiers sans rien écrire — le moteur l'outille
#: (`tool_api.inspect_user_file` : « ASK the user, offering the returned targets »).
DEPOSIT_QUESTION = 'Que puis-je en faire ?'


def message_with_deposits(text: str, paths) -> str:
    """Le message d'un tour qui DÉPOSE des fichiers dans l'espace de l'utilisateur — UNE graphie
    pour toute surface (2026-10-18 : écrite par la passerelle depuis le 21/08, le glisser-déposer
    du chat web la reprend). L'en-tête nomme chaque fichier par son `path` (la clé que les outils
    consomment) ; sans texte, l'utilisateur demande ce qu'il peut en faire, et l'assistant
    inspecte puis propose : fichier de travail ou de référence d'une app, lot, RAG…"""
    paths = [p for p in (paths or []) if p]
    text = (text or '').strip()
    if not paths:
        return text
    header = f"{_DEPOSIT_HEADER}{', '.join(f'`{p}`' for p in paths)}]"
    return f"{header}\n{text or DEPOSIT_QUESTION}"


#: L'en-tête de `message_with_deposits` — écrit et lu ICI seulement.
_DEPOSIT_HEADER = '[Fichiers déposés dans mon espace WAMA : '


def split_deposits(message: str) -> tuple:
    """`(en-tête, texte)` d'un message écrit par `message_with_deposits` — `('', message)` sans
    dépôt. Ce que l'utilisateur a TAPÉ est le texte : c'est lui qui porte une commande
    (`assistant_commands`), l'en-tête suit le tour qu'elle amorce."""
    message = message or ''
    if message.startswith(_DEPOSIT_HEADER) and '\n' in message:
        header, _, text = message.partition('\n')
        return header, text
    return '', message


def typed_message(message: str) -> tuple:
    """`(texte, chemins joints)` d'un message tel que l'utilisateur l'avait composé — la lecture inverse
    de `message_with_deposits` : la question par défaut d'un dépôt sans texte n'a pas été tapée."""
    from wama.common.services.assistant_commands import as_typed
    header, text = split_deposits(message)
    text = as_typed(text)
    if not header:
        return text, []
    return ('' if text == DEPOSIT_QUESTION else text), re.findall(r'`([^`]+)`', header)


#: Joint au tour quand un tour précédent de la même discussion court encore (`other_turns`).
_EARLIER_TURN_NOTE = (
    "[WAMA] Un tour précédent de cette discussion court encore — sa réponse s'écrira dans ce fil à "
    "sa fin, sans que l'utilisateur ait à la redemander :\n{turns}\n"
    "Ne relance pas la même demande. Dis à l'utilisateur où en est ce tour, en une phrase, puis "
    "réponds à son nouveau message.")


def _other_waves(claim: str = '') -> str:
    """L'état des vagues de sous-agents que d'AUTRES tours de cette discussion tiennent en ce
    moment, '' s'il n'y en a pas. `claim` : la phrase du tour qui PREND alors la vague, dans le même
    geste (`conversation_store.claim_wave`) — lue puis marquée à part, deux tours arrivés ensemble
    partaient tous les deux."""
    from wama.common.services import conversation_store
    waves = (conversation_store.claim_wave(claim) if claim else
             [mark for mark in conversation_store.other_turns() if mark.get('wave')])
    return ' ; '.join(conversation_store.describe_running(mark) for mark in waves)


def _marked_running(turn):
    """Décorateur du tour commun : la discussion dit qu'il COURT, quelle que soit la surface
    (`conversation_store.turn_running`). Posée ici et non par une surface (relecture à neuf du
    2026-12-25 : seules les deux vues du web la posaient — sur Discord et par l'API quand le fil est
    tenu côté serveur, un second message relançait le même concile à côté du premier, et rien ne
    disait ce que le tour faisait ; le MCP n'ouvre pas de tour, il appelle des outils). Jamais une
    raison d'échouer : sans marque (cache en panne, appel sans compte), le tour répond, et le
    journal le DIT — sans elle, ni « un tour court », ni le refus d'une seconde vague."""
    import contextlib
    import functools

    @functools.wraps(turn)
    def wrapped(user, message, **kwargs):
        from wama.common.services import conversation_store
        with contextlib.ExitStack() as stack:
            try:
                stack.enter_context(conversation_store.turn_running(
                    user, kwargs.get('thread_key') or '', message, kwargs.get('surface') or 'web',
                    place=kwargs.get('place') or ''))
            except Exception:
                logger.warning("[ai_chat] tour non marqué « en cours »", exc_info=True)
            return turn(user, message, **kwargs)
    return wrapped


#: Ce que lit l'utilisateur sur un canal, quand la discussion porte des données sensibles.
PROTECTED_ELSEWHERE = ("🔒 Cette discussion est protégée dans WAMA : elle ne se poursuit pas ailleurs. Reprenez-la dans "
                       "WAMA, ou ouvrez-en une nouvelle ici.")


@_marked_running
@one_session_per_turn
@said_on_a_surface
def conversation_turn(user, message: str, *, surface: str = 'web', thread_key: str = '',
                         provider: str = None, model: str = None,
                         domain: str = None, on_event=None, page: str = None,
                         approval: str = None, place: str = '', shared: bool = False) -> dict:
    """
    UN tour, avec historique PERSISTÉ côté serveur — la voie normale pour une surface.

    Enveloppe `run_assistant_turn` : résout le fil `(user, surface, thread_key)`, fournit
    son historique au moteur, puis enregistre l'échange. Le moteur, lui, reste SANS ÉTAT —
    c'est ce qui permet de le tester sans base de données et de laisser intacts les clients
    qui gèrent leur propre trace (`run_assistant_turn(history=…)`).

    ⚠ BEST-EFFORT SUR LE STOCKAGE, JAMAIS SUR LA RÉPONSE : si le store est indisponible, on
    répond quand même, sans historique. Un assistant muet parce que sa trace est cassée
    serait un défaut bien pire que la perte de la trace.

    `page` : l'adresse de la page où se trouve l'utilisateur, quand la surface en a une (le chat
    web) — le tour s'en sert pour préciser, jamais pour restreindre (`_page_line`).

    `approval` : le jeton du groupe d'actions dont l'utilisateur a cliqué un BOUTON (chantier 2,
    `pending_actions`) — un « oui » tapé n'en porte pas.

    `place` : OÙ le tour est dit, quand ce n'est pas la surface seule (un canal : `discord:<id du
    salon>`, `conversation_store.place_of`) — le fil (`thread_key`) peut être né ailleurs et repris
    par son numéro (`ROADMAP §19.5` marche 2). `shared` : ce lieu est lu par d'autres (un salon) —
    son fil ne se liste ni ne se reprend ailleurs, et les gestes des discussions y sont refusés.

    Rend le dict du moteur, augmenté de `conversation_id` et, quand des actions attendent l'accord
    de l'utilisateur, d'`approval` (`{token, actions}`, ce que la surface montre).
    """
    from wama.accounts.permissions import accessible
    from wama.common.services import conversation_store, pending_actions

    # L'assistant est un outil de la politique d'accès (2026-10-13) : ce tour est le point
    # commun à TOUTES ses surfaces (web, voix, Discord, API), c'est donc ici qu'il se garde —
    # le middleware ne voit que les routes web.
    if not accessible(user, 'app', 'assistant'):
        return {'error': "L'assistant n'est pas ouvert à votre compte."}

    # Les COMMANDES (`/concile`, `/effort`… — `assistant_commands`, 2026-11-06) : après la garde,
    # AVANT le fil — une commande qui répond seule n'ouvre ni n'écrit de fil (`/oublier` sur un
    # fil vide n'a rien à effacer). Un tour amorcé continue ci-dessous, ses dépôts compris.
    from wama.common.services.assistant_commands import run_command
    header, typed = split_deposits(message)
    # L'ACCORD sur les actions GARDÉES au tour précédent (chantier 2) : ce message les prend, quoi
    # qu'il dise — une commande comme une autre demande les annule. Le clic d'un bouton PÉRIMÉ (une
    # vieille demande, un autre onglet) n'exécute rien et n'annule rien.
    # L'accord suit le FIL, d'un lieu à l'autre (marche 2) : rangé à l'identité du fil désigné.
    thread = pending_actions.thread_of(*conversation_store.identity(user, surface, thread_key))
    if approval and (pending_actions.waiting(user, thread) or {}).get('token') != approval:
        return {'success': True, 'tool_steps': [], 'response': pending_actions.stale_button(approval)}
    asked = pending_actions.take(user, thread)
    late = None if asked else pending_actions.expired(user, thread)
    turn = pending_actions.begin(user, thread)
    command = run_command(user, typed, surface=surface, thread_key=thread_key, shared=shared)
    delegate = None
    if command is not None and 'turn' in command:
        started_by = command['turn']
        message = f"{header}\n{started_by['message']}" if header else started_by['message']
        domain = started_by.get('domain') or domain
        delegate = started_by.get('delegate')
    elif command is not None:
        reply = {k: v for k, v in command.items() if k != 'reply'}
        said = [command['reply'], pending_actions.cancelled_note(asked) if asked else '']
        return {'success': True, 'response': '\n\n'.join(filter(None, said)), **reply}

    fil = None
    historique = []
    try:
        fil = conversation_store.thread(user, surface=surface, thread_key=thread_key, shared=shared)
        fil.titre_auto(typed)       # dès la question : une discussion quittée avant la réponse se retrouve
        historique = conversation_store.history(fil)
        # Le fil SE SOUVIENT d'un domaine de DÉVELOPPEMENT chargé (bridage, 22/09) : la surface
        # n'a rien à redire, et le tour suivant reste au niveau dev. Les autres domaines ne
        # collent pas — leur contexte (RAG) se paie à chaque tour, le modèle le recharge s'il
        # en a besoin.
        if domain is None:
            # Un PROGRAMME externe colle de même (2026-12-25) : la demande suivante s'ouvre avec son
            # SOCLE — sans lui, elle recevait un plan écrit et aucune action.
            from wama.common.utils.assistant_skills import program_competences, resolve_domain
            remembered = conversation_store.last_loaded_domain(fil)
            loaded = resolve_domain(remembered) if remembered else None
            if loaded is not None and loaded.development:
                domain = remembered
            elif loaded is not None and loaded.program:
                domain = program_competences(loaded.program)[0].key
    except Exception:
        logger.exception("[ai_chat] store de conversation indisponible — tour sans historique")

    # Une discussion PROTÉGÉE borne le tour (`services/protection_context`) ; des données sensibles ne se
    # disent pas hors de WAMA : sur un canal, la discussion se poursuit dans la page. Verrouillée, elle reste
    # où elle est née ; ouverte dans la page, elle n'en sort pas vers un canal.
    if fil is not None and (held := note(fil)) and surface_hosting(surface) and (
            held == SENSITIVE or not surface_hosting(fil.surface)):
        return {'success': True, 'tool_steps': [], 'response': PROTECTED_ELSEWHERE}

    # MESURE ET ANNONCE DE L'ATTENTE (2026-10-04, idée de Fabien : un décompte tiré du temps
    # moyen par modèle, par l'ETA commune). Le moteur dit quel modèle il a retenu ; on
    # annonce alors l'attente apprise, et l'on mesure celle de CE tour pour l'apprendre.
    # ⚠ Sans écouteur, rien n'est branché : brancher un écouteur demanderait le flux au
    # modèle pour une surface qui ne l'affiche pas.
    import time

    from django.utils import timezone
    started = time.monotonic()
    started_at = timezone.now()       # les fins de tâche ARRIVÉES pendant ce tour (fin de fonction)
    watch = {'model_key': '', 'first_text': None}
    listener = on_event
    if on_event is not None:
        # La page qui rouvre la discussion pendant ce tour remontre ce qu'il a déjà écrit.
        on_event = conversation_store.keep_shown(on_event)

        def listener(event):
            kind = event.get('type')
            if kind == 'model':
                # Événement INTERNE : la surface reçoit l'attente, pas la clé.
                watch['model_key'] = event.get('model_key') or ''
                wait = expected_wait(watch['model_key']) if watch['first_text'] is None else 0
                if wait:
                    on_event({'type': 'eta', 'seconds': round(wait, 1)})
                return
            if kind == 'delta' and watch['first_text'] is None:
                watch['first_text'] = time.monotonic() - started
            on_event(event)

    # La réponse à une demande d'accord, lue AVANT le modèle, qui ne peut ni approuver ni deviner.
    # « Oui » exécute les actions montrées, PUIS le modèle continue avec leurs résultats (2026-12-03 :
    # le tour s'arrêtait à « Fait : install_library({…}) », d'une installation seulement lancée, et
    # l'utilisateur devait relancer l'assistant à chaque étape). Un fichier joint n'est pas un « oui ».
    said = (pending_actions.decision(typed) if (asked or late) and command is None and not header
            else None)
    granted, opening, prefix = [], [], ''
    if asked and said == 'yes':
        # Là où l'on parle, comme les outils du tour : une action accordée agit au même lieu.
        with conversation_store.speaking(surface, thread_key, shared):
            granted = pending_actions.run_group(user, asked)
        started = time.monotonic()      # l'attente apprise est celle du MODÈLE, pas des actions
        opening = [{'role': 'user', 'content': pending_actions.GRANTED_PROMPT}]
        prefix = pending_actions.report(granted)
    elif asked:
        prefix = pending_actions.cancelled_note(asked)
        opening = [{'role': 'user', 'content': pending_actions.CANCELLED_PROMPT.format(
            actions='\n'.join(f"- {a['summary']}" for a in asked['actions']))}]
    elif late and said:
        prefix = pending_actions.late_note(late)
    if prefix and on_event is not None:
        for step in granted:
            on_event({'type': 'step', 'step': step})
        on_event({'type': 'delta', 'text': f'{prefix}\n\n'})

    # Un AUTRE tour court encore dans cette discussion (un message envoyé pendant sa réponse : le
    # serveur le finit, `WAMA_LLM` — règle de la voix) : ce tour-ci le SAIT, au lieu de relancer la
    # même demande à côté (2026-12-25, discussion n° 52 : neuf conciles lancés, plusieurs à la fois).
    # Seulement un tour qui FAIT quelque chose (un outil, un concile : il l'a dit, `doing`). Un tour
    # qui ne faisait qu'écrire sa réponse a été REPRIS par ce message (`WAMA_LLM`, règle de la voix :
    # une interruption, une question retapée) — en parler à chaque reprise serait du bruit.
    earlier = [mark for mark in conversation_store.other_turns() if mark.get('doing')]
    if earlier:
        opening = [*opening, {'role': 'user', 'content': _EARLIER_TURN_NOTE.format(turns='\n'.join(
            f"- « {str(mark.get('message') or '')[:300]} » — {conversation_store.describe_running(mark)}"
            for mark in earlier))}]

    def model_turn():
        if said == 'no' or (late and said):
            return {'success': True, 'response': '', 'tool_steps': []}
        # Les SOUS-AGENTS (`WAMA_HARNESS §7.4` étapes 3 et 5) : le réglage de l'utilisateur, « auto »
        # suivant son curseur (`delegation_wanted`) — non proposés, l'outil `delegate` n'est pas
        # annoncé. Un `/concile` les ouvre pour CE message, quel que soit le réglage.
        try:
            return run_assistant_turn(
                user, message, provider=provider, model=model, history=historique, domain=domain,
                surface=surface, on_event=listener, page=page, prior_steps=granted, opening=opening,
                can_delegate=delegate or delegation_wanted(assistant_settings(user)))
        except Exception as exc:
            if not prefix:
                raise
            # Des actions viennent d'être exécutées ou annulées : le fil le garde, même si le tour
            # s'effondre ensuite.
            logger.exception("[ai_chat] tour interrompu après la réponse à une demande d'accord")
            return {'error': f"Le tour s'est interrompu : {exc}"}

    with pending_actions.in_turn(turn), conversation_store.speaking(surface, thread_key, shared):
        resultat = model_turn()
    if 'error' in resultat:
        pending_actions.drop_draft(user, turn)
        if granted:
            # Les actions accordées ONT eu lieu : le modèle en panne n'efface pas leur compte rendu.
            resultat.update(success=True, tool_steps=resultat.get('tool_steps') or granted,
                            response=f"⚠ {resultat.pop('error')}")
        elif prefix:
            resultat['error'] = f"{resultat['error']}\n\n{prefix}"
    armed = None if 'error' in resultat else pending_actions.arm(user, thread, turn)
    if 'error' not in resultat:
        # Seule WAMA dit ce qui attend un accord ou ce qui a été fait avec lui : un tel avis écrit par
        # le modèle est une copie du fil.
        own = pending_actions.without_notices(resultat.get('response'))
        if not own and resultat.get('response') and not (prefix or armed):
            own = pending_actions.NOTHING_BEHIND
        resultat['response'] = '\n\n'.join(filter(None, (
            prefix, own, pending_actions.notice(armed) if armed else '')))
    if shown := pending_actions.public(armed):
        resultat['approval'] = shown
    if delegate and 'error' not in resultat and not any(
            step.get('tool') == DELEGATE_TOOL for step in resultat.get('tool_steps') or ()):
        # Le DIRE plutôt que de laisser croire à un concile : l'abonnement n'y passe pas
        # (`run_assistant_turn`, sa boucle ignore les bornes d'un sous-agent), et un modèle peut
        # répondre seul malgré la demande.
        resultat['response'] = ((resultat.get('response') or '')
                                + "\n\n_⚠ Le concile ne s'est pas réuni : ce modèle a répondu "
                                  "seul (l'abonnement Claude n'en réunit pas)._")

    total = time.monotonic() - started
    if 'error' not in resultat:
        # Sans fragment (abonnement) le premier texte EST la fin du tour.
        first_text = watch['first_text'] if watch['first_text'] is not None else total
        resultat['timing'] = {'first_text': round(first_text, 2), 'total': round(total, 2)}
        if on_event is not None:
            _learn_wait(watch['model_key'], first_text, user)

    if fil is not None:
        try:
            if bearers():
                # Ce que le tour a lu de protégé, la discussion le porte désormais — écrit AVANT l'échange.
                from wama.common.models import LineageLink
                from wama.common.services.protection import tie
                tie(fil, LineageLink.RELATION_READ, user, gesture='protection.assistant')
            if 'error' in resultat:
                # Un tour en ÉCHEC entre aussi au fil (2026-10-12, fil Discord #43) : sans lui, la
                # question disparaissait avec les outils déjà joués, et le tour suivant répondait
                # comme si rien n'avait été tenté. L'erreur tient lieu de réponse — c'est ce que
                # l'utilisateur a lu.
                conversation_store.record_exchange(
                    fil, message, {**resultat, 'response': f"⚠ {resultat['error']}"},
                    place=place or surface)
            else:
                conversation_store.record_exchange(fil, message, resultat, place=place or surface)
            resultat['conversation_id'] = fil.pk
        except Exception:
            logger.exception("[ai_chat] échange non enregistré (fil %s)", fil.pk)

    # Une tâche lancée par ce tour a pu FINIR avant lui (2026-10-18, flou d'image en 5 s) : la
    # relève de la surface est alors passée quand le tour n'était pas encore au fil, et ne la
    # reverra plus. Le tour enregistré, la surface la raconte (`job_follow_ups.notices_of_turn`).
    if fil is not None and resultat.get('tool_steps'):
        try:
            from wama.common.services.job_follow_ups import notices_of_turn
            notices = notices_of_turn(user, resultat['tool_steps'], started_at)
            if notices:
                resultat['job_notices'] = notices
        except Exception:
            logger.exception("[ai_chat] fins de tâche du tour non relevées (fil %s)", fil.pk)

    return resultat


def _sub_agent_dev_tools(user) -> list:
    """Les outils de la surface de développement qu'un tour BORNÉ (un sous-agent, un concile) peut
    recevoir : ceux que la surface dit ouverts aux sous-agents — ses LECTURES, d'après la marque
    `tool_effect` de chaque fonction (`mcp_client.dev_tools_for`, clé `sub_agent`). Décision de
    Fabien du 2026-12-01 (`WAMA_HARNESS §9` T3). Vide pour un compte qui n'est pas développeur
    (aucune connexion ouverte) et sans surface ; les droits sont revérifiés par la surface à
    chaque appel (un développeur qui n'est pas administrateur n'y voit pas les outils
    d'inspection)."""
    if user is None:
        return []
    from wama.common.services import mcp_client
    return [t for t in mcp_client.dev_tools_for(user) if t.get('sub_agent')]


@one_session_per_turn
@keeps_reader
def run_assistant_turn(user, message: str, provider: str = None,
                       model: str = None, history: list = None,
                       domain: str = None, surface: str = 'web', on_event=None,
                       escalated_from: str = None, *, allowed_tools=None,
                       max_iterations: int = MAX_TOOL_ITERATIONS, deadline: float = None,
                       depth: int = 0, can_delegate: bool = False, page: str = None,
                       prior_steps: list = None, opening: list = None,
                       reply_tokens: int = REPLY_TOKENS, cut_continuations: int = 1) -> dict:
    """
    UN tour de conversation avec l'assistant WAMA — cœur SANS ÉTAT, commun à toutes les
    surfaces (vue web `ai_chat`, API v1 `assistant/chat/`, adaptateurs de canaux).

    Pour un historique persisté côté serveur, préférer `conversation_turn()` ci-dessus ;
    cette fonction-ci reste le point d'entrée quand l'appelant apporte son propre `history`
    (harnais de test, client qui gère sa propre trace).

    Boucle agentique : si la réponse du LLM contient un appel d'outil JSON, l'outil est
    exécuté (porte unique `execute_tool`, gating F7 compris) et le résultat réinjecté dans
    la conversation, jusqu'à MAX_TOOL_ITERATIONS fois. Vaut pour le chemin local (Ollama)
    COMME pour les fournisseurs cloud (LiteLLM) — l'ancien chemin Claude sans outils est
    remplacé.

    Args:
        user:     Django User (requis pour l'exécution d'outils ; None = chat sans outils)
        message:  Message utilisateur
        provider: imposé par la surface ('albert', 'claude', 'claude-abo'…) ou None — dans ce cas
                  il se DÉRIVE du modèle choisi (réglage de l'utilisateur, sinon tirage « auto »).
        model:    modèle du fournisseur, ou None. Un ancien rôle de chat ('fast', 'dev'…) vaut
                  « auto » (`_LEGACY_ROLES`).
        history:  Tours précédents [{role, content}] — fournis par le client ; assainis ici.
        domain:   Domaine d'intervention (`assistant_skills.DOMAINES` : 'general', 'science',
                  'design', 'dev'). Détermine le skill de RÔLE injecté au prompt système et,
                  pour les domaines qui le déclarent, le rappel du contexte de laboratoire.
        surface:  D'où vient le tour ('web', 'api', 'discord'…). Le moteur reste le même ;
                  seule change la consigne sur CE QUE LA SURFACE SAIT FAIRE de la réponse —
                  un canal joint les fichiers produits, un client web suit des liens.
        escalated_from: INTERNE — étiquette du tour inventé que celui-ci reprend
                  (`_invented_turn`) ; interdit une seconde reprise.
        page:     L'adresse de la page où se trouve l'utilisateur, postée par la surface qui en
                  a une (le chat web). Elle PRÉCISE le tour (`_page_line`), ne restreint rien ;
                  un sous-agent ne la reçoit pas — sa tâche lui est écrite par son parent.
        prior_steps: Étapes d'outil DÉJÀ jouées à l'ouverture du tour (`tool_trace.step`) : les
                  actions que l'utilisateur vient d'accorder (`pending_actions`). Elles entrent à
                  la trace et leurs résultats au modèle, comme celles de la boucle.
        opening:  Messages ajoutés après celui de l'utilisateur (ce que WAMA dit au modèle de ces
                  actions, ou de leur annulation).

    BORNES D'UN TOUR — le socle des sous-agents (`WAMA_HARNESS §7.4` étape 1, 2026-10-29). Leurs
    défauts laissent le tour de l'utilisateur tel qu'il était ; un sous-agent est un tour de
    CETTE boucle, synchrone, dont l'appelant attend la réponse.
        allowed_tools:  les seuls outils annoncés (liste du prompt et déclaration native) et
                  exécutés — un autre est refusé sans passer la porte. None = tous, outils de
                  développement relayés compris ; borné, les seules LECTURES `dev_*` qu'il
                  nomme (`_sub_agent_dev_tools`, T3 — 2026-12-01).
        max_iterations: appels d'outils avant le dernier appel sans outil.
        deadline: échéance en `time.monotonic()` ; passée, plus d'outil, le tour répond. Elle
                  borne la boucle, pas l'appel au modèle en cours (qui a son propre délai).
        depth:    0 pour le tour de l'utilisateur. Au-delà, un SOUS-AGENT : ses outils sont
                  ramenés à `sub_agent_tools()` et, pour un développeur, aux lectures de la
                  surface de développement (lecture seule, quels que soient ceux demandés),
                  et `MAX_AGENT_DEPTH` le borne. Un tour borné ne passe pas par l'abonnement.
        can_delegate: annonce et accepte `delegate` (étape 2) — hors abonnement, et, pour un tour
                  borné, si `allowed_tools` le nomme (jamais à un sous-agent : ses outils sont des
                  lectures du registre). `conversation_turn` le tire du réglage `sub_agents`.
        reply_tokens: le plafond d'une réponse du modèle (`REPLY_TOKENS`), 0 = sans plafond — le
                  concile lit le sien à la page des limites (2026-12-14).
        cut_continuations: combien de SUITES une réponse coupée à ce plafond peut demander (une
                  pour un tour ordinaire, davantage pour le concile).

    Returns:
        dict succès : {success, response, model, usage, tool_steps}
        dict erreur : {error, status}
    """
    from wama.tool_api import (DESCRIBE_TOOL, TOOLS_INDEX_RULE, build_tools_index, build_tools_list,
                               execute_tool, tool_instructions)

    # Un sous-agent est en LECTURE SEULE par construction (décision de Fabien du 28/10) : ses
    # outils sont ceux que les marques lui ouvrent, jamais plus, quoi que l'appelant demande.
    if depth > MAX_AGENT_DEPTH:
        raise ValueError(f"profondeur d'agent {depth} au-delà de {MAX_AGENT_DEPTH}")
    if depth:
        from wama.tool_api import sub_agent_tools
        # Les LECTURES de développement d'un développeur en font partie (décision de Fabien du
        # 2026-12-01, `WAMA_HARNESS §9` T3 : un concile sur un rapport de `wama-dev-ai/outputs/`
        # ne pouvait pas le lire) — celles que la surface dit ouvertes aux sous-agents
        # (`_sub_agent_dev_tools`), vides pour tout autre compte ; la surface revérifie les droits.
        readable = sub_agent_tools() | {t['name'] for t in _sub_agent_dev_tools(user)}
        allowed_tools = readable if allowed_tools is None else readable & frozenset(allowed_tools)
    elif allowed_tools is not None:
        allowed_tools = frozenset(allowed_tools)
    # (`page` y voyage aussi : la reprise d'un tour inventé est le MÊME tour, sur la même page.)
    bounds = {'allowed_tools': allowed_tools, 'max_iterations': max_iterations,
              'deadline': deadline, 'depth': depth, 'can_delegate': can_delegate, 'page': page,
              'prior_steps': prior_steps, 'opening': opening}
    # L'ACCORD de l'utilisateur (chantier 2) : UNE porte pour tout outil demandé par le modèle. Sans
    # tour ouvert (API sans fil, sous-agent), personne ne peut répondre : elle refuse.
    from wama.common.services.pending_actions import current_turn, gate as approval_gate

    # Le fournisseur se DÉRIVE du modèle (réglage durable de l'utilisateur, sinon tirage « auto »)
    # quand la surface n'impose rien : c'est ce qui donne le MÊME choix au web, à l'API et aux
    # canaux, sans qu'aucune surface ne porte de réglage propre.
    # Un modèle TIRÉ peut basculer sur panne ; un modèle CHOISI, seulement vers lui-même servi
    # ailleurs (`_twin_target`, 2026-12-23) — un autre modèle lui est proposé (`_failover_target`).
    drawn = _turn_is_drawn(user, provider, model)
    provider, llm_model = resolve_turn_model(user, provider, model, domain=domain)
    # Qui lit ce tour : son modèle, et l'endroit où il est dit — ce qu'ils ne peuvent pas lire ne leur est pas
    # montré (`services/protected_reading`).
    said_to = reader()
    read_by(said_to, hosting_of(_provider_source(provider)))

    # ⚠ GARDE DE L'ABONNEMENT — posée ICI, et pas dans la vue de chat. `run_assistant_turn`
    # est le passage OBLIGÉ des TROIS surfaces (web `views.ai_chat`, `/api/v1/assistant/`,
    # passerelle Discord) : dans une vue, elle aurait laissé les deux autres ouvertes. Et la
    # surface la plus exposée est justement celle qui n'a pas de menu — un client peut poster
    # `provider` librement, l'UI ne garde rien.
    if provider in _SUBSCRIPTION_PROVIDERS:
        from wama.common.services.claude_code import subscription_allowed
        if not subscription_allowed(user):
            return {'error': "Le fournisseur « abonnement » est réservé aux administrateurs "
                             "et développeurs.", 'status': 403}
        # Un tour BORNÉ n'y passe pas : Claude Code tourne SA boucle, avec tous les outils du compte
        # par MCP (`_claude_code_call`) — les bornes de cette boucle-ci n'y tiendraient pas, et un
        # sous-agent y écrirait (relevé le 2026-10-29, en écrivant la délégation). Un tour SANS
        # AUCUN outil — l'arbitre d'un council — n'a rien à borner : le CLI est alors appelé sans
        # la surface MCP de WAMA (`wama_tools=False`, décision de Fabien du 29/10).
        if allowed_tools:
            return {'error': "Un tour borné (sous-agent) ne passe pas par l'abonnement Claude Code : "
                             "sa boucle reçoit tous les outils du compte, sans les bornes.",
                    'status': 400}

    local = provider in _LOCAL_PROVIDERS

    # Inject current WAMA queue state into system prompt (when user is known)
    wama_context = _build_wama_context(user) if user else ""
    # Liste des outils GÉNÉRÉE depuis le registre tool_api (source unique → exhaustive,
    # avatarizer/composer/converter inclus). Le préambule + règles restent rédigés à la main.
    # Outils de DÉVELOPPEMENT (2026-09-22) : annoncés en plus à un développeur, RELAYÉS à la
    # surface MCP « wama-dev » (process séparé, §16) par `mcp_client` — vide pour tout autre
    # compte ou sans serveur dev. Le nom est le seul lien : `dev_*` part au relais, le reste à
    # la porte `execute_tool`. Un nom `dev_*` que personne n'a annoncé arrive à la porte, qui le
    # refuse comme inconnu : un non-développeur ne peut pas y appeler quoi que ce soit.
    # Un tour BORNÉ (`allowed_tools`) ne reçoit que les LECTURES qu'on lui a nommées — celles que
    # la surface dit ouvertes aux sous-agents (T3, 2026-12-01) ; jusque-là aucune : « le relais
    # dev n'est pas une lecture », alors que la moitié de ses outils en sont.
    # Une surface qui ne répond pas à un développeur se DIT (2026-11-07, `mcp_client._unreachable`).
    dev_tools, dev_down = [], False
    # Les programmes EXTERNES pilotés par MCP (Blender…, 2026-12-24) : aux seuls administrateurs, et
    # jamais dans un tour borné — un sous-agent ne fait que LIRE WAMA.
    external_tools, external_down = [], []
    if user and allowed_tools is None:
        from wama.common.services import mcp_external
        external_tools, external_down = mcp_external.tools_for(user)
    external_names = {t['name'] for t in external_tools}
    if user:
        from wama.common.services import mcp_client
        if allowed_tools is None:
            dev_tools = mcp_client.dev_tools_for(user)
            dev_down = mcp_client.dev_surface_unreachable(user)
        else:
            dev_tools = [t for t in _sub_agent_dev_tools(user) if t['name'] in allowed_tools]
    dev_names = {t['name'] for t in dev_tools}
    # La DÉLÉGATION (étape 2) : annoncée seulement là où elle peut s'exécuter. Un sous-agent ne
    # délègue pas, par construction : ses outils sont des LECTURES du registre, où `delegate`
    # n'est pas — aucune condition de profondeur à écrire ici.
    delegation = (can_delegate and user is not None
                  and provider not in _SUBSCRIPTION_PROVIDERS
                  and (allowed_tools is None or DELEGATE_TOOL in allowed_tools))
    delegate_line, delegate_spec = _delegate_tool() if delegation else ('', None)
    # Ce qui est ANNONCÉ : les outils que le compte peut exécuter (`accessible_tools`, la décision
    # de la porte — 2026-11-18, `WAMA_HARNESS §9`, B0), la même lecture que la déclaration native
    # (`mcp_server.tools_for`, filtrée par `names` pour un tour borné : l'intersection). Un
    # administrateur a tout ; un compte, ses apps. `allowed_tools` reste la borne d'EXÉCUTION.
    announced = None
    if user is not None:
        from wama.accounts.permissions import accessible_tools
        from wama.tool_api import TOOL_REGISTRY
        announced = frozenset(accessible_tools(
            user, TOOL_REGISTRY if allowed_tools is None else sorted(allowed_tools)))
    # Le mode d'emploi du concile se consulte comme les autres (`describe_tools`).
    delegate_sheet = [{'name': DELEGATE_TOOL, 'details': delegate_spec['function']['description'],
                       'schema': delegate_spec['function']['parameters']}] if delegate_spec else []
    # L'INDEX, et le mode d'emploi à la demande (`describe_tools`, 2026-12-25) ; la liste entière reste
    # à un tour borné à quelques outils qui n'a pas celui-là.
    indexed = allowed_tools is None or DESCRIBE_TOOL in allowed_tools
    tools_prompt = (WAMA_TOOLS_PROMPT.replace('{TOOLS}', (TOOLS_INDEX_RULE + build_tools_index(announced)
                                                          if indexed else build_tools_list(announced))
                                              + delegate_line
                                              + mcp_client.tools_block(dev_tools, dev_down)
                                              + (mcp_external.tools_block(external_tools, external_down)
                                                 if external_tools or external_down else ''))
                    + (_DELEGATION_RULE if delegation else '')
                    if user else "")

    def _native_tools(model):
        # Déclaration NATIVE en plus, pour les seuls modèles mesurés qui l'acceptent
        # (`native_tools`) — la délégation comprise, quand le tour l'annonce.
        specs = _native_tool_specs(user, provider, dev_tools + external_tools, model,
                                   names=allowed_tools)
        return specs + [delegate_spec] if specs is not None and delegate_spec else specs

    native_tools = _native_tools(llm_model)
    native_kwargs = {'tools': native_tools} if native_tools else {}
    # Langue de réponse = profil utilisateur (plus de « in French » en dur).
    # ⚠ La consigne est posée sur les DEUX prompts : ils sont concaténés, et le prompt d'outils
    # portait lui aussi un « Respond in French » en dur — un profil `en` recevait donc deux
    # consignes CONTRADICTOIRES (corrigé 2026-08-21). Toujours `.replace`, jamais `.format` :
    # le prompt d'outils contient des accolades littérales (`{"tool": …}`) que `format` casserait.
    langue = _language_instruction(user)

    # Skill de RÔLE + contexte du laboratoire (`ROADMAP.md` §19.7). Le prompt système était
    # jusqu'ici générique en trois lignes : l'assistant ne savait ni dans quel domaine il
    # intervenait, ni ce que fait ce laboratoire. Le rôle est DÉCLARÉ par domaine, et le
    # contexte n'est cherché que pour les domaines qui le déclarent — pas de recherche
    # vectorielle pour « où en est ma transcription ? ».
    # ⚠ Ce n'est PAS l'enrichissement de prompt : celui-là est fait dans l'app au lancement
    # de la tâche (`process_prompt_for`). Deux natures distinctes, cf. `assistant_skills`.
    role, contexte_labo, annonce = '', '', ''
    try:
        from wama.common.utils.assistant_skills import (
            competences_announcement, role_instructions, laboratory_context,
        )
        role = role_instructions(domain)
        contexte_labo = laboratory_context(user, message, domain)
        # ⚠ On ANNONCE les autres compétences au lieu de toutes les charger : quatre skills
        # concaténés à chaque tour coûteraient des milliers de jetons sur un modèle local à
        # fenêtre étroite, et noieraient la question. L'assistant charge celle dont il a
        # besoin via l'outil `charger_competence` — c'est LUI qui décide, pas la surface qui
        # l'appelle (un adaptateur de canal ne connaît que son protocole).
        # (Pas d'annonce à un tour qui n'a pas l'outil qui charge.)
        annonce = (competences_announcement(sauf=domain)
                   if user and (allowed_tools is None or 'charger_competence' in allowed_tools)
                   else '')
    except Exception:
        logger.debug("[ai_chat] skill de rôle indisponible", exc_info=True)

    # ORDRE : le FIXE d'abord (base, rôle, annonce, outils — ~12 000 caractères identiques d'un
    # tour à l'autre), le DYNAMIQUE en queue (contexte labo, état des files). Ollama réutilise
    # le cache KV sur le PRÉFIXE commun des jetons : jusqu'au 2026-09-22 l'état des files
    # (56 caractères, changeant) précédait le bloc d'outils, et un seul item en plus dans une
    # file forçait la ré-évaluation de ~3 000 jetons de prompt (mesuré, WAMA_LLM §1bis).
    # La consigne de SURFACE est FIXE pour un fil donné (un canal ne devient pas le web en
    # cours de conversation) : elle se place donc avec le bloc fixe, avant le dynamique.
    surface_prompt = (CHANNEL_FILES_PROMPT.replace('{SURFACE}', surface)
                      if user and surface_attaches_files(surface) else '')
    # Surface VOCALISÉE (web) : l'assistant y a une voix et un avatar, et leur état courant.
    surface_prompt += web_voice_prompt(user, surface)

    system_prompt = (WAMA_SYSTEM_PROMPT.replace('{LANGUE}', langue)
                     + (f"\n\n{role}" if role else '')
                     + annonce + tools_prompt.replace('{LANGUE}', langue)
                     + surface_prompt
                     + contexte_labo + wama_context + _page_line(user, page) + _clock_line())

    # Réflexion du modèle DÉRIVÉE du curseur Rapide ↔ Qualité de l'utilisateur — le même réglage
    # que le tirage automatique lit (`resolve_turn_model`). Le domaine de développement ne l'impose
    # plus (bridage levé le 2026-10-12). Local ET distant depuis le 2026-11-02 (décision de Fabien,
    # « on règle la qualité avec le curseur ») : un distant ne coupe sa réflexion que si sa source
    # déclare l'effort MESURÉ qui la coupe (`lowest_reasoning_effort`) ; sinon rien n'est envoyé.
    think = thinking_wanted(assistant_settings(user).get('quality_intent'))
    # Les réglages de TIRAGE de l'utilisateur (température 2026-10-21, graine et top_p 2026-10-22)
    # — None = ceux du modèle ; ils valent pour le tour entier, relais compris.
    from wama.common.utils.param_schema import sampling_of
    sampling = sampling_of(assistant_settings(user))

    def _label(provider, llm_model, local, served=''):
        # `served` : le modèle que le fournisseur dit avoir RÉELLEMENT employé (abonnement
        # Claude Code : un alias ou « défaut » ne nomme pas la version) — montré à sa suite.
        chosen = llm_model or 'défaut'
        if served and served != chosen:
            chosen = f"{chosen} → {served}"
        return f"wama-dev-ai ({llm_model})" if local else f"{provider} ({chosen})"

    # Build messages: system + prior history (capped) + current user message
    prior = _sanitize_history(history)  # 10 derniers échanges, outils dépliés
    messages = [
        {"role": "system", "content": system_prompt},
        *prior,
        {"role": "user",   "content": message},
    ]
    asked_index = len(messages) - 1
    for step in prior_steps or ():
        _add_tool_exchange(messages, step)
    # Après une action accordée dans un programme externe, le modèle VOIT ce qu'elle a donné
    # (`mcp_external.look_after`, 2026-12-24) : il se trompait de géométrie sans le savoir.
    sees = _takes_pictures(user, provider, llm_model)
    views = (mcp_external.look_after(user, prior_steps, lambda: [] if sees else None)
             if external_names and prior_steps else [])
    for step, pictures in views:
        _add_tool_exchange(messages, step, pictures)
    messages += opening or []

    # La demande de ce tour, dans une langue que SON modèle gère (local ou distant). La fenêtre se
    # juge plus bas, pour tout modèle (`_window_relay`).
    _route_asked_language(turn_model_key(provider, llm_model), messages, user, asked_index, message)

    etiquette = _label(provider, llm_model, local)
    # Le modèle RETENU, dit à qui écoute dès qu'il est connu : c'est ce qui permet d'annoncer
    # une attente (`conversation_turn`) avant que le premier mot n'arrive.
    if on_event is not None:
        on_event({'type': 'model', 'model_key': turn_model_key(provider, llm_model),
                  'label': etiquette})
    tool_steps = list(prior_steps or ()) + [step for step, _ in views]
    if on_event is not None:
        for step, _ in views:
            on_event({'type': 'step', 'step': step})
    # `cost_usd` accumulé aussi : sans lui, l'équivalent-API rendu par le chemin abonnement
    # était calculé puis JETÉ (mesuré le 31/08 en revérification) — la docstring de
    # `_claude_code_call` promettait de le remonter, aucune surface ne pouvait l'afficher.
    # Reste à 0 pour les autres fournisseurs, qui ne rapportent pas de coût.
    total_usage = {'input_tokens': 0, 'output_tokens': 0, 'cost_usd': 0.0}
    empty_retried = False
    # Une réponse COUPÉE à la limite de longueur : sa première part, en attente de sa suite (une
    # seule demandée) ; un appel d'outil mal formé : un seul renvoi demandé.
    cut_text, cuts_left, malformed_retried = '', cut_continuations, False
    # La réponse sans action d'un tour qui pilote un programme, gardée pendant le rappel (un seul).
    idle_answer = None
    # Bascule sur panne : les MODÈLES essayés dans ce tour (2026-12-19 ; les sources jusque-là), et
    # les relais déjà faits (dits). Un modèle TIRÉ n'attend pas une limite de débit — il a un
    # relais ; l'option n'est passée que là, l'appel d'un modèle choisi garde sa forme d'avant —
    # sauf quand il est servi ailleurs aussi (`_twin_target`, 2026-12-23) : son jumeau le relaie.
    tried, relays = {turn_model_key(provider, llm_model)}, []
    relayed = drawn or (bool(llm_model) and _has_twin(user, provider, llm_model))
    no_wait = {'rate_limit_wait': False} if relayed else {}
    # Un tour SANS AUCUN outil (l'arbitre d'un council) le dit au fournisseur : sur l'abonnement, le
    # CLI ne reçoit pas la surface MCP de WAMA. L'appel de tout autre tour garde sa forme.
    tool_free = {'wama_tools': False} if allowed_tools is not None and not allowed_tools else {}
    # La fenêtre de chaque modèle local du tour, lue une fois (bascule réévaluée dans la boucle).
    context_windows = {}

    def _take_relay(relay):
        # Le tour PASSE au relais : mêmes `messages` — prompt système, skill de rôle, contexte du
        # labo, historique, outils déjà joués —, donc le même harnais ; seuls changent le
        # fournisseur et ce qui se règle par modèle (fenêtre, langue, réflexion, outils natifs).
        nonlocal provider, llm_model, local, think, native_tools, native_kwargs, etiquette, sees
        reason, new_provider, new_model = relay
        relays.append(f"{_provider_source(provider)} : {reason}")
        provider, llm_model = new_provider, new_model
        read_by(said_to, hosting_of(_provider_source(provider)))
        local = provider in _LOCAL_PROVIDERS
        sees = _takes_pictures(user, provider, llm_model)
        for sent in messages if not sees else ():
            if sent.pop('images', None):
                sent['content'] += _PICTURE_GONE
        _route_asked_language(turn_model_key(provider, llm_model), messages, user, asked_index,
                              message)
        think = thinking_wanted(assistant_settings(user).get('quality_intent'))
        tried.add(turn_model_key(provider, llm_model))
        native_tools = _native_tools(llm_model)
        native_kwargs = {'tools': native_tools} if native_tools else {}
        etiquette = f"{_label(provider, llm_model, local)} · relais ({', '.join(relays)})"
        logger.warning("[ai_chat] %s — relais : %s", relays[-1], etiquette)
        if on_event is not None:
            on_event({'type': 'delta', 'text': f"\n\n_⟳ {relays[-1]} — relais par "
                                               f"{_label(provider, llm_model, local)}…_\n\n"})
            on_event({'type': 'model', 'model_key': turn_model_key(provider, llm_model),
                      'label': etiquette})

    def _sent_chars():
        # Ce que la fenêtre doit tenir : les messages ET les outils déclarés à côté (2026-12-25, fil 79 :
        # seuls les messages comptaient, et la conversation débordait sans qu'aucun relais ne joue).
        return _context_chars(messages) + len(json.dumps(native_tools or [], ensure_ascii=False, default=str))

    def _window_relay():
        # BASCULE DE FENÊTRE (2026-12-14 pour un distant, `_wider_model`) : un modèle TIRÉ dont la
        # fenêtre connue ne tient plus la conversation passe au relais, en le disant ; un modèle
        # CHOISI reste le même, local ou distant (Fabien, 2026-12-24 : « un modèle choisi
        # manuellement, quel qu'il soit, doit rester le même ; seule la bascule de relais
        # distants/local est permise »). Le local suit la même règle depuis ce jour : il avait sa
        # bascule propre (`_route_model_by_context`, R321), qui changeait aussi un modèle CHOISI,
        # sans le dire, vers « le meilleur » sans regarder sa fenêtre.
        if not drawn or not llm_model:
            return None
        key = turn_model_key(provider, llm_model)
        if key not in context_windows:
            context_windows[key] = _window_chars(key, downloaded=local) or 0
        needed = _sent_chars()
        if not context_windows[key] or needed <= context_windows[key]:
            return None
        wider = _wider_model(user, key, needed, domain)
        return ("conversation trop longue pour sa fenêtre", *wider) if wider else None

    def _refused_too_long(refusal):
        # Le même relais, APRÈS un refus (2026-12-25, fil 79) : la conversation seule tenait dans la
        # fenêtre, pas avec les outils déclarés à côté (283 000 caractères) — le fournisseur refuse
        # chaque tour, le fil gardait son modèle, et rien ne repartait. Un refus qui ne dit pas sa
        # raison ne compte que si la taille réelle dépasse la fenêtre CONNUE.
        if not drawn or not llm_model:
            return None
        key = turn_model_key(provider, llm_model)
        whole = _sent_chars()
        window = context_windows.get(key) or 0
        if not refusal.get('too_long') and not (refusal.get('bad_request') and 0 < window < whole):
            return None
        wider = _wider_model(user, key, whole, domain)
        if wider is None or turn_model_key(*wider) in tried:
            return None
        return ("conversation trop longue pour sa fenêtre", *wider)

    window_relay = _window_relay()
    if window_relay is not None:
        _take_relay(window_relay)

    stop_prompt = _TOOL_LIMIT_PROMPT
    # Lire un mode d'emploi n'est pas une ACTION : il ne prend pas la place d'un appel d'outil du tour,
    # dans la limite de `FREE_LOOKUPS`.
    calls_left, lookups_left = max_iterations, FREE_LOOKUPS
    unreadable_calls = 0
    while calls_left > 0:
        calls_left -= 1
        if deadline is not None and time.monotonic() >= deadline:
            stop_prompt = _DEADLINE_PROMPT
            break
        # FLUX (levier 5) : un portier par itération — il ne laisse passer ni la réflexion du
        # modèle ni un appel d'outil, qui arrivent par le même canal que la réponse.
        # Le portier vaut pour TOUT fournisseur qui diffuse (local et distant déclaré) : un
        # chemin sans flux (abonnement) ne l'alimente simplement pas. La réponse au rappel d'un programme
        # n'est pas pour l'écran.
        gate = None
        if on_event is not None and idle_answer is None:
            gate = _TokenGate(lambda fragment: on_event({'type': 'delta', 'text': fragment}))
        text, result = _llm_call(messages, llm_model, provider, user=user, think=think,
                                 on_delta=(gate.feed if gate else None), reply_tokens=reply_tokens,
                                 **sampling, **no_wait, **native_kwargs, **tool_free)
        if gate is not None:
            gate.close()
        if text is None and result.get('malformed_call') and not malformed_retried:
            # APPEL MAL FORMÉ refusé par l'ANALYSEUR d'Ollama (2026-12-14, défaut relevé le 09/12
            # par une session sœur) : le tour mourait en erreur 500. C'est le cas du renvoi
            # ci-dessous, avec rien à rendre au modèle — Ollama n'a pas laissé passer le texte.
            malformed_retried = True
            logger.warning("[ai_chat] appel d'outil refusé par Ollama pour %s — renvoi demandé",
                           etiquette)
            messages.append({"role": "user", "content": _MALFORMED_CALL_PROMPT})
            continue
        too_long = _refused_too_long(result) if text is None else None
        if too_long is not None:
            _take_relay(too_long)
            continue
        # BASCULE SUR PANNE (`ROADMAP §8d` étape 2, 2026-10-13) : le fournisseur vient d'être noté
        # saturé. Modèle TIRÉ → le tirage est rejoué sans lui et le tour CONTINUE, en le disant —
        # sans l'attente d'une minute (mesuré le 12/10 : 83,8 s puis l'erreur). Modèle CHOISI → rien
        # ne bascule seul : le relais est PROPOSÉ (décision de Fabien du 13/10).
        relay = _failover_target(user, provider, domain, tried, llm_model) if text is None else None
        if relay is not None and drawn:
            _take_relay(relay)
            continue
        # Modèle CHOISI : le MÊME modèle servi ailleurs le relaie, en le disant (2026-12-23) ; le
        # relais par un autre modèle reste proposé.
        twin = _twin_target(user, provider, tried, llm_model) if text is None and not drawn else None
        if twin is not None:
            _take_relay(twin)
            continue
        if relay is not None:
            reason, new_provider, new_model = relay
            proposed = _label(new_provider, new_model, new_provider in _LOCAL_PROVIDERS)
            result = dict(result, error=(
                f"{result.get('error') or 'Erreur du fournisseur'}\n\n"
                f"{_provider_source(provider)} : {reason}. Le modèle choisi dans vos réglages ne "
                f"répond pas pour l'instant ; le choix automatique répondrait avec {proposed}."),
                fallback={'model_key': turn_model_key(new_provider, new_model), 'label': proposed})
        if text is None and idle_answer is not None:
            # Le RAPPEL n'a eu aucune réponse, relais compris : la réponse d'avant était là, et ce qu'elle
            # annonce n'est pas fait (2026-12-25, fil 79 : un 429 d'Albert, gardé sans rien dire).
            text, result = idle_answer, {}
        if text is None:
            # L'erreur EMPORTE ce qui a déjà été fait (2026-10-12, fil Discord #43) : un tour qui
            # avait lancé deux tâches `dev_run_role` puis butait sur le LLM rendait une erreur nue,
            # les étapes étaient perdues, et le tour suivant — « où en est-on ? » — ne savait plus
            # qu'une tâche tournait. `conversation_turn` enregistre désormais ce tour au fil.
            return {**result, 'model': etiquette, 'tool_steps': tool_steps,
                    'engine': _engine(provider, llm_model, local)}

        # Accumulate token usage
        total_usage['input_tokens']  += result.get('input_tokens', 0)
        total_usage['output_tokens'] += result.get('output_tokens', 0)
        total_usage['cost_usd']      += result.get('cost_usd') or 0.0
        if result.get('model_used'):
            etiquette = _label(provider, llm_model, local, served=result['model_used'])
        # La part NEUVE de cette réponse : c'est elle seule qui rejoint l'échange si elle est coupée
        # à son tour — les parts précédentes y sont déjà.
        fresh = text
        if cut_text:
            text, cut_text = f"{cut_text}{text}", ''

        # Detect tool call in response
        tool_call = _parse_tool_call(text) if user else None
        known = set()
        if not tool_call and user:
            from wama.tool_api import TOOL_REGISTRY
            known = (set(TOOL_REGISTRY) | dev_names | external_names
                     | {'charger_competence', DELEGATE_TOOL})
            tool_call = _bare_call(text, known)

        if not tool_call and result.get('cut') and cuts_left > 0 and text.strip():
            # RÉPONSE COUPÉE (2026-11-04, épreuve du council) : arrêtée au plafond de longueur —
            # 4 096 jetons, réflexion comprise —, elle passait pour complète : un rapport finissait
            # au milieu d'un mot, un autre après 236 caractères. Une seule SUITE est demandée, sans
            # réflexion (elle a pu prendre le budget) ; les deux parts se recollent au tour suivant
            # — un appel d'outil coupé redevient ainsi un appel. Encore coupée : le tour le DIT.
            # Le concile en demande plusieurs (`cut_continuations`, 2026-12-14) : chaque part neuve
            # rejoint l'échange, le texte entier se recolle.
            cuts_left, cut_text, think = cuts_left - 1, text, False
            logger.warning("[ai_chat] réponse coupée de %s — suite demandée", etiquette)
            messages.append({"role": "assistant", "content": fresh})
            messages.append({"role": "user", "content": _CUT_CONTINUE_PROMPT})
            continue
        if not tool_call and not malformed_retried and _malformed_call(text, known):
            # APPEL MAL FORMÉ (2026-11-04, épreuve du council) : le parent a écrit son `delegate`
            # en JSON invalide ; il était AFFICHÉ à l'utilisateur comme réponse. Un seul renvoi
            # demandé ; encore illisible, le texte reste la réponse (rien n'est deviné).
            malformed_retried = True
            logger.warning("[ai_chat] appel d'outil mal formé de %s — renvoi demandé", etiquette)
            messages.append({"role": "assistant", "content": text})
            messages.append({"role": "user", "content": _MALFORMED_CALL_PROMPT})
            continue

        if not tool_call and text.strip() and _drives_idly(domain, tool_steps, external_tools):
            if idle_answer is None:
                idle_answer = text
                logger.warning("[ai_chat] %s n'a appelé aucun outil d'un programme piloté — rappel",
                               etiquette)
                messages.append({"role": "assistant", "content": text})
                messages.append({"role": "user", "content": _PROGRAM_IDLE_PROMPT})
                continue
            if _NO_ACTION_ANSWER in text:
                text = idle_answer
            else:
                text = f"{_strip_think_tags(text)}\n\n{_PROGRAM_IDLE_NOTICE}"

        if not tool_call:
            # No tool call → this is the final answer
            # Strip any remaining reasoning tags from the displayed response
            # Contrôle de SOURCE des liens : ce que le prompt demande, la sortie le VÉRIFIE
            # (les fabrications du fil sont resservies au modèle à chaque tour).
            removed = []
            clean_text = _strip_unsourced_urls(_math_symbols_to_text(_strip_think_tags(text)),
                                               tool_steps, message, removed=removed)
            if _nothing_done(tool_steps):
                removed += _unsourced_job_ids(clean_text, tool_steps, message)
                removed += _template_placeholders(clean_text, tool_steps, message)
            if removed and _nothing_done(tool_steps) and user is not None:
                return _invented_turn(user, message, provider=provider, llm_model=llm_model,
                                      local=local, etiquette=etiquette, total_usage=total_usage,
                                      history=history, domain=domain, surface=surface,
                                      on_event=on_event, escalated_from=escalated_from,
                                      bounds=bounds, drawn=drawn)
            unanswered = not clean_text.strip()
            if unanswered:
                # RÉPONSE VIDE (2026-10-10, fil web n° 37) : la prospection avait tourné, et le tour
                # rendait '' comme un succès — l'utilisateur ne voyait rien, pas même ce qui avait
                # été fait. Un seul nouvel essai, sans réflexion (elle peut avoir pris tout le
                # budget de jetons — en distant aussi depuis le 2026-11-02, là où la source déclare
                # l'effort qui la coupe) ; vide encore, la trace des actions est DITE.
                # Même geste pour un fournisseur distant : gpt-oss (Albert) range parfois son appel
                # d'outil NATIF dans le raisonnement, sans nom d'outil — le rappel du format, joint
                # à l'essai seulement, le ramène au JSON que la boucle lit (2026-10-10).
                if not empty_retried:
                    empty_retried = True
                    logger.warning("[ai_chat] réponse vide de %s — nouvel essai", etiquette)
                    think = False
                    messages.append({"role": "user", "content": _EMPTY_ANSWER_RETRY_PROMPT})
                    continue
                clean_text = _EMPTY_ANSWER_NOTICE.format(done=_done_notice(tool_steps))
            cut = bool(result.get('cut')) and not unanswered
            if cut:
                clean_text = f"{clean_text}\n\n{_CUT_NOTICE}"
            refusals = _refusals_notice(tool_steps)
            if refusals:
                clean_text = f"{clean_text}\n\n{refusals}"
            # `unanswered` : la réponse est l'AVERTISSEMENT, pas un texte du modèle — une DONNÉE
            # que lit l'appelant d'un sous-agent (`_delegate`), jamais une phrase à reconnaître.
            # `cut` : la réponse est INCOMPLÈTE (coupée encore après sa suite) — même nature.
            return {
                'success': True,
                'response': clean_text,
                'model': etiquette,
                'engine': _engine(provider, llm_model, local),
                'usage': total_usage,
                'tool_steps': tool_steps,
                **({'unanswered': True} if unanswered else {}),
                **({'cut': True} if cut else {}),
            }

        # Execute the tool
        tool_name = tool_call.get('tool', '')
        tool_args, unreadable = _readable_args(tool_name, tool_call.get('args', {}))
        logger.info(f"[ai_chat] tool_call: {tool_name}({tool_args})")
        say = _turn_voice(on_event, depth)
        if tool_name != DELEGATE_TOOL:
            say(f"Outil en cours : {tool_name}.")

        sub_agents = None
        # Où se joignent les images que l'outil regarde ou rend (`tool_api.pictures_shown`, `_looked_at`).
        pictures = [] if sees else None
        started = time.monotonic()      # la durée de l'étape (`tool_trace.step`, chantier 3)
        if unreadable:
            tool_result = {'error': _UNREADABLE_ARGS.format(tool=tool_name, chars=unreadable)}
        elif allowed_tools is not None and tool_name not in allowed_tools:
            # Un tour BORNÉ ne passe pas la porte avec un outil qu'on ne lui a pas annoncé : le refus
            # entre à la trace comme tout refus (`_refusals_notice`), et le modèle continue.
            tool_result = {'error': _TOOL_NOT_ALLOWED.format(tool=tool_name)}
        elif tool_name == DESCRIBE_TOOL:
            if lookups_left:
                calls_left, lookups_left = calls_left + 1, lookups_left - 1
            tool_result = tool_instructions(user, (tool_args or {}).get('names'),
                                            relayed=[*dev_tools, *external_tools, *delegate_sheet],
                                            allowed=allowed_tools)
        elif delegation and tool_name == DELEGATE_TOOL and (waves := _other_waves(_WAVE_DRAWING)):
            # Une vague tourne déjà dans cette discussion : la seconde ne part pas, et le modèle
            # reçoit l'état de la première (`_WAVE_ALREADY_RUNNING`).
            tool_result = {'error': _WAVE_ALREADY_RUNNING.format(status=waves)}
        elif delegation and tool_name == DELEGATE_TOOL:
            # Les sous-agents tournent ICI, le parent attend la vague : leur usage s'ajoute à celui
            # du tour, et leurs étapes vont à la trace (`sub_agents`), jamais au modèle du parent.
            # Le JOURNAL (étape 3) : par sous-agent, sa tâche, son modèle, ses étapes, sa durée.
            # Le PLAFOND compte des SOUS-AGENTS, pas des appels : une vague en lance plusieurs.
            # Une RELECTURE (`review`) n'est pas un sous-agent (elle vérifie, en quelques lectures,
            # l'avis des autres) : elle ne compte pas.
            budget = MAX_DELEGATIONS_PER_TURN - sum(
                1 for step in tool_steps if step['tool'] == DELEGATE_TOOL
                for agent in step.get('sub_agents') or () if agent.get('role') != 'reviewer')
            # Un arbitre nommé refusé arrête la vague avant son départ UNE fois par tour : au second
            # refus, elle se tient avec l'arbitre tiré (`_DECIDER_REFUSED_FIRST`).
            asked_before = any(step['tool'] == DELEGATE_TOOL and isinstance(step.get('result'), dict)
                               and step['result'].get(DECIDER_RETRY) for step in tool_steps)
            say(_WAVE_DRAWING, wave=True)       # déjà prise (`_other_waves`) : dite à qui écoute
            try:
                tool_result, sub_agents, sub_usage = _delegate_wave(
                    user, tool_args, provider=provider, llm_model=llm_model, depth=depth,
                    deadline=deadline, budget=budget, say=say, retry_decider=not asked_before)
            finally:
                # La marque de vague tombe quoi qu'il arrive ; la phrase ne se dit que si des
                # sous-agents ont tourné (un appel refusé avant de partir n'a rien à lire).
                say("Je lis les rapports des sous-agents." if sub_agents else '', wave=False)
            for key in total_usage:
                total_usage[key] += sub_usage.get(key) or 0
        elif invented := _unsourced_write_facts(tool_name, tool_args, tool_steps, message, history):
            # Une donnée que le modèle ÉCRIRAIT sans source (2026-11-05, card 399 du Writer) : refusée
            # AVANT l'outil, le modèle corrige son appel ou la demande — contrôle, pas consigne.
            logger.warning("[ai_chat] %s refusé : faits sans source %s", tool_name, invented)
            tool_result = {'error': _UNSOURCED_FACTS_REFUSAL.format(facts=', '.join(invented))}
        elif tool_name in dev_names and _already_polled(tool_steps, tool_name, tool_args):
            # Le SUIVI d'une tâche de fond dans le tour, CONTRÔLÉ (2026-10-12, fil Discord #43 :
            # cinq `dev_job_status` d'affilée, six minutes sans répondre à personne). Un second
            # statut d'une tâche encore en cours n'est pas relayé : la boucle répond à sa place,
            # et la fin arrivera d'elle-même dans le fil.
            tool_result = {'job_id': tool_args.get('job_id'), 'status': 'running',
                           'next_step': _POLL_AGAIN_NOTICE}
        elif tool_name in dev_names:
            tool_result = approval_gate(
                user, tool_name, tool_args,
                lambda args: mcp_client.call_dev_tool(user, tool_name, args),
                turn=current_turn(), relay='dev')
        elif tool_name in external_names:
            tool_result = approval_gate(
                user, tool_name, tool_args,
                lambda args: mcp_external.call_tool(user, tool_name, args, pictures=pictures),
                turn=current_turn(), relay='external')
            # Partie sans accord (mode auto, 2026-12-25) : la vue suit dans le même résultat.
            tool_result = mcp_external.view_after(user, tool_name, tool_result, pictures)
        elif dev_down and mcp_client.is_dev_tool(tool_name):
            tool_result = {'error': mcp_client.UNREACHABLE_REFUSAL}
        else:
            # Le curseur de l'assistant vaut pour les tâches qu'il lance (Fabien, 22/09) : il entre
            # dans l'appel d'un ajout AVANT le dépôt, qui l'étale sous les réglages fins donnés
            # (2026-12-15) — et le résultat le DIT (`quality_level`), relu sur l'élément.
            try:
                from wama.tool_api import quality_intent_args
                tool_args = quality_intent_args(user, tool_name, tool_args)
            except Exception:
                logger.debug("[ai_chat] curseur de l'assistant non posé", exc_info=True)
            from wama.tool_api import pictures_shown
            with pictures_shown(pictures), tool_trace.during_turn(tool_steps):
                tool_result = approval_gate(
                    user, tool_name, tool_args,
                    lambda args: execute_tool(tool_name, args, user, model_call=True),
                    turn=current_turn())
            try:
                from wama.tool_api import relay_quality_intent
                tool_result = relay_quality_intent(user, tool_name, tool_result, tool_args)
            except Exception:
                logger.debug("[ai_chat] relais du curseur impossible", exc_info=True)
            # Un AJOUT ne lance rien : le résultat le DIT (23/09). Sans ce rappel, le modèle
            # lit `status: queued` comme « c'est parti » et annonce une tâche qui dort.
            try:
                from wama.tool_api import relay_next_step
                tool_result = relay_next_step(tool_name, tool_result, tool_args)
            except Exception:
                logger.debug("[ai_chat] relais de l'étape suivante impossible", exc_info=True)

        # (La BASCULE EN COURS DE TOUR vers un modèle de niveau dev, 22/09, est levée avec le
        # bridage le 2026-10-12 — cf. `resolve_turn_model`. Le fil se souvient toujours de la
        # compétence dev chargée : c'est une CONSIGNE, plus un changement de modèle.)
        # L'étape porte son VERDICT et sa DURÉE (`WAMA_HARNESS §9` chantier 3, 2026-11-16) : l'échec
        # se lit dans un champ, et la trace devient une mesure (`tool_trace.usage`).
        tool_steps.append(tool_trace.step(tool_name, tool_args, tool_result, started=started))
        if sub_agents is not None:
            tool_steps[-1]['sub_agents'] = sub_agents
        if on_event is not None:
            # L'étape part DÈS qu'elle est jouée : « ce qui est pénible n'est pas d'attendre,
            # c'est d'attendre sans savoir » (`WAMA_HARNESS §9 chantier 4`).
            on_event({'type': 'step', 'step': tool_steps[-1]})
        if tool_name != DELEGATE_TOOL:
            # L'outil a rendu : la phrase le dit (elle restait « Outil en cours » pendant que le
            # modèle lisait le résultat ou écrivait sa réponse — fausse pour qui attend, et pour le
            # tour suivant de la discussion, à qui elle est rapportée).
            say(_TOOL_RESULT_READ.format(tool=tool_name))

        # Add assistant tool-call turn + tool result to conversation — BORNÉ pour le modèle, la
        # trace et l'étape diffusée ci-dessus gardant l'intégral (`TOOL_RESULT_CHARS`).
        messages.append({"role": "assistant", "content": text})
        messages.append(_tool_result_message(tool_name, tool_result, limit=TOOL_RESULT_CHARS,
                                             announce=True))
        if pictures:
            messages[-1]['images'] = pictures
        if tool_name in dev_names:
            _load_dev_competence(user, message, domain, tool_steps, messages, on_event)
        elif tool_name in external_names:
            _load_program_competence(tool_name, user, message, domain, tool_steps, messages, on_event)
        # Des arguments illisibles DE SUITE : le tour conclut au lieu de renvoyer le même appel coupé
        # (`UNREADABLE_CALLS_MAX`). Un appel lisible entre deux remet le compte à zéro.
        unreadable_calls = unreadable_calls + 1 if unreadable else 0
        if unreadable_calls >= UNREADABLE_CALLS_MAX:
            stop_prompt = _UNREADABLE_STOP_PROMPT
            break

        # BASCULE RÉÉVALUÉE DANS LA BOUCLE (`WAMA_HARNESS §9` chantier 1 b) : jusqu'au 2026-10-28
        # la fenêtre n'était jugée qu'au départ et au relais, et ce que la boucle ajoutait pouvait
        # la dépasser sans qu'aucune bascule ne joue. Jugée ici, après le seul ajout qui grossit le
        # contexte. Coût d'une itération ordinaire : une somme de longueurs — la fenêtre est lue
        # UNE fois par modèle et par tour, la sélection ne tourne qu'au dépassement. Jamais vers
        # une fenêtre plus petite : le tour ne change pas de voix pour en perdre (`_wider_model` ne
        # retient que des fenêtres qui tiennent la conversation). Local et distant, une règle.
        window_relay = _window_relay()
        if window_relay is not None:
            _take_relay(window_relay)

    # LIMITE ATTEINTE : un dernier tour SANS outil, pour répondre de ce qui a été fait.
    # ⚠ Jusqu'au 2026-10-05 la boucle rendait ici `messages[-2]` — le texte de l'assistant qui
    # venait d'APPELER un outil, c'est-à-dire l'appel brut : Discord a affiché
    # `{"tool": "get_anonymizer_status", "args": {}}` comme réponse (inspection → ajout refusé
    # par le schéma → ajout → lancement → statut : cinq outils, plus de tour pour répondre).
    logger.warning("[ai_chat] %s", "deadline reached" if stop_prompt is _DEADLINE_PROMPT
                   else "unreadable tool arguments, twice in a row"
                   if stop_prompt is _UNREADABLE_STOP_PROMPT
                   else "tool-calling iteration limit reached")
    # Une SUITE déjà demandée (la boucle s'est arrêtée juste après) : c'est elle que ce dernier appel
    # rend — la consigne de fin s'y ajouterait à la demande de suite et répondrait à côté. Vécu le
    # 2026-12-14 : l'arbitre du concile (un seul tour) rendait une conclusion coupée, sans le dire.
    if not cut_text:
        messages.append({"role": "user", "content": stop_prompt})
    while True:
        gate = None
        if on_event is not None:
            gate = _TokenGate(lambda fragment: on_event({'type': 'delta', 'text': fragment}))
        text, result = _llm_call(messages, llm_model, provider, user=user, think=think,
                                 on_delta=(gate.feed if gate else None), reply_tokens=reply_tokens,
                                 **sampling, **no_wait, **tool_free)
        if gate is not None:
            gate.close()
        # Ce dernier appel bascule aussi (modèle TIRÉ) : sans relais, le tour finissait sur la seule
        # trace des outils alors qu'un autre fournisseur pouvait répondre. Fini : `tried` grandit.
        relay = (None if text is not None else
                 _failover_target(user, provider, domain, tried, llm_model) if drawn else
                 _twin_target(user, provider, tried, llm_model))
        if relay is None:
            break
        _take_relay(relay)
    if text is not None:
        total_usage['input_tokens'] += result.get('input_tokens', 0)
        total_usage['output_tokens'] += result.get('output_tokens', 0)
        total_usage['cost_usd'] += result.get('cost_usd') or 0.0
    # Une suite demandée au dernier tour de la boucle : la première part se recolle ici aussi.
    final = _math_symbols_to_text(_strip_think_tags(f"{cut_text}{text or ''}"))
    unanswered = not final or bool(_parse_tool_call(final))
    if unanswered:
        # Le modèle veut encore un outil, ou n'a rien rendu : on dit ce qui a été EXÉCUTÉ —
        # la trace, pas un récit, et jamais l'appel brut.
        final = _TOOL_LIMIT_NOTICE.format(done=_done_notice(tool_steps))
    cut = text is not None and bool(result.get('cut')) and not unanswered
    if cut:
        final = f"{final}\n\n{_CUT_NOTICE}"
    refusals = _refusals_notice(tool_steps)
    return {
        'success': True,
        'response': _strip_unsourced_urls(final, tool_steps, message)
                    + (f"\n\n{refusals}" if refusals else ''),
        'model': etiquette,
        'engine': _engine(provider, llm_model, local),
        'usage': total_usage,
        'tool_steps': tool_steps,
        **({'unanswered': True} if unanswered else {}),
        **({'cut': True} if cut else {}),
    }
