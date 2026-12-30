"""Le process « Assemblage » d'une card — commun à toute app dont la card GARDE plusieurs fichiers pris
ensemble (2026-12-28, le Recorder d'abord ; `ROADMAP §32.8`) : ses pistes deviennent UN fichier.

La question de Fabien : *« comment mettre en place quelque chose d'universel mais pas trop contraignant ?
Quelqu'un qui veut juste enregistrer vidéo+audio n'a pas forcément besoin d'un .wdat, un fichier média
suffit »*. La réponse tient en une règle : le résultat est le conteneur le plus SIMPLE qui porte toutes les
pistes, et rien n'est réencodé.

  * une source                    → son média, refermé (durée et avance rapide, qu'un enregistrement du
                                    navigateur n'a pas) ;
  * une image et un son au plus   → un `.webm` ou un `.mp4`, lisible partout ;
  * davantage                     → un Matroska (`.mkv`), une piste par source, chacune à son NOM ; c'est ce
                                    qu'écrit OBS, et un lecteur y choisit sa piste.

  * des DONNÉES parmi elles       → le format du monde qui sait les lire (`register_data_assembly`, 2026-12-29 :
                                    le `.wdat`, où les vidéos sont LIÉES avec leur décalage).

Les originaux restent les entrées de la card : on assemble, on ne remplace pas.

LE DÉPART DE CHACUNE COMPTE (2026-12-29) : deux sources enregistrées ensemble ne commencent pas à la même image.
Quand toutes disent leur départ (`live_takes.began_at`), chacune est posée au sien ; sinon toutes commencent à
zéro, ce que des fichiers venus d'ailleurs demandent.

    ProcessSpec(ASSEMBLY_KEY, …)          PROCESSES = {ASSEMBLY_KEY: assembly_step('output_file')}
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

ASSEMBLY_KEY = 'assembly'
ASSEMBLY_LABEL = 'Assemblage'

#: Conteneur → les codecs qu'un navigateur y lit. L'ordre est celui du choix.
_CONTAINERS = (
    ('.webm', {'vp8', 'vp9', 'av1'}, {'opus', 'vorbis'}),
    ('.mp4', {'h264', 'hevc', 'av1'}, {'aac', 'mp3'}),
)
_SOUND_ONLY = {'opus': '.ogg', 'vorbis': '.ogg', 'aac': '.m4a', 'mp3': '.mp3', 'flac': '.flac'}
#: Copier des flux va à la vitesse du disque ; des heures de plusieurs caméras y tiennent.
_TIMEOUT_S = 3600
#: Des départs plus éloignés ne sont pas ceux d'une même prise : des heures de vide n'aideraient personne.
_MOST_APART_S = 12 * 3600

#: Ce qu'un monde fait des données d'une card : `{nature, extension, write}`, ou vide.
_DATA_ASSEMBLY: dict = {}


def register_data_assembly(*, nature: str, extension: str, write) -> None:
    """Un monde déclare ce qu'une card qui porte des fichiers de `nature` (`app_registry.MEDIA_CATEGORIES`)
    devient : un fichier `extension`, écrit par `write(sources, chemin, say)` — `sources` = `[{path, rel, name,
    began, data}]`, `say(texte)` la console ; il rend ses REMARQUES, que la card montre (`remarks_notice`). Idempotent."""
    _DATA_ASSEMBLY.update(nature=nature, extension=extension, write=write)


def container_for(tracks) -> str:
    """L'extension du résultat pour `tracks` = `[(nature 'v'|'a', codec)]`, toutes sources confondues."""
    images = [codec for nature, codec in tracks if nature == 'v']
    sounds = [codec for nature, codec in tracks if nature == 'a']
    if not images and len(sounds) == 1:
        return _SOUND_ONLY.get(sounds[0], '.mkv')
    if len(images) == 1 and len(sounds) <= 1:
        for extension, seen, heard in _CONTAINERS:
            if set(images) <= seen and set(sounds) <= heard:
                return extension
    return '.mkv'


def track_name(name) -> str:
    """Le nom d'une piste, tel que la personne a nommé sa source : le fichier sans son rang ni son
    extension (`02_vue-de-face.webm` → `vue de face`)."""
    stem = re.sub(r'^\d{2}(-\d{13})?_', '', Path(str(name)).stem)
    return re.sub(r'[-_]+', ' ', stem).strip() or 'piste'


def delays(starts) -> list:
    """De combien chaque source commence après la première — des zéros dès qu'un départ manque."""
    if not starts or any(s is None for s in starts) or max(starts) - min(starts) > _MOST_APART_S:
        return [0.0] * len(starts)
    return [round(s - min(starts), 3) for s in starts]


def assemble(sources, target, late=()) -> None:
    """Écrit dans `target` les pistes de `sources` = `[(chemin, nom de la piste, pistes)]`, sans réencoder.
    `late` : les secondes dont chacune commence après la première. Lève `ValueError` avec la raison à montrer."""
    from wama.common.utils.ffmpeg_utils import run_ffmpeg
    arguments, titles, rank = [], [], 0
    for index, (path, _name, _tracks) in enumerate(sources):
        if index < len(late) and late[index]:
            arguments += ['-itsoffset', str(late[index])]
        arguments += ['-i', str(path)]
    for index, (_path, name, tracks) in enumerate(sources):
        for nature, _codec in tracks:
            arguments += ['-map', f'{index}:{nature}:0']
            titles += [f'-metadata:s:{rank}', f'title={name}']
            rank += 1
    extra = ['-movflags', '+faststart'] if str(target).endswith(('.mp4', '.m4a')) else []
    try:
        run_ffmpeg([*arguments, '-c', 'copy', *titles, *extra, target], timeout=_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError) as exc:
        Path(target).unlink(missing_ok=True)
        raise ValueError("Ces pistes n'ont pas pu être assemblées : l'une d'elles est peut-être abîmée "
                         f"({(getattr(exc, 'stderr', '') or str(exc)).strip()[-200:]}).") from exc


def remarks_notice(remarks) -> list:
    """Ce que l'assemblage a remarqué, en UNE pastille de la card (`notices`, contrat du squelette) : la console s'efface,
    la card reste. Une liste vide efface celle d'un rendu précédent."""
    if not remarks:
        return []
    return [{'key': 'assembly_remarks', 'icon': 'fa-circle-info', 'title': '\n'.join(remarks),
             'label': '1 remarque' if len(remarks) == 1 else f'{len(remarks)} remarques'}]


def _told(value, data: bool) -> dict:
    """Un fichier de la card, tel que l'écrivain d'un monde le reçoit."""
    from wama.common.services.live_takes import began_at
    return {'path': value.path, 'rel': str(value.name), 'name': track_name(value.name), 'began': began_at(value.path),
            'data': data}


def assembly_step(output: str = 'output_file'):
    """La GLU du process au contrat du squelette : les fichiers que la card a reçus, dans leur ordre, en un
    seul fichier rangé dans `output`."""
    def step(item, ctx):
        from wama.common.app_registry import category_of_path
        from wama.common.utils.batch_views import own_name
        from wama.common.utils.media_probe import stream_layout
        from wama.common.utils.output_naming import user_file_name
        from wama.common.utils.port_fields import card_inputs
        sources, unread, data, starts = [], [], [], []
        for _port, value in card_inputs(item):
            path = getattr(value, 'path', '')
            if not path:
                continue
            if _DATA_ASSEMBLY and category_of_path(path) == _DATA_ASSEMBLY['nature']:
                data.append(_told(value, True))
                continue
            tracks = [(select[0], codec) for select, codec, *_rest in stream_layout(path)]
            if tracks:
                sources.append((path, track_name(value.name), tracks))
                starts.append(_told(value, False))
            else:
                unread.append(track_name(value.name))
        if not sources and not data:
            raise ValueError("Cette card n'a aucune piste d'image ou de son à assembler.")
        remarks = [f'« {name} » : aucune piste lisible, laissée de côté.' for name in unread]
        for text in remarks:
            ctx.console(text)
        if data:
            extension = _DATA_ASSEMBLY['extension']
            name = own_name(item) or (data[0]['name'] if len(data) == 1 and not starts else 'enregistrement')
            rel, path = ctx.output_place(extension.lstrip('.'), source_name=f'{user_file_name(name)}{extension}')
            remarks += _DATA_ASSEMBLY['write'](data + starts, path, ctx.console)
            return {'fields': {output: rel}, 'output_ref': rel, 'notices': remarks_notice(remarks)}
        extension = container_for([track for source in sources for track in source[2]])
        name = own_name(item) or (sources[0][1] if len(sources) == 1 else 'enregistrement')
        rel, path = ctx.output_place(extension.lstrip('.'), source_name=f'{user_file_name(name)}{extension}')
        ctx.console(f"{len(sources)} source(s) → {extension} : {', '.join(source[1] for source in sources)}")
        known = [source['began'] for source in starts]
        late = delays(known)
        if None in known and any(known):
            missing = ', '.join(source['name'] for source in starts if source['began'] is None)
            remarks.append(f'Départ inconnu pour {missing} : toutes les sources commencent ensemble, à vérifier.')
            ctx.console(remarks[-1])
        if any(late):
            ctx.console('Départs : ' + ', '.join(f"{source[1]} +{1000 * wait:.0f} ms" for source, wait in zip(sources, late)))
        assemble(sources, path, late)
        return {'fields': {output: rel}, 'output_ref': rel, 'notices': remarks_notice(remarks)}
    return step
