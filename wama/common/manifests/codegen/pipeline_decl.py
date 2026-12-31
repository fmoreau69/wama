"""
Le PIPELINE déclaré d'une app, tel que les GÉNÉRATEURS le lisent (2026-10-05, session Writer).

Décision n°11 (`WAMA_APP_GENERATION_ROUTE.md §10.6`) : une app à plusieurs process les déclare
comme le composer — chaque process un `FunctionSpec binding: app`, le registre un manifeste
`pipeline` sous la clé de l'app. **Aucune facette au manifeste `app`** : le pipeline se retrouve
par la CLÉ. Les générateurs (`function_specs_gen`, `tasks_gen`, `models_gen`, `views_gen`) lisent
donc ce module, jamais une clé du manifeste `app`.

D'où viennent les manifestes, dans cet ordre :
  1. le CORPUS (`manifests/pipelines/<clé>.json`, `manifests/functions/<clé>.<process>.json`) —
     ceux qu'une app existante exporte (`manifest_export --kind pipeline|function`) ;
  2. les BROUILLONS (`manifests/app_drafts/pipelines/<clé>.json`,
     `manifests/app_drafts/functions/<clé>.<process>.json`) — ceux d'une app qui n'existe pas
     encore, AUTORÉS à la main comme son manifeste `app` (`app_drafts/<clé>.json`).
Pas de pipeline déclaré = une app à UN process implicite : les générateurs rendent alors ce qu'ils
rendaient avant. Un pipeline DÉCLARÉ à un seul process (§10.6 : « normal, pas un cas dégénéré »,
2026-12-26) passe par le moteur commun comme les autres : c'est sa ligne d'exécution qui garde le modèle
et la graine joués.

Lecture de fichiers JSON seule. Les DOSSIERS du corpus sont ceux de l'export
(`manifest_export.DOSSIERS`) et un nœud se lit par les deux seuls lecteurs de la convention
(`builtin/pipeline.node_kind` / `function_key`) — revérification du 2026-10-05.
"""
from __future__ import annotations

import json
from pathlib import Path

from wama.common.catalog.function_catalog import PORT_GROUPS
from wama.common.manifests.builtin.pipeline import function_key, node_kind
#: Clé du process « Sortie » COMMUN : il n'est pas une glu d'app — `function_specs` le déclare
#: par `output_spec`, sa glu est `output_step`.
from wama.common.services.output_process import OUTPUT_KEY as OUTPUT_PROCESS_KEY  # noqa: F401
from wama.common.services.output_process import OUTPUT_LABEL
from wama.common.services.ocr_process import OCR_KEY, OCR_LABEL
from wama.common.services.translation_process import TRANSLATION_KEY, TRANSLATION_LABEL
from wama.common.services.instruction_process import INSTRUCTION_KEY, INSTRUCTION_LABEL
from wama.common.services.fusion_process import FUSION_KEY, FUSION_LABEL
from wama.common.services.assembly_process import ASSEMBLY_KEY, ASSEMBLY_LABEL
from wama.common.services.montage_process import MONTAGE_KEY, MONTAGE_LABEL

#: Les process COMMUNS — un process dont la GLU est une BRIQUE (2026-10-29, à leur 2ᵉ occurrence,
#: `ROUTE §S` ③ : la « Sortie » des apps de rendu, puis l'« OCR » du Translator — scans et images).
#: Leur clé et leur libellé se LISENT à leur brique. Les générateurs les lisent ICI, plus par une
#: exception écrite pour chaque clé :
#: `tasks_gen` dit au rôle `codegen` d'APPELER la brique — le trou ne demande que ses arguments
#: (montrée en entier, la brique de l'OCR a été RECOPIÉE deux fois de suite par le rôle) ;
#: `function_specs_gen` rend la déclaration par la brique quand elle en a une (`spec`), sinon le
#: process se déclare au manifeste comme les autres (degré, interrupteur). Un process commun de
#: plus = une entrée.
COMMON_PROCESSES = {
    OUTPUT_PROCESS_KEY: {
        'label': OUTPUT_LABEL,
        'spec': 'output_spec',
        'glue': 'output_process.output_step(<champ du rendu>, domain=…, app_id=ctx.app_id)(item, ctx)',
        'does': "réglages de sortie (format, qualité, agrandissement) appliqués à l'original que "
                "l'amont a écrit",
        # Glu RENDUE (2026-11-17) : le champ du rendu est la sortie déclarée du process, la nature
        # du média celle de l'élément (`tasks_gen._common_glue_call`), l'app celle qui EXÉCUTE.
        'renders': ('wama.common.services.output_process', 'output_step',
                    ('output', 'domain=nature', 'app_id=ctx.app_id')),
    },
    OCR_KEY: {
        'label': OCR_LABEL,
        'spec': '',
        'glue': "ocr_process.ocr_step(<champ du document d'entrée>, <sortie déclarée>)(item, ctx)",
        'does': "les pages sans couche texte et les images bitmap des pages natives lues par un "
                "moteur qui rend la place du texte, leurs lignes rangées sur la card ; un document "
                "natif sans image ne coûte rien",
        # Glu RENDUE par le générateur : tous les arguments de la brique sont au manifeste — le
        # champ d'entrée de l'élément et la sortie déclarée du process. Trois propositions du
        # rôle sur ce trou (2026-10-30) recopiaient ou inventaient la brique au lieu de l'appeler.
        'renders': ('wama.common.services.ocr_process', 'ocr_step', ('input_field', 'output')),
    },
    # La « Traduction » (2026-12-21, décision de Fabien : un process à part de la « Sortie ») : le
    # Describer d'abord. Ses deux champs sont des TEXTES de l'élément, qu'aucun nom du manifeste ne
    # désigne encore (les `outputs` d'un process sont des fichiers) : la glu n'est pas rendue, le
    # trou nomme la brique.
    TRANSLATION_KEY: {
        'label': TRANSLATION_LABEL,
        'spec': '',
        'glue': ("translation_process.translate_step(<champ du texte rédigé>, <champ du texte "
                 "rendu>)(item, ctx)"),
        'does': "le texte rédigé par l'amont, rendu dans la langue de sortie de la card quand sa "
                "langue détectée en diffère, par le traducteur de son select (« auto » : le tirage "
                "de la tâche `translation` pour le compte)",
    },
    # La « Consigne » (2026-12-21, décision de Fabien : le process AMONT, l'Imager d'abord) : les
    # champs-consigne que l'app déclare (`PROMPT_TARGETS`) rendus pour le modèle du lancement. La glu
    # n'a aucun argument — tout se lit à la déclaration de l'app (`ctx.app_id`) : elle est RENDUE.
    INSTRUCTION_KEY: {
        'label': INSTRUCTION_LABEL,
        'spec': '',
        'glue': "instruction_process.instruction_step()(item, ctx)",
        'does': "les consignes déclarées de la card rendues pour le modèle de génération du "
                "lancement : langue détectée, traduites par le traducteur de son select quand le "
                "modèle ne la comprend pas, enrichies selon la déclaration ; ce qui part au modèle "
                "est gardé (`prompt_trace`) et montré sur la face du process",
        'renders': ('wama.common.services.instruction_process', 'instruction_step', ()),
    },
    # L'« Assemblage » (2026-12-28, le Recorder) : une card qui GARDE plusieurs fichiers pris ensemble en
    # rend un seul, toutes pistes comprises.
    ASSEMBLY_KEY: {
        'label': ASSEMBLY_LABEL,
        'spec': '',
        'glue': "assembly_process.assembly_step(<sortie déclarée>)(item, ctx)",
        'does': "les fichiers que la card a reçus réunis en UN, une piste nommée par source, sans réencoder, "
                "dans le conteneur le plus simple qui les porte toutes",
        'renders': ('wama.common.services.assembly_process', 'assembly_step', ('output',)),
    },
    # Le « Montage » (2026-12-30, l'Editor) : les images et les vidéos d'une card se suivent en une vidéo.
    MONTAGE_KEY: {
        'label': MONTAGE_LABEL,
        'spec': '',
        'glue': "montage_process.montage_step(<sortie déclarée>)(item, ctx)",
        'does': "les images et les vidéos de la card l'une après l'autre, mises au même cadre, avec la transition choisie, "
                "en une vidéo ; ses réglages se lisent sur l'élément (`MONTAGE_PARAMS`)",
        'renders': ('wama.common.services.montage_process', 'montage_step', ('output',)),
    },
    # La « Meilleure version » (2026-12-21, marche 7 palier 4) : l'étape commune de fusion des
    # VARIATIONS d'une card, qui tire la sous-fonction du type de son résultat (`register_fusion`).
    # Elle se déclare au manifeste (`fuses_variations`) ; la glu n'est pas rendue : ce que la card
    # GARDE de la meilleure version (ses champs, ses lignes) n'est écrit dans aucun manifeste.
    FUSION_KEY: {
        'label': FUSION_LABEL,
        'spec': '',
        'glue': "fusion_process.fusion_step(<garder la meilleure version sur la card>)(item, ctx)",
        'does': "les variations actives réussies de la card, la trop isolée écartée, fusionnées par "
                "la sous-fonction de leur type de donnée (un texte horodaté : vote passage par "
                "passage, accord mot à mot) ; les alternatives deviennent des propositions",
    },
}

_BASE = Path(__file__).resolve().parents[4]
#: Le dossier des brouillons d'apps nées d'un manifeste (`app_sandbox create --from-manifest`) :
#: leurs manifestes `pipeline` / `function` y suivent l'arborescence du corpus.
DRAFTS_DIR = 'manifests/app_drafts'


def _places(base: Path) -> tuple:
    """(dossier des pipelines, dossier des fonctions) : le corpus, puis les brouillons."""
    from wama.common.management.commands.manifest_export import DOSSIERS
    corpus = (base / DOSSIERS['pipeline'], base / DOSSIERS['function'])
    drafts = tuple(base / DRAFTS_DIR / Path(d).name for d in (DOSSIERS['pipeline'],
                                                              DOSSIERS['function']))
    return corpus, drafts


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def declared_pipeline(app_key: str, root: Path = None):
    """(manifeste `pipeline`, {clé de fonction: manifeste `function`}) de l'app, ou (None, {}).

    Le premier lieu qui porte le pipeline fournit AUSSI ses fonctions : un brouillon ne se
    complète pas par le corpus (deux sources pour un même pipeline divergeraient)."""
    for pipelines_dir, functions_dir in _places(root or _BASE):
        pipeline = _read(pipelines_dir / f'{app_key}.json')
        if not pipeline or pipeline.get('manifest_kind') != 'pipeline':
            continue
        functions = {}
        for path in sorted(functions_dir.glob(f'{app_key}.*.json')):
            m = _read(path)
            if m and m.get('manifest_kind') == 'function' and m.get('key'):
                functions[m['key']] = m
        return pipeline, functions
    return None, {}


def process_specs(pipeline: dict) -> list:
    """Les process du manifeste dans l'ORDRE du registre, à la forme des champs de
    `process_pipeline.ProcessSpec` : {key, function, label, depends_on, watched, degree, gpu,
    card_model, share, outputs, toggle, required_by_steps, domains, eta, result, checks}. Les dépendances sont les LIENS (`from` →
    `to`), comme à l'export. La déclaration se lit dans le `process` du nœud, jamais dans ses
    `params` — les valeurs de réglage, que l'inspecteur du Studio écrit (D1, 2026-10-18)."""
    body = (pipeline or {}).get('body') or {}
    # Les process deviennent du CODE (`tasks_gen`, `models_gen`), et ce manifeste se lit ici
    # directement depuis son fichier — corpus ou BROUILLON, sans l'ingest qui le validerait. La
    # règle du kind est donc refaite à cette lecture (2026-11-08, `source_safety`).
    from .source_safety import pipeline_source_safety_errors
    if refused := pipeline_source_safety_errors(body):
        raise ValueError(f"pipeline {(pipeline or {}).get('key')!r} refusé : " + ' ; '.join(refused[:3]))
    links = body.get('links') or []
    out = []
    for node in body.get('nodes') or []:
        if node_kind(node) != 'function' or not node.get('id'):
            continue
        declared = node.get('process') or {}
        out.append({
            'key': node['id'],
            'function': function_key(node),
            'label': declared.get('label', ''),
            'depends_on': [l['from'] for l in links if l.get('to') == node['id'] and l.get('from')],
            'watched': list(declared.get('watched') or []),
            'degree': declared.get('degree', 'required'),
            'gpu': bool(declared.get('gpu')),
            'card_model': bool(declared.get('card_model')),
            'share': int(declared.get('share') or 1),
            'outputs': list(declared.get('outputs') or []),
            'toggle': declared.get('toggle', ''),
            'required_by_steps': list(declared.get('required_by_steps') or []),
            'domains': list(declared.get('domains') or []),
            'upstream_switch': declared.get('upstream_switch', ''),
            'switched_types': list(declared.get('switched_types') or []),
            'eta': declared.get('eta', ''),
            'result': declared.get('result', ''),
            'result_format': declared.get('result_format', ''),
            'checks': list(declared.get('checks') or []),
            'writes': list(declared.get('writes') or []),
            'from_selection': declared.get('from_selection', ''),
            # Les modèles que l'étape jouera, lus avant de choisir sa file (2026-12-25).
            'launch_models': declared.get('launch_models', ''),
            'cut_inputs': list(declared.get('cut_inputs') or []),
            # Le NOM d'un réglage (2026-12-02) ; la première forme, un booléen, ne nomme rien.
            'composes_derived': (declared.get('composes_derived')
                                 if isinstance(declared.get('composes_derived'), str) else ''),
            'adds_parts': declared.get('adds_parts', ''),
            # Les réglages qui varient dans le temps et comment le process les honore (2026-12-06).
            'over_time': (dict(declared.get('over_time'))
                          if isinstance(declared.get('over_time'), dict) else {}),
            # Le process fusionne les variations de la card (2026-12-21).
            'fuses_variations': bool(declared.get('fuses_variations')),
            # Le process DÉTACHÉ d'un aval (2026-12-21) : une ligne de l'aval rendue avant le
            # détachement vaut pour lui — sans elle, la jumelle rejouerait ses cards déjà rendues.
            'split_from': declared.get('split_from', ''),
        })
    return out


def schema_stales(manifest: dict) -> dict:
    """`{process: [réglages]}` que le schéma du manifeste `app` déclare périmer (`stales`), dans
    l'ordre du schéma — la lecture, côté MANIFESTE, de `process_pipeline.declared_stales`."""
    out, seen = {}, set()
    body = (manifest or {}).get('body') or {}
    for schema in ((body.get('params') or {}).get('schemas') or {}).values():
        for param in schema or []:
            name = param.get('name') if isinstance(param, dict) else None
            if not name or name in seen:
                continue
            seen.add(name)
            for process in param.get('stales') or ():
                out.setdefault(process, []).append(name)
    return out


def watched_of(manifest: dict, spec: dict) -> list:
    """Ce que le process SURVEILLE : les réglages du schéma qui le nomment, puis ses champs hors
    schéma — l'union d'`AppPipeline.watched_of`, lue sur les manifestes."""
    return list(dict.fromkeys(schema_stales(manifest).get(spec['key'], []) + spec['watched']))


def process_function(spec: dict, functions: dict) -> dict:
    """Le manifeste `function` d'un process (clé déclarée au nœud), ou {}."""
    return functions.get(spec.get('function') or '') or {}


def input_ports(spec: dict, functions: dict) -> list:
    """Ports d'ENTRÉE FICHIER du process (`travail` / `reference`, jamais le prompt)."""
    body = process_function(spec, functions).get('body') or {}
    return [p for p in body.get('inputs') or []
            if p.get('key') and p.get('data_type') != 'prompt'
            and p.get('group', PORT_GROUPS[0]) in PORT_GROUPS]
