"""
L'assistant d'un visiteur SANS COMPTE : du texte, et rien d'autre (décision de Fabien, 2026-12-27).

« aucune app accessible sans compte, sauf l'assistant sans dépôt de fichier […] montrer le potentiel de wama
depuis l'assistant […] en bridant/confinant parfaitement, sans prendre aucun risque de sécurité ».

Ce n'est PAS le tour ordinaire avec des outils en moins (`assistant_engine.run_assistant_turn`) : c'est un appel
au modèle, seul. Il n'y a donc rien à détourner :
  • aucun outil, aucune compétence, aucun contexte de compte, aucun corpus ; la consigne ne contient que ce que
    la page d'accueil montre déjà (les apps, les démonstrations, les présentations) ;
  • un modèle LOCAL, jamais une clé d'instance ni celle d'un compte : rien ne part chez un fournisseur ;
  • rien n'est enregistré : les derniers échanges vivent dans la session du navigateur, bornés.

Le coût est borné aussi : longueur d'un message et d'une réponse, messages par adresse et pour toute l'instance
(`WAMA_VISITOR_CHAT_*`), un seul tour à la fois. Au-delà, une phrase le dit.
"""
from __future__ import annotations

import logging

from django.conf import settings

logger = logging.getLogger(__name__)

SESSION_KEY = 'visitor_chat'
MESSAGE_CHARS = 600
REPLY_TOKENS = 500
REPLY_SECONDS = 90
#: Messages gardés pour la suite de la conversation (question et réponse comptent chacune).
KEPT = 6
WINDOW_SECONDS = 600
_TURN = 'wama_visitor_chat:turn'

BUSY = "Je réponds déjà à quelqu'un. Reposez votre question dans un instant."
TOO_MANY = "Vous avez posé beaucoup de questions en peu de temps. Réessayez dans quelques minutes, ou connectez-vous."
TOO_LONG = f"Votre question est trop longue : {MESSAGE_CHARS} caractères au plus sans compte."
UNAVAILABLE = "Je ne peux pas répondre pour le moment. Les démonstrations, elles, restent ouvertes."


def _limit(name: str, default: int) -> int:
    return int(getattr(settings, name, default))


def _counted(key: str, limit: int) -> bool:
    """Compte un message sous `key` ; faux quand la fenêtre en a déjà eu `limit`."""
    from django.core.cache import cache
    key = f'wama_visitor_chat:{key}'
    if cache.add(key, 1, timeout=WINDOW_SECONDS):
        return limit > 0
    try:
        return cache.incr(key) <= limit
    except ValueError:                               # expirée entre `add` et `incr`
        return True


def shown_groups() -> list:
    """`[{meta, apps: [{id, label, description, icon, color, demos}]}]` : ce qu'un visiteur apprend de chaque app
    du catalogue. L'accueil le montre, l'assistant le lit. Jamais une jumelle du bac à sable."""
    from wama.common.app_registry import get_app_groups
    from wama.common.services.demo_replay import all_demos
    groups = [{'meta': group['meta'], 'apps': [
        {'id': name, 'label': spec['label'], 'description': spec.get('description', ''),
         'icon': spec.get('icon', ''), 'color': spec.get('color', ''),
         'demos': [{'title': d.title, 'url': d.url} for d in all_demos(name)]}
        for name, spec in group['apps'] if not spec.get('sandbox')]} for group in get_app_groups()]
    return [g for g in groups if g['apps']]


def instructions() -> str:
    """La consigne : rien qu'un visiteur ne lise déjà sur la page d'accueil."""
    from wama.common.reports import published_pages
    apps = '\n'.join(f"- {a['label']} : {a['description']}"
                     + ''.join(f" Démonstration : [{d['title']}]({d['url']})." for d in a['demos'])
                     for g in shown_groups() for a in g['apps'])
    pages = '\n'.join(f"- [{p['label']}]({p['url']}) : {p['detail']}"
                      for p in published_pages() if p['kind'] == 'presentation')
    return ("Tu es l'assistant de WAMA, une plateforme de traitement de médias pour un laboratoire de recherche. "
            "Tu parles à un VISITEUR qui n'a pas de compte. Réponds dans sa langue, en quelques phrases simples.\n"
            "Tu peux seulement EXPLIQUER ce que WAMA sait faire, à partir de ce qui suit. Tu n'as aucun outil : tu "
            "ne lances rien, tu ne lis ni ne reçois aucun fichier, et tu ne sais rien des comptes, des serveurs ni "
            "des travaux en cours. Si on te demande d'agir, dis qu'il faut un compte et propose une démonstration "
            "qui correspond, par son lien. N'invente ni fonction, ni chiffre, ni lien : ce que tu ne sais pas, "
            "dis-le. Une question sans rapport avec WAMA se décline en une phrase.\n"
            "Pour utiliser WAMA : se connecter avec son identifiant de l'université, puis attendre la validation "
            "du compte par un administrateur.\n\n"
            f"Les applications :\n{apps}\n\nLes présentations ouvertes à tous :\n{pages}")


def _local_model() -> str:
    from wama.common.utils.auto_model import AUTO, resolve_model_choice
    key = str(resolve_model_choice(AUTO, app_id='assistant', requires=['completion'], quality_intent=0,
                                   cloud_keys=()) or '')
    source, _, name = key.partition(':')
    return name if source == 'ollama' else ''


def answer(request, message: str) -> dict:
    """`{response}` ou `{response, busy: True}` : la réponse du modèle, ou la phrase qui dit pourquoi il n'y en a pas."""
    from django.core.cache import cache
    from wama.accounts.moderation import client_address
    from wama.common.services.resource_governor import pipeline_keep_alive, release_in_progress
    from wama.common.utils.llm_utils import ollama_chat
    if len(message) > MESSAGE_CHARS:
        return {'response': TOO_LONG, 'busy': True}
    if release_in_progress():
        return {'response': UNAVAILABLE, 'busy': True}
    # `REPLY_SECONDS` borne chaque phase de l'appel (connexion, envoi, réponse), pas leur somme.
    if not cache.add(_TURN, 1, timeout=3 * REPLY_SECONDS):
        return {'response': BUSY, 'busy': True}
    try:
        # Compté une fois le tour pris : un message refusé parce qu'on répond à un autre ne ferme rien à personne.
        if not (_counted(f'address:{client_address(request)}', _limit('WAMA_VISITOR_CHAT_PER_ADDRESS', 10))
                and _counted('all', _limit('WAMA_VISITOR_CHAT_TOTAL', 60))):
            return {'response': TOO_MANY, 'busy': True}
        model = _local_model()
        if not model:
            return {'response': UNAVAILABLE, 'busy': True}
        earlier = [m for m in request.session.get(SESSION_KEY) or [] if isinstance(m, dict)][-KEPT:]
        said, failure = ollama_chat([{'role': 'system', 'content': instructions()}, *earlier,
                                     {'role': 'user', 'content': message}],
                                    model=model, num_predict=REPLY_TOKENS, think=False, timeout=REPLY_SECONDS,
                                    temperature=None, keep_alive=pipeline_keep_alive())
    finally:
        cache.delete(_TURN)
    said = (said or '').strip()
    if not said:
        # La cause reste au journal : elle nomme le serveur et le modèle.
        logger.warning('[visiteur] pas de réponse : %s', failure)
        return {'response': UNAVAILABLE, 'busy': True}
    request.session[SESSION_KEY] = (earlier + [{'role': 'user', 'content': message},
                                               {'role': 'assistant', 'content': said}])[-KEPT:]
    return {'response': said}
