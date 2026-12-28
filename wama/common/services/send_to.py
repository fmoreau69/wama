"""ENVOYER VERS — la sortie d'une card devient l'entrée d'une autre app.

Cadré avec Fabien le 2026-09-08 : « la sortie qu'on envoie en entrée d'une autre app, dans l'idée
de faire du chaînage progressif, sans forcément devoir passer par le studio ». Oui — et les trois
pièces existaient déjà, séparément :

  * la SORTIE      : clé canonique `result_file` (+ `result_files`) du schéma de détail
                     (`detail_registry`), déclarée par chaque app ;
  * les DESTINATIONS : registre `IMPORTERS` du gestionnaire de fichiers, qui EST le dispatch ET
                     la source de son menu ;
  * la RÉCEPTION   : l'endpoint `filemanager:api_import`, critère de grille `filemanager_import`
                     **10/10**, tenu par le scénario nocturne `<app>.send_to`.

CE MODULE NE FAIT QUE LES RELIER. Il ne réimplémente NI l'import NI ses gardes : c'est le client
qui POSTe sur l'endpoint existant, lequel revalide `is_path_allowed` et l'accès à l'app. Écrire
un second chemin d'import aurait été la duplication que ce dépôt combat — et la garde de chemin,
recopiée, aurait divergé.

⚠ LA LEÇON DU GESTE 14 EST LE CŒUR DE CE MODULE. Le menu « Envoyer vers… » du gestionnaire de
fichiers a offert pendant des semaines trois apps que le serveur REFUSAIT, avec un critère de
grille vert au-dessus. On ne LISTE donc jamais des apps : on les DÉRIVE de trois conditions qui
doivent toutes tenir — un importeur existe, l'extension est déclarée acceptée, et l'utilisateur a
accès à l'app. Ce qu'on n'offre pas ne peut pas décevoir.
"""
from pathlib import PurePosixPath
from urllib.parse import unquote

#: Candidats relus par élément quand une requête en rend plusieurs (un même nom de fichier
#: peut apparaître dans le JSON de N générations) — borne, jamais un balayage de la table.
_CANDIDATS_MAX = 20


def sorties_de(surface: str, instance) -> list:
    """Chemins RELATIFS à `media/` des sorties DÉCLARÉES de cet élément.

    On passe par l'adapter de détail — le même que l'endpoint `unified_detail` — et non par un
    nom de champ : les apps à spec déclarent `result_file`, celles à adapter code ne déclarent
    que leur sortie CANONIQUE. L'adapter est donc le seul accesseur qui les couvre toutes, et
    c'est déjà celui que l'inspecteur consomme.

    ⚠ Il rend des URL (`/media/…`) ; l'endpoint d'import attend des chemins relatifs à
    `MEDIA_ROOT`. On retire donc `MEDIA_URL`, on DÉCODE (l'URL d'un `FieldFile` est percent-encodée :
    « Zoé Martin.glb » n'était trouvé par aucune app, 2026-12-26), et on ÉCARTE ce qui n'en relève pas (une sortie
    servie par une autre route ne serait pas importable, et un chemin fabriqué à la main
    tomberait de toute façon sur `is_path_allowed`).

    `result_files` (collection) est inclus : l'imager rend N images pour une génération, et
    l'endpoint d'import accepte déjà une LISTE de chemins. Le chaînage porte donc tout le
    résultat, pas son premier fichier.
    """
    from urllib.parse import unquote

    from django.conf import settings
    from wama.common.utils.detail_registry import DetailRegistry

    entree = DetailRegistry.get(surface)
    if not entree or not entree.get('adapter'):
        return []
    try:
        detail = entree['adapter'](instance) or {}
    except Exception:
        return []

    prefixe = (settings.MEDIA_URL or '/media/')
    brutes = []
    if detail.get('result_file'):
        brutes.append(detail['result_file'])
    brutes.extend(detail.get('result_files') or [])

    chemins, vus = [], set()
    for url in brutes:
        url = str(url).split('?')[0]
        if not url.startswith(prefixe):
            continue
        rel = unquote(url[len(prefixe):]).lstrip('/')
        if not rel or rel in vus:
            continue
        vus.add(rel)
        chemins.append(rel)
    return chemins


def result_paths(surface: str, instance) -> list:
    """Les sorties DÉCLARÉES de cet élément (`sorties_de`), en chemins ABSOLUS de fichiers présents
    sur le disque — la lecture de l'écrivain de ZIP (`batch_views.ResultArchive`) et du fichier
    combiné d'un lot (`export_formats.result_pages`, 2026-11-10), qui la recopiait."""
    import os
    from pathlib import Path

    from django.conf import settings

    from wama.common.utils.request_memo import file_exists
    root = Path(settings.MEDIA_ROOT)
    return [p for p in (root / rel for rel in sorties_de(surface, instance)) if file_exists(p, os.path.isfile)]


def batch_outputs(surface: str, batch, viewer=None) -> tuple:
    """Les sorties DÉCLARÉES de tous les éléments d'un LOT — `(chemins, éléments, sans_sortie)`.

    « Envoyer le lot vers… » (2026-10-14, demande de Fabien : « envoyer un batch d'une app à une
    autre comme on le fait déjà pour une card fille ou unitaire »). Rien de neuf : les éléments
    viennent de `batch_elements` (dans l'ORDRE DES LIGNES — l'ordre d'arrivée chez la
    destination, que l'import conserve), et la sortie de chacun de `sorties_de`, l'accesseur de
    la card. Un lot est donc exactement la somme de ses cards.

    Un élément sans résultat (pas encore traité, en échec) ne part pas ; il est COMPTÉ, pour que
    le menu le dise au lieu d'envoyer en silence moins que le lot. Un chemin commun à deux
    éléments ne part qu'une fois.

    `viewer` : le compte qui envoie. Un lot REÇU (`WAMA_COLLABORATION §3bis`, mode lecture :
    « envoyer vers une autre app ») n'envoie que les éléments que ce compte VOIT — la règle qui
    les LISTE (`scoping.listable_by`), jamais une seconde.
    """
    from wama.common.utils.batch_common import batch_elements
    from wama.common.utils.preview_registry import PreviewRegistry

    model = PreviewRegistry.get_model(surface)
    elements = list(batch_elements(batch, model))
    if viewer is not None and elements:
        from wama.common.utils.scoping import listable_by
        seen_ids = set(listable_by(model._default_manager.filter(
            pk__in=[e.pk for e in elements]), viewer).values_list('pk', flat=True))
        elements = [e for e in elements if e.pk in seen_ids]
    paths, seen, without_output = [], set(), 0
    for element in elements:
        outputs = sorties_de(surface, element)
        if not outputs:
            without_output += 1
        for path in outputs:
            if path not in seen:
                seen.add(path)
                paths.append(path)
    return paths, len(elements), without_output


# ── Les cards LATE-BINDING (2026-11-03) ─────────────────────────────────────────────────────
#
# Le transcriber, le describer et le reader gardent un TEXTE ; le fichier n'existe qu'une fois
# rendu dans le format choisi au ⬇ (`export_formats`, `WAMA_APP_CONVENTIONS §6.4`). Leur card n'a
# donc pas de sortie déclarée, et « Envoyer vers » ne trouvait rien à envoyer (Fabien : « tant que
# le choix n'est pas fait, le fichier n'existe pas »). Le menu propose alors les FORMATS, comme le
# geste « ranger en médiathèque » ; le format choisi est rendu par le MÊME rendu que le ⬇, rangé
# dans les sorties de l'app de l'expéditeur, puis envoyé par l'import de toujours — un PDF ou un
# DOCX garde la mise en forme, un TXT le texte brut.


def rendered_formats(surface: str, instance) -> list:
    """`[{format, label, icon}]` — les formats que cette card late-binding sait RENDRE, dans
    l'ordre du ⬇ ; vide pour une app early-binding ou une card sans résultat (`result_text`)."""
    from wama.common.utils.detail_registry import DetailRegistry
    from wama.common.utils.export_formats import (available_formats, entries_for_app,
                                                  export_builder_for, is_late_binding)

    if not is_late_binding(surface) or export_builder_for(surface) is None:
        return []
    entree = DetailRegistry.get(surface)
    try:
        detail = (entree['adapter'](instance) if entree and entree.get('adapter') else None) or {}
    except Exception:
        return []
    if not detail.get('result_text'):
        return []
    return [{'format': e['value'], 'label': str(e['label']), 'icon': e['icon']}
            for e in entries_for_app(surface, available_formats(surface, instance))]


def format_destinations(user, formats) -> list:
    """Chaque format, avec les apps qui reçoivent son extension (`destinations` : les trois
    conditions de toujours) ; un format que personne ne prend n'est pas offert. Une app qui reçoit
    par DÉSIGNATION prend tout format : le fichier rendu naît dans l'arbre de ce compte
    (`render_for_sending`), donc il passera la règle de la désignation."""
    offered = []
    receivers = [_destination(app, {}, designate=True) for app in designation_receivers(user)]
    for entry in formats:
        dests = [d for d in destinations(user, [f'rendu.{entry["format"]}'])
                 if not d.get('designate')] + receivers
        if dests:
            offered.append({**entry, 'destinations': [{k: v for k, v in d.items() if k != 'acceptes'}
                                                      for d in dests]})
    return offered


def render_for_sending(surface: str, elements, formats, user) -> list:
    """Rend chaque format de chaque élément, et range le fichier dans les sorties de l'app de
    `user` (`users/<uid>/<app>/output/`, nom du ⬇) — l'import le POINTE ensuite, sans copie.
    Le même rendu, octet pour octet, reprend le même fichier ; un rendu qui a changé (texte
    corrigé depuis) en prend un nouveau, pour ne jamais modifier sous elle l'entrée d'une card déjà
    servie. Un élément qui ne rend pas un format est sauté. Le fichier rendu dit sa card (la FILIATION :
    aucune colonne ne le porte), et la card qui le reçoit la nomme. Rend les chemins relatifs à `media/`."""
    from wama.common.models import LineageLink
    from wama.common.services import lineage
    from wama.common.services.process_runs import safely
    from wama.common.utils.export_formats import export_builder_for, rendered_stem
    from wama.common.utils.media_paths import (get_app_media_path, get_relative_media_path,
                                               get_unique_filename)

    render = export_builder_for(surface)
    if render is None:
        return []
    folder = get_app_media_path(surface, user.id, 'output')
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for element in elements:
        stem = rendered_stem(surface, element)
        for fmt in formats:
            built = render(element, fmt)
            if not built:
                continue
            ext, data = built
            name = f'{stem}.{ext}'
            if (folder / name).exists() and (folder / name).read_bytes() != data:
                name = get_unique_filename(folder, name)
            if not (folder / name).exists():
                (folder / name).write_bytes(data)
            paths.append(get_relative_media_path(surface, user.id, 'output', name))
            safely(lineage.record, None, relation=LineageLink.RELATION_OUTPUT, source=element,
                   derived_path=paths[-1], gesture='send_to.render', user=user)
    return paths


def _requete_candidats(model, chemin: str):
    """La requête qui SÉLECTIONNE les candidats sans connaître l'app : un `FileField` égal au
    chemin (9 apps sur 10 rangent leur sortie ainsi), ou un `JSONField` qui CONTIENT le nom du
    fichier (l'imager garde ses images en JSON, sous forme de chemins absolus). `None` si le
    modèle ne porte aucun des deux — il n'a alors pas de sortie fichier à retrouver."""
    from django.db.models import FileField, JSONField, Q

    nom = PurePosixPath(chemin).name
    q = None
    for f in model._meta.get_fields():
        if isinstance(f, FileField):
            clause = Q(**{f.name: chemin})
        elif isinstance(f, JSONField) and nom:
            clause = Q(**{f'{f.name}__icontains': nom})
        else:
            continue
        q = clause if q is None else (q | clause)
    return q


def item_for_output_path(user, chemin: str, *, visible: bool = False, carried: bool = False):
    """L'élément dont `chemin` (relatif à `media/`) est une SORTIE déclarée — `(surface,
    instance)`, ou `(None, None)`.

    L'INVERSE de `sorties_de`, pour l'arbre de fichiers (2026-09-18, demande de Fabien : les
    gestes du menu « … » — partager, ranger en médiathèque, ajouter au RAG — sur un fichier de
    l'arbre). Ces gestes sont définis sur un ÉLÉMENT, jamais sur un chemin : un fichier de
    l'arbre ne les obtient donc qu'en remontant à l'élément qui l'a produit, et c'est alors
    EXACTEMENT le menu de sa card qui s'ouvre — mêmes endpoints, mêmes refus.

    Deux temps, et c'est le second qui fait foi :
      ① CANDIDATS par requête (`_requete_candidats`), sans connaissance d'app ;
      ② CONFIRMATION par `sorties_de` — l'adapter de détail, la seule source qui dise ce qu'un
         élément DÉCLARE comme sortie. Un fichier qui n'est qu'une ENTRÉE d'élément (même
         référencé par un `FileField`) n'est pas rendu : partager « ce fichier » ouvrirait alors
         le partage d'un élément dont il n'est pas le résultat.

    ⚠ Périmètre de l'UTILISATEUR : on ne cherche que parmi SES éléments (un modèle sans champ
    `user` est ignoré — il n'a pas de propriétaire à qui offrir le geste). Un chemin étranger
    rend donc `(None, None)`, comme `api_partage` rend 404 et non 403.
    `visible=True` (2026-10-16) : parmi les éléments que l'utilisateur VOIT (`listable_by` —
    les siens et ceux qu'on lui partage). C'est la question de la LECTURE d'un fichier
    (`media_paths.readable_by`) : la sortie d'une card reçue s'envoie vers une autre app
    (`WAMA_COLLABORATION §3bis`, mode lecture) ; les gestes de l'arbre restent sur les siens.
    `carried=True` (2026-11-08, « oui pour les entrées partagées » de Fabien) : un fichier que
    l'élément PORTE dans un de ses champs fichier — son entrée — compte comme sa sortie. C'est la
    question de la LECTURE seule (`readable_by`) ; les gestes de l'arbre n'en usent pas, ils
    restent sur les sorties. Le champ JSON n'y entre pas : sa requête ne compare que le NOM du
    fichier, la confirmation reste celle de `sorties_de`.
    ⚠ Une surface n'est rendue que si les DEUX registres la connaissent (détail ET preview) :
    ce sont les coordonnées qu'une card porte (`data-preview-url`), celles que partage,
    médiathèque et RAG consomment.
    """
    from wama.common.services.fork_review import consultable_among
    from wama.common.utils.detail_registry import DetailRegistry
    from wama.common.utils.preview_registry import PreviewRegistry

    chemin = (chemin or '').replace('\\', '/').lstrip('/')
    if not chemin or user is None or not getattr(user, 'is_authenticated', False):
        return None, None

    for surface in DetailRegistry.registered_apps():
        entree = DetailRegistry.get(surface) or {}
        model = entree.get('model')
        if model is None or PreviewRegistry.get_model(surface) is not model:
            continue
        try:
            model._meta.get_field('user')
        except Exception:
            continue
        q = _requete_candidats(model, chemin)
        if q is None:
            continue
        try:
            if visible:
                from wama.common.utils.scoping import listable_by
                found = listable_by(model._default_manager.filter(q), user)
            else:
                found = model._default_manager.filter(q, user=user)
            candidats = list(found.order_by('-pk')[:_CANDIDATS_MAX])
            if visible:             # la version d'un autre, qu'aucune liste ne montre
                candidats += consultable_among(user, model._default_manager.filter(q), _CANDIDATS_MAX)
        except Exception:
            continue
        for instance in candidats:
            if chemin in sorties_de(surface, instance):
                return surface, instance
            if carried and chemin in _carried_files(instance):
                return surface, instance
    return None, None


def _carried_files(instance) -> set:
    """Les chemins (relatifs à `media/`) que l'élément porte dans ses champs fichier."""
    from django.db.models import FileField
    return {str(getattr(getattr(instance, f.name, None), 'name', '') or '')
            for f in instance._meta.get_fields() if isinstance(f, FileField)} - {''}


def _apps_receveuses(user):
    """`(app, spec)` des apps que CET utilisateur peut remplir : ① un IMPORTEUR existe
    (`importer_for` — il couvre aussi le bac à sable : une jumelle dérive celui de sa source, une
    app née d'un manifeste son outil de création) et ③ il a ACCÈS à l'app (`accessible`) — le menu ne va jamais un cran plus loin que le
    portier de la page. La condition ② (extensions) dépend de ce qu'on envoie : aux appelants."""
    from wama.accounts.permissions import accessible
    from wama.common.app_registry import APP_CATALOG
    from wama.filemanager.views import importer_for, receivable_apps

    for app in receivable_apps(user):
        if importer_for(app) is None:
            continue
        if not accessible(user, 'app', app):
            continue
        yield app, (APP_CATALOG.get(app) or {})


def attaching_apps(user, paths) -> list:
    """`[(app, chemins)]` des apps qui ne CRÉENT rien d'un fichier seul mais dont la card d'entrée le
    PREND (2026-12-26) : un personnage 3D attend un son avant d'être une vidéo, une mélodie une consigne.
    Déduit, jamais listé : aucun importeur (`importer_for`), l'extension déclarée (`accepts_file`), un port
    de la card pour cette nature (`file_ports_for`), et l'accès à la page. La page de l'app s'ouvre alors
    avec le fichier JOINT à ce port (`WamaImport`) : rien n'est copié, rien n'est créé, l'utilisateur
    complète et ajoute. ⏳ Il faut un fichier qui EXISTE : une card qui rend le sien à la demande
    (`format_destinations`) et un dossier ne proposent pas encore ces apps."""
    from wama.accounts.permissions import accessible
    from wama.common.app_registry import APP_CATALOG, accepts_file, category_of_path, file_ports_for
    from wama.filemanager.views import importer_for
    found = []
    for app, spec in APP_CATALOG.items():
        taken = [p for p in paths if spec.get('url_name') and accepts_file(app, p)]
        if not taken or importer_for(app) is not None or not accessible(user, 'app', app):
            continue
        taken = [p for p in taken if file_ports_for(app, category_of_path(p))]
        if taken:
            found.append((app, taken))
    return found


def _attaching(user, paths, partial: bool) -> list:
    """Les destinations de `attaching_apps`, à la règle de `destinations` (tout, ou une partie annoncée).
    `attach` : l'adresse de la page et les fichiers, leur type compris — le navigateur ne le devine pas
    d'un chemin, et un port audio se reconnaît à lui."""
    from django.urls import NoReverseMatch, reverse
    from wama.common.app_registry import APP_CATALOG
    from wama.common.utils.mime_utils import guess_mime_type
    found = []
    for app, taken in attaching_apps(user, [p for p in paths if designable(user, p)]):
        if not partial and len(taken) < len(paths):
            continue
        spec = APP_CATALOG[app]
        try:
            url = reverse(spec['url_name'])
        except NoReverseMatch:
            continue
        files = [{'path': p, 'name': PurePosixPath(p).name, 'type': guess_mime_type(p) or ''} for p in taken]
        found.append(_destination(app, spec, acceptes=taken, attach={'url': url, 'files': files}))
    return found


def designation_receivers(user) -> list:
    """Les apps SANS PAGE qui reçoivent des fichiers DÉSIGNÉS (`register_pageless_tool(
    receives_designations=True)` — l'assistant) et que CE compte ouvre (`accessible`, le portier de
    toujours). Rien n'y est importé ni créé : la page livre les chemins à la cible que l'app
    déclare (`data-fm-designate="<app>"`, l'événement du glisser depuis l'arbre). Aucune app n'est
    nommée ici (2026-11-17)."""
    from wama.accounts.permissions import accessible
    from wama.common.app_registry import pageless_tools
    return [tool['app'] for tool in pageless_tools()
            if tool.get('receives_designations') and accessible(user, 'app', tool['app'])]


def designable(user, path) -> bool:
    """Ce chemin passe-t-il LA règle d'une désignation (`media_paths.check_designation` :
    confinement, existence, lisible par ce compte — son arbre, un dossier connecté, un asset ou
    une card qu'on lui partage) ? La garde du tour qui reçoit les fichiers confiés à l'assistant
    (`views._turn_message`) est la même : on n'offre pas ce que la réception jetterait."""
    from wama.common.utils.media_paths import InputRefused, check_designation
    try:
        check_designation(path, user)
    except (InputRefused, ValueError):
        return False
    return True


def _receiving(user, paths, partial: bool) -> list:
    """Les destinations par DÉSIGNATION pour ces chemins — la règle de `destinations` (tout, ou
    une partie annoncée), la porte étant celle de la désignation au lieu des extensions."""
    found = []
    for app in designation_receivers(user):
        accepted = [p for p in paths if designable(user, p)]
        if not accepted or (not partial and len(accepted) < len(paths)):
            continue
        found.append(_destination(app, {}, acceptes=accepted, designate=True))
    return found


def _destination(app, spec, **extra) -> dict:
    """Ce que le menu affiche d'une app : son nom et son icône, lus de son identité commune
    (`app_registry.app_identity`). `spec` (son entrée de catalogue) ne sert qu'aux extensions."""
    from wama.common.app_registry import app_identity
    identity = app_identity(app)
    return {'app': app, 'libelle': identity['label'], 'icone': identity['icon'] or 'fas fa-cube',
            **extra}


def destinations(user, chemins, partiel: bool = False) -> list:
    """Apps qui savent RECEVOIR ces fichiers. Trois conditions, toutes nécessaires.

    ① un IMPORTEUR existe et ③ l'utilisateur a ACCÈS à l'app (`_apps_receveuses`) ;
    ② l'extension est DÉCLARÉE acceptée (`APP_CATALOG.input_extensions`) — la même source que
       la validation de dossier de l'import.

    Chaque destination porte `acceptes` : les chemins qu'elle prend.
    `partiel=False` (une SORTIE de card) : une app n'est offerte que si elle prend TOUT — un envoi
    partiel silencieux ferait croire le résultat entier transmis. `partiel=True` (une SÉLECTION
    de l'arbre de fichiers, 2026-09-14) : une app qui en prend une partie est offerte, et le menu
    DIT combien — un envoi partiel ANNONCÉ n'est plus silencieux.

    S'y ajoutent les apps dont la card d'entrée prend le fichier sans pouvoir en créer un élément
    (`attaching_apps`, 2026-12-26) : `attach`, la page de l'app s'ouvre avec le fichier joint.

    Viennent ensuite les apps qui reçoivent par DÉSIGNATION (`designation_receivers`, 2026-11-17 —
    l'assistant) : `designate: true`, la page leur livre les chemins au lieu de les importer.

    Rien n'est offert pour une extension qu'aucune app ne prend : la liste vide est une réponse,
    et l'UI doit la dire au lieu d'ouvrir un sous-menu creux.
    """
    avec_extension = [c for c in (chemins or []) if c and PurePosixPath(c).suffix]
    if not avec_extension:
        return []

    sortie = []
    for app, spec in _apps_receveuses(user):
        acceptees = {e.lower() if e.startswith('.') else '.' + e.lower()
                     for e in (spec.get('input_extensions') or ())}
        acceptes = [c for c in avec_extension if PurePosixPath(c).suffix.lower() in acceptees]
        if not acceptes:
            continue
        if not partiel and len(acceptes) < len(avec_extension):
            continue
        sortie.append(_destination(app, spec, acceptes=acceptes))
    return sortie + _attaching(user, avec_extension, partiel) + _receiving(user, avec_extension, partiel)


def destinations_dossier(user, folder: str = '') -> list:
    """Apps qui savent recevoir un DOSSIER entier : importeur + accès (`_apps_receveuses`).

    L'extension d'un fichier précis ne se juge PAS ici : l'import étend le dossier et filtre par
    `input_extensions` côté serveur, puis DIT « aucun fichier compatible ». Parcourir récursivement
    un dossier — un montage réseau, parfois — pour construire un menu coûterait plus que le geste.

    ⚠ Mais une app qui ne DÉCLARE aucune extension n'est pas offerte : son import ne retiendrait
    jamais rien. Mesuré à la sonde du 2026-09-14 — `cam_analyzer` et `face_analyzer` (importeur,
    aucune `input_extensions`) apparaissaient au sous-menu, sous leur nom brut.

    `folder` (2026-11-17) : une app qui reçoit par DÉSIGNATION reçoit le dossier lui-même, s'il
    passe la règle de la désignation — l'assistant le liste alors (`list_user_files`).
    """
    return ([_destination(app, spec) for app, spec in _apps_receveuses(user)
             if spec.get('input_extensions')]
            + (_receiving(user, [folder], False) if folder else []))
