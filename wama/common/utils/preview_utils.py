"""
WAMA Common - Preview Utilities

Unified preview functionality for all WAMA applications.
Uses the PreviewRegistry to handle different model types.
"""

import os
import mimetypes
import logging

from django.http import Http404, HttpResponseForbidden, HttpResponseNotFound, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils.encoding import iri_to_uri
from django.views.decorators.http import require_POST
from django.contrib.auth.models import User

from .preview_registry import PreviewRegistry

logger = logging.getLogger(__name__)


def get_or_create_anonymous_user():
    """Get or create the anonymous user."""
    user, _ = User.objects.get_or_create(
        username='anonymous',
        defaults={'is_active': True}
    )
    return user


def _mime_category(mime):
    return (mime or '').split('/')[0]


#: Documents sans rendu natif dans le navigateur : leur TEXTE est extrait côté serveur et servi
#: en `content`. Seul l'aperçu du filemanager le savait jusqu'au 2026-10-12 — une card dont
#: l'entrée était un .docx (synthesizer, describer) n'offrait qu'un lien de téléchargement.
OFFICE_TEXT_EXTENSIONS = ('.docx', '.odt', '.rtf')
TEXT_PREVIEW_MAX_CHARS = 10000


def file_face(url, path=None, name=None):
    """Payload d'aperçu d'UN fichier : `{name, url, mime_type}`, plus `content` (le texte
    extrait) pour un document bureautique. LA fabrique de toute face fichier — l'Entrée et la
    Sortie d'une card, et l'aperçu du filemanager (2026-10-12 : chacun avait sa copie, et seul
    le filemanager extrayait le texte).

    Un texte se sert TOUJOURS sous la clé `content`, la seule que lisent le volet et la modale
    (`media-preview.js`). `url` est rendue telle quelle (l'appelant la fait absolue) ; `path`,
    le fichier sur disque, est déduit de l'URL de MEDIA quand l'appelant ne le donne pas."""
    from urllib.parse import unquote

    from .mime_utils import guess_mime_type
    clean = str(url or '').split('?')[0]
    name = name or os.path.basename(unquote(clean)) or 'fichier'
    data = {'name': name, 'url': url,
            'mime_type': guess_mime_type(name) or 'application/octet-stream'}
    if os.path.splitext(name)[1].lower() not in OFFICE_TEXT_EXTENSIONS:
        return _by_content(data)
    path = path or _local_media_path(url)
    if not path:
        return data
    try:
        from .document_text import read_text
        text = read_text(str(path))
    except Exception as exc:
        # Le fichier reste téléchargeable : un aperçu ne casse pas pour un extracteur.
        logger.warning(f"Aperçu : texte non extrait de {name} : {exc}")
        return data
    if len(text) > TEXT_PREVIEW_MAX_CHARS:
        text = text[:TEXT_PREVIEW_MAX_CHARS] + '\n\n... [Contenu tronqué]'
    data.update(mime_type='text/plain', content=text)
    return data


def _detail_of(app_name, instance):
    """Le detail canonique de l'élément (`build_detail`, INSPECTOR_DETAIL_FIELDS.md), ou None
    si l'app n'en déclare pas. LA déclaration de ce qu'est son entrée et sa sortie."""
    from .detail_registry import DetailRegistry
    entry = DetailRegistry.get(app_name)
    adapter = entry.get('adapter') if entry else None
    return (adapter(instance) or {}) if adapter else None


def _output_preview_data(app_name, instance, request):
    """Payload preview du RÉSULTAT, dérivé des clés CANONIQUES du detail (`result_file`
    de build_detail — INSPECTOR_DETAIL_FIELDS.md). Zéro code par app : si l'app a un
    adapter detail avec un résultat, la preview de sortie existe. None sinon."""
    try:
        d = _detail_of(app_name, instance)
        if d is None:
            return None
        from .mime_utils import guess_mime_type as _mime
        # Sortie MULTIPLE (2026-08-22) : si l'app déclare la clé canonique `result_files`, la
        # face Sortie sert la COLLECTION — le rendu commun en fait une grille. Le représentant
        # `result_file` reste servi en `url` : un consommateur qui ne connaît pas `files`
        # (studio, modale, anciens appels) continue d'afficher exactement ce qu'il affichait.
        multi = (d or {}).get('result_files')
        if multi and len(multi) > 1:
            repr_url = (d or {}).get('result_file') or multi[0]
            propre = repr_url.split('?')[0]
            return {
                'name': f'{len(multi)} fichiers',
                'url': request.build_absolute_uri(repr_url),
                'mime_type': _mime(propre) or 'application/octet-stream',
                'files': [{'name': os.path.basename(u.split('?')[0]),
                           'url': request.build_absolute_uri(u),
                           'mime_type': _mime(u.split('?')[0]) or 'application/octet-stream'}
                          for u in multi],
            }
        url = (d or {}).get('result_file')
        if not url:
            # Sortie TEXTE (transcriber/describer/reader…) : servir `result_text` inline —
            # SYMÉTRIQUE de l'entrée-prompt. `build_detail` expose déjà cette clé canonique.
            # → la face Sortie existe pour les apps sans fichier de résultat (toggle visible).
            txt = (d or {}).get('result_text')
            if txt:
                return {'name': 'Sortie', 'mime_type': 'text/plain', 'content': str(txt).strip()}
            return None
        return _media_face(url, request)
    except Exception:
        return None


def _media_face(url, request):
    """Face d'un fichier de MEDIA désigné par le detail : absolue, versionnée (`?v=<mtime>`)."""
    return file_face(request.build_absolute_uri(_versioned(url)), path=_local_media_path(url))


def _versioned(url):
    """`url?v=<mtime>` pour un fichier de MEDIA sans requête (2026-09-27).

    Une card relancée RÉÉCRIT sa sortie sous le même nom (anonymizer : un nom par card, pour
    que relancer remplace au lieu d'accumuler) : même URL, donc le navigateur réaffichait
    l'image de son cache — le nouveau réglage semblait sans effet. La date du fichier change
    à chaque écriture, l'URL avec elle. Toute autre URL passe telle quelle.
    """
    from django.conf import settings
    media_url = settings.MEDIA_URL or '/media/'
    if '?' in url or not url.startswith(media_url):
        return url
    from urllib.parse import unquote
    path = _media_abs(unquote(url[len(media_url):]))
    try:
        return f'{url}?v={int(os.path.getmtime(path))}'
    except OSError:
        return url


#: Au-delà de ce poids, le lecteur commun ne décode pas l'audio pour en dessiner l'onde
#: (`wama-audio-player.js`, MAX_DECODE_BYTES — même valeur) : il n'affichait qu'une ligne de temps.
CLIENT_DECODE_LIMIT_BYTES = 30 * 1024 * 1024


def _media_rel(url):
    """Chemin RELATIF à MEDIA_ROOT d'une URL de MEDIA (absolue ou non, `?v=` toléré), ou None."""
    from urllib.parse import unquote, urlparse
    from django.conf import settings
    media_url = settings.MEDIA_URL or '/media/'
    path = urlparse(str(url or '')).path
    if not path.startswith(media_url):
        return None
    return unquote(path[len(media_url):])


def _local_media_path(url):
    """Chemin disque d'une URL de MEDIA (absolue ou non, `?v=` toléré), ou None."""
    rel = _media_rel(url)
    if rel is None:
        return None
    local = _media_abs(rel)
    return local if os.path.isfile(local) else None


def _media_abs(rel):
    """Le chemin disque À LIRE d'un chemin relatif à MEDIA_ROOT — l'écriture d'`_media_rel` ; celui du
    dossier connecté pour l'entrée d'une card déposée (`light_inputs`)."""
    from wama.common.services.light_inputs import read_path
    return read_path(rel)


def _by_content(data):
    """Le type d'une face qui montre un FICHIER, jugé par ce que le fichier CONTIENT quand son
    extension dit « vidéo » (2026-12-03, card #2352 : un enregistrement du micro, `.webm` sans
    image, montré par le lecteur vidéo au lieu du lecteur commun) — `mime_utils.content_mime_type`.
    Appliqué à toute face de fichier : l'adapter d'une app n'a rien à savoir."""
    if data and str(data.get('mime_type') or '').startswith('video/'):
        path = _local_media_path(data.get('url'))
        if path:
            from .mime_utils import content_mime_type
            data['mime_type'] = content_mime_type(path, data['mime_type'])
    return data


def _add_server_peaks(data, *, poll=False):
    """PICS d'onde du SERVEUR pour un audio trop lourd pour le navigateur (2026-10-04).

    Constat de Fabien : la card YuE2 n'affichait pas son onde, les plus anciennes si. Une chanson
    de 3:52 en flottant 32 bits à 48 kHz pèse 89 Mo — au-delà de la borne de décodage du lecteur,
    qui se rabattait sur une simple ligne de temps ; les sorties de 30 s (5 Mo) passaient.
    Le front DESSINAIT déjà des pics fournis (`wama-inspector.js`, `setPeaks`) : seule la face
    « pendant » en publiait. Additif : un petit fichier reste décodé par le navigateur.

    JAMAIS calculés dans la requête (2026-12-03, Fabien : « quand je clique sur l'onglet entrée, le
    temps de chargement est très long, d'autant plus pour un audio long ») : ffmpeg y décodait tout
    le fichier, 24 s pour 93 Mo et 34 s pour 129 Mo, et son résultat expirait au bout d'un jour. Ce
    sont les PICS FINS communs (`waveform.dense_peaks`), rangés à côté du média par une tâche, une
    fois par version — ramenés à la résolution de l'aperçu. Pas encore prêts : `peaks_status` le
    dit (`pending`, `failed`), la face part tout de suite et la page redemande (`poll`)."""
    if not data or data.get('peaks') or not str(data.get('mime_type') or '').startswith('audio/'):
        return
    rel = _media_rel(data.get('url'))
    if not rel or not needs_server_peaks(rel):
        return
    from .video_compat import original_of_copy
    from .waveform import preview_peaks
    state = preview_peaks(original_of_copy(rel) or rel, retry_failed=not poll)
    if state.get('peaks'):
        data['peaks'] = state['peaks']
        data.setdefault('duration', state.get('duration'))
    elif state['status'] in ('pending', 'failed'):
        data['peaks_status'] = state['status']


def needs_server_peaks(rel) -> bool:
    """Un audio de MEDIA (chemin relatif) trop lourd pour que le navigateur en dessine l'onde."""
    try:
        return os.path.getsize(_media_abs(rel)) > CLIENT_DECODE_LIMIT_BYTES
    except OSError:
        return False


def server_peaks(url: str):
    """`{peaks, duration}` de l'audio servi à `url` quand il est trop lourd pour le navigateur —
    la même règle et les mêmes pics que l'aperçu (`_add_server_peaks`), ou `{peaks_status}` tant
    qu'ils se calculent ; None sinon (petit fichier décodé par le lecteur, pas un audio). Lu par les
    SURFACES (brique `media_transport`, 2026-10-15) : une page d'édition n'a pas à refaire l'aperçu
    pour avoir l'onde."""
    from .mime_utils import guess_mime_type
    data = _by_content({'url': url, 'mime_type': guess_mime_type(url or '')})
    _add_server_peaks(data)
    return {name: data[name] for name in ('peaks', 'duration', 'peaks_status')
            if data.get(name)} or None


def _input_port_group(app_name):
    """Groupe du port d'ENTRÉE de l'app, lu par l'UNIQUE accesseur de ports `studio_node_ports`.

    Contrat de jonction avec le manifeste (WAMA_MANIFEST_SPEC §preview) : on ne lit JAMAIS
    `app_modes`/`app_registry` directement ici — uniquement `studio_node_ports(app_id)`. Quand le
    manifeste deviendra autoritaire, `studio_node_ports` en sera la projection et cette logique
    héritera sans changer. Règle : l'entrée bind sur le port de TRAVAIL, sinon le PROMPT —
    JAMAIS un port `reference` (la référence conditionne le traitement, elle n'EST pas l'entrée).
    """
    try:
        from wama.common.app_registry import studio_node_ports
        ports = studio_node_ports(app_name) or {}
    except Exception:
        return None
    groups = [p.get('group') for p in (ports.get('inputs') or [])]
    if 'travail' in groups:
        return 'travail'
    if 'prompt' in groups:
        return 'prompt'
    return None


def _work_natures(app_name) -> set:
    """Natures (`MEDIA_CATEGORIES`) qu'acceptent les ports de TRAVAIL de l'app — même accesseur
    unique. Ce qui rend la règle « jamais un port `reference` » applicable à un FICHIER : aucune
    déclaration ne relie un champ de modèle à son jeton de port (`voice_reference` ↔
    `reference_voice`), mais un fichier de travail est de la nature d'un port de travail. Mesuré
    le 2026-10-12 (relecture de l'instance de portage) : sans ce filtre, une synthèse au texte
    SAISI montrait sa voix de référence en face Entrée — sa spec la remonte en `source_file`
    pour le volet. ⚠ Limite : une référence de MÊME nature qu'un port de travail n'est pas
    distinguée ici (aucune app ne la nomme en `source_file` aujourd'hui)."""
    try:
        from wama.common.app_registry import studio_node_ports
        ports = studio_node_ports(app_name) or {}
    except Exception:
        return set()
    return {t for p in (ports.get('inputs') or []) if p.get('group') == 'travail'
            for t in (p.get('types') or [])}


#: Le nom de la face ENTRÉE d'un élément — et de la version « Entrée » d'un média lu, qui en est la
#: même lecture (`Surface.sources_of`).
INPUT_FACE = 'Entrée'


def is_work_input(app_name, name) -> bool:
    """Le fichier `name` (chemin ou URL) peut-il être l'ENTRÉE de la card ? LA règle de la face
    Entrée (`ROUTE §F3b`) : jamais sous un port `prompt` (l'entrée est la consigne), et de la
    nature d'un port de TRAVAIL quand l'app en déclare — une référence ne l'est jamais. Lue par
    la face Entrée (`_input_preview`) et par les versions d'un média lu (`Surface.sources_of`)."""
    if not name or _input_port_group(app_name) == 'prompt':
        return False
    natures = _work_natures(app_name)
    if not natures:
        return True
    from wama.common.app_registry import category_of_path
    return category_of_path(str(name).split('?')[0]) in natures


def work_input_name(app_name, instance) -> str:
    """Le fichier d'ENTRÉE de la card (relatif à MEDIA_ROOT) : la clé `source_file` de sa spec de
    détail — la déclaration que lit la face Entrée —, s'il passe `is_work_input` ; '' sinon (app à
    consigne, référence, app sans spec déclarative). 2026-10-26 : le transport du composer
    propose l'audio du cover à côté du rendu (demande de Fabien : comparer entrée et sortie)."""
    from .detail_registry import DetailRegistry, spec_value
    spec = (DetailRegistry.get(app_name) or {}).get('spec') or {}
    value = spec_value(instance, spec.get('source_file'))
    name = getattr(value, 'name', '') or ''
    return name if is_work_input(app_name, name) else ''


#: Ce que l'adaptateur du registre AJOUTE à la face Entrée, quand il décrit le même fichier.
REGISTERED_METADATA = ('duration', 'resolution', 'properties')


def _input_preview(app_name, instance, request):
    """Face ENTRÉE de la preview. La RÈGLE reste celle de la route (`ROUTE §F3b`,
    `WAMA_MANIFEST_SPEC §preview`) : l'entrée bind sur le port de TRAVAIL, sinon sur le PROMPT,
    jamais sur un port `reference` — groupe lu par l'accesseur unique (`_input_port_group`).

    Ce qui change le 2026-10-12, c'est OÙ se lit le contenu : dans les clés CANONIQUES du detail,
    SYMÉTRIQUES de la face Sortie (`result_file`/`result_text`) —
      - port `prompt` → `source_text` (la consigne), jamais un fichier : une app à consigne qui
        nomme une référence en `source_file` (jumelle writer_01) n'en fait pas son entrée ;
      - port `travail` → `source_file` S'IL est de la nature d'un port de travail
        (`_work_natures`), sinon `source_text` (le texte saisi « l'un ou l'autre » du
        synthesizer, dont la voix de RÉFÉRENCE n'est jamais l'entrée ; la consigne de l'imager
        sans image de travail).
    ⚠ Le port `travail` lisait jusque-là le `file_field` du REGISTRE d'aperçu, une seconde
    déclaration de l'entrée qui avait dérivé : composer et synthesizer y nommaient leur SORTIE
    audio (la face Entrée montrait le résultat, ou une erreur avant lui) ; le générateur l'avait
    constaté (`models_gen.declared_result_fields`) sans que l'aperçu change. Le registre garde ce
    que lui seul sait : le modèle et son propriétaire, les faces propres à l'app, et la
    durée/résolution d'un média (`REGISTERED_METADATA`, reprises si son fichier EST l'entrée).
    Une app sans detail (médiathèque) garde l'adaptateur du registre seul.
    """
    d = _detail_of(app_name, instance)
    if d is None:
        return PreviewRegistry.get_preview_data(app_name, instance, request)
    group = _input_port_group(app_name)
    url = d.get('source_file')
    if url and not is_work_input(app_name, url):
        url = None          # la consigne, ou pas de la nature d'un port de TRAVAIL : une référence (§F3b)
    if url:
        from wama.common.services.light_inputs import unreadable
        lost = unreadable(_media_rel(url))
        if lost:                # son entrée n'est plus que dans le dossier connecté, et ne s'y lit pas
            return {'name': INPUT_FACE, 'mime_type': 'text/plain', 'content': lost}
        data = _media_face(url, request)
        data.update(_registered_metadata(app_name, instance, request, url))
        return data
    if group != 'prompt':
        pending = _source_url_face(app_name, instance)
        if pending:
            return pending
    txt = str(d.get('source_text') or '').strip()
    name = 'Prompt' if group == 'prompt' else INPUT_FACE
    return {'name': name, 'mime_type': 'text/plain', 'content': txt} if txt else None


def _source_url_face(app_name, instance):
    """Face Entrée d'une card créée avec une URL dont le fichier n'est pas encore là : l'URL et
    l'état du téléchargement (`source_ingest.ingest_state`). La card disait « Aucun aperçu
    disponible » — relevé par Fabien le 2026-10-13 sur une page GitHub (Describer #1923).
    Même règle que pour un fichier (`_work_natures`) : une URL dont la nature connue n'est pas
    celle d'un port de TRAVAIL désigne une référence, qui n'est jamais l'Entrée (§F3b).
    La nature est celle de ce qui ARRIVERA : le mode que le modèle DÉCLARE (`WAMA_INGEST`,
    `source_ingest.declared_mode`) nomme celle qu'il apporte (`source_ingest.MODE_NATURES` : un
    audio tiré d'une plateforme), même d'une adresse de vidéo (2026-12-09 : une card du composer ajoutée par une URL YouTube n'avait aucun aperçu
    pendant le téléchargement — la nature « vidéo » de l'adresse n'était pas une de ses entrées)."""
    from wama.common.utils.source_ingest import MODE_NATURES, declared_mode, ingest_state
    from wama.common.utils.url_ingest import url_nature
    state = ingest_state(instance)
    if not state:
        return None
    brought = MODE_NATURES.get(declared_mode(type(instance)))
    if brought is None:
        brought = (url_nature(state['url']),)
    natures = _work_natures(app_name)
    if natures and not any(nature is None or nature in natures for nature in brought):
        return None
    if state['state'] == 'failed':
        status = f"Échec du téléchargement : {state['error']}\nIl sera retenté au lancement."
    else:
        status = "Téléchargement en cours…"
    return {'name': INPUT_FACE, 'mime_type': 'text/plain', 'source_url': state['url'],
            'ingest_state': state['state'], 'content': f"Source : {state['url']}\n{status}"}


def _registered_metadata(app_name, instance, request, url):
    """Durée, résolution, propriétés que l'adaptateur du registre sait d'un média — reprises
    seulement s'il décrit le fichier d'ENTRÉE (même chemin de MEDIA), jamais un autre."""
    try:
        reg = PreviewRegistry.get_preview_data(app_name, instance, request)
    except Exception:
        return {}
    if not isinstance(reg, dict) or not reg.get('url') or _media_rel(reg['url']) != _media_rel(url):
        return {}
    return {key: reg[key] for key in REGISTERED_METADATA if reg.get(key)}


# ── Phase PENDANT (chantier 2) : preview progressive/temporaire pendant le traitement ──────────
# Contrat de jonction : gâté par la capacité déclarée `during_preview`, lue via
# l'accesseur UNIQUE `app_supports_during_preview` (comme la preview d'entrée lit les ports par
# `studio_node_ports`). Le worker de l'app publie un aperçu partiel courant via `publish_partial`
# (mécanisme = moi ; déclaration du flag + production du partiel = l'app). Dormant tant qu'aucune
# app ne déclare la capacité ET ne publie de partiel.

def _partial_key(app_name, pk):
    return f'wama_partial_preview_{app_name}_{pk}'


def _partial_peaks_key(app_name, pk):
    return f'wama_partial_peaks_{app_name}_{pk}'


def _partial_variants_key(app_name, pk):
    return f'wama_partial_variants_{app_name}_{pk}'


def publish_partial(app_name, pk, url_or_path, variant=None, label=None, overlay=None):
    """Worker : publie l'URL (média) d'un aperçu PARTIEL courant, servi par `?side=during`.
    TTL court (le partiel est éphémère). Appeler `clear_partial` à la fin du traitement.

    `variant` / `label` (2026-10-04) : PLUSIEURS vues du même instant — l'anonymizer publie la
    frame de ses détections ET la frame floutée ; l'aperçu offre de passer de l'une à l'autre
    (`?side=during&variant=<clé>`). La dernière variante publiée est la vue par défaut.

    `overlay` (2026-11-28) : la DONNÉE qui se dessine par-dessus cette vue — un document
    `detections` de cette seule image —, servie en ligne avec la face : le navigateur la dessine
    par la surcouche commune (`WamaPreviewOverlay`), comme la face « Détection » d'après le
    traitement. Rien n'est plus dessiné dans l'image côté serveur."""
    from django.core.cache import cache
    cache.set(_partial_key(app_name, pk), str(url_or_path), 900)
    if variant:
        variants = cache.get(_partial_variants_key(app_name, pk)) or {}
        variants.pop(variant, None)              # ré-insérée en DERNIER : la vue par défaut
        variants[variant] = {'url': str(url_or_path), 'label': label or variant}
        if overlay:
            variants[variant]['overlay'] = overlay
        cache.set(_partial_variants_key(app_name, pk), variants, 900)


class PartialFrames:
    """L'aperçu « pendant » d'un traitement en cours, en FICHIERS : une frame (ou plusieurs
    variantes de la même frame) écrite en JPEG, ou le SON déjà produit écrit en WAV avec ses pics
    d'onde — publiés au plus toutes les `every` secondes. Le traitement demande `due()` AVANT de
    calculer une vue coûteuse.

        frames = PartialFrames('anonymizer', media.pk, folder)
        if frames.due():
            frames.publish({'detection': ('Détection', annotated), 'blur': ('Floutage', blurred)})
        frames.close()          # fin du traitement : partiels retirés, la face SORTIE prend le relais

    Écrit pour l'anonymizer (2026-10-04) — il tenait seul, dans sa tâche, le chemin, l'URL et
    la cadence d'une frame partielle. Le SON y est entré le 2026-10-20 (`publish_audio`,
    `audio_sink`), quand le composer a enfin montré sa musique pendant le calcul : le
    synthesizer tenait de même, dans sa tâche, son fichier, son URL, ses pics et leur nettoyage."""

    def __init__(self, app_name, pk, folder, every: float = 2.0):
        self.app_name, self.pk, self.folder, self.every = app_name, pk, str(folder), every
        self._last = 0.0
        self._written = set()

    def due(self) -> bool:
        import time
        return time.time() - self._last >= self.every

    def _url(self, path, stamp) -> str:
        """L'URL versionnée d'un fichier partiel écrit sous `folder` (retiré par `close`)."""
        from django.conf import settings
        self._written.add(path)
        url = settings.MEDIA_URL + os.path.relpath(path, settings.MEDIA_ROOT).replace('\\', '/')
        return f'{url}?v={stamp}'

    def publish(self, views: dict, index=None) -> None:
        """`views` : {variante: (libellé, image BGR)} ; `index` versionne l'URL (cache navigateur).
        Une image déjà ENCODÉE en JPEG (`bytes`) est écrite telle quelle — le rendu 3D de
        l'avatarizer (TalkingHead) produit ses images ainsi : les décoder pour les réencoder
        coûterait deux passes pour rien (2026-10-06). Une vue peut porter un troisième terme, la
        DONNÉE dessinée par-dessus (`publish_partial(overlay=)`, 2026-11-28)."""
        import time
        self._last = time.time()
        os.makedirs(self.folder, exist_ok=True)
        stamp = index if index is not None else int(self._last * 1000)
        for variant, view in views.items():
            label, image = view[0], view[1]
            overlay = view[2] if len(view) > 2 else None
            path = os.path.join(self.folder, f'during_{self.pk}_{variant}.jpg')
            try:
                if isinstance(image, (bytes, bytearray)):
                    with open(path, 'wb') as out:
                        out.write(image)
                else:
                    import cv2
                    cv2.imwrite(path, image)
            except Exception:
                continue
            publish_partial(self.app_name, self.pk, self._url(path, stamp), variant=variant,
                            label=label, overlay=overlay)

    @property
    def audio_path(self) -> str:
        """Le WAV partiel, à nom fixe : un producteur qui l'écrit LUI-MÊME (le synthesizer applique
        vitesse et hauteur) appelle ensuite `publish_audio_file()`."""
        return os.path.join(self.folder, f'during_{self.pk}.wav')

    def publish_audio(self, pcm, sr) -> None:
        """Le SON déjà produit — tableau mono `(n,)` ou `(n, canaux)` à la fréquence `sr` — écrit
        dans `audio_path` et publié avec ses pics. Ne lève jamais — et un échec compte comme un
        tour : sans cela, un producteur qui demande `due()` décoderait à chaque pas."""
        import time
        self._last = time.time()
        try:
            import soundfile as sf
            os.makedirs(self.folder, exist_ok=True)
            sf.write(self.audio_path, pcm, int(sr), subtype='PCM_16')
        except Exception as exc:
            logger.debug(f"Aperçu audio {self.app_name}/{self.pk} non écrit : {exc}")
            return
        self._announce_audio(pcm, sr)

    def publish_audio_file(self) -> None:
        """Publie `audio_path`, déjà écrit par le producteur : son URL et ses pics."""
        self._announce_audio(self.audio_path, None)

    def _announce_audio(self, source, sr) -> None:
        import time
        self._last = time.time()
        publish_partial(self.app_name, self.pk, self._url(self.audio_path, int(self._last * 1000)))
        emit_streaming_peaks(self.app_name, self.pk, source, sr)

    def sink(self, variant: str, label: str):
        """Récepteur d'UNE vue pour un producteur qui ne connaît pas Django (un backend) :
        `sink.due()` avant de calculer l'image, `sink(image)` pour la publier (2026-10-06,
        aperçu des latents de l'imager — `ImageGenerationBackend.preview_step`)."""
        frames = self

        class _Sink:
            def due(self):
                return frames.due()

            def __call__(self, image):
                frames.publish({variant: (label, image)})

        return _Sink()

    def audio_sink(self):
        """Le même récepteur pour le SON : le rappel `on_audio(tableau, fréquence)` du contrat
        musical (`MusicGenerationBackend.generate`), avec `due()` — un moteur qui sait produire
        l'audio en cours le demande AVANT de le décoder (`audiocraft_backend._follow_tokens`)."""
        frames = self

        class _AudioSink:
            def due(self):
                return frames.due()

            def __call__(self, pcm, sr):
                if frames.due():
                    frames.publish_audio(pcm, sr)

        return _AudioSink()

    def close(self) -> None:
        clear_partial(self.app_name, self.pk)
        # Le WAV a un nom FIXE : retiré même par une instance qui ne l'a pas écrit (le
        # synthesizer nettoie depuis un autre point de son run que celui qui publie).
        for path in self._written | {self.audio_path}:
            try:
                os.remove(path)
            except OSError:
                pass
        self._written.clear()


def publish_partial_peaks(app_name, pk, peaks, duration=None):
    """Worker : publie des PICS d'onde partiels (« waveform par parties », cf. `waveform.compute_peaks`)
    pour le streaming « pendant » — le front dessine l'onde qui se CONSTRUIT sans re-décoder le
    fichier (effet « Suno »). Complémentaire de `publish_partial` (URL jouable). `peaks` = liste [0..1]."""
    from django.core.cache import cache
    cache.set(_partial_peaks_key(app_name, pk),
              {'peaks': list(peaks or []), 'duration': duration}, 900)


def emit_streaming_peaks(app_name, pk, pcm, sr, buckets=800):
    """Worker de streaming (COMMUN, toute app) : calcule les pics uint8 d'une fenêtre PCM courante
    (via la source unique `waveform.compute_peaks`) et les publie pour `?side=during` → l'onde se
    CONSTRUIT au fil de la génération (effet « Suno »). `pcm` = tableau/liste PCM (mono/stéréo),
    `sr` = fréquence d'échantillonnage. Ne lève jamais (best-effort — un tick raté n'arrête rien)."""
    try:
        from .waveform import compute_peaks
        peaks, duration = compute_peaks(pcm, buckets=buckets, sr=sr, dtype='uint8', with_duration=True)
        if peaks:
            publish_partial_peaks(app_name, pk, peaks, duration=duration)
    except Exception:
        pass


def _partial_text_key(app_name, pk):
    return f'wama_partial_text_{app_name}_{pk}'


def publish_partial_text(app_name, pk, text):
    """Worker : publie le TEXTE partiel courant (transcription/description qui se construit),
    servi par `?side=during` (mime text/plain + content inline — le front le rend déjà).
    Étend la brique aux apps à sortie TEXTE (2026-08-13) : transcriber/describer publiaient
    chacun dans une clé de cache MAISON que seul leur endpoint de progression lisait."""
    from django.core.cache import cache
    cache.set(_partial_text_key(app_name, pk), str(text or ''), 900)


def get_partial_text(app_name, pk):
    """Lecture du texte partiel (endpoints de progression des apps + `?side=during`)."""
    from django.core.cache import cache
    return cache.get(_partial_text_key(app_name, pk), '')


def clear_partial(app_name, pk):
    """Worker : retire l'aperçu partiel (fin de traitement — la face SORTIE prend le relais)."""
    from django.core.cache import cache
    cache.delete(_partial_key(app_name, pk))
    cache.delete(_partial_peaks_key(app_name, pk))
    cache.delete(_partial_text_key(app_name, pk))
    cache.delete(_partial_variants_key(app_name, pk))


def _during_preview_data(app_name, instance, request):
    """Payload preview PENDANT le traitement : aperçu partiel publié par le worker, si l'app
    déclare la capacité. Peut porter une URL jouable (`publish_partial`) ET/OU des pics d'onde
    (`publish_partial_peaks`). None si l'app ne déclare pas la capacité ou n'a rien publié (dormant)."""
    from wama.common.app_registry import app_supports_during_preview
    if not app_supports_during_preview(app_name):
        return None
    from django.core.cache import cache
    pk = getattr(instance, 'pk', None)
    url = cache.get(_partial_key(app_name, pk))
    peaks_entry = cache.get(_partial_peaks_key(app_name, pk))
    partial_text = cache.get(_partial_text_key(app_name, pk))
    variants = cache.get(_partial_variants_key(app_name, pk)) or {}
    if variants:
        # La vue DEMANDÉE (`?variant=`), sinon la dernière publiée.
        wanted = request.GET.get('variant') if request is not None else None
        chosen = wanted if wanted in variants else list(variants)[-1]
        url = variants[chosen]['url']
    if not url and not peaks_entry and not partial_text:
        return None
    if partial_text and not url and not peaks_entry:
        # Sortie TEXTE qui se construit (transcriber/describer) : contenu inline,
        # rendu par la branche text/* de renderInlinePreview (data.content).
        return {'partial': True, 'name': 'texte partiel', 'mime_type': 'text/plain',
                'content': partial_text[-3000:]}
    data = {'partial': True}
    if url:
        from .mime_utils import guess_mime_type
        clean = str(url).split('?')[0]
        data['name'] = os.path.basename(clean) or 'partiel'
        data['url'] = request.build_absolute_uri(url) if str(url).startswith('/') else str(url)
        data['mime_type'] = guess_mime_type(clean) or 'application/octet-stream'
        if variants:
            data['variant'] = chosen
            data['variants'] = [{'key': key, 'label': entry['label']}
                                for key, entry in variants.items()]
            if variants[chosen].get('overlay'):
                data['overlay'] = _overlay_payload(app_name, instance, 'detections',
                                                   doc=variants[chosen]['overlay'])
    else:
        # pics seuls (pas encore de fichier jouable) : onde qui se construit, mime audio générique
        data['name'] = 'partiel'
        data['mime_type'] = 'audio/*'
    if peaks_entry:
        data['peaks'] = peaks_entry.get('peaks') or []
        if peaks_entry.get('duration') is not None:
            data['duration'] = peaks_entry['duration']
    return data


#: Les côtés que `unified_preview` sert par leur NOM : une face de process ne les prend jamais. Le
#: process commun des réglages de sortie s'appelle `output` (`output_process.OUTPUT_KEY`) — sa face
#: EST la Sortie. `evaluation` : la mesure de la Sortie contre sa référence (`_evaluation_face`).
#: `latest` : la face la plus AVANCÉE que l'élément porte à jour (`_latest_side`) — ce que montre un
#: élément en vol entre deux étapes.
RESERVED_SIDES = ('input', 'output', 'during', 'compare', 'evaluation', 'latest')

#: Ce qu'on AFFICHE d'une face de process : l'icône du TYPE de ce qu'elle rend (premier port de
#: sortie de son `FunctionSpec` — nature média ou type de donnée). Les types produits aujourd'hui ;
#: un autre prend l'icône générique.
FACE_ICONS = {'detections': 'fa-vector-square', 'score': 'fa-music', 'audio': 'fa-volume-high',
              'video': 'fa-film', 'image': 'fa-image', 'document': 'fa-file-lines'}
FACE_ICON_DEFAULT = 'fa-layer-group'

#: Types de donnée qui se montrent PAR-DESSUS le média qu'ils décrivent (l'entrée de la card),
#: dessinés dans le navigateur par `WamaPreviewOverlay` — jamais réencodés en un média de plus.
OVERLAY_TYPES = ('detections',)


def _face_identity(data):
    """Ce qu'une face MONTRE : son fichier (sans `?v=`), sa surcouche, son texte. Deux faces de
    même identité sont une seule étape — la seconde ne s'affiche pas."""
    if not data:
        return None
    overlay = data.get('overlay') or {}
    return (_media_rel(data.get('url')) or str(data.get('url') or '').split('?')[0],
            _media_rel(overlay.get('url')) if overlay else None,
            str(data.get('content') or '').strip())


def _overlay_payload(app_name, instance, data_type, **source) -> dict:
    """Ce que la surcouche du navigateur reçoit (`WamaPreviewOverlay.attach`) : la donnée —
    `url=` d'un document, ou `doc=` donné en ligne (la face « Pendant ») — et les SEUILS de
    floutage que la card déclare (2026-11-25 : tout se dessine, ce qui est sous eux en pointillé,
    `WamaPreviewOverlay.belowThreshold`), et sa ZONE de l'image (2026-12-06, `item_zone`). Ce qu'on AFFICHE (boîtes, libellés, confiance) n'est plus
    un réglage de la card : des options d'affichage de la surcouche, par navigateur (2026-11-28)."""
    overlay = {'kind': data_type, **source}
    from wama.common.services.process_pipeline import item_thresholds
    thresholds = item_thresholds(app_name, instance)
    if thresholds is not None:
        from wama.common.utils.detections import threshold_payload
        overlay['thresholds'] = threshold_payload(*thresholds)
    # La ZONE de l'image que la card règle (2026-12-06, `Param.image_axis`) : dessinée sur le lecteur,
    # ce qui est hors d'elle estompé (`WamaPreviewOverlay.drawZone`).
    from wama.common.services.process_pipeline import item_zone
    zone = item_zone(app_name, instance)
    if zone:
        overlay['zone'] = zone
    return overlay


def _overlay_face(app_name, instance, request, base, url, data_type, label):
    """Une donnée qui se DESSINE sur l'entrée (des détections) : l'entrée de la card, la donnée
    par-dessus (`overlay`). Sans entrée lisible (fichier libéré) : pas de face."""
    if not base or not base.get('url'):
        return None
    data = dict(base)
    data['name'] = f"{label} — {base.get('name', '')}"
    data['overlay'] = _overlay_payload(app_name, instance, data_type,
                                       url=request.build_absolute_uri(_versioned(url)))
    return data


def _process_face(app_name, pipeline, spec, instance, request, input_data):
    """Ce que montre la face d'UN process : son résultat lisible déclaré (`ProcessSpec.result`,
    un texte), sinon le premier de ses fichiers déclarés (`outputs`) que le disque porte — rendu
    selon le TYPE de sa sortie (`AppPipeline.output_type`) : une surcouche sur l'entrée pour des
    détections, le fichier lui-même sinon (le rendu par MIME de la visionneuse). None : rien.

    Le contenu PRÉSENT décide, pas l'état de la ligne d'exécution : une card montre ce qu'elle
    porte. (L'état d'un process — périmé, en échec — sur sa face : à venir, `ROUTE §F3b`.)"""
    label = spec.label or spec.key
    value = pipeline.declared_result(spec, instance)
    text = pipeline.result_text(spec, value)
    if text and spec.result_format == 'coherence' and isinstance(value, dict):
        # Le RAPPORT de la brique commune, que la visionneuse et le volet dessinent (score
        # coloré, remarques, version proposée en regard du texte vérifié) ; `content` est son
        # texte, pour Copier.
        return {'name': label, 'mime_type': 'text/plain', 'content': text, 'coherence': value}
    if text and spec.result_format in ('segments', 'timed_words') and isinstance(value, (list, tuple)):
        # Les TOURS DE PAROLE, dessinés un par un, le locuteur dans sa couleur ; `content` = leur
        # texte (Copier). Des MOTS HORODATÉS lus dans un fichier (`timed_words`, 2026-11-18) : en
        # lignes datées, le même dessin.
        return {'name': label, 'mime_type': 'text/plain', 'content': text, 'segments': list(value)}
    if text and spec.result_format == 'markdown':
        # Mis en forme par LE rendu markdown de WAMA (celui du lecteur de docs : HTML brut
        # neutralisé, liens externes en nouvel onglet) ; `content` garde le texte, pour Copier.
        from wama.common.docs_catalog import render_markdown
        return {'name': label, 'mime_type': 'text/markdown', 'content': text,
                'html': render_markdown(text)['html']}
    if text:
        return {'name': label, 'mime_type': 'text/plain', 'content': text}
    data_type = pipeline.output_type(spec)
    for field in spec.outputs:
        value = getattr(instance, field, None)
        if not getattr(value, 'name', None):
            continue
        url = value.url
        if not _local_media_path(url):        # un fichier annoncé que le disque ne porte plus
            continue
        if data_type in OVERLAY_TYPES:
            return _overlay_face(app_name, instance, request, input_data, url, data_type, label)
        # Le CHAMP qui porte la face (2026-11-15) : la page qui l'édite s'ouvre sur lui
        # (`_score_face`, bouton « Éditer » de la visionneuse).
        return {**_media_face(url, request), 'field': field}
    return None


#: Les briques que la face « Partition » de la visionneuse MONTE (2026-11-16, par le noyau des
#: surfaces, `WamaSurface.view`) : la partition (`score_view`) et le transport (`media_transport`)
#: de la page d'édition — leurs scripts DÉCLARÉS (`UIBrick.scripts`), jamais une liste recopiée ;
#: ceux de la page de base en sont retirés.
SCORE_FACE_BRICKS = ('score_view', 'media_transport')


def _score_face(app_name, instance, side, data, input_data, output_data, viewer=None):
    """Une face qui MONTRE une PARTITION (2026-11-15, demande de Fabien : la lire dans la visionneuse
    comme dans la page d'édition — la gravure, les notes jouées, l'audio ou le MIDI sans coupure) :
    `data['score'] = {abc, audios, follows, edit_url, scripts, sound_banks}`. Inchangée pour tout
    autre fichier, et quand la partition ne se lit pas.

      • `abc` : son texte (la VUE ABC d'un MIDI ou d'un MusicXML, `score_source.abc_view`) ;
      • `audios` : les audios de l'élément entre lesquels l'écouter (Entrée, Sortie) ; `follows` :
        celui dont elle est TIRÉE — un process sans amont lit l'entrée, un process en aval d'un
        autre lit la sortie (le pipeline le déclare, `ProcessSpec.depends_on`) ; ses repères
        (`score_timing`) ne valent que sur lui ;
      • `edit_url` : la page de l'app qui édite ce champ (`Surface.fields` / `also_edits`) quand elle
        s'ouvre sur l'élément (`can_open`) ;
      • `scripts`, `sound_banks` : ce que la face charge à la demande, la lecture MIDI commune."""
    from wama.common.app_registry import category_of_path
    path = _local_media_path(data.get('url') or '')
    if not path or category_of_path(path) != 'score':
        return data
    from wama.common.utils.score_source import abc_view, shown_as_abc
    try:
        if shown_as_abc(path):
            abc = abc_view(path)
        else:
            with open(path, encoding='utf-8') as handle:
                abc = handle.read()
    except (OSError, ValueError, UnicodeDecodeError) as error:
        logger.info("[preview] partition de %s/%s illisible : %s", app_name, instance.pk, error)
        return data

    def audio(face, key, label):
        if face and str(face.get('mime_type') or '').startswith('audio/') and face.get('url'):
            return {'key': key, 'label': label, 'url': face['url']}
        return None
    audios = [a for a in (audio(input_data, 'input', INPUT_FACE), audio(output_data, 'output', 'Sortie')) if a]
    follows = ''
    if side not in ('input', 'output'):
        from wama.common.services.process_pipeline import pipeline_of
        pipeline = pipeline_of(instance)
        spec = pipeline.spec(side) if pipeline is not None else None
        if spec is not None:
            # La face suit l'audio que son process LIT VRAIMENT (2026-11-18) : la sortie quand il
            # lit celle du rendu, l'entrée sinon — la partition réduite d'un cover tirée de la
            # refusion aussi, qui tient le temps de l'entrée à l'échantillon. La règle d'avant
            # (« un amont : la sortie ») prenait pour tirée de la sortie toute partition dotée d'un
            # amont, même quand cet amont (la refusion) n'a pas lieu.
            read = pipeline.upstream_output(instance, spec.key, 'audio')
            heard = (output_data or {}).get('url') or ''
            follows = 'output' if read and os.path.basename(read) in heard else 'input'
    elif side == 'output':
        follows = 'input'
    if follows not in [a['key'] for a in audios]:
        follows = ''
    field = data.get('field')
    # Une VERSION se lit : la page d'édition, elle, écrirait la partition présente de la card.
    found = None if getattr(instance, 'version_shown', None) else _score_surface(app_name, instance, field)
    edit_url = ''
    if found is not None and field in tuple(found.fields) + tuple(found.also_edits):
        from django.urls import reverse
        edit_url = (reverse('common:surface', args=[app_name, found.key, instance.pk])
                    + (f'?field={field}' if field in found.also_edits else ''))
    return {**data, 'score': {'abc': abc, 'pk': instance.pk, 'audios': audios, 'follows': follows,
                              'edit_url': edit_url,
                              'page': _score_page_reads(found, app_name, instance,
                                                        {'input': input_data, 'output': output_data},
                                                        viewer=viewer),
                              'scripts': _face_scripts(),
                              'styles': _face_styles(),
                              'sound_banks': _score_sound_banks()}}


def score_faces(app_name, instance, request, output_data) -> list:
    """Les faces de l'aperçu d'un élément qui MONTRENT une partition — ses process dans l'ordre du
    pipeline, puis sa Sortie (`output_data`, déjà lue par l'appelant) —, chacune
    `{key, label, score}` telle que la sert `_score_face`. La comparaison de deux versions les met en
    regard (2026-12-05) : la partition d'une version se lit là où son aperçu la montre, jamais d'une
    liste de champs. Une face qui casse n'emporte pas les autres."""
    try:
        input_data = _by_content(_input_preview(app_name, instance, request))
    except Exception:
        input_data = None
    if not input_data or input_data.get('error'):
        input_data = None
    faces = [(meta, data) for meta, data in
             _process_faces(app_name, instance, request, input_data, output_data).values()]
    faces.append(({'key': 'output', 'label': 'Sortie'}, output_data))
    out = []
    for meta, data in faces:
        if not data:
            continue
        try:
            shown = _score_face(app_name, instance, meta['key'], data, input_data, output_data,
                                viewer=getattr(request, 'user', None))
        except Exception as exc:
            logger.info("[preview] partition de la face %s de %s/%s : %s", meta['key'], app_name,
                        getattr(instance, 'pk', '?'), exc)
            continue
        if shown.get('score'):
            out.append({'key': meta['key'], 'label': meta['label'], 'score': shown['score']})
    return out


def _score_surface(app_name, instance, field):
    """La surface de l'app qui MONTRE le champ `field` — qu'elle l'écrive, ou le lise seulement (la
    partition jouée du composer) — et s'ouvre sur l'élément ; celle qui l'écrit d'abord. None sinon."""
    if not field:
        return None
    from wama.common.surfaces import surfaces_of
    found = [s for s in surfaces_of(app_name) if s.can_open(instance)[0]]
    edits = [s for s in found if field in tuple(s.fields) + tuple(s.also_edits)]
    reads = [s for s in found if field in tuple(s.reads.values())]
    return (edits + reads + [None])[0]


def _score_page_reads(found, app_name, instance, faces, viewer=None) -> dict:
    """Ce que la PAGE d'édition lit pour caler sa partition, servi à la face « Partition » de la
    visionneuse (2026-11-18, Fabien : « la synchro en preview n'est pas du tout gérée — il faut
    réutiliser TOUS les mécanismes de resynchro de la page ») : son adresse de données (la grille
    des attaques de l'audio écouté, `?only=rhythm&source=`), le rôle audio que suit sa partition
    (`score_view` : `media`), le fichier de ce rôle et ses VERSIONS servies (`Surface.sources_of`,
    les mêmes que le transport de la page), et la version de chaque face de l'aperçu (`keys` :
    Entrée, Sortie), reconnue au FICHIER qu'elle montre. {} sans surface qui s'ouvre sur l'élément :
    la face garde alors ses audios et le tempo écrit."""
    if found is None:
        return {}
    role = next(((slot.options or {}).get('media') for slot in found.slots
                 if slot.brick == 'score_view' and (slot.options or {}).get('media')), '')
    if not role:
        return {}
    from django.urls import reverse
    from wama.common.surface_views import _media_url, _sources, _version_name
    own = _version_name(found, instance, role)
    # `viewer` : le compte qui regarde — la card d'origine d'une piste n'est une version que pour
    # qui la voit (`Surface.sources_of`).
    names = {version['key']: version['name']
             for version in found.sources_of(instance, role, viewer=viewer)}
    if own:
        names.setdefault('', own)
    keys = {}
    for side, face in faces.items():
        shown = _media_rel((face or {}).get('url'))
        key = next((k for k, name in names.items() if shown and name == shown), None)
        if key is not None:
            keys[side] = key
    return {'data_url': reverse('common:surface_data', args=[app_name, found.key, instance.pk]),
            'role': role, 'read': _media_url(own) if own else '',
            'sources': _sources(found, instance, role, viewer=viewer), 'keys': keys}


def _face_scripts(bricks=SCORE_FACE_BRICKS) -> list:
    """Ce qu'une face qui monte des briques charge : le noyau des surfaces d'abord (les briques s'y
    inscrivent en se chargeant), puis chaque brique, ses dépendances avant elle — la partition
    (`SCORE_FACE_BRICKS`) comme les briques qu'un onglet monte (`_brick_face`)."""
    from wama.common.surface_views import page_scripts
    from wama.common.surfaces import BRICKS, SURFACE_SCRIPT
    from wama.common.templatetags.wama_static import static_v
    loaded, out = page_scripts(), []
    for path in [SURFACE_SCRIPT] + [p for key in bricks for p in BRICKS[key].scripts()]:
        if path not in loaded and static_v(path) not in out:
            out.append(static_v(path))
    return out


def _face_styles(bricks=SCORE_FACE_BRICKS) -> list:
    """Les feuilles de la page des surfaces (`SURFACE_STYLESHEET` : le transport n'en déclare pas)
    et celles que déclarent les briques."""
    from wama.common.surfaces import BRICKS, SURFACE_STYLESHEET
    from wama.common.templatetags.wama_static import static_v
    paths = [SURFACE_STYLESHEET] + [p for key in bricks for p in BRICKS[key].styles()]
    return [static_v(p) for p in dict.fromkeys(paths)]


#: Ce qui accompagne, dans un onglet, les briques qu'un emplacement y déclare (`BrickSlot.face`) :
#: le transport, qui joue sur l'axe de l'onglet ce qu'elles font entendre — quand l'une d'elles
#: nomme le média lu qu'elle suit (`role`).
FACE_HOST_BRICKS = ('media_transport',)


def _brick_face(app_name, instance, step) -> dict:
    """Les briques que la PAGE d'édition de l'app pose AUSSI dans l'onglet de l'étape `step`
    (`BrickSlot.face`, 2026-11-19, décision de Fabien : l'aperçu en écriture là où c'est justifié) —
    `{pk, data_url, role, slots: [{brick, options}], scripts, styles}`. La face les monte par le
    noyau des surfaces (`WamaSurface.view` avec `edit`), lit l'élément par la route de données de la
    page (`?only=face` : médias, contexte, réglages, routes des gestes) ; rien n'est redit ici. None :
    aucune surface de l'app ne le déclare pour un élément de cette nature (`Surface.concerns`)."""
    from django.urls import reverse
    from wama.common.surfaces import surfaces_of
    for found in surfaces_of(app_name):
        slots = [slot for slot in found.slots if slot.face == step]
        if not slots or not found.concerns(instance):
            continue
        role = next(((slot.options or {}).get('role') for slot in slots
                     if (slot.options or {}).get('role')), '')
        bricks = (FACE_HOST_BRICKS if role else ()) + tuple(slot.brick for slot in slots)
        return {'pk': instance.pk,
                'data_url': reverse('common:surface_data', args=[app_name, found.key, instance.pk]),
                'role': role,
                'slots': [{'brick': slot.brick, 'options': dict(slot.options or {})} for slot in slots],
                'scripts': _face_scripts(bricks), 'styles': _face_styles(bricks)}
    return None


def _score_sound_banks() -> dict:
    from wama.common.utils.sound_banks import page_banks
    return page_banks()


def _process_faces(app_name, instance, request, input_data, output_data, same_as=None) -> dict:
    """Les faces ENTRE Entrée et Sortie : les PROCESS du pipeline de la card, dans l'ordre du
    graphe — `{clé du process: (méta {key, label, icon}, données)}` (`ROUTE §F3b`, 2026-10-12,
    demande de Fabien : « le pipeline étant l'unité commune à tout WAMA, la preview pourrait
    s'adapter au pipeline »).

    Elles se DÉRIVENT de ce que le pipeline déclare déjà (`ProcessSpec` : libellé, `outputs`,
    `result` ; le type du port de sortie au catalogue) : l'anonymizer déclarait sa face
    « Détection » à la main (`register(faces=)`), seconde déclaration de son process `detect`
    — retirée (`REMOVAL_LEDGER R119`). Une app à un seul process (pas de pipeline) garde
    Entrée | Sortie. Une face qui montre ce que montre déjà l'Entrée, la Sortie ou une face
    précédente n'est pas une étape de plus (le rendu que la sortie a gardé tel quel, la
    transcription qui EST la Sortie du transcriber) — `same_as`, quand l'appelant le donne, reçoit
    alors `{clé du process: le côté qui montre déjà ce qu'il produit}` (`_latest_side`). Une face qui
    casse n'emporte pas les autres."""
    from wama.common.services.process_pipeline import pipeline_of
    pipeline = pipeline_of(instance)
    if pipeline is None:
        return {}
    shown = {}
    for side, data in (('input', input_data), ('output', output_data)):
        identity = _face_identity(data)
        if identity is not None:
            shown.setdefault(identity, side)
    faces = {}
    for spec in pipeline.ordered():
        if spec.key in RESERVED_SIDES:
            continue
        try:
            data = _process_face(app_name, pipeline, spec, instance, request, input_data)
            # Les briques que la page pose aussi dans cet onglet (`BrickSlot.face`) : le mixeur des
            # pistes séparées du composer sur la face de sa séparation.
            # Une VERSION se regarde : ces briques éditent la card, elles n'y sont pas montées.
            bricks = (_brick_face(app_name, instance, spec.key)
                      if data and not getattr(instance, 'version_shown', None) else None)
            if bricks:
                data = {**data, 'bricks': bricks}
        except Exception as exc:
            logger.warning(f"Preview {app_name}/{getattr(instance, 'pk', '?')} : face du process "
                           f"« {spec.key} » indisponible : {exc}")
            data = None
        identity = _face_identity(data)
        if identity is None:
            continue
        if identity in shown:
            if same_as is not None:
                same_as[spec.key] = shown[identity]
            continue
        shown[identity] = spec.key
        faces[spec.key] = ({'key': spec.key, 'label': spec.label or spec.key,
                            'icon': FACE_ICONS.get(pipeline.output_type(spec), FACE_ICON_DEFAULT)},
                           data)
    return faces


def _latest_side(instance, faces, same_as) -> str:
    """Le côté qui montre le résultat le plus AVANCÉ que l'élément porte À JOUR (`?side=latest`,
    2026-12-24, `ROUTE §10.6` 4.5 : « l'aperçu d'une card se rafraîchit à chaque fin d'étape ») : la
    dernière étape de son pipeline, dans l'ordre du graphe, RÉUSSIE et que rien n'a périmée
    (`AppPipeline.up_to_date`) et qui montre quelque chose — sa face, ou le côté qui montre déjà ce
    qu'elle produit (`same_as` : la transcription EST la Sortie). '' : aucune étape finie, ou pas de
    pipeline — l'appelant sert alors l'Entrée.

    L'ÉTAT des lignes décide ici, pas le contenu présent : un lancement complet ne retire pas les
    anciens résultats au clic (c'est la glu qui les remplace quand elle rejoue), et un résultat
    périmé ne se montre pas comme celui du traitement en cours."""
    from wama.common.services.process_pipeline import pipeline_of
    pipeline = pipeline_of(instance)
    if pipeline is None:
        return ''
    done = pipeline.up_to_date(instance)
    for spec in reversed(pipeline.ordered()):
        if spec.key not in done:
            continue
        # Le process commun des réglages de sortie s'appelle `output` : sa face EST la Sortie.
        side = spec.key if spec.key in faces or spec.key == 'output' else same_as.get(spec.key)
        if side:
            return side
    return ''


def at_version(request, app_name, instance):
    """`(élément, None)` — l'élément tel qu'il était à la version `?version=N` (`revisions.item_at`,
    2026-12-03), ou tel quel sans ce paramètre ; `(None, 404)` quand il n'a pas cette version. L'aperçu et
    les infos lisent la version comme ils lisent la card."""
    number = request.GET.get('version') or ''
    if not number:
        return instance, None
    from wama.common.services.revisions import item_at
    try:
        return item_at(app_name, instance, int(number)), None
    except (ValueError, LookupError):
        return None, HttpResponseNotFound("Cette card n'a pas cette version.")


def _version_evaluation_face(app_name, instance, asked):
    """La face « Évaluation » d'une VERSION : sa mesure contre la référence de la card, faite quand on la
    demande (`asked`) — la mesure gardée est celle du résultat présent, elle ne dirait rien d'elle."""
    from wama.common.services.result_evaluation import (evaluation_text, has_reference,
                                                        version_evaluation)
    if not has_reference(app_name, instance):
        return {}
    measure = version_evaluation(app_name, instance) if asked else None
    return _evaluation(measure, evaluation_text(measure) if measure else
                       "Ce résultat ne se mesure pas contre la référence.")


def _evaluation(measure, text) -> dict:
    return {'evaluation': ({'key': 'evaluation', 'label': 'Évaluation', 'icon': 'fa-scale-balanced'},
                           {'name': 'Évaluation', 'mime_type': 'text/plain', 'content': text,
                            'evaluation': measure})}


def _evaluation_face(app_name, instance):
    """La face « Évaluation » : la mesure de la Sortie contre la RÉFÉRENCE posée sur l'élément,
    pour une app qui DÉCLARE son évaluation (`result_evaluation.register_evaluation`) — lue par
    `item_evaluation`, dessinée par le rendu commun `WamaEvaluation.renderItem`. Elle vient
    APRÈS la Sortie, qu'elle mesure. Depuis le 2026-10-22, elle porte aussi les mesures SANS
    référence gardées sur les lignes des process (`ProcessSpec.checks`, `item_checks`) : un
    élément sans référence mais mesuré a sa face. `{}` : ni référence posée, ni mesure.

    2026-10-13 (Fabien : « porte la diarisation, l'évaluation et txt/srt au commun ») : c'était
    un onglet de la modale propre du transcriber."""
    from wama.common.services.result_evaluation import evaluation_text, item_evaluation
    measure = item_evaluation(app_name, instance)
    return _evaluation(measure, evaluation_text(measure)) if measure else {}


def _downloads(app_name, instance, ready) -> list:
    """Les formats que l'app DÉCLARE au téléchargement (`export_formats`, `WAMA_APP_CONVENTIONS
    §6.3`), bornés à ceux que CET élément a (`export_formats.available_formats`), avec leur
    adresse — ceux du bouton ⬇ de la card, que la visionneuse offre aussi (2026-10-13 : la
    modale du transcriber avait TXT et SRT, celle du describer TXT). `[]` sans résultat, sans
    format déclaré, ou sans route `<app>:download`."""
    if not ready:
        return []
    from django.urls import NoReverseMatch, reverse
    from wama.common.utils.export_formats import available_formats, entries_for_app
    try:
        url = reverse(f'{app_name}:download', args=[instance.pk])
    except NoReverseMatch:
        return []
    version = getattr(instance, 'version_shown', None)
    at = f'&version={version.number}' if version else ''
    return [{'value': e['value'], 'label': str(e['label']), 'icon': e['icon'],
             'url': f"{url}?format={e['value']}{at}"}
            for e in entries_for_app(app_name, available_formats(app_name, instance))]


def _viewer(request):
    """Qui regarde : le compte connecté, sinon le compte anonyme de WAMA (il a ses propres cards)."""
    return request.user if request.user.is_authenticated else get_or_create_anonymous_user()


def _viewed_item(request, app_name: str, pk):
    """L'élément qu'une route d'aperçu désigne, pour qui a le droit de le VOIR : `(élément, None)`,
    ou `(None, le refus)` — surface inconnue, élément absent, accès refusé. La règle de l'aperçu,
    écrite une fois pour lui et pour ses routes sœurs (`unified_marks`)."""
    if not PreviewRegistry.is_registered(app_name):
        logger.warning(f"Preview requested for unregistered app: {app_name}")
        return None, HttpResponseNotFound(f"App '{app_name}' not registered for preview")
    model_class = PreviewRegistry.get_model(app_name)
    if not model_class:
        return None, HttpResponseNotFound(f"Model not found for app '{app_name}'")
    try:
        instance = get_object_or_404(model_class, pk=pk)
    except Exception as e:
        logger.error(f"Error fetching {app_name} instance {pk}: {e}")
        return None, HttpResponseNotFound(f"Instance not found")
    if not PreviewRegistry.check_permission(app_name, instance, _viewer(request)):
        return None, HttpResponseForbidden("You do not have access to this file.")
    return instance, None


#: Les marques d'une page de la route `unified_marks`, par défaut et au plus : ce qu'une ligne de
#: temps dessine d'un coup. Une transcription de deux heures porte ~4 000 phrases (trois pages) et
#: dix fois plus de mots — la page les demande alors par la FENÊTRE qu'elle montre (`start`, `end`).
MARKS_PAGE, MARKS_PAGE_MAX = 2000, 5000


def unified_marks(request, app_name: str, pk):
    """Les PISTES de marques d'un élément, pour la PAGE — la zone temporelle sous son aperçu
    (`ROUTE §10.7.14 ㉑`). Le jumeau de l'outil `get_item_marks` de l'assistant, sur le même corps
    (`media_marks.marks_answer`) et les mêmes pistes (`media_marks.card_tracks` : celles que l'app
    déclare, celles des fichiers que la card porte, clés `<place>.<piste>`), adressé comme l'aperçu
    (`<surface>/<clé>`) et ouvert à qui peut voir l'élément.

    Sans `track` : l'index des pistes. Avec `track` : ses marques ALLÉGÉES (`light_mark`), par
    pages (`offset`, `limit`), bornées à une fenêtre (`start`, `end`, en secondes) quand la page en
    montre une. Avec `clip=1`, la COPIE d'une piste de réglage (`media_marks.marks_answer`).
    Une piste de fichier pas encore analysée répond `status` (`pending`, `failed`,
    `none`) : une page qui s'ouvre met une RÈGLE en file ; une analyse à MODÈLE (`on_demand`) ne
    part pas d'un dépliage — elle se demande. Un SONDAGE (`poll`, la zone qui redemande une piste
    en file ou relit une fenêtre) ne relance pas un échec : seule une page qui s'OUVRE le fait —
    la règle des pics fins de l'onde (`surface_views`, `dense_peaks(retry_failed=not poll)`)."""
    instance, refusal = _viewed_item(request, app_name, pk)
    if refusal is not None:
        return refusal
    from . import media_marks

    def seconds(name):
        value = request.GET.get(name)
        try:
            return None if value in (None, '') else float(value)
        except ValueError:
            return None

    track = request.GET.get('track') or ''
    result = {'app': app_name, 'id': instance.pk}
    try:
        tracks = media_marks.card_tracks(instance)
        if not tracks:
            return JsonResponse({**result, 'tracks': []})
        # Une COPIE (`clip=1`) lit comme un sondage : elle ne relance aucune analyse échouée.
        states = media_marks.card_marks_state(
            instance, retry_failed=not (request.GET.get('poll') or request.GET.get('clip')))
        if track in states and states[track]['status'] != 'ready':
            return JsonResponse({**result, 'track': track,
                                 **{name: states[track][name] for name in ('status', 'on_demand')
                                    if name in states[track]}})
        # La piste se lit telle que la card la MONTRE : rejouée par les gestes qu'elle y a posés
        # (`unified_marks_edit`), la dérivée à la place de sa source.
        answer = media_marks.marks_answer(
            result, instance, f'{app_name}#{pk}', track, seconds('start'), seconds('end'),
            limit=request.GET.get('limit'), offset=request.GET.get('offset'), tracks=tracks,
            facts={key: {name: state[name] for name in ('status', 'on_demand') if name in state}
                   for key, state in states.items()},
            limits=(MARKS_PAGE, MARKS_PAGE_MAX), light=True,
            edits=media_marks.card_edits(instance),
            # … et la COUPE qu'ils font du fichier : ce que l'aperçu saute, reçue ou non par un
            # traitement (la zone relit sa ligne après chaque geste, la coupe vient avec).
            received=media_marks.cut_receiver(instance),
            # COPIER une piste de réglage (2026-12-13, `clip=1`) : sa copie, que le geste `paste`
            # pose ailleurs — la voir suffit à la copier.
            clip=bool(request.GET.get('clip')))
    except Exception as e:
        logger.error(f"Error reading marks for {app_name}/{pk}: {e}")
        return JsonResponse({**result, 'error': str(e)}, status=500)
    return JsonResponse(answer, status=400 if 'error' in answer else 200)


@require_POST
def unified_marks_edit(request, app_name: str, pk):
    """Un GESTE d'une card sur une piste d'un de ses fichiers d'entrée — masquer un segment, le
    scinder, en fusionner, l'étiqueter, lever son masque —, ou défaire le dernier geste de la piste
    (`undo`), le rétablir (`redo`), ou les défaire tous (`reset`) : la route d'action de la zone
    temporelle, jumelle de l'outil `edit_item_marks` sur le même corps
    (`media_marks.edit_card_track`). POST, corps JSON `{track, gesture, mark?, at?, count?, set?,
    start?, end?, time?, to?, note?, place?, confirm?}` — 409 et `confirm` quand le geste à défaire
    est celui d'un autre compte (la page pose la question, `WamaApp.postSettings`). Adressée comme l'aperçu ; il faut pouvoir
    MODIFIER l'élément — la règle de toute écriture sur un élément (`scoping.editable_or_404` : le
    sien, ou en collaboration ; 404 sinon, le voir ne suffit pas), le geste abouti d'un
    collaborateur étant tracé par le corps. Le fichier et sa piste ne sont jamais modifiés : la
    card garde sa liste de gestes, dans la ligne d'emploi de son port
    (`port_fields.store_port_edits`)."""
    import json

    from . import media_marks
    from .scoping import changeable_or_404
    if not PreviewRegistry.is_registered(app_name):
        return HttpResponseNotFound(f"App '{app_name}' not registered for preview")
    model_class = PreviewRegistry.get_model(app_name)
    if not model_class:
        return HttpResponseNotFound(f"Model not found for app '{app_name}'")
    viewer = _viewer(request)
    instance = changeable_or_404(model_class, viewer, pk=pk)
    try:
        asked = json.loads(request.body or b'{}')
    except ValueError:
        asked = None
    if not isinstance(asked, dict) or not asked.get('track') or not asked.get('gesture'):
        return JsonResponse({'error': "Corps attendu : {track, gesture, …}."}, status=400)
    from wama.common.services.card_history import NeedsConfirm, page_place
    from wama.common.services.forks import ForkRefused, writing
    result = {'app': app_name, 'id': instance.pk}
    details = {name: asked[name] for name in media_marks.EDIT_FIELDS if name in asked}
    try:
        with writing(viewer, instance) as instance:     # en « Modification » : sa version, sauf geste refusé
            done = media_marks.edit_card_track(
                instance, str(asked['track']), str(asked['gesture']), asked.get('mark'),
                user=viewer, place=page_place(asked.get('place')), confirm=bool(asked.get('confirm')),
                **details)
        result['id'] = instance.pk
    except NeedsConfirm as asking:
        # Le geste à défaire est celui d'un autre compte (une card en collaboration) : à confirmer.
        return JsonResponse({**result, 'confirm': str(asking), 'authors': asking.authors}, status=409)
    except (media_marks.EditRefused, ForkRefused) as refused:
        return JsonResponse({**result, 'error': str(refused)}, status=400)
    except Http404:                                     # le droit retiré entre la lecture et l'écriture
        raise
    except Exception as e:
        logger.error(f"Error editing marks for {app_name}/{pk}: {e}")
        return JsonResponse({**result, 'error': str(e)}, status=500)
    return JsonResponse({**result, **done})


#: Ce que la route d'activation lit comme « active » dans un formulaire (le menu de card poste un
#: `FormData`) ou un corps JSON.
_ACTIVE_WORDS = {'true': True, '1': True, 'false': False, '0': False}


def card_active(request, app_name: str, pk):
    """ACTIVER ou DÉSACTIVER une card dans ce qui la contient (2026-12-01, décision de Fabien : « on
    a qu'à la désactiver » ; généralisé à toute card d'un lot le 2026-12-20) — jumelle de l'outil
    `set_card_active`. Adressée comme l'aperçu.
      • POST `{active}` (formulaire ou JSON) : il faut pouvoir MODIFIER l'élément — et sa card
        source quand le geste écrit son réglage (`scoping.editable_or_404`) ; la card reste à sa
        place avec ses réglages et ses fichiers (`card_activity`) ;
      • POST `{ids, active}` (`pk` 0) : le même geste sur une SÉLECTION ; `{ids, only: true}` :
        « Activer seulement la sélection » — les autres cards de leurs lots se désactivent ;
      • GET `?ids=1,2,…` (`pk` 0) : `{inactive: [ids]}` parmi les cards que le compte peut voir
        (`scoping.listable_by`) — UNE requête pour que le menu de card montre les désactivées."""
    import json

    from wama.common.services import card_activity
    from .scoping import editable_or_404, listable_by
    if not PreviewRegistry.is_registered(app_name):
        return HttpResponseNotFound(f"App '{app_name}' not registered for preview")
    model_class = PreviewRegistry.get_model(app_name)
    if not model_class:
        return HttpResponseNotFound(f"Model not found for app '{app_name}'")
    if request.method == 'GET':
        ids = [i for i in (request.GET.get('ids') or '').split(',') if i.strip()][:500]
        try:
            cards = model_class.objects.filter(pk__in=ids)
            if any(f.name == 'derived_from' for f in model_class._meta.get_fields()):
                cards = cards.select_related('derived_from')    # l'état se lit sur la source
            seen = list(listable_by(cards, _viewer(request)))
        except (ValueError, TypeError):
            return JsonResponse({'error': "Identifiants illisibles."}, status=400)
        return JsonResponse({'app': app_name, 'inactive': sorted(card_activity.inactive_ids(seen))})
    if request.method != 'POST':
        return JsonResponse({'error': 'GET ou POST.'}, status=405)
    try:
        body = json.loads(request.body or b'{}') if not request.POST else {}
    except (ValueError, AttributeError):
        body = {}
    body = body if isinstance(body, dict) else {}

    def _editable(card_pk):
        card = editable_or_404(model_class, _viewer(request), pk=card_pk)
        # Le geste ÉCRIT un réglage de la card SOURCE (2026-12-02) : il faut pouvoir la modifier aussi.
        holder = card_activity.composing_setting(card)[0]
        if holder is not None:
            editable_or_404(type(holder), _viewer(request), pk=holder.pk)
        return card

    def _flag(name):
        raw = request.POST.get(name, body.get(name))
        return raw if isinstance(raw, bool) else _ACTIVE_WORDS.get(str(raw).strip().lower())

    def _left_active(cards):
        # Les extraits d'une source gardent leur état (décision du 2026-12-24) : ceux qui restent
        # actifs se DISENT, et la page propose de les désactiver aussi.
        return {'active_extracts': [c.pk for c in card_activity.active_extracts(cards, _viewer(request))]}

    ids = [i for i in (request.POST.getlist('ids') or body.get('ids') or []) if str(i).strip()][:500]
    if ids:
        # Une SÉLECTION : `only` = activer seulement elle ; sinon `active` pour chacune.
        cards = [_editable(i) for i in ids]
        only, active = _flag('only'), _flag('active')
        if not only and active is None:
            return JsonResponse({'error': "Attendu : active = true ou false, ou only = true."},
                                status=400)
        try:
            changed = (card_activity.keep_only(cards, user=_viewer(request)) if only
                       else card_activity.set_many(cards, active, user=_viewer(request)))
        except RuntimeError as refused:
            return JsonResponse({'app': app_name, 'error': str(refused)}, status=400)
        return JsonResponse({'app': app_name, 'ids': [c.pk for c in cards], 'only': bool(only),
                             'active': True if only else active, 'changed': changed,
                             **({} if only or active else _left_active(cards))})
    instance = _editable(pk)
    active = _flag('active')
    if active is None:
        return JsonResponse({'error': "Attendu : active = true ou false."}, status=400)
    result = {'app': app_name, 'id': instance.pk}
    try:
        changed = card_activity.set_active(instance, active, user=_viewer(request))
    except RuntimeError as refused:
        # Rien ne compose cette card : une demande sans objet, pas une panne (le 503 datait de la
        # table de la première forme, qui pouvait manquer avant une relance).
        return JsonResponse({**result, 'error': str(refused)}, status=400)
    return JsonResponse({**result, 'active': active, 'changed': changed,
                         **({} if active else _left_active([instance]))})


def unified_preview(request, app_name: str, pk: int):
    """
    Unified preview endpoint for any registered app.

    Args:
        request: HTTP request
        app_name: The app identifier (e.g., 'anonymizer', 'describer')
        pk: Primary key of the instance

    Returns:
        JsonResponse with preview data or error
    """
    instance, refusal = _viewed_item(request, app_name, pk)
    if refusal is not None:
        return refusal
    # `?version=N` (2026-12-03) : la card telle qu'elle était. Ce qui AGIT sur la card ou ne parle que
    # de son état présent n'y est pas : Pendant, marques, pages d'édition.
    instance, refusal = at_version(request, app_name, instance)
    if refusal is not None:
        return refusal
    version = getattr(instance, 'version_shown', None)

    # Get preview data using the registered adapter
    try:
        # Une face qui CASSE n'emporte pas les autres — comme les faces déclarées ci-dessous.
        # Mesuré le 2026-10-12 : l'anonymizer dont l'entrée a été LIBÉRÉE levait ici, et le 500
        # privait l'élément de sa SORTIE, qui existait.
        try:
            preview_data = _by_content(_input_preview(app_name, instance, request))
        except Exception as exc:
            logger.warning(f"Preview {app_name}/{pk} : face Entrée indisponible : {exc}")
            preview_data = None
        # Preview ENTRÉE/SORTIE (décision 2026-07-12, STUDIO_VISION) : ?side=output sert le
        # RÉSULTAT (clé canonique result_file du detail) ; méta `sides` additive pour que
        # l'inspecteur affiche le toggle [Entrée|Sortie] (+ slider comparatif si comparable).
        output_data = _output_preview_data(app_name, instance, request)
        during_data = (None if version else
                       _during_preview_data(app_name, instance, request))   # chantier 2 (PENDANT)
        has_input = bool(preview_data and not preview_data.get('error'))
        has_output = bool(output_data)
        # Faces ENTRE Entrée et Sortie : les PROCESS du pipeline de la card (2026-10-12) —
        # l'anonymizer « Détection », le transcriber « Locuteurs », « Résumé », « Cohérence ».
        same_as = {}
        faces = _process_faces(app_name, instance, request,
                               preview_data if has_input else None, output_data, same_as)
        # … et APRÈS la Sortie, ce qui la mesure (l'évaluation contre la référence). Une face
        # ou un menu qui casse n'emporte pas le reste de l'aperçu.
        try:
            after = (_version_evaluation_face(app_name, instance, request.GET.get('side') == 'evaluation')
                     if version else _evaluation_face(app_name, instance))
        except Exception as exc:
            logger.warning(f"Preview {app_name}/{pk} : face Évaluation indisponible : {exc}")
            after = {}
        try:
            downloads = _downloads(app_name, instance, has_output)
        except Exception as exc:
            logger.warning(f"Preview {app_name}/{pk} : téléchargements indisponibles : {exc}")
            downloads = []
        # Comparer confronte la Sortie à la dernière face qui MONTRE L'ENTRÉE (l'entrée et ses
        # détections dessinées), sinon à l'entrée elle-même.
        base_key = next((key for key, (_meta, d) in reversed(list(faces.items()))
                         if d.get('overlay')), 'input')
        base_data = faces[base_key][1] if base_key in faces else (preview_data if has_input else None)
        cat_base = _mime_category(base_data.get('mime_type')) if base_data else ''
        cat_out = _mime_category(output_data.get('mime_type')) if has_output else ''
        from wama.common.app_registry import app_supports_during_preview
        sides = {
            'has_input': has_input,
            'has_output': has_output,
            # Comparer : deux images (curseur), ou deux VIDÉOS synchronisées (2026-10-05).
            'comparable': bool(base_data and has_output and cat_base == cat_out
                               and cat_base in ('image', 'video')),
            'compare_base': base_key,
            'faces': [meta for meta, _d in faces.values()],
            'after': [meta for meta, _d in after.values()],
            'downloads': downloads,
            # PENDANT : l'app sait-elle montrer sa sortie EN CONSTRUCTION (capacité) vs a-t-elle
            # un partiel MAINTENANT
            'during_capable': not version and app_supports_during_preview(app_name),
            'has_during': bool(during_data),
        }
        side = (request.GET.get('side') or 'input').lower()
        if side == 'latest':
            # La face la plus avancée, à jour — d'une VERSION, rien : elle se regarde telle quelle.
            try:
                side = ('' if version else _latest_side(instance, faces, same_as)) or 'input'
            except Exception as exc:
                logger.warning(f"Preview {app_name}/{pk} : face la plus avancée indisponible : {exc}")
                side = 'input'
            if side == 'output' and not has_output:
                side = 'input'
        if side in faces or side in after:
            data = dict((faces.get(side) or after[side])[1])
            data['side'] = side
        elif side == 'during' and during_data:
            data = dict(during_data)
            data['side'] = 'during'
        elif side == 'output' and has_output:
            data = dict(output_data)
            data['side'] = 'output'
        elif has_input:
            data = dict(preview_data)
            data['side'] = 'input'
        elif has_output:
            # Repli : app à entrée NON-fichier (synthesizer = texte) — l'adapter d'entrée
            # rend None et `dict(None)` faisait un 500 sur ?side=input (constat 03/08).
            data = dict(output_data)
            data['side'] = 'output'
        else:
            data = {'error': "Aucun aperçu disponible pour cet élément", 'side': side}
        # Une PARTITION se grave et se joue dans la visionneuse (2026-11-15) ; une face qui casse
        # n'emporte pas l'aperçu.
        try:
            data = _score_face(app_name, instance, data.get('side'), data,
                               preview_data if has_input else None, output_data,
                               viewer=getattr(request, 'user', None))
        except Exception as exc:
            logger.warning(f"Preview {app_name}/{pk} : partition indisponible : {exc}")
        # Les PISTES du média que montre cette face (2026-11-26, Fabien : « la piste doit suivre le
        # média concerné par la preview ») : les plans d'une vidéo, les parties d'un morceau —
        # lues sur l'ORIGINAL, avant qu'une copie de lecture ne prenne sa place. Et, sur la face
        # qui montre l'AXE de la card (le média de son entrée), les pistes que son app déclare —
        # sous les clés que lit la route de marques de l'élément (`unified_marks`, 2026-11-28).
        shown = _media_rel(data.get('url')) if data.get('url') else None
        if shown and not version:
            from wama.common.utils.media_marks import card_face_marks
            entered = _media_rel(preview_data.get('url')) if has_input else None
            marks = card_face_marks(instance, shown, axis=shown == entered,
                                    retry_failed=not request.GET.get('poll'))
            if marks:
                # Où la page lit leurs lignes — et, pour qui peut MODIFIER l'élément, où elle pose
                # un geste : l'adresse se DIT, la page ne la reconstruit pas.
                from django.urls import reverse
                from .scoping import can_change
                marks['url'] = reverse('common:unified_marks', args=[app_name, pk])
                if can_change(_viewer(request), instance):      # sur elle, ou sur sa version
                    marks['edit_url'] = reverse('common:api_marks_edit', args=[app_name, pk])
                    # …et où défaire / rétablir ses gestes : l'historique de la card (2026-12-09).
                    marks['history_url'] = reverse('common:api_card_history', args=[app_name, pk])
                data['marks'] = marks
        _add_server_peaks(data, poll=bool(request.GET.get('poll')))
        with_playback_copy(data, request)
        data['sides'] = sides
        if version:
            data['version'] = version.number
        return JsonResponse(data)
    except Exception as e:
        logger.error(f"Error generating preview for {app_name}/{pk}: {e}")
        return JsonResponse({'error': str(e)}, status=500)


def with_playback_copy(data, request):
    """Une vidéo que le navigateur ne lit pas — ou un audio qu'il ne POSITIONNE pas juste, un MP3
    (2026-11-18) — est servi par sa COPIE DE LECTURE quand elle existe et est à jour
    (`video_compat`, 2026-10-06) — pour toute face, comparaison comprise. L'original n'est ni lu
    ni touché ici ; le téléchargement le sert toujours. Sans copie : rien ne change. Ne lève
    jamais : un aperçu ne casse pas pour une copie."""
    try:
        kind = str(data.get('mime_type') or '').split('/', 1)[0]
        if kind not in ('video', 'audio'):
            return data
        rel = _media_rel(data.get('url'))
        if not rel:
            return data
        from urllib.parse import quote
        from django.conf import settings
        from wama.common.utils.video_compat import playback_copy_for
        copy = playback_copy_for(rel)
        if copy:
            # Daté comme toute URL de média de l'aperçu (`_versioned`) : une copie REFAITE après
            # le remplacement de l'original garde son nom, le navigateur ne doit pas resservir
            # l'ancienne de son cache.
            media_url = settings.MEDIA_URL or '/media/'
            data['url'] = request.build_absolute_uri(_versioned(media_url + quote(copy)))
            data['mime_type'] = 'audio/mp4' if kind == 'audio' else 'video/mp4'
            data['playback_copy'] = True
    except Exception as exc:
        logger.debug(f"copie de lecture ignorée : {exc}")
    return data


def register_app_preview(app_name: str, model_class, file_field: str = 'input_file',
                         user_field: str = 'user', duration_field: str = None,
                         width_field: str = None, height_field: str = None,
                         properties_field: str = None):
    """
    Convenience function to register an app with common field patterns.

    This creates a simple adapter based on field names and registers it.

    Args:
        app_name: Unique identifier for the app
        model_class: The Django model class
        file_field: Name of the FileField (default: 'input_file')
        user_field: Name of the user field (default: 'user')
        duration_field: Optional name of duration field
        width_field: Optional name of width field
        height_field: Optional name of height field
        properties_field: Optional name of properties field
    """
    from .preview_registry import create_simple_adapter

    adapter = create_simple_adapter(
        file_field=file_field,
        duration_field=duration_field,
        width_field=width_field,
        height_field=height_field,
        properties_field=properties_field
    )

    PreviewRegistry.register(
        app_name=app_name,
        model_class=model_class,
        adapter=adapter,
        file_field=file_field,
        user_field=user_field
    )


# ============================================================================
# App-specific adapters (for apps that need custom logic)
# ============================================================================

def anonymizer_preview_adapter(media, request):
    """Custom adapter for Anonymizer Media model. None once the input file is RELEASED (the
    card keeps its output) — `media.file.url` raised there, and took the whole preview down."""
    from django.utils.encoding import iri_to_uri

    if not media.file:
        return None
    media_url = request.build_absolute_uri(iri_to_uri(media.file.url))
    mime_type, _ = mimetypes.guess_type(media.file.path)

    return {
        "name": os.path.basename(media.file.name),
        "url": media_url,
        "mime_type": mime_type or "video/mp4",
        "duration": media.duration_inMinSec,
        "resolution": f"{media.width}x{media.height}" if media.width and media.height else "",
        "properties": media.properties if hasattr(media, 'properties') else "",
    }


def transcriber_preview_adapter(transcript, request):
    """Custom adapter for Transcriber Transcript model."""
    from django.utils.encoding import iri_to_uri

    if not transcript.audio:
        return {'error': 'No audio file available'}

    audio_url = request.build_absolute_uri(iri_to_uri(transcript.audio.url))
    mime_type, _ = mimetypes.guess_type(transcript.audio.path)

    data = {
        "name": os.path.basename(transcript.audio.name),
        "url": audio_url,
        "mime_type": mime_type or "audio/wav",
    }

    if hasattr(transcript, 'duration_display') and transcript.duration_display:
        data["duration"] = transcript.duration_display

    return data
