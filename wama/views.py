"""
WAMA - Main Views
Handles home page and admin AI chat functionality
"""

import json
import logging
import os
import re
import threading

from django.shortcuts import render
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import csrf_protect

from wama.common.utils.tts_text import text_for_speech

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Assistant IA — le moteur (prompts, résolution de modèle, boucle agentique)
# est EXTRAIT vers wama/common/services/assistant_engine.py (2026-08-20) :
# UN cerveau pour N surfaces — cette vue web, l'API v1 token
# (/api/v1/assistant/chat/), et les adaptateurs de canaux à venir.
# ---------------------------------------------------------------------------
from wama.common.services.assistant_engine import run_assistant_turn  # noqa: E402


def _thread_key(user, data) -> str:
    """La discussion que la page AFFICHE (`thread`, postée par le chat) : deux onglets peuvent en
    montrer deux. Un chat qui ne la dit pas (ancien script en cache) parle dans la discussion ouverte."""
    from wama.common.services import conversation_store
    posted = data.get('thread')
    if posted is None:
        return conversation_store.open_key(user)
    return str(posted)[:conversation_store.MAX_KEY]


def _chat_state(user, thread_key: str) -> dict:
    """Une discussion telle que le chat la montre : sa clé, son titre, ses entrées."""
    from wama.common.services import conversation_store
    return {'thread': thread_key, 'title': conversation_store.title_of(user, thread_key),
            'entries': _chat_thread(user, thread_key)}


def _chat_thread(user, thread_key: str = '') -> list:
    """Entrées d'affichage d'une discussion web de `user` (vide sans compte ou sans fil)."""
    if not getattr(user, 'is_authenticated', False):
        return []
    from wama.common.services import conversation_store
    # Le tour qui court se lit AVANT le fil (2026-12-26) : fini entre les deux lectures, il se
    # montrerait deux fois jusqu'au passage suivant — lu après, il ne se montrait pas du tout, et la
    # page cessait de le suivre sans sa réponse.
    running = _running_entry(user, thread_key)
    # La discussion affichée peut être née ailleurs, désignée par son numéro (`find`, marche 2).
    try:
        conversation_store.record_lost_turns(user, thread_key)   # une question coupée par une relance
    except Exception:
        logger.exception('_chat_thread : question d’un tour tué non rendue au fil')
    fil = conversation_store.find(user, 'web', thread_key)
    entries = conversation_store.display_entries(fil)
    # Un traitement lancé depuis le fil survit à la page : à son rechargement, la réponse qui
    # l'a lancé retrouve sa ligne (`jobs`) — sa barre tant qu'il tourne (2026-10-20), ses faces
    # d'aperçu une fois fini (2026-11-04). Les derniers tours seulement — chaque élément se relit.
    from wama.common.services.job_follow_ups import turn_jobs
    steps_seen = 0
    for i in range(len(entries) - 1, -1, -1):
        if entries[i]['type'] != 'tool_steps' or i + 1 >= len(entries):
            continue
        steps_seen += 1
        if steps_seen > THREAD_JOBS_TURNS:
            break
        jobs = turn_jobs(user, entries[i]['steps'])
        if jobs and entries[i + 1]['type'] == 'assistant':
            entries[i + 1]['jobs'] = jobs
    # Une demande d'accord survit à la page aussi : ses boutons reviennent tant qu'elle vaut.
    from wama.common.services import pending_actions
    waiting = pending_actions.public(pending_actions.waiting(
        user, pending_actions.thread_of(*conversation_store.identity(user, 'web', thread_key))))
    if waiting:
        entries.append({'type': 'approval', **waiting})
    if running is not None:
        entries.append({'type': 'running', **running})
    return entries


def _running_entry(user, thread_key: str) -> dict | None:
    """Le tour qui COURT dans cette discussion, tel que la page le montre : sa question (`content`),
    ce qu'il fait en ce moment (`doing` — « depuis 4 min — Avis 3/5 reçu… », dit par le moteur,
    `conversation_store.note_running`), et ce qu'il a DÉJÀ montré (`said`, `steps` :
    `conversation_store.shown_by`). `turn` dit LEQUEL : deux tours peuvent courir, la page ne mêle pas
    le texte de l'un à la question de l'autre. None quand rien n'y court."""
    from wama.common.services import conversation_store
    turns = conversation_store.running_turns(user, thread_key)
    if not turns:
        return None
    return {'content': turns[-1].get('message'), 'turn': turns[-1].get('turn'),
            'doing': conversation_store.describe_running(turns[-1]),
            **conversation_store.shown_by(turns[-1])}


def _say_earlier_turn(user, thread_key: str, result) -> None:
    """Le tour vient de finir, et un tour d'AVANT court encore dans la discussion (ce message est
    parti pendant sa réponse — le serveur la finit) : la réponse le DIT (`running`), la page suit
    alors ce tour jusqu'à sa réponse au lieu de ne la montrer qu'au rechargement (2026-12-25)."""
    earlier = _running_entry(user, thread_key)
    if earlier is not None and isinstance(result, dict):
        result['running'] = earlier


def home(request):
    """Home page view with admin check for AI chat."""
    # ⚠ NE PAS re-poser `is_admin` dans le contexte de cette vue — c'était le cas jusqu'au
    # 2026-08-31, avec `request.user.is_staff`. Le context processor `user_role` le fournit
    # DÉJÀ à toutes les pages, avec le prédicat canonique (`accounts.views.is_admin` →
    # `permissions.is_admin_tier`, le niveau du profil), et le contexte d'une vue ÉCRASE celui d'un
    # processor : le menu « Users »/« Models » de `header.html` (inclus par `base.html`,
    # donc rendu partout) suivait donc UNE règle sur `/` et UNE AUTRE sur toutes les autres
    # pages. Même menu, deux barèmes, selon l'endroit où on se trouve.
    # C'est exactement le défaut soldé le 27/08 sur le model_manager (S2,
    # `PROFILES_PERMISSIONS §8.9`, `accounts/tests/tests_access_points.py`) ; celui-ci avait
    # échappé au balayage parce qu'il masque par le CONTEXTE et non par un décorateur —
    # aucun `is_staff` n'apparaissait dans une garde. « Deux barèmes pour une même question
    # ne restent d'accord que par chance. »
    # Depuis le 2026-10-21 (décision de Fabien), « administrateur » n'a plus qu'UNE définition
    # dans WAMA, le niveau du profil : `is_staff` n'est plus lu nulle part pour décider d'un
    # droit (il n'ouvre que le site d'administration Django, posé par `set_account_tier`).
    from wama.accounts.views import is_admin as _predicat_admin
    est_admin = _predicat_admin(request.user)
    # Accueil DÉCLARÉ, variant selon l'état de connexion : un visiteur non identifié doit
    # toujours s'entendre dire le parcours (s'identifier, puis attendre la modération). Voir
    # `assistant_skills.greeting()` pour le pourquoi du déclaratif plutôt que du généré.
    from wama.common.utils.assistant_skills import greeting
    from wama.common.utils.volet import volet
    # ⚠ VARIABLE DÉDIÉE, et non `is_admin` : le fournisseur « abonnement » est ouvert PLUS
    # LARGEMENT que l'administration (groupes `dev`/`developpeur` et tiers de profil y ont
    # droit aussi). La visibilité se calcule donc avec le MÊME prédicat que la garde serveur
    # (`claude_code.subscription_allowed`, domicile unique), sans quoi l'écran et la garde
    # divergeraient dans les deux sens — un test verrouille l'invariant sur 5 profils.
    # 2026-09-16 : le sélecteur de l'assistant est celui des APPS. Son schéma déclare le champ
    # `model` (source `catalog`, « auto » + modèles distants ouverts par les clés) et le curseur
    # Rapide ↔ Qualité ; les valeurs viennent du réglage DURABLE de l'utilisateur. Plus aucune
    # liste de fournisseurs ni de rôles dans le gabarit : le fournisseur se dérive du modèle.
    from wama.assistant.params import GROUPS_JSON as CHAT_GROUPS
    from wama.assistant.params import PARAMS_JSON as CHAT_PARAMS
    from wama.common.services.assistant_engine import assistant_settings
    from wama.common.services.conversation_store import open_key
    chat = (_chat_state(request.user, open_key(request.user)) if request.user.is_authenticated
            else {'thread': '', 'title': '', 'entries': []})
    context = {
        # `is_admin` VOLONTAIREMENT ABSENT : il vient du context processor (cf. plus haut).
        'accueil_assistant': greeting(request.user),
        # Résolution catalogue à chaque rendu : 5 requêtes DB, uniquement pour l'admin
        # qui voit la surface chat.
        # Schéma + valeurs du sélecteur, rendus par la brique commune `WamaParams` (json_script).
        'chat_params': CHAT_PARAMS,
        'chat_groups': CHAT_GROUPS,
        'chat_values': assistant_settings(request.user),
        # La discussion OUVERTE de l'utilisateur, relue du store SERVEUR (plus du localStorage) : la
        # même se retrouve sur tout appareil, et au volet des autres pages.
        'chat_thread': chat['entries'],
        'chat_open': chat,
        # Volet = l'AVATAR SEUL, en bloc de tête (`right_panel_top`, home.html). Les trois
        # sections restaient rendues SOUS lui — « Sélectionnez un fichier pour l'aperçu » sur
        # l'accueil — parce que `base.html` les servait à toute page (WAMA_VOLETS §5).
        # `tete=True` garde le volet ouvert pour l'avatar sans rien d'autre.
        # + 2026-10-18 (décision de Fabien) : la section « Paramètres » porte les RÉGLAGES de
        # l'assistant, comme le volet d'une app — ils encombraient la carte du chat. En mode
        # simplifié (volets masqués), la ⚙ du chat ouvre la modale commune.
        # Un visiteur n'a ni réglage ni avatar : pas de volet, ni l'arbre de SES fichiers (2026-12-27).
        'volet': (volet(tete=True, medias=False, parametres=True, actions=False)
                  if request.user.is_authenticated
                  else volet(medias=False, parametres=False, actions=False, left=False)),
        # Menu « Présentations & annexes » : présentations, rapports et archives depuis LEUR
        # déclaration (`common/reports.published_pages`), celle que lit aussi l'assistant.
        'published_pages': published_pages(),
    }
    if not request.user.is_authenticated:
        from wama.common.services.visitor_assistant import MESSAGE_CHARS, shown_groups
        context.update(visitor_apps=shown_groups(), visitor_message_chars=MESSAGE_CHARS)
    return render(request, 'home.html', context)


def presentation(request):
    """WAMA presentation — canvas zoomable (constat → quatre mondes → accès → fabrique → roadmap).

    La frise de la roadmap est LUE dans `ROADMAP.md` (`common/roadmap_timeline.py`), jamais
    recopiée dans le gabarit. Illisible, elle le DIT sur sa diapositive au lieu de casser la page.
    """
    return render(request, 'includes/wama_presentation.html', presentation_context(request))


def presentation_context(request=None):
    """Ce que le gabarit de la présentation reçoit — partagé par la page et son export PDF.
    `request` : passé à tout contexte de `PDF_PAGES` (celui des licences lit qui regarde)."""
    from wama.common.roadmap_timeline import milestones
    try:
        timeline, timeline_error = milestones(), ''
    except (OSError, ValueError) as exc:
        timeline, timeline_error = [], str(exc)
    from wama.common.scenes import openable_url
    return {'timeline': timeline, 'timeline_error': timeline_error,
            'entry_scene_url': openable_url('entries', getattr(request, 'user', None))}


# Présentations ARCHIVÉES : leur déclaration vit dans `common/reports.py` (déplacée le
# 2026-12-15 : la navigation de l'assistant la lit, comme le menu de l'accueil).


def presentation_archive(request, slug):
    """Une présentation archivée, servie telle quelle."""
    from django.http import Http404
    entry = ARCHIVED_PRESENTATIONS.get(slug)
    if entry is None:
        raise Http404(f"Présentation archivée inconnue : {slug}")
    return render(request, entry['template'])


def presentation_access_cases(request):
    """Cas du modèle d'accès (tier × rôles × app) pour la vue 3D des droits de la présentation.

    Calculé par `accounts.permissions.access_cases()` sur la politique EFFECTIVE : la
    présentation montre les droits réels, pas une copie. Mis en cache une minute.
    """
    from django.core.cache import cache
    from wama.accounts.permissions import access_cases
    data = cache.get('presentation:access_cases')
    if data is None:
        data = access_cases()
        cache.set('presentation:access_cases', data, 60)
    return JsonResponse(data)


def architecture(request):
    """WAMA technical/architectural presentation (accessible aux non-spécialistes)."""
    return render(request, 'includes/wama_architecture.html')


def fiches(request):
    """WAMA — système de fiches (manifestes) expliqué en vulgarisé pour un utilisateur."""
    return render(request, 'includes/wama_fiches.html')


def licensing(request):
    """« Licences et dépôt de WAMA » — présentation sur le canvas de l'architecture (2026-11-25,
    demande de Fabien : un support clair pour une discussion juridique, qui renvoie au document
    plus étoffé `reports/licensing/`). La politique vit dans `LICENSING.md` ; les chiffres sont
    MESURÉS à l'affichage (`licensing_context`), jamais recopiés dans le gabarit."""
    return render(request, 'includes/wama_licensing.html', licensing_context(request))


def licensing_context(request=None):
    """Ce que le gabarit « Licences et dépôt » reçoit — partagé par la page et son export PDF :
    les mesures de l'audit des licences (`license_audit.briefing`), gardées cinq minutes, et
    l'adresse de la constellation des licences SI le lecteur peut l'ouvrir."""
    from django.core.cache import cache
    facts = cache.get('licensing:briefing')
    if facts is None:
        from wama.common.services.license_audit import briefing
        facts = briefing()
        cache.set('licensing:briefing', facts, 300)
    from wama.common.scenes import openable_url
    return {'licences': facts, 'scene_url': openable_url('licenses', getattr(request, 'user', None))}


# RAPPORTS servis depuis l'accueil (« Présentations & annexes », catégorie Rapports) : leur
# déclaration vit dans `common/reports.py`, que lisent aussi les onglets « À propos » des apps.
from wama.common.reports import ARCHIVED_PRESENTATIONS, REPORTS, published_pages  # noqa: E402,F401


def report(request, slug):
    """Un rapport déclaré dans `REPORTS`, servi tel quel."""
    from django.http import Http404
    entry = REPORTS.get(slug)
    if entry is None:
        raise Http404(f"Rapport inconnu : {slug}")
    return render(request, entry['template'])


# Ce que la VUE d'une présentation donne à son gabarit (la frise, les mesures des licences) — la
# seule part de l'export qui soit du code ; le reste se déclare dans `common/reports.PRESENTATIONS`.
PDF_CONTEXTS = {'presentation': presentation_context, 'licensing': licensing_context}

# Pages de l'accueil exportables en PDF (`<page>/pdf/`) : DÉRIVÉES de `PRESENTATIONS` (gabarit,
# forme) — plus une seconde déclaration (2026-12-16). Les rapports de `REPORTS` le sont tous, en
# document. Les archives ne le sont pas : autre moteur de diaporama.
from wama.common.reports import PRESENTATIONS  # noqa: E402
PDF_PAGES = {name: {'template': p['template'], 'slides': p['slides'],
                    **({'context': PDF_CONTEXTS[name]} if name in PDF_CONTEXTS else {})}
             for name, p in PRESENTATIONS.items()}


def page_pdf(request, page, slug=None):
    """Le PDF d'une page de `PDF_PAGES` (ou du rapport `slug`), rendu hors serveur par Chromium."""
    from django.http import FileResponse, Http404, HttpResponse
    from django.urls import reverse
    from wama.common.services.page_pdf import page_pdf as build_pdf
    if page == 'report':
        entry = REPORTS.get(slug)
        if entry is None:
            raise Http404(f"Rapport inconnu : {slug}")
        template, slides, page_path, name = entry['template'], False, reverse('report', args=[slug]), slug
    elif page in PDF_PAGES:
        entry = PDF_PAGES[page]
        template, slides, page_path, name = entry['template'], entry['slides'], reverse(page), page
    else:
        raise Http404(f"Page sans export PDF : {page}")
    from wama.common.services.page_pdf import read_export_options
    try:
        options = read_export_options(request.GET, slides)
    except ValueError as e:
        return HttpResponse(f"Réglage d'export refusé : {e}", status=400,
                            content_type='text/plain; charset=utf-8')
    context = entry['context'](request) if entry.get('context') else None
    pdf = build_pdf(request, template, page_path=page_path, slides=slides, context=context,
                    options=options)
    if pdf is None:
        return HttpResponse("Export PDF indisponible : le navigateur de rendu (Chromium) n'a pas pu "
                            "produire le document sur ce serveur.", status=503,
                            content_type='text/plain; charset=utf-8')
    return FileResponse(open(pdf, 'rb'), content_type='application/pdf', as_attachment=True,
                        filename=f'wama-{name}.pdf')


def page_pdf_options(request, page, slug=None):
    """Les RÉGLAGES de l'export PDF d'une page (`page_pdf.export_params`), pour la modale commune
    (`wama-export-options.js`) : leur schéma et leurs valeurs — un schéma vide pour un document,
    dont l'export télécharge alors tel quel."""
    from django.http import JsonResponse
    from wama.common.services.page_pdf import export_params
    from wama.common.utils.param_schema import schema_to_dicts
    slides = False if page == 'report' else bool((PDF_PAGES.get(page) or {}).get('slides'))
    schema = schema_to_dicts(export_params(slides))
    return JsonResponse({'title': 'Exporter en PDF', 'schema': schema,
                         'values': {p['name']: p.get('default') for p in schema}})


#: Ce que l'assistant répond pendant qu'une libération de la carte est en cours — un message
#: d'attente automatique, jamais un silence ni une erreur nue (l'utilisateur doit savoir).
_RELEASE_WAIT_MESSAGE = ("Un traitement lourd libère la carte graphique en ce moment : je reste "
                         "silencieux quelques instants pour ne pas la reprendre. Réessayez dans "
                         "une minute.")


def _turn_message(user, data) -> str:
    """Le message d'un tour web : le texte, et les fichiers GLISSÉS sur le chat ou CONFIÉS par
    « Envoyer vers » (2026-10-18 ; 2026-11-17) — la graphie de la passerelle
    (`assistant_engine.message_with_deposits`). Seuls les fichiers que l'utilisateur peut DÉSIGNER
    entrent : la règle de la désignation (`send_to.designable` → `media_paths.check_designation`),
    celle par laquelle le menu offre l'assistant et que les outils appliquent à la réception — un
    chemin posté n'est pas un chemin à soi. (C'était la garde de l'arbre seule,
    `resoudre_chemin_lisible` : la sortie d'une card REÇUE en partage était jetée sans un mot.)"""
    from wama.common.services.assistant_engine import message_with_deposits
    from wama.common.services.send_to import designable
    paths = [p for p in (data.get('files') or [])[:20]
             if isinstance(p, str) and designable(user, p)]
    return message_with_deposits(str(data.get('message') or ''), paths)


@require_http_methods(["POST"])
@csrf_protect
def ai_chat(request):
    """
    API endpoint for AI chat (all authenticated users).
    Supports both wama-dev-ai (Ollama) and Claude providers.
    Default: wama-dev-ai (local, privacy-first)
    """
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentification requise'}, status=401)
    try:
        data = json.loads(request.body)
        message = _turn_message(request.user, data)
        # Rien d'imposé par la surface : le fournisseur et le modèle se résolvent par le réglage
        # durable de l'utilisateur, puis par le tirage « auto » commun (`resolve_turn_model`).
        provider = data.get('provider') or None
        model = data.get('model') or None
        # L'historique n'est PLUS fourni par le navigateur (2026-09-15) : il est tenu côté
        # SERVEUR, comme pour Discord et l'API (`conversation_turn`, la discussion affichée).
        # Domaine d'intervention (`assistant_skills.DOMAINES`). Facultatif : sans lui,
        # l'assistant part en `general` et charge lui-même la compétence dont il a besoin
        # via l'outil `charger_competence`. Le passer ne sert qu'à l'AMORCER dans un
        # domaine — utile quand la surface le sait d'avance (futur sélecteur d'UI).
        # ⚠ Sans cette ligne, la surface WEB ne pouvait PAS amorcer un domaine, alors que
        # l'API v1 le pouvait déjà : les deux surfaces divergeaient en silence.
        domain = data.get('domain')

        if not message:
            return JsonResponse({'error': 'Message is required'}, status=400)

        # Fenêtre de LIBÉRATION de la carte (B1, 2026-09-20 — décision Fabien du 16/09) :
        # l'assistant reste MUET et répond un message d'attente automatique. Il charge un LLM
        # (Ollama) et une voix : répondre maintenant rechargerait ce que le gouverneur vient
        # de faire rendre pour un traitement qu'un utilisateur a explicitement demandé.
        from wama.common.services.resource_governor import release_in_progress
        if release_in_progress():
            return JsonResponse({'response': _RELEASE_WAIT_MESSAGE, 'busy': True})

        # Moteur commun (assistant_engine) : cette vue n'est plus qu'une surface
        # cliente parmi N — même boucle à outils pour local ET cloud, même store.
        from wama.common.services.assistant_engine import conversation_turn
        from wama.common.services.conversation_store import remember_open
        thread_key = remember_open(request.user, _thread_key(request.user, data))
        # La page où se trouve l'utilisateur (le chat la poste, 2026-11-28) : le tour s'en sert
        # pour préciser, jamais pour restreindre (`assistant_engine._page_line`). Le tour se dit
        # « en cours » lui-même (`conversation_turn`, pour toutes les surfaces).
        result = conversation_turn(request.user, message, surface='web', thread_key=thread_key,
                                   provider=provider, model=model, domain=domain,
                                   page=data.get('page'), approval=data.get('approval') or None)
        _say_earlier_turn(request.user, thread_key, result)
        _turn_follow_ups(request, result, thread_key)

        # Check for errors
        if 'error' in result:
            status = result.pop('status', 500)
            return JsonResponse(result, status=status)

        return JsonResponse(result)

    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    except Exception as e:
        logger.error(f"AI Chat error: {str(e)}")
        return JsonResponse({'error': str(e)}, status=500)


@require_http_methods(["POST"])
@csrf_protect
def visitor_chat(request):
    """Le chat de l'accueil pour qui n'a pas de compte : du texte en JSON, aucun outil, aucun fichier
    (`services/visitor_assistant.py`). Un compte connecté a `ai_chat`."""
    if request.user.is_authenticated:
        return JsonResponse({'error': 'Votre compte a son propre assistant.'}, status=400)
    try:
        message = str(json.loads(request.body).get('message') or '').strip()
    except (ValueError, AttributeError):
        return JsonResponse({'error': 'JSON invalide'}, status=400)
    if not message:
        return JsonResponse({'error': 'Message is required'}, status=400)
    from wama.common.services.visitor_assistant import answer
    return JsonResponse(answer(request, message))


def _turn_follow_ups(request, result, thread_key: str = '') -> None:
    """Les fins de tâche ARRIVÉES pendant ce tour (`job_notices`, `conversation_turn`) racontées
    comme une relève de la cloche (`web_follow_ups`) et rendues avec la réponse (`follow_ups`) : la
    cloche a pu passer avant que le tour soit au fil — une tâche plus rapide que la réponse qui
    l'a lancée n'était alors jamais racontée (2026-10-18)."""
    notices = result.pop('job_notices', None)
    if notices:
        from wama.common.services.job_follow_ups import web_follow_ups
        result['follow_ups'] = web_follow_ups(request.user, notices, thread_key=thread_key,
                                              absolute=request.build_absolute_uri)
    # Les éléments que le tour a lancés : la réponse les porte, le chat en suit la progression sous
    # elle (2026-10-20, `ai_chat_jobs`) — l'utilisateur n'a plus à redemander où en est un
    # traitement long ; sa fin reste racontée par la relève. Un élément DÉJÀ fini (plus rapide que
    # la réponse) y est aussi, sur sa Sortie (2026-11-04).
    if result.get('tool_steps'):
        from wama.common.services.job_follow_ups import turn_jobs
        jobs = turn_jobs(request.user, result['tool_steps'])
        if jobs:
            result['jobs'] = jobs


#: Tours relus, à l'affichage du fil, pour y remettre la ligne (barre, aperçu) de leurs jobs.
THREAD_JOBS_TURNS = 10


@require_http_methods(["GET"])
def ai_chat_jobs(request):
    """L'état des éléments qu'un tour de l'assistant a lancés — la barre de progression de
    l'échange l'interroge (2026-10-20). `?items=famille:id,famille:id` ; chacun rendu par
    `tool_api.job_progress` (la ligne du geste « statut », bornée aux éléments de l'utilisateur) —
    un élément inconnu ou à autrui est simplement absent de la réponse. Un LOT lancé se suit par
    `batch:famille:id` (`tool_api.batch_progress`, l'état de sa card mère, 2026-11-05)."""
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentification requise'}, status=401)
    from wama.common.services.job_follow_ups import TURN_JOBS_MAX
    from wama.tool_api import batch_progress, job_progress
    jobs = []
    for key in (request.GET.get('items') or '').split(',')[:TURN_JOBS_MAX]:
        family, _, pk = key.strip().rpartition(':')
        read = job_progress
        if family.startswith('batch:'):
            family, read = family[len('batch:'):], batch_progress
        row = read(request.user, family, pk) if family and pk.isdigit() else None
        if row:
            jobs.append(row)
    return JsonResponse({'jobs': jobs})


@require_http_methods(["POST"])
@csrf_protect
def ai_chat_follow_ups(request):
    """Les FINS DE TÂCHE à raconter dans le fil web de l'assistant (2026-10-18).

    La cloche du navigateur relève les notifications et en annonce l'arrivée
    (`wama:notifications`) ; le chat poste ici leurs ids. Celles d'une tâche lancée DEPUIS ce fil
    sont enregistrées au fil et rendues comme des tours de l'assistant — la brique commune
    `job_follow_ups`, celle de la passerelle pour les canaux. Une notification se raconte une fois,
    quel que soit le nombre d'onglets ouverts."""
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentification requise'}, status=401)
    try:
        data = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)
    from wama.common.services.job_follow_ups import web_follow_ups
    return JsonResponse({'follow_ups': web_follow_ups(request.user, data.get('ids') or [],
                                                      thread_key=_thread_key(request.user, data),
                                                      absolute=request.build_absolute_uri)})


@require_http_methods(["POST"])
@csrf_protect
def ai_chat_page_errors(request):
    """Les ERREURS que la page a vues dans le navigateur (2026-12-01, `WAMA_HARNESS §9` T4) :
    `{page, errors: [{kind, message, source, line, column}]}`, postées par
    `common/js/wama-page-errors.js` — gardées pour l'assistant, qui les lit
    (`get_my_page_errors`). Le magasin borne tout (`common/services/page_errors`)."""
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentification requise'}, status=401)
    try:
        data = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)
    if not isinstance(data, dict):
        return JsonResponse({'error': 'objet attendu'}, status=400)
    from wama.common.services.page_errors import record
    return JsonResponse({'kept': record(request.user, data.get('page'), data.get('errors'))})


@require_http_methods(["GET", "POST"])
@csrf_protect
def ai_chat_settings(request):
    """Réglages de l'assistant (modèle, curseur, voix) — enregistrés par la brique commune.

    Même chemin que les apps : les valeurs sont bornées par le SCHÉMA (`coerce_params`) et
    persistées par `user_settings` (app `assistant`). Elles valent alors pour TOUTES les
    surfaces, la passerelle comprise.

    GET (2026-10-18) : `{schema, groups, values}` — ce que la modale ⚙ commune
    (`WamaParams.settingsModal`) rend depuis le chat de n'importe quelle page, volets masqués
    (mode simplifié) compris. POST : du JSON (le volet de l'accueil) ou le FORMULAIRE que poste
    la modale commune — une route, deux transports.
    """
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentification requise'}, status=401)
    from wama.assistant.params import GROUPS_JSON, PARAMS_JSON, USER_SETTINGS_DEFAULTS
    if request.method == 'GET':
        from wama.common.services.assistant_engine import assistant_settings
        return JsonResponse({'schema': PARAMS_JSON, 'groups': GROUPS_JSON,
                             'values': assistant_settings(request.user)})
    if 'json' in (request.content_type or ''):
        try:
            data = json.loads(request.body or '{}')
        except json.JSONDecodeError:
            return JsonResponse({'error': 'JSON invalide'}, status=400)
    else:
        data = request.POST.dict()
        data.pop('csrfmiddlewaretoken', None)

    from wama.common.utils.auto_model import is_auto, read_quality_intent
    from wama.common.services.assistant_engine import assistant_settings
    from wama.common.utils.param_schema import coerce_params, refuse_unreadable
    from wama.common.utils.user_settings import save_user_app_settings

    # La porte commune d'un réglage reçu (2026-12-04) : une valeur illisible ou hors des choix
    # déclarés est refusée en le disant (400), celle que le compte tient déjà n'est pas rejugée.
    refuse_unreadable([p for p in PARAMS_JSON if p['name'] in USER_SETTINGS_DEFAULTS], data,
                      assistant_settings(request.user))

    # Les numériques sont bornés par le SCHÉMA ; le curseur de qualité a son helper commun
    # (`read_quality_intent` : type `intent`, hors du champ de `coerce_params`) ; le modèle est
    # validé à part, contre le catalogue et les clés de l'utilisateur.
    # Seuls ceux PRÉSENTS dans la requête (2026-10-21) : `coerce_params` rend aussi le défaut des
    # absents — une température laissée hors du POST (le volet n'envoie que le modèle) serait
    # revenue à « celle du modèle » à chaque choix de modèle.
    valeurs = {k: v for k, v in coerce_params(PARAMS_JSON, data).items()
               if k in USER_SETTINGS_DEFAULTS and k in data}
    # Les INTERRUPTEURS du schéma (avatar parlant, avatar replié) : `coerce_params` ne borne
    # que le numérique, un toggle se lit ici — en booléen, quelle que soit la graphie du client
    # (`false`/`0` d'un formulaire valent False). Seuls ceux PRÉSENTS dans la requête sont
    # écrits : un réglage absent n'est pas un réglage remis à zéro.
    for p in PARAMS_JSON:
        if p.get('type') == 'toggle' and p['name'] in data and p['name'] in USER_SETTINGS_DEFAULTS:
            raw = data.get(p['name'])
            valeurs[p['name']] = (raw.strip().lower() not in ('', '0', 'false', 'off', 'no')
                                  if isinstance(raw, str) else bool(raw))
    if 'quality_intent' in data:
        valeurs['quality_intent'] = read_quality_intent(data.get('quality_intent'))
    # Les menus de MODÈLES qui ouvrent les distants (`options_cloud` : le modèle de conversation,
    # l'arbitre du council depuis le 2026-10-29) — une validation pour tous, pas une par champ.
    # La valeur que le compte tient DÉJÀ n'est pas rejugée (le volet poste tous ses réglages : un modèle
    # retiré depuis bloquerait aussi la température) — le tour, lui, dit ce qui l'empêche.
    held = assistant_settings(request.user)
    for name in (p['name'] for p in PARAMS_JSON if p.get('options_cloud')):
        if name not in data:
            continue
        modele = (data.get(name) or '').strip()
        if modele and modele == held.get(name):
            continue
        # Un modèle DISTANT doit être ouvert par les clés de CET utilisateur : le refuser ici
        # évite d'enregistrer un choix que chaque tour refuserait ensuite.
        from wama.common.services.assistant_engine import check_chat_model
        error, code = check_chat_model(request.user, modele)
        if error:
            return JsonResponse({'error': error}, status=code)
        valeurs[name] = modele or USER_SETTINGS_DEFAULTS[name]
    # Le modèle de VOIX et la voix (2026-10-28) : un modèle de synthèse que le compte voit, une
    # voix que la source commune lui propose — jamais un choix que la vocalisation refuserait.
    if 'voice_model' in data:
        voice_model = (data.get('voice_model') or '').strip()
        if not is_auto(voice_model):
            # Le domaine du menu (`options_query` du schéma) : ce qui s'y choisit, rien d'autre.
            from wama.model_manager.models import AIModel
            from wama.model_manager.services.model_selector import domain_q
            query = next(p['options_query'] for p in PARAMS_JSON if p['name'] == 'voice_model')
            row = (AIModel.objects.catalogue_visible_to(request.user)
                   .filter(domain_q(query), model_key=voice_model).first())
            if row is None:
                return JsonResponse({'error': f"Modèle de voix inconnu : {voice_model}"}, status=400)
            # Absent, rien ne l'installerait : la vocalisation n'est pas une tâche qui attend.
            if row.execution != 'cloud' and not row.is_downloaded and voice_model != held.get('voice_model'):
                from wama.common.services.assistant_engine import not_installed_reason
                return JsonResponse({'error': not_installed_reason(row, request.user)}, status=400)
        valeurs['voice_model'] = voice_model or USER_SETTINGS_DEFAULTS['voice_model']
    if 'voice_preset' in data:
        from wama.common.utils.voice_options import voice_display_options
        voice = (data.get('voice_preset') or '').strip() or USER_SETTINGS_DEFAULTS['voice_preset']
        if voice not in {v for v, _ in voice_display_options(request.user)}:
            return JsonResponse({'error': f"Voix inconnue : {voice}"}, status=400)
        valeurs['voice_preset'] = voice
    # Un menu à choix DÉCLARÉS (`choices`, les sous-agents le 2026-10-29) : `coerce_params` ne borne
    # que les nombres ; la valeur, jugée par la porte plus haut, s'écrit telle quelle.
    declared = [p for p in PARAMS_JSON if p.get('choices') and p['name'] in USER_SETTINGS_DEFAULTS]
    valeurs.update({p['name']: str(data[p['name']]) for p in declared
                    if data.get(p['name']) not in (None, '')})
    if not valeurs and not any(name in held for name in data):
        return JsonResponse({'error': 'Aucun réglage connu dans la requête'}, status=400)
    save_user_app_settings(request.user, 'assistant', valeurs)
    return JsonResponse({'success': True, 'settings': valeurs})


@require_http_methods(["POST"])
@csrf_protect
def ai_chat_stream(request):
    """UN tour d'assistant EN FLUX (SSE) — levier 5 de `WAMA_LLM §1bis`.

    MÊME moteur, MÊME fil, MÊMES gardes que `ai_chat` : cette vue n'est qu'un second
    TRANSPORT. C'est la condition pour qu'elle n'ouvre aucune divergence — le tour synchrone
    reste le chemin de l'API v1, de la passerelle, et du repli quand le navigateur ne sait pas
    lire un flux.

    ⚠ POURQUOI UN FIL D'EXÉCUTION. `conversation_turn` est bloquante et rend à la fin ; on ne
    peut pas `yield` depuis le rappel qu'elle appelle. Le moteur tourne donc dans un thread qui
    POUSSE ses événements dans une file, et la vue les tire pour les écrire. L'ORM y est touché
    (store de conversation) : les connexions sont refermées en sortie, comme dans tout worker.

    Événements : `delta` (fragment de réponse), `step` (outil joué), `done` (réponse complète,
    modèle, étapes — c'est LUI qui fait foi pour l'affichage final et la trace), `error`.
    Un commentaire SSE part toutes les 15 s tant que rien n'arrive : un modèle qui se charge
    peut rester muet plus longtemps qu'un proxy n'est patient.
    """
    import queue
    import threading

    from django.db import close_old_connections
    from django.http import StreamingHttpResponse

    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentification requise'}, status=401)
    try:
        data = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    message = _turn_message(request.user, data)
    if not message:
        return JsonResponse({'error': 'Message is required'}, status=400)

    # MÊME garde que le tour synchrone : pendant une libération de la carte, l'assistant reste
    # muet et le dit. La dupliquer serait une divergence ; on la lit au même endroit.
    from wama.common.services.resource_governor import release_in_progress
    if release_in_progress():
        return JsonResponse({'response': _RELEASE_WAIT_MESSAGE, 'busy': True})

    user, domain = request.user, data.get('domain')
    # Modèle imposé pour CE message seul — le relais PROPOSÉ quand le modèle choisi est saturé
    # (2026-10-13) ; même paramètre que le tour synchrone, mêmes gardes (`cloud_access`).
    model = data.get('model') or None
    page = data.get('page')       # où se trouve l'utilisateur — même paramètre que le tour synchrone
    approval = data.get('approval') or None       # le bouton d'une demande d'accord (son jeton)
    from wama.common.services.conversation_store import remember_open
    thread_key = remember_open(user, _thread_key(user, data))      # la discussion que la page affiche
    events: 'queue.Queue' = queue.Queue()

    def engine():
        from wama.common.services.assistant_engine import conversation_turn
        try:
            result = conversation_turn(user, message, surface='web', thread_key=thread_key,
                                       domain=domain, model=model, on_event=events.put,
                                       page=page, approval=approval)
            _say_earlier_turn(user, thread_key, result)
            _turn_follow_ups(request, result, thread_key)
            events.put({'type': 'done', 'result': result})
        except Exception as e:                      # jamais de trace nue vers le navigateur
            logger.exception('ai_chat_stream')
            events.put({'type': 'error', 'error': str(e)})
        finally:
            close_old_connections()
            events.put(None)

    threading.Thread(target=engine, daemon=True, name='wama-assistant-stream').start()

    def stream():
        while True:
            try:
                event = events.get(timeout=15)
            except queue.Empty:
                yield ': keep-alive\n\n'
                continue
            if event is None:
                return
            yield 'data: ' + json.dumps(event, ensure_ascii=False, default=str) + '\n\n'

    response = StreamingHttpResponse(stream(), content_type='text/event-stream')
    response['Cache-Control'] = 'no-cache'
    # `X-Accel-Buffering` est lu par nginx ; Apache, lui, relaie le chunked au fil de l'eau.
    # Posé quand même : le frontal de production changera (`ROADMAP §11`).
    response['X-Accel-Buffering'] = 'no'
    return response


@require_http_methods(["GET"])
def ai_chat_thread(request):
    """La discussion OUVERTE de l'utilisateur, au format d'affichage — pour le mini-chat du volet
    droit (toutes les pages, 2026-09-22) : la MÊME que l'accueil, chargée à la demande plutôt que
    rendue dans chaque page. `?thread=<clé>` : celle-là (le chat relit la sienne). `&sent=1` : les
    messages ENVOYÉS dans cette discussion, que ↑ rappelle — demandés au premier appui, jamais avec
    la page."""
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentification requise'}, status=401)
    thread_key = _thread_key(request.user, request.GET)
    if request.GET.get('sent'):
        from wama.common.services import conversation_store
        found = conversation_store.find(request.user, 'web', thread_key)
        return JsonResponse({'thread': thread_key, 'sent': conversation_store.sent_messages(found)})
    return JsonResponse(_chat_state(request.user, thread_key))


@require_http_methods(["GET", "POST"])
@csrf_protect
def ai_chat_threads(request):
    """Les DISCUSSIONS de l'utilisateur au web (2026-12-04, `ROADMAP §19.5` marche 1) — le menu du
    chat commun, accueil et volet.

    GET : `{threads: [{key, title, updated_at, place}], open}`, la plus récente d'abord — celles du
    web et celles nées en message privé d'un canal (`place` : d'où, marche 2 ; jamais un salon). POST
    `{action: new|open|rename|delete, thread, title}` : le geste (`conversation_store.act_on_thread`,
    que l'outil `manage_my_discussion` appelle aussi), puis la discussion ensuite ouverte, au format
    de `ai_chat_thread`."""
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentification requise'}, status=401)
    from wama.common.services import conversation_store
    if request.method == 'GET':
        return JsonResponse({
            'open': conversation_store.open_key(request.user),
            'threads': [{'key': conversation_store.key_in(c, 'web', request.user), 'title': c.title,
                         'updated_at': c.updated_at.isoformat(),
                         'place': conversation_store.place_label(c, 'web')}
                        for c in conversation_store.discussions_of(request.user)]})
    try:
        data = json.loads(request.body or '{}')
        opened = conversation_store.act_on_thread(
            request.user, str(data.get('action') or ''), str(data.get('thread') or ''),
            str(data.get('title') or ''))
    except json.JSONDecodeError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)
    except ValueError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    return JsonResponse(_chat_state(request.user, opened))


@require_http_methods(["POST"])
@csrf_protect
def ai_chat_clear(request):
    """« Effacer » du chat web : supprime la discussion que la page affiche (store commun) — les
    autres restent."""
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentification requise'}, status=401)
    from wama.common.services import conversation_store
    try:
        data = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        data = {}
    cleared = conversation_store.clear_thread(request.user, surface='web',
                                              thread_key=_thread_key(request.user, data))
    return JsonResponse({'success': True, 'cleared': cleared})


# ---------------------------------------------------------------------------
# Kokoro TTS (AI assistant vocalization)
# ---------------------------------------------------------------------------

_kokoro_pipelines = {}  # lang_code → KPipeline (lazy, cached)
_kokoro_lock = threading.Lock()


def _get_kokoro(lang_code: str):
    """Lazy-load and cache a Kokoro pipeline per language code (thread-safe)."""
    if lang_code not in _kokoro_pipelines:
        with _kokoro_lock:
            if lang_code not in _kokoro_pipelines:
                # Le constructeur du MOTEUR (`kokoro_backend.local_pipeline`), poids lus par chemin
                # dans `speech/kokoro` (ROADMAP §5b) — une copie vivait ici jusqu'au 2026-11-03.
                from wama.common.backends.kokoro_backend import local_pipeline
                _kokoro_pipelines[lang_code] = local_pipeline(lang_code)
    return _kokoro_pipelines[lang_code]


# NB : plus de thread de préchargement Kokoro ici. Il causait (a) une course d'imports
# accelerate et (b) le dump de modèles dans speech/kokoro (os.environ['HF_HUB_CACHE']
# global muté en concurrence). Le warm-loading est désormais assuré par le MICROSERVICE
# TTS dédié (common/tts/service.py, port 8001), que kokoro_tts() appelle ; `_get_kokoro` ci-dessus
# ne sert plus que de repli en-process si le service est indisponible.


# Le nettoyage du texte A DIRE est une BRIQUE COMMUNE depuis le 2026-09-26 :
# `common/utils/tts_text.py`. Il etait ecrit ici ET dans le synthesizer, sous le MEME nom,
# avec deux comportements disjoints - cette vue avait les respirations et le retrait des
# emojis, l'autre celui des URL. Les deux surfaces passent par la meme chaine maintenant.


def _voice_options(user) -> dict:
    """Les PAUSES de la voix, du réglage DURABLE de l'assistant (`assistant/params.py`,
    2026-10-18) — lues ici, côté serveur, pour toute surface qui vocalise : le navigateur n'a
    rien à transmettre, et une surface sans volet (API, canal) parle pareil."""
    from wama.common.services.assistant_engine import assistant_settings
    settings_ = assistant_settings(user)
    return {'sentence_pause': settings_.get('voice_sentence_pause'),
            'clause_pause': settings_.get('voice_clause_pause')}


def _tts_via_service(text: str, voice: dict, options: dict = None, user=None):
    """
    Génère la vocalisation via le microservice TTS (modèle chaud, process dédié → pas de
    course env dans Django). Renvoie le WAV en base64, ou None si le service est indisponible
    (→ l'appelant retombe sur Kokoro en-process).

    `voice` : `{model, voice_preset, language}` (`common/tts/assistant_voice.assistant_voice`,
    2026-10-28) — le modèle choisi ou tiré, la voix, la langue du profil. Le moteur se résout au
    catalogue par le client commun (`tts_engine_declared`), comme pour le synthesizer ; la voix
    clonée d'un moteur qui clone, par la même porte (`speaker_wav_for`). Jusque-là : une
    constante d'environnement pour le moteur, et le nom d'une voix Kokoro relu à l'envers en
    (langue, genre) — R184.
    """
    try:
        import base64
        from wama.common.tts.service_client import tts_via_service
        from wama.common.tts.voice_refs import speaker_wav_for

        if not voice.get('model'):
            raise RuntimeError("aucun modèle de voix temps réel installé")
        # Client COMMUN du service (2026-08-28) ; ici TOUTE indisponibilité — 503
        # « loading » compris — vaut repli en-process, d'où le except large.
        wav = tts_via_service(
            text, voice['model'], language=voice['language'], voice_preset=voice['voice_preset'],
            speaker_wav=speaker_wav_for(voice['model'], voice['voice_preset'], user,
                                        language=voice['language']),
            options=options, read_timeout=30, raw=True, user=user)
        return base64.b64encode(wav).decode('utf-8')
    except Exception as e:
        logger.info(f"[kokoro_tts] TTS service indisponible ({e}) → repli en-process")
    return None


def _tts_stream_response(text: str, voice: dict, options: dict, user):
    """La voix rendue AU FIL DE L'EAU par le service (`tts_stream_via_service`), en
    `StreamingHttpResponse` — ou None si le service ne répond pas (l'appelant rend la réponse
    entière). `X-Spoken` : le texte EFFECTIVEMENT dit, encodé pour un en-tête (l'écho de la voix se
    reconnaît sur lui)."""
    # La réponse COMMUNE (`common/tts/streaming`, 2026-12-01) — celle d'« Écouter » des apps de
    # synthèse aussi ; seule la politique (repli sur la réponse entière) est d'ici.
    try:
        from wama.common.tts.streaming import speech_stream_response
        from wama.common.tts.voice_refs import speaker_wav_for
        return speech_stream_response(
            text, model=voice['model'], language=voice['language'],
            voice_preset=voice['voice_preset'],
            speaker_wav=speaker_wav_for(voice['model'], voice['voice_preset'], user,
                                        language=voice['language']),
            options=options, user=user, spoken=True)
    except Exception as e:
        logger.info(f"[kokoro_tts] flux indisponible ({e}) → réponse entière")
        return None


@require_http_methods(["POST"])
@csrf_protect
def kokoro_tts(request):
    """
    La voix de l'assistant : le texte dit par son modèle de voix, en WAV base64.
    Body: {"text": "..."} — le modèle et la voix sont les réglages DURABLES du compte
    (`assistant/params.py` : `voice_model`, `voice_preset`, 2026-10-28), la langue celle de son
    profil : une surface sans sélecteur (API, canal) parle comme l'accueil.

    `pronunciation` (facultatif, 2026-10-27) : la clé d'une prononciation que le compte VOIT —
    elle est dite pour cette demande, la sienne ou celle qu'on lui partage : on écoute une
    entrée avant de l'adopter (page des prononciations).
    """
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentification requise'}, status=401)
    try:
        data = json.loads(request.body)
        text = (data.get('text') or '').strip()
        from wama.common.tts.assistant_voice import assistant_voice
        voice = assistant_voice(request.user)
        if not text:
            return JsonResponse({'error': 'text requis'}, status=400)

        # Lire le texte, pas décrire les images : retire emojis/Markdown avant la TTS.
        text = text_for_speech(text)
        if not text:
            return JsonResponse({'error': 'texte vide après nettoyage'}, status=400)

        # Fenêtre de libération de la carte (B1) : pas de voix — ni par le service (qui vient
        # de se décharger), ni par le repli en-process (qui chargerait Kokoro dans gunicorn).
        from wama.common.services.resource_governor import release_in_progress
        if release_in_progress():
            return JsonResponse({'error': _RELEASE_WAIT_MESSAGE, 'busy': True}, status=503)

        # 1) Voie normale : microservice TTS (modèle chaud, hors process Django).
        # `spoken` : le texte EFFECTIVEMENT dit (2026-10-18). Le navigateur cale les lèvres de
        # l'avatar et reconnaît l'écho de la voix sur CE texte — il ne nettoie plus rien
        # lui-même : il le faisait à sa façon, en effaçant le code en ligne.
        from wama.common.services.user_pronunciations import tried_entry
        tried = tried_entry(request.user, data.get('pronunciation'))
        options = {**_voice_options(request.user), **({'lexicon': tried} if tried else {})}
        # 1 bis) AU FIL DE L'EAU (`stream`, 2026-10-28) : le navigateur joue le premier son pendant
        # que le reste se calcule — PCM 16 bits, la fréquence et le texte dit en en-têtes. Tout
        # échec avant le premier son retombe sur la réponse entière ci-dessous.
        if data.get('stream') and voice.get('model'):
            streamed = _tts_stream_response(text, voice, options, request.user)
            if streamed is not None:
                return streamed
        audio_b64 = _tts_via_service(text, voice, options, user=request.user)
        if audio_b64 is not None:
            return JsonResponse({'audio_b64': audio_b64, 'spoken': text})

        # 2) Repli en-process (service indisponible) : Kokoro .pt, la voix choisie si c'en est
        # une de Kokoro, sinon celle de la langue (`kokoro_voice`).
        from wama.common.tts.voices import code_langue, kokoro_voice
        voice_language = voice['language']
        lang_code = code_langue(voice_language)
        pipeline = _get_kokoro(lang_code)
        # Le lexique de prononciation (fichier + lignes du compte), comme par le service (27/10).
        from wama.common.backends.kokoro_backend import local_voice, say_lexicon_through
        from wama.common.services.user_pronunciations import lexicon_for
        said = say_lexicon_through(pipeline, lang_code, voice_language, text,
                                   {**lexicon_for(request.user, voice_language), **tried})

        import io
        import wave
        import base64
        import numpy as np

        samples = []
        # La voix par son FICHIER installé : un nom serait tiré par la librairie au cache partagé.
        for _, _, audio in pipeline(said, voice=local_voice(kokoro_voice(voice_language,
                                                                         voice['voice_preset'])),
                                    speed=1.0):
            if audio is not None:
                arr = audio.numpy() if hasattr(audio, 'numpy') else np.array(audio)
                samples.append(arr)

        if not samples:
            return JsonResponse({'error': 'Aucun audio généré'}, status=500)

        audio_np = np.concatenate(samples).astype(np.float32)
        peak = np.abs(audio_np).max()
        if peak > 1e-6:
            audio_np /= peak
        audio_int16 = (audio_np * 32767).clip(-32768, 32767).astype(np.int16)

        buf = io.BytesIO()
        with wave.open(buf, 'wb') as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(audio_int16.tobytes())

        audio_b64 = base64.b64encode(buf.getvalue()).decode('utf-8')
        # Repli en-process (Kokoro .pt, service indisponible) : sans les pauses réglées — la
        # voie de secours garde le comportement d'avant.
        return JsonResponse({'audio_b64': audio_b64, 'spoken': text})

    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)
    except Exception as e:
        logger.exception('kokoro_tts error')
        return JsonResponse({'error': str(e)}, status=500)


#: Plafond d'un extrait de parole : ~65 s de WAV 16 kHz mono 16 bits. La brique d'écoute coupe
#: une phrase à 30 s ; au-delà, ce n'est plus une réplique de conversation. Sous le plafond de
#: Django (`DATA_UPLOAD_MAX_MEMORY_SIZE`, 2,5 Mo), qui sinon répondrait un 400 sans raison.
_STT_MAX_BYTES = 2 * 1024 * 1024


@require_http_methods(["POST"])
@csrf_protect
def speech_to_text(request):
    """
    Transcrit ce que l'utilisateur vient de DIRE à l'assistant (corps : l'audio, WAV de
    préférence) → `{"text": "...", "language": "fr"}`. Conversation vocale, 2026-10-10.

    Le MOTEUR se décide dans `common/tts/speech_input.py` : le modèle distant que le profil
    ouvre au tirage automatique (Albert, 2026-10-11), sinon le service vocal LOCAL (Whisper,
    `constants.ASSISTANT_STT_MODEL`). La dictée passait jusqu'au 10/10 par la reconnaissance du
    navigateur, qui envoie l'audio à Google. Aucun repli en-process pour le local, à la
    différence de la voix : charger Whisper dans gunicorn coûterait des Go par worker web, et
    un micro qui échoue se DIT (l'utilisateur peut toujours écrire).
    `?warmup=1` : la brique d'écoute s'ouvre et fait charger le local d'avance.
    """
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentification requise'}, status=401)
    # La taille ANNONCÉE d'abord : lire `request.body` au-delà du plafond de Django lève avant
    # qu'on puisse répondre la vraie raison.
    try:
        announced = int(request.META.get('CONTENT_LENGTH') or 0)
    except ValueError:
        announced = 0
    if announced > _STT_MAX_BYTES:
        return JsonResponse({'error': 'extrait trop long pour une réplique'}, status=413)
    audio = request.body
    if not audio:
        return JsonResponse({'error': 'audio vide'}, status=400)
    if len(audio) > _STT_MAX_BYTES:
        return JsonResponse({'error': 'extrait trop long pour une réplique'}, status=413)

    from wama.common.services.resource_governor import release_in_progress
    if release_in_progress():
        return JsonResponse({'error': _RELEASE_WAIT_MESSAGE, 'busy': True}, status=503)

    # Langue du profil, réduite au code que Whisper connaît (`zh-cn` → `zh`). Vide = détection.
    language = (getattr(getattr(request.user, 'profile', None), 'preferred_language', '') or '')
    language = language.split('-')[0].lower()
    from wama.common.tts.service_client import TTSServiceLoadingError
    from wama.common.tts.speech_input import transcribe_utterance
    try:
        result = transcribe_utterance(request.user, audio,
                                      content_type=request.content_type or 'audio/wav',
                                      language=language,
                                      warm_up=request.GET.get('warmup') == '1',
                                      context=request.headers.get('X-Wama-Listen', ''))
    except TTSServiceLoadingError:
        return JsonResponse({'error': "Le service vocal démarre — réessayez dans un instant.",
                             'busy': True}, status=503)
    except RuntimeError as e:
        logger.warning(f"[speech_to_text] {e}")
        return JsonResponse({'error': "Reconnaissance vocale indisponible : " + str(e)}, status=502)
    return JsonResponse({'text': (result.get('text') or '').strip(),
                         'language': result.get('language') or language,
                         'engine': result.get('engine', 'local')})


@require_http_methods(["POST"])
@csrf_protect
def end_of_turn(request):
    """
    La personne a-t-elle FINI sa phrase ? (corps : la phrase dite jusqu'ici, WAV 16 kHz) →
    `{available, complete, probability}`. L'écoute de la conversation le demande après une pause
    courte (2026-10-28, `common/tts/end_of_turn.py`). `complete: null` = pas d'avis : l'écoute
    garde le silence d'avant ; `available: false` = aucun modèle installé, elle cesse de demander.
    """
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Authentification requise'}, status=401)
    try:
        announced = int(request.META.get('CONTENT_LENGTH') or 0)
    except ValueError:
        announced = 0
    if announced > _STT_MAX_BYTES or len(request.body) > _STT_MAX_BYTES:
        return JsonResponse({'error': 'extrait trop long pour une réplique'}, status=413)
    if not request.body:
        return JsonResponse({'error': 'audio vide'}, status=400)
    from wama.common.tts.end_of_turn import judge
    return JsonResponse(judge(request.body))
