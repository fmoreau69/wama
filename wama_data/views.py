"""
Les routes du monde Data — la première est la FENÊTRE d'un enregistrement (2026-12-25, marche ⑥ de
`WAMA_APP_GENERATION_ROUTE §10.7`). À ne pas confondre avec `view.py`, la DÉCLARATION de ce qu'on regarde :
c'est elle que cette route reçoit, et qu'elle applique.

⚠ Les VALEURS sortent d'ici vers le navigateur de la personne qui a le droit de lire le fichier — la règle
de toute désignation (`tool_api._resolve_user_path`), jamais plus large. Les outils de l'assistant, eux, ne
rendent que la structure (`assistant_tools.py`) : ce qu'ils disent peut partir vers un modèle distant.
"""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import zipfile

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST

from .view import from_dict, plot

logger = logging.getLogger(__name__)

#: Tranches au plus : un écran très large ; au-delà, un tracé ne montre rien de plus.
MAX_BUCKETS = 4000
#: Flux au plus sur un graphe : chacun est une lecture de la base.
MAX_TRACKS = 8
#: Le temps qu'une fenêtre déjà lue se rend sans relire la base (revenir à la vue entière coûte 3,4 s sur
#: un signal de deux millions d'échantillons). Court : des mesures n'ont pas à rester en mémoire commune.
KEPT_S = 600


def formats(request):
    """La page des formats de données (2026-12-29, `ROADMAP §32.8`) : les trois registres du monde Data sur une
    page. Sans décorateur, comme toute page de registre : c'est le middleware qui la garde (`registries`)."""
    from wama.common.registries import REGISTRIES, synchronize
    from wama.common.services.registry_pages import entries_context
    from wama.common.utils.volet import volet

    from .formats import DATABASE, EXPORT, FLAT, IN_SERVICE, READ, TO_WRITE, WRITE, entries
    from .relay_kits import KITS
    shown = (('data_readers', 'lecteurs'), ('data_containers', 'bases écrites'), ('data_export_formats', "formats d'export"))
    for key, _label in shown:
        synchronize(key)                       # avant de lire : le bouton d'un autre processus a pu recharger

    def told(r):
        """Ce que WAMA fait du format, à la lecture et à l'écriture, en mots."""
        reader, container, export = r['reader'], r['container'], r['export']
        reading = ['non'] if not reader else ['branché sans copie' if reader['database'] else 'importé'] + [
            word for key, word in (('traced_by_window', 'tracé sans tout relire'), ('counted', 'contenu relevé en tâche de fond')) if reader.get(key)]
        writing = ['base complète'] * bool(container) + (
            ['table exportée' if export['writable'] else 'export prévu, pas encore écrit'] if export else [])
        return [('Lecture', [(word, '') for word in reading]), ('Écriture', [(word, '') for word in writing or ['non']])]
    rows = [{'id': r['extension'], 'name': r['extension'], 'text': r['description'], 'lines': told(r),
             'badges': [(r['state'], 'green' if r['state'] == IN_SERVICE else 'ochre')], 'meta': f"{r['nature']} · {' · '.join(r['uses'])}",
             'search': ' '.join(filter(None, (r['reader'] and r['reader'].get('format'), *(
                 r[part] and r[part].get('description') for part in ('reader', 'container', 'export'))))),
             'facets': {'usage': r['uses'], 'nature': r['nature'], 'etat': r['state']}, 'sorts': {'uses': len(r['uses'])}}
            for r in entries().values()]
    return render(request, 'wama_data/formats.html', {
        **entries_context(rows, facets=(
            ('usage', 'Sert à', 'Tout', (READ, WRITE, EXPORT)), ('nature', 'Nature', 'Toutes', (DATABASE, FLAT)),
            ('etat', 'État', 'Tous', (IN_SERVICE, TO_WRITE))),
            sorts=(('uses:desc', "Le plus d'usages"),), placeholder='Rechercher (extension, logiciel, usage…)'),
        'volet': volet(medias=False, actions=False), 'kits': KITS,
        'address': request.build_absolute_uri('/').rstrip('/'),
        'registries': [{'key': key, 'label': label, 'count': REGISTRIES[key].count()} for key, label in shown],
    })


@login_required
@require_POST
def relay_kit(request, software):
    """Les fichiers à copier sur un poste d'acquisition (`relay_kits.KITS`), en une archive à SA clé : un poste naît ici, donc un
    envoi de formulaire et non un lien."""
    from wama.common.services import sending_computers

    from .relay_kits import KITS, archive
    if software not in KITS:
        raise Http404
    _computer, key = sending_computers.issue(request.user, (request.POST.get('name') or '').strip() or KITS[software].label, software)
    packed = archive(KITS[software], request.build_absolute_uri('/').rstrip('/'), key)
    return FileResponse(packed, as_attachment=True, filename=f'wama-relais-{software}.zip')


@login_required
@require_POST
def lsl(request):
    """`{address}` : ce qui s'y diffuse. `{address, streams: [nom]}` : WAMA commence à l'écouter (`lsl_direct`)."""
    from . import lsl_direct
    try:
        asked = json.loads(request.body or '{}')
        if not asked.get('streams'):
            return JsonResponse(lsl_direct.streams_at(asked.get('address')))
        return JsonResponse({'computer': lsl_direct.listen(request.user, asked.get('address'), asked['streams'])})
    except lsl_direct.Unreachable as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    except (ValueError, AttributeError, TypeError):
        return JsonResponse({'error': 'Demande illisible.'}, status=400)


@login_required
@require_GET
def window(request):
    """`GET ?path=<fichier>&view=<déclaration JSON>` → `view.plot` : les courbes d'une fenêtre."""
    try:
        view = from_dict(json.loads(request.GET.get('view') or '{}'))
    except (ValueError, TypeError, AttributeError) as exc:
        return JsonResponse({'error': f"Vue illisible : {exc}"}, status=400)
    if view.window.buckets > MAX_BUCKETS or len(view.tracks) > MAX_TRACKS:
        return JsonResponse({'error': f"Trop à tracer : {MAX_TRACKS} flux et {MAX_BUCKETS} tranches au plus."},
                            status=400)
    from wama.tool_api import _resolve_user_path
    path, refused = _resolve_user_path(request.user, request.GET.get('path') or '')
    if refused:
        return JsonResponse(refused, status=404)
    try:
        state = path.stat()
        # Le fichier et son état entrent dans la clé : une base réécrite se relit.
        key = 'wama_data:window:' + hashlib.sha256(json.dumps(
            [str(path), state.st_mtime_ns, state.st_size, view.to_dict()], sort_keys=True).encode()).hexdigest()
        shown = cache.get(key)
        if shown is None:
            shown = plot(view, path)
            cache.set(key, shown, KEPT_S)
    except ValueError as exc:                          # flux inconnu, colonne absente, format qui refuse
        return JsonResponse({'error': str(exc)}, status=400)
    except (OSError, sqlite3.Error, zipfile.BadZipFile) as exc:      # un .xlsx est une archive
        logger.warning('[wama_data] fenêtre de %s illisible : %s', path, exc)
        return JsonResponse({'error': f"« {path.name} » est illisible ({type(exc).__name__})."}, status=422)
    return JsonResponse(shown)
