"""
source_ingest — Ingest média DÉCLARATIF et COMMUN (hors common/manifests/**).

Comble le trou #14 (WAMA_APP_GENERATION_ROUTE.md §11) : télécharger
`source_url` → FileField n'était pas mutualisé (describer et transcriber
réécrivaient chacun le maillon). Ici l'app DÉCLARE sa spec d'ingest sur le modèle
(attribut de classe `WAMA_INGEST`, stopgap avant la facette manifeste F5) et UN
mécanisme commun fait tout, en réutilisant les primitives communes existantes
(`url_ingest.fetch_url_content`, `video_utils.upload_media_from_url` /
`download_youtube_audio`).

Déclaration (attribut de classe du modèle) :

    class Transcript(models.Model):
        WAMA_INGEST = {
            'source': 'source_url',   # CharField portant l'URL/chemin (défaut 'source_url')
            'target': 'audio',        # FileField cible où sauver le fichier téléchargé
            'mode': 'audio',          # 'audio' | 'media' | 'smart'
            'title_field': 'title',   # (option) rempli avec le titre/nom si vide
            'name_field': 'filename', # (option) rempli avec le basename
            'size_field': 'file_size',# (option) rempli avec la taille en octets
            'duration_field': 'duration',  # (option) la durée du son ou de la vidéo, en secondes
            'derive': 'wama.<app>.tasks._fn',  # (option) champs propres à l'app, cf. plus bas
        }

Modes :
    'audio' : plateformes média → download_youtube_audio (audio yt-dlp) ; sinon → upload_media_from_url
    'media' : upload_media_from_url (tout fichier : image/vidéo/audio/document/archive)
    'smart' : fetch_url_content (page web → `.html` gardé tel quel / média → download + sniff HTML)

QUAND (décision de Fabien, 2026-10-13 — « téléchargement à la création, sans seuil de taille ») :
une URL se télécharge DÈS LA CRÉATION de la card, HORS de la requête — le récepteur `post_save`
branché ici sur tout modèle qui déclare `WAMA_INGEST` met en file la tâche commune
`common.ingest_source` (file `default`, CPU). Une seule règle pour toutes les apps et toutes les
tailles : une page arrive en une seconde, une vidéo de 3 min en une dizaine (mesuré), et aucune
requête n'attend (gunicorn coupe à 120 s). Le lancement garde `ensure_local_input` en tête de
tâche : il rattrape un téléchargement échoué, et ATTEND celui qui est en cours plutôt que de le
refaire (verrou partagé).

`derive` : chemin pointé d'une fonction `derive(instance, path, fname) -> list[str]` qui pose les
champs propres à l'app (la nature du describer, les métadonnées de l'anonymizer) AVANT le save.
DÉCLARÉ ici plutôt que passé par la tâche de l'app : le téléchargement à la création ne passe par
aucune tâche d'app, et la déclaration voyage avec le manifeste (`processing.ingest`). Un chemin
qui ne se résout pas (jumelle aux tâches régénérées) est ignoré, jamais une cause d'échec.
"""
import logging
import os
import tempfile
import shutil
import time

from django.core.files import File

logger = logging.getLogger(__name__)

#: Durée max d'un téléchargement : borne le verrou partagé, donc l'attente du lancement.
LOCK_TTL_S = 2 * 3600
#: Mémoire d'un échec de téléchargement à la création — ce que l'aperçu de l'Entrée affiche.
FAILURE_TTL_S = 7 * 86400


def _download(url, mode, dest_dir):
    """Retourne (chemin_local, titre) selon le mode, via les primitives communes. Le titre est
    celui du média sur sa plateforme, quel que soit le mode ('' pour un fichier servi en HTTP ou
    une page) — c'est lui qui nomme l'entrée (`original_name` de la provenance, lu par le libellé
    commun `batch_identity.element_entry`). Avant le 2026-11-07, seul le mode `audio` le rendait."""
    from wama.common.utils.url_ingest import is_media_platform
    from wama.common.utils.video_utils import upload_media_from_url

    if mode == 'audio' and is_media_platform(url):
        from wama.common.utils.video_utils import download_youtube_audio
        path, title = download_youtube_audio(url, dest_dir)
        return path, (title or '')

    if mode == 'smart' and not is_media_platform(url):
        from wama.common.utils.url_ingest import fetch_url_content
        return fetch_url_content(url, dest_dir), ''

    # 'media', l'audio d'un lien direct, et une plateforme sous 'smart' (un média, jamais une page :
    # la décision que `fetch_url_content` aurait prise, sans perdre le titre).
    return upload_media_from_url(url, dest_dir, with_title=True)


def _original_name(path, title) -> str:
    """Le nom d'origine d'une entrée téléchargée : le titre du média et son extension quand la
    plateforme en donne un (le nom de fichier en est une version abîmée : guillemets, barres
    obliques remplacés), sinon le nom du fichier."""
    fname = os.path.basename(path)
    title = ' '.join(str(title or '').split())
    if not title:
        return fname
    ext = os.path.splitext(fname)[1]
    return f"{title[:255 - len(ext)]}{ext}"          # la colonne `original_name` fait 255


def is_remote(ref) -> bool:
    """Cette entrée est-elle une URL à télécharger (http, https) plutôt qu'un chemin ?"""
    return str(ref or '').strip().lower().startswith(('http://', 'https://'))


def declared_mode(model) -> str:
    """Le mode (`audio` | `smart` | `media`) qu'un modèle d'élément DÉCLARE pour son entrée
    distante (`WAMA_INGEST`), `media` s'il n'en déclare pas — celui qu'une URL destinée à cette
    app doit suivre, même hors de la card (2026-10-20 : le describer garde une page web en `.html`,
    le transcriber prend l'audio d'une plateforme). Lu, jamais redéduit d'une nature."""
    return (getattr(model, 'WAMA_INGEST', None) or {}).get('mode', 'media')


def app_mode(app_id) -> str:
    """Le mode d'une URL destinée à l'app `app_id` : celui que son modèle d'élément déclare
    (`declared_mode`). UNE lecture, pour le nœud d'app du Studio et pour les outils de l'assistant
    (2026-11-16 ; elle vivait dans `studio/services/entries.py`)."""
    from wama.common.utils.detail_registry import DetailRegistry
    return declared_mode((DetailRegistry.get(app_id) or {}).get('model'))


#: La NATURE qu'une URL apporte, selon le mode déclaré — seul `audio` en nomme une (il tire l'audio
#: d'une plateforme) ; `media` et `smart` prennent tout fichier, page comprise.
MODE_NATURES = {'audio': ('audio',)}


def domain_ingest(app_id, domain_id=None) -> dict | None:
    """La déclaration `WAMA_INGEST` du modèle d'élément d'une CARD — celui de la surface de son
    domaine (`app_modes.domain_surface` : l'audio de l'enhancer a son modèle), de l'app quand la
    card n'en nomme pas. None si ce modèle ne télécharge aucune entrée distante."""
    from wama.common.utils.app_modes import domain_surface
    from wama.common.utils.detail_registry import DetailRegistry
    surface = (domain_surface(app_id, domain_id) if domain_id else '') or app_id
    model = (DetailRegistry.get(surface) or DetailRegistry.get(app_id) or {}).get('model')
    return getattr(model, 'WAMA_INGEST', None) or None


def port_url_source(app_id, domain_id, types) -> str:
    """Le champ qui GARDE l'URL du port de travail d'une card ('' : ce port n'offre pas l'import par
    URL) — `WAMA_APP_CONVENTIONS §URL` : la card d'import URL suit la DÉCLARATION (`WAMA_INGEST` du
    modèle de son domaine, sa `source`), jamais un littéral de page. Il faut en plus que la nature
    apportée par le mode soit celle du port : le synthesizer télécharge une VOIX (`mode: 'audio'`,
    cible `voice_reference`), son port de travail prend un TEXTE — une URL posée là serait refusée
    par la ligne de lot (`batch_parsers.line_file_inputs`)."""
    spec = domain_ingest(app_id, domain_id)
    if not spec:
        return ''
    natures = MODE_NATURES.get(spec.get('mode', 'media'))
    if natures is not None and not set(natures) & set(types or ()):
        return ''
    return spec.get('source', 'source_url')


def port_mode(app_id, domain_id, types) -> str:
    """Le mode de téléchargement d'une URL donnée à un PORT (`types` : ses natures) — le mode qui ne
    rapporte QUE les natures du port quand il y en a un (`MODE_NATURES` : `audio` pour un port audio
    — l'audio d'une vidéo YouTube posée sur la mélodie du composer) ; sinon celui que le modèle
    d'élément du domaine DÉCLARE (`domain_ingest`), quand la nature qu'il apporte est celle du port
    (le transcriber prend l'audio d'une plateforme, le describer garde une page) ; `media` à défaut.
    La règle que suivaient à la main les créateurs de l'assistant (`'audio'` pour la mélodie et
    l'audio de l'avatarizer, `'media'` pour une partition ou une image), lue ici pour tout port."""
    types = set(types or ())
    narrow = next((mode for mode, kept in MODE_NATURES.items() if types and types <= set(kept)), None)
    if narrow:
        return narrow
    declared = (domain_ingest(app_id, domain_id) or {}).get('mode', 'media')
    natures = MODE_NATURES.get(declared)
    return declared if natures is None or set(natures) & types else 'media'


def download_to_user(user, url, mode='media') -> str:
    """Télécharge `url` dans l'espace temporaire de `user` et rend son chemin (relatif à
    `MEDIA_ROOT`) — le chemin qu'une désignation reçoit ensuite. `mode` : celui que l'app
    destinataire déclare (`declared_mode`).

    Pour une entrée qui n'est pas encore une card (2026-10-20 : la card d'entrée du Studio, dont
    l'URL est « téléchargée au lancement », comme celle d'un port de la card v4). Mêmes
    primitives que l'ingest d'une card (`_download`), même dépôt que le gestionnaire de fichiers
    (`filemanager.services.enregistrer_fichier_utilisateur`) : le fichier y apparaît comme un
    fichier déposé. Lève `ValueError` sur une adresse qui n'est pas http(s).

    Le fichier du sas se SOUVIENT de son adresse (2026-12-15) : provenance `url` sur son `UserFile`,
    avec le titre du média pour nom — la card qui le désignera en hérite
    (`provenance.designated_origin`), comme celle qui reçoit l'adresse directement."""
    if not is_remote(url):
        raise ValueError(f"Adresse non téléchargeable (http/https attendu) : {url}")
    import mimetypes

    from django.core.files.uploadedfile import UploadedFile

    from wama.filemanager.models import UserFile
    from wama.filemanager.services import enregistrer_fichier_utilisateur
    from wama.common.utils.provenance import record_provenance
    temp_dir = tempfile.mkdtemp()
    try:
        path, title = _download(url.strip(), mode, temp_dir)
        fname = os.path.basename(path)
        with open(path, 'rb') as fh:
            stored = enregistrer_fichier_utilisateur(user, UploadedFile(
                fh, name=fname, size=os.path.getsize(path),
                content_type=mimetypes.guess_type(fname)[0]))
        held = UserFile.objects.filter(pk=stored['id']).first()
        if held is not None:
            record_provenance(held, 'file', kind='url', ref=url.strip(),
                              original_name=_original_name(path, title), source_path=path)
        return stored['path']
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


#: Le mode d'une adresse déposée au sas SANS app destinataire : une page reste une page (`.html`,
#: lisible par l'assistant), un média de plateforme reste un média — la règle de `smart`.
SAS_MODE = 'smart'


def queue_sas_download(user, url) -> str:
    """Met en file le téléchargement d'une ADRESSE dans le sas de `user`, sans créer de card — le
    pendant, pour une adresse, du fichier déposé au sas que l'assistant inspecte puis propose
    (`WAMA_LLM`, décision du 2026-08-29). Hors de la requête (`common.download_to_sas`) ; le fichier
    garde son adresse (`download_to_user`) et l'utilisateur est prévenu à l'arrivée. Rend l'adresse
    retenue ; lève `ValueError` (adresse refusée : schéma, hôte interdit ; ou file des tâches
    injoignable — dit tel quel, jamais une page d'erreur).

    POURQUOI (2026-12-15, décision de Fabien « il faut combler le trou pour les adresses ») : ni la
    page du gestionnaire de fichiers ni l'assistant ne savaient poser une adresse au sas sans créer
    de card. Une SEULE brique pour les deux surfaces (`filemanager:api_fetch_url`,
    `tool_api.fetch_url_to_my_files`)."""
    from wama.common.utils.url_guard import UrlRefusee, verifier_url
    try:
        url = verifier_url(url)
    except UrlRefusee as refused:
        raise ValueError(str(refused)) from refused
    from wama.common.tasks import download_to_sas_task
    try:
        download_to_sas_task.delay(user.pk, url)
    except Exception as exc:                      # broker indisponible (2026-12-16)
        logger.warning("[source_ingest] dépôt au sas non mis en file (%s) : %s", url, exc)
        raise ValueError("Le service des tâches ne répond pas : l'adresse n'a pas été mise en "
                         "file. Réessayez dans un instant.") from exc
    return url


def download_to_sas_now(user_id, url):
    """Le corps de `common.download_to_sas` : télécharge au sas, puis PRÉVIENT — l'arrivée (le nom
    gardé, là où le trouver) ou l'échec (son motif). Ne lève jamais : un échec se dit."""
    from django.contrib.auth import get_user_model

    from wama.common.utils.notifications import notify_in_app
    user = get_user_model().objects.filter(pk=user_id).first()
    if user is None:
        return None
    try:
        path = download_to_user(user, url, SAS_MODE)
    except Exception as exc:
        logger.info("[source_ingest] dépôt au sas échoué (%s) : %s", url, exc)
        # L'adresse sans sa requête (un jeton s'y loge parfois) ; le motif complet reste au journal.
        shown = url.split('?', 1)[0]
        notify_in_app([user], 'sas_download_failed', "Adresse non téléchargée",
                      f"{shown} : {str(exc)[:200]}")
        return None
    # Sans lien : le gestionnaire de fichiers est un volet de toute page, il n'a pas d'adresse.
    notify_in_app([user], 'sas_download_done', "Fichier déposé dans Temp",
                  f"{os.path.basename(path)} — depuis {url.split('?', 1)[0]}. Le gestionnaire de "
                  "fichiers le montre ; l'assistant peut l'analyser et proposer quoi en faire.")
    return path


def _spec(instance):
    return getattr(type(instance), 'WAMA_INGEST', None)


def _source_url(instance, spec) -> str:
    return (getattr(instance, spec.get('source', 'source_url'), '') or '').strip()


def _has_target(instance, spec) -> bool:
    target = getattr(instance, spec['target'], None)
    return bool(target and target.name)


def _key(instance, what='lock') -> str:
    return f"source_ingest:{what}:{instance._meta.label_lower}:{instance.pk}"


def _declared_derive(spec):
    """La fonction `derive` DÉCLARÉE par la spec (chemin pointé), ou None — jamais une erreur."""
    path = spec.get('derive')
    if not path:
        return None
    try:
        from django.utils.module_loading import import_string
        return import_string(path)
    except Exception as exc:
        logger.warning("[source_ingest] derive %s introuvable — ignoré : %s", path, exc)
        return None


def _wait_for_running_download(instance, spec):
    """Un autre processus télécharge cette entrée (verrou pris) : attendre qu'il ait fini, puis
    relire la cible. Rend le nom du fichier s'il est arrivé, None sinon."""
    from django.core.cache import cache
    deadline = time.monotonic() + LOCK_TTL_S
    while cache.get(_key(instance)) and time.monotonic() < deadline:
        time.sleep(1)
    instance.refresh_from_db(fields=[spec['target']])
    target = getattr(instance, spec['target'])
    return target.name if target and target.name else None


def _learn_missing_duration(instance, spec) -> None:
    """La durée DÉCLARÉE (`duration_field`) d'une entrée déjà là, quand personne ne l'a lue — une card née
    d'un double, d'un import dont la page n'a jamais été ouverte. Le découpage d'un audio, l'avancement et la
    durée max en dépendent (2026-12-28 : 112 cards d'évaluation à 0 s). Ne lève jamais."""
    field = spec.get('duration_field')
    if not field or getattr(instance, field, None):
        return
    try:
        from wama.common.utils.media_probe import learn_duration
        learn_duration(instance, getattr(instance, spec['target']).path, field)
    except Exception as exc:
        logger.warning("[source_ingest] durée de %s illisible : %s", instance.pk, exc)


def learn_file_facts(instance, path, fname, *, title='', derive=None, former=None) -> list:
    """Ce que la card SAIT de son fichier d'entrée (`WAMA_INGEST` : nom, taille, titre, durée, et ce que son app en
    DÉRIVE — nature, dimensions, pages), relu de `path` : le fichier vient d'arriver de son adresse, ou d'en
    remplacer un autre (`services/card_inputs`, 2026-12-31). Pose sans enregistrer ; rend les champs touchés.

    `former` : les noms du fichier REMPLACÉ. Un nom ou un titre qui n'était que le sien laisse la place à celui du
    neuf ; un titre donné par la personne reste. Sans lui (une première arrivée), seul un champ vide se remplit."""
    spec, touched = _spec(instance) or {}, []
    names = {str(name) for name in former or () if name}
    names |= {os.path.splitext(name)[0] for name in names}

    def lay(field, value):
        setattr(instance, field, value)
        touched.append(field)

    for key, value in (('name_field', fname), ('title_field', title or fname)):
        field = spec.get(key)
        if field and (not getattr(instance, field, '') or getattr(instance, field) in names):
            lay(field, value)
    if spec.get('size_field'):
        lay(spec['size_field'], os.path.getsize(path))
    # La durée du média, quand le modèle la porte (2026-12-16 : une card de l'Enhancer née d'une
    # URL restait à 0,0 s). Déclarée, jamais déduite de `MediaDurationMixin` : la `duration` du
    # Composer est la durée DEMANDÉE, pas celle de sa référence.
    if spec.get('duration_field'):
        from wama.common.utils.media_probe import learn_duration
        if learn_duration(instance, path, spec['duration_field'], save=False):
            touched.append(spec['duration_field'])
        elif names:                        # celle du fichier remplacé ne vaut pas pour celui-ci
            lay(spec['duration_field'], 0)
    derive = derive or _declared_derive(spec)
    if derive:
        touched.extend(derive(instance, path, fname) or [])
    return list(dict.fromkeys(touched))


def ensure_local_input(instance, *, console=None, derive=None):
    """Si `instance` déclare `WAMA_INGEST` et a une URL dans son champ source mais
    pas de fichier dans son champ target, télécharge et sauve. No-op sinon.

    Idempotent (ne re-télécharge pas si le target a déjà un fichier) et EXCLUSIF : un seul
    processus télécharge une entrée donnée — l'autre attend son résultat (création et lancement
    rapprochés). Réutilisable par toute app : appelé en tête de tâche ET à la création.

    - console : callback optionnel `console(message)` pour journaliser.
    - derive  : hook optionnel `derive(instance, path, fname) -> list[str]` ; à défaut, celui que
      DÉCLARE la spec (`'derive'`).

    Retourne le nom de fichier téléchargé (str) ou None si no-op.
    """
    spec = _spec(instance)
    if not spec:
        return None

    target_field = spec['target']
    mode = spec.get('mode', 'media')
    url = _source_url(instance, spec)
    if _has_target(instance, spec):
        _learn_missing_duration(instance, spec)
        return None
    if not url:
        return None

    from django.core.cache import cache
    if not cache.add(_key(instance), 1, LOCK_TTL_S):
        if console:
            console("Téléchargement de l'entrée déjà en cours — attente de son résultat")
        return _wait_for_running_download(instance, spec)

    temp_dir = tempfile.mkdtemp()
    try:
        # Relu SOUS le verrou : un téléchargement a pu finir entre la lecture de l'appelant et ici.
        instance.refresh_from_db(fields=[target_field])
        if _has_target(instance, spec):
            return None
        path, title = _download(url, mode, temp_dir)
        fname = os.path.basename(path)
        target = getattr(instance, target_field)

        with open(path, 'rb') as fh:
            target.save(fname, File(fh), save=False)
        update_fields = [target_field, *learn_file_facts(instance, path, fname, title=title, derive=derive)]
        instance.save(update_fields=update_fields)
        cache.delete(_key(instance, 'failed'))
        # Provenance (troisième site annoncé par `utils/provenance.py`, câblé le 2026-09-22) :
        # l'entrée matérialisée se souvient de son URL. Ne fait jamais échouer le geste.
        from wama.common.utils.provenance import record_provenance
        record_provenance(instance, target_field, kind='url', ref=url,
                          original_name=_original_name(path, title), source_path=path)
        if console:
            console(f"Média téléchargé depuis l'URL : {fname}")
        return fname
    finally:
        cache.delete(_key(instance))
        shutil.rmtree(temp_dir, ignore_errors=True)


def ingest_state(instance):
    """Ce que l'Entrée d'une card peut dire de sa SOURCE distante tant que le fichier manque :
    `{'url', 'state': 'downloading'|'failed', 'error'}`, ou None (pas d'URL, ou fichier là).
    Lu par l'aperçu commun — la card montrait « Aucun aperçu » et rien d'autre."""
    spec = _spec(instance)
    if not spec:
        return None
    url = _source_url(instance, spec)
    if not url or _has_target(instance, spec):
        return None
    try:
        from django.core.cache import cache
        error = cache.get(_key(instance, 'failed')) or ''
    except Exception:
        error = ''
    return {'url': url, 'state': 'failed' if error else 'downloading', 'error': error}


def ingest_now(instance):
    """Le téléchargement DE CRÉATION (tâche `common.ingest_source`) : `ensure_local_input`, avec
    le journal dans la console de l'utilisateur, et un échec MÉMORISÉ pour l'aperçu de l'Entrée
    au lieu d'être perdu (le lancement retentera)."""
    app = instance._meta.app_label
    user_id = getattr(instance, 'user_id', None)

    def console(message, level='info'):
        if not user_id:
            return
        try:                                       # journaliser ne fait jamais échouer le geste
            from wama.common.utils.console_utils import line_address, push_console_line
            app_name, domain = line_address(app, instance)
            push_console_line(user_id, message, level=level, app=app_name, domain=domain)
        except Exception:
            logger.debug("[source_ingest] console indisponible", exc_info=True)

    try:
        return ensure_local_input(instance, console=console)
    except Exception as exc:
        from django.core.cache import cache
        cache.set(_key(instance, 'failed'), str(exc)[:500], FAILURE_TTL_S)
        console(f"Échec du téléchargement de l'entrée ({_source_url(instance, _spec(instance))}) : "
                f"{exc} — il sera retenté au lancement", level='error')
        logger.warning("[source_ingest] %s#%s : %s", instance._meta.label, instance.pk, exc)
        return None


def schedule_ingest(instance) -> bool:
    """Met en file le téléchargement de l'entrée d'une card dont la source est une URL http(s)
    et la cible vide. Rend True si une tâche part. Ne lève jamais : une création n'échoue pas
    pour un téléchargement. UNE mise en file par (card, URL) pendant 10 min : le récepteur passe
    à chaque enregistrement, la file ne voit que le premier."""
    spec = _spec(instance)
    if not spec or instance.pk is None:
        return False
    url = _source_url(instance, spec)
    if not is_remote(url) or _has_target(instance, spec):
        return False
    try:
        import hashlib

        from django.core.cache import cache
        from django.db import transaction

        from wama.common.tasks import ingest_source_task
        digest = hashlib.sha1(url.encode('utf-8')).hexdigest()[:16]
        if not cache.add(f"{_key(instance, 'queued')}:{digest}", 1, 600):
            return False
        cache.delete(_key(instance, 'failed'))
        label, name, pk = instance._meta.app_label, instance._meta.model_name, instance.pk
        # `on_commit` et pas `delay()` direct : créée dans une transaction (lot, import), la card
        # n'existe pas encore pour le worker. Hors transaction, on_commit s'exécute aussitôt.
        transaction.on_commit(lambda: ingest_source_task.delay(label, name, pk))
        return True
    except Exception as exc:                      # broker indisponible, etc.
        logger.debug("[source_ingest] mise en file ignorée (%s) — le lancement téléchargera", exc)
        return False


_connected = []


def _on_saved(sender, instance, created, update_fields=None, **kwargs):
    """Récepteur `post_save` : une card qui NAÎT avec une URL, ou dont l'URL change, voit son
    entrée téléchargée tout de suite. Un enregistrement qui ne touche pas à la source
    (progression, statut : `update_fields`) est ignoré."""
    spec = _spec(instance)
    if not spec:
        return
    if update_fields is not None and spec.get('source', 'source_url') not in update_fields:
        return
    schedule_ingest(instance)


def register_source_ingest_receivers():
    """Branche le récepteur sur tout modèle qui DÉCLARE `WAMA_INGEST` — aucune app n'écrit rien.
    Appelé depuis `CommonConfig.ready()`, comme la copie de lecture et l'enrichissement de prompt."""
    from django.apps import apps as django_apps
    from django.db.models.signals import post_save
    for model in django_apps.get_models():
        spec = getattr(model, 'WAMA_INGEST', None)
        if not spec or model in _connected:
            continue
        if not any(f.name == spec.get('source', 'source_url') for f in model._meta.get_fields()):
            continue                     # spec sans son champ source (modèle généré ancien)
        post_save.connect(_on_saved, sender=model,
                          dispatch_uid=f'source_ingest:{model._meta.label}')
        _connected.append(model)
