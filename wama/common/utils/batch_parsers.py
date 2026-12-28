"""
WAMA Common — Batch file parsers

Common infrastructure for parsing batch import files across apps.

Convention batch WAMA
---------------------
Séparateur : | (pipe).  Commentaires : # en début de ligne.  Encodage : UTF-8.

Type A — Media list (apps traitant des fichiers/URLs existants) :
    Col 1 (req) : chemin absolu/relatif ou URL
    Cols 2+ (opt) : overrides de paramètres spécifiques à l'app
    Apps : anonymizer, describer, enhancer, transcriber, reader
    → parse_media_list_batch()

Type B — Content generation (apps créant de nouveaux fichiers) :
    Col 1 (req) : nom du fichier de sortie (extension auto si absente)
    Col 2 (req) : contenu principal (texte, prompt…)
    Cols 3+ (opt) : paramètres spécifiques à l'app (modèle, voix, durée…)
    Apps : synthesizer, composer, imager
    → parse_structured_batch_text()
"""

import os
import re
import shlex
import tempfile
import logging
from typing import Callable, List, Optional, Tuple, Dict

from wama.common.utils.param_schema import SettingsRefused

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Low-level: text extraction from supported file formats
# ---------------------------------------------------------------------------

#: Les formats d'un fichier de LOT — la déclaration UNIQUE du mécanisme `batch` (`mecanismes.py`), lue
#: par toutes les voies d'import d'un lot : l'onglet « Fichier de lot » (`wama_actions.lot_slot`), la
#: détection au dépôt (`batch-import.js`, `window.WAMA_LOT_FORMATS`), « Envoyer vers » et le
#: gestionnaire de fichiers (`app_modes.sent_file_domain`, `intake`), les vues de lot des apps et des
#: jumelles (`batch_file_refusal`), le lecteur (`extract_batch_file_text`) et le catalogue des apps
#: (`app_registry.TEXT_EXTENSIONS`). 2026-12-15 (Fabien : « On a un mécanisme qui gère les lots […] il
#: faut s'aligner dessus ») : six listes recopiées à côté, dont une syntaxe JSON/YAML propre à
#: l'imager, sont retirées (`REMOVAL_LEDGER R299`).
SUPPORTED_BATCH_EXTENSIONS = ('txt', 'md', 'csv', 'pdf', 'docx')


def batch_file_refusal(filename: str) -> str:
    """Le motif de refus d'un fichier de lot, ou '' s'il est d'un format de lot.

    L'onglet « Fichier de lot » de la card v4 déclare l'intention (« ce fichier EST un lot ») : il ne devine
    plus par le contenu, mais le FORMAT reste un contrat. Mesuré le 2026-09-30 : une image PNG
    posée sur l'onglet Lot de l'imager était lue comme du texte — 6 « prompts » faits d'octets
    (`\\x89PNG`, `IHDR`…), qu'« Ajouter » aurait créés. Toute vue qui parse un lot l'appelle d'abord.
    """
    ext = os.path.splitext(filename or '')[1].lstrip('.').lower()
    if ext in SUPPORTED_BATCH_EXTENSIONS:
        return ''
    formats = ', '.join(e.upper() for e in SUPPORTED_BATCH_EXTENSIONS)
    return f"« {filename} » n'est pas un fichier de lot (formats acceptés : {formats})."


# ---------------------------------------------------------------------------
# Request-level helpers (shared by all app views)
# ---------------------------------------------------------------------------

def parse_batch_file_from_request(
    request,
    parser: Optional[Callable] = None,
) -> Tuple[List[Dict], List[str]]:
    """
    Extract batch_file from request.FILES, validate extension, parse it, clean up.

    Args:
        request : Django HTTP request containing FILES['batch_file']
        parser  : callable(tmp_path) -> (items, warnings).
                  Defaults to parse_media_list_batch (Type A apps).

    Returns:
        (items, warnings) — same contract as the underlying parser.

    Raises:
        ValueError : missing file, unsupported extension, or parse error.
    """
    if parser is None:
        parser = parse_media_list_batch

    batch_file = request.FILES.get('batch_file')
    if not batch_file:
        raise ValueError('Aucun fichier fourni')

    refusal = batch_file_refusal(batch_file.name)
    if refusal:
        raise ValueError(refusal)
    ext = os.path.splitext(batch_file.name)[1][1:].lower()

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=f'.{ext}') as tmp:
            for chunk in batch_file.chunks():
                tmp.write(chunk)
            tmp_path = tmp.name
        return parser(tmp_path)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(str(exc)) from exc
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def add_filename_to_items(items: List[Dict]) -> List[Dict]:
    """
    Add a 'filename' key to each item dict derived from item['path'].
    Mutates items in place and returns them for convenience.
    """
    for item in items:
        path = item['path']
        item.setdefault('filename', path.split('/')[-1].split('\\')[-1] or path)
    return items


def batch_media_list_preview_response(request, item_enricher: Optional[Callable] = None):
    """
    Standard batch_preview view helper for Type A apps (media_list).

    Parses the uploaded batch_file, adds 'filename' to each item, optionally
    calls item_enricher(item) for app-specific extra fields, and returns a
    JsonResponse.

    Usage in a view::

        from wama.common.utils.batch_parsers import batch_media_list_preview_response

        @require_POST
        def batch_preview(request):
            return batch_media_list_preview_response(request)

    With an enricher::

        def _enrich(item):
            item['detected_type'] = file_nature(item['filename'])

        @require_POST
        def batch_preview(request):
            return batch_media_list_preview_response(request, item_enricher=_enrich)
    """
    from django.http import JsonResponse
    try:
        items, warnings = parse_batch_file_from_request(request)
    except ValueError as exc:
        return JsonResponse({'error': str(exc)}, status=400)

    add_filename_to_items(items)
    if item_enricher is not None:
        for item in items:
            item_enricher(item)

    return JsonResponse({'items': items, 'warnings': warnings, 'count': len(items)})


def extract_batch_file_text(file_path: str) -> str:
    """
    Read and return the raw text from a batch file — one of the batch file formats
    (`SUPPORTED_BATCH_EXTENSIONS`), read by the common document reader
    (`document_text.read_text`, 2026-12-01: PyPDF2 lived here, a second reader of the same text).

    Raises:
        ValueError: unsupported extension
    """
    from wama.common.utils.document_text import read_text

    refusal = batch_file_refusal(os.path.basename(file_path))
    if refusal:
        raise ValueError(refusal)
    return read_text(file_path)


# ---------------------------------------------------------------------------
# URL / media path list parser
# (anonymizer, describer, enhancer, transcriber)
# ---------------------------------------------------------------------------

def parse_media_list_batch(
    file_path: str,
) -> Tuple[List[Dict], List[str]]:
    """
    Parse a batch file containing one media path or URL per line.

    Format:
        # commentaire (ignoré)
        /chemin/relatif/vers/media.mp4
        https://example.com/media.jpg
        ...

    Le format à balises unifié (``-i <fichier> [-o …] [--clé …]``) est détecté
    automatiquement (cf. Phase B) : la balise ``-i`` alimente ``path`` et les
    autres balises (``-o``, ``-p``, ``--option``) sont transportées telles quelles
    pour les apps qui les consomment. Sinon → format legacy « 1 chemin/URL par ligne ».

    Returns:
        (items, warnings)
        Each item dict has keys: path (str), line_num (int)
        [+ output / prompt / reference / options si fournis en format à balises]
        warnings is a list of human-readable warning strings.
    """
    raw_text = extract_batch_file_text(file_path)
    if is_structured_batch_text(raw_text):
        return _structured_items_to_media(raw_text)
    return _parse_media_lines(raw_text)


#: Une ligne est une RÉFÉRENCE (URL ou chemin) si elle porte un de ces marqueurs STRUCTURELS.
#: On ne devine pas « est-ce de la prose ? » — on vérifie « est-ce adressable ? ».
_REF_SCHEME = re.compile(r'^[a-z][a-z0-9+.\-]*://', re.I)      # http://, https://, ftp://, file://
_REF_EXTENSION = re.compile(r'\.[A-Za-z0-9]{1,8}$')            # se TERMINE par une extension
_REF_CHEMIN_WIN = re.compile(r'^[A-Za-z]:[\\/]')               # C:\… ou C:/…
_REF_PREFIXES = ('/', './', '../', '~/', '\\\\')               # posix, relatif, UNC


def ligne_est_une_reference(ligne: str) -> bool:
    """Cette ligne DÉSIGNE-T-ELLE un fichier (URL ou chemin) ? — critère structurel.

    C'est le discriminant qui manquait, et son absence était un vrai défaut (mesuré le
    2026-08-22) : `_parse_media_lines` acceptait TOUTE ligne non vide comme un chemin, si
    bien que trois lignes de prose devenaient trois « médias ». Comme le front ne retombe
    sur l'upload direct que si le serveur renvoie `count == 0` (batch-import.js:140), ce
    repli ne se déclenchait JAMAIS pour un fichier texte non vide : déposer un `.txt` sur
    le converter ou le describer — deux apps qui acceptent le texte en ENTRÉE — ouvrait la
    barre de lot au lieu de créer la card du document à traiter.
    """
    return bool(
        _REF_SCHEME.match(ligne)
        or _REF_EXTENSION.search(ligne)
        or _REF_CHEMIN_WIN.match(ligne)
        or ligne.startswith(_REF_PREFIXES)
    )


def _parse_media_lines(text: str) -> Tuple[List[Dict], List[str]]:
    """Legacy « une URL/un chemin par ligne » — désormais VALIDÉ ligne à ligne.

    Règle : le fichier est une liste de médias seulement si TOUTES ses lignes utiles en
    sont. Une seule ligne non adressable suffit à dire « ce n'est pas une liste » — et
    l'appelant retombe alors sur le traitement du fichier comme CONTENU. C'est volontaire :
    un « presque-lot » silencieusement amputé de ses lignes non conformes serait pire
    qu'un refus net, et c'est le refus qui rend la voie « document » possible.
    """
    items: List[Dict] = []
    warnings: List[str] = []

    for line_num, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if not ligne_est_une_reference(line):
            apercu = line if len(line) <= 60 else line[:57] + '…'
            return [], [f"Ligne {line_num} : « {apercu} » n'est ni une URL ni un chemin — "
                        f"ce fichier n'est pas une liste de médias."]
        items.append({'path': line, 'line_num': line_num})

    if not items:
        warnings.append("Aucune entrée valide trouvée dans le fichier batch")

    return items, warnings


def _structured_items_to_media(text: str) -> Tuple[List[Dict], List[str]]:
    """Apps Type A : items structurés (CSV/balises) → liste média (``input`` → ``path``).

    Les champs ``output`` / ``prompt`` / ``reference`` / ``options`` sont
    transportés s'ils sont présents (consommés par l'app si pertinent).
    """
    norm_items, warnings = parse_structured_batch_text(text)
    items: List[Dict] = []
    for parsed in norm_items:
        path = parsed.get('input')
        if not path:
            warnings.append(
                f"Ligne {parsed.get('line_num')} : entrée (input / -i) manquante, ignorée"
            )
            continue
        item: Dict = {'path': path, 'line_num': parsed.get('line_num')}
        for key in ('output', 'prompt', 'reference'):
            if parsed.get(key):
                item[key] = parsed[key]
        if parsed.get('options'):
            item['options'] = parsed['options']
        items.append(item)

    if not items and not warnings:
        warnings.append("Aucune entrée valide trouvée dans le fichier batch")

    return items, warnings


# ---------------------------------------------------------------------------
# Composer batch parser (music / SFX generation)
# Format: nom_fichier|prompt|modèle|durée
# ---------------------------------------------------------------------------

def parse_composer_batch(
    file_path: str,
    default_model: str = 'musicgen-small',
    default_duration: float = 10.0,
) -> Tuple[List[Dict], List[str]]:
    """
    Parse a Composer batch file (pipe-separated).

    Format:
        # commentaire (ignoré)
        nom_fichier|prompt de génération|modèle|durée_en_secondes
        intro|upbeat jazz piano|musicgen-medium|20
        ambiance|dark drone|musicgen-small|15
        rain|heavy rain on tin roof|audiogen-medium|10

    Columns 3 (model) and 4 (duration in seconds) are optional.
    The model also determines the generation type (music vs sfx).

    Returns:
        (tasks, warnings)
        Each task dict has keys:
            output_filename, prompt, model, duration, generation_type, line_num
    """
    raw_text = extract_batch_file_text(file_path)
    return _parse_composer_lines(raw_text, default_model, default_duration)


def _parse_composer_lines(
    text: str,
    default_model: str,
    default_duration: float,
) -> Tuple[List[Dict], List[str]]:
    """Parse pipe-separated Composer batch lines into task dicts."""
    # Route F4b (2026-10-01) : un modèle est valide s'il est du DOMAINE du composer (catalogue,
    # tâches musique/ambiance) — plus seulement de sa liste ; la valeur est normalisée en clé.
    from wama.composer.utils.model_choice import generation_type as _generation_type
    from wama.composer.utils.model_choice import is_valid, normalize

    tasks: List[Dict] = []
    warnings: List[str] = []

    from wama.common.utils.param_schema import schema_for_app
    schema = schema_for_app('composer')         # read in the registry, never imported from the app

    for line_num, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith('#'):
            continue

        parts = [p.strip() for p in line.split('|')]

        if len(parts) < 2:
            warnings.append(
                f"Ligne {line_num} : format invalide (au moins 2 colonnes requises), ignorée"
            )
            continue

        # Column 1: output filename
        filename = parts[0]
        if not filename:
            warnings.append(f"Ligne {line_num} : nom de fichier vide, ignorée")
            continue
        if not os.path.splitext(filename)[1]:
            filename += '.wav'

        # Column 2: prompt
        prompt = parts[1]
        if not prompt:
            warnings.append(f"Ligne {line_num} : prompt vide, ignorée")
            continue

        # Columns 3 and 4 (model, duration) : the SETTINGS of the line, read and judged like any other's.
        try:
            given = judged_line_settings(
                {'line_num': line_num, 'options': dict(zip(('model', 'duration'), parts[2:4]))},
                schema, warnings)
            if given.get('model') and not is_valid(given['model']):
                raise ValueError(f"modèle inconnu « {given['model']} »")
        except ValueError as refusal:
            line_set_aside(warnings, line_num, refusal)
            continue
        model = normalize(given.get('model') or default_model)
        duration = float(given.get('duration') or default_duration)

        generation_type = _generation_type(model)

        tasks.append({
            'output_filename': filename,
            'prompt': prompt,
            'model': model,
            'duration': duration,
            'generation_type': generation_type,
            'given': given,
            'line_num': line_num,
        })

    return tasks, warnings


# ---------------------------------------------------------------------------
# Phase B — Format batch UNIFIÉ à balises (ffmpeg-style, ordre libre)
# ---------------------------------------------------------------------------
# Un seul format pour toutes les apps. Une URL/un fichier de travail et un
# prompt ne sont que des CHAMPS — l'app consomme ceux qui la concernent.
#
#   -i / --input      fichier ou URL de travail (entrée à traiter)
#   -p / --prompt     texte (génération, TTS, guidage…)
#   -r / --reference  référence (voix de clonage, mélodie, image avatar…)
#   -o / --output     nom/chemin de sortie (optionnel)
#   --clé valeur      option propre à l'app (voice, speed, model, language…)
#   -x valeur         option courte → options['x']
#
# Exemples (une ligne = un item) :
#   -i "https://…/clip.mp4" -o "résumé_1.txt"
#   -p "upbeat jazz piano" -r "melody.wav" --duration 30 -o "track_1.wav"
#
# Voir BATCH_FORMAT.md pour la matrice des champs par app.

_UNIFIED_FLAG_MAP = {
    '-i': 'input', '--input': 'input',
    '-p': 'prompt', '--prompt': 'prompt',
    '-r': 'reference', '--reference': 'reference',
    '-o': 'output', '--output': 'output',
}


def parse_unified_batch_line(line: str) -> Optional[Dict]:
    """Parse une ligne à balises → ``{input, prompt, reference, output, options{}}``.

    Renvoie ``None`` si la ligne ne contient AUCUNE balise reconnue (permet à
    l'appelant de retomber sur un parseur legacy positionnel).
    """
    try:
        tokens = shlex.split(line, comments=False, posix=True)
    except ValueError:
        tokens = line.split()

    item: Dict = {'input': None, 'prompt': None, 'reference': None, 'output': None, 'options': {}}
    found = False
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ''
        if tok in _UNIFIED_FLAG_MAP:
            item[_UNIFIED_FLAG_MAP[tok]] = nxt
            found = True
            i += 2
        elif tok.startswith('--') and len(tok) > 2:
            item['options'][tok[2:]] = nxt
            found = True
            i += 2
        elif tok.startswith('-') and len(tok) > 1:
            item['options'][tok[1:]] = nxt
            found = True
            i += 2
        else:
            i += 1
    return item if found else None


def is_unified_batch_text(text: str) -> bool:
    """True si le fichier utilise le format à balises (1ʳᵉ ligne utile commence par une balise)."""
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith('#'):
            continue
        first = s.split(None, 1)[0]
        return first in _UNIFIED_FLAG_MAP or (first.startswith('-') and len(first) > 1)
    return False


def _parse_balise_text(text: str) -> Tuple[List[Dict], List[str]]:
    """Parse le format à balises (ffmpeg-style) → items normalisés."""
    items: List[Dict] = []
    warnings: List[str] = []
    for line_num, line in enumerate(text.splitlines(), start=1):
        s = line.strip()
        if not s or s.startswith('#'):
            continue
        parsed = parse_unified_batch_line(s)
        if parsed is None:
            warnings.append(f"Ligne {line_num} : aucune balise reconnue (-i/-p/-r/-o), ignorée")
            continue
        parsed['line_num'] = line_num
        items.append(parsed)
    if not items:
        warnings.append("Aucune entrée valide (format à balises)")
    return items, warnings


def parse_structured_batch_text(text: str) -> Tuple[List[Dict], List[str]]:
    """Parse un batch STRUCTURÉ (CSV à en-têtes OU balises) → items normalisés.

    Chaque item : ``{input, prompt, reference, output, options{}, line_num}``.
    Dispatche automatiquement : CSV à en-têtes si la 1ʳᵉ ligne utile contient des
    colonnes reconnues, sinon format à balises.
    """
    if is_csv_header_batch(text):
        return parse_csv_header_batch(text)
    return _parse_balise_text(text)


def parse_unified_batch(file_path: str) -> Tuple[List[Dict], List[str]]:
    """Parse un fichier batch structuré → liste d'items normalisés.

    Accepte le **CSV à en-têtes** (tableur) et le **format à balises**.
    Chaque item : ``{input, prompt, reference, output, options{}, line_num}``.
    L'app valide ensuite les champs requis (ex. ``input`` pour les apps média,
    ``prompt`` pour les apps génératives).
    """
    return parse_structured_batch_text(extract_batch_file_text(file_path))


def parse_batch_lines(text: str, plain_as: str = 'input') -> Tuple[List[Dict], List[str]]:
    """Les LIGNES d'un fichier de lot, quelle que soit sa famille, sous la forme normalisée des
    balises (``{input, prompt, reference, output, options{}, line_num}``).

    Structuré (CSV à en-têtes, balises) : tel quel. Sinon une ligne utile par élément, lue comme
    `plain_as` : ``'input'`` — un fichier ou une URL par ligne, et le fichier n'est une liste que
    si TOUTES ses lignes en sont (`_parse_media_lines`, famille A de `BATCH_FORMAT.md`) ;
    ``'prompt'`` — une consigne par ligne (famille B : imager, composer, synthesizer).
    Écrit le 2026-10-20 pour le Studio, qui lit un fichier de lot pour une app quelconque."""
    if is_structured_batch_text(text):
        return parse_structured_batch_text(text)
    if plain_as == 'prompt':
        lines = [{'input': None, 'prompt': line.strip(), 'reference': None, 'output': None,
                  'options': {}, 'line_num': n}
                 for n, line in enumerate(text.splitlines(), start=1)
                 if line.strip() and not line.strip().startswith('#')]
        return lines, ([] if lines else ["Aucune consigne trouvée dans le fichier de lot"])
    media, warnings = _parse_media_lines(text)
    return ([{'input': m['path'], 'prompt': None, 'reference': None, 'output': None,
              'options': {}, 'line_num': m['line_num']} for m in media], warnings)


#: Les rôles d'une ligne de lot (balises `-i` / `-p` / `-r`) — chacun va au port de son GROUPE.
LINE_ROLES = ('input', 'prompt', 'reference')


def line_to_ports(line: Dict, ports: List[Dict]) -> Tuple[Dict, Dict]:
    """Une ligne de lot rangée dans les PORTS d'un nœud — `({port: valeur}, réglages)`.

    La question restée ouverte à la card v4 (`CARD_DESIGN §11.11`, adoption : « les colonnes du
    lot nomment des RÔLES, pas des ports — à terme des colonnes au nom du port, `-i`/`-r` en
    alias ») : une colonne (ou une option `--<port>`) qui porte le NOM d'un port va à ce port ;
    les rôles restent des alias, chacun vers le port de son groupe :
      • `input` (`-i`)     → le port de travail principal (`entry_form`) ;
      • `prompt` (`-p`)    → le port TEXTE principal (`principal_text_port` : la consigne, sinon
                             le contenu texte — le texte à dire du synthesizer, `work_text` ; une
                             ligne qui donne AUSSI son `-i` sur ce port garde le fichier, « l'un
                             ou l'autre » de la card) ;
      • `reference` (`-r`) → un port de référence, à défaut un port de travail que l'`input` ne
                             prend pas (l'avatar de l'avatarizer, `-r` dans son lot) — celui de
                             la NATURE du fichier quand il y en a plusieurs (le composer :
                             partition ou audio, 2026-11-06), sinon le premier.
    Les autres options sont des RÉGLAGES de l'élément. Lève `ValueError` sur un rôle rempli
    qu'aucun port de ce nœud ne reçoit : une colonne ne se perd pas en silence.
    `ports` : la forme de `studio_node_ports()['inputs']`. Écrit le 2026-10-20 pour le Studio,
    qui range une ligne pour n'importe quelle app — aucune vue d'app ne le partageait."""
    from wama.common.app_registry import category_of_path, entry_form, principal_text_port
    ids = [p.get('id') for p in ports or [] if p.get('id')]
    group = {p.get('id'): p.get('group') for p in ports or []}
    types = {p.get('id'): p.get('types') or [] for p in ports or []}
    work = entry_form(ports)['work']
    # Le port de travail principal n'est pris que par une ligne qui donne son `input` (`-i`).
    secondary = [i for i in ids if group[i] == 'travail' and (i != work or not line.get('input'))]
    # La RÉFÉRENCE va au port de sa NATURE parmi les candidats de son rôle (2026-11-06) : le
    # composer a deux ports de travail, partition et audio, et aucune entrée `-i` — un
    # `-r theme.wav` n'avait que la partition pour candidat. Aucun candidat de cette nature : le
    # premier, comme avant.
    candidates = [i for i in ids if group[i] == 'reference'] or secondary
    nature = category_of_path(line.get('reference') or '')
    targets = {
        'input': work,
        # Le texte d'une ligne entre par le port que la card SAISIT (2026-11-28) : depuis que le
        # synthesizer dit son texte comme un contenu (`work_text`, groupe travail), « le port du
        # groupe prompt » refusait chaque ligne d'un lot de textes branché sur son nœud.
        'prompt': principal_text_port(ports),
        'reference': next((i for i in candidates if nature in types[i]), '')
                     or next(iter(candidates), ''),
    }
    settings = dict(line.get('options') or {})
    out = {pid: settings.pop(pid) for pid in ids if pid in settings}
    for role in LINE_ROLES:
        value = line.get(role)
        if not value:
            continue
        if not targets[role]:
            raise ValueError(f"Ligne {line.get('line_num', '?')} : « {role} » n'a pas de port "
                             f"où entrer ({', '.join(ids) or 'aucun port'}).")
        out.setdefault(targets[role], value)
    return out, settings


def _plain_name(name) -> str:
    """Le nom d'une colonne ou d'une option, sans casse, accents, espace ni tiret."""
    return _normalize_header(str(name)).replace('-', '_').replace(' ', '_')


def _settings_by_line_name(schema) -> Dict:
    """`{nom qu'une ligne de lot peut écrire: réglage}` — le nom du schéma, puis les autres noms qu'il
    déclare (`Param.line_names`). Une lecture pour la ligne (`line_settings`) et pour l'en-tête d'un
    tableur de réglages (`is_csv_header_batch`, 2026-12-26)."""
    from wama.common.utils.param_schema import _pget
    shown = [p for p in schema or () if _pget(p, 'type') != 'hidden']
    known = {_plain_name(_pget(p, 'name')): p for p in shown}
    for p in shown:                                   # un nom de réglage prime sur l'autre nom d'un voisin
        for name in _pget(p, 'line_names') or ():
            known.setdefault(_plain_name(name), p)
    return known


def _setting_named(known, name):
    """Le réglage que `name` désigne dans `known` (`_settings_by_line_name`), alias communs compris."""
    key = _plain_name(name)
    return known.get(key) or known.get(_OPTION_HEADER_ALIASES.get(key, key))


def line_settings(line, schema, warnings=None) -> Dict:
    """Les RÉGLAGES qu'une ligne de lot porte (`--clé valeur`, une colonne), sous leur nom de SCHÉMA —
    vide quand elle n'en dit aucun. Écrit le 2026-12-04 : six apps et le générateur les lisaient puis les
    perdaient (la ligne `-i a.mp3 --clean_mode …` naissait avec les réglages du volet, sans un mot).

    Un nom se lit sans casse ni accents, par les alias communs (`_OPTION_HEADER_ALIASES`) puis par les
    autres noms que le schéma DÉCLARE sur le réglage (`Param.line_names`, la graphie des fichiers d'avant
    d'une app : `--voice`, `--cfg`). Un nom inconnu du schéma est laissé de côté et se dit une fois dans
    `warnings`, un nombre hors de ses bornes aussi (la cascade l'y ramène) ; la programmation d'une ligne
    (`--when`, `--at`) est lue ailleurs (`services/scheduled_actions`). Le Studio lit ses lignes par
    cette même fonction, avec la même suite (2026-12-07, décision de Fabien)."""
    from wama.common.services.scheduled_actions import FIELD_AT, FIELD_WHEN
    from wama.common.utils.param_schema import _pget
    known = _settings_by_line_name(schema)
    out = {}
    for option, value in (line.get('options') or {}).items():
        if value is None or value == '':
            continue                                  # « non donné », comme une cellule vide
        key = _plain_name(option)
        param = _setting_named(known, option)
        if param is not None:
            out[_pget(param, 'name')] = value
            note = _bounds_note(param, value)
            note = note and f"Ligne {line.get('line_num') or '?'} : {note}"
        else:
            note = '' if key in (FIELD_WHEN, FIELD_AT) else \
                f"Réglage « {option} » inconnu de cette app : laissé de côté"
        if note and warnings is not None and note not in warnings:
            warnings.append(note)
    return out


def _bounds_note(param, value) -> str:
    """Ce qu'il faut dire d'un nombre LISIBLE que le schéma ramène à sa borne ('' : rien)."""
    from wama.common.utils.param_schema import NUMERIC_TYPES, _pget, coerce_params
    if _pget(param, 'type') not in NUMERIC_TYPES:
        return ''
    try:
        given = float(value)
    except (TypeError, ValueError):
        return ''                                     # illisible : la porte refuse, en le nommant
    name, low, high = _pget(param, 'name'), _pget(param, 'min'), _pget(param, 'max')
    if (low is None or given >= low) and (high is None or given <= high):
        return ''
    return f"{_pget(param, 'label') or name} {value} hors limites, ramené à {coerce_params([param], {name: value})[name]:g}"


def judged_line_settings(line, schema, warnings=None) -> Dict:
    """`line_settings`, jugés par la porte commune : lève `SettingsRefused` — ce qu'un APERÇU de lot dit
    avant toute création."""
    from wama.common.utils.param_schema import refuse_unreadable
    settings = line_settings(line, schema, warnings)
    refuse_unreadable(schema, settings)
    return settings


def line_post(post, line, schema, warnings=None) -> Dict:
    """Ce qu'une ligne POSTE pour l'élément qu'elle crée : les réglages du lot, et par-dessus les siens
    (`line_settings`) — la forme que lit toute naissance (`user_settings.new_element_settings`)."""
    if hasattr(post, 'getlist'):
        post = {name: (values[0] if len(values) == 1 else values)
                for name in post if (values := post.getlist(name))}
    return {**(post or {}), **line_settings(line, schema, warnings)}


class NoLineRetained(SettingsRefused):
    """Toutes les lignes d'un lot ont été écartées : rien n'est créé, et la réponse dit le motif de
    chacune — un 400 par la porte commune (`middleware.SettingsRefusedMiddleware`, et
    `tool_api._call_view` pour une vue appelée sans elle). Écrit le 2026-12-06 : six vues de lot
    recopiaient la même réponse après `born_lines`, cinq autres et le générateur en rendaient une
    autre (200 sans rien créer, ou 400 sans le motif). Une ligne peut être écartée pour autre chose
    qu'un réglage (sa source refusée) : c'est le LOT qui est refusé, faute d'une ligne qui tienne."""

    def __init__(self, warnings):
        super().__init__({})
        self.args = ('Aucune ligne retenue : ' + ' · '.join(warnings),)


def born_lines(lines, post, schema, born, warnings) -> List[Tuple[Dict, Dict]]:
    """`[(ligne, colonnes de réglage)]` — chaque ligne jugée AVANT que rien ne soit créé. `born(posté,
    ligne)` rend les colonnes de l'élément : la cascade de naissance de l'app. `schema` : celui de l'app,
    ou une fonction de la ligne quand sa source en décide (le domaine de l'anonymizer). Une ligne dont un
    réglage ne s'applique pas (`SettingsRefused`) est écartée avec son motif ; les autres naissent. Lève
    `NoLineRetained` quand des lignes sont données et qu'aucune ne reste."""
    out = []
    for line in lines:
        params = schema(line) if callable(schema) else schema
        try:
            out.append((line, born(line_post(post, line, params, warnings), line)))
        except ValueError as refusal:
            line_set_aside(warnings, line.get('line_num'), refusal)
    if lines and not out:
        raise NoLineRetained(warnings)
    return out


def line_set_aside(warnings, line_num, refusal) -> None:
    """Dit qu'une ligne de lot est ÉCARTÉE et pourquoi — la même phrase dans une app (`born_lines`) et
    au Studio (`studio.services.entries.element_settings`, 2026-12-07) ; elle était recopiée dans onze
    lecteurs de lot de sept fichiers."""
    warnings.append(f"Ligne {line_num or '?'} : {refusal} — ignorée")


def line_file_ports(app_id, line) -> Dict[str, str]:
    """Les FICHIERS qu'une ligne de lot donne à un élément de `app_id`, rangés dans ses PORTS —
    `{port: chemin ou URL}`. Écrit le 2026-11-06 : l'imager (`-r` → image de style), le
    synthesizer (`-r` → voix à cloner) et le composer (`-r` → morceau à reprendre) lisaient la
    colonne puis la PERDAIENT, faute d'un chemin commun entre la ligne et la card. La règle est
    celle du Studio (`line_to_ports` : une colonne au nom d'un port, sinon le port du rôle, à la
    nature du fichier) sur les ports FICHIER de l'app (`studio_node_ports`) ; la consigne et les
    réglages restent à la lecture de l'app. Lève `ValueError` (un rôle sans port)."""
    from wama.common.app_registry import studio_node_ports
    ports = [p for p in (studio_node_ports(app_id) or {}).get('inputs') or []
             if p.get('group') != 'prompt']
    values, _settings = line_to_ports({role: line.get(role) for role in ('input', 'reference')}
                                      | {'line_num': line.get('line_num')}, ports)
    return values


def line_file_inputs(user, app_id, files: Dict[str, str], fields: Dict[str, str] = None, *, model):
    """Les fichiers d'une ligne (`line_file_ports`) REÇUS comme sur la card — `({champ: entrée
    reçue}, {source: URL})`, prêts à poser sur l'élément créé (`attach_line_inputs`). Un chemin se
    DÉSIGNE (`media_paths.designate` : confinement, existence, lisibilité, puis pointer ou copier) ;
    une URL va à la SOURCE que le modèle `model` déclare pour ce champ (`WAMA_INGEST`), téléchargée à
    l'enregistrement. Le champ de chaque port est celui que dit le lecteur commun
    (`port_fields.port_field`, 2026-11-24) ; `fields` (`{port: champ}`) ne sert plus qu'aux appelants
    qui le passent encore (le code d'une jumelle générée avant). Tout se juge AVANT la création :
    lève `ValueError` (port sans champ, adresse sans source) ou `InputRefused` (désignation)."""
    from wama.common.utils.media_paths import designate
    from wama.common.utils.port_fields import port_field
    from wama.common.utils.source_ingest import is_remote
    ingest = getattr(model, 'WAMA_INGEST', None) or {}
    received, remote = {}, {}
    for port, value in (files or {}).items():
        field = fields.get(port) if fields is not None else port_field(model, port)
        if not field:
            raise ValueError(f"Le port « {port} » n'a pas de champ où entrer ici.")
        if is_remote(value):
            if ingest.get('target') != field:
                raise ValueError(f"« {value} » : une adresse ne se télécharge pas dans « {field} » ici.")
            remote[ingest.get('source', 'source_url')] = str(value).strip()
        else:
            received[field] = designate(str(value).strip(), user, app_id)
    return received, remote


def attach_line_inputs(instance, received: Dict, remote: Dict):
    """Pose sur l'élément CRÉÉ ce qu'a rendu `line_file_inputs` : chaque fichier reçu dans son champ
    (`ReceivedInput.assign`, provenance comprise) ; chaque URL dans la SOURCE que l'élément déclare
    (`WAMA_INGEST`), téléchargée à l'enregistrement."""
    for field, item in (received or {}).items():
        item.assign(instance, field)
    for source, url in (remote or {}).items():
        setattr(instance, source, url)
    if remote:
        instance.save(update_fields=list(remote))


# ---------------------------------------------------------------------------
# Phase B (suite) — Variante CSV à en-têtes (« tableur »)
# ---------------------------------------------------------------------------
# Même item normalisé que le format à balises, mais construit depuis un CSV où
# la 1ʳᵉ ligne nomme les colonnes. Le module csv gère les virgules dans une
# cellule entre guillemets (`"Bonjour, le monde"`) — donc un prompt avec des
# virgules ne casse pas la structure.
#
# En-têtes reconnus (insensibles casse/accents) → champ canonique ; toute autre
# colonne devient une option (``options[nom_colonne]``).

_CSV_HEADER_ALIASES = {
    'input': 'input', 'file': 'input', 'fichier': 'input', 'url': 'input',
    'media': 'input', 'path': 'input', 'chemin': 'input', 'entree': 'input', 'source': 'input',
    'prompt': 'prompt', 'text': 'prompt', 'texte': 'prompt', 'description': 'prompt', 'contenu': 'prompt',
    # NB : `voice`/`voix` ne sont PAS la référence — ce sont des OPTIONS (preset TTS),
    # cohérent avec le format à balises (`--voice` = option, `-r` = référence clonage).
    'reference': 'reference', 'ref': 'reference',
    'avatar': 'reference', 'melody': 'reference', 'melodie': 'reference',
    'output': 'output', 'sortie': 'output', 'name': 'output', 'nom': 'output', 'filename': 'output',
}


def _normalize_header(h: str) -> str:
    """minuscule + suppression des accents pour le matching d'en-tête."""
    import unicodedata
    h = (h or '').strip().lower()
    return ''.join(c for c in unicodedata.normalize('NFD', h)
                   if unicodedata.category(c) != 'Mn')


#: Alias FR→canonique des noms d'OPTIONS (colonnes non-cœur du mode en-têtes). Sans eux,
#: « modele » / « duree » étaient silencieusement perdus alors que --model/--duration (balises)
#: marchaient — découvert au test du sniffer (2026-07-05).
_OPTION_HEADER_ALIASES = {
    'modele': 'model',
    'duree': 'duration',
    'voix': 'voice',
    'vitesse': 'speed',
    'langue': 'language',
    'format': 'output_format',
    'qualite': 'output_quality',
}

#: Délimiteurs acceptés par le mode « en-têtes » (tableur). Le pipe permet la variante
#: « fichier|prompt|modèle|durée » AVEC ligne d'en-tête (idée Fabien 2026-07-05) : l'ordre
#: des colonnes devient libre, pour TOUTES les apps, sans nouveau format.
_CSV_DELIMITERS = [',', ';', '|', '\t']


def _sniff_csv_delimiter(header_line: str) -> str:
    """Délimiteur qui découpe le PLUS de colonnes sur la ligne d'en-tête."""
    import csv
    best, best_n = ',', 1
    for d in _CSV_DELIMITERS:
        try:
            n = len(next(csv.reader([header_line], delimiter=d)))
        except Exception:
            continue
        if n > best_n:
            best, best_n = d, n
    return best


def is_csv_header_batch(text: str, schema=None, entry: bool = False) -> bool:
    """True si la 1ʳᵉ ligne utile est un en-tête tableur (délimiteur , ; | ou tab)
    avec ≥1 colonne reconnue. `schema` : celui d'une app dont les réglages SUFFISENT
    (`settings_batch_parser`) — un seul réglage nommé suffit alors, une colonne aussi (« graine ») ;
    `entry` : elle a une entrée facultative, dont la colonne (« fichier ») suffit aussi."""
    import csv
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith('#'):
            continue
        try:
            row = next(csv.reader([s], delimiter=_sniff_csv_delimiter(s)))
        except Exception:
            return False
        if schema is not None:
            known = _settings_by_line_name(schema)
            return any(_setting_named(known, column) is not None
                       or (entry and _CSV_HEADER_ALIASES.get(_normalize_header(column)) == 'input')
                       for column in row)
        if len(row) < 2:
            return False
        canon = {_CSV_HEADER_ALIASES.get(_normalize_header(c)) for c in row}
        return bool(canon & {'input', 'prompt', 'reference'})
    return False


def parse_csv_header_batch(text: str, schema=None) -> Tuple[List[Dict], List[str]]:
    """Parse un tableur à en-têtes (délimiteur sniffé) → items normalisés (clés des balises).
    `schema` (une app dont les réglages suffisent, `settings_batch_parser`) : une colonne qui nomme un réglage lui
    appartient, avant l'alias commun (« nom » = le nom de l'élément, pas sa sortie), et une ligne n'a
    pas à désigner un fichier ni une consigne."""
    import csv
    import io
    known = _settings_by_line_name(schema) if schema is not None else {}
    items: List[Dict] = []
    warnings: List[str] = []

    # On retire les lignes de commentaire AVANT l'en-tête / entre les lignes.
    kept = [l for l in text.splitlines() if not l.strip().startswith('#')]
    delim = _sniff_csv_delimiter(kept[0]) if kept else ','
    reader = csv.DictReader(io.StringIO('\n'.join(kept)), delimiter=delim)

    # En-tête → ligne 1 ; les données commencent en ligne 2.
    for idx, row in enumerate(reader, start=2):
        item: Dict = {'input': None, 'prompt': None, 'reference': None,
                      'output': None, 'options': {}, 'line_num': idx}
        for header, val in row.items():
            if header is None or val is None:
                continue
            val = val.strip()
            if not val:
                continue
            canon = ('' if _setting_named(known, header) is not None
                     else _CSV_HEADER_ALIASES.get(_normalize_header(header)))
            if canon:
                item[canon] = val
            else:
                key = _normalize_header(header)
                item['options'][_OPTION_HEADER_ALIASES.get(key, key)] = val
        if schema is None and not any([item['input'], item['prompt'], item['reference']]):
            warnings.append(f"Ligne {idx} : aucune colonne utile (input/prompt/reference), ignorée")
            continue
        items.append(item)

    if not items:
        warnings.append("Aucune ligne valide (CSV à en-têtes)")
    return items, warnings


def settings_batch_parser(schema, entry: bool = False) -> Callable:
    """Le lecteur d'un fichier de lot pour une app dont les RÉGLAGES SUFFISENT (`entry_form` :
    `settings_suffice`, 2026-12-26) — une ligne est un élément décrit par ses seuls réglages : un tableur
    dont l'en-tête les nomme, ou des balises (`--genre female --graine 12`). Mêmes lignes, mêmes lecteurs que
    les autres apps ; s'emploie comme `parser` de `parse_batch_file_from_request`. Un fichier dont aucune ligne
    ne nomme un réglage n'est pas un lot : aucune ligne, et la raison. Une colonne de rôle (un fichier, une
    consigne) se dit et n'est pas lue : cette app n'en reçoit pas.

    `entry` (2026-12-28) : l'app a une entrée FACULTATIVE — une ligne peut donner son fichier (« fichier »,
    `-i`), seul ou à côté de ses réglages, et une simple liste de fichiers est un lot comme partout."""
    kept = ('input',) if entry else ()

    def parse(file_path):
        text = extract_batch_file_text(file_path)
        if is_csv_header_batch(text, schema, entry):
            lines, warnings = parse_csv_header_batch(text, schema)
        elif is_unified_batch_text(text):
            lines, warnings = _parse_balise_text(text)
        else:
            listed = _parse_media_lines(text)[0] if entry else []
            if listed:
                return [{'input': item['path'], 'options': {}, 'line_num': item['line_num']}
                        for item in listed], []
            return [], ["Aucun réglage nommé dans ce fichier : la première ligne nomme les colonnes, "
                        "ou chaque ligne écrit « --réglage valeur »"
                        + (', ou désigne un fichier' if entry else '')]
        for line in lines:
            given = [role for role in LINE_ROLES if line.get(role) and role not in kept]
            if given:
                line_num, roles = line.get('line_num'), ', '.join(given)
                warnings.append(f"Ligne {line_num} : {roles} laissé de côté — cette app "
                                + ("ne le reçoit pas" if entry else "n'a pas d'entrée"))
                line.update(dict.fromkeys(given))
        return lines, warnings
    return parse


def settings_line_label(line, schema) -> str:
    """Une ligne de réglages en clair, pour l'aperçu d'un lot : son nom si elle en donne un, sinon celui de
    son fichier, sinon ses réglages (« Genre : Femme · Âge : 40 »), sinon ce que le vide veut dire."""
    from wama.common.utils.card_chips import display_value
    from wama.common.utils.param_schema import _pget
    from wama.common.utils.batch_views import LABEL_FIELDS
    values = line_settings(line, schema)
    own = next((values[n] for n in LABEL_FIELDS if values.get(n)), '')
    if own:
        return str(own)
    if line.get('input'):
        return add_filename_to_items([{'path': str(line['input'])}])[0]['filename']
    by_name = {_pget(p, 'name'): p for p in schema or ()}
    said = [f"{_pget(by_name[n], 'label') or n} : "
            f"{display_value(by_name[n] if isinstance(by_name[n], dict) else by_name[n].to_dict(), v)}"
            for n, v in values.items()]
    return ' · '.join(said) or f"Ligne {line.get('line_num') or '?'} (réglages du volet)"


def batch_settings_preview_response(request, schema, entry: bool = False):
    """La réponse de `batch_preview` d'une app dont les réglages suffisent (`settings_batch_parser`, et son
    `entry`) — la forme de
    `batch_media_list_preview_response` (`{items, warnings, count}`), chaque ligne nommée par ce qu'elle
    règle, une ligne refusée par le schéma écartée avec son motif AVANT toute création."""
    from django.http import JsonResponse
    try:
        lines, warnings = parse_batch_file_from_request(request, parser=settings_batch_parser(schema, entry))
    except ValueError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    items = []
    for line in lines:
        try:
            judged_line_settings(line, schema, warnings)
        except ValueError as refusal:
            line_set_aside(warnings, line.get('line_num'), refusal)
            continue
        items.append(dict(line, path=line.get('input') or '', filename=settings_line_label(line, schema)))
    return JsonResponse({'items': items, 'warnings': warnings, 'count': len(items)})


def is_structured_batch_text(text: str) -> bool:
    """True si le texte est un batch structuré (CSV à en-têtes OU balises)."""
    return is_csv_header_batch(text) or is_unified_batch_text(text)


def build_batch_template(fields, example, *, app_label='', positional=True, notes=()):
    """Génère le TEMPLATE batch d'une app depuis sa DÉCLARATION de champs (A5-23).

    Une seule source pour le fichier téléchargeable : documente les syntaxes
    auto-détectées et fournit la ligne d'en-têtes + une ligne d'exemple.
    `fields` = noms de colonnes (alias FR acceptés), `example` = {champ: valeur}.
    `positional` : False pour une app dont le lecteur n'accepte que les syntaxes structurées
    (avatarizer : une ligne sans en-tête ni balise est refusée) — le gabarit ne l'annonce pas.
    `notes` : lignes de commentaire PROPRES à l'app (avatarizer : ses deux modes), après les
    syntaxes. Les deux du 2026-11-02, quand sept apps écrivaient encore leur gabarit à la main.

    ⚠ UN SEUL CHAMP → PAS de ligne d'en-têtes. L'en-tête n'a qu'un rôle, déclarer l'ORDRE des
    colonnes ; avec une colonne il n'y a pas d'ordre, et il devient nuisible : les apps à liste
    de médias lisent le fichier avec `_parse_media_lines`, qui n'accepte QUE des URL/chemins,
    ABANDONNE le fichier entier à la première ligne qui n'en est pas une… et l'en-tête est la
    première. Le gabarit du transcriber rendait donc 0 élément dans son PROPRE aperçu (mesuré
    le 2026-08-27 en exerçant le geste : `« fichier »` + 1 URL → 0 item ; la même URL seule → 1).
    """
    # … sauf quand le lecteur n'accepte QUE les syntaxes structurées (`positional` False) : c'est
    # l'en-tête qui dit alors ce que porte la colonne.
    lignes_de_donnees = ([] if positional and len(fields) <= 1 else ['|'.join(fields)])
    lignes_de_donnees.append('|'.join(str(example.get(f, '')) for f in fields))
    lines = [
        f"# Template batch {app_label} — {3 if positional else 2} syntaxes acceptées "
        "(détection automatique) :",
        "#  1) TABLEUR à ligne d'en-têtes — délimiteur , ; | ou tabulation ; ordre des colonnes LIBRE",
        "#  2) BALISES style CLI : -i entrée · -p \"prompt\" · -r référence · -o sortie · --option valeur",
        *(["#  3) POSITIONNEL hérité : valeurs séparées par | dans l'ordre ci-dessous, SANS en-tête"]
          if positional else []),
        *_schedule_template_lines(),
        *(f'# {note}' for note in notes),
        "# Les lignes commençant par # sont des commentaires.",
        *lignes_de_donnees,
    ]
    return '\n'.join(lines) + '\n'


def accepted_formats_note(app, domain=None) -> str:
    """« Formats acceptés : … » — les extensions que l'app DÉCLARE (`input_extensions` du
    catalogue, la porte `accepts_file`), bornées aux catégories d'un domaine s'il est nommé
    (`app_modes.accepts`). `''` pour une app sans liste déclarée. Le reader et l'audio de
    l'enhancer la recopiaient à la main dans leur gabarit (2026-11-02)."""
    from wama.common.app_registry import APP_CATALOG, category_of_path
    exts = [e if e.startswith('.') else f'.{e}'
            for e in (APP_CATALOG.get(app) or {}).get('input_extensions') or ()]
    if domain:
        from wama.common.utils.app_modes import accepts
        wanted = set(accepts(app, domain))
        exts = [e for e in exts if category_of_path(f'x{e}') in wanted]
    return f"Formats acceptés : {', '.join(sorted(set(e.lower() for e in exts)))}" if exts else ''


def batch_template_response(app_id, fields, example, *, label='', positional=True, notes=(),
                            app=None, domain=None):
    """La RÉPONSE de la vue `batch_template` d'une app : le gabarit de `build_batch_template`,
    servi en pièce jointe sous `batch_<app_id>_template.txt` (la clé d'un domaine, `enhancer.audio`,
    y devient `enhancer_audio`), avec les formats que l'app déclare
    quand une colonne désigne un fichier d'entrée (`accepted_formats_note` : `app`, défaut
    `app_id`, et son `domain` s'il y a lieu). Onze vues
    l'écrivaient chacune (2026-11-02) : sept un texte à la main, quatre un appel à la brique sous
    trois noms de fichier — l'app ne déclare plus que ses colonnes, son exemple et ce qui lui
    est propre."""
    from django.http import HttpResponse
    # Les formats ne se disent que si une colonne DÉSIGNE un fichier d'entrée (l'alias `input`) :
    # la ligne d'un lot de synthèse est un texte, pas un fichier.
    takes_files = any(_CSV_HEADER_ALIASES.get(_normalize_header(f)) == 'input' for f in fields)
    formats = accepted_formats_note(app or app_id, domain) if takes_files else ''
    response = HttpResponse(
        build_batch_template(fields, example, app_label=label or app_id, positional=positional,
                             notes=[*notes, *([formats] if formats else [])]),
        content_type='text/plain; charset=utf-8')
    name = str(app_id).replace('.', '_')
    response['Content-Disposition'] = f'attachment; filename="batch_{name}_template.txt"'
    return response


def settings_template_response(app_id, schema, entry: bool = False):
    """Le gabarit de lot d'une app dont les réglages suffisent (`settings_batch_parser`, 2026-12-26 ; `entry` :
    sa colonne « fichier », facultative, avec les formats qu'elle reçoit) : une colonne par
    réglage du schéma, une ligne d'exemple faite de ce qu'il déclare — sa valeur par défaut, sinon son
    premier choix, sinon le milieu de ses bornes (le bas d'une échelle est un extrême) —, et les valeurs
    qu'une colonne à choix accepte. Une graine, un réglage qui dépend d'un autre restent vides dans
    l'exemple, et une cellule vide garde son sens : le réglage du volet."""
    from wama.common.utils.param_schema import SEED, _pget
    shown = [p for p in schema or () if _pget(p, 'type') != 'hidden']

    def example(p):
        if _pget(p, 'show_if') or _pget(p, 'type') == SEED:
            return ''
        low, high = _pget(p, 'min'), _pget(p, 'max')
        middle = low if low is None or high is None else (low + high) / 2
        if middle is not None and all(isinstance(b, int) for b in (low, high)):
            middle = int(middle)
        candidates = [_pget(p, 'default'), *(value for value, _label in pairs(p)), middle]
        return next((v for v in candidates if v not in (None, '')), '')

    def pairs(p):
        return [c if isinstance(c, (list, tuple)) else (c, c) for c in _pget(p, 'choices') or ()]
    names = [_pget(p, 'name') for p in shown]
    accepted = [f"{_pget(p, 'name')} : " + ', '.join(
        f'{value} ({label})' if str(label) != str(value) else str(value)
        for value, label in pairs(p) if value not in (None, '')) for p in shown if pairs(p)]
    return batch_template_response(
        app_id, ['fichier', *names] if entry else names, {_pget(p, 'name'): example(p) for p in shown},
        label=f'{app_id} (un élément par ligne, décrit par ses réglages)', positional=False,
        notes=[*(['fichier : facultatif — sans lui, les réglages de la ligne suffisent.'] if entry else []),
               'Une cellule vide, ou une colonne retirée, garde le réglage du volet.', *accepted])


def _schedule_template_lines():
    """Les options de PROGRAMMATION d'une ligne, lues au SCHÉMA de la programmation
    (`scheduled_actions.schedule_params`) — les noms et les valeurs ne sont pas réécrits ici."""
    try:
        from wama.common.services.scheduled_actions import (FIELD_AT, FIELD_WHEN,
                                                             schedule_params)
        when = next(p for p in schedule_params() if p.name == FIELD_WHEN)
    except Exception:
        return []
    values = '|'.join(v for v, _ in when.choices or ())
    return [f"#  Programmer une ligne (syntaxes 1 et 2) : --{FIELD_WHEN} {values} · "
            f"--{FIELD_AT} AAAA-MM-JJTHH:MM (colonnes « {FIELD_WHEN} » / « {FIELD_AT} »)"]


def apply_indexed_output_names(tasks, source_name, default_ext, *, key='output_filename'):
    """Nomme les sorties manquantes : ``<stem_du_fichier_batch>_<NN>.<ext>``.

    **Décision projet (Cas 2)** : un fichier batch de N prompts SANS nom de sortie
    par ligne → noms dérivés du **nom du fichier batch**, indexés 01, 02, 03…
    (ex. ``poems.csv`` → ``poems_01.wav``, ``poems_02.wav``).

    - N'écrase **jamais** un nom explicite (``-o`` / colonne ``output``) ; lui ajoute
      seulement l'extension si absente.
    - L'index est la position (1-based) de la tâche dans la liste.
    """
    import os
    stem = os.path.splitext(os.path.basename(source_name or 'batch'))[0] or 'batch'
    ext = (default_ext or 'out').lstrip('.')
    for i, t in enumerate(tasks, start=1):
        cur = (t.get(key) or '').strip()
        if not cur:
            t[key] = f"{stem}_{i:02d}.{ext}"
        elif not os.path.splitext(cur)[1]:
            t[key] = f"{cur}.{ext}"
    return tasks
