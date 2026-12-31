"""
WAMA Common — Application Registry

Single source of truth for all app specifications:
  - accepted input extensions (used by upload validation, FileManager send-to)
  - batch type and support
  - import capabilities (URL, YouTube)
  - output types
  - conventions conformity status

Re-exports CONVERTER_OUTPUT_FORMATS from converter.utils.format_router so that
other apps and templates can reference it via a single import from app_registry.

Usage:
    from wama.common.app_registry import APP_CATALOG, AUDIO_EXTENSIONS, IMAGE_EXTENSIONS
    from wama.common.app_registry import get_app_extensions_for_filemanager
    from wama.common.app_registry import CONVERTER_OUTPUT_FORMATS
"""

# ---------------------------------------------------------------------------
# Centralized extension constants
# ---------------------------------------------------------------------------

AUDIO_EXTENSIONS = ('.mp3', '.wav', '.flac', '.ogg', '.m4a', '.aac', '.opus', '.wma',
                    '.aiff', '.aif')

# Échantillons de VOIX (clonage/consigne) : politique d'acceptation partagée
# synthesizer/avatarizer — le même quadruplet était recopié 5 fois. SANS points
# (format attendu par FileExtensionValidator).
VOICE_SAMPLE_EXTENSIONS = ['wav', 'mp3', 'flac', 'ogg']

IMAGE_EXTENSIONS = ('.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tif', '.tiff', '.heic', '.gif',
                    '.heif', '.avif')

VIDEO_EXTENSIONS = ('.mp4', '.webm', '.mkv', '.avi', '.mov', '.flv', '.mpg', '.mpeg', '.qt',
                    '.3gp', '.wmv', '.ts', '.m4v')

# OCR-readable inputs (PDF + scanned images) — used by Reader.
OCR_INPUT_EXTENSIONS = ('.pdf', '.jpg', '.jpeg', '.png', '.tiff', '.tif', '.webp', '.bmp')

# Les formats d'un fichier de LOT, LUS à la déclaration du mécanisme `batch` (2026-12-15 : la même
# liste était recopiée ici, « = SUPPORTED_BATCH_EXTENSIONS » en commentaire — `REMOVAL_LEDGER R299`).
from wama.common.utils.batch_parsers import SUPPORTED_BATCH_EXTENSIONS as _LOT_FORMATS  # noqa: E402
TEXT_EXTENSIONS = tuple('.' + e for e in _LOT_FORMATS)
from wama.common.utils.object3d import READ_FORMATS  # noqa: E402  (sans Django : des noms de formats)

# Rich text-document + ebook formats (Pandoc + PyMuPDF + Calibre) — generic.
# Mirrors SUPPORTED_CONVERSIONS['document']['input'] in converter/utils/format_router.py.
DOCUMENT_EXTENSIONS = ('.pdf', '.docx', '.md', '.markdown', '.html',
                       '.htm', '.txt', '.rtf', '.odt', '.epub', '.fb2',
                       '.tex', '.latex', '.mobi', '.azw3', '.azw')

# Archive formats (Converter archive backend — stdlib + optional py7zr/rarfile).
ARCHIVE_EXTENSIONS = ('.zip', '.tar', '.gz', '.tgz', '.bz2', '.tbz2',
                      '.xz', '.txz', '.7z', '.rar')

# 3D object formats (chaîne objets 3D — ROADMAP §17ter, consigné 2026-08-18).
# Pivot d'interéchange = GLB ; FBX/USD visés côté passerelle Unreal/virtualib.
# Déclaré UNE fois ici : catégorie '3d' — normalize_types / category_of_path /
# typage des ports studio / TYPE_GROUPS médiathèque en DÉRIVENT (zéro code par consommateur).
OBJECT3D_EXTENSIONS = ('.glb', '.gltf', '.obj', '.fbx', '.stl', '.ply',
                       '.usd', '.usdz', '.dae')
# Ceux que la mise en état commune sait LIRE (`common/utils/object3d.READ_FORMATS`) : l'accueil du
# Converter. Les autres gardent leur NATURE, sans moteur pour les ouvrir (2026-12-27).
READABLE_OBJECT3D_EXTENSIONS = tuple(f'.{fmt}' for fmt in READ_FORMATS)
# Partitions (2026-10-01, demande de Fabien : « transmettre un fichier MIDI tout aussi bien qu'une
# partition ») — la musique NOTÉE, pas l'audio : ABC (texte, le format que YuE2 planifie), MIDI
# (événements de notes) et MusicXML (`.mxl` = compressé). Même geste que la 3D : déclarée UNE fois
# ici, catégorie `score` ; ports, `accept`, médiathèque et `category_of_path` en DÉRIVENT. `.xml` nu
# reste un document : l'extension ne dit pas qu'il s'agit d'une partition.
SCORE_EXTENSIONS = ('.abc', '.mid', '.midi', '.musicxml', '.mxl')


# ---------------------------------------------------------------------------
# Normalisation type → CATÉGORIE média (vocabulaire unifié pour la méta-app studio).
# input_types/output_types d'APP_CATALOG sont hétérogènes (parfois catégories : 'image',
# parfois extensions : 'wav'/'srt'). On ramène tout à un jeu fini de catégories pour que le
# « typage par connexion » du studio soit cohérent (sortie ∩ entrée sur des catégories).
# ---------------------------------------------------------------------------
# `text` a QUITTÉ ce vocabulaire le 2026-08-30 (arbitrage Fabien, ROUTE §S2bis.6bis) : les
# fichiers texte sont des DOCUMENTS ; la saisie est un RÔLE (`prompt`, cf. ROLE_TOKENS plus
# bas). L'ancienne catégorie n'existait que pour reconnaître les fichiers de lot — besoin
# dissous par les zones de rôle de la card. `dataset` entre dans le même geste (fichiers du
# monde Data — leurs extensions arrivent par `register_category_extensions`, jamais en dur).
MEDIA_CATEGORIES = ('image', 'video', 'audio', 'document', 'archive', 'dataset', '3d', 'score')

#: Ce qu'on AFFICHE d'une catégorie (2026-09-30) — déclaré avec elle. La tuile Médiathèque de la
#: card v4 disait « filtrée : 3d » (la clé), et le converter tenait sa propre table de libellés.
MEDIA_CATEGORY_LABELS = {'image': 'Images', 'video': 'Vidéos', 'audio': 'Audio',
                         'document': 'Documents', 'archive': 'Archives',
                         'dataset': 'Jeux de données', '3d': 'Objets 3D', 'score': 'Partitions'}

# Formats TEXTE STRUCTURÉ (sous-titres, données sérialisées) : nature 'document', mais AUCUNE
# app ne les convertit — ils ne rejoignent donc PAS DOCUMENT_EXTENSIONS, qui EST la politique
# d'acceptation du converter (miroir de format_router.SUPPORTED_CONVERSIONS). Les verser là-bas
# ferait accepter à l'upload des fichiers que Pandoc ne route pas (échec au traitement au lieu
# d'un refus à la porte) et les ferait apparaître au menu « Envoyer vers Converter ».
STRUCTURED_TEXT_EXTENSIONS = ('.srt', '.vtt', '.json', '.csv')

# Icônes (`.ico`, 2026-11-01, Fabien : « un icône, plutôt image ») : nature 'image', mais elles ne
# rejoignent PAS IMAGE_EXTENSIONS, qui est la politique d'acceptation de six apps : aucun de leurs
# moteurs n'a été éprouvé sur un `.ico` (le describer en envoie les octets TELS QUELS au modèle de
# vision, `vision_probe.describe_image_ollama`). Même geste que STRUCTURED_TEXT_EXTENSIONS : la
# nature, pas l'accueil.
ICON_EXTENSIONS = ('.ico',)

# SVG (image VECTORIELLE) et OGV (vidéo Ogg/Theora) — 2026-12-15, Fabien : « ce sont des formats
# médias acceptés ». Même geste que les icônes : la NATURE, pas l'accueil. La médiathèque les range
# (Wikimedia Commons en sert beaucoup) ; ils ne rejoignent ni IMAGE_EXTENSIONS ni VIDEO_EXTENSIONS,
# politique d'acceptation des apps : un moteur qui lit des pixels ne lit pas un SVG, et aucun
# moteur vidéo n'a été éprouvé sur un `.ogv`. Un `.svg` se sert en bac à sable
# (`media_serving.SANDBOXED_EXTENSIONS`, `MEDIA_STORAGE_TIERING §9.8`).
VECTOR_IMAGE_EXTENSIONS = ('.svg',)
OGG_VIDEO_EXTENSIONS = ('.ogv',)

def _build_cat_of():
    m = {}
    for cat, exts in (('image', IMAGE_EXTENSIONS + ICON_EXTENSIONS + VECTOR_IMAGE_EXTENSIONS),
                      ('video', VIDEO_EXTENSIONS + OGG_VIDEO_EXTENSIONS),
                      ('audio', AUDIO_EXTENSIONS), ('archive', ARCHIVE_EXTENSIONS),
                      ('document', DOCUMENT_EXTENSIONS + STRUCTURED_TEXT_EXTENSIONS),
                      ('3d', OBJECT3D_EXTENSIONS), ('score', SCORE_EXTENSIONS)):
        for e in exts:
            m.setdefault(e.lstrip('.').lower(), cat)
    return m

_CAT_OF = _build_cat_of()


def register_category_extensions(category, extensions):
    """Un MONDE déclare les extensions qu'il POSSÈDE pour une nature de `MEDIA_CATEGORIES`.

    Même sens que `register_intake_probe` : le monde POUSSE, le registre ne tire jamais (le
    registre ne connaît pas ses producteurs — AGENTS.md §mondes). Refuse une nature inconnue,
    et ne VOLE jamais une extension déjà attribuée (`setdefault`) : le lecteur tabulaire du
    monde Data sait LIRE un `.csv` sans le posséder — un `.csv` reste un document.
    ⚠ `_CAT_OF` est muté APRÈS l'import du module (au `ready()` du monde) : ne jamais en
    prendre de capture-instantané à l'import (`dict(_CAT_OF)`, frozenset…).
    """
    if category not in MEDIA_CATEGORIES:
        raise ValueError(f"nature inconnue : {category!r}")
    for e in extensions or ():
        _CAT_OF.setdefault(str(e).lstrip('.').lower(), category)


def media_extensions() -> dict:
    """Les extensions reconnues, PAR NATURE — `{nature: [ext…]}`, sans le point.

    ⚠ LU À L'APPEL, jamais capturé : `_CAT_OF` est muté au `ready()` des mondes
    (`register_category_extensions` — aujourd'hui `dataset`, poussé par WAMA Data). Une capture
    à l'import manquerait précisément les natures qui s'ajoutent, c'est-à-dire l'inverse du but.

    Rend TOUTES les natures de `MEDIA_CATEGORIES`, y compris celles sans aucune extension : une
    nature vide est une information (personne ne l'a encore outillée), pas un trou à cacher.
    """
    par_nature = {c: [] for c in MEDIA_CATEGORIES}
    for ext, cat in _CAT_OF.items():
        par_nature.setdefault(cat, []).append(ext)
    return {cat: sorted(exts) for cat, exts in par_nature.items()}


def category_of_path(path):
    """Catégorie média ('image'|'video'|'audio'|'document'|'archive'|'dataset'|'3d'|'score') d'un chemin
    d'après son extension. Source UNIQUE (studio, previews, etc.) — défaut 'document'.
    ⚠ Extension seule, par contrat : un `.trip` bidon sera dit `dataset` ici et refusé par la
    SONDE d'intake (qui atteste par le CONTENU) — divergence acceptée."""
    import os
    ext = os.path.splitext(str(path or ''))[1].lstrip('.').lower()
    return _CAT_OF.get(ext, 'document')


def is_known_file(path) -> bool:
    """L'extension de `path` est-elle d'une nature déclarée — par le substrat ou par un monde ?
    (`category_of_path`, elle, rend 'document' pour tout ce qu'elle ne connaît pas.)"""
    import os
    return os.path.splitext(str(path or ''))[1].lstrip('.').lower() in _CAT_OF


#: Jetons de RÔLE admis dans les déclarations d'E/S à côté des natures (arbitrage `text`
#: tranché le 2026-08-30, ROUTE §S2bis.6bis) : la SAISIE s'appelle `prompt` — ce n'est pas
#: une nature de fichier, mais `input_types` la déclare (imager/composer/synthesizer/
#: avatarizer) et `normalize_types` doit la laisser passer, sinon le port prompt s'évapore.
ROLE_TOKENS = ('prompt',)


def normalize_types(types):
    """['wav','image','srt'] → ['audio','image','document'] (catégories média + jetons de rôle,
    dédupliqués, ordre stable)."""
    out = []
    for t in types or []:
        t = str(t).lstrip('.').lower()
        cat = t if (t in MEDIA_CATEGORIES or t in ROLE_TOKENS) else _CAT_OF.get(t)
        if cat and cat not in out:
            out.append(cat)
    return out


def known_port_types():
    """Vocabulaire ADMIS pour le type d'un port — natures média + jetons de rôle + types de DONNÉE.

    Un port dit ce qui CIRCULE, et il circule trois choses dans WAMA :
      • un FICHIER MÉDIA → une nature de `MEDIA_CATEGORIES` (ce que `studio_node_ports` et
        `normalize_types` rendent déjà pour les apps, et ce que `category_of_path` lit d'un chemin) ;
      • une SAISIE → un jeton de `ROLE_TOKENS` (`prompt`) ;
      • une DONNÉE du monde Data → une valeur de `DataType` (`catalog/data_types.py`).

    Écrit ici, et pas dans `common/catalog/`, parce que ce paquet-là est la glu INTER-MONDES et
    ne doit dépendre d'aucun monde (`catalog/__init__.py`) : un monde peut lire la glu, jamais
    l'inverse. C'est aussi ici que vit déjà « le vocabulaire admis à côté des natures »
    (`normalize_types`).

    ⚠ CE N'EST PAS l'axe commun des deux taxonomies. Elles restent parallèles et d'intersection
    vide ; leur convergence est un geste à part (`WAMA_APP_GENERATION_ROUTE.md §S2bis.6bis`,
    item B du plan de compatibilité — ⛔ « ne pas le trancher au fil d'un autre chantier »).
    Cette fonction ne fusionne rien : elle CONSTATE qu'un port peut nommer l'un ou l'autre, ce
    que le recadrage du 2026-08-30 pose déjà — « toute entrée d'un process est un couple
    (nature, rôle) », l'axe du type étant celui de la NATURE. Le premier cas réel est
    `studio.image_to_3d`, écrit le 13/09 : ses DEUX ports parlent nature média (`image` → `3d`)
    depuis le 2026-09-17, le type de donnée jumeau ayant été retiré (cf. `data_types.py`).
    """
    from wama.common.catalog.data_types import known_types
    return set(MEDIA_CATEGORIES) | set(ROLE_TOKENS) | known_types()


def app_capabilities(app_id):
    """Capacités déclarées d'une app = les drapeaux `conventions` d'APP_CATALOG, retournés à plat.

    Accesseur UNIQUE des capacités (analogue de `studio_node_ports` pour les ports) — contrat de
    jonction manifeste : le mécanisme de preview « pendant » lit `during_preview` ICI,
    jamais en tapant dans les conventions ailleurs. Quand le manifeste deviendra autoritaire, ceci
    en sera la projection et les consommateurs (preview, etc.) hériteront sans changer.
    """
    meta = APP_CATALOG.get(app_id) or {}
    conv = meta.get('conventions')
    if conv is None:
        return {}
    if isinstance(conv, dict):
        return dict(conv)
    try:
        return dict(conv._asdict())            # namedtuple
    except Exception:
        pass
    try:
        import dataclasses
        if dataclasses.is_dataclass(conv):
            return dataclasses.asdict(conv)    # dataclass
    except Exception:
        pass
    return {k: getattr(conv, k) for k in dir(conv)
            if not k.startswith('_') and not callable(getattr(conv, k, None))}


def app_supports_during_preview(app_id):
    """True si l'app déclare la capacité de preview « pendant » : on OBSERVE le média de sortie
    se construire (texte qui s'écrit, image courante, audio par segment, fichier lu pendant son
    écriture — le « streaming à la Suno » en est un cas). Lit `during_preview` via `app_capabilities`.

    ⚠ Un second drapeau, `streaming`, disait la MÊME chose (lu par un `or` ici, sans aucun autre
    lecteur — « flag décoratif » relevé le 2026-08-17) : retiré le 2026-10-06 (décision de Fabien,
    REMOVAL_LEDGER). La déclaration est tenue honnête par `tests_during_preview_declared`."""
    return bool(app_capabilities(app_id).get('during_preview'))


def _produced_alternatives(app_id, inputs) -> list:
    """L'obligation d'un port REQUIS s'échange avec les ports par lesquels le pipeline de l'app le
    PRODUIT (`AppPipeline.producing_inputs` sur le champ du port, `port_fields.port_field`) :
    `one_of` des deux côtés, la forme d'« l'un OU l'autre » que lisent `entry_form`, la card et le
    Studio. 2026-12-16, Fabien : « on dépose soit un audio, soit un texte, jamais les 2 » — la Voix
    de l'avatarizer écrit l'audio que l'Animation exige ; l'obligation disait « audio requis » et
    l'alternative du texte était écrite à la main dans la page (retirée). ⏳ La vue et le lecteur de
    lot l'écrivent encore (`avatarizer/views.py`, « audio ou URL, sinon texte ») : Q4,
    `INPUT_MODEL_MATCHING`, bloc du 2026-12-16. Appliquée à l'union des modèles (`app_input_ports`).

    Sans pipeline, sans modèle d'élément ou sans process qui écrive le champ : les ports tels quels."""
    required = [p for p in inputs if p.get('required')]
    if not required:
        return inputs
    from wama.common.services.process_pipeline import app_pipeline
    from wama.common.utils.port_fields import port_field
    from wama.common.utils.preview_registry import PreviewRegistry
    pipeline, model = app_pipeline(app_id), PreviewRegistry.get_model(app_id)
    if pipeline is None or model is None:
        return inputs
    ids = {p['id'] for p in inputs}
    exchanges = {}
    for port in required:
        for source in (pipeline.producing_inputs(port_field(model, port['id'])) & ids) - {port['id']}:
            exchanges.setdefault(port['id'], set()).add(source)
            exchanges.setdefault(source, set()).add(port['id'])
    if not exchanges:
        return inputs
    return [dict(p, one_of=sorted(set(p.get('one_of') or ()) | exchanges[p['id']]))
            if p['id'] in exchanges else p for p in inputs]


def studio_node_ports(app_id):
    """
    Dérive les PORTS d'un nœud studio pour une app, métadonnée-driven :
      - port « travail » média (entrée) : catégories de input_types (hors 'prompt'), multi.
      - port « prompt » : si 'prompt' en entrée (imager/composer…).
      - ports « référence » : depuis app_modes (reference_image→image, reference_voice→audio),
        déclarés sur un MODE (apps à switch) ou sur le DOMAINE lui-même (apps sans switch —
        `inputs` de domaine, 2026-08-30, ROUTE §S2bis.6 (b)).
      - ports du RÉSULTAT (`app_result_ports`) : ouverts par une capacité d'app, sur les deux
        chemins — ils ne viennent jamais d'un modèle.
      - sortie : catégories de output_types.
    Retourne {'inputs': [...], 'output': {...}} ou None si app inconnue.
    """
    cat = APP_CATALOG.get(app_id)
    if not cat:
        return None
    in_cats = normalize_types(cat.get('input_types', []))
    out_cats = normalize_types(cat.get('output_types', []))
    media_in = [c for c in in_cats if c != 'prompt']

    # ── LES PORTS D'ENTRÉE VIENNENT DES MODÈLES (2026-09-10) ────────────────────────────
    # C'est le geste qui rend la card AUTO-ÉVOLUTIVE : un modèle qui arrive avec une modalité
    # de plus apporte son port, sans qu'aucune déclaration d'app ni aucun gabarit ne bouge
    # (exigence Fabien, `INPUT_MODEL_MATCHING §6.3`). La règle était écrite depuis l'origine
    # dans `app_modes.py` — il lui manquait ce consommateur.
    #
    # ⚠ Ce que la dérivation précédente produisait, et qui était FAUX : un port `work` unique
    # fabriqué à partir des catégories grossières d'`input_types`. D'où, chez l'imager, un port
    # de TRAVAIL portant `image` alors que ses modèles déclarent `work_image` — le port fantôme
    # que trois mesures indépendantes signalaient déjà (card rendue en `data-wama-depot=attache`,
    # `GENERIC_APPS` écrasant la dérivation par `primary_input='prompt'`, et `studio_redundancy`
    # sortant en `narrowed_by_declaration` avec l'`io_scope` « le port image (i2i/référence) de
    # la card n'est pas exposé au nœud »).
    #
    # REPLI EXPLICITE : une app dont aucun modèle ne déclare ses entrées (converter — aucun
    # moteur IA) garde EXACTEMENT la dérivation d'avant. Aucune app ne régresse, et le jour où
    # ses modèles déclarent, elle bascule d'elle-même.
    output = {'id': 'out', 'label': 'Sortie', 'types': out_cats}
    depuis_modeles = app_input_ports(app_id)
    if depuis_modeles:
        # `required` / `one_of` : l'OBLIGATION de chaque port VOYAGE avec lui (2026-10-19, décision
        # de Fabien « par port ») — la card, le Studio et la facette `ports` du manifeste lisent
        # alors la MÊME forme d'entrée (`entry_form`). Elle en était retirée depuis le 30/09 (« un
        # nœud du studio n'en porte pas ») : le Studio la relisait à part, et la variante manifeste
        # (`projection.derive_io_from_ports`), qui ne lit que la facette, ne pouvait pas l'appliquer.
        # Les ports que l'APP consomme elle-même (`app_own_input_ports`) en sont, comme à la card :
        # UN inventaire, deux surfaces (2026-09-30).
        # Un CONTENU texte que les modèles déclarent (`work_text`, 2026-11-26) porte aussi le fichier
        # texte — il se saisit OU se verse sous le même port : le fichier de travail « l'un ou
        # l'autre » de l'app lui cède. Lu sur les MODÈLES, jamais sur la seule déclaration : tant que
        # le catalogue dit encore `prompt`, la card garde exactement sa forme d'avant.
        carried = any(m.get('group') == 'travail' and is_text_port(m) for m in depuis_modeles)
        own = [p for p in app_own_input_ports(app_id)
               if p['id'] not in {m['id'] for m in depuis_modeles} and not carried]
        inputs = own + depuis_modeles
        return {'inputs': inputs + _app_result_port_shapes(app_id, inputs), 'output': output}

    # Repli (aucun modèle déclarant : converter, app née d'un manifeste). Un port que l'APP consomme
    # elle-même couvre ses natures : le port générique `work` ne garde que les AUTRES — la règle
    # « un port générique cède au spécifique » de `ports_for_domain`. Sans elle, une app née d'un
    # manifeste qui déclare `has_text_file_input` (le Translator) recevait deux ports « document ».
    # Un CONTENU texte que le domaine déclare porte aussi le fichier texte (même règle que la branche
    # des modèles, lue ici sur la déclaration — il n'y a pas de modèle).
    # Il COUVRE aussi la nature qu'il prend en fichier (2026-12-01) : sans cela, une app qui déclare
    # cette nature dans ses entrées (le Translator : `document`) gardait en plus le port générique
    # `work` — deux onglets « document », et un argument `work` à son outil d'ajout.
    content = _domain_text_port(app_id)
    own = [] if content else app_own_input_ports(app_id)
    covered = {t for p in own + ([content] if content else []) for t in p.get('types') or []}
    rest = [c for c in media_in if c not in covered]
    # Un jeton de TRAVAIL qu'un domaine déclare et qui couvre À LUI SEUL ce qui reste au port
    # générique EST le port de travail de l'app (l'imager : `work_image`, la forme que ses modèles
    # donnent à la card) — `_domain_work_ports`. Un jeton qui n'en couvre qu'une partie (l'audio
    # de l'enhancer, de l'avatarizer) ne change rien au repli : le port générique garde tout.
    whole = next((p for p in _domain_work_ports(app_id)
                  if rest and set(rest) <= set(p['types']) and p['id'] not in {o['id'] for o in own}),
                 None)
    if whole is not None:
        own, rest = own + [whole], []
    inputs = []
    if rest:
        # Un domaine qui GARDE les fichiers d'un jeton de travail sans nature propre (`keeps_files` :
        # `work_file`, le Recorder, 2026-12-28) nomme ce port : c'est sous ce nom que ses fichiers se
        # rangent et se relisent. Les autres apps gardent `work`, l'id que portent leurs graphes du Studio.
        named = _kept_generic_port(app_id)
        inputs.append({'id': named or 'work', 'label': 'Entrée', 'group': 'travail',
                       'types': rest, 'multi': True})
    # Le texte de l'app est son CONTENU quand un domaine le déclare (`work_text`, le synthesizer,
    # 2026-11-26) — la forme que ses modèles donnent à la card —, sinon la consigne. Un contenu
    # déclaré entre même quand ses entrées ne listent pas `prompt` (2026-12-01) : sans lui, l'app
    # perdait ce port ET son fichier, que le contenu remplace (`own` vide ci-dessus).
    if 'prompt' in in_cats or content:
        # L'ordre d'`input_types` EST la priorité d'entrée (imager : `('prompt', 'image')`) : sans
        # modèle qui déclare d'obligation, c'est lui que suit la forme d'entrée (`entry_form`).
        first = (not rest or 'prompt' not in in_cats
                 or in_cats.index('prompt') < min(in_cats.index(c) for c in rest))
        # La consigne ET le contenu quand le domaine nomme les deux (le composer : sa description et
        # ses paroles, 2026-12-01) — consigne d'abord (`INPUT_MODEL_MATCHING §6.13`, Q6) ; le
        # contenu seul quand il est le texte de l'app (synthesizer, avatarizer, Translator).
        prompt_port = {'id': 'prompt', 'label': 'Prompt', 'group': 'prompt',
                       'types': ['prompt'], 'multi': False}
        texts = ([prompt_port] if content is None or 'prompt' in {t for t, _ in _domain_tokens(app_id)}
                 else []) + ([content] if content else [])
        at = 0 if first else len(inputs)
        inputs[at:at] = texts
    for p in own:                                      # même règle que la branche des modèles
        if p['id'] not in {i['id'] for i in inputs}:
            inputs.append(p)

    # Ports de référence déclarés dans le schéma modes (si l'app y figure) — portés par un
    # MODE, ou par le DOMAINE lui-même quand il n'a pas de switch (`inputs` de domaine).
    # ⚠ Par l'ACCESSEUR, jamais par le dict (2026-09-04) : `get_app_modes` porte le repli
    # jumelle. En lisant `APP_MODES` en direct, ce site rendait pour `composer_01` 1 port au
    # lieu de 2 — le port `reference_melody` évaporé, donc une jumelle qui ne peut pas tester
    # ce que sa source déclare. Les 3 AUTRES lecteurs directs du dict sont JUSTES et le
    # restent : `manifests/builtin/app.py` (la facette EST l'entrée littérale — une jumelle
    # ne doit pas exporter des modes qu'elle ne déclare pas), `app_regen_check` (compare le
    # littéral écrit au généré) et `conformity_checker` (mesure la DÉCLARATION ; les jumelles
    # sont hors grille). La frontière : un COMPORTEMENT dérivé suit la source, une
    # DÉCLARATION lue reste littérale.
    for kind, spec in _domain_tokens(app_id):
        # Un CONTEXTE est un port de l'APP, à sa forme propre, sur les deux chemins
        # (`_app_context_ports`, 2026-12-02) : il ne se lit pas ici.
        if spec.get('port') != 'reference' or is_context_token(kind):
            continue
        acc = spec.get('accept')
        types = normalize_types([acc]) if acc else (media_in or ['image'])
        inputs.append({'id': kind, 'label': spec.get('label', kind),
                       'group': 'reference', 'types': types or ['image'], 'multi': bool(spec.get('multi'))})

    # `id` sur la sortie comme sur les entrées : un port sans identifiant n'est pas câblable
    # (le schéma de manifeste l'exige, et la génération d'un nœud studio en aura besoin pour
    # relier les liens). Ajout ADDITIF — les consommateurs existants lisent label/types.
    return {'inputs': inputs + _app_result_port_shapes(app_id, inputs), 'output': output}


def _domain_work_ports(app_id) -> list:
    """Les ports de TRAVAIL qu'un DOMAINE de l'app déclare par un jeton de nature (`inputs` de
    domaine d'`app_modes` : l'imager `work_image`) — pour le REPLI de `studio_node_ports`, quand
    aucun modèle ne déclare de ports (base de test, installation sans catalogue).

    2026-11-26 : le jeton de l'image d'où part le rendu de l'imager est passé de `reference_image`
    à `work_image` (`33fc383a4`, un seul vocabulaire). Le repli ne lisait des domaines que les
    jetons de RÉFÉRENCE : sans catalogue, l'imager perdait son port image et la ligne de lot son
    `-r` (« le port « work » n'a pas de champ »), vu par `tests_batch_line_files`. Le repli n'en
    retient qu'un jeton qui couvre seul toute l'entrée (voir l'appelant) : alors le port générique
    `work` lui cède — la forme que les modèles donnent à la card."""
    return [{'id': token, 'label': spec.get('label', token), 'group': 'travail',
             'types': normalize_types([spec['accept']]), 'multi': bool(spec.get('multi'))}
            for token, spec in _domain_tokens(app_id)
            if spec.get('port') == 'travail' and spec.get('kind') != 'text' and spec.get('accept')]


def _kept_generic_port(app_id) -> str:
    """Le jeton de TRAVAIL sans nature propre dont un domaine de l'app garde les fichiers côte à côte
    (`keeps_files`), ou '' — le nom que prend alors le port générique du repli."""
    from wama.common.utils.app_modes import get_domains
    kept = {port for domain in get_domains(app_id) for port in domain.get('keeps_files') or ()}
    return next((token for token, spec in _domain_tokens(app_id)
                 if token in kept and spec.get('port') == 'travail' and not spec.get('accept')), '')


def _domain_text_port(app_id):
    """Le port de CONTENU texte qu'un DOMAINE de l'app déclare (`inputs` de domaine : `work_text`,
    2026-11-26, `INPUT_MODEL_MATCHING §6.13`), à la forme d'`app_input_ports` — ou None. Il se
    saisit (le type texte du Studio) et se verse (la nature de son jeton). Lu par le REPLI de
    `studio_node_ports`, où il remplace la consigne générique et porte le fichier texte de l'app
    (`app_own_input_ports` lui cède)."""
    return next(({'id': token, 'label': spec.get('label', token), 'group': 'travail',
                  'types': content_types(spec.get('accept'), app_id), 'multi': bool(spec.get('multi')),
                  'description': spec.get('description', '')}
                 for token, spec in _domain_tokens(app_id) if is_content_token(token)), None)


def _domain_tokens(app_id) -> list:
    """`[(jeton, spec d'INPUT_TYPES)]` que DÉCLARENT les domaines de l'app et leurs modes (`inputs`
    d'`app_modes`), chacun une fois, dans l'ordre de déclaration — la lecture commune du repli de
    `studio_node_ports` (références, travail, contenu texte). ⚠ Par l'ACCESSEUR `get_app_modes`
    (repli jumelle), jamais par le dict."""
    try:
        from wama.common.utils.app_modes import INPUT_TYPES, get_app_modes
    except Exception:
        return []
    out, seen = [], set()
    for dom in (get_app_modes(app_id) or {}).get('domains', []):
        for porteur in (dom, *dom.get('modes', [])):
            for token in porteur.get('inputs', []):
                if token not in seen:
                    seen.add(token)
                    out.append((token, INPUT_TYPES.get(token) or {}))
    return out


def content_types(accept, app_id=None) -> list:
    """Les TYPES d'un port de CONTENU texte (`work_text`, 2026-11-26) : le type texte du Studio — il
    se saisit, un nœud « Texte » s'y branche — puis la nature de son jeton — il se verse. La règle
    que partagent l'union des modèles (`app_input_ports`) et le repli (`_domain_text_port`).

    Il ne se VERSE que dans une app qui prend des fichiers de cette nature (2026-11-29) : c'est
    l'APP qui lit le document et en tire le texte (aucun modèle ne le fera — la raison d'être
    d'`app_own_input_ports`), et elle le DÉCLARE par ses formats (`input_extensions` : le
    synthesizer `.txt .md .csv .pdf .docx`). Une app qui n'en déclare aucun ne prend ce contenu
    qu'en SAISIE (l'avatarizer) : son port n'a que le type texte, donc ni onglet de fichier ni
    argument de fichier (`typed_only`). `app_id` absent : la nature du jeton, sans cette lecture."""
    natures = [t for t in (normalize_types([accept]) if accept else []) if t != 'prompt']
    if app_id is not None:
        declared = (APP_CATALOG.get(app_id) or {}).get('input_extensions') or ()
        taken = {category_of_path('x' + (e if str(e).startswith('.') else f'.{e}')) for e in declared}
        natures = [t for t in natures if t in taken]
    return ['prompt'] + natures


def file_natures(port) -> list:
    """Les natures que le port prend en FICHIER : ses `types`, moins `prompt` — le type de sa
    SAISIE quand c'est un texte (une consigne, un contenu `work_text`). LA règle, lue par
    `typed_only`, l'onglet de la card (la médiathèque qu'il ouvre, `input_slots`), le filtre de
    domaine et la forme d'entrée (2026-12-01 : chacun l'écrivait)."""
    return [t for t in (port.get('types') or []) if t and t != 'prompt']


def typed_only(port) -> bool:
    """Le port ne se remplit que par une SAISIE : une consigne, ou un contenu texte que l'app ne
    prend pas en fichier (`content_types`) — aucune nature de fichier parmi ses `types`. Lu par la
    card (pas d'onglet : sa cellule de saisie), l'outil d'ajout (une valeur y est toujours un texte)
    et les arguments d'arrivée de fichiers du Studio."""
    return is_text_port(port) and not file_natures(port)


def file_ports_for(app_id, category) -> list:
    """Les ports FICHIER (travail, référence — jamais la consigne) de l'app qui acceptent la nature
    `category`, dans l'ordre de `studio_node_ports` : « quel port de cette app reçoit ce
    fichier ? ». Lue par l'intake (« que peut faire WAMA de ce fichier ? ») et par la naissance
    d'un élément (`user_settings.inputs_by_port`, 2026-10-29)."""
    return [p for p in ((studio_node_ports(app_id) or {}).get('inputs') or [])
            if p.get('group') != 'prompt' and category in (p.get('types') or [])]


def _app_result_port_shapes(app_id, present):
    """Ports d'`app_result_ports` à la forme de `studio_node_ports` (obligation comprise — jamais
    requis), moins ceux déjà présents — les deux chemins (modèles déclarants, repli) les reçoivent
    pareil. Avec eux, les ports de CONTEXTE que l'app déclare (`_app_context_ports`)."""
    ids = {p.get('id') for p in present}
    shapes = [p for p in app_result_ports(app_id) if p['id'] not in ids]
    ids |= {p['id'] for p in shapes}
    return shapes + [p for p in _app_context_ports(app_id) if p['id'] not in ids]


def is_context_token(token) -> bool:
    """Le jeton est-il un CONTEXTE de card (`context`, `app_modes.INPUT_TYPES` : `context_document`,
    2026-12-02) — des documents lus par les process de l'app, qui suivent la card sans entrer au
    RAG ? LA règle, lue par les ports (`_app_context_ports`), la card (`input_slots`) et la lecture
    (`common/utils/card_context`)."""
    from wama.common.utils.app_modes import INPUT_TYPES
    return bool((INPUT_TYPES.get(token) or {}).get('context'))


def holds_several(port) -> bool:
    """Le port tient PLUSIEURS fichiers pour UN élément — un port `multi` qui n'est pas de travail
    (le contexte d'une card, 2026-12-02) : ses fichiers partent ENSEMBLE avec l'élément. Plusieurs
    fichiers sur un port de TRAVAIL font au contraire un LOT, un élément chacun. LA règle, lue par
    la card (`input_slots`, l'envoi `WamaApp.addToQueue`), l'outil d'ajout de l'assistant
    (`tool_api._deposit_on_card`) et les arguments du Studio (`generic_runner._file_arguments`)."""
    return isinstance(port, dict) and bool(port.get('multi')) and port.get('group') != 'travail'


def _app_context_ports(app_id) -> list:
    """Les ports de CONTEXTE qu'un domaine de l'app nomme dans ses entrées — consommés par l'APP
    (ses process d'analyse), jamais par un modèle : ils entrent sur les deux chemins de
    `studio_node_ports`, comme les ports du résultat. Jamais requis — et sans clé `required` : une
    obligation DÉCLARÉE sur un port fait lire la forme d'entrée sur les seules déclarations
    (`entry_form`), et le port de travail du repli, qui n'en porte pas, cesserait d'être exigé."""
    return [{'id': token, 'label': spec.get('label', token), 'group': spec.get('port'),
             'types': normalize_types([spec['accept']]), 'multi': bool(spec.get('multi')),
             'description': spec.get('description', '')}
            for token, spec in _domain_tokens(app_id) if is_context_token(token)]


def _domaine_dune_tache(task):
    """Domaine média d'une tâche de modèle — DÉRIVÉ de son nom, jamais tabulé par app.

    Le vocabulaire de `capabilities.task` est `<source>-to-<cible>` (`text-to-image`,
    `image-to-video`…). La cible EST le domaine de sortie. Mesuré le 2026-09-10 : c'est le seul
    discriminant utilisable — `AIModel.model_type` vaut `diffusion` pour les 12 modèles de
    l'imager, image ET vidéo confondues, donc il ne sépare rien.
    """
    if not task or '-to-' not in str(task):
        return None
    return str(task).rsplit('-to-', 1)[-1].strip() or None


def _select_models_capabilities(app_id):
    """Les capacités des modèles que le select de modèle de l'app PROPOSE — si ce select le
    déclare (`Param.options_ports`), sinon []. Même lecture que l'endpoint du select
    (`get_registry_models` sur `options_query`) : un seul inventaire. Ne lève jamais."""
    try:
        from wama.common.utils.auto_model import catalog_field
        field = catalog_field(app_id)
        if not field or not field.get('options_ports'):
            return []
        query = dict(field.get('options_query') or {})
        from wama.model_manager.services import get_registry_models
        _choices, info = get_registry_models(query.pop('source', None), **query)
        return [d.get('capabilities') for d in info]
    except Exception:
        import logging
        logging.getLogger(__name__).debug('[app_registry] modèles du select de %s illisibles',
                                          app_id, exc_info=True)
        return []


def app_model_capabilities(app_id) -> list:
    """Les capacités des modèles DE l'app — l'inventaire UNIQUE dont dérivent ses ports
    (`app_input_ports`) et le jugement de ses entrées (`input_match.app_attribute_verdict`).

    Ceux de sa SOURCE (`AIModel.source`, le lien app↔modèles historique), plus — si son select
    de modèle le déclare (`Param.options_ports`, 2026-10-01) — ceux que ce select PROPOSE. Depuis
    la route F4b un select se borne par la TÂCHE : le composer propose YuE2 (`huggingface:`), qui
    accepte une partition — lu par la source seule, il entrait au select sans ouvrir de port. Le
    select, le tirage « auto » et la card parlent ainsi du MÊME inventaire. Un modèle présent des
    deux côtés ne change rien : l'union des entrées est idempotente. Ne lève jamais ([] si le
    catalogue est illisible)."""
    try:
        from wama.model_manager.models import AIModel
        from wama.common.sandbox import declaring_app   # une jumelle : modèles de sa source
        # Les ports d'une app valent pour TOUS ses comptes : ils se dérivent des modèles que tout
        # compte voit — système et publics —, jamais d'un modèle privé (`ROADMAP §29` étape 3).
        rows = list(AIModel.objects.catalogue_visible_to(None).filter(source=declaring_app(app_id))
                    .values_list('capabilities', flat=True))
    except Exception:
        return []
    return rows + _select_models_capabilities(app_id)


def app_input_ports(app_id, domain=None):
    """Ports d'entrée d'une app DÉRIVÉS DES CAPACITÉS DE SES MODÈLES — l'auto-adaptation.

    Répond à l'exigence de stabilité posée par Fabien le 2026-09-10 : *« à l'ajout d'un
    nouveau modèle proposant plus de modalités d'entrée, on sera bloqué […] la seule solution
    stable dans le temps est l'union des capacités d'entrée de tous les modèles acceptés par
    une application »*. Un modèle qui arrive avec une modalité de plus apporte son slot ; aucun
    gabarit, aucune déclaration d'app à retoucher.

    La règle n'est pas neuve — elle est écrite dans `app_modes.py` depuis l'origine : *slots =
    inputs déclarés au niveau APP ∪ union des `inputs_required`/`inputs_optional` des MODÈLES*.
    Ce qui manquait était son CONSOMMATEUR. Doctrine et plan : `INPUT_MODEL_MATCHING.md §6`.

    Ce que la fonction fait, et ce qu'elle ne fait PAS :
      • elle dit quels slots EXISTENT (`required` = exigé par au moins un modèle) ;
      • elle ne dit PAS lequel est obligatoire ici et maintenant — ça, c'est `matches_inputs`
        selon le modèle CHOISI, via `wama-input-match`. Un slot exigé par un seul modèle est
        donc OFFERT, pas imposé : c'est ce qui permet le comportement « rien n'est bloquant,
        une entrée suffit » (référence Suno, §6.2).

    Args:
        domain : filtre optionnel par domaine de SORTIE (`image`, `video`…). Un domaine
                 composé (`image_video`) retient ses composantes. Domaine non résolu ⇒ aucun
                 filtre — on préfère un slot de trop à un slot perdu.
    Returns:
        [{id, label, group, types, multi, required, one_of, description}] — MÊME forme que
        `studio_node_ports()['inputs']`, plus `required` et `one_of` (les autres jetons d'un
        groupe « l'un OU l'autre », `[]` hors groupe). Liste vide si l'app n'a aucun modèle
        déclarant ses entrées (converter : aucun moteur IA) — l'appelant garde alors sa
        dérivation actuelle, aucune app ne régresse.
    """
    from wama.common.utils.app_modes import INPUT_TYPES

    # ⚠ REPLI JUMELLE — une jumelle de bac à sable n'a PAS de modèles à elle : le catalogue les
    # rattache à l'app SOURCE (`AIModel.source='imager'`, jamais `imager_01`). Sans ce repli,
    # `app_input_ports('imager_01')` rend vide, le repli général s'applique, et la jumelle
    # continue d'afficher les ports d'AVANT — c'est-à-dire qu'elle cesse de mesurer ce qu'elle
    # existe pour mesurer. Mesuré au navigateur le 2026-09-11 : sa card v4 rendait encore
    # `work` + `reference_image`.
    # C'est le MÊME piège que `studio_node_ports` signale quelques lignes plus haut pour
    # `get_app_modes` (« par l'ACCESSEUR, jamais par le dict ») — la source d'une jumelle se
    # lit dans `generated_from`, elle ne se devine pas.
    source = (APP_CATALOG.get(app_id) or {}).get('generated_from') or app_id

    lignes = app_model_capabilities(source)
    if not lignes:
        return []

    vises = {d.strip() for d in str(domain).split('_') if d.strip()} if domain else None

    meta = {}
    for i, caps in enumerate(lignes):
        if not isinstance(caps, dict):
            continue
        # Une ÉTAPE INTERNE de la chaîne (CodeFormer après MuseTalk) n'ouvre pas de port : ses
        # entrées sont produites par la chaîne, pas fournies (capacité `pipeline_stage`, 29/09).
        if caps.get('pipeline_stage'):
            continue
        if vises:
            dom = _domaine_dune_tache(caps.get('task'))
            # ⚠ `dom is None` = tâche non nommable → on GARDE le modèle. Filtrer sur une
            # inconnue ferait disparaître des slots en silence, exactement le défaut que ce
            # mécanisme existe pour supprimer.
            if dom is not None and dom not in vises:
                continue
        # Un modèle qui DÉCLARE n'exiger rien (`inputs_required: []`, 2026-12-28 : MakeHuman, à côté de
        # TripoSR qui exige une photo) compte dans l'union : l'entrée des autres n'est alors due à
        # personne. Une clé absente reste un silence — il n'en dit rien, il n'entre pas.
        if caps.get('inputs_required') is not None or caps.get('inputs_optional'):
            meta[i] = caps

    if not meta:
        return []

    # `auto_entry` porte DÉJÀ la sémantique voulue (intersection des requis, union du reste) —
    # écrite le 2026-08-17 pour le pseudo-modèle « auto » d'un select. Le besoin est le même :
    # « ce que l'app accepte, c'est ce qu'au moins UN de ses modèles accepte ». On la réutilise
    # au lieu d'en réécrire une variante — c'est la règle « chercher la brique avant d'écrire ».
    from wama.common.utils.input_match import auto_entry
    union = auto_entry(meta)
    requis = set(union.get('inputs_required') or [])
    optionnels = set(union.get('inputs_optional') or [])

    # ── EXIGENCES ALTERNATIVES — « l'un OU l'autre » (2026-09-30) ───────────────────────────
    # L'intersection dit ce que TOUS les modèles exigent ; elle se tait sur ce que CHACUN exige
    # en plus. Cas réel : l'avatarizer — MuseTalk exige `work_image` + `work_audio`, TalkingHead
    # `work_object3d` + `work_audio`. Intersection : l'audio seul ; les deux ports d'avatar
    # sortaient « facultatifs », et la card ne pouvait pas dire qu'il en manquait un.
    # Groupe alternatif = quand CHAQUE modèle exige exactement UN jeton de plus que le tronc
    # commun, et que ces jetons diffèrent : fournir l'un d'eux suffit. Hors de cette forme
    # (un modèle en exige deux de plus, un autre aucun), on ne dit rien plutôt qu'une demi-vérité.
    exiges = [set(c.get('inputs_required') or []) for c in meta.values()]
    en_plus = [e - requis for e in exiges]
    alternatives = set()
    if en_plus and all(len(e) == 1 for e in en_plus):
        alternatives = set().union(*en_plus)
        if len(alternatives) < 2:
            alternatives = set()

    # ⚠ RÔLE et NATURES sont deux choses, et il faut les DEUX (mesuré le 2026-09-10).
    # Le jeton dit le RÔLE (`work_audio` = l'audio transformé) ; les natures acceptées, elles,
    # se déclarent au niveau APP (`input_types`). Tirer les types du seul `accept` du jeton
    # perdait des natures RÉELLES : le transcriber serait passé de `['audio', 'video']` à
    # `['audio']` — or il accepte une vidéo et en extrait la bande son —, et le describer de
    # ses quatre natures à AUCUNE (`work_file` n'a pas d'`accept`, il est générique).
    # C'est exactement ce que dit la règle d'appariement : slots = déclaration d'APP ∪ union
    # des MODÈLES. L'app apporte les natures, les modèles apportent les rôles.
    natures_app = [c for c in normalize_types((APP_CATALOG.get(app_id) or {}).get('input_types', []))
                   if c != 'prompt']

    jetons = [j for j in sorted(requis | optionnels,
                                key=lambda j: (INPUT_TYPES.get(j, {}).get('port') != 'prompt', j))
              if j in INPUT_TYPES]
    # Un jeton de RÉSULTAT (`work_result`, `reference_result`) a la nature de la SORTIE de
    # l'app, quel que soit celui qui le déclare — la règle d'`app_result_ports`. Mesuré le
    # 2026-09-24 : l'aligneur du transcriber déclare `work_result` (il date les mots d'un résultat
    # repris) ; typé comme une ENTRÉE, le port « Résultat existant » acceptait de l'audio et
    # refusait un .docx, et, second port « travail », il retirait la vidéo à `work_audio`.
    resultats = {jeton for _cap, jeton in RESULT_CAPABILITY_TOKENS}
    # Un port de travail UNIQUE est l'entrée de l'app : il en prend toutes les natures. Ce
    # n'est que lorsqu'il y en a PLUSIEURS qu'ils se partagent les natures par leur `accept`.
    # Sans cette distinction, le transcriber passait de `['audio', 'video']` à `['audio']` sur
    # son unique jeton `work_audio` — or il accepte une vidéo et en extrait la bande son : le
    # RÔLE du port est bien l'audio, la NATURE reçue reste la vidéo aussi.
    # Un CONTENU texte (`work_text`) n'en est pas : il ne se partage pas les natures des fichiers.
    travaux = [j for j in jetons if INPUT_TYPES[j].get('port') == 'travail' and j not in resultats
               and INPUT_TYPES[j].get('kind') != 'text']
    partage = len(travaux) > 1

    ports = []
    for jeton in jetons:
        spec = INPUT_TYPES[jeton]
        groupe = spec.get('port')
        acc = spec.get('accept')
        if groupe == 'prompt':
            # `['prompt']` et non `[]` : le studio TYPE ses liens, et c'est ce type qu'un nœud
            # source « Batch de prompts » présente à l'autre bout.
            types = ['prompt']
        elif spec.get('kind') == 'text':
            # Un CONTENU texte (`work_text`, 2026-11-26) : il se SAISIT — le type texte du Studio,
            # qu'un nœud « Texte » présente à l'autre bout — et se VERSE, dans la nature de son jeton.
            types = content_types(acc, app_id)
        elif jeton in resultats:
            types = _result_natures(app_id)
        elif groupe == 'reference':
            # Une référence est ce que son jeton dit : une image de style est une image, point.
            types = normalize_types([acc]) if acc else (natures_app or [])
        else:
            types = natures_app or (normalize_types([acc]) if acc else [])
            if acc and partage:
                restreint = [t for t in types if t in normalize_types([acc])]
                types = restreint or types
        ports.append({
            'id': jeton,
            'label': spec.get('label', jeton),
            'group': groupe,
            'types': types,
            'multi': bool(spec.get('multi')),
            'required': jeton in requis,
            # Les AUTRES jetons de son groupe alternatif : ce port est requis « ou » l'un d'eux.
            'one_of': sorted(alternatives - {jeton}) if jeton in alternatives else [],
            'description': spec.get('description', ''),
        })
    # L'obligation de l'UNION, celle que lisent la card (`input_slots`), le Studio
    # (`studio_node_ports`) et le serveur : un port requis que le pipeline produit s'échange avec ce
    # qui le produit. Posée ici et non sur la seule forme du Studio — vécu le 2026-12-16 : la card
    # relit `one_of` sur cette union et l'écrasait, l'avatarizer gardait « audio requis ».
    return _produced_alternatives(app_id, ports)


def _result_natures(app_id):
    """Natures d'un port de RÉSULTAT : celles de la SORTIE de l'app (une référence ou un résultat
    repris se compare à ce que l'app produit). Seule source, lue par les deux moitiés des ports."""
    cat = APP_CATALOG.get(app_id) or {}
    return [c for c in normalize_types(cat.get('output_types', [])) if c != 'prompt']


#: Capacité d'app → jeton d'entrée qu'elle ouvre. L'ordre est celui des onglets de la card.
RESULT_CAPABILITY_TOKENS = (
    ('has_result_import', 'work_result'),
    ('has_reference_result', 'reference_result'),
)


def app_has_live_input(app_id) -> bool:
    """L'app capte-t-elle EN DIRECT (Speak) ? — le port `live` de la card d'entrée.

    Une CAPACITÉ d'app déclarée (`has_live_input`), comme celles du résultat : aucun modèle ne
    déclarera jamais une capture au micro, c'est l'app qui sait la faire (2026-09-28, CARD_DESIGN
    §11.11 D). Lue par les DEUX cards d'entrée (v3 : le bouton Speak ; v4 : l'onglet « En
    direct »), qui ne reçoivent plus de littéral `show_live`. ⚠ Pas un port du STUDIO : une
    capture en direct n'a pas de sens dans un pipeline — `studio_node_ports` ne l'expose pas.
    Une DÉCLARATION lue reste LITTÉRALE (frontière du bac à sable, CARD_DESIGN §11.11) : une
    jumelle porte la capacité si son manifeste la projette, comme `app_result_ports`.
    """
    return bool((APP_CATALOG.get(app_id) or {}).get('has_live_input'))


def app_live_sources(app_id) -> tuple:
    """Les SOURCES que l'app enregistre en direct (2026-12-28, le Recorder) : des sortes de
    `services/live_takes.KINDS`, dans l'ordre des boutons ; () sans capture.

    La sœur de `has_live_input`, pas la même chose : là, le micro et ce que l'app en fait pendant qu'on
    parle sont écrits par l'app (le Speak du Transcriber). Ici rien n'est à écrire : la card d'entrée
    offre les sources (`common/js/wama-live-sources.js`), et la prise arrive sur le port de TRAVAIL
    comme des fichiers désignés. Littérale pour une jumelle, que son manifeste projette."""
    return tuple((APP_CATALOG.get(app_id) or {}).get('live_sources') or ())


def app_instant_preview(app_id) -> bool:
    """L'app montre-t-elle son résultat PENDANT la frappe (le Translator « à la DeepL ») ?

    Même nature que `has_live_input` : une CAPACITÉ d'app déclarée, lue par la card d'entrée — et
    littérale pour une jumelle, que son manifeste projette (2026-10-16, `CARD_DESIGN §11.11 D bis`).
    La card appelle la route `instant` de l'app, qui joue `tasks.instant_result(item)` sur un
    élément NON enregistré : rien en file, rien en base."""
    return bool((APP_CATALOG.get(app_id) or {}).get('instant_preview'))


def app_own_input_ports(app_id):
    """Ports d'entrée que l'APP consomme elle-même — aucun modèle ne les déclare (2026-09-30).

    Le synthesizer lit son texte depuis un FICHIER comme depuis le prompt — décision de Fabien,
    2026-09-30 : *« soit l'utilisateur prompt, soit il glisse un fichier de travail, ça fait la
    même chose »*. Son service de création extrait le texte du document
    (`synthesizer/services.create_synthesis`). Aucun modèle TTS ne le déclarera jamais — il reçoit
    du texte — : c'est l'APP qui consomme l'entrée, le critère d'`app_result_ports` (capacité
    d'app → jeton). Groupe « l'un OU l'autre » avec le prompt (`one_of`, forme d'`app_input_ports`).

    ⚠ Ce port était « de CARD seulement » la veille (ex-`app_card_ports`) : l'outil du Studio ne
    lisait que du texte. Fabien l'a refusé le jour même — *« si l'app déclare ses capacités, le
    studio en hérite ; ça doit être le même chemin »* — : l'outil passe désormais par le service
    de création de la card, et le port est dans l'inventaire COMMUN (`studio_node_ports`).

    Depuis le 2026-11-26 ce port CÈDE dès qu'un contenu texte (`work_text`) est déclaré, par les
    modèles ou par le domaine (`studio_node_ports`) : c'est le cas du synthesizer, dont la card
    n'offre plus ce port ; il reste celui d'une app née d'un manifeste qui déclare la capacité sans
    contenu (le Translator).
    """
    if not (APP_CATALOG.get(app_id) or {}).get('has_text_file_input'):
        return []
    return [{
        'id': 'work_file', 'label': 'Fichier de travail', 'group': 'travail',
        'types': ['document'], 'multi': True, 'required': False, 'one_of': ['prompt'],
        'description': "Un fichier texte (TXT, MD, PDF, DOCX…) lu en entier — ou le texte "
                       "saisi ci-dessus : l'un ou l'autre.",
    }]


def ports_for_domain(app_id, domain, ports):
    """Les ports d'une card, restreints à un DOMAINE de l'app (2026-09-30, card v4 multi-domaine).

    Deux cards par page (imager : image / vidéo ; enhancer : image-vidéo / audio) recevaient les
    MÊMES ports. `app_input_ports(app, domain)` filtre par la TÂCHE des modèles (`x-to-<domaine>`),
    ce qui ne dit rien des tâches qui ne suivent pas cette forme (enhancer : `upscale`, `denoise`,
    `audio-enhance`). La déclaration juste existe déjà : l'`accepts` du domaine (`app_modes`), ses
    NATURES d'entrée. Donc :
      • un port garde les natures de ses `types` que le domaine accepte — aucune → il sort ;
      • un port GÉNÉRIQUE (jeton sans `accept` propre, `work_file`) CÈDE à un port SPÉCIFIQUE qui
        couvre déjà ses natures dans ce domaine (`work_audio` sur la card audio).
    Le prompt n'est pas une nature de fichier : il passe tel quel. Domaine inconnu ou sans
    `accepts` → ports inchangés (on préfère un port de trop à un port perdu).
    """
    from wama.common.utils.app_modes import INPUT_TYPES, get_domain
    accepts = [a for a in (get_domain(app_id, domain).get('accepts') or ()) if a != 'prompt']
    if not domain or not accepts:
        return list(ports or [])
    natures = set(normalize_types(accepts))
    kept = []
    for p in ports or []:
        if p.get('group') == 'prompt':
            kept.append(p)
            continue
        if is_text_port(p):
            # Un CONTENU texte (`work_text`) passe toujours, comme la consigne : il se SAISIT ; ses
            # natures de fichier, elles, suivent celles que le domaine accepte.
            kept.append(dict(p, types=['prompt'] + [t for t in file_natures(p) if t in natures]))
            continue
        types = [t for t in (p.get('types') or []) if t in natures]
        if types:
            kept.append(dict(p, types=types))
    specific = {t for p in kept if not is_text_port(p)
                and (INPUT_TYPES.get(p.get('id')) or {}).get('accept') for t in p['types']}
    return [p for p in kept
            if is_text_port(p) or (INPUT_TYPES.get(p.get('id')) or {}).get('accept')
            or not set(p['types']) <= specific]


def app_ports_carried_elsewhere(app_id) -> dict:
    """Ports que la card d'ENTRÉE de l'app ne montre pas, parce qu'un AUTRE geste les porte —
    `{port: porteur}` (le porteur est dit pour être lu, jamais interprété).

    Deux porteurs à ce jour, tous deux mesurés (2026-09-30) :
      • un RÉGLAGE — synthesizer, `reference_voice` → `voice_preset` (question de Fabien :
        « vérifier que ça ne fait pas double emploi avec la modale/inspecteur ») : la voix se
        choisit au volet, à la modale et à l'inspecteur, dont « Mes voix » (médiathèque, pointée).
        Un onglet passerait par `voice_reference`, qui PRIME en silence : deux domiciles ;
      • un GESTE DE CARD — transcriber, `work_result` / `reference_result` → le menu « … » de la
        card créée (`/common/api/result/…/<pk>`) : ces entrées portent sur un élément EXISTANT
        (`INPUT_MODEL_MATCHING §6.7`), et la card d'entrée crée l'élément au dépôt de l'audio —
        un onglet n'y serait lu par rien. La v3 ne les montrait pas non plus.
    Le port reste au STUDIO dans les deux cas.
    """
    return dict((APP_CATALOG.get(app_id) or {}).get('ports_carried_elsewhere') or {})


def card_input_ports(app_id, domain=None) -> list:
    """Les ports que la card d'ENTRÉE de l'app montre — l'inventaire du Studio (`studio_node_ports`)
    moins ceux qu'un autre geste porte (`app_ports_carried_elsewhere`), restreints à un DOMAINE
    quand il est donné (`ports_for_domain`). LA lecture de la card, que rend `wama_actions`
    (`card_input_slots`) et que lit l'arrivée d'un fichier hors de sa card (`card_work_natures`,
    2026-12-15)."""
    carried = app_ports_carried_elsewhere(app_id)
    ports = [p for p in ((studio_node_ports(app_id) or {}).get('inputs') or [])
             if p.get('id') not in carried]
    return ports_for_domain(app_id, domain, ports) if domain else ports


def output_for_domain(app_id, domain, output) -> dict:
    """La sortie d'un nœud, restreinte à un DOMAINE de l'app : les natures que son NOM dit
    (`image`, `video`, un nom composé `image_video` ses composantes — la lecture
    d'`app_input_ports`, « le nom du domaine dit la sortie », `app_modes` §imager). Un nom qui ne
    dit aucune nature de la sortie (`text`, `avatar`) la laisse entière : on préfère une nature de
    trop à une sortie perdue."""
    named = {part.strip() for part in str(domain or '').split('_') if part.strip()}
    types = [t for t in ((output or {}).get('types') or []) if t in named]
    return dict(output or {}, types=types) if types else dict(output or {})


def node_ports(name):
    """Les ports du NŒUD que nomme `name` (`app_modes.domain_names`) : une app — ses ports
    (`studio_node_ports`) —, ou l'un de ses domaines (`<app>.<domaine>`) — les ports de l'app
    restreints à ce domaine par la règle de sa card (`ports_for_domain`), sa sortie aux natures que
    le domaine nomme (`output_for_domain`). Décision de Fabien du 2026-11-14 : « un nœud par
    domaine » (`ROUTE §10.6 4.5`, étape ⑦) — le Studio « utilise les apps en tant que card », donc
    la card d'un domaine et son nœud lisent la même restriction. None pour un nom que rien ne
    déclare."""
    if name in APP_CATALOG:
        return studio_node_ports(name)
    from wama.common.utils.app_modes import get_domain, surface_app, surface_domain
    app, domain = surface_app(name or ''), surface_domain(name or '')
    whole = studio_node_ports(app) if domain and get_domain(app, domain) else None
    if not whole:
        return None
    return {'inputs': ports_for_domain(app, domain, whole.get('inputs') or []),
            'output': output_for_domain(app, domain, whole.get('output'))}


def card_work_natures(app_id, domain) -> set:
    """Les natures que la card de ce DOMAINE prend en fichier de TRAVAIL — ses ports de travail qui
    se versent (`typed_only` exclu), leurs natures de fichier (`file_natures`). C'est la CARD qui
    dit où va un fichier arrivé hors d'elle (`app_modes.arrival_domain`) : son `work_text` prend un
    document chez le synthesizer et le composer (le texte à dire, les paroles), que l'`accepts` de
    leur domaine ne nomme pas (2026-12-15, relevé à la revérification)."""
    return {t for p in card_input_ports(app_id, domain)
            if p.get('group') == 'travail' and not typed_only(p) for t in file_natures(p)}


def is_content_token(token) -> bool:
    """Le jeton est-il un CONTENU texte — un texte que l'app TRAITE (`kind: 'text'`, rôle
    `travail` au vocabulaire des entrées : `work_text`), par opposition à une consigne ? LA règle
    (2026-11-29), lue par le repli des ports (`_domain_text_port`), la réception d'un dépôt
    (`media_paths._content_ports`), le lecteur des ports (`port_fields.typed_content_port`) et le
    générateur (`views_gen.content_port_of`) — elle était écrite chez chacun."""
    from wama.common.utils.app_modes import INPUT_TYPES
    spec = INPUT_TYPES.get(token) or {}
    return spec.get('kind') == 'text' and spec.get('port') == 'travail'


def is_text_port(port) -> bool:
    """Le port porte un TEXTE — une consigne (groupe `prompt`) ou un contenu à traiter (jeton de
    `kind: 'text'`, `work_text`) —, lu au vocabulaire des entrées et au groupe du port, jamais à un
    identifiant écrit ici. LA règle, que lisent la card, le Studio et l'outil d'ajout
    (`tool_api._is_text_port`, 2026-11-26, `INPUT_MODEL_MATCHING §6.13`)."""
    from wama.common.utils.app_modes import INPUT_TYPES
    return isinstance(port, dict) and (
        port.get('group') == 'prompt'
        or (INPUT_TYPES.get(port.get('id')) or {}).get('kind') == 'text')


def principal_text_port(ports) -> str:
    """L'id du port TEXTE principal d'une card : la cellule de saisie, l'entrée « texte » d'un nœud
    du Studio — la CONSIGNE quand la card en a une, sinon le premier CONTENU texte (`work_text` : le
    synthesizer n'a pas de consigne, son texte à dire est son contenu). Une card qui porte les deux
    (le composer : description et paroles) garde la consigne dans la cellule ; son contenu a son
    onglet. '' sans port texte (2026-11-26, `INPUT_MODEL_MATCHING §6.13`)."""
    ports = [p for p in ports or [] if isinstance(p, dict) and p.get('id')]
    return (next((p['id'] for p in ports if p.get('group') == 'prompt'), '')
            or next((p['id'] for p in ports if is_text_port(p)), ''))


def entry_form(ports) -> dict:
    """La FORME D'ENTRÉE d'une card, DÉDUITE de l'obligation que chaque port porte (2026-10-19).

    Décision de Fabien (« par port », 2026-10-18) : ce qu'une card fait d'une entrée ne se déclare
    pas à part — ni capacité d'app, ni littéral de page (`depot_cree`, `show_prompt`). Chaque port
    dit déjà ce qu'il exige (`required`) et avec quels autres il s'échange (`one_of`, « l'un OU
    l'autre ») : `app_input_ports` (l'union des MODÈLES), plus les ports que l'app consomme elle-même.
    Un port SUFFIT À CRÉER un élément quand il remplit seul toute l'obligation. D'où :
      • `work_suffices` (ex-`drop_creates`, renommé le 2026-11-28) — le port de travail PRINCIPAL
        (le premier) suffit seul à l'obligation : un dépôt CRÉAIT l'élément
        (anonymizer, converter…) ; sinon le fichier se JOINT et « Ajouter » crée (imager, composer,
        avatarizer). ⚠ Depuis le 2026-11-25 (geste explicite, décision de Fabien), un dépôt ne crée
        plus rien sur la card v4 : le drapeau dit seulement que le port de travail suffit SEUL — la
        card en tire l'URL à bouton propre (un lot d'une ligne) et la consigne qui reste un
        réglage ; son nom date d'avant la décision ;
      • `prompt` — l'id du port de consigne si la card le porte : quand il suffit (synthesizer,
        Translator : l'un OU l'autre, la forme MIXTE) ou quand le dépôt ne crée pas. Une consigne
        qui ne suffit pas, sur une card dont le dépôt crée, ne peut pas accompagner la création :
        c'est un RÉGLAGE (anonymizer : `sam3_prompt`, au volet) — '' ;
      • `creating` — les ports qui suffisent, pour qui doit en retenir un (l'entrée principale
        d'un nœud du Studio) ; `work` — l'id du port de travail principal ('' sans port de travail) ;
      • `settings_only` (2026-12-26, la modélisation de personnages) — AUCUN port : l'élément se décrit
        par ses seuls RÉGLAGES. Rien n'est exigé (`needs` vide, « Ajouter » toujours actif), rien ne se
        dépose ; une ligne de lot est une ligne de réglages (`batch_parsers.settings_batch_parser`) ;
      • `settings_suffice` (2026-12-28, « Modélisation » du Modeler) — les réglages SUFFISENT à créer
        l'élément : aucun port (`settings_only`), ou des ports tous déclarés FACULTATIFS. Un fichier
        donné y change ce qui se fabrique (une photo : l'objet qu'elle montre), il n'est jamais dû.
    Mesuré sur les dix apps le 2026-10-19 (catalogue réel) : la forme déduite est celle que leurs
    pages écrivaient à la main.

    Un port de RÉFÉRENCE ne crée jamais : il guide, il n'est pas la base (`INPUT_TYPES`).
    Aucune obligation déclarée (app sans modèle déclarant : converter ; app née d'un manifeste qui
    n'en dit rien ; base sans catalogue) : l'entrée principale est exigée — la première entrée,
    travail ou consigne, dans l'ordre des ports, qui suit la priorité d'`input_types` (l'imager
    déclare la consigne d'abord). C'est la règle qu'appliquaient la card (`required = group ==
    'travail'`) et le générateur (« attache = une consigne sans port de travail »).

    `ports` : la forme de `studio_node_ports()['inputs']` — celle de la facette `ports` du
    manifeste —, restreinte par l'appelant à ce que la card montre (domaine, ports portés ailleurs).
    Fonction PURE : la card (`input_slots`), le générateur (`views_gen`, `templates_gen`) et le
    Studio (`generic_runner`, `projection`) la partagent."""
    by_id = {p['id']: p for p in ports or [] if isinstance(p, dict) and p.get('id')}
    work = next((i for i, p in by_id.items() if p.get('group') == 'travail'), '')
    # La cellule de SAISIE : la consigne, sinon le contenu texte (`principal_text_port`).
    prompt = principal_text_port(by_id.values())
    if any('required' in p or p.get('one_of') for p in by_id.values()):
        required = [i for i, p in by_id.items() if p.get('required')]
    else:
        required = [i for i, p in by_id.items() if p.get('group') in ('travail', 'prompt')][:1]

    def exchangeable(port_id):
        """Le port et ceux avec qui il s'échange — dans les deux sens : le fichier de travail du
        synthesizer se déclare `one_of: ['prompt']`, la consigne ne le nomme pas."""
        group = {port_id, *(by_id[port_id].get('one_of') or [])}
        group |= {i for i, p in by_id.items() if port_id in (p.get('one_of') or [])}
        return group & set(by_id)

    needs = [exchangeable(i) for i in required]
    needs += [exchangeable(i) for i, p in by_id.items() if p.get('one_of')]
    creating = [i for i, p in by_id.items() if p.get('group') in ('travail', 'prompt')
                and all(i in need for need in needs)]
    work_suffices = bool(work) and work in creating
    # `needs` (2026-11-25, décision de Fabien « geste explicite ») : l'obligation elle-même, un
    # groupe par exigence — chaque groupe doit compter au moins un port rempli. La card en déduit
    # QUAND « Ajouter à la file » et « Lancer » deviennent actifs (`wama-input-slots.js`) ; un
    # dépôt ne crée plus rien. Sans obligation déclarée : l'entrée principale seule.
    # La CONSIGNE exigée s'efface devant la MATIÈRE (2026-12-25) : une image, un morceau ou des
    # paroles donnés sans un mot suffisent — ce qu'acceptent la vue de dépôt des apps à consigne et
    # celle que le générateur écrit (`views_gen`, « Rien à ajouter » seulement sans l'un ni l'autre).
    # Un port de travail exigé pour lui-même n'y remplace rien : les deux sont alors dus. Seule
    # l'obligation des BOUTONS s'élargit ; ni `creating` ni la forme de la card ne bougent.
    matter = {i for i, p in by_id.items() if p.get('group') == 'travail' and i not in required}
    groups = []
    for need in needs:
        if any(by_id[i].get('group') == 'prompt' and i in required for i in need):
            need = need | matter
        group = sorted(need)
        if group and group not in groups:
            groups.append(group)
    return {'creating': creating, 'work_suffices': work_suffices, 'work': work,
            'prompt': prompt if prompt and (prompt in creating or not work_suffices) else '',
            'needs': groups, 'settings_only': not by_id, 'settings_suffice': not groups}


def principal_entry(ports) -> dict:
    """L'ENTRÉE PRINCIPALE d'un nœud du Studio, tirée de la forme d'entrée (`entry_form`) :
    `{'primary_input': 'prompt'}` quand la consigne suffit seule à créer l'élément, sinon
    `{'input_kinds': (natures du port de travail principal)}` — `{}` si rien ne s'en tire.

    Les deux lecteurs la partagent (2026-10-19) : `generic_runner._derive_io_from_ports` (ordre des
    natures PRÉSERVÉ — c'est la priorité de résolution de l'entrée) et la variante manifeste
    `projection.derive_io_from_ports` (qui trie, pour une comparaison insensible à l'ordre). Le
    Studio appliquait deux règles à la main — un port « l'un OU l'autre » avec la consigne n'est
    pas l'entrée principale (synthesizer, 30/09) ; un port de travail qu'aucun modèle n'exige, à
    côté d'une consigne que tous exigent, non plus (composer, 03/10) — : ce sont les deux cas où
    la consigne SUFFIT. La variante manifeste ne pouvait pas les appliquer, faute d'obligation à la
    facette `ports`, et classait ces deux nœuds en `drift` (`INPUT_MODEL_MATCHING §6.10`)."""
    form = entry_form(ports)
    by_id = {p['id']: p for p in ports or [] if isinstance(p, dict) and p.get('id')}
    # L'entrée « texte » du nœud : la consigne, sinon le contenu texte (`principal_text_port`) —
    # le texte à dire du synthesizer, que le port s'appelle `prompt` ou `work_text`.
    prompt = principal_text_port(by_id.values())
    if form['work'] and prompt not in form['creating']:
        kinds = tuple(file_natures(by_id[form['work']]))
        return {'input_kinds': kinds} if kinds else {}
    return {'primary_input': 'prompt'} if prompt else {}


def app_result_ports(app_id):
    """Entrées que l'APP consomme elle-même autour du résultat — jamais un modèle.

    La règle d'`INPUT_MODEL_MATCHING §6.3` est « slots = entrées de niveau APP ∪ entrées des
    MODÈLES ». `app_input_ports` en tient la seconde moitié ; celle-ci tient la première, pour la
    seule famille d'entrées qu'aucun modèle ne peut déclarer : celles qui portent sur le RÉSULTAT.
      • `reference_result` (capacité `has_reference_result`) : le résultat attendu, auquel la
        sortie est comparée. C'est l'ÉVALUATION qui le lit, pas le moteur.
      • `work_result` (capacité `has_result_import`) : un résultat produit ailleurs, qui tient
        lieu de traitement.

    ⚠ Ce n'est PAS l'union naïve des `inputs` déclarés dans `APP_MODES` (mesuré le 2026-09-23) :
    ceux-là décrivent les slots d'un domaine et sont presque tous des jetons de MODÈLE — l'imager
    y déclare encore `reference_image`, qu'aucun de ses modèles ne sait lire (§6.6). Les unir
    rouvrirait des onglets mensongers. Le critère est QUI CONSOMME l'entrée.

    Nature des ports = nature de la SORTIE de l'app (`output_types`) : une référence se compare à
    ce que l'app produit. Jamais requis — une app évaluable fonctionne sans référence.

    Returns:
        [{id, label, group, types, multi, required, description}] — la forme d'`app_input_ports`.
    """
    from wama.common.utils.app_modes import INPUT_TYPES

    cat = APP_CATALOG.get(app_id) or {}
    natures = _result_natures(app_id)
    ports = []
    for capability, token in RESULT_CAPABILITY_TOKENS:
        if not cat.get(capability):
            continue
        spec = INPUT_TYPES[token]
        ports.append({
            'id': token,
            'label': spec['label'],
            'group': spec['port'],
            'types': list(natures),
            'multi': bool(spec.get('multi')),
            'required': False,
            'description': spec['description'],
        })
    return ports


# ---------------------------------------------------------------------------
# Convention conformity flags
# Meanings:
#   True  = implemented and conformant
#   False = missing / non-conformant (should be fixed)
#   None  = not applicable for this app
# ---------------------------------------------------------------------------

def _conv(
    # ⚠ Depuis le 2026-10-16, AUCUNE de ces valeurs ne fait foi sur `/apps/` : chaque clé comptée
    # est MESURÉE (critère homonyme, mécanisme d'un critère, ou `Criterion(covers=…)`), et la
    # mesure l'emporte (`_measured_conformity` ; garde `tests_declared_conventions`). Les corriger
    # à la main ne change rien au score — corriger le CODE, ou le critère s'il se trompe.
    # Restent lues comme DONNÉES : `export_binding`, `export_formats`.
    # Boutons & queue de base (existants)
    settings=True, start=True, download=True, duplicate=True, delete=True,
    start_all=True, clear_all=True, download_all=True, drag_drop=True, batch=True,
    # Features transversales — défauts False = non implémenté par défaut, à overrider
    # quand l'app est conforme. Mettre à None pour signaler N/A (ex: eta_batch sur
    # une app sans système batch).
    settings_modal_item=False,    # §10 — modale d'édition par item
    save_profile=None,             # §7 — profils sauvegardables (par défaut N/A)
    eta_individual=False,          # §7.2 — ETA par item
    eta_batch=False,               # §7.2 — ETA par batch
    eta_queue=False,               # §7.2 — ETA queue globale
    export_binding='early',        # §6.4 — 'early' (format réglé AVANT génération, render-based) |
                                   #        'late' (format choisi AU TÉLÉCHARGEMENT, master-based)
    # §6.3 — formats offerts par le split-button, DÉCLARÉS (2026-08-23). Liste de valeurs de
    # `?format=` ; le libellé et l'icône sont dérivés par `common/utils/export_formats.py`.
    # ⚠ NE PAS confondre avec `output_types` (au niveau de l'app, pas des conventions) : celui-ci
    # décrit les TYPES DE DONNÉE produits, pas les formats de FICHIER téléchargeables. Les deux
    # divergent légitimement — le transcriber produit `txt/srt/vtt/json` et propose au
    # téléchargement `txt/srt/pdf/docx`. Les confondre, c'est ce qui a laissé le bouton ⬇ être
    # le seul des six à n'avoir ni brique ni déclaration.
    export_formats=(),             # ex. ('txt', 'srt', 'pdf', 'docx') — vide = format unique (lien)
    filemanager_import=False,      # §8.3 — "Envoyer vers app" + dispatch wama:fileimported
    recursive_import=False,        # §8.4 — import dossier récursif
    tool_api=False,                # §17 — fonctions exposées dans tool_api.py
    cross_app_options=None,        # post-traitement cross-app (upscale, audio enhance) — N/A par défaut
    # Homogénéisation (chantier d'uniformisation 2026-06) — défauts False, override quand conforme.
    inspector=False,               # volet droit CONTEXTUEL complet (card/batch/file) via WamaInspector
    modes=False,                   # switch de MODE généré par WamaModes (+ schéma app_modes)
    layout=False,                  # affichage Ligne / Mosaïque (toggle commun + card_layout)
    model_help=False,              # descriptif modèle sous le select (courte + ⓘ longue) via
                                   # WamaModelHelp commun — audit 2026-07-02, cf. REMOVAL_LEDGER
    # Briques d'uniformisation (audit empirique 2026-07-10) — défauts False, override quand adopté.
    new_item_card=False,           # card « Nouvel élément » commune (_new_item_card.html) en TÊTE de file
    queue_toolbar=False,           # tri/filtre/disposition (_queue_toolbar.html + apply_queue_sort_filter)
    queue_manipulation=False,      # fabrique make_queue_manipulation_views (reorder/move/remove/consolidate)
    anti_race=False,               # démarrage verrouillé (begin_processing OU atomic+select_for_update+revoke)
    cycle_button=False,            # bouton cycle ▶/⏳/↻ commun (_cycle_button.html)
    processing_time=False,         # ProcessingTimeMixin + affichage du temps de traitement sur la card
    status_vocab=False,            # vocabulaire de statut SUCCESS/FAILURE en base (pas DONE/ERROR)
    toast=False,                   # notifications WamaApp.toast — zéro alert() bloquant restant
    during_preview=False,          # §preview — le média de sortie OBSERVÉ pendant qu'il se construit
                                   #   (partiel/progressif, effet « Suno » compris) : le mécanisme commun
                                   #   (preview_utils / app_capabilities) lit ce flag. Cf. WAMA_MANIFEST_SPEC.
):
    return {
        # Buttons & queue
        'settings_btn':           settings,
        'start_btn':              start,
        'download_btn':           download,
        'duplicate_btn':          duplicate,
        'delete_btn':             delete,
        'start_all':              start_all,
        'clear_all':              clear_all,
        'download_all':           download_all,
        'drag_drop':              drag_drop,
        'batch':                  batch,
        # Cross-cutting features
        'settings_modal_item':    settings_modal_item,
        'save_profile':           save_profile,
        'eta_individual':         eta_individual,
        'eta_batch':              eta_batch,
        'eta_queue':              eta_queue,
        # DÉRIVÉ de `export_formats` (2026-10-16) — il se déclarait à côté, deux fois la même
        # chose. MÊME règle que la brique du ⬇ (`_download_button.html` : formats déclarés →
        # split ▾, aucun → lien simple), jamais une seconde : déclaration non vide = menu, sinon
        # non applicable. Mesuré par `download_wiring`.
        'multi_format_download':  True if tuple(export_formats or ()) else None,
        'export_binding':         export_binding,
        'export_formats':         tuple(export_formats or ()),
        'filemanager_import':     filemanager_import,
        'recursive_import':       recursive_import,
        'tool_api':               tool_api,
        'cross_app_options':      cross_app_options,
        'inspector':              inspector,
        'modes':                  modes,
        'layout':                 layout,
        'model_help':             model_help,
        # Briques d'uniformisation (audit 2026-07-10)
        'new_item_card':          new_item_card,
        'queue_toolbar':          queue_toolbar,
        'queue_manipulation':     queue_manipulation,
        'anti_race':              anti_race,
        'cycle_button':           cycle_button,
        'processing_time':        processing_time,
        'status_vocab':           status_vocab,
        'toast':                  toast,
        'during_preview':         during_preview,
    }


# ---------------------------------------------------------------------------
# App Catalog
# ---------------------------------------------------------------------------


# ─── CATÉGORIES d'applications (déclaratif, ÉVOLUTIF — décision Fabien 2026-07-05) ────────────
# Axe de classement = NATURE de l'opération (le domaine média est un ATTRIBUT de l'app, pas un
# groupe — piège de l'Enhancer coupé en deux). Les trois catégories sont DÉRIVABLES des types
# déclarés (derive_category).
#
# ⚠ Une catégorie est un SOUS-GROUPE À L'INTÉRIEUR D'UN MONDE (route §10.6 point 6.1). Cette table
# en a porté six jusqu'au 2026-10-02 : `data`, `lab` et `platform` étaient en réalité des MONDES,
# rangés ici faute de mieux — ils vivent maintenant dans `WORLD_SECTIONS`, plus bas.
APP_CATEGORIES = {
    'understand': {
        'label': 'Comprendre', 'icon': '🧠', 'order': 1,
        'tagline': 'Média → texte : transcrire, décrire, océriser',
    },
    'create': {
        'label': 'Créer', 'icon': '✨', 'order': 2,
        'tagline': 'Texte → média : images & vidéos, musique/SFX, voix, avatars',
    },
    'transform': {
        'label': 'Transformer', 'icon': '🔧', 'order': 3,
        'tagline': 'Média → média : anonymiser, améliorer, convertir',
    },
}

#: Sorties « texte » (pour la dérivation de catégorie).
_DOCUMENT_OUTPUTS = {'txt', 'markdown', 'md', 'srt', 'vtt', 'json', 'docx', 'pdf'}


# ─── MONDES : leurs sections (libellé, ordre, teinte) ──────────────────────────────────────────
# Le vocabulaire est celui de `manifests/envelope.WORLDS`, et lui seul. Chaque monde a UNE
# présentation, lue par le menu, l'accueil, `/apps/`, le journal et le calendrier. `hue` : teinte
# de référence du monde (une app du catalogue tient sa couleur de sa CATÉGORIE, cf.
# `_CATEGORY_HUES` ; une surface hors catalogue sans couleur déclarée prend celle de son monde).
WORLD_SECTIONS = {
    'media': {
        'label': 'Médias', 'icon': '🎬', 'tree_icon': 'fa-photo-film', 'order': 1, 'hue': 200,
        'tagline': 'Comprendre, créer et transformer des médias',
    },
    'data': {
        'label': 'Données', 'icon': '📊', 'tree_icon': 'fa-database', 'order': 2, 'hue': 40,
        'tagline': 'Acquisition (LSL), segmentation, visualisation, traitement — à venir',
    },
    'lab': {
        'label': 'WAMA Lab', 'icon': '🔬', 'tree_icon': 'fa-flask', 'order': 3, 'hue': 25,
        'tagline': 'Applications métier recherche',
    },
    'transverse': {
        'label': 'Transversal', 'icon': '🧩', 'tree_icon': 'fa-puzzle-piece', 'order': 4,
        'hue': 215, 'tagline': 'Briques de la plateforme, au service de toutes les apps',
    },
}

#: Dossiers qu'une app montre dans l'explorateur de fichiers, quand elle ne déclare rien :
#: `(sous-dossier de son domicile, libellé)`. Une app aux dossiers propres les DÉCLARE
#: (`media_folders` de son entrée de catalogue, ou argument de `register_surface`).
DEFAULT_MEDIA_FOLDERS = (('input', 'Input'), ('output', 'Output'))


def world_label(world: str) -> str:
    """Libellé d'un monde ; le nom brut si le monde est inconnu (jamais une chaîne vide)."""
    return (WORLD_SECTIONS.get(world) or {}).get('label') or str(world)


# ─── MONDES : la déclaration des apps HORS catalogue (route §10.6 point 6.1, marche P1) ───────
# Une app du catalogue déclare son monde dans son entrée (`world`). Une app qui n'y entre pas le
# déclare depuis son `AppConfig.ready()` : le monde POUSSE, le substrat ne connaît pas ses
# producteurs (AGENTS.md, « un monde n'est pas un sous-dossier du substrat »).
#   • `register_app_world()` — le monde seul (une app sans page : `wama_data`) ;
#   • `register_surface()`  — le monde ET l'identité d'une page (Lab, Studio, Médiathèque…).
# ⚠ LUS À L'APPEL, jamais capturés à l'import : ces deux tables se remplissent au `ready()`.
#
# Une surface transversale (studio, médiathèque, model_manager) ou Lab n'entre pas dans APP_CATALOG
# parce qu'APP_CATALOG n'est pas « la liste des apps » mais le CONTRAT d'une app générique de
# traitement de fichiers (input_types, batch_type, grille `conventions` mesurée par
# check_app_conformity). Y faire entrer une brique transversale la ferait entrer dans le
# dénominateur de conformité avec un contrat presque entièrement N/A. Ces surfaces étaient écrites
# dans le substrat (des `extra_links`), qui citait donc les apps Lab par leur nom.

_DECLARED_WORLDS: dict = {}
_SURFACES: dict = {}


def register_app_world(app_id: str, world: str) -> None:
    """Déclare le monde d'une app hors catalogue. Refuse un monde hors vocabulaire, et refuse
    de contredire le catalogue : une app n'a qu'UNE déclaration."""
    from .manifests.envelope import WORLDS
    if world not in WORLDS:
        raise ValueError(f"monde {world!r} inconnu pour {app_id!r} (attendu : {', '.join(WORLDS)})")
    declared = (APP_CATALOG.get(app_id) or {}).get('world')
    if declared and declared != world:
        raise ValueError(f"{app_id!r} déclare déjà le monde {declared!r} au catalogue")
    _DECLARED_WORLDS[app_id] = world


def _check_bricks(key: str, centre: tuple, panel: tuple = (), brick_access: dict | None = None) -> None:
    """Refuse une page dont la zone centrale ou le volet nomme une brique qui n'y va pas, ou qui réserve une brique
    qu'elle n'a pas, à un accès qui n'existe pas."""
    if not centre and not panel and not brick_access:
        return
    from wama.common.utils.volet import CENTRE_BRICKS, PANEL_TOOLS
    for named, known, where in ((centre, {kind for kind, _h in CENTRE_BRICKS}, 'du centre (`volet.CENTRE_BRICKS`)'),
                                (panel, set(PANEL_TOOLS), 'du volet (`volet.PANEL_TOOLS`)')):
        unknown = set(named) - known
        if unknown:
            raise ValueError(f"{key!r} : {sorted(unknown)} n'est pas une brique {where}")
    reserved = brick_access or {}
    if not set(reserved) <= {*centre, *panel} or not set(reserved.values()) <= set(BRICK_ACCESS):
        raise ValueError(f"{key!r} : `brick_access` {reserved} — une brique de la page, un accès de {', '.join(BRICK_ACCESS)}")


def register_surface(app_id: str, *, world: str, label: str, url_name: str, icon: str,
                     description: str = '', color: str | None = None,
                     nav_hide: bool = False, order: int = 50, media_folders: tuple = (),
                     gate: str = '', app_page: bool = False, centre: tuple = (), adds: tuple = ()) -> None:
    """Déclare la PAGE d'une app hors catalogue : son monde et son identité (libellé, route,
    icône, description, couleur). Le menu Applications, l'accueil, `/apps/`, le journal et le
    calendrier la lisent.

    `app_id` est aussi la clé `gate` de la surface : celle par laquelle `accessible()` décide du
    droit ET par laquelle l'abonnement (PROFILES_PERMISSIONS §8) décide de l'affichage — une seule
    clé pour une seule chose. `nav_hide` : présente au catalogue `/apps/`, absente du menu et de
    l'accueil (le model_manager a son entrée dans la section Administration). `order` : rang
    dans sa section. `media_folders` : les dossiers que l'app montre dans l'explorateur de
    fichiers (`DEFAULT_MEDIA_FOLDERS` pour une app à entrées et sorties ; rien par défaut — le
    studio ou la médiathèque n'ont pas de dossier d'app). Idempotent : un `ready()` rejoué
    remplace la même entrée.

    `gate` : la clé du droit quand ce n'est PAS l'identifiant — une page qui relève d'un outil
    plus large (le model manager est une page des Registres depuis le 2026-10-13).

    `app_page` : la page est une PAGE D'APP — elle étend `common/app_modern_base.html` et porte ses
    onglets (`navigation.APP_PAGE_TABS`, que l'assistant dit et ouvre). Les apps du catalogue le
    sont toutes ; une surface le déclare (2026-12-16).

    `centre`, `adds` : ce que CONTIENT sa zone centrale et le « + » de son titre, comme pour une page du compte
    (2026-12-30, la médiathèque).
    """
    _check_bricks(app_id, centre)
    register_app_world(app_id, world)
    surface = {'app': app_id, 'gate': gate or app_id, 'world': world, 'label': label,
               'url_name': url_name, 'icon': icon, 'description': description, 'order': order}
    if color:
        surface['color'] = color
    if nav_hide:
        surface['nav_hide'] = True
    if media_folders:
        surface['media_folders'] = tuple(media_folders)
    if app_page:
        surface['app_page'] = True
    if centre:
        surface['centre'] = tuple(centre)
    if adds:
        surface['adds'] = tuple(adds)
    _SURFACES[app_id] = surface


# ─── OUTILS SANS PAGE (2026-10-13, décision de Fabien) ────────────────────────────────────────
# Un outil gardé par la politique d'accès est d'ordinaire une PAGE (une card d'`APP_CATALOG` ou
# une surface ci-dessus). Le gestionnaire de fichiers (un volet) et l'assistant (une
# conversation) n'en ont pas : ils se déclarent ici, avec leur identité et un chemin de SONDE
# (une lecture qui répond à un membre) pour la mesure nocturne des droits. Le CHEMIN qui les
# garde se résout comme pour toute app — premier segment, sinon `permissions.PATH_APP_MAP` :
# une seule table chemin → outil. Ni menu, ni carte `/apps/`, ni masquage : rien à afficher.
_PAGELESS_TOOLS: dict = {}


def register_pageless_tool(app_id: str, *, world: str, label: str, icon: str, probe: str,
                           description: str = '', receives_designations: bool = False) -> None:
    """Déclare un outil gardé SANS PAGE : son monde et son identité. Idempotent, comme
    `register_surface`.

    `receives_designations` (2026-11-17) : l'outil REÇOIT des fichiers DÉSIGNÉS par leur chemin,
    sans import ni élément créé — sa cible dans la page se déclare `data-fm-designate="<app_id>"`
    et reçoit l'événement `filemanager:designate`, celui du glisser depuis l'arbre. « Envoyer
    vers » l'offre alors comme une destination (`send_to.designation_receivers`) : l'assistant,
    devenu une app, n'avait pas d'importeur et n'y apparaissait jamais."""
    register_app_world(app_id, world)
    _PAGELESS_TOOLS[app_id] = {'app': app_id, 'gate': app_id, 'world': world, 'label': label,
                               'icon': icon, 'description': description, 'probe': probe,
                               'receives_designations': bool(receives_designations)}


def pageless_tools() -> list:
    """Les outils sans page déclarés (copies), par libellé."""
    return sorted((dict(t) for t in _PAGELESS_TOOLS.values()), key=lambda t: t['label'])


def pageless_tool_for(app: str) -> dict | None:
    """L'outil sans page `app`, ou None — le pendant de `surface_for`."""
    tool = _PAGELESS_TOOLS.get(app)
    return dict(tool) if tool else None


def declared_identity(app: str) -> dict | None:
    """L'identité DÉCLARÉE d'une app hors catalogue (libellé, monde, description…) : sa surface,
    sinon sa déclaration d'outil sans page. Une lecture pour le journal, le calendrier et la
    matrice d'accès — aucune ne redit un libellé ou une description ailleurs."""
    return surface_for(app) or pageless_tool_for(app)


def app_identity(app: str) -> dict:
    """L'IDENTITÉ d'une app, quelle que soit sa façon de se déclarer — `{'app', 'declared',
    'label', 'color', 'icon', 'url_name', 'description', 'world'}`. Le pendant d'`app_world()`
    pour tout ce qui NOMME une app : son entrée d'`APP_CATALOG`, sinon sa surface ou sa
    déclaration d'outil sans page (`declared_identity`).

    Domicile unique depuis le 2026-10-16 (Fabien : *« des infos des apps ne vivent pas dans le
    calendrier »*). La lecture était née dans `calendar.py` (`8c197f30`, 28/09), puis empruntée
    par la matrice des droits, le journal et l'historique d'installation, pendant que cinq autres
    lecteurs la refaisaient chacun à sa façon — « Mon RAG » affichait ainsi la CLÉ de toutes les
    apps, en lisant un `name` qu'aucune entrée ne porte.

    • `declared` — vrai si quelque chose déclare cette app — une surface de domaine comprise
      (`enhancer.audio` : l'enhancer, nommé par son domaine audio) ; faux pour une clé que rien ne
      déclare, qui reçoit un libellé tiré de sa clé et la
      couleur du monde transversal plutôt que le bleu par défaut d'un composant, qui la ferait
      passer pour une autre app ;
    • `color` — celle que l'app déclare, sinon celle de son monde ;
    • `icon` — la classe COMPLÈTE (`fas fa-…`) : le catalogue la déclare ainsi, une surface et un
      outil sans page sous sa forme courte (`fa-…`), que les gabarits complétaient chacun ;
    • `url_name` — vide pour un outil sans page ;
    • `world` — la lecture unique `app_world()`, '' si rien ne le déclare.
    """
    world = app_world(app) or ''
    entry = APP_CATALOG.get(app)
    if entry is not None:
        return {'app': app, 'declared': True,
                'label': entry.get('label') or _label_from_key(app),
                'color': entry.get('color') or world_color('transverse'),
                'icon': entry.get('icon') or '', 'url_name': entry.get('url_name') or '',
                'description': entry.get('description') or '', 'world': world}
    declared = declared_identity(app)
    if declared is not None:
        icon = declared.get('icon') or ''
        return {'app': app, 'declared': True, 'label': declared.get('label') or app,
                'color': declared.get('color') or world_color(declared['world']),
                'icon': f'fas {icon}' if icon and ' ' not in icon else icon,
                'url_name': declared.get('url_name') or '',
                'description': declared.get('description') or '', 'world': world}
    # Une clé de DOMAINE (`enhancer.audio`, `app_modes.surface_app`, 2026-11-17) : l'app qui la
    # porte, nommée par son domaine — son libellé, son icône, sa phrase, déclarés à `app_modes`.
    # Elle tombait jusqu'ici dans « rien ne la déclare » : un libellé tiré de sa clé, la couleur
    # du monde transversal.
    from wama.common.utils.app_modes import get_domain, surface_app, surface_domains
    owner = surface_app(app)
    if owner != app and owner in APP_CATALOG:
        base = app_identity(owner)
        served = surface_domains(owner, app)
        domain = get_domain(owner, served[0]) if len(served) == 1 else {}
        icon = domain.get('icon') or ''
        return {**base, 'app': app,
                'label': (f"{base['label']} — {domain['label']}" if domain.get('label')
                          else base['label']),
                'icon': (f'fas {icon}' if icon and ' ' not in icon else icon) or base['icon'],
                'description': domain.get('description') or base['description']}
    return {'app': app, 'declared': False, 'label': _label_from_key(app),
            'color': world_color('transverse'), 'icon': '', 'url_name': '', 'description': '',
            'world': world}


def _label_from_key(app: str) -> str:
    """« media_library » → « Media library » : le nom d'une clé que rien ne nomme."""
    return str(app).replace('_', ' ').capitalize()


# ─── PAGES DU COMPTE (2026-10-14, demande de Fabien) ───────────────────────────────────────────
# Le menu du compte (en-tête, à droite) était écrit à la main dans `header.html` : ses pages —
# profil, journal, calendrier, catalogues… — n'étaient déclarées nulle part, donc l'assistant ne
# pouvait pas y emmener (`common/services/navigation.py`). Elles se DÉCLARENT ici, depuis le
# `ready()` de l'app qui les porte, comme une surface : le menu est GÉNÉRÉ de cette déclaration
# et `open_page` la lit — un menu et un assistant qui ne peuvent plus diverger.
#
# Ce ne sont PAS des surfaces : une surface est une APP (menu Applications, catalogue `/apps/`,
# abonnement, monde). Une page du compte n'est ni l'une ni l'autre ; elle peut en revanche RENVOYER
# à une surface qui est aussi une entrée de ce menu (Registres, Models) — sa route et son droit
# se lisent alors chez la surface, sans seconde déclaration.

#: Les sections du menu, dans leur ordre. Deux le 01/09 (ce qui appartient à l'UTILISATEUR, ce que
#: la PLATEFORME est) ; QUATRE depuis le 2026-11-12 (décision de Fabien — « Mon espace » portait
#: onze entrées, dont quatre qui n'étaient pas personnelles) :
#:   • `mine`     — ce qui n'appartient qu'à moi (ses libellés disent « Mon », « Mes ») ;
#:   • `workshop` — ce que chacun PERSONNALISE et peut partager ou faire promouvoir (`ROADMAP §29`) ;
#:   • `wama`     — ce que la plateforme est, pareil pour tous ;
#:   • `admin`    — ce qui administre WAMA (la décision d'accès reste celle de chaque page).
#: `submenu` : la section se replie en sous-menu en cascade (le mécanisme du menu Applications) ;
#: « Mon espace » reste dépliée. `icon` : celle de l'entrée repliée.
ACCOUNT_SECTIONS = {
    'mine': {'label': 'Mon espace', 'order': 1, 'submenu': False, 'icon': 'fa-user'},
    'workshop': {'label': 'Mon atelier', 'order': 2, 'submenu': True, 'icon': 'fa-screwdriver-wrench'},
    'wama': {'label': 'WAMA', 'order': 3, 'submenu': True, 'icon': 'fa-cubes'},
    # `tone` : la teinte des icônes de la section, quand une page n'en déclare pas (2026-12-23, relevé
    # par Fabien : « Seuils et limites » montrait la seule icône sans couleur du sous-menu Admin).
    'admin': {'label': 'Admin', 'order': 4, 'submenu': True, 'icon': 'fa-shield-halved',
              'tone': 'warning'},
}

#: Ce que la VUE de la page exige, et rien d'autre — la même chose que son décorateur :
#: `public` (aucun), `account` (`login_required`), `admin` (`accounts.views.admin_required`).
#: La politique d'accès d'un chemin (`registries`…) et sa fermeture aux visiteurs ne se
#: déclarent PAS : elles se lisent du chemin, là où le middleware les applique
#: (`accounts.permissions.can_open_page`). `tests_account_pages` confronte chaque déclaration à
#: la réponse RÉELLE de sa vue.
ACCOUNT_PAGE_ACCESS = ('public', 'account', 'admin')
#: … et ce à quoi une page peut RÉSERVER une de ses briques (`brick_access`) : le même vocabulaire, et le développeur —
#: aucune page n'est à lui seul, des gestes le sont (gérer les modèles, `accounts.permissions.is_developer`).
BRICK_ACCESS = (*ACCOUNT_PAGE_ACCESS, 'developer')

_ACCOUNT_PAGES: dict = {}


def register_account_page(key: str, *, section: str, label: str, icon: str, access: str,
                          url_name: str = '', surface: str = '', tone: str = '',
                          color: str = '', order: int = 50, menu: bool = True,
                          description: str = '', adds: tuple = (), centre: tuple = (), panel: tuple = (),
                          brick_access: dict | None = None) -> None:
    """Déclare une page du COMPTE. Idempotent, comme `register_surface`.

    `url_name` OU `surface` (jamais les deux) : la route de la page, ou la surface déclarée à
    laquelle elle renvoie. `icon` : classe Font Awesome (`fa-…`) ; `tone` : teinte Bootstrap de
    l'icône (`info`, `warning`…) ou `color` : une couleur CSS. `order` : rang dans sa section.
    `menu=False` : ouvrable par l'assistant, sans entrée dans le menu du compte (la cloche a sa
    propre place dans l'en-tête). `description` : ce que l'assistant lit pour choisir la page. `adds` : le « + » de
    son titre (`common/additions.py`), pour une page sans registre qui le déclare. `centre` : ce que la
    brique mère « Zone centrale » CONTIENT sur cette page, par les clés de `volet.CENTRE_BRICKS` — les
    briques que son gabarit marque ; rien : le centre de la page ne s'arrange pas. `panel` : ce que son volet droit
    porte sous la fiche de l'élément, par les clés de `volet.PANEL_TOOLS`. `brick_access` : celles que la page ne montre
    qu'à certains comptes, `{brique: accès}` au vocabulaire `BRICK_ACCESS` (`volet.centre_kinds`, `tool_slots`).
    """
    _check_bricks(key, centre, panel, brick_access)
    if section not in ACCOUNT_SECTIONS:
        raise ValueError(f"section {section!r} inconnue pour {key!r} "
                         f"(attendu : {', '.join(ACCOUNT_SECTIONS)})")
    if access not in ACCOUNT_PAGE_ACCESS:
        raise ValueError(f"accès {access!r} inconnu pour {key!r} "
                         f"(attendu : {', '.join(ACCOUNT_PAGE_ACCESS)})")
    if bool(url_name) == bool(surface):
        raise ValueError(f"{key!r} : déclarer `url_name` OU `surface`, l'un des deux")
    if not (tone or color):
        tone = ACCOUNT_SECTIONS[section].get('tone', '')     # la teinte de sa section
    _ACCOUNT_PAGES[key] = {'key': key, 'section': section, 'label': label, 'icon': icon,
                           'access': access, 'url_name': url_name, 'surface': surface,
                           'tone': tone, 'color': color, 'order': order, 'menu': menu,
                           'description': description, 'adds': tuple(adds),
                           'centre': tuple(centre), 'panel': tuple(panel), 'brick_access': dict(brick_access or {})}


def account_pages() -> list:
    """Les pages du compte déclarées (copies), dans l'ordre du menu : section, rang, libellé.

    Une page qui renvoie à une surface y lit sa route et sa clé de droit À L'APPEL (les
    surfaces se déclarent au `ready()`, comme elle). Une surface introuvable laisse la route
    vide : l'appelant omet la page et le dit, comme une route irrésolvable."""
    out = []
    for page in _ACCOUNT_PAGES.values():
        page = dict(page)
        if page['surface']:
            target = _SURFACES.get(page['surface']) or {}
            page['url_name'] = target.get('url_name', '')
            if not page['description']:
                page['description'] = target.get('description', '')
        out.append(page)
    return sorted(out, key=lambda p: (ACCOUNT_SECTIONS[p['section']]['order'], p['order'],
                                      p['label']))


def account_page_of(url_name: str) -> dict | None:
    """La page du compte que sert la route `url_name` (`'common:licenses_catalog'`), ou None.

    C'est ce que lit l'en-tête d'une page catalogue pour son titre et son icône (`page_heading`,
    2026-10-16) : chaque gabarit les RECOPIAIT de son entrée de menu — l'icône à l'identique dix
    fois sur dix, le titre en trois variantes pour la même page (« Licences » au menu, « Catalogue
    des licences » en titre). Une page du menu est nommée comme son entrée, à un seul endroit."""
    if not url_name:
        return None
    return next((p for p in account_pages() if p['url_name'] == url_name), None)


_OPENED_PAGES: dict = {}


def register_opened_page(url_name: str, *, label: str, access: str, icon: str = '', parent: str = '',
                         centre: tuple = (), panel: tuple = ()) -> None:
    """Déclare une page qui n'est à AUCUN menu (2026-12-30, `WAMA_VOLETS §3-ter`, étape ④) : l'accueil, ou celle qu'on
    OUVRE depuis une autre — un document, un classeur, une demande. Idempotent, comme `register_surface`.

    `label`, `icon` : ce qu'elle est, quand elle n'a pas de titre à elle (un document lu porte le sien) — le nom sous lequel
    la page « Agencements » range sa disposition, la même pour tout ce qu'on y ouvre. `parent` : la route de la page du menu
    d'où on l'ouvre ; son en-tête y ramène (`page_heading`). `access`, `centre`, `panel` : comme pour une page du menu — ce que
    la VUE exige, l'élément ouvert pouvant refuser en plus."""
    _check_bricks(url_name, centre, panel)
    if access not in ACCOUNT_PAGE_ACCESS:
        raise ValueError(f"accès {access!r} inconnu pour {url_name!r} (attendu : {', '.join(ACCOUNT_PAGE_ACCESS)})")
    _OPENED_PAGES[url_name] = {'url_name': url_name, 'label': label, 'access': access, 'icon': icon,
                               'parent': parent, 'centre': tuple(centre), 'panel': tuple(panel)}


def opened_pages() -> list:
    """Les pages hors menus déclarées (copies), dans l'ordre de leur déclaration."""
    return [dict(page) for page in _OPENED_PAGES.values()]


def page_entry(url_name: str) -> dict | None:
    """Ce que déclare la page de route `url_name` : son entrée du menu du compte, sinon sa SURFACE (la médiathèque est
    dans le menu Applications), sinon sa déclaration de page OUVERTE depuis une autre — son nom, son icône, ce que
    contient sa zone centrale."""
    found = account_page_of(url_name) or next((s for s in surfaces() if url_name and s['url_name'] == url_name), None)
    return found or (dict(_OPENED_PAGES[url_name]) if url_name in _OPENED_PAGES else None)


def surfaces(world: str | None = None) -> list:
    """Surfaces déclarées (copies), d'un monde ou de tous, dans l'ordre de leur section."""
    found = [dict(s) for s in _SURFACES.values() if world is None or s['world'] == world]
    return sorted(found, key=lambda s: (s['order'], s['label']))


def has_app_page(app: str) -> bool:
    """La page de `app` est-elle une PAGE D'APP (`common/app_modern_base.html`, ses onglets) ? Toute
    app du catalogue, et une surface qui le déclare (`register_surface(app_page=True)`, 2026-12-16)."""
    return app in APP_CATALOG or bool((_SURFACES.get(app) or {}).get('app_page'))


def surface_for(app: str) -> dict | None:
    """Surface d'une app déclarée hors `APP_CATALOG` — Lab, Studio, Médiathèque —, ou None. Le
    journal et le calendrier y lisent libellé, route et couleur au lieu d'en redéclarer
    (2026-09-28 : sans elle, une passe du Lab apparaissait sans couleur ni route).
    """
    surface = _SURFACES.get(app)
    return dict(surface) if surface else None


def app_media_folders(app_id: str) -> tuple:
    """Dossiers qu'une app montre dans l'explorateur de fichiers : `((sous-dossier, libellé), …)`.

    Une app du CATALOGUE en a par contrat — ceux qu'elle déclare (`media_folders`), sinon
    `DEFAULT_MEDIA_FOLDERS`. Une surface hors catalogue n'en a que si elle les déclare. Vide
    pour une app inconnue. Lue par l'arbre de l'explorateur, par son détecteur de changements
    et par l'autorisation d'accès aux dossiers d'app : une seule déclaration pour les trois.
    """
    entry = APP_CATALOG.get(app_id)
    if entry is not None:
        return tuple(entry.get('media_folders') or DEFAULT_MEDIA_FOLDERS)
    return tuple((_SURFACES.get(app_id) or {}).get('media_folders') or ())


def derive_category(entry) -> str:
    """Catégorie DÉRIVÉE des types déclarés — la déclaration explicite prime, la dérivation
    sert de défaut ET de garde-fou manifeste (une app qui sort du texte = Comprendre ;
    qui prend du texte en entrée, ou qui DÉCLARE ne rien prendre (`entry_form`, `settings_only`,
    2026-12-26) = Créer ; média→média = Transformer). Une app dont l'entrée est FACULTATIVE se range
    par sa déclaration (`category`) : ses types ne disent pas ce qu'elle exige."""
    outs = {str(t).lower() for t in (entry.get('output_types') or ())}
    ins = {str(t).lower() for t in (entry.get('input_types') or ())}
    if outs and outs <= _DOCUMENT_OUTPUTS:
        return 'understand'
    if 'prompt' in ins or (outs and takes_no_input(entry)):
        return 'create'
    return 'transform'


def get_app_groups() -> list:
    """Sections de TOUT ce qui se montre groupé — menu Applications, accueil, `/apps/` : UNE
    lecture, par MONDE, puis par catégorie à l'intérieur d'un monde.

    Rend `[{'id', 'world', 'meta', 'apps': [(nom, entrée), …], 'links': [surface, …]}, …]`,
    dans l'ordre des mondes (`WORLD_SECTIONS`) :
      • le monde MÉDIAS, une section par catégorie (`meta` = la catégorie) : c'est leur découpage ;
      • tout autre monde, UNE section à son nom (`meta` = le monde) : ses apps du catalogue, puis ses
        surfaces hors catalogue (2026-12-28, le Recorder : par catégorie, le menu montrait un second
        « Créer » à côté de « Transversal »).
    Une section vide n'est pas rendue. Le droit et la préférence d'affichage ne sont PAS
    appliqués ici : ils dépendent de l'utilisateur, donc de l'appelant.

    ⚠ Une entrée du catalogue sans monde est rangée en `media` : `APP_CATALOG` est le contrat
    d'une app Médias, et la seule entrée sans monde possible est une app de bac à sable née
    d'un manifeste avant le 2026-10-02 — la laisser tomber du menu serait pire. `app_world()`,
    lui, ne replie pas.
    """
    by_world: dict = {}
    for name, entry in APP_CATALOG.items():
        world = entry.get('world') or 'media'
        cid = entry.get('category') or derive_category(entry)
        by_world.setdefault(world, {}).setdefault(cid, []).append((name, entry))
    groups = []
    for world, section in sorted(WORLD_SECTIONS.items(), key=lambda kv: kv[1]['order']):
        by_category = by_world.get(world) or {}
        ordered = sorted(by_category, key=lambda c: (APP_CATEGORIES.get(c) or {}).get('order', 99))
        if world == 'media':
            for cid in ordered:
                groups.append({'id': cid, 'world': world, 'meta': APP_CATEGORIES.get(cid) or section,
                               'apps': by_category[cid], 'links': []})
        apps = [] if world == 'media' else [app for cid in ordered for app in by_category[cid]]
        links = surfaces(world)
        if apps or links:
            groups.append({'id': world, 'world': world, 'meta': section, 'apps': apps, 'links': links})
    return groups


def app_world(app_id: str) -> str | None:
    """Monde DÉCLARÉ d'une app — `media | data | lab | transverse`, le vocabulaire de
    `manifests/envelope.WORLDS` — ou None si elle n'en déclare pas.

    Chaque app déclare son monde (décision du 2026-09-15, `WAMA_APP_GENERATION_ROUTE.md §10.6`
    point 6.1, marche P1) : dans son entrée d'`APP_CATALOG`, ou — hors catalogue — depuis son
    `ready()` (`register_app_world`, `register_surface`). Il était DÉDUIT du groupe de la matrice
    d'accès : un libellé de navigation renommé déplaçait une app de monde en silence, et
    transcriber, reader et describer sortaient `data`, le converter `transverse`.

    Aucun repli, à dessein : une app sans monde rend None et c'est l'appelant qui le dit — un
    manifeste sans monde est refusé à la validation de l'enveloppe.
    """
    return (APP_CATALOG.get(app_id) or {}).get('world') or _DECLARED_WORLDS.get(app_id)


APP_CATALOG = {

    'anonymizer': {
        'label':       'Anonymizer',
        'category': 'transform',  # cf. APP_CATEGORIES (dérivable de input/output_types)
        'world': 'media',  # monde DÉCLARÉ, jamais déduit — cf. app_world()
        'icon':        'fas fa-user-secret',
        'url_name':    'anonymizer:index',
        'description': 'Floutage automatique de visages et plaques sur images et vidéos ; '
                       'données personnelles occultées dans les documents, leur forme gardée.',
        # Les documents (2026-11-02, domaine `document`) : ceux que la couche texte réécrit en
        # gardant leur forme (`document_text.SUPPORTED_EXTS`), sauf le texte brut — un `.txt` ou un
        # `.md` déposé ici est un DESCRIPTEUR DE LOT (une URL ou un chemin par ligne, `batch_type`).
        'input_extensions': IMAGE_EXTENSIONS + VIDEO_EXTENSIONS + ('.pdf', '.docx'),
        'input_types': ('image', 'video', 'document'),
        'batch_type':  'media_list',  # Type A: one URL/path per line
        'has_batch':   True,
        'has_url_import': True,
        'has_youtube': True,
        'output_types': ('image', 'video', 'document'),
        # La CONSIGNE (ce qu'il faut anonymiser, décrit en texte — le port `prompt` que les modèles
        # à description déclarent) est portée par un RÉGLAGE, `sam3_prompt`, au volet, à la modale
        # et à l'inspecteur : la card d'entrée de l'anonymizer DÉPOSE, elle ne demande pas de
        # consigne (`CARD_DESIGN §11.11` « dépôt » ; relevé de la session de portage, 2026-11-24,
        # `tests_port_fields.GAPS`). Le port reste au Studio.
        'ports_carried_elsewhere': {'prompt': 'réglage sam3_prompt'},
        'conventions': _conv(
            settings_modal_item=True,  # ⚠ modale hand-built (settings_modal.js innerHTML l.287) ;
                                       # params.py existe mais ORPHELIN (aucun consommateur WamaParams)
            tool_api=True,
            model_help=True,     # WamaModelHelp (select YOLO #user_setting_model_to_use, meta catalogue)
            during_preview=True,  # frame floutée COURANTE (~2 s) publiée pendant les vidéos
                                  # (hook on_frame de la boucle de floutage → publish_partial,
                                  # tasks.py 18/08 ; images = une seule frame, pas de pendant)
            # Audit empirique 2026-07-10 :
            eta_individual=True,       # .wama-eta card (_media_card.html:107) + WamaEta.update (process.js:49)
            eta_batch=True,            # data-eta-ids (media_table.html:21)
            eta_queue=True,            # _global_progress.html (content.html:10)
            filemanager_import=True,   # wama:fileimported écouté (right_panel.js:581)
            cross_app_options=True,    # select output_format + apply_inline_conversion (tasks.py:81)
            # Portage 2026-07-11 (suite audit §31) — le PRÉREQUIS le plus profond est tombé :
            status_vocab=True,         # champ `status` PENDING/RUNNING/SUCCESS/FAILURE (migration 0021
                                       # avec conversion des données AVANT drop de `processed` ;
                                       # `processed` survit en property dérivée pour les lecteurs)
            processing_time=True,      # ProcessingTimeMixin + worker (`processing_seconds` au SUCCESS)
                                       # + task_id/error_message ajoutés (FAILURE consigné sur exception)
            layout=True,               # wama-queue-{{ card_layout }} sur #medias
            toast=True,                # 23 alert() → WamaApp.toast typés (5 fichiers JS) ; couleurs
                                       # boutons card alignées (⚙ outline-secondary, ⧉ outline-warning)
            # KO restants : inspector=False (detail FAIT 2026-07-11 + preview OK, mais initFromSchema
            # + _inspector_actions absents — volet droit hand-built right_panel.js) ; modes déclaré
            # APP_MODES:129 mais non câblé ; anti_race partiel (RUNNING posé par le worker + lock
            # cache, pas de begin_processing — pas de vue start par item) ; _new_item_card/
            # _batch_card/_queue_toolbar/_cycle_button absents ; modale hand-built (params.py
            # partiellement orphelin : consommé par le detail adapter désormais).
        ),
    },

    'avatarizer': {
        'label':       'Avatarizer',
        'category': 'create',  # cf. APP_CATEGORIES (dérivable de input/output_types)
        'world': 'media',  # monde DÉCLARÉ, jamais déduit — cf. app_world()
        'icon':        'fas fa-user-circle',
        'url_name':    'avatarizer:index',
        'description': 'Génération de vidéos d\'avatars parlants : une photo animée par IA ou un '
                       'avatar 3D riggé, dont les lèvres suivent la voix.',
        # `.glb` (2026-09-30) : l'avatar 3D du moteur `talkinghead`. GLB seul — un `.gltf` à
        # tampons externes ne se charge pas depuis un fichier unique.
        'input_extensions': AUDIO_EXTENSIONS + IMAGE_EXTENSIONS + ('.glb',),
        # `3d` : la NATURE que porte le port `work_object3d` (l'app apporte les natures, les
        # modèles les rôles — `app_input_ports`). Sans elle, le port 3D hériterait de TOUTES les
        # natures de l'app (repli de `app_input_ports` quand le partage ne trouve rien).
        'input_types': ('audio', 'image', '3d', 'prompt'),  # texte à dire → pipeline TTS→avatar (jeton de RÔLE, arbitrage text 30/08)
        # Corrigé 2026-08-28 (flags mesurés FAUX — le batch unifié `-p "texte" -r avatar.png` /
        # `-i audio.wav` existe depuis parse_unified_batch, et l'URL passe par WAMA_INGEST
        # (source_url, show_url sur la card commune)) :
        'batch_type':  'pipe',   # Type B : lignes structurées (drapeaux -p/-i/-r, BATCH_FORMAT.md)
        'has_batch':   True,
        'has_url_import': True,
        'has_youtube': False,
        'output_types': ('video',),
        'conventions': _conv(
            settings=True,
            # Corrigé 2026-07-10 (grille périmée) : duplicate/batch/clear_all vérifiés présents
            # (btn-duplicate-job, BatchAvatarJob(BatchMixin), btn-clear-all — index.html:337/442/217).
            duplicate=True,
            start_all=True,      # vue start_all + bouton #btn-start-all (audit 2026-07-11)
            clear_all=True,      # vue serveur clear_all (remplace la boucle DELETE client, 2026-07-11)
            download_all=True,   # vue download_all (ZIP) + bouton #btn-download-all (2026-07-11)
            batch=True,
            settings_modal_item=True,
            inspector=True,      # volet contextuel via WamaInspector.initFromSchema (clic card → réglages #N)
                                 # register_app_detail + register_app_preview FAITS 2026-07-11
                                 # (labels params.py, aperçu = avatar_upload) ; reste _inspector_actions
            eta_batch=True,      # wama-eta câblé sur les batchs (index.html:332)
            eta_individual=True, # .wama-eta sur la card (index.html:413) + eta_estimator (views.py:206)
            eta_queue=True,      # _global_progress.html inclus (index.html:319) — N/A périmé (audit 2026-07-10)
            tool_api=True,       # add_to/start/get_status au registre CENTRAL wama/tool_api.py
                                 # (flag False périmé, audit 2026-07-10)
            status_vocab=True,   # SUCCESS/FAILURE (models.py:19)
            during_preview=True, # image COURANTE du rendu 3D (TalkingHead, ~2 s, PartialFrames —
                                 # 2026-10-06) ; MuseTalk, en sous-processus, ne montre rien avant la fin
            model_help=None,     # N/A — MuseTalk fixe (v1.5), aucun select de modèle exposé
            # Passe conservatrice 2026-07-11 (suite audit §31) :
            anti_race=True,      # begin_processing sur start + start_all (verrou + revoke)
            toast=True,          # 21 alert() → WamaApp.toast typés ; ordre boutons card corrigé
                                 # (⚙ avant ↻) + couleurs outline (template + buildCard JS)
            new_item_card=True,  # _new_item_card COMMUNE en tête de file (2026-07-11) : prompt
                                 # (texte à dire) + dropzone audio + galerie avatars via slot
                                 # extra_zone_template. Le pipeline texte→TTS→avatar est REVENU
                                 # dans l'app le 2026-08-28 (validation Fabien), en WORKFLOW
                                 # DÉRIVÉ des entrées (audio prime, sinon texte) — pas un mode ;
                                 # la composition STUDIO synthesizer→avatarizer reste possible.
            # KO restants : _batch_card mère (inline)/_queue_toolbar/_cycle_button/layout/
            # ProcessingTimeMixin absents ; absent d'APP_MODES ; filemanager_import partiel
            # (quick-drop filemanager:filedrop OK, listener wama:fileimported absent).
        ),
    },

    'composer': {
        'label':       'Composer',
        'category': 'create',  # cf. APP_CATEGORIES (dérivable de input/output_types)
        'world': 'media',  # monde DÉCLARÉ, jamais déduit — cf. app_world()
        'icon':        'fas fa-music',
        'url_name':    'composer:index',
        'description': 'Génération de musique et effets sonores par IA.',
        # fichier de prompts (lot) + MÉLODIE de référence — même forme que l'imager
        # (`TEXT + IMAGE`, « fichier de prompts (lot) + image reference »). L'audio est
        # entré dans la card au portage du mode ATTACHE (2026-09-07, `0fb57ca9`) sans que
        # cette déclaration suive : `tests_catalogues.CardEntreeConformiteTest` a relevé
        # l'écart. `input_types` NE bouge PAS — l'audio est une RÉFÉRENCE, pas une nature
        # d'entrée de travail (le composer part d'un prompt).
        'input_extensions': TEXT_EXTENSIONS + AUDIO_EXTENSIONS,
        'input_types': ('prompt',),
        'batch_type':  'pipe',   # Type B: filename|prompt|model|duration
        'has_batch':   True,
        'has_url_import': False,
        'has_youtube': False,
        'output_types': ('wav', 'mp3'),
        'conventions': _conv(
            start=True,  # bouton de cycle commun ▶/⏹/↻ par card (WamaCycleButton, composer/js/index.js:559
                         #   + endpoint composer:start) — l'ancien N/A « auto-start on generate » était
                         #   périmé depuis le portage du bouton de cycle (re-vérifié 2026-08-18)
            during_preview=True,  # aperçu « pendant » activé : le worker publie l'audio via on_audio
                                  #   (composer/tasks.py) → face ?side=during (mécanisme commun)
            settings_modal_item=True,
            inspector=True,      # volet contextuel via WamaInspector.initFromSchema
            model_help=True,     # WamaModelHelp (descriptif sous le select modèle)
            tool_api=True,       # triade ; add_to_composer dérivé de la card depuis le 2026-11-26
                                 # (R250 — compose_music, cité ici jusqu'au 2026-12-15, est retiré)
            batch=True,          # batch unifié _wrap_generation_in_batch + _auto_wrap_orphans (vérifié)
            eta_individual=True,   # .wama-eta par card (_generation_card l.65) — flag périmé corrigé
            eta_batch=True,        # data-eta-ids en-tête de batch (index l.154)
            eta_queue=True,        # barre globale (brique _global_progress + endpoint au contrat, 2026-07-04)
            layout=True,           # Ligne/Mosaïque commun (wama-queue.js + wama-card, 2026-07-03)
            modes=None,          # N/A — plus de mode (switch retiré, type dérivé du modèle)
            filemanager_import=None,     # N/A — app à entrée TEXTE (prompt), pas de médias à recevoir
            # Audit empirique 2026-07-10 :
            cross_app_options=True,    # format/qualité converter inline (output_format_params_for_app, params.py:39)
            new_item_card=True,        # _new_item_card.html en tête de file (index.html:78)
            queue_toolbar=True,        # _queue_toolbar + apply_queue_sort_filter (views.py:101)
            queue_manipulation=True,   # make_queue_manipulation_views (views.py:76)
            anti_race=True,            # begin_processing ×4 (views.py:259/367/464/819)
            cycle_button=True,         # _cycle_button.html (_generation_card.html:96)
            processing_time=True,      # ProcessingTimeMixin + _processing_time.html (card:68)
            status_vocab=True,         # SUCCESS/FAILURE (models.py:18)
            toast=True,                # 4 alert() → WamaApp.toast (2026-07-11) ; couleurs boutons card
                                       # alignées outline + ⚙ visible pendant RUNNING (_generation_card)
        ),
    },

    'converter': {
        'label':       'Converter',
        'category': 'transform',  # cf. APP_CATEGORIES (dérivable de input/output_types)
        'world': 'media',  # monde DÉCLARÉ, jamais déduit — cf. app_world()
        'icon':        'fas fa-exchange-alt',
        'url_name':    'converter:index',
        'description': 'Conversion de formats : image, vidéo, audio, documents, archives, objets 3D.',
        'input_extensions': (IMAGE_EXTENSIONS + VIDEO_EXTENSIONS + AUDIO_EXTENSIONS
                             + DOCUMENT_EXTENSIONS + ARCHIVE_EXTENSIONS + READABLE_OBJECT3D_EXTENSIONS),
        'input_types': ('image', 'video', 'audio', 'document', 'archive', '3d'),
        'batch_type':  'media_list',   # multi-fichiers (par nature) + fichier d'URLs
        'has_batch':   True,
        'has_url_import': True,         # fichier batch d'URLs locales/distantes
        'has_youtube': False,
        'output_types': ('image', 'video', 'audio', 'document', 'archive', '3d'),
        'conventions': _conv(
            batch=True,              # ConversionBatch (multi-fichiers groupé par nature + fichier d'URLs) — 2026-06
            download_all=True,       # vue download_all (ZIP global) + slot toolbar (2026-07-11, §31.5)
            settings_modal_item=True, # Phase 0 (2026-05-16)
            save_profile=True,       # Phase 1 (2026-05-16)
            filemanager_import=True, # quick-action + dispatch wama:fileimported (2026-05-16)
            tool_api=True,           # triade ; add_to_converter dérivé de la card depuis le 2026-11-26 (R250)
            during_preview=True,     # la sortie ffmpeg, écrite sous MEDIA, est lisible PENDANT la
                                     #   conversion (13/08) — audio intégral, vidéo en conteneur
                                     #   streamable webm/mkv/ts (mp4/mov partiel illisible, moov en fin)
            cross_app_options=True,  # Phase 2 CÂBLÉE (18/08) : schéma dérivé de CROSS_APP_OPTIONS
                                     #   (params.py), split options↔cross_app_options (views.update_settings),
                                     #   application inline enhancer (utils/cross_app.py — image
                                     #   upscale/denoise, audio enhance, vidéo enhance de piste audio ;
                                     #   upscale vidéo DIFFÉRÉ, cf. format_router)
            # Porté 2026-07-10 (grille périmée, corrigée) : inspecteur via initFromSchema
            # (détail/chips build_detail, cloneActions item+batch), card « Nouvel élément » en
            # tête de file (import sans passer par le filemanager), ETA individuel/batch/queue
            # câblés (_job_card.html wama-eta, _batch_card.html eta_ids, _global_progress.html).
            inspector=True,
            eta_individual=True,
            eta_batch=True,
            eta_queue=True,
            model_help=None,         # N/A — pas de modèles IA (ffmpeg/pandoc/Pillow)
            # Audit empirique 2026-07-10 :
            layout=True,               # wama-queue-{{ card_layout }} (index.html:381)
            new_item_card=True,        # _new_item_card.html en tête de file (index.html:375)
            queue_toolbar=True,        # _queue_toolbar + apply_queue_sort_filter (views.py:148)
            anti_race=True,            # pattern local atomic+select_for_update (views.py:242/496/667)
            cycle_button=True,         # _cycle_button.html (_job_card.html:49)
            processing_time=True,      # ProcessingTimeMixin + _processing_time.html (_job_card.html:85)
            status_vocab=True,         # migré SUCCESS/FAILURE (migration 0005, 2026-07-11 — pattern reader.0008)
            toast=True,                # 21 alert() → WamaApp.toast (2026-07-11)
            # ⚠ Ce champ portait `False` avec un commentaire disant que la fabrique commune
            # « exige l'architecture batch unifiée que ConversionBatch n'a pas ». C'était vrai à
            # l'écriture et FAUX depuis : la variante FK-DIRECTE de la fabrique a été écrite POUR
            # ce cas, et le converter la consomme (views.py:1148). Le commentaire, lui, a survécu
            # à la solution qu'il appelait — et il aurait fait renoncer le suivant.
            queue_manipulation=True,   # make_queue_manipulation_views_direct (views.py:1148)
            # Non déclaré dans APP_MODES malgré 4 domaines (audit 2026-07-10).
        ),
    },

    'describer': {
        'label':       'Describer',
        'category': 'understand',  # cf. APP_CATEGORIES (dérivable de input/output_types)
        'world': 'media',  # monde DÉCLARÉ, jamais déduit — cf. app_world()
        'icon':        'fas fa-search-plus',
        'url_name':    'describer:index',
        'description': 'Description automatique d\'images, vidéos, fichiers audio et documents par LLM.',
        # `.html`/`.htm` (2026-10-13) : une page web importée par URL est gardée telle quelle
        # (`url_ingest`), et le backend texte la lit déjà (`describer/backends/text_backend.py`) —
        # un `.html` déposé à la main était pourtant refusé.
        'input_extensions': (IMAGE_EXTENSIONS + VIDEO_EXTENSIONS + AUDIO_EXTENSIONS
                             + TEXT_EXTENSIONS + ('.html', '.htm')),
        # `document`, pas `text` (correctif route §10.1, 2026-08-11) : les fichiers texte/PDF
        # que le describer DÉCRIT sont des documents de TRAVAIL — `text` fabriquait un port
        # prompt fantôme et le port travail perdait `document` (les extensions, elles, étaient
        # déjà là). L'ordre = priorité de résolution du nœud studio, préservé de l'historique.
        'input_types': ('image', 'video', 'audio', 'document'),
        'batch_type':  'media_list',  # Type A: one URL/path per line
        'has_batch':   True,
        'has_url_import': True,
        'has_youtube': True,
        'output_types': ('txt',),
        'conventions': _conv(
            settings_modal_item=True,
            export_binding='late',
            export_formats=('txt', 'pdf', 'docx'),  # §6.3 — mesurés sur `_description_card.html`
            tool_api=True,
            during_preview=True,  # texte partiel qui se construit (workers._set_partial →
                                  #   brique publish_partial_text → face ?side=during, 2026-08-13)
            inspector=True,      # volet contextuel via WamaInspector.initFromSchema
            model_help=None,     # N/A — sélection de modèle INTERNE (auto par type de média), aucun select
            layout=True,         # Ligne/Mosaïque commun (toolbar + wama-card, 2026-07-05)
            # Audit empirique 2026-07-10 : ETA 3 niveaux câblés (index.js:633 WamaEta.render ;
            # eta_ids batch views.py:233 ; _global_progress index.html:39) — flags False périmés.
            eta_individual=True,
            eta_batch=True,
            eta_queue=True,
            filemanager_import=True,   # wama:fileimported écouté (index.js:1019)
            new_item_card=True,        # _new_item_card.html en tête de file (index.html:37)
            queue_toolbar=True,        # _queue_toolbar + apply_queue_sort_filter (views.py:242)
            queue_manipulation=True,   # make_queue_manipulation_views (views.py:203)
            anti_race=True,            # begin_processing (views.py:547)
            cycle_button=True,         # _cycle_button.html (_description_card.html:71)
            processing_time=True,      # ProcessingTimeMixin + _processing_time.html (card:56)
            status_vocab=True,         # SUCCESS/FAILURE (models.py:19)
            toast=True,                # WamaApp.toast, 0 alert() réel (index.js:957)
            # Reste audité KO 2026-07-10 : couleurs boutons card (⚙ plein, ⧉ info, 🗑 plein —
            # _description_card.html:61/95/100) ; card v2 chips non propagée.
        ),
    },

    'enhancer': {
        'label':       'Enhancer',
        'category': 'transform',  # cf. APP_CATEGORIES (dérivable de input/output_types)
        'world': 'media',  # monde DÉCLARÉ, jamais déduit — cf. app_world()
        'icon':        'fas fa-magic',
        'url_name':    'enhancer:index',
        # Deux files (image/vidéo et audio), donc quatre dossiers — cf. app_media_folders().
        'media_folders': (('input/media', 'Input (Image/Vidéo)'), ('input/audio', 'Input (Audio)'),
                          ('output/media', 'Output (Image/Vidéo)'),
                          ('output/audio', 'Output (Audio)')),
        'description': 'Agrandissement IA d\'images et de vidéos, débruitage et restauration audio.',
        'input_extensions': IMAGE_EXTENSIONS + VIDEO_EXTENSIONS + AUDIO_EXTENSIONS,
        'input_types': ('image', 'video', 'audio'),
        'batch_type':  'media_list',
        'has_batch':   True,
        'has_url_import': True,
        'has_youtube': False,
        'output_types': ('image', 'video', 'audio'),
        'conventions': _conv(
            settings_modal_item=True,
            tool_api=True,
            during_preview=True,  # frame UPSCALÉE courante (~2 s) pendant les vidéos
                                  # (tasks.py 18/08) ; reste = domaine AUDIO (callback à
                                  # câbler dans audio_enhancer) et image unitaire (une frame)
            inspector=True,      # volet contextuel via WamaInspector.initFromSchema (image/vidéo/audio)
                                 # register_app_detail FAIT 2026-07-11 (enhancer + audio_enhancer,
                                 # labels params.py) ; reste _inspector_actions (avec cloneActions,
                                 # à câbler au port complet de la file)
            modes=True,          # onglets domaine image/vidéo/audio générés (WamaModes.fetch/create)
            model_help=True,     # WamaModelHelp (help_fallback moteurs, cf. enhancer/params.py)
            # Audit empirique 2026-07-10 :
            eta_individual=True,       # WamaEta.render sur card (index.js:314)
            eta_batch=True,            # data-eta-ids entête batch (index.html:379/602)
            eta_queue=True,            # _global_progress.html (index.html:271)
            filemanager_import=True,   # wama:fileimported écouté (index.js:958)
            cross_app_options=True,    # select output_format converter inline (index.html:205)
            status_vocab=True,         # SUCCESS/FAILURE (models.py:15/123)
            # Portage 2026-07-11 (suite audit §31) :
            anti_race=True,            # begin_processing sur start + audio_start (verrou + revoke)
            processing_time=True,      # ProcessingTimeMixin ×2 (migrations 0010/0011 — champ legacy
                                       # processing_time supprimé, doublon sans lecteur) + _processing_time.html
            layout=True,               # wama-queue-{{ card_layout }} sur #enhancer-queue
            toast=True,                # 13 alert() → WamaApp.toast typés ; couleurs boutons alignées
                                       # outline (template + buildCard JS synchronisés)
            # KO restants : _new_item_card, _batch_card mère (hand-built index.html:367),
            # _queue_toolbar, _cycle_button — port complet de la file à faire (PROJECT_STATUS §30/§32).
        ),
    },

    'imager': {
        'label':       'Imager',
        'category': 'create',  # cf. APP_CATEGORIES (dérivable de input/output_types)
        'world': 'media',  # monde DÉCLARÉ, jamais déduit — cf. app_world()
        'icon':        'fas fa-image',
        'url_name':    'imager:index',
        # Entrées et sorties rangées par nature — cf. app_media_folders().
        'media_folders': (('input/prompts', 'Prompts'), ('input/references', 'References'),
                          ('output/image', 'Images'), ('output/video', 'Vidéos')),
        'description': 'Génération d\'images et de vidéos par IA, depuis un texte ou une image.',
        'input_extensions': TEXT_EXTENSIONS + IMAGE_EXTENSIONS,  # fichier de prompts (lot) + image reference
        'input_types': ('prompt', 'image'),  # ⚠ l'ordre EST la priorité de résolution (generic_runner)
        # Batch LIVRÉ le 2026-08-06 (`9922f65`) : GenerationBatch(BatchMixin, ScopedVisibility)
        # + GenerationBatchItem, migration 0013, contrat commun `build_batches_list` — c'est un
        # vrai batch unifié, au même titre que ConversionBatch. Le « to be redesigned » et le
        # `has_batch=False` qui l'accompagnaient sont donc PÉRIMÉS.
        # `media_list` = vocabulaire EXISTANT pour « un item par ligne » (Type A,
        # parse_media_list_batch). Ici les lignes sont des PROMPTS, pas des médias : le nom de
        # la brique commune porte un type de média à tort (cf. règle de vocabulaire), mais on
        # réutilise la valeur en place plutôt que d'en inventer une.
        'batch_type':  'media_list',
        'has_batch':   True,
        'has_url_import': False,
        'has_youtube': False,
        'output_types': ('image', 'video'),
        'conventions': _conv(
            # Corrigé 2026-07-10 : settings/duplicate/start_all/drag_drop vérifiés présents.
            # `batch` était laissé à False dans l'attente d'un arbitrage sur `parent_generation`
            # (self-FK) : TRANCHÉ PAR LE CODE le 2026-08-06 — `9922f65` a livré un vrai batch
            # unifié (GenerationBatch/GenerationBatchItem) et le self-FK, qui n'avait JAMAIS
            # servi (0 batch en base), est remplacé.
            settings=True,
            duplicate=True,
            start_all=True,
            drag_drop=True,
            batch=True,
            tool_api=True,
            settings_modal_item=True,  # modales par-item, GÉNÉRÉES par WamaParams depuis params.py
                                       # (`f37b705`) — le « hand-built / params.py ORPHELIN »
                                       # noté ici était périmé.
            modes=True,        # barres de mode image/vidéo générées (WamaModes)
            model_help=True,   # WamaModelHelp (descriptif sous les selects modèle image/vidéo)
            # Audit empirique 2026-07-10 :
            eta_individual=True,       # .wama-eta (index.html:526/889) + WamaEta.render (index.js:1267)
            eta_queue=True,            # _global_progress.html (index.html:482)
            cross_app_options=True,    # output_format/quality (models.py:307) + apply_inline_conversion (tasks.py:284)
            status_vocab=True,         # PENDING/RUNNING/SUCCESS/FAILURE (models.py:165)
            during_preview=True,       # image APPROCHÉE des latents à chaque pas (~2 s), sans VAE
                                       # (`latent_preview`, 2026-10-06) — images ET vidéos (la
                                       # dernière image des latents)
            # Passe conservatrice 2026-07-11 (suite audit §31) :
            anti_race=True,            # begin_processing par la fabrique item_views (verrou + revoke)
            toast=True,                # showNotification délègue à WamaApp.toast (doublon Bootstrap
                                       # retiré) + 3 alert() purgés
            # KO restants : inspector=False — detail FAIT (register_app_detail, labels params.py)
            # mais preview VOLONTAIREMENT différé (`generated_images` = JSON multi-images, choix de
            # design au port complet) + initFromSchema/_inspector_actions absents ;
            # filemanager_import partiel (data-wama-app sans listener) ; double markup card
            # image/vidéo (index.html:533 vs 896) ; layout NON posé (cards Bootstrap larges,
            # rendu mosaïque incertain — décision différée) ; _new_item_card/_queue_toolbar/
            # _cycle_button/ProcessingTimeMixin absents.
        ),
    },

    'reader': {
        'label':       'Reader (OCR)',
        'category': 'understand',  # cf. APP_CATEGORIES (dérivable de input/output_types)
        'world': 'media',  # monde DÉCLARÉ, jamais déduit — cf. app_world()
        'icon':        'fas fa-book-open',
        'url_name':    'reader:index',
        'description': 'Extraction de texte par OCR — le moteur vient du catalogue, selon la tâche.',
        'input_extensions': OCR_INPUT_EXTENSIONS,
        'input_types': ('document', 'image'),
        'batch_type':  'media_list',
        'has_batch':   True,
        'has_url_import': False,
        'has_youtube': False,
        'output_types': ('txt', 'markdown'),
        'conventions': _conv(
            settings_modal_item=True,
            export_binding='late',
            export_formats=('txt', 'md', 'pdf', 'docx', 'json', 'musicxml', 'mid', 'abc'),  # §6.3 — `json` n'est offert que si `item.raw_result`, `musicxml`/`mid`/`abc` qu'à une partition lue (2026-11-08 ; son PDF est sa GRAVURE, 2026-12-02) — déclaré dans `reader/apps.py` (`register_export_missing`)
            tool_api=True,
            inspector=True,      # volet contextuel via WamaInspector.initFromSchema
            model_help=True,     # WamaModelHelp (help_fallback moteurs OCR, cf. reader/params.py)
            during_preview=True,  # texte OCR qui se CONSTRUIT page à page (on_partial des 3
                                  # backends → publish_partial_text, tasks._read 18/08) + brut
                                  # affiché pendant la mise en forme LLM (98 %)
            # ETA vérifié 2026-07-10 (grille de conformité périmée, corrigée) : individuel
            # (_item_card.html wama-eta), batch (_batch_card.html eta_ids) et queue
            # (_global_progress.html) tous câblés.
            eta_individual=True,
            eta_batch=True,
            eta_queue=True,
            # Audit empirique 2026-07-10 :
            layout=True,               # wama-queue-{{ card_layout }} (index.html:181) — flag False périmé
            filemanager_import=True,   # wama:fileimported écouté (reader.js:764)
            new_item_card=True,        # _new_item_card.html en tête de file (index.html:171)
            queue_toolbar=True,        # _queue_toolbar + apply_queue_sort_filter (views.py:156)
            queue_manipulation=True,   # make_queue_manipulation_views (views.py:632)
            anti_race=True,            # begin_processing + stop_instance (views.py:264/248)
            cycle_button=True,         # _cycle_button.html (_item_card.html:55)
            processing_time=True,      # ProcessingTimeMixin + _processing_time.html (card:43)
            status_vocab=True,         # SUCCESS/FAILURE (models.py:12, migration 0008)
            # PILOTE card v2 : _card_chips.html + chips_for() (_item_card.html:33, views.py:125).
            toast=True,                # 2 alert() → WamaApp.toast (2026-07-11)
        ),
    },

    'synthesizer': {
        'label':       'Synthesizer',
        'category': 'create',  # cf. APP_CATEGORIES (dérivable de input/output_types)
        'world': 'media',  # monde DÉCLARÉ, jamais déduit — cf. app_world()
        'icon':        'fas fa-microphone',
        'url_name':    'synthesizer:index',
        'description': 'Synthèse vocale : un texte dit par une voix de synthèse ou clonée.',
        'input_extensions': TEXT_EXTENSIONS,
        'input_types': ('prompt',),
        'batch_type':  'pipe',   # Type B: filename|text|voice|speed
        'has_batch':   True,
        # Card v4 (2026-09-30, décision de Fabien) : un fichier texte déposé est un FICHIER DE
        # TRAVAIL, lu en entier — l'un ou l'autre avec le texte saisi. Depuis le 2026-11-26 les deux
        # entrent par le port de CONTENU `work_text` que déclarent ses moteurs et son domaine : le
        # port propre `work_file` (`app_own_input_ports`) lui cède, la capacité reste dite (À propos).
        # Le lot reste (onglet Lot, et détection sur la tuile de travail). La voix de référence est
        # portée par le réglage `voice_preset`, pas par un onglet (`app_ports_carried_elsewhere`).
        'has_text_file_input': True,
        'ports_carried_elsewhere': {'reference_voice': 'réglage voice_preset'},
        'has_url_import': False,
        'has_youtube': False,
        'output_types': ('mp3', 'wav'),
        # « Écouter » (2026-12-01, décision de Fabien, `CARD_DESIGN §11.8` exigence 6) : le résultat
        # EN DIRECT de la card d'entrée — sa route `instant` dit le texte en FLUX ; un résultat
        # SONORE (`output_types`) se demande au geste, pas à la frappe. Remplace l'aperçu de voix.
        'instant_preview': True,
        'conventions': _conv(
            start=True,  # bouton de cycle commun ▶/⏹/↻ par card (clics délégués, synthesizer/js/index.js:13
                         #   + endpoint synthesizer:start) — l'ancien N/A datait d'avant le portage du
                         #   bouton de cycle (re-vérifié 2026-08-18)
            settings_modal_item=True,  # ⚠ modale = HTML hand-built (index.html:472), params.py existe
                                       # mais ponte seulement les dom_id — à migrer vers WamaParams.render
            tool_api=True,
            inspector=True,      # volet contextuel via WamaInspector.initFromSchema (volet = zone compose, à séparer)
                                 # register_app_detail FAIT 2026-07-11 (labels params.py) +
                                 # data-preview-url posé sur la card ; reste _inspector_actions
            model_help=True,     # WamaModelHelp auto-câblé sur le select GÉNÉRÉ #tts_model (help_source, 2026-10-11)
            # Audit empirique 2026-07-10 :
            eta_individual=True,       # .wama-eta card (_synthesis_card.html:57) + eta_estimator (views.py:623)
            eta_batch=True,            # data-eta-ids entête batch (index.html:346)
            eta_queue=True,            # _global_progress.html (index.html:311)
            filemanager_import=True,   # wama:fileimported écouté (index.js:1401)
            cross_app_options=True,    # output_format_params_for_app (params.py:48)
            cycle_button=True,         # _cycle_button.html (_synthesis_card.html:76)
            status_vocab=True,         # SUCCESS/FAILURE (models.py:20/150)
            modes=None,                # N/A depuis le 2026-08-30 — les modes normal/realtime (identiques,
                                       # jamais câblés) sont PARTIS d'APP_MODES : pas de mode temps réel
                                       # (tranché Fabien ×2 : 25/07 et 30/08), la modalité vit dans la
                                       # card via la preview (CARD_DESIGN §11.8.6)
            # Portage 2026-07-11 (suite audit §31) :
            anti_race=True,            # begin_processing sur start (verrou + revoke + reset audio_output)
            processing_time=True,      # ProcessingTimeMixin (migration 0013) + _processing_time.html + worker
            layout=True,               # wama-queue-{{ card_layout }} sur #synthesisQueue
            toast=True,                # 42 alert() (JS + template) → WamaApp.toast typés ; couleurs
                                       # boutons card alignées outline
            during_preview=True,       # audio qui GRANDIT segment par segment (workers._during_preview →
                                       #   publish_partial + pics → face ?side=during, 2026-09-28)
            # KO restants : modales hand-built (params.py ne ponte que les dom_id — P1 BLOCKER),
            # _new_item_card/_batch_card/_queue_toolbar — port complet de la file à faire.
        ),
    },

    'transcriber': {
        'label':       'Transcriber',
        'category': 'understand',  # cf. APP_CATEGORIES (dérivable de input/output_types)
        'world': 'media',  # monde DÉCLARÉ, jamais déduit — cf. app_world()
        'icon':        'fas fa-file-alt',
        'url_name':    'transcriber:index',
        'description': 'Transcription audio/vidéo en texte, locuteurs compris, avec page de correction.',
        'input_extensions': AUDIO_EXTENSIONS + VIDEO_EXTENSIONS,
        'input_types': ('audio', 'video'),
        'batch_type':  'media_list',
        'has_batch':   True,
        'has_url_import': True,
        'has_youtube': True,
        # Évaluation contre une transcription de référence (2026-09-23, INPUT_MODEL_MATCHING §6.7) :
        # va avec `register_evaluation` dans `transcriber/apps.py` — un test refuse l'un sans l'autre.
        'has_reference_result': True,
        # Reprise d'une transcription faite ailleurs (port `work_result`) : `import_result` de la
        # même déclaration — elle tient lieu de transcription et se compare comme un modèle.
        'has_result_import': True,
        # Capture EN DIRECT (Speak) — le port `live` de la card d'entrée (2026-09-28,
        # CARD_DESIGN §11.11 D) : une DÉCLARATION, lue par la card v3 et la card v4, au lieu du
        # littéral `show_live` que seule la page du transcriber posait.
        'has_live_input': True,
        # Card v4 (2026-09-30) : les deux ports du RÉSULTAT portent sur un élément EXISTANT — leur
        # geste est le menu « … » de la card créée ; la card d'entrée, qui crée au dépôt de
        # l'audio, ne les montre pas (onglets morts). Ils restent au Studio.
        'ports_carried_elsewhere': {'work_result': 'menu « … » de la card',
                                    'reference_result': 'menu « … » de la card'},
        'output_types': ('txt', 'srt', 'vtt', 'json'),
        'conventions': _conv(
            settings_modal_item=True,
            export_binding='late',
            export_formats=('txt', 'srt', 'vtt', 'pdf', 'docx'),  # §6.3 — ⚠ diffère d'`output_types` ('txt','srt','vtt','json') : ce sont deux choses
            tool_api=True,
            during_preview=True,  # texte partiel qui se construit (workers._set_partial_text →
                                  #   brique publish_partial_text → face ?side=during, 2026-08-13)
            inspector=True,   # référence : volet contextuel card/batch/file ET modale item/batch
                              # GÉNÉRÉS depuis le schéma unique (transcriber/params.py + WamaParams)
            modes=None,       # N/A — Speak (temps réel) = PORT de la card (`has_live_input`
                              # ci-dessus, ex-`show_live`), PAS un switch WamaModes (design card-centric
                              # intentionnel, cf. transcriber/index.html:321,352). La clause « à
                              # repasser à True si realtime devient un mode » est MORTE le
                              # 2026-08-30 : Fabien a retranché — pas de mode temps réel, la
                              # session live passe par la preview during (CARD_DESIGN §11.8.6).
            layout=True,      # ligne / mosaïque
            model_help=True,  # WamaModelHelp : méta du catalogue sur le domaine du select (help_source, F4b ⑦)
            # Audit empirique 2026-07-10 : ETA 3 niveaux câblés (WamaEta.render index.js:279 ;
            # eta_ids batch views.py:141 → _batch_card data-eta-ids ; _global_progress.html:183).
            eta_individual=True,
            eta_batch=True,
            eta_queue=True,
            filemanager_import=True,   # wama:fileimported écouté (index.js:1430)
            new_item_card=True,        # _new_item_card.html en tête de file (index.html:164)
            queue_toolbar=True,        # _queue_toolbar + apply_queue_sort_filter (views.py:152)
            queue_manipulation=True,   # make_queue_manipulation_views (views.py:68)
            anti_race=True,            # begin_processing (views.py:433, start_all, batch)
            cycle_button=True,         # _cycle_button.html (_transcript_card.html:91)
            processing_time=True,      # ProcessingTimeMixin + _card_progress elapsed (card:66)
            status_vocab=True,         # SUCCESS/FAILURE (models.py:28)
            toast=True,                # 0 alert() (edit.js purgé 2026-07-11 ; confirm() conservé = décision user)
        ),
    },
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# Re-export CONVERTER_OUTPUT_FORMATS for convenience
try:
    from wama.converter.utils.format_router import CONVERTER_OUTPUT_FORMATS
except ImportError:
    CONVERTER_OUTPUT_FORMATS = {}


def takes_no_input(entry) -> bool:
    """L'entrée de catalogue DÉCLARE-t-elle n'avoir aucune entrée (`input_types` vide — une app à
    réglages seuls, `entry_form`) ? Non déclaré n'est pas vide : on n'en sait rien."""
    declared = (entry or {}).get('input_types')
    return declared is not None and not declared


def accepts_file(app_name: str, filename: str) -> bool:
    """Le serveur prend-il ce fichier pour cette app ? — les extensions DÉCLARÉES
    (`input_extensions`), celles que la zone de dépôt propose déjà (`file_accept`).

    Ajouté le 2026-09-26 : le contrat générique `tests_import_contract` a trouvé trois vues
    d'upload qui acceptaient un `.xyz` (transcriber, describer créaient l'élément ; le reader
    répondait 200 vide). Une app sans liste déclarée n'est pas filtrée — sauf celle qui DÉCLARE
    n'avoir aucune entrée (`input_types` vide, 2026-12-26) : elle ne prend aucun fichier."""
    import os
    entry = APP_CATALOG.get(app_name) or {}
    declared = entry.get('input_extensions') or ()
    if not declared:
        return not takes_no_input(entry)
    wanted = {e.lower() if e.startswith('.') else f'.{e.lower()}' for e in declared}
    return os.path.splitext(filename or '')[1].lower() in wanted


def declared_extensions(app_name: str) -> list:
    """Les extensions que l'app DÉCLARE (`input_extensions`), sans point et triées — la forme que
    lit `FileExtensionValidator`. Le champ du fichier de TRAVAIL d'une app juge ainsi ce que le
    dépôt juge (`accepts_file`) ; 2026-12-16 : le synthesizer et le describer en écrivaient une
    copie, celle du describer plus étroite que sa déclaration."""
    declared = (APP_CATALOG.get(app_name) or {}).get('input_extensions') or ()
    return sorted({e.lower().lstrip('.') for e in declared})


def extensions_by_nature(app_name: str) -> list:
    """Les extensions DÉCLARÉES d'une app rangées par NATURE (`category_of_path`), dans l'ordre de
    `MEDIA_CATEGORIES` : `[{nature, label, extensions}]`, extensions sans le point, dans l'ordre de
    la déclaration. Pour la page des applications (2026-12-16) : son gabarit rangeait chaque
    extension dans sa nature par des listes écrites à la main — `.avif`, `.mpeg`, `.aiff`, `.html`…
    n'y apparaissaient pas, et « Texte / Documents » recopiait les formats d'un lot."""
    groups = {}
    for ext in (APP_CATALOG.get(app_name) or {}).get('input_extensions') or ():
        bare = ext.lower().lstrip('.')
        groups.setdefault(category_of_path('x.' + bare), []).append(bare)
    return [{'nature': n, 'label': MEDIA_CATEGORY_LABELS.get(n, n),
             'extensions': list(dict.fromkeys(groups[n]))}
            for n in (*MEDIA_CATEGORIES, *sorted(set(groups) - set(MEDIA_CATEGORIES))) if n in groups]


#: Natures qu'un navigateur filtre par famille MIME — utilisées seulement quand l'app ne
#: déclare aucune extension de la nature (repli ci-dessous).
_MIME_FAMILIES = {'image': 'image/*', 'video': 'video/*', 'audio': 'audio/*'}


def port_accept(app_name: str, types) -> str:
    """L'attribut `accept` d'un PORT d'entrée — ce que la tuile Importer propose.

    Source : ce que l'app DÉCLARE (`input_extensions`), restreint aux natures du port — la
    même liste que le serveur vérifie (`accepts_file`) : la card ne propose rien que l'upload
    refuserait. C'était la règle du générateur (`templates_gen.render_index`, 2026-08-30),
    extraite ici le 2026-09-29 pour que la card v4 et le générateur la partagent.

    Repli PAR NATURE quand l'app n'en déclare aucune extension — cas des ports de RÉFÉRENCE
    (la mélodie du composer est de l'audio, son `input_extensions` n'a que du texte) : famille
    MIME pour image/vidéo/audio, extensions du registre (`media_extensions`) pour les autres.
    Avant cette fonction, `document`, `archive`… y étaient simplement PERDUS (le port du
    reader, `document` + `image`, rendait `image/*` : sa card v4 aurait refusé les PDF).
    Aucune nature connue ⇒ `*/*`.
    """
    declared = (APP_CATALOG.get(app_name) or {}).get('input_extensions') or ()
    return accept_for_types(declared, types)


def accept_for_types(declared, types) -> str:
    """Le cœur de `port_accept`, sur une liste d'extensions DONNÉE — pour le générateur, qui
    lit la déclaration d'un MANIFESTE (une app pas encore au catalogue n'a pas d'entrée ici)."""
    by_nature = media_extensions()
    dotted = [e.lower() if e.startswith('.') else f'.{e.lower()}' for e in (declared or ())]
    parts = []
    for t in (t for t in (types or []) if t):
        own = [e for e in dotted if category_of_path('x' + e) == t]
        if own:
            parts.extend(own)
        elif t in _MIME_FAMILIES:
            parts.append(_MIME_FAMILIES[t])
        else:
            parts.extend('.' + e for e in by_nature.get(t) or [])
    return ','.join(dict.fromkeys(parts)) or '*/*'


def port_takes(app_name: str, types, filename: str) -> bool:
    """Le serveur prend-il ce fichier par ce PORT ? — la liste même que la card propose
    (`port_accept`), lue côté serveur : une extension citée, ou la famille MIME de sa nature.

    Ajouté le 2026-11-02 pour l'outil de création d'une app née d'un manifeste
    (`tool_api._card_creator`, ex-`_born_creator`), qui filtrait par les extensions de l'APP (`accepts_file`) : un port
    de référence d'une nature que l'app ne déclare pas (la mélodie du composer) aurait refusé ce
    que la card offre."""
    import os
    accept = port_accept(app_name, types)
    if accept == '*/*':
        return True
    ext = os.path.splitext(filename or '')[1].lower()
    family = _MIME_FAMILIES.get(category_of_path(filename))
    return any(part in (ext, family) for part in accept.split(',') if part)


def get_app_extensions_for_filemanager() -> dict:
    """
    Returns a dict suitable for FileManager JS APP_EXTENSIONS:
        { 'reader': ['pdf', 'jpg', ...], 'transcriber': [...], ... }

    Extensions are returned without leading dot, lowercased.
    """
    return {
        app_name: sorted({ext.lstrip('.') for ext in spec['input_extensions']})
        for app_name, spec in APP_CATALOG.items()
    }



# ─── Couleurs d'IDENTITÉ dérivées par catégorie (CARD_DESIGN §9 — validé 2026-07-05) ─────────
# UNE teinte (hue HSL) par catégorie ; la nuance de chaque app est DÉRIVÉE de son rang
# alphabétique dans la catégorie (luminosité étagée 46→66 % : distinguable, daltonisme-friendly,
# contraste OK sur #212529). Identité ≠ état : ces couleurs ne vont JAMAIS sur les barres de
# progression, badges de statut ou boutons d'action. Override : poser 'color' sur l'entrée.
_CATEGORY_HUES = {
    'understand': 200,  # cyan-bleu (analyse)
    'create': 282,      # violet (génération)
    'transform': 160,   # vert-teal (traitement)
}
#: Teinte de repli : celle du monde `transverse` (gris-bleu).
_FALLBACK_HUE = WORLD_SECTIONS['transverse']['hue']


def world_color(world: str) -> str:
    """Couleur de RÉFÉRENCE d'un monde — celle d'une surface hors catalogue sans couleur
    déclarée, et d'une source que rien n'identifie (gris-bleu du monde `transverse`)."""
    from wama.common.theme_mirror import hsl_hex
    return hsl_hex((WORLD_SECTIONS.get(world) or {}).get('hue', _FALLBACK_HUE), 70, 55)


def _assign_derived_colors():
    from wama.common.theme_mirror import hsl_hex
    groups = {}
    for _name, _spec in APP_CATALOG.items():
        _cid = _spec.get('category') or derive_category(_spec)
        groups.setdefault(_cid, []).append(_name)
    for _cid, _names in groups.items():
        hue = _CATEGORY_HUES.get(_cid, _FALLBACK_HUE)
        n = len(_names)
        for i, _name in enumerate(sorted(_names)):
            if 'color' in APP_CATALOG[_name]:
                continue  # override déclaré : on respecte
            light = 46 + (20.0 * i / max(n - 1, 1))
            APP_CATALOG[_name]['color'] = hsl_hex(hue, 65, light)


_assign_derived_colors()


# ── Conformité MESURÉE (check_app_conformity) ────────────────────────────────────
# Le rapport JSON produit par `manage.py check_app_conformity` (analyse statique du
# code réel, cf. common/services/conformity_checker.py) ÉCRASE les booléens déclarés
# de `_conv(...)` — les valeurs saisies à la main ne servent plus que de repli pour
# les critères non mesurés. Cache par mtime (pas de re-parse à chaque requête).
_CONFORMITY_REPORT = {'mtime': None, 'data': None}


def _conformity_report() -> dict | None:
    """Le rapport mesuré (`logs/conformity_report.json`), relu seulement quand il a changé —
    None sans rapport lisible. Lu par `_measured_conformity` (par app) et `measured_adoption`
    (par mécanisme)."""
    import json as _json
    from pathlib import Path as _Path
    try:
        from django.conf import settings as _settings
        path = _Path(_settings.BASE_DIR) / 'logs' / 'conformity_report.json'
        mtime = path.stat().st_mtime
    except Exception:
        return None
    if _CONFORMITY_REPORT['mtime'] != mtime:
        try:
            _CONFORMITY_REPORT['data'] = _json.loads(path.read_text(encoding='utf-8'))
            _CONFORMITY_REPORT['mtime'] = mtime
        except Exception:
            return None
    return _CONFORMITY_REPORT['data'] or {}


def measured_adoption(mechanism: str) -> dict:
    """Ce que la grille MESURÉE dit d'un mécanisme : les critères qui le vérifient
    (`Criterion.mechanism`) et, par app notée, l'état de ses critères — True s'ils sont tous
    verts, 'partial' si une partie l'est, False sinon (non applicable : l'app n'est pas citée).

    `{'criteria': [clés], 'apps': {app: état}, 'measured_at': date}` — `criteria` vide quand
    aucun critère ne le vérifie (`mecanismes_scan.mechanisms_without_criterion`) : c'est alors à
    DIRE, pas à taire. Les jumelles bac à sable sont hors de la photo globale, comme sur `/apps/`."""
    data = _conformity_report()
    if data is None:
        return {'criteria': [], 'apps': {}, 'measured_at': None}
    criteria = sorted(key for key, info in (data.get('criteria') or {}).items()
                      if (info or {}).get('mechanism') == mechanism)
    apps = {}
    for app, measure in sorted((data.get('apps') or {}).items()):
        conv = (measure or {}).get('conv') or {}
        states = [conv[key] for key in criteria if conv.get(key) is not None]
        if not states:
            continue
        apps[app] = combined_state(states)
    return {'criteria': criteria, 'apps': apps, 'measured_at': data.get('generated_at')}


def combined_state(states) -> object:
    """Plusieurs états mesurés en un : True s'ils sont tous verts, 'partial' si une partie l'est,
    False sinon — la règle de `measured_adoption`, reprise par une brique de page que plusieurs
    mécanismes montent (`UIBrick.adoption`)."""
    states = list(states)
    return (True if all(s is True for s in states)
            else 'partial' if any(s in (True, 'partial') for s in states) else False)


def _measured_conformity(app_name: str) -> tuple[dict, str | None]:
    """(valeurs mesurées {clé: True|'partial'|False|None}, date du rapport) — ({}, None) sans
    rapport. `None` = non applicable à la mesure, ou clé couverte par ses critères (ci-dessous)."""
    data = _conformity_report()
    if data is None:
        return {}, None
    # Une jumelle se lit dans `sandbox_apps` (hors photo globale, 2026-09-29).
    app = data.get('apps', {}).get(app_name) or data.get('sandbox_apps', {}).get(app_name) or {}
    if not app:
        return {}, data.get('generated_at')
    measured = dict(app.get('conv', {}))
    # Ce que la mesure dit SANS l'écrire dans `conv` (2026-10-16 — trois apps affichées sous
    # 100 % sur `/apps/` alors que la grille les mesurait à 100 %) :
    #  • un critère NON APPLICABLE n'entre pas dans `conv` (`run_checks`) — le booléen déclaré
    #    homonyme survivait donc à la mesure (`recursive_import=False` chez composer et imager,
    #    mesurés « card en mode ATTACHE ») ;
    #  • une clé déclarée qui est le MÉCANISME de critères mesurés (`inspector` →
    #    `init_from_schema`, `inspector_actions`) est déjà jugée par eux — la compter en plus,
    #    c'était laisser un `False` écrit en juillet contredire trois critères verts.
    # Les deux deviennent « non applicable » au déclaré : c'est le RÉEL qui parle.
    #  • une clé déclarée qu'un critère dit COUVRIR (`covers`, même date : `download_wiring` →
    #    `download_btn`, `output_settings` → `cross_app_options`…) est mesurée sous son nom.
    for key, info in (data.get('criteria') or {}).items():
        measured.setdefault(key, None)
        mechanism = (info or {}).get('mechanism')
        if mechanism and mechanism not in (data.get('criteria') or {}):
            measured.setdefault(mechanism, None)
        for covered in (info or {}).get('covers') or ():
            measured.setdefault(covered, None)
    return measured, data.get('generated_at')


def sandbox_conformity(report: dict) -> dict:
    """Mesure des jumelles bac à sable, chacune avec l'écart à SA source (`report['apps']`).

    `{jumelle: {…mesure run_checks…, 'generated_from', 'source_pct', 'gap'}}` — `gap` en points
    (jumelle − source) ; `None` quand la source n'est pas au rapport."""
    from wama.common.services.conformity_checker import run_checks
    twins = sorted(k for k, v in APP_CATALOG.items() if (v or {}).get('sandbox'))
    measured = run_checks(twins)['apps'] if twins else {}
    for name, data in measured.items():
        source = (APP_CATALOG.get(name) or {}).get('generated_from', '')
        source_pct = (report.get('apps', {}).get(source) or {}).get('pct')
        data.update({'generated_from': source, 'source_pct': source_pct,
                     'gap': (data['pct'] - source_pct) if source_pct is not None else None})
    return measured


def measure_and_write_conformity() -> dict:
    """Mesure les 10 apps (conformity_checker.run_checks) et ÉCRIT le rapport JSON.

    Domicile UNIQUE de la mesure-écriture — consommé par la commande
    `check_app_conformity` (CLI/skill /conformite) ET par le bouton « Re-mesurer »
    de la page /apps/ (2026-08-04). Le cache mtime de `_measured_conformity` voit
    le nouveau fichier au prochain accès (pas d'invalidation à faire ici).
    """
    import json as _json
    from datetime import datetime, timezone
    from pathlib import Path as _Path
    from django.conf import settings as _settings
    from wama.common.services.conformity_checker import run_checks

    # Les jumelles bac à sable restent HORS de la photo globale (`apps`) : leur registre est
    # jetable, un total qui bouge parce qu'on crée une jumelle n'est plus une mesure. Elles sont
    # NOTÉES à part (`sandbox_apps`, 2026-09-29), avec leur ÉCART à la source — la décision du
    # 2026-09-26 (`WAMA_VERIFICATION §1bis` : « maintenant pour la mesure, jamais pour la photo
    # globale ») ; la cible est un invariant : écart explicable, nul pour une jumelle fraîche.
    from wama.common.sandbox import non_sandbox_apps
    report = run_checks(non_sandbox_apps(APP_CATALOG))
    report['sandbox_apps'] = sandbox_conformity(report)
    report['generated_at'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
    path = _Path(_settings.BASE_DIR) / 'logs' / 'conformity_report.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    return report


def get_conformity_summary() -> dict:
    """
    Returns per-app conformity score:
        { 'reader': {'score': 10, 'total': 10, 'pct': 100, 'issues': [], 'measured': True}, ... }
    Les critères MESURÉS (rapport check_app_conformity) priment sur les déclarés ;
    'partial' compte pour 0.5 et apparaît dans issues avec le suffixe « (partiel) ».
    """
    summary = {}
    for app_name, spec in APP_CATALOG.items():
        # Une jumelle bac à sable est NOTÉE depuis le 2026-09-29, marquée `sandbox` avec son
        # écart à la source (complété après la boucle) : aucun total ne l'additionne.
        conv = dict(spec.get('conventions', {}))
        measured, measured_at = _measured_conformity(app_name)
        conv.update(measured)  # le réel écrase le déclaré
        issues = []
        total = 0
        ok = 0.0
        for key, val in conv.items():
            if val is None:
                continue  # N/A
            if val == 'partial':
                total += 1
                ok += 0.5
                issues.append(f"{key} (partiel)")
                continue
            if not isinstance(val, bool):
                continue  # taxonomie (ex. export_binding 'early'/'late') — pas un critère notable
            total += 1
            if val:
                ok += 1
            else:
                issues.append(key)
        pct = int(ok / total * 100) if total > 0 else 100
        summary[app_name] = {
            'score': int(ok),
            'total': total,
            'pct':   pct,
            'issues': issues,
            'measured': bool(measured),
            'measured_at': measured_at,
        }
    for app_name, spec in APP_CATALOG.items():
        if (spec or {}).get('sandbox') and app_name in summary:
            source = spec.get('generated_from', '')
            source_pct = (summary.get(source) or {}).get('pct')
            summary[app_name].update({
                'sandbox': True, 'generated_from': source, 'source_pct': source_pct,
                'gap': (summary[app_name]['pct'] - source_pct) if source_pct is not None else None,
            })
    return summary


# ── Descriptions longues (inspecteur volet droit `/apps/`, onglet « À propos ») ─────────────────
# DÉRIVÉES des déclarations « À propos » (`common/app_about.py`, 2026-11-02) : le résumé de ce que
# fait l'app, sans aucun nom de modèle. Elles vivaient ici en prose (`_DESCRIPTION_LONG`) et
# nommaient des modèles qui avaient changé ; les moteurs actuels se DÉRIVENT désormais du catalogue
# (`app_about.engines`). Fusionnées à l'import, AVANT les jumelles (le clone les emporte).
from wama.common.app_about import ABOUT as _ABOUT  # noqa: E402

for _app_id, _declared in _ABOUT.items():
    if _app_id in APP_CATALOG and _declared.get('summary'):
        APP_CATALOG[_app_id]['description_long'] = _declared['summary']


# ── Bac à sable (route §10.3 marche S) : entrées APP_CATALOG des jumelles ────────────────
# APRÈS la fusion des descriptions longues (le clone les emporte). Badge « BAC À SABLE »,
# marqueurs sandbox/generated_from ; EXCLUES de la grille (cf. measure_and_write_conformity).
try:
    from wama.common.sandbox import born_apps, inject_sandbox_catalog
    inject_sandbox_catalog(APP_CATALOG)
    # App créée DE ZÉRO depuis un manifeste (2026-10-01) : son entrée n'a pas de `conventions`
    # (une jumelle les hérite de sa source). Le contrat d'entrée les exige ; une app qui NAÎT n'a
    # rien de déclaré ni de mesuré → le défaut de `_conv()`, posé ICI où `_conv` vit — stocké au
    # registre JSON, ses tuples deviendraient des listes (`AppCatalogConformiteTest`). Ce qu'est
    # une app née, `sandbox.born_apps` le dit (2026-11-06 : le prédicat était réécrit ici).
    for _app_id in born_apps(APP_CATALOG):
        APP_CATALOG[_app_id].setdefault('conventions', _conv())
except Exception:
    pass
