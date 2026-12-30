"""
WAMA REST API v1 — Views

Exposes WAMA tools via DRF.
Adding a tool to tool_api.TOOL_REGISTRY automatically makes it available here.

Endpoints:
  GET  /api/v1/tools/            → list available tools
  POST /api/v1/tools/run/        → execute a tool
  POST /api/v1/assistant/chat/   → one assistant conversation turn (agentic loop)
  GET/POST /api/v1/assistant/model/ → read / change the assistant's LLM (thread untouched)
  POST /api/v1/files/upload/    → deposit a file into the caller's space
  GET  /api/v1/files/download/   → read back a file the caller may access
"""

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.authentication import TokenAuthentication, SessionAuthentication
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.decorators import api_view, authentication_classes

from wama.api.v1.authentication import SendOnlyKey
from wama.tool_api import TOOL_REGISTRY, execute_tool, tool_descriptions


class ListToolsView(APIView):
    """
    GET /api/v1/tools/
    Returns the list of available tools with their description and expected args.
    """
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        # Filtré par le gating d'app (§F7) : un outil non exécutable par ce compte ne doit pas
        # non plus être ANNONCÉ — sinon un client (assistant, agent externe) le propose puis
        # se prend un 403, et `tools/list` ment sur ce que `tools/run/` accepte.
        from wama.accounts.permissions import accessible_tools

        # Descriptions DÉRIVÉES (schéma de l'app + signature réelle) : plus de `.get(name, {})`
        # à vide — tout outil du registre est décrit, avec ses types, choix et défauts.
        described = tool_descriptions()
        tools = [{"name": name, **described[name]}
                 for name in accessible_tools(request.user, TOOL_REGISTRY)]
        return Response({"tools": tools})


class RunToolView(APIView):
    """
    POST /api/v1/tools/run/
    Body: {"tool": "<name>", "args": {...}}
    Executes the tool and returns its result.
    """
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        tool_name = request.data.get("tool", "").strip()
        args = request.data.get("args", {})

        if not tool_name:
            return Response(
                {"error": "Champ 'tool' manquant."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not isinstance(args, dict):
            return Response(
                {"error": "Champ 'args' doit être un objet JSON."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Un programme qui s'annonce par son JETON est hors de WAMA : ce qui est protégé ne lui est pas rendu.
        # Lui répondre « oui » n'est pas l'accord d'une personne : lever une protection se fait dans WAMA.
        from contextlib import nullcontext

        from wama.common.services.protection_context import OUTSIDE, scope, without_a_person
        by_token = request.auth is not None
        with scope(reader=OUTSIDE if by_token else ''), without_a_person() if by_token else nullcontext():
            result = execute_tool(tool_name, args, request.user)

        if result.get("error") == "forbidden":
            return Response(result, status=status.HTTP_403_FORBIDDEN)

        if "error" in result:
            return Response(result, status=status.HTTP_400_BAD_REQUEST)

        return Response(result)


class AssistantChatView(APIView):
    """
    POST /api/v1/assistant/chat/
    Body: {"message": "...", "provider": "wama-dev-ai"?, "model": "fast"?, "history": [...]?}

    UN tour de conversation avec l'assistant WAMA — le MÊME moteur que la surface web,
    derrière l'auth token : c'est la porte des scripts et des canaux tiers.

    Historique (2026-09-15, aligné sur la page web et Discord) : par défaut, le fil est tenu
    CÔTÉ SERVEUR (`conversation_turn`, surface `api`, fil nommé par `thread_key`, facultatif).
    Un client qui fournit `history` garde le chemin SANS ÉTAT (`run_assistant_turn`) : il tient
    lui-même sa trace — cas légitime et documenté du moteur (script, harnais). Dans les deux cas
    l'historique est assaini par le moteur (rôles user/assistant seulement).

    Accord : une réponse qui porte `approval` (`{token, actions}`) attend « oui » ou « non » sur le
    même `thread_key` ; `"approval": "<token>"` joint au « oui » n'exécute que ces actions-là.
    """
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request):
        from wama.common.services.assistant_engine import conversation_turn, run_assistant_turn

        message = (request.data.get("message") or "").strip()
        if not message:
            return Response(
                {"error": "Champ 'message' manquant."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        history = request.data.get("history")
        if history is not None and not isinstance(history, list):
            return Response(
                {"error": "Champ 'history' doit être une liste de tours {role, content}."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        common = dict(
            # Rien d'imposé par défaut : le fournisseur et le modèle se résolvent alors par le
            # réglage durable de l'utilisateur, puis par le tirage « auto » commun.
            provider=request.data.get("provider") or None,
            model=request.data.get("model") or None,
            # Domaine d'intervention (`assistant_skills.DOMAINES`) : détermine le skill de
            # rôle et, pour les domaines qui le déclarent, le rappel du contexte de labo.
            domain=request.data.get("domain"),
            # La page de WAMA où se trouve l'utilisateur, si le client en montre une (même
            # paramètre que le chat web, 2026-11-28) : elle précise le tour, ne restreint rien.
            page=request.data.get("page"),
        )
        from contextlib import nullcontext

        from wama.common.services.protection_context import scope, surface_hosting, without_a_person
        # Par un JETON, un « oui » est celui d'un programme : il ne lève, ne partage ni ne lit rien de protégé.
        with without_a_person() if request.auth is not None else nullcontext():
            if history is not None:
                with scope(reader=surface_hosting('api')):
                    result = run_assistant_turn(request.user, message, history=history, **common)
            else:
                result = conversation_turn(request.user, message, surface='api',
                                           thread_key=str(request.data.get("thread_key") or ''),
                                           approval=str(request.data.get("approval") or '') or None,
                                           **common)
        # Les fins de tâche arrivées pendant le tour sont racontées par les surfaces qui ont un
        # fil à relever (web, canaux) ; un client de l'API suit ses éléments par leur statut.
        result.pop("job_notices", None)

        if "error" in result:
            return Response(result, status=result.pop("status", 500))

        return Response(result)


class AssistantModelView(APIView):
    """
    GET  /api/v1/assistant/model/              → {"model": "<clé ou auto>"}
    POST /api/v1/assistant/model/  {"model": …} → change le modèle de réflexion de l'appelant

    Le réglage durable `assistant.model` (le même que le sélecteur du web et `!modele` des canaux),
    validé par `check_chat_model`. Le fil et son historique ne sont PAS touchés : le moteur
    résout son modèle à chaque tour, la conversation continue avec le nouveau.
    """
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from wama.common.services.assistant_engine import assistant_settings
        return Response({"model": assistant_settings(request.user).get("model")})

    def post(self, request):
        from wama.common.services.assistant_engine import set_chat_model
        model = request.data.get("model")
        if not isinstance(model, str) or not model.strip():
            return Response({"error": "Champ 'model' manquant (clé du catalogue ou 'auto')."},
                            status=status.HTTP_400_BAD_REQUEST)
        result = set_chat_model(request.user, model)
        if "error" in result:
            return Response({"error": result["error"]}, status=result["status"])
        return Response(result)


class FileUploadView(APIView):
    """
    POST /api/v1/files/upload/   (multipart : champ `file`)

    Dépose un fichier dans l'espace de l'APPELANT et rend son `path` relatif à MEDIA_ROOT —
    la clé que les outils de l'assistant (`list_user_files`, `add_to_<app>`) consomment.

    POURQUOI CET ENDPOINT EXISTE (2026-08-21). `/filemanager/api/upload/` est écrit pour un
    NAVIGATEUR : il n'a pas d'authentification par token, et son `get_user()` retombe sur
    l'utilisateur ANONYME PARTAGÉ hors session. Un bot porteur d'un token (Matrix/Tchap,
    Discord — `ROADMAP.md` §19) s'y voyait refusé par CSRF ; et dans tout montage qui
    contournerait le CSRF, il aurait déposé ses fichiers dans l'espace anonyme au lieu de
    celui du membre du labo, SANS ERREUR. Sans cette porte, la passerelle ne peut pas
    recevoir de pièce jointe du tout.

    Le geste d'enregistrement est PARTAGÉ avec la vue web
    (`filemanager.services.enregistrer_fichier_utilisateur`) — jamais recopié.
    """
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        from wama.filemanager.services import enregistrer_fichier_utilisateur

        fichier = request.FILES.get("file")
        if fichier is None:
            return Response(
                {"error": "Aucun fichier : envoyer un multipart avec le champ 'file'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            depose = enregistrer_fichier_utilisateur(request.user, fichier)
        except Exception as exc:  # pragma: no cover — dépend du stockage
            return Response({"error": str(exc)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        return Response(depose, status=status.HTTP_201_CREATED)


class FileDownloadView(APIView):
    """
    GET /api/v1/files/download/?path=<chemin relatif à MEDIA_ROOT>

    Rend le fichier si l'appelant y a droit. Pendant token de `/filemanager/api/download/` :
    les `output_url` que les outils `get_*_status` renvoient exigent une SESSION, donc un bot
    ne peut pas récupérer un résultat sans cette porte — il doit re-télécharger ici puis
    re-poster la pièce jointe dans son canal.

    La garde d'accès est celle du filemanager (`is_path_allowed`, dérivée d'APP_CATALOG,
    scopée par `user.id`, refusant le segment `..`) — réutilisée via
    `filemanager.services.resoudre_chemin_lisible`, JAMAIS réimplémentée : dupliquer une
    garde de sécurité, c'est garantir que les deux copies divergent.
    """
    authentication_classes = [TokenAuthentication, SessionAuthentication]
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from django.http import FileResponse

        from wama.filemanager.services import resoudre_chemin_lisible

        chemin, erreur = resoudre_chemin_lisible(request.user, request.query_params.get("path"))
        if erreur is not None:
            message, code = erreur
            return Response({"error": message}, status=code)

        from wama.common.services.protection import LABELS, level_of_path
        if request.auth is not None and (level := level_of_path(str(chemin))):
            return Response({"error": f"Ce fichier est protégé (« {LABELS[level]} ») : il ne sort pas de WAMA. "
                                      "Son propriétaire le télécharge depuis la page."},
                            status=status.HTTP_403_FORBIDDEN)

        return FileResponse(open(chemin, "rb"), as_attachment=True, filename=chemin.name)


# Une PRISE en direct envoyée par un poste d'acquisition (2026-12-29, `wama_data/relay.py`) : les vues de la page,
# ouvertes au jeton. La demande d'origine leur est passée telle quelle — DRF y a posé le compte, et lire son corps
# ici le leur prendrait. La clé d'un poste (`SendOnlyKey`) n'ouvre que ces routes, et n'y lit aucun fichier.
_SENDERS = [SendOnlyKey, TokenAuthentication, SessionAuthentication]


def _from_a_computer(request, answer, over=False):
    """Ce qu'un poste vient d'envoyer, reçu : sa ligne le dit (`sending_computers.sent`)."""
    if answer.status_code == 200 and isinstance(request.successful_authenticator, SendOnlyKey):
        from wama.common.services import sending_computers
        sending_computers.sent(request.auth, over)
    return answer


@api_view(['GET', 'POST'])
@authentication_classes(_SENDERS)
def takes(request):
    from wama.common import take_views
    if request.method == 'GET' and isinstance(request.successful_authenticator, SendOnlyKey):
        return Response({'error': "Cette clé ne sait qu'envoyer."}, status=status.HTTP_403_FORBIDDEN)
    return _from_a_computer(request, take_views.takes(request._request))


@api_view(['POST'])
@authentication_classes(_SENDERS)
def take_packet(request, take, rank):
    from wama.common import take_views
    return _from_a_computer(request, take_views.take_packet(request._request, take, rank))


@api_view(['POST'])
@authentication_classes(_SENDERS)
def take_finish(request, take):
    from wama.common import take_views
    import json
    answer = take_views.take_finish(request._request, take)
    partial = answer.status_code == 200 and json.loads(request._request.body or '{}').get('partial') is True
    return _from_a_computer(request, answer, over=not partial)


@api_view(['POST'])
@authentication_classes([SendOnlyKey])
def take_progress(request):
    """Un poste dit où il en est : `{phase, said?, code?, streams?}`. Rend `{stop}`."""
    from wama.common.services import sending_computers
    try:
        return Response(sending_computers.note(request.auth, request.data))
    except (ValueError, TypeError):
        return Response({'error': 'Étape illisible.'}, status=status.HTTP_400_BAD_REQUEST)
