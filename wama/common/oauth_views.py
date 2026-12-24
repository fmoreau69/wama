"""Le RETOUR d'un fournisseur OAuth — une adresse pour tous les usages (`utils/oauth_client.py`)."""
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.utils.html import format_html
from django.views.decorators.http import require_GET

from wama.common.utils import oauth_client


@login_required
@require_GET
def oauth_callback(request):
    """Dans l'onglet ouvert pour l'accord : le code reçu est échangé, l'app qui l'a demandé fait ce
    qu'elle a à faire du jeton, et l'onglet n'affiche qu'une ligne — la fenêtre de WAMA, elle, attend
    l'issue (`oauth_client.outcome`)."""
    answer = oauth_client.complete(request)
    if answer is None:
        return HttpResponse(format_html('<p>{}</p>', 'Connexion inconnue ou expirée — recommencez '
                                                     'depuis WAMA.'), status=400)
    body, status = answer
    text = (f"« {body.get('name')} » est connecté : vous pouvez fermer cet onglet."
            if status == 200 else body.get('error') or 'Connexion refusée.')
    return HttpResponse(format_html('<p style="font-family:sans-serif">{}</p>', text),
                        status=200 if status == 200 else 400)
