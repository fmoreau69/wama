"""Doublures PARTAGÉES par les tests de plusieurs apps (ce module n'est pas un module de tests :
la découverte ne lit que `tests*.py`)."""
import os

#: La conversion en ligne que joue le process « Sortie » (`output_formats.apply_output_settings`)
#: — l'adresse à remplacer par `stand_in_conversion` dans un test qui ne convertit rien.
INLINE_CONVERSION = 'wama.converter.utils.inline_convert.apply_inline_conversion'


def stand_in_conversion(path, fmt, preset='balanced', **_kw):
    """Doublure du convertisseur : écrit la cible à côté de la source (son contenu, marqué du
    format — un test peut lire d'où vient un rendu), retire la source, rend la cible. Était
    recopiée dans six fichiers de tests (2026-10-04)."""
    target = os.path.splitext(path)[0] + '.' + fmt
    with open(path, 'rb') as src:
        content = src.read()
    with open(target, 'wb') as out:
        out.write(content + b'>' + fmt.encode())
    if target != path:
        os.remove(path)
    return target


def video_with_sound(folder: str, name: str, audio_codec: str, video_filter: str = None) -> str:
    """Une vidéo RÉELLE de 3 s (mire 64×48 à 20 i/s, la 440 Hz en son), au conteneur que dit
    `name` et au codec audio `audio_codec` ; `video_filter` (avec cadence variable) pour retirer
    des images. Écrite par ffmpeg dans `folder`. Née dans les tests du floutage (2026-10-28),
    partagée le 2026-10-29 quand l'agrandissement vidéo de l'enhancer a rejoint le même rendu ;
    faite par la brique commune depuis le 2026-10-31 (`ffmpeg_utils.test_pattern_video`)."""
    from wama.common.utils.ffmpeg_utils import test_pattern_video
    return test_pattern_video(os.path.join(folder, name), audio_codec=audio_codec,
                              video_filter=video_filter)


def media_streams(path: str):
    """`(conteneur, {type: flux})` d'un média lu par ffprobe, chaque flux avec sa `duration` —
    Matroska ne la porte que dans ses étiquettes (`DURATION` = « 00:00:03.000000000 »)."""
    import json
    import subprocess
    from wama.common.utils.ffmpeg_utils import get_ffprobe_exe
    out = subprocess.run([get_ffprobe_exe(), '-v', 'error', '-show_entries',
                          'stream=codec_type,codec_name,duration,width,height,sample_rate,'
                          'sample_fmt,bits_per_raw_sample,pix_fmt,bit_rate'
                          ':stream_tags=DURATION:format=format_name', '-of', 'json', path],
                         capture_output=True, text=True, check=True)
    data = json.loads(out.stdout)
    streams = {}
    for stream in data['streams']:
        if 'duration' not in stream and (stream.get('tags') or {}).get('DURATION'):
            h, m, s = stream['tags']['DURATION'].split(':')
            stream['duration'] = str(int(h) * 3600 + int(m) * 60 + float(s))
        streams[stream['codec_type']] = stream
    return data['format']['format_name'], streams


def frame_times(path: str) -> list:
    """Le temps de présentation de CHAQUE image du flux vidéo, en secondes."""
    import subprocess
    from wama.common.utils.ffmpeg_utils import get_ffprobe_exe
    out = subprocess.run([get_ffprobe_exe(), '-v', 'error', '-select_streams', 'v:0',
                          '-show_entries', 'frame=best_effort_timestamp_time',
                          '-of', 'csv=p=0', path], capture_output=True, text=True, check=True)
    return [float(line.strip(',')) for line in out.stdout.split() if line.strip(',')]


def fake_environments(*environments):
    """Des ENVIRONNEMENTS jetables (multi-venv, 2026-12-06) — un contexte qui rend leur racine.

    Chaque environnement : `(nom, disposition, {distribution: version})`, le premier étant celui de
    référence ; disposition `linux` (`bin/python`, `lib/python3.12/site-packages`), `windows`
    (`Scripts/python.exe`, `Lib/site-packages`) ou `missing` (déclaré, pas construit). Le script
    qui les déclare (`scripts/wama_services.sh`) est écrit dans la racine jetable, et la
    supervision le lit à la place du vrai : un test ne touche jamais la déclaration réelle. Les
    distributions sont des métadonnées (`METADATA`), lues comme pip les range."""
    import contextlib
    import tempfile
    from pathlib import Path
    from unittest import mock

    from django.test import override_settings

    from wama.common.utils import service_supervision

    @contextlib.contextmanager
    def context():
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pairs = []
            for name, layout, dists in environments:
                venv = root / 'venvs' / name
                pairs.append(f'{name}:venvs/{name}')
                if layout == 'missing':
                    continue
                python, site = ((venv / 'Scripts' / 'python.exe', venv / 'Lib' / 'site-packages')
                                if layout == 'windows'
                                else (venv / 'bin' / 'python',
                                      venv / 'lib' / 'python3.12' / 'site-packages'))
                python.parent.mkdir(parents=True)
                python.write_text('')
                site.mkdir(parents=True)
                for dist, version in (dists or {}).items():
                    # `(version, [exigences])` : ce que la distribution exige (`Requires-Dist`).
                    version, requirements = version if isinstance(version, tuple) else (version, ())
                    info = site / f"{dist.replace('-', '_')}-{version}.dist-info"
                    info.mkdir()
                    (info / 'METADATA').write_text(
                        f'Metadata-Version: 2.1\nName: {dist}\nVersion: {version}\n'
                        + ''.join(f'Requires-Dist: {r}\n' for r in requirements), encoding='utf-8')
            script = root / 'scripts' / 'wama_services.sh'
            script.parent.mkdir()
            script.write_text(f'WAMA_SERVICES=""\nWAMA_ENVIRONMENTS="{" ".join(pairs)}"\n'
                              'WAMA_SERVICE_ENVIRONMENTS=""\n'
                              'WAMA_ENVIRONMENT_SERVICE_BASE_PORT="8010"\n',
                              encoding='utf-8', newline='\n')
            # `BASE_DIR` jetable = corpus et `requirements*.txt` VIDES : ce qui s'en lit en cache (le
            # socle, les semées, les déclarées) se vide à l'entrée et à la sortie — sinon le socle lu
            # vide ici le reste pour les tests suivants (vécu le 2026-12-09, `check` des mises à jour).
            from wama.common.services import library_index
            cached = (library_index.platform_libraries, library_index.semees, library_index.declarees)
            for reader in cached:
                reader.cache_clear()
            try:
                with override_settings(BASE_DIR=root), \
                        mock.patch.object(service_supervision, '_services_script', return_value=script):
                    yield root
            finally:
                for reader in cached:
                    reader.cache_clear()

    return context()


def run_data_migration(function, field: str, rows: dict) -> dict:
    """Joue une fonction de migration de DONNÉES (`RunPython`) sur une table EN MÉMOIRE :
    `rows` = {pk: valeur du champ `field`}, modifié en place et rendu. Couvre ce qu'utilisent les
    migrations de préfixage en clés de catalogue (`exclude(<champ>__in / __contains)`,
    `filter(pk= / <champ>__startswith=)`, `values_list`, `update`) — sans base, donc sans dépendre
    de l'état du catalogue. Était écrite pour le seul `ai_model` de l'enhancer (2026-10-06) ;
    l'avatarizer (`animation_model`, 2026-10-07) en avait besoin sous un autre nom de champ."""
    from unittest import mock

    class _Rows:
        def __init__(self, pks):
            self.pks = list(pks)

        def _keep(self, test):
            return _Rows(pk for pk in self.pks if test(rows[pk]))

        def exclude(self, **lookup):
            (key, arg), = lookup.items()
            if key == f'{field}__in':
                return self._keep(lambda v: v not in arg)
            if key == f'{field}__contains':
                return self._keep(lambda v: arg not in (v or ''))
            if key == f'{field}__startswith':
                return self._keep(lambda v: not (v or '').startswith(arg))
            raise AssertionError(f'lookup non couvert par la doublure : {key}')

        def filter(self, **lookup):
            (key, arg), = lookup.items()
            if key == 'pk':
                return _Rows([arg])
            if key == f'{field}__startswith':
                return self._keep(lambda v: (v or '').startswith(arg))
            if key == f'{field}__in':
                return self._keep(lambda v: v in arg)
            raise AssertionError(f'lookup non couvert par la doublure : {key}')

        def values_list(self, *fields):
            return [(pk, rows[pk]) for pk in self.pks]

        def update(self, **values):
            for pk in self.pks:
                rows[pk] = values[field]

    model = type('Model', (), {'objects': _Rows(rows)})
    function(mock.Mock(get_model=lambda app, name: model), None)
    return rows


# ── Les vues de lot RETENUES par la fabrique ────────────────────────────────────────────────────
#
# `make_batch_views` RETIENT les vues qu'elle construit avec la déclaration de l'élément
# (`batch_views._ELEMENT_DECLARATIONS[modèle]['batch_views']`, « Les gestes du lot, retenus… ») :
# c'est par elles que les outils de l'assistant appellent le bouton. Un test qui en construit pour
# un modèle RÉEL avec son propre `get_user` les laisse en place — le lot d'un module joué après lui
# se lance alors sous le compte d'un test fini (« lot introuvable » : relevé le 2026-12-24 pour
# `tests_batch_views`, puis pour `tests_batch_identity`). Qui en construit prend la photo avant, et
# la rend en sortie.
def retained_batch_views() -> dict:
    """`{modèle: vues retenues | None}` — la photo de ce que la fabrique retient maintenant."""
    from wama.common.utils import batch_views
    return {model: declared.get('batch_views')
            for model, declared in batch_views._ELEMENT_DECLARATIONS.items()}


def give_back_batch_views(kept: dict) -> None:
    """Rend à chaque modèle de la photo `kept` les vues qu'il avait (aucune : la clé s'efface)."""
    from wama.common.utils import batch_views
    for model, views in kept.items():
        declared = batch_views._ELEMENT_DECLARATIONS.get(model)
        if declared is None:
            continue
        if views is None:
            declared.pop('batch_views', None)
        else:
            declared['batch_views'] = views
