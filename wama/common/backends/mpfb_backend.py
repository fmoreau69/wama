"""MPFB (MakeHuman) — un personnage 3D complet, fabriqué par RÉGLAGES (tâche `character-creation`) : corps,
visage expressif, vêtements, squelette, en un GLB que le moteur d'avatar (`talkinghead`) anime. AUCUN ORM.
`ROADMAP §17ter`.

Rien d'appris ici, donc ni carte graphique ni tirage par un modèle : MPFB est une EXTENSION de Blender. Elle
s'exécute dans le Blender que WAMA installe pour lui (`common/utils/blender_host`), par le script
`common/program_scripts/mpfb_character.py`. Code et hôte sont des librairies de la route
(`manifests/libraries/mpfb.json`, qui requiert `blender`) ; les éléments (peaux, vêtements, coiffures, formes
du visage — CC0) et le squelette de TalkingHead (MIT) sont les fichiers DÉCLARÉS du modèle, que le pilote
`files` installe. Ce backend ne télécharge rien.

Ce que ce backend décide :
  • toujours une personne ADULTE (`ADULT_AGE`, le corps de 25 ans de MakeHuman) et toujours HABILLÉE, d'une
    tenue couvrante et de chaussures : les réglages de MPFB vont de l'enfant au vieillard, et son corps nu
    est modelé. Le script le revérifie ;
  • ce qui n'est pas demandé est TIRÉ d'une graine : la même graine rend la même personne ;
  • chaque passage n'extrait des archives que les éléments qu'il porte.
"""
from __future__ import annotations

import json
import random
import shutil
import zipfile
from pathlib import Path
from typing import Optional

from .character_creation_base import CharacterCreationBackend

MODEL_KEY = 'makehuman:makehuman'

#: Commit du dépôt de TalkingHead dont vient le squelette (MIT) — celui que le moteur d'avatar attend.
TALKINGHEAD_REVISION = '7dfb8c08d76ade04d399c9f93347d606cfa426f1'
SKELETON, WEIGHTS = 'talkinghead.mpfbskel', 'talkinghead.mhw'
ELEMENTS = 'makehuman_system_assets_cc0.zip'
FACE_SHAPES = ('faceunits01.zip', 'visemes02.zip')


def _talkinghead(name):
    return {'source': 'github', 'repo': 'met4citizen/TalkingHead', 'revision': TALKINGHEAD_REVISION,
            'file': f'blender/MPFB/{name}'}


#: Les fichiers DÉCLARÉS (forme du pilote `files`). Le serveur de MakeHuman ne publie pas d'empreinte :
#: tailles et empreintes MESURÉES le 2026-12-26. Les archives restent telles quelles.
MAKEHUMAN_FILES = [
    {'path': ELEMENTS, 'size': 280737770,
     'sha256': 'b542127a8e25547c7c29c19f2d1d2adb9a664c80396ecd694095dbc8028a0107',
     'origin': {'source': 'makehuman',
                'file': 'asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip'}},
    {'path': FACE_SHAPES[0], 'size': 257821,
     'sha256': 'd113107bd7eb59f3af4df6fc0ec29bfcc593f496d0b336aec14f086a80ce7146',
     'origin': {'source': 'makehuman', 'file': 'functional/faceunits01.zip'}},
    {'path': FACE_SHAPES[1], 'size': 130733,
     'sha256': 'a69ab6fb95ddd5f56f70acc7e859f5f9c6ae613c527d577ea1571eff2183d29e',
     'origin': {'source': 'makehuman', 'file': 'functional/visemes02.zip'}},
    {'path': SKELETON, 'size': 80119,
     'sha256': 'a3965c8298137dbc07cadcd0863974fc2e523a62245cf4719b5f266d9cbad058',
     'origin': _talkinghead(SKELETON)},
    {'path': WEIGHTS, 'size': 2922565,
     'sha256': '8d0175a31e2255a322efbcd051a2a0c738a552168feaa28a3975d6be22c8af0e',
     'origin': _talkinghead(WEIGHTS)},
]

#: Ce que Blender exécute.
SCRIPT = Path(__file__).resolve().parent.parent / 'program_scripts' / 'mpfb_character.py'

GENDERS = ('female', 'male')
ORIGINS = ('african', 'asian', 'caucasian')
#: L'âge le plus jeune admis, et celui du bout de l'échelle. MakeHuman compte de 0 à 1 : 0,5 est le corps
#: adulte (25 ans), 1 celui de 90 ans ; en dessous de 0,5, un adolescent puis un enfant.
ADULT_AGE, OLDEST_AGE = 25, 90
ADULT_SCALE = 0.5
#: Tenues COUVRANTES seulement : le short et le haut court du paquet ne sont pas proposés.
OUTFITS = {'female': ('female_casualsuit01', 'female_elegantsuit01'),
           'male': ('male_casualsuit01', 'male_casualsuit02', 'male_casualsuit03', 'male_casualsuit04',
                    'male_casualsuit05', 'male_casualsuit06', 'male_elegantsuit01', 'male_worksuit01')}
HAIR = {'female': ('afro01', 'bob01', 'bob02', 'braid01', 'long01', 'ponytail01', 'short03'),
        'male': ('afro01', 'short01', 'short02', 'short03', 'short04')}
SHOES = ('shoes01', 'shoes03', 'shoes04', 'shoes05', 'shoes06')
EYEBROWS = tuple(f'eyebrow{n:03d}' for n in range(1, 13))
EYELASHES = tuple(f'eyelashes{n:02d}' for n in range(1, 5))
#: Bornes du tirage d'une corpulence non demandée (l'échelle va de 0 à 100) : pas de corps extrême.
ORDINARY = (30, 70)
#: Les mots d'un personnage (`label`) ; ceux des écrans vivent dans le schéma de l'app.
WORDS = {'female': 'femme', 'male': 'homme'}


def recipe(seed: int = 0, gender: str = '', origin: str = '', age: Optional[int] = None,
           height: Optional[int] = None, weight: Optional[int] = None, muscle: Optional[int] = None,
           hair: str = '', outfit: str = '') -> dict:
    """La recette d'un personnage : `{body, skin, parts}`, telle que la lit le script, et `settings`, chaque
    réglage tel qu'il est joué, tirages compris (redonnés, ils refont la même personne). `age` en années ;
    `height`, `weight`, `muscle` de 0 à 100. Une valeur hors de ce qui existe est REFUSÉE (`ValueError`).
    Une coiffure ou une tenue DEMANDÉE va à toute personne ; seul le TIRAGE suit le genre."""
    draw = random.Random(seed)

    def among(name, value, choices, drawn_from=None):
        if value and value not in choices:
            raise ValueError(f"{name} : {value!r} — {', '.join(choices)}")
        drawn = draw.choice(drawn_from or choices)  # toujours tiré : un choix ne décale pas les suivants
        return value or drawn

    def within(name, value, low, high, drawn):
        if value is not None and not low <= value <= high:
            raise ValueError(f'{name} : {value} — de {low} à {high}')
        return drawn if value is None else value

    def every(by_gender):
        return tuple(dict.fromkeys(name for names in by_gender.values() for name in names))

    gender = among('gender', gender, GENDERS)
    origin = among('origin', origin, ORIGINS)
    age = within('age', age, ADULT_AGE, OLDEST_AGE, draw.randint(ADULT_AGE, 70))
    height, weight, muscle = (within(name, value, 0, 100, draw.randint(*ORDINARY)) for name, value in
                              (('height', height), ('weight', weight), ('muscle', muscle)))
    hair = among('hair', hair, every(HAIR), HAIR[gender])
    outfit = among('outfit', outfit, every(OUTFITS), OUTFITS[gender])
    brows, lashes, shoes = draw.choice(EYEBROWS), draw.choice(EYELASHES), draw.choice(SHOES)
    look = 'young' if age < 45 else 'middleage' if age < 65 else 'old'
    skin = f'{look}_{origin}_{gender}'
    body = {'gender': float(gender == 'male'), 'muscle': muscle / 100, 'weight': weight / 100,
            'height': height / 100,
            'age': ADULT_SCALE + (age - ADULT_AGE) / (OLDEST_AGE - ADULT_AGE) * (1 - ADULT_SCALE),
            'proportions': 0.5, 'cupsize': 0.5, 'firmness': 0.5,
            'race': {name: float(name == origin) for name in ORIGINS}}
    parts = (('Eyes', 'eyes/low-poly'), ('Teeth', 'teeth/teeth_base'), ('Tongue', 'tongue/tongue01'),
             ('Eyebrows', f'eyebrows/{brows}'), ('Eyelashes', f'eyelashes/{lashes}'), ('Hair', f'hair/{hair}'),
             ('Clothes', f'clothes/{outfit}'), ('Clothes', f'clothes/{shoes}'))
    return {'body': body, 'skin': f'skins/{skin}/{skin}.mhmat',
            'parts': [{'kind': kind, 'path': f"{folder}/{folder.rsplit('/', 1)[1]}.mhclo"}
                      for kind, folder in parts],
            'settings': {'seed': seed, 'gender': gender, 'origin': origin, 'age': age, 'height': height,
                         'weight': weight, 'muscle': muscle, 'hair': hair, 'outfit': outfit}}


def model_folder() -> Path:
    """Le dossier du modèle, où le pilote `files` pose les fichiers déclarés."""
    from django.conf import settings
    return Path(settings.MODEL_PATHS['vision']['makehuman'])


def _lay_elements(source: Path, data: Path, wanted: dict) -> None:
    """Pose dans `data` (le dossier de données de MPFB pour ce passage) les seuls éléments de la recette,
    les formes du visage et le squelette."""
    folders = tuple(path.rsplit('/', 1)[0] + '/' for path in
                    [wanted['skin'], *(part['path'] for part in wanted['parts'])])
    data.mkdir(parents=True)
    for name in (*FACE_SHAPES, ELEMENTS):
        with zipfile.ZipFile(source / name) as archive:
            archive.extractall(data, [member for member in archive.namelist() if name != ELEMENTS
                                      or member.startswith((*folders, 'eyes/materials/', 'packs/'))])
    rigs = data / 'rigs'
    rigs.mkdir(exist_ok=True)
    skeleton = json.loads((source / SKELETON).read_text(encoding='utf-8'))
    # Ce que « enregistrer dans la bibliothèque » ajoute dans MPFB, et sans quoi il l'ignore.
    skeleton['identifying_bones'] = ['LeftToe_End']
    (rigs / 'talkinghead.json').write_text(json.dumps(skeleton), encoding='utf-8')
    (rigs / 'weights.talkinghead.json').write_bytes((source / WEIGHTS).read_bytes())


class MPFBBackend(CharacterCreationBackend):
    """Des réglages → un personnage 3D adulte, habillé et animable (GLB)."""

    ENGINE = 'mpfb'
    VENDORED = True
    # Clé LITTÉRALE : l'inventaire la lit par AST.
    SUPPORTED_MODELS = {'makehuman': {'model_key': 'makehuman:makehuman'}}
    REQUIRED_PACKAGES = []
    recommended_vram_gb = 0
    description = ("MPFB (MakeHuman) — personnage 3D paramétrique : corps, visage expressif, vêtements et "
                   "squelette, exécuté dans le Blender de WAMA, sans carte graphique.")

    def load(self, model: Optional[str] = None) -> bool:
        """Rien à charger : vérifie que les éléments sont installés."""
        missing = [f['path'] for f in MAKEHUMAN_FILES if not (model_folder() / f['path']).exists()]
        if missing:
            raise RuntimeError(f"MakeHuman : {', '.join(missing)} absent(s) de {model_folder()} — installer "
                               f"« MakeHuman » depuis le model manager (`pull_model {MODEL_KEY}`)")
        self._loaded = True
        return True

    def create_character(self, output_path, seed=0, gender='', origin='', age=None, height=None, weight=None,
                         muscle=None, hair='', outfit='', progress_callback=None) -> dict:
        """Le contrat (`CharacterCreationBackend.create_character`), joué dans le Blender de WAMA. Rend en
        plus `shapes`, `bones` et `meshes`, comptés par le script dans ce qu'il a exporté."""
        from wama.common.utils.blender_host import blender_session
        wanted = recipe(seed=seed, gender=gender, origin=origin, age=age, height=height, weight=weight,
                        muscle=muscle, hair=hair, outfit=outfit)
        played = wanted.pop('settings')
        self.load()
        output = Path(output_path).resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        said = progress_callback or (lambda percent: None)
        with blender_session([self.ENGINE]) as session:
            said(5)
            _lay_elements(model_folder(), session.extension_files('mpfb') / 'data', wanted)
            said(15)
            drawn = session.folder / 'character.glb'           # le passage n'écrit que dans son dossier
            made = session.run(SCRIPT, {**wanted, 'rig': 'custom.talkinghead', 'output': str(drawn)})
            shutil.move(str(drawn), str(output))
        said(100)
        return {'path': str(output), 'employed': played,
                'label': f"{WORDS[played['gender']]}, {played['age']} ans", **made}
