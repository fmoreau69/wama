"""
Le GESTE « ranger une sortie d'app dans ma médiathèque » — brique COMMUNE.

POURQUOI cette brique existe (mesuré le 2026-09-11). Le geste existait déjà, mais **écrit trois
fois** et seulement dans 2 apps sur 10 :
  • `composer/views.py` (`export_to_library`) et sa jumelle `composer_01` — route RETIRÉE le
    2026-09-18 (`REMOVAL_LEDGER R65`) : elle déléguait ici depuis le 12/09, son seul savoir
    (musique ou bruitage) est désormais DÉCLARÉ par l'app (`result_role`) ;
  • le synthesizer (création d'asset `voice` en ligne, encore autrement) — il appelle
    `add_file_to_library` depuis le 2026-09-30.
C'est exactement la duplication que la règle `common/` vise — et la conséquence est pire qu'une
redite : **huit apps n'ont pas le geste du tout**.

⭐ CE QUE CETTE BRIQUE FAIT MIEUX QUE LES TROIS COPIES : elle **ne construit aucun chemin**. La
version composer fabrique `media_library/<uid>/audio` à la main (`os.makedirs` + `shutil.copy2`),
donc elle fige la FORME du stockage dans une app. Ici on assigne un `File` et c'est
`UserAsset.file.upload_to` (`UploadToUserPath('media_library', 'assets')`) qui décide où il va.
Conséquence directe : le jour où le domicile utilisateur change — chiffrement des dossiers, par
exemple — cette brique suit sans une ligne, là où les copies devront être retrouvées une par une.

CE QU'ELLE NE DEVINE PAS. Le RÔLE d'un asset (`asset_type`) n'est pas dérivable du fichier :
`.mp3` peut être une voix, une musique ou un bruitage. La règle du pivot assistant s'applique
donc ici aussi — *le rôle est FOURNI, jamais deviné*. On ne tranche tout seul que lorsqu'un seul
rôle est admissible pour l'extension ; sinon on REND les candidats et on laisse choisir.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


def enrich_asset_from_file(asset) -> None:
    """Ce que le FICHIER dit de l'asset — MIME, taille, et les `attributes` que la sonde commune
    sait lire (`media_probe.probe_media` : un objet 3D livre format / faces / rig / animations ;
    demain une voix sa durée). Posé à l'INGEST, quel que soit le chemin d'entrée (dépôt, rangement
    d'une sortie d'app, fournisseur) : c'est ce qui remplit la déclaration A′ sans formulaire.
    Fail-safe : une sonde qui échoue laisse l'asset tel quel. N'enregistre pas."""
    from wama.common.utils.media_probe import probe_media
    from wama.common.utils.mime_utils import guess_mime_type

    try:
        chemin = asset.file.path
    except Exception:
        return
    if not asset.mime_type:
        asset.mime_type = guess_mime_type(chemin) or ''
    try:
        asset.file_size = asset.file_size or asset.file.size
    except Exception:
        pass
    from .natures import ASSET_NATURES
    reader = ATTRIBUTE_READERS.get(getattr(ASSET_NATURES.get(asset.asset_type), 'reader', ''))
    try:
        sonde = {'attributes': reader(chemin)} if reader else probe_media(chemin) or {}
    except Exception:
        sonde = {}
    lus = sonde.get('attributes') or {}
    if lus:
        asset.attributes = {**lus, **(asset.attributes or {})}   # ce que l'utilisateur a saisi prime
    if sonde.get('duration') and not asset.duration:
        asset.duration = sonde['duration']


def candidate_asset_types(nom_fichier: str) -> list:
    """Rôles d'asset admissibles pour cette extension, dans l'ordre de `ASSET_TYPES`.

    Lu depuis `ALLOWED_EXTENSIONS` — la politique d'acceptation de la médiathèque, jamais une
    seconde table ; une nature qu'on CHOISIT (`Nature.chosen_only`) ne se propose pas. Rend `[]` si aucune extension ne convient (le geste ne s'offre alors pas).
    """
    from .models import ALLOWED_EXTENSIONS, ASSET_TYPES
    from .natures import ASSET_NATURES

    ext = (nom_fichier or '').rsplit('.', 1)[-1].lower() if '.' in (nom_fichier or '') else ''
    if not ext:
        return []
    return [t for t, _ in ASSET_TYPES
            if ext in ALLOWED_EXTENSIONS.get(t, []) and not ASSET_NATURES[t].chosen_only]


class LibraryAddRefused(ValueError):
    """Ajout refusé (nature inconnue, format non admis, nom déjà pris, déplacement impossible) —
    le message est lisible tel quel par l'utilisateur ; `status` est le code HTTP qui le dit
    (409 pour un nom déjà pris, 400 sinon)."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


#: Comment on atteint chaque PIVOT déclaré par une nature (`natures.Nature.pivot`). Un pivot sans
#: convertisseur ici ne peut pas porter de `to_pivot` : `_converted_to_pivot` le refuserait.
def _audio_to_wav(src: str, dst: str) -> None:
    from wama.common.utils.audio_decode import transcode_to_wav
    transcode_to_wav(src, dst, target_sr=None)     # fréquence d'origine, mono PCM 16 bits


def _maps_to_glb(src: str, dst: str) -> None:
    from wama.common.utils.material3d import MaterialError, pack_material
    try:
        pack_material(src, dst)
    except MaterialError as exc:
        raise LibraryAddRefused(str(exc)) from exc


def _archive_to_glb(src: str, dst: str) -> None:
    from wama.common.utils.object3d import Object3dError, prepare_object
    try:
        prepare_object(src, dst, 'glb', timeout=OBJECT_SECONDS)
    except Object3dError as exc:
        raise LibraryAddRefused(str(exc)) from exc


#: Un ajout se fait pendant que la personne attend : un objet plus lourd se prépare dans le Converter.
OBJECT_SECONDS = 90

#: Par PIVOT ; une nature dont le `.zip` se lit autrement a son convertisseur À ELLE, sous sa clé.
PIVOT_CONVERTERS = {'wav': _audio_to_wav, 'material': _maps_to_glb, 'object3d': _archive_to_glb}


def _read_material(path) -> dict:
    from wama.common.utils.material3d import material_facts
    return material_facts(path)


#: Qui lit les attributs d'une nature que la sonde commune ne reconnaît pas (`natures.Nature.reader`). Un fichier
#: où il ne lit RIEN n'est pas de cette nature : l'ajout le refuse.
ATTRIBUTE_READERS = {'material': _read_material}


def _converted_to_pivot(uploaded, source, filename: str, asset_type: str, pivot: str):
    """Le fichier reçu, réécrit dans le `pivot` de sa nature — rendu comme un fichier TÉLÉVERSÉ
    (`ContentFile` nommé `<stem>.<pivot>`), que `add_file_to_library` enregistre comme les autres.
    Lève `LibraryAddRefused` si le pivot n'a pas de convertisseur ou si la conversion échoue."""
    import os
    import shutil
    import tempfile
    from pathlib import Path

    from django.core.files.base import ContentFile

    convert = PIVOT_CONVERTERS.get(asset_type) or PIVOT_CONVERTERS.get(pivot)
    if convert is None:
        raise LibraryAddRefused(f"Aucun convertisseur vers .{pivot} : format non admis.")
    stem = Path(filename).stem
    with tempfile.TemporaryDirectory(prefix='wama_pivot_') as tmp:
        src = os.path.join(tmp, 'in' + Path(filename).suffix.lower())
        if uploaded is not None:
            with open(src, 'wb') as out:
                for chunk in uploaded.chunks():
                    out.write(chunk)
        else:
            shutil.copyfile(str(source), src)
        dst = os.path.join(tmp, f'out.{pivot}')
        try:
            convert(src, dst)
            with open(dst, 'rb') as fh:
                data = fh.read()
        except LibraryAddRefused:                     # le convertisseur dit lui-même ce qui manque
            raise
        except Exception as exc:
            logger.warning("[media_library] conversion vers %s échouée (%s) : %s", pivot, filename, exc)
            raise LibraryAddRefused(f"Le fichier n'a pas pu être converti en .{pivot} "
                                    f"(fichier illisible ou vide ?).")
    if not data:
        raise LibraryAddRefused(f"La conversion en .{pivot} n'a rien produit (fichier vide ?).")
    return ContentFile(data, name=f'{stem}.{pivot}')


def _estimate_spoken_language(path):
    """(langue, confiance) entendue — faster-whisper `tiny` sur CPU, la brique du transcriber. Son
    modèle est une ligne du catalogue (`spoken_language.MODEL_KEY`, 2026-11-02) : absent, la brique
    REFUSE et l'estimation s'abstient — rien n'est téléchargé dans une requête, et une installation
    ne s'attend pas dans une page."""
    from wama.common.utils.audio_decode import decode_audio
    from wama.common.utils.spoken_language import SAMPLE_RATE, detect_spoken_language
    audio, _ = decode_audio(path, target_sr=SAMPLE_RATE)
    return detect_spoken_language(audio)


def _estimate_voice_gender(path):
    """(genre, None) que la hauteur de voix fait entendre — '' dans la zone grise."""
    from wama.common.tts.voice_refs import estimate_voice_gender
    return estimate_voice_gender(path), None


#: Les estimateurs qu'une nature peut NOMMER (`natures.Attr.estimate`) — chacun rend
#: `(valeur, confiance | None)` depuis un fichier. Ajouter un estimateur = une entrée ici et un nom
#: dans la déclaration ; ni la card, ni la vue n'ont à l'apprendre.
ATTRIBUTE_ESTIMATORS = {
    'spoken_language': _estimate_spoken_language,
    'voice_gender': _estimate_voice_gender,
}


#: En dessous, une estimation n'est PAS proposée : mesuré le 2026-09-30 sur les 22 voix de
#: référence, la seule langue fausse (« ru » pour une voix française) l'était à 0,43, les justes les
#: moins sûres à 0,58 et 0,69 — un seuil à 0,7 en aurait perdu deux, 0,5 n'écarte que l'erreur.
PROPOSAL_MIN_CONFIDENCE = 0.5


def estimate_attributes(asset_type: str, path) -> dict:
    """Ce qu'on peut PROPOSER des attributs demandés à l'ajout (`on_add` + `estimate`) en écoutant
    le fichier (2026-09-30, demande de Fabien : « le déterminer et le proposer, pour que ce soit
    proche des infos qu'il rentrera »). Rend `{clé: {'value', 'confidence', 'label'}}` ; une
    estimation qui échoue, qui ne tranche pas, ou dont la valeur sort du vocabulaire déclaré est
    simplement ABSENTE — une proposition fausse serait pire qu'aucune."""
    from .natures import ASSET_NATURES
    proposals = {}
    for key, attr in ASSET_NATURES[asset_type].attributes.items():
        estimator = ATTRIBUTE_ESTIMATORS.get(attr.estimate) if attr.on_add else None
        if estimator is None:
            continue
        try:
            value, confidence = estimator(path)
        except Exception as exc:
            logger.info('[media_library] estimation %s.%s impossible : %s', asset_type, key, exc)
            continue
        known = attr.choices or tuple(attr.labels)
        if not value or (known and value not in known):
            continue
        if confidence is not None and confidence < PROPOSAL_MIN_CONFIDENCE:
            continue
        proposals[key] = {'value': value, 'label': attr.labels.get(value, value),
                          'confidence': round(confidence, 2) if confidence is not None else None}
    return proposals


def _stated_on_add(asset_type, attributes, license, author, source_url):
    """Ce que la personne DIT du fichier à l'ajout (2026-09-30, décision de Fabien) : les
    attributs que sa nature demande (`Attr.on_add` — langue, âge, genre d'une voix) et la
    PROVENANCE d'un extrait qui n'est pas d'elle (licence, auteur, page d'origine). Validés
    AVANT toute écriture ; un attribut non demandé à l'ajout est ignoré (la sonde, ou
    « Modifier », en décide). Rend `(attributs, champs de provenance)`."""
    from .natures import ASSET_NATURES, normalize_attributes
    asked = {k for k, a in ASSET_NATURES[asset_type].attributes.items() if a.on_add}
    try:
        stated = normalize_attributes(asset_type, {k: v for k, v in (attributes or {}).items()
                                                   if k in asked})
    except ValueError as exc:
        raise LibraryAddRefused(f'Attribut refusé : {exc}')
    return stated, {'license': (license or '').strip()[:100], 'author': (author or '').strip()[:200],
                    'source_url': checked_source_url(source_url)}


def checked_source_url(source_url) -> str:
    """La page d'origine d'un extrait, validée : http(s) seulement — l'audit des licences
    l'affiche en lien. Lève `LibraryAddRefused`. Appelée par le geste d'ajout, et AVANT de
    télécharger quoi que ce soit par l'import depuis une banque (2026-12-15 : une adresse
    `javascript:` y était refusée après le téléchargement)."""
    from django.core.exceptions import ValidationError
    from django.core.validators import URLValidator
    source_url = (source_url or '').strip()
    if source_url:
        try:
            URLValidator(schemes=['http', 'https'])(source_url)
        except ValidationError:
            raise LibraryAddRefused(f"Adresse d'origine invalide : {source_url}")
    return source_url


@dataclass(frozen=True)
class LibraryAddQueued:
    """Ce que rend `add_file_to_library` quand la copie part en TÂCHE DE FOND (un fichier de dossier
    connecté, décision de Fabien du 2026-12-23 : une vidéo de plusieurs Go ne tient pas une requête) :
    les contrôles sont faits, l'asset naîtra au worker et la personne sera prévenue."""
    name: str
    asset_type: str
    message: str


def _checked_add(user, asset_type: str, filename: str, name: str, attributes, license, author,
                 source_url):
    """Les contrôles de l'ajout qui ne lisent pas le fichier — nature, extension admise, nom pris,
    attributs et provenance dits — faits AVANT toute écriture, y compris avant de mettre une copie en
    file. Rend `(nom de l'asset, extension, attributs, provenance)` ; lève `LibraryAddRefused`."""
    from pathlib import Path

    from .models import ASSET_TYPES, UserAsset
    from .natures import admitted_on_add
    if asset_type not in dict(ASSET_TYPES):
        raise LibraryAddRefused(f"Type d'asset invalide : « {asset_type} ». "
                                f"Valides : {', '.join(dict(ASSET_TYPES))}")
    ext = Path(filename).suffix.lstrip('.').lower()
    admis = admitted_on_add(asset_type)
    if ext not in admis:
        raise LibraryAddRefused(f"Extension .{ext} non admise pour « {asset_type} ». "
                                f"Formats : {', '.join(admis)}")
    asset_name = (name or '').strip() or Path(filename).stem
    if taken := name_taken(user, asset_name, asset_type):
        raise LibraryAddRefused(taken, status=409)
    stated, provenance = _stated_on_add(asset_type, attributes, license, author, source_url)
    return asset_name, ext, stated, provenance


def _is_of_its_nature(asset_type: str, uploaded, source) -> bool:
    """Le fichier donné DANS le format rangé est-il bien de cette nature ? Vrai pour une nature que son extension
    suffit à dire ; sinon son lecteur le lit (`Nature.reader`) : un `.glb` d'objet n'est pas une matière."""
    import tempfile

    from .natures import ASSET_NATURES
    reader = ATTRIBUTE_READERS.get(ASSET_NATURES[asset_type].reader)
    if reader is None:
        return True
    if uploaded is None:
        return bool(reader(str(source)))
    from pathlib import Path
    with tempfile.TemporaryDirectory(prefix='wama_nature_') as tmp:
        seen = Path(tmp) / f'in{Path(uploaded.name).suffix.lower()}'
        with open(seen, 'wb') as out:
            for chunk in uploaded.chunks():
                out.write(chunk)
        uploaded.seek(0)
        return bool(reader(str(seen)))


def add_file_to_library(user, asset_type: str, *, uploaded=None, source=None, name: str = '',
                        description: str = '', tags: str = '', attributes=None,
                        license: str = '', author: str = '', source_url: str = '',
                        background: bool = True):
    """Ajoute UN fichier à la médiathèque de `user`, comme asset de la nature `asset_type`.

    LE geste d'ajout (2026-09-29), partagé par la card d'entrée de la page médiathèque
    (`api_upload`) et l'outil de l'assistant (`tool_api.add_to_media_library`), qui l'écrivait
    seul. Deux provenances :
      • `uploaded` — un fichier TÉLÉVERSÉ depuis le poste : il est enregistré par le champ
        (`upload_to`), comme avant ;
      • `source`   — un fichier de l'ARBRE de l'utilisateur (temporaire, sortie d'app, glissé
        depuis l'explorateur) : il est DÉPLACÉ dans la médiathèque et ses porteurs le suivent
        (`move_into_library`, décision de Fabien du 2026-09-27 — D24). L'appelant a confiné le
        chemin ; le fichier d'un AUTRE (asset système, partagé, entrée d'une card reçue) est REFUSÉ
        ici, quel que soit l'appelant, comme un fichier déjà dans la médiathèque (409).
        Un fichier de DOSSIER CONNECTÉ (hors des médias) est COPIÉ, jamais déplacé (2026-12-22), en
        TÂCHE DE FOND (2026-12-23) : rend alors `LibraryAddQueued` (`background=False` : la tâche).
    La nature n'est JAMAIS devinée : elle est fournie (l'onglet ouvert, le rôle demandé). Le nom
    par défaut est celui du fichier. Rend l'asset ; lève `LibraryAddRefused` avec un motif."""
    import os
    from pathlib import Path

    from .models import ALLOWED_EXTENSIONS, UserAsset
    from .natures import ASSET_NATURES

    from django.conf import settings
    filename = uploaded.name if uploaded is not None else Path(str(source)).name
    if source is not None and Path(settings.MEDIA_ROOT).resolve() not in Path(str(source)).resolve().parents:
        # Un fichier HORS des médias de WAMA — celui d'un dossier connecté, ou celui que l'entrée POINTÉE
        # d'une card désigne par un lien (2026-12-21) — est COPIÉ, jamais déplacé : la médiathèque garde
        # ses fichiers en local, jamais en distant (décision de Fabien du 2026-12-22), et le fichier de
        # l'utilisateur reste dans son dossier. Il entre comme un fichier téléversé (`upload_to`).
        resolved = Path(str(source)).resolve()
        if background:
            # La copie part en TÂCHE DE FOND (décision de Fabien du 2026-12-23), comme la copie au
            # partage : ce qui se refuse sans lire le fichier se refuse ICI, avant la file.
            asset_name = _checked_add(user, asset_type, filename, name, attributes, license, author,
                                      source_url)[0]
            if not resolved.is_file() or not os.access(resolved, os.R_OK):
                raise LibraryAddRefused(f"« {filename} » ne se lit pas dans le dossier connecté.")
            from django.db import transaction

            from .tasks import add_connected_file_task
            fields = {'name': asset_name, 'description': description, 'tags': tags,
                      'attributes': attributes or {}, 'license': license, 'author': author,
                      'source_url': source_url}
            transaction.on_commit(lambda: add_connected_file_task.delay(
                user.pk, asset_type, str(resolved), fields))
            return LibraryAddQueued(asset_name, asset_type,
                                    f"Copie de « {asset_name} » dans votre médiathèque en cours ; "
                                    f"vous serez prévenu à la fin.")
        try:
            handle = open(resolved, 'rb')
        except OSError as exc:
            raise LibraryAddRefused(f"« {filename} » ne se lit pas dans le dossier connecté : "
                                    f"{exc.strerror or exc}")
        with handle:
            from django.core.files import File
            asset = add_file_to_library(user, asset_type, uploaded=File(handle, name=filename), name=name,
                                        description=description, tags=tags, attributes=attributes,
                                        license=license, author=author, source_url=source_url)
        # Son ORIGINE est l'adresse du dossier connecté (`mounts/<id>/…`, 2026-12-26), jamais un chemin
        # du disque : un fichier hors de tout dossier connecté de ce compte n'en écrit pas.
        from wama.common.services.user_files import mount_address
        address = mount_address(resolved, user.pk)[0]
        if address:
            _record_origin(asset, path=address, gesture='library.add_connected', user=user)
        return asset
    rel = ''
    if source is not None:
        # Un fichier des médias ne se DÉPLACE que s'il est dans l'arbre de CET utilisateur, et pas déjà un
        # asset — la règle de la card d'ajout de la page, écrite ici pour TOUT appelant (revérification du
        # 2026-12-22 : l'outil de l'assistant ne la portait pas, et `readable_by` lui laissait désigner
        # l'entrée d'une card reçue en partage, ou tout fichier pour un administrateur : le fichier
        # d'autrui partait dans la médiathèque de l'appelant, et la card d'autrui avec lui).
        from wama.common.utils.media_paths import in_user_home
        rel = Path(str(source)).resolve().relative_to(Path(settings.MEDIA_ROOT).resolve()).as_posix()
        if not in_user_home(rel, user.id):
            raise LibraryAddRefused("Seul un fichier de votre espace rejoint votre médiathèque ; "
                                    "un asset partagé ou système se désigne depuis une card.")
        if UserAsset.objects.filter(file=rel).exists():
            raise LibraryAddRefused('Ce fichier est déjà dans la médiathèque.', status=409)
    asset_name, ext, stated, provenance = _checked_add(user, asset_type, filename, name, attributes,
                                                       license, author, source_url)
    allowed = ALLOWED_EXTENSIONS.get(asset_type, [])
    nature = ASSET_NATURES[asset_type]

    if ext not in allowed:
        # Admis À CONDITION d'être converti vers le pivot de la nature (`to_pivot`) : le fichier
        # RANGÉ est toujours dans un format stocké. L'original n'est ni déplacé ni gardé — il
        # n'était qu'un transport (un enregistrement de navigateur, un fichier de dictaphone).
        uploaded, source = _converted_to_pivot(uploaded, source, filename, asset_type, nature.pivot), None
        filename = uploaded.name
    elif not _is_of_its_nature(asset_type, uploaded, source):
        raise LibraryAddRefused(f"« {filename} » n'est pas un fichier « {nature.label} » : ajoutez-le sous sa "
                                f"nature, ou déposez .{', .'.join(nature.to_pivot)}.")

    if uploaded is not None:
        asset = UserAsset.objects.create(user=user, name=asset_name, asset_type=asset_type,
                                         file=uploaded, description=description, tags=tags,
                                         attributes=stated, **provenance)
    else:
        asset = UserAsset.objects.create(user=user, name=asset_name, asset_type=asset_type,
                                         description=description, tags=tags,
                                         attributes=stated, **provenance)
        if move_into_library(asset, Path(str(source)), filename) is None:
            asset.delete()
            raise LibraryAddRefused("Ajout impossible : le fichier n'a pas pu rejoindre la médiathèque.")
    if rel:
        # Écrit APRÈS le déplacement : `repoint` ne doit pas emmener l'adresse d'origine. Un fichier
        # CONVERTI vers le pivot vient aussi de l'espace de l'utilisateur (2026-12-26).
        _record_origin(asset, path=rel, gesture='library.add_file', user=user)
    # MIME, taille et `attributes` lus du FICHIER (sonde commune), quel que soit le chemin d'entrée.
    enrich_asset_from_file(asset)
    asset.save(update_fields=['mime_type', 'file_size', 'attributes', 'duration'])
    return asset


def add_connected_in_background(user_id, asset_type: str, source: str, fields: dict) -> dict:
    """Le corps de la tâche `media_library.add_connected_file` (2026-12-23) : COPIE le fichier de
    dossier connecté dans la médiathèque par le geste d'ajout (`background=False`), puis PRÉVIENT la
    personne dans TOUS les cas — ajouté, refusé (le nom pris entre-temps, le dossier déconnecté), ou
    erreur inattendue —, comme la copie au partage (`sharing.copy_in_background`) ; la notification
    mène à la médiathèque. Rend `{'asset', 'error'}`."""
    from django.contrib.auth import get_user_model
    from django.urls import reverse

    from wama.common.utils.notifications import notify_in_app
    user = get_user_model().objects.filter(pk=user_id).first()
    if user is None:
        return {'asset': None, 'error': 'compte introuvable'}
    name = fields.get('name') or source.rsplit('/', 1)[-1]

    def tell(kind, title, body, asset=None):
        notify_in_app([user], kind, title, body=body, url=reverse('media_library:index'),
                      app='media_library', item=asset)
    try:
        asset = add_file_to_library(user, asset_type, source=source, background=False, **fields)
    except LibraryAddRefused as exc:
        tell('connected_copy_failed', f"Ajout à la médiathèque refusé : {name}",
             f"{exc} Le fichier est resté dans votre dossier connecté.")
        return {'asset': None, 'error': str(exc)}
    except Exception as exc:
        tell('connected_copy_failed', f"Ajout à la médiathèque interrompu : {name}",
             f"Erreur inattendue ({type(exc).__name__}). Le fichier est resté dans votre dossier connecté.")
        raise
    tell('connected_copy_done', f"Ajouté à la médiathèque : {asset.name}",
         "Le fichier de votre dossier connecté est copié dans votre médiathèque ; l'original reste "
         "dans son dossier.", asset=asset)
    return {'asset': asset.pk, 'error': ''}


def admissible_roles(detail: dict, nom_fichier: str) -> list:
    """Les rôles que le geste PROPOSE pour cette sortie — et donc les seuls qu'il accepte.

    Deux filtres, dans l'ordre (décision Fabien, 2026-09-18 : « filtrer par rôle, au commun,
    pour toutes les apps ») :
      ① l'EXTENSION : `candidate_asset_types` (la politique d'acceptation de la médiathèque) ;
      ② le RÔLE DÉCLARÉ par l'app dans son détail canonique (`result_role`) : s'il est admis
         pour l'extension, il est le SEUL proposé — le composer sait qu'une musique est une
         musique, l'utilisateur n'a pas à le redire. S'il n'est PAS admis (une déclaration
         périmée, un format inattendu), il est IGNORÉ et l'utilisateur choisit : le menu ne
         propose jamais ce que le POST refuserait, et une déclaration fausse ne bloque rien.
    Ne devine toujours pas : sans déclaration, tous les candidats de l'extension restent.
    """
    candidats = candidate_asset_types(nom_fichier)
    declare = (detail or {}).get('result_role') or ''
    if declare and declare in candidats:
        return [declare]
    return candidats


def _document_formats(app: str) -> list:
    """Formats de RENDU offerts par une app late-binding pour la médiathèque : ceux que son
    bouton ⬇ déclare (`export_formats`), restreints à ce que la nature `document` ACCEPTE
    (srt, vtt, json ne sont pas des documents de médiathèque). Ordre = celui du ⬇."""
    from wama.common.utils.export_formats import entries_for_app

    from .models import ALLOWED_EXTENSIONS
    admis = set(ALLOWED_EXTENSIONS.get('document', []))
    return [e['value'] for e in entries_for_app(app) if e['value'] in admis]


def export_choices(app: str, detail: dict) -> list:
    """Les CHOIX que le geste propose pour cette sortie — `[{key, label, asset_type, format}]`.

    DEUX archétypes d'app (`WAMA_APP_CONVENTIONS §6.4`), un seul geste :
      • **early-binding** (composer, imager, enhancer, anonymizer, converter…) : le fichier est
        DÉJÀ rendu (`apply_inline_conversion` l'a converti à la génération) ; le choix est le
        RÔLE — `admissible_roles` (extension, puis rôle déclaré par l'app) ; `format` vide ;
      • **late-binding** (transcriber, describer, reader) : le master est un TEXTE et le fichier
        n'existe qu'une fois rendu ; le choix est le FORMAT — ceux du bouton ⬇, rendus par le
        MÊME builder que lui (`export_builder_for`), et l'asset est toujours un `document`.
        Sans master (`result_text`) ni builder déclaré : rien à proposer.
    Mesuré le 2026-09-18 : sans cette branche le menu disait « rien à ranger » sur un
    transcript TERMINÉ — le geste était mort pour trois apps sur dix.
    """
    from wama.common.utils.export_formats import VOCABULARY, export_builder_for, is_late_binding

    from .models import ASSET_TYPES
    libelles = dict(ASSET_TYPES)
    detail = detail or {}

    if is_late_binding(app):
        if not detail.get('result_text') or export_builder_for(app) is None:
            return []
        return [{'key': fmt, 'asset_type': 'document', 'format': fmt,
                 'label': f"{libelles.get('document', 'Document')} · "
                          f"{(VOCABULARY.get(fmt) or {}).get('label', fmt.upper())}"}
                for fmt in _document_formats(app)]

    chemin, souci = _fichier_resultat(detail)
    if souci:
        return []
    return [{'key': role, 'asset_type': role, 'format': '', 'label': libelles.get(role, role)}
            for role in admissible_roles(detail, chemin.name)]


def _late_stem(app: str, pk: int, instance, detail: dict) -> str:
    """Souche du nom d'un rendu late-binding — celle du téléchargement (`rendered_stem`)."""
    from pathlib import Path

    from wama.common.utils.export_formats import rendered_stem
    return rendered_stem(app, instance, Path((detail or {}).get('source_file') or '').name)


def _fichier_resultat(detail: dict):
    """Chemin réel du RÉSULTAT depuis le schéma canonique, confiné sous MEDIA_ROOT.

    Le contrat canonique rend `result_file` sous forme d'URL (`build_detail`). On la ramène en
    chemin relatif puis on passe par LA brique de confinement — jamais un `os.path.join` maison :
    c'est une entrée qui vient d'une donnée, donc une surface à garder.
    """
    from django.conf import settings

    from wama.common.utils.media_paths import OutsideMediaRoot, resolve_under_media_root

    url = (detail or {}).get('result_file') or ''
    if not url:
        return None, "cet élément n'a pas encore de résultat à ranger"
    prefixe = settings.MEDIA_URL or '/media/'
    rel = url[len(prefixe):] if url.startswith(prefixe) else url.lstrip('/')
    try:
        from urllib.parse import unquote
        chemin, _ = resolve_under_media_root(unquote(rel))
    except OutsideMediaRoot:
        return None, 'résultat hors de MEDIA_ROOT'
    except FileNotFoundError:
        return None, 'le fichier du résultat est introuvable sur le disque'
    return chemin, None


def export_item_to_library(user, app: str, pk: int, asset_type: str = '', name: str = '',
                           output_format: str = '') -> dict:
    """
    Range le RÉSULTAT d'un élément d'app dans la médiathèque de son propriétaire.

    Générique par construction : la sortie est lue au **schéma canonique** de l'inspecteur
    (`detail_registry`), donc toute app qui déclare son adapter obtient le geste sans une ligne —
    y compris les apps à venir. Les CHOIX offerts sont ceux d'`export_choices` (rôle pour une
    app early-binding, FORMAT rendu à la demande pour une app late-binding — `output_format`).

    Rend `{'asset_id', 'name', 'asset_type'}` ou `{'error': …}` (+ `'candidates'` quand le choix
    est ambigu). Ne lève jamais : c'est une surface appelée par une vue ET par le pivot assistant.
    """
    if user is None or not getattr(user, 'is_authenticated', False):
        return {'error': "Médiathèque réservée aux utilisateurs identifiés."}

    from wama.common.utils.detail_registry import DetailRegistry

    entree = DetailRegistry.get(app)
    if not entree:
        return {'error': f"App inconnue au détail : '{app}'. "
                         f"Connues : {', '.join(DetailRegistry.registered_apps())}"}
    instance = entree['model'].objects.filter(pk=pk).first()
    if instance is None:
        return {'error': f"Élément #{pk} introuvable dans '{app}'."}

    # MÊME règle d'ownership que `unified_detail` et `get_item_detail` — trois portes, une règle.
    proprietaire = getattr(instance, 'user', None)
    from wama.accounts.permissions import is_admin_tier
    if proprietaire is not None and proprietaire != user and not is_admin_tier(user):
        return {'error': 'forbidden', 'detail': "Cet élément appartient à un autre utilisateur."}

    try:
        detail = entree['adapter'](instance)
    except Exception as e:
        logger.warning(f"[media_library] export {app}#{pk} : adapter en échec : {e}")
        return {'error': f"Détail indisponible pour {app}#{pk} : {e}"}

    from django.core.files.base import ContentFile

    from wama.common.utils.export_formats import export_builder_for, is_late_binding

    from .models import UserAsset

    late = is_late_binding(app)
    if late:
        # LATE-BINDING : le fichier n'existe pas encore, on le REND — par le builder que les
        # téléchargements de l'app utilisent déjà. Le choix est le FORMAT ; le rôle est `document`.
        choix = export_choices(app, detail)
        formats = [c['key'] for c in choix]
        if not formats:
            return {'error': "cet élément n'a pas encore de résultat à ranger"}
        if asset_type and asset_type != 'document':
            return {'error': f"Rôle '{asset_type}' non admis : un rendu texte est un document.",
                    'candidates': formats}
        asset_type = 'document'
        fmt = (output_format or '').lower().lstrip('.')
        if fmt:
            if fmt not in formats:
                return {'error': f"Format '{fmt}' non offert pour cette sortie.", 'candidates': formats}
        elif len(formats) == 1:
            fmt = formats[0]
        else:
            return {'error': 'Précisez le format du document.', 'candidates': formats}
        rendu = None
        try:
            rendu = export_builder_for(app)(instance, fmt)
        except Exception as e:
            logger.warning(f"[media_library] export {app}#{pk} : rendu {fmt} en échec : {e}")
        if not rendu:
            return {'error': f"Le rendu « {fmt} » de cet élément n'est pas disponible."}
        ext, octets = rendu
        deja = assets_of_item(user, app, pk).filter(asset_type='document',
                                                    file__iendswith=f'.{ext}').first()
        if deja is not None:
            return {'error': f"Cet élément est déjà dans la médiathèque (« {deja.name} »).",
                    'asset_id': deja.id}
        souche = _late_stem(app, pk, instance, detail)
        nom_fichier, contenu = f'{souche}.{ext}', ContentFile(octets)
        nom = (name or '').strip() or f'{souche} ({ext.upper()})'
    else:
        chemin, souci = _fichier_resultat(detail)
        if souci:
            return {'error': souci}

        if not candidate_asset_types(chemin.name):
            return {'error': f"La médiathèque n'accepte pas les fichiers « {chemin.suffix} »."}
        # Extension PUIS rôle déclaré par l'app (2026-09-18) : ce que le menu propose est ce que
        # le geste accepte — un rôle hors de cette liste est refusé même s'il conviendrait à
        # l'extension.
        candidats = admissible_roles(detail, chemin.name)
        if asset_type:
            if asset_type not in candidats:
                return {'error': f"Rôle '{asset_type}' non admis pour cette sortie.",
                        'candidates': candidats}
        elif len(candidats) == 1:
            asset_type = candidats[0]      # un seul rôle possible (ou déclaré) : rien à demander
        else:
            # ⚠ On ne tranche PAS à la place de l'utilisateur : un .mp3 peut être une voix, une
            # musique ou un bruitage, et le rôle décide de ce que la médiathèque proposera ensuite.
            return {'error': "Précisez le rôle de cet asset.", 'candidates': candidats}

        # Déjà rangé depuis CET élément sous ce rôle ? La PROVENANCE tranche, pas le nom — sinon
        # un second clic créerait une copie sous un autre nom, et la coche du menu mentirait.
        deja = assets_of_item(user, app, pk).filter(asset_type=asset_type).first()
        if deja is not None:
            return {'error': f"Cet élément est déjà dans la médiathèque (« {deja.name} »).",
                    'asset_id': deja.id}
        nom_fichier, contenu = chemin.name, None
        nom = (name or '').strip() or chemin.stem

    if taken := name_taken(user, nom, asset_type):
        return {'error': taken}

    # Traçabilité : d'où vient cet asset. `ia-généré` est la convention déjà posée par composer.
    etiquettes = [t for t in (app, 'ia-généré', (detail or {}).get('engine_effective')
                              or (detail or {}).get('engine')) if t]
    asset = UserAsset(user=user, name=nom, asset_type=asset_type, tags=','.join(map(str, etiquettes)),
                      source_app=app, source_pk=pk)
    try:
        if contenu is not None:
            # ⭐ AUCUN chemin construit ici non plus : `upload_to` décide, le rendu est un contenu.
            # (Late-binding : le fichier n'existait pas, il n'y a rien à déplacer.)
            asset.file.save(nom_fichier, contenu, save=False)
            enrich_asset_from_file(asset)
            asset.save()
        else:
            # ⭐ DÉPLACEMENT, plus une copie (décision de Fabien, 2026-09-27 : *« un fichier ajouté
            # à la médiathèque doit aller dans la médiathèque »*). Le fichier rejoint le domicile
            # de la médiathèque et **les porteurs suivent** : la card qui l'avait produit le DÉSIGNE
            # désormais là où il est. Avant, l'ajout laissait deux exemplaires des mêmes octets et
            # la médiathèque n'était qu'un dossier de copies.
            asset.save()                      # il faut un pk pour repointer proprement
            deplace = move_into_library(asset, chemin, nom_fichier)
            if deplace is None:
                asset.delete()
                return {'error': "Impossible de déplacer le fichier dans la médiathèque."}
            enrich_asset_from_file(asset)
            asset.save()
    except Exception as e:
        logger.warning(f"[media_library] export {app}#{pk} : écriture impossible : {e}")
        return {'error': f"Impossible de ranger le fichier : {e}"}

    # L'asset est ISSU de la card (filiation, `ROUTE §10.7.17` marche ② — 2026-12-26).
    _record_origin(asset, source=instance, gesture='library.add_output', user=user)

    # Drapeau d'app, quand elle en a un (composer) — posé SANS l'exiger des autres.
    if hasattr(instance, 'exported_to_library') and not instance.exported_to_library:
        instance.exported_to_library = True
        instance.save(update_fields=['exported_to_library'])

    logger.info(f"[media_library] {app}#{pk} → asset #{asset.id} ({asset_type}) pour {user}")
    return {'asset_id': asset.id, 'name': asset.name, 'asset_type': asset.asset_type}


def _record_origin(asset, *, source=None, path='', gesture='', user=None) -> None:
    """La FILIATION d'un asset (`ROUTE §10.7.17`, marche ②) : la card d'où il a été rangé, le fichier
    de l'espace de l'utilisateur qu'il était, ou celui du dossier connecté dont il est la copie. Une
    trace : un échec ne défait pas l'ajout."""
    try:
        from wama.common.models import LineageLink
        from wama.common.services import lineage
        lineage.record(asset, relation=LineageLink.RELATION_ASSET, source=source, path=path,
                       gesture=gesture, user=user)
    except Exception as exc:
        logger.warning('[media_library] filiation de l\'asset #%s non écrite : %s', asset.pk, exc)


def move_into_library(asset, source, nom_fichier: str):
    """DÉPLACE `source` dans le domicile de la médiathèque et fait SUIVRE tous ses porteurs.

    Décision de Fabien du 2026-09-27 : *« de manière générale, un source_file ajouté à la médiathèque
    doit aller dans la médiathèque »* — et les autres le POINTENT (suite du pointage du 23/09).

    Trois gestes, dans cet ordre, parce que l'ordre est ce qui rend l'opération sûre :
      1. la destination est décidée par le CHAMP (`upload_to`, jamais un chemin composé ici) et
         dé-collisionnée par le stockage ;
      2. le source_file est déplacé ;
      3. `file_references.repoint` réécrit **toutes** les lignes qui désignaient l'old_rel chemin —
         la card d'origin comprise. Sans ce 3ᵉ geste, ranger un résultat le ferait disparaître de
         sa card : c'est exactement la 3ᵉ route du disque (le NOM enregistré).

    ⚠ Le PARTAGE n'a rien à suivre : il sert `asset.file.url`, c'est-à-dire le chemin RÉEL de la
    line (mesuré le 2026-09-27, `_serialize_user_asset`) — jamais un emplacement d'origin.

    Rend le chemin relatif final, ou `None` si le déplacement a échoué (rien n'est alors perdu :
    le source_file est resté où il était).
    """
    import shutil
    from pathlib import Path

    from django.conf import settings
    from django.core.files.storage import default_storage

    from wama.common.utils.file_references import repoint

    try:
        source = Path(source)
        old_rel = source.resolve().relative_to(Path(settings.MEDIA_ROOT).resolve()).as_posix()
        target = default_storage.get_available_name(
            asset._meta.get_field('file').generate_filename(asset, nom_fichier))
        target_abs = Path(settings.MEDIA_ROOT) / target
        target_abs.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target_abs))     # `move` et non `replace` : DrvFS ≠ ext4
        asset.file.name = target
        # D'OÙ il vient — pour que le RETRAIT soit l'inverse exact de l'ajout (le source_file retourne
        # chez sa card). Sans cette trace, le retrait devrait deviner un dossier de completed.
        attributes_ = dict(asset.attributes or {})
        attributes_['moved_from'] = old_rel
        asset.attributes = attributes_
        asset.save(update_fields=['file', 'attributes'])
        repoint(old_rel, target)                       # la card d'origin et tout autre porteur
        return target
    except Exception as exc:
        logger.warning('[media_library] déplacement vers la médiathèque impossible (%s) : %s',
                       source, exc)
        return None


def _move_back_to_origin(asset) -> bool:
    """Rend le source_file à l'endroit d'où l'ajout l'a pris, si une card le désigne encore.

    L'inverse de `move_into_library`, et rien de plus : même brique de repointage, même règle
    (aucun chemin inventé — on relit celui que l'ajout a noté). Rend `True` si le source_file a été
    rendu (l'appelant ne doit alors PAS le supprimer), `False` s'il n'y avait rien à rendre :
    pas d'origin notée (asset créé par un rendu, ou ajouté avant le 2026-09-27), source_file absent,
    ou plus aucun autre porteur — dans ce dernier cas il s'agit bien d'une suppression.
    """
    import shutil
    from pathlib import Path

    from django.conf import settings

    from wama.common.utils.file_references import is_referenced_elsewhere, repoint

    origin = (asset.attributes or {}).get('moved_from') if asset.attributes else None
    current = asset.file.name if asset.file else ''
    if not origin or not current:
        return False
    if not is_referenced_elsewhere(current, label=asset._meta.label, pk=asset.pk, field='file'):
        return False                      # plus personne ne le désigne : c'est une suppression
    try:
        source = Path(settings.MEDIA_ROOT) / current
        target = Path(settings.MEDIA_ROOT) / origin
        if not source.is_file():
            return False
        if target.exists():                # la place est reprise : on ne détruit rien, on laisse
            return True
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))
        repoint(current, origin)
        return True
    except Exception as exc:
        logger.warning('[media_library] retour du source_file à son origin impossible (%s) : %s',
                       current, exc)
        return True                       # on n'a pas rendu, mais on ne supprime pas à l'aveugle


def assets_of_item(user, app: str, pk: int):
    """Les assets de `user` rangés depuis l'élément `app#pk` — par la PROVENANCE, jamais par le nom
    (renommable, et deux éléments peuvent rendre un fichier de même nom). Celui dont il se dessaisit n'en
    est plus (`owned_by`)."""
    from .models import UserAsset
    return UserAsset.objects.owned_by(user).filter(source_app=app, source_pk=pk)


def leave_owner(asset, new_owner) -> None:
    """`asset` quitte son propriétaire (`UserAsset.change_hands`, 2026-12-27). Sa card d'origine reste à
    l'ancien : elle retrouve son fichier à sa place (l'héritier en a reçu une copie) et l'asset ne la nomme
    plus — la filiation, elle, dit toujours d'où il vient. Un nom que le nouveau propriétaire a déjà pris dans
    cette nature est numéroté (`unique_together`)."""
    from .models import UserAsset
    _move_back_to_origin(asset)
    app, pk = asset.source_app, asset.source_pk
    asset.source_app, asset.source_pk = '', None
    asset.attributes = {k: v for k, v in (asset.attributes or {}).items() if k != 'moved_from'}
    theirs = UserAsset.objects.filter(user=new_owner, asset_type=asset.asset_type).exclude(pk=asset.pk)
    base, n = asset.name, 2
    while theirs.filter(name=asset.name).exists():
        suffix = f' ({n})'
        asset.name = base[:200 - len(suffix)] + suffix
        n += 1
    UserAsset.objects.filter(pk=asset.pk).update(source_app='', source_pk=None)
    _release_app_flag(app, pk)


def _release_app_flag(app: str, pk) -> None:
    """Drapeau d'app `exported_to_library` (composer) : remis à False quand PLUS AUCUN asset — de
    quelque compte que ce soit — n'est rangé depuis l'élément. Symétrique de la pose dans
    `export_item_to_library`, et sans l'exiger des autres apps."""
    from .models import UserAsset
    if not app or pk is None or UserAsset.objects.filter(source_app=app, source_pk=pk).exists():
        return
    from wama.common.utils.detail_registry import DetailRegistry
    entree = DetailRegistry.get(app)
    instance = entree['model'].objects.filter(pk=pk).first() if entree else None
    if instance is not None and getattr(instance, 'exported_to_library', False):
        instance.exported_to_library = False
        instance.save(update_fields=['exported_to_library'])


def freed_file(asset) -> str:
    """Le fichier (relatif à `MEDIA_ROOT`) que `delete_asset` SUPPRIMERA avec `asset` — '' quand il
    reste : une autre ligne le désigne, donc il est rendu à sa card (`_move_back_to_origin`) ou gardé
    pour son autre porteur (`delete_file_unless_shared`). Lu AVANT le geste par la confirmation de la
    page et par l'assistant : on ne propose de retirer du RAG que ce dont la source part (2026-12-25)."""
    from wama.common.utils.file_references import is_referenced_elsewhere
    name = asset.file.name if getattr(asset, 'file', None) else ''
    if not name or is_referenced_elsewhere(name, label=asset._meta.label, pk=asset.pk, field='file'):
        return ''
    return name


def leaving_files(asset) -> list:
    """Les fichiers qui partent si l'on retire `asset` : le sien (`freed_file`), ou aucun quand il est CÉDÉ
    (partagé, il change de propriétaire avec lui). Ce que lit la confirmation, et ce que lit le geste : la
    case « ce que vous en avez tiré » vaut pour ce qui a été nommé, rien de plus."""
    from wama.common.services.card_transfer import ceded_on_removal
    path = freed_file(asset)
    return [path] if path and not ceded_on_removal(asset) else []


def name_taken(user, name: str, asset_type: str, but=None) -> str:
    """Pourquoi `user` ne peut pas donner ce nom à un asset de ce type — '' quand il est libre
    (`unique_together`). Celui dont il s'est dessaisi n'est plus dans sa page et tient encore son nom."""
    from .models import UserAsset
    holders = UserAsset.objects.filter(user=user, name=name, asset_type=asset_type).exclude(pk=but)
    if not holders.exists():
        return ''
    if not UserAsset.objects.owned_by(user).filter(pk__in=holders.values('pk')).exists():
        return (f'Un asset « {name} » de ce type, dont vous vous êtes dessaisi, attend encore d\'être repris : '
                'choisissez un autre nom.')
    return f'Un asset « {name} » de ce type existe déjà.'


def delete_asset(asset) -> None:
    """Supprime un asset ET son fichier, puis libère le drapeau d'app si plus rien n'en provient.

    Le geste de l'utilisateur passe par `item_views.discard_element`, qui CÈDE un asset partagé à ceux qui
    l'ont reçu au lieu de le leur retirer (2026-12-27) ; ici, il part vraiment.

    Pour un asset créé par `export_item_to_library`, le fichier est une COPIE (`upload_to` → nom
    unique) : la sortie de l'app n'est jamais touchée. ⚠ Certains assets ANCIENS pointent un fichier
    PARTAGÉ (migration 0002 — voix personnalisées) : le supprimer casse l'autre référent.
    ✅ **Traité le 2026-09-23** : la brique commune `delete_file_unless_shared` garde le fichier
    tant qu'une autre ligne le désigne, dans N'IMPORTE QUEL modèle (mesuré : `UserAsset #1` et
    `CustomVoice #1` partagent `Voix_Fab.wav`). L'asset part, le fichier attend son dernier porteur.

    ⭐ **Depuis le 2026-09-27, le retrait est l'INVERSE de l'ajout** : l'ajout DÉPLACE le fichier
    dans la médiathèque (décision de Fabien), donc le retrait le **rend à sa card** quand elle le
    désigne encore — le chemin d'origine est celui que l'ajout a noté (`attributes.moved_from`).
    Sans ce retour, les octets resteraient dans un dossier « médiathèque » que plus rien n'y range.
    Si plus aucun porteur ne le désigne, le fichier part avec l'asset, comme avant.

    ⚠ **Un `SystemAsset` n'entre pas ici, et c'est dit** (2026-09-27). Le modèle l'annonce déjà
    (« Non supprimable par les utilisateurs finaux », `models.py`) et la route le tient
    (`api_delete` n'interroge que `UserAsset`) — mais cette fonction, elle, lisait `source_app`
    sans rien vérifier : passé un asset système, elle levait `AttributeError`. *Une protection
    par accident n'en est pas une* : le jour où un appelant lui passerait un `SystemAsset`, le
    message ne dirait pas ce qui est interdit, il dirait qu'un champ manque.
    """
    from wama.common.utils.queue_duplication import delete_file_unless_shared
    from wama.media_library.models import UserAsset

    if not isinstance(asset, UserAsset):
        raise TypeError(
            f"{type(asset).__name__} : seul un UserAsset se supprime ici. Une voix ou un avatar "
            "INTÉGRÉ (SystemAsset) est commun à tous les comptes — on le DÉSACTIVE "
            "(`is_active=False`), on ne le supprime pas : des lignes en base le désignent par "
            "son nom ou son `sa_<id>`, et elles retomberaient en silence sur la voix par défaut."
        )

    source_app, source_pk = asset.source_app, asset.source_pk
    # Ses PARTAGES se closent, et chaque personne qui le recevait est prévenue — comme le retrait
    # d'un élément de famille (`access_requests.close_all`). Ils restaient ouverts jusqu'au balayage
    # de la nuit, sans que personne le sache (cartographie du partage, 2026-12-23).
    from wama.common.services.access_requests import close_all
    close_all(asset, getattr(asset, 'user', None))
    if not _move_back_to_origin(asset):
        delete_file_unless_shared(asset, 'file')
    asset.delete()
    # Que la suppression parte du menu d'une card OU de la page médiathèque, le drapeau suit
    # (audit du 14/09 : supprimé depuis la page, le composer répondait « Déjà exporté » à vie).
    _release_app_flag(source_app, source_pk)


def in_library_by_choice(user, app: str, pk: int) -> dict:
    """Ce qui est DÉJÀ rangé depuis `app#pk`, indexé par la CLÉ de choix du menu — le rôle
    (early), ou le format rendu (late : suffixe du fichier de l'asset). C'est la coche du
    sous-menu, et ce que son clic retire."""
    from pathlib import Path

    from wama.common.utils.export_formats import is_late_binding
    late = is_late_binding(app)
    deja = {}
    for a in assets_of_item(user, app, pk):
        cle = Path(a.file.name or '').suffix.lstrip('.').lower() if late else a.asset_type
        if cle:
            deja[cle] = {'asset_id': a.id, 'name': a.name}
    return deja


def remove_item_from_library(user, app: str, pk: int, asset_type: str = '',
                             output_format: str = '', with_drawn: bool = False) -> dict:
    """Retire de la médiathèque ce qui a été rangé depuis `app#pk` (un rôle, un format, ou tout).

    Le geste inverse d'`export_item_to_library`, pour le menu « … » (2026-09-14). Ne touche QUE
    les assets de `user` : même avec le pk d'un élément étranger, on n'atteint pas la médiathèque
    d'autrui. Un asset PARTAGÉ est cédé, pas supprimé (`discard_element`) : `message` le dit ;
    `kept_back`, celui qui n'a pas pu changer de main quand les autres sont partis. Rend
    `{'removed': n, 'left': [ce que `user` en a tiré, `with_drawn`][, 'relinquished', 'message'][, 'kept_back']}`
    ou `{'error': …}` ; ne lève jamais.
    """
    from wama.common.services.lineage import left_to
    from wama.common.services.sharing import RefusDePartage
    from wama.common.utils.item_views import discard_element
    if user is None or not getattr(user, 'is_authenticated', False):
        return {'error': "Médiathèque réservée aux utilisateurs identifiés."}
    cibles = assets_of_item(user, app, pk)
    if asset_type:
        cibles = cibles.filter(asset_type=asset_type)
    if output_format:
        cibles = cibles.filter(file__iendswith='.' + output_format.lower().lstrip('.'))
    left = left_to(user, list(cibles), paths=[p for a in cibles for p in leaving_files(a)]) if with_drawn else []
    removed, said, refused = 0, [], []
    for asset in list(cibles):
        try:
            report = discard_element(asset)
            removed += 1
            said += [report['message']] if report else []
        except RefusDePartage as refusal:
            refused.append(f"« {asset.name} » : {refusal}.")
        except Exception as e:
            logger.warning(f"[media_library] retrait {app}#{pk} asset #{asset.pk} : {e}")
    if not removed:
        return {'error': ' '.join(refused) or "Rien de cet élément n'est dans la médiathèque."}

    # Drapeau d'app (composer) : plus rien de rangé depuis cet élément → il redevient exportable.
    # Symétrique de la pose dans `export_item_to_library`, et SANS l'exiger des autres apps.
    if not assets_of_item(user, app, pk).exists():
        from wama.common.utils.detail_registry import DetailRegistry
        entree = DetailRegistry.get(app)
        instance = entree['model'].objects.filter(pk=pk).first() if entree else None
        if instance is not None and getattr(instance, 'exported_to_library', False):
            instance.exported_to_library = False
            instance.save(update_fields=['exported_to_library'])

    logger.info(f"[media_library] {app}#{pk} : {removed} asset(s) retiré(s) pour {user}")
    return {'removed': removed, 'left': left,
            **({'relinquished': True, 'message': ' '.join(dict.fromkeys(said))} if said else {}),
            **({'kept_back': ' '.join(refused)} if refused else {})}


# ── Galerie d'avatars PARTAGÉE — domicile unique d'une ressource d'application ──────────
#
# ⚠ POURQUOI ICI, ET PAS DANS L'AVATARIZER. La galerie était un DOSSIER parcouru à la main par
# TROIS sites Python (`avatarizer.views._gallery_images`, `avatarizer.workers`, `studio.views`)
# et DEUX gabarits qui composaient l'URL (`{{ media_url }}avatarizer/gallery/{{ nom }}`). Six
# endroits pour neuf images, et aucun droit : la galerie était lisible et servie à tous sans que
# personne ne l'ait décidé.
#
# `SystemAsset` est le modèle EXACT de ce qu'elle est — « asset générique partagé par tous les
# utilisateurs, géré par les admins, non supprimable par les utilisateurs finaux ». Il existait
# depuis le début ; la galerie l'ignorait. L'y verser donne les droits fins, un domicile unique,
# et supprime les six compositions de chemin.
#
# ⚠ LA CLÉ RESTE LE NOM DE FICHIER. `AvatarJob.avatar_gallery_name` STOCKE ce nom : c'est la
# frontière des DONNÉES, elle ne se renomme pas. `SystemAsset.name` porte donc le même nom, et
# les lignes déjà en base continuent de résoudre — le stockage change, pas le contrat.

def gallery_assets():
    """Les avatars de la galerie partagée, actifs, dans l'ordre d'affichage."""
    from .models import SystemAsset
    return SystemAsset.objects.filter(asset_type='avatar', is_active=True).order_by('name')


def gallery_entries() -> list:
    """`[{'name', 'url'}]` — ce dont les gabarits ont besoin, sans composer d'URL.

    Rendre l'URL ICI est tout l'intérêt : le jour où le domicile des assets bouge (chiffrement),
    les gabarits suivent sans être touchés. C'est la même règle que `app_media_dir` pour les
    chemins — *un seul endroit décide de la forme*.
    """
    return [{'name': a.name, 'url': a.file.url} for a in gallery_assets() if a.file]


def gallery_path(name: str):
    """Chemin ABSOLU de l'avatar nommé, ou `None` s'il n'existe pas (le worker en a besoin).

    Rend `None` plutôt que de lever : l'appelant sait dire « avatar introuvable » avec le nom,
    ce qui est plus utile qu'une trace d'exception sur un chemin composé.
    """
    if not name:
        return None
    a = gallery_assets().filter(name=name).first()
    return a.file.path if (a and a.file) else None


# ── Un asset désigné par son NOM, parmi ce que l'utilisateur VOIT (2026-09-29) ────────────────
# Un fichier de lot (`-r avatar1.png`), un nœud du Studio ou l'assistant désignent un asset par
# son NOM. Ce nom ne se cherchait que dans la galerie système : les avatars de l'utilisateur et
# ceux qu'on lui partage étaient introuvables par ces voies, alors que la card les propose. Une
# règle, trois provenances, dans l'ordre de confiance : les siens, les partagés, le système.

def _named(queryset, name):
    from django.db.models import Q
    return queryset.filter(Q(name=name) | Q(file__endswith='/' + name))


def resolve_visible_asset(user, asset_type: str, name: str) -> str:
    """Chemin (relatif à MEDIA_ROOT) de l'asset `name` de cette nature que `user` voit, ou ''.

    Le nom se compare au nom de l'asset ET à celui de son fichier (un lot écrit le fichier).
    Les siens priment, puis ceux qu'on lui partage (`listable_by`), puis le système."""
    from .models import SystemAsset, UserAsset
    from wama.common.utils.scoping import listable_by
    name = (name or '').strip()
    if not name:
        return ''
    candidates = []
    if user is not None and getattr(user, 'id', None):
        visible = listable_by(UserAsset.objects.filter(asset_type=asset_type), user)
        candidates += [_named(visible.filter(user=user), name).order_by('-id'),
                       _named(visible.exclude(user=user), name).order_by('name')]
    candidates.append(_named(SystemAsset.objects.filter(asset_type=asset_type, is_active=True),
                             name).order_by('name'))
    for qs in candidates:
        a = qs.first()
        if a and a.file:
            return a.file.name
    return ''


def visible_asset_names(user, asset_type: str, attributes: dict | None = None) -> list:
    """Les NOMS des assets de cette nature que `user` voit (siens, partagés, système), sans doublon
    — la liste d'un sélecteur qui désigne par nom (Studio).

    `attributes` (2026-09-30) : ne garder que les assets qui PORTENT ces attributs (mesurés à
    l'ingest, nature A′) — un avatar parlant est un `object3d` au visage ARKit, pas n'importe quel
    maillage."""
    from .models import SystemAsset, UserAsset
    from wama.common.utils.scoping import listable_by
    wanted = {'attributes__contains': attributes} if attributes else {}
    names = []
    if user is not None and getattr(user, 'id', None):
        names += list(listable_by(UserAsset.objects.filter(asset_type=asset_type, **wanted), user)
                      .order_by('name').values_list('name', flat=True))
    names += list(SystemAsset.objects.filter(asset_type=asset_type, is_active=True, **wanted)
                  .order_by('name').values_list('name', flat=True))
    return list(dict.fromkeys(names))


# ── RENDRE un asset système à son auteur (2026-09-29, MEDIA_STORAGE_TIERING §8.6 D27) ──────────
# Le versement de la galerie (12/09) a fait des photos PERSONNELLES d'un utilisateur des assets
# SYSTÈME : sans propriétaire, leur auteur ne pouvait plus ni les supprimer ni les ranger. Le geste
# inverse d'un versement : l'asset redevient un `UserAsset` PRIVÉ de l'utilisateur, son fichier
# rejoint la médiathèque de celui-ci (`move_into_library` : domicile décidé par `upload_to`,
# références par CHEMIN repointées), la ligne système disparaît.
#
# Les références par NOM ne se voient pas par le chemin (l'avatarizer stocke le NOM d'un avatar de
# galerie, `AvatarJob.avatar_gallery_name`). Chaque app qui en tient les DÉCLARE ici — le registre
# ne connaît jamais ses producteurs, même règle que `function_catalog` (`AGENTS.md`, mondes).

_SYSTEM_ASSET_NAME_HOLDERS = []


class SystemAssetStillNamed(RuntimeError):
    """Un AUTRE utilisateur cite encore l'asset par son nom : le rendre à un seul casserait ses
    travaux. Rien n'est fait ; le message dit qui cite, et combien."""


def register_system_asset_name_holder(asset_type: str, holder) -> None:
    """Déclare une référence PAR NOM à un asset système d'une nature donnée.

    `holder(name, user, new_path, apply) -> {'label', 'mine', 'others'}` : `mine` = références de
    `user` (repointées vers `new_path` quand `apply`), `others` = références d'autres utilisateurs
    (jamais touchées). Appelé une première fois SANS `apply` pour le plan. Idempotent : un
    `ready()` rejoué n'inscrit pas deux fois le même holder (ses comptes seraient doublés)."""
    if (asset_type, holder) not in _SYSTEM_ASSET_NAME_HOLDERS:
        _SYSTEM_ASSET_NAME_HOLDERS.append((asset_type, holder))


def return_system_asset(asset, user, *, apply: bool = False) -> dict:
    """Rend l'asset système `asset` à `user` : un `UserAsset` privé, fichier déplacé chez lui.

    Sans `apply`, rend le PLAN seul (rien n'est écrit). Lève `SystemAssetStillNamed` si un autre
    utilisateur le cite par son nom, `ValueError` si `user` a déjà un asset de ce nom et de cette
    nature. Le fichier est remis en place si une étape après le déplacement échoue."""
    import shutil
    from pathlib import Path

    from django.conf import settings
    from django.db import transaction

    from .models import UserAsset

    holders = [h for kind, h in _SYSTEM_ASSET_NAME_HOLDERS if kind == asset.asset_type]
    references = [h(asset.name, user, None, False) for h in holders]
    plan = {'asset': asset.name, 'asset_type': asset.asset_type, 'from': asset.file.name,
            'to_user': user.username, 'references': references}
    others = sum(r.get('others', 0) for r in references)
    if others:
        raise SystemAssetStillNamed(
            f"« {asset.name} » est encore cité par son nom par {others} élément(s) d'autres "
            f"utilisateurs : {references}")
    if UserAsset.objects.filter(user=user, name=asset.name, asset_type=asset.asset_type).exists():
        raise ValueError(f"{user.username} a déjà un asset « {asset.name} » de cette nature")
    if not apply:
        return plan

    source = Path(asset.file.path)
    with transaction.atomic():
        returned = UserAsset.objects.create(
            user=user, name=asset.name, asset_type=asset.asset_type,
            attributes=dict(asset.attributes or {}), mime_type=asset.mime_type,
            file_size=asset.file_size, duration=asset.duration, description=asset.description,
            tags=asset.tags, license=asset.license, author=asset.author,
            source_url=asset.source_url)
        target = move_into_library(returned, source, source.name)
        if target is None:
            raise RuntimeError(f"déplacement impossible : {source}")
        try:
            # Un RETOUR n'est pas un rangement : pas d'origine où « rendre » le fichier plus tard
            # (`_move_back_to_origin` le renverrait dans la zone système, sans ligne pour l'offrir).
            attributes = dict(returned.attributes or {})
            attributes.pop('moved_from', None)
            returned.attributes = attributes
            returned.save(update_fields=['attributes'])
            for h in holders:
                h(asset.name, user, target, True)
            asset.delete()
        except Exception:
            shutil.move(str(Path(settings.MEDIA_ROOT) / target), str(source))
            raise
    plan['to'] = target
    plan['user_asset_id'] = returned.id
    return plan
