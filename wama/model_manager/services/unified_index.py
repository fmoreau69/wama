"""
L'indice UNIFIÉ des notes TIERCES — marches 1 et 2 (2026-12-20, `WAMA_QUALITE §10.13` M8 ; décisions
au domicile `PROSPECTION_PIPELINE.md`, « Indice unifié des notes tierces — décisions du 2026-12-19 »).

Ce que fait ce module : relier les notes BRUTES de bancs différents d'une même FAMILLE (tâche ×
nature × langue) par les modèles qu'ils notent en commun, et en tirer une CAPACITÉ par modèle, avec
son intervalle. Marche 2 : la synchro des bancs (`benchmark_sync.synchronize`) calcule l'indice
SERVI (`served_index` : familles reliées, ancrées sur leur groupe FIGÉ, stables) et écrit la capacité
de chaque modèle apparié dans son banc (`benchmark_meta['benchmarks'][…]['unified']`) ; le tirage la
lit par `lot_capacities` (`model_selector._quality_ladder`, étage `unified`). Une note n'y entre que
d'une source INDÉPENDANTE et d'unité DÉCLARÉE (`benchmark_sync.entry_provenance`, `source_unit`).

Le calcul (patron du « benchmark stitching » d'Epoch) : chaque banc `s` a une pente `a_s` et un
décalage `c_s`, chaque modèle `m` une capacité `θ_m`, et la note ramenée à l'échelle logit vaut
`a_s · θ_m + c_s` (la courbe en S de la décision 3, écrite là où elle est linéaire). Ajusté par
moindres carrés alternés sur toutes les cases observées. Les notes se ramènent à l'échelle logit
par leur NATURE (`benchmark_sync.NATURES`), jamais par un min-max :
  • capacité en pourcentage (ou taux d'erreur, sens `lower`) : `logit(p)` — passer de 90 à 95 %
    compte autant que de 50 à 70 % (décision 4) ;
  • préférence (Elo) : déjà une échelle logit, `Elo · ln 10 / 400`.
Aucun plafond : la capacité n'a pas de bornes. Un groupe d'ANCRAGE fixe le zéro et l'unité
(moyenne 0, écart-type 1 sur ses modèles — décision 5) : FIGÉ par famille (`ANCHORS`, relevé le
2026-12-20 par `derived_anchor`, les modèles notés par le plus de bancs) et VERSIONNÉ
(`INDEX_VERSION`) — changer de méthode ou d'ancrage est une version nouvelle, et le tirage ne
compare jamais deux versions.

Deux bancs se relient quand ils partagent assez de modèles et les rangent dans le même ordre — la
règle déjà posée pour le PONT entre deux versions d'un classement (`BRIDGE_MIN_PAIRS`,
`BRIDGE_MIN_CORRELATION`), de même nature ; la stabilité MESURÉE (`stability`) dit si elle tient
(décision 7 : le seuil se mesure, il ne s'invente pas). Un banc qui ne « colle » pas à sa famille
se SIGNALE et sort de l'ajustement, jamais absorbé.
"""
from __future__ import annotations

import math
import random
import re
from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

#: Une note en pourcentage se borne avant le logit : 0 % ou 100 % y vaudraient l'infini.
PERCENT_FLOOR = 0.5
#: Itérations de l'ajustement alterné, et l'écart sous lequel il est tenu pour convergé.
FIT_ITERATIONS = 500
FIT_TOLERANCE = 1e-8
#: Le moins de modèles qui fondent l'ancrage dérivé (`derived_anchor`). L'ancrage FIGÉ, lui, doit être
#: noté ENTIER pour que la famille soit servie (`served_index`, 2026-12-20).
ANCHOR_SIZE = 5

#: La VERSION de l'indice (décision 5) : la méthode et les ancrages figés ci-dessous. Écrite avec
#: chaque capacité ; le tirage ne lit que la version courante.
#: Version 2 (2026-12-21) : un modèle publié sous plusieurs RÉGLAGES garde une clé par réglage
#: (`observations`, au lieu d'être écarté) ; les notes RETENUES d'une version retirée d'un classement
#: sont des colonnes (`remembered_observations`) ; la famille `text-generation/capacity` est ancrée.
#: Les capacités de la version 1 ne se lisent plus : la synchro suivante écrit la 2.
INDEX_VERSION = 2

#: Le seuil de STABILITÉ (décision 7, « le seuil se mesure ») : dérive MÉDIANE des capacités, en
#: unités d'ancrage, quand on retire au hasard 30 % des notes communes (`stability`, 12 tirages).
#: Proposé à la marche 1 et retenu le 2026-12-20 (Fabien : « continue le plan : M8 marche 2 ») :
#: mesuré sur l'ancrage figé et les seules notes indépendantes, sous 0,5 se trouvent les
#: transcriptions (en 0,18, fr 0,31), l'image (0,14), l'édition (0,21) et la musique (0,19) ; la
#: vidéo (8 modèles communs) dérive à l'infini — un retrait délie ses deux bancs — et reste en
#: échelles à part (texte→vidéo valait 0,39 à la marche 1, sur l'ancrage DÉRIVÉ, toutes notes).
STABILITY_MAX_DRIFT = 0.5
STABILITY_REPEATS = 12
#: Le seuil SEUL ne suffit pas (avis du concile du 2026-12-20, chapeau noir ; décision de Fabien du
#: même jour, « le seuil à 0,5, mais lui seul n'est pas suffisant ») : la médiane ne dit ni un tirage
#: où un retrait de ponts DÉLIE la famille (la musique : 1 sur 12, dérive infinie), ni un ordre qui se
#: brouille. Une famille servie n'est déliée par AUCUN des tirages, et l'ordre de ses modèles y garde
#: une corrélation de rangs médiane d'au moins ce seuil (mesurée de 0,995 à 0,999 le 2026-12-20).
STABILITY_MIN_RANK_CORRELATION = 0.98

#: Les ANCRAGES FIGÉS de la version 1, par famille (`family_label`) — relevés le 2026-12-20 par
#: `derived_anchor` sur les notes indépendantes des sources en cache. Une famille sans ancrage figé
#: n'est pas servie : le relevé (`manage.py unified_index`) propose le sien, à figer dans une version.
ANCHORS = {
    'image-to-image/preference': (
        'name:flux-2-dev',
        'name:flux-2-flex',
        'name:flux-2-klein-4b',
        'name:flux-2-klein-9b',
        'name:flux-2-max',
        'name:flux-2-pro',
        'name:gpt-image-2',
        'name:gpt-image-2-5-flare',
        'name:gpt-image-2-5-sunburst',
        'name:gpt-image-2-6-flare',
        'name:gpt-image-2-6-sunburst',
        'name:ideogram-4-5',
        'name:mai-image-2-5',
        'name:mai-image-2-6',
        'name:mai-image-2-7',
        'name:qwen-image-2-0-pro',
        'name:qwen-image-2-1',
        'name:seedream-4-5',
        'name:seedream-5-0-lite',
        'name:seedream-5-0-pro',
        'name:seedream-5-5',
        'name:wan-2-6-image',
    ),
    'image-to-video/preference': (
        'name:dreamina-seedance-2-0',
        'name:dreamina-seedance-2-5',
        'name:grok-imagine-video-1-5',
        'name:happyhorse-1-0',
        'name:hidream-o1-video-1-0',
        'name:muse-video-2',
        'name:skyreels-v4',
        'name:wan-3-0',
    ),
    'text-to-image/preference': (
        'name:flux-1-dev',
        'name:flux-2-dev',
        'name:flux-2-flex',
        'name:flux-2-klein-4b',
        'name:flux-2-klein-9b',
        'name:flux-2-max',
        'name:flux-2-pro',
        'name:gpt-image-2',
        'name:gpt-image-2-5-flare',
        'name:gpt-image-2-5-sunburst',
        'name:gpt-image-2-6-flare',
        'name:gpt-image-2-6-sunburst',
        'name:krea-2-large',
        'name:krea-2-medium',
        'name:mai-image-2-5',
        'name:mai-image-2-6',
        'name:mai-image-2-7',
        'name:qwen-image-2-0-pro',
        'name:qwen-image-2-1',
        'name:qwen-image-3-0-pro',
        'name:recraft-v4-1-flash',
        'name:recraft-v4-1-utility-pro',
        'name:seedream-4-5',
        'name:seedream-5-0-lite',
        'name:seedream-5-0-pro',
        'name:seedream-5-5',
    ),
    'text-to-music/preference': (
        'name:eleven-music-v2',
        'name:eleven-music-v2-5',
        'name:lyria-3-5',
        'name:lyria-3-pro',
        'name:melodia-v3',
        'name:minimax-music-2-6',
        'name:minimax-music-3-0',
        'name:mureka-v9',
        'name:mureka-v9-5',
        'name:mureka-v9-6',
        'name:suno-v6',
        'name:suno-v6-mini',
    ),
    'text-to-video/preference': (
        'name:dreamina-seedance-2-0',
        'name:dreamina-seedance-2-5',
        'name:grok-imagine-video-1-5',
        'name:happyhorse-1-0',
        'name:muse-video-2',
        'name:runway-gen-4-5',
        'name:skyreels-v4',
        'name:wan-3-0',
    ),
    # Version 2 (2026-12-21) : relevé par `derived_anchor` — les modèles notés par les DEUX versions de
    # l'indice d'AA (v5 retenue au catalogue, v5.1 publiée), 19 en commun, corrélation 0,992.
    'text-generation/capacity': (
        'name:claude-fable-5-2-low-default-fallback',
        'name:claude-haiku-5-5-low',
        'name:claude-opus-5-5-high-default-fallback',
        'name:claude-opus-5-5-low-default-fallback',
        'name:claude-sonnet-5-5-high-default-fallback',
        'name:claude-sonnet-5-5-low-default-fallback',
        'name:deepseek-v4-1-flash-1017',
        'name:deepseek-v4-1-flash-1214-max',
        'name:ernie-5-5-flash-preview',
        'name:glm-5-3-flash',
        'name:glm-5-4-low',
        'name:inkling-2-mini',
        'name:inkling-2-small',
        'name:ling-3-2-flash',
        'name:mimo-v2-6-pro',
        'name:qwen4-35b-a3b-xhigh',
        'name:qwen4-max',
        'name:step-5',
        'name:tencent-hy4-flash',
    ),
    'transcription/capacity/en': (
        'repo:abr-ai/niagara-19m-batch.en',
        'repo:abr-ai/niagara-38m-batch.en',
        'repo:bosonai/higgs-audio-v3-stt',
        'repo:coherelabs/cohere-transcribe-03-2026',
        'repo:distil-whisper/distil-large-v3.5',
        'repo:edge0/ark-asr-0.6b',
        'repo:edge0/ark-asr-3b',
        'repo:espnet/owsm_ctc_v4_1b',
        'repo:facebook/omniasr-ctc-7b-v2',
        'repo:facebook/omniasr-llm-7b-v2',
        'repo:ibm-granite/granite-4.0-1b-speech',
        'repo:ibm-granite/granite-speech-4.1-2b',
        'repo:ibm-granite/granite-speech-4.1-2b-nar',
        'repo:microsoft/vibevoice-asr-hf',
        'repo:mistralai/voxtral-mini-3b-2507',
        'repo:mistralai/voxtral-mini-4b-realtime-2602',
        'repo:mistralai/voxtral-small-24b-2507',
        'repo:nvidia/canary-1b-v2',
        'repo:nvidia/canary-qwen-2.5b',
        'repo:nvidia/parakeet-ctc-1.1b',
        'repo:nvidia/parakeet-tdt-0.6b-v2',
        'repo:nvidia/parakeet-tdt-0.6b-v3',
        'repo:openai/whisper-large-v3',
        'repo:openai/whisper-large-v3-turbo',
        'repo:reson8/resonant-1',
        'repo:smallestai/pulse',
    ),
    'transcription/capacity/fr': (
        'repo:coherelabs/cohere-transcribe-03-2026',
        'repo:hojoai/hojo-asr-multi-v1',
        'repo:microsoft/vibevoice-asr-hf',
        'repo:mistralai/voxtral-mini-3b-2507',
        'repo:mistralai/voxtral-mini-4b-realtime-2602',
        'repo:mistralai/voxtral-small-24b-2507',
        'repo:nvidia/canary-1b-v2',
        'repo:nvidia/nemotron-3.5-asr-streaming-0.6b',
        'repo:nvidia/parakeet-tdt-0.6b-v3',
        'repo:openai/whisper-large-v3',
        'repo:openai/whisper-large-v3-turbo',
        'repo:openmoss-team/moss-transcribe-diarize',
        'repo:qwen/qwen3-asr-1.7b-hf',
    ),
}


def family_label(family: tuple) -> str:
    """Le nom d'une famille, `tâche/nature[/langue]` — la clé d'`ANCHORS` et des capacités écrites."""
    return '/'.join(p for p in family if p)


def to_logit(value: float, direction: str, unit: str) -> Optional[float]:
    """Une note brute ramenée à l'échelle logit, plus haut = meilleur, par son UNITÉ déclarée
    (`benchmark_sync.UNITS`) ; None si elle ne s'y ramène pas (pourcentage hors de 0-100, décibels
    sans borne, unité inconnue)."""
    from .benchmark_sync import UNIT_ELO, UNIT_PERCENT
    v = float(value)
    if unit == UNIT_ELO:
        return v * math.log(10) / 400.0
    if unit != UNIT_PERCENT or not 0 <= v <= 100:
        return None
    p = (100.0 - v) if direction == 'lower' else v
    p = min(max(p, PERCENT_FLOOR), 100.0 - PERCENT_FLOOR) / 100.0
    return math.log(p / (1 - p))


def _entry_key(entry: dict, with_setting: bool = False) -> str:
    """Ce qui désigne un modèle d'une source à l'autre : son dépôt quand la source le publie, sinon
    son NOM normalisé, sans les parenthèses de réglage (« (Medium, Default Fallback) ») — '' sans
    l'un ni l'autre. Mesuré le 2026-12-20 : l'identité de la synchro (`benchmark_sync._identity`,
    famille-version-taille) est faite pour apparier NOS modèles ; d'une source à l'autre elle est
    trop grossière (80 entrées LLM d'AA → 27 identités, 16 ambiguës ; 3 modèles communs entre AA et
    l'Arena en texte→image, 26 par le nom).

    `with_setting` (2026-12-21) : le nom AVEC son réglage — la clé d'une entrée dont le nom sans
    réglage est porté par plusieurs entrées du même banc (« Qwen4 35B A3B (Xhigh) » et « (Non-
    reasoning) ») : deux réglages, deux mesures, deux clés (`observations`)."""
    if entry.get('repo'):
        return f"repo:{str(entry['repo']).lower()}"
    name = str(entry.get('name') or '').lower()
    if not with_setting:
        name = re.sub(r'\(.*?\)', ' ', name)
    name = re.sub(r'[^a-z0-9]+', '-', name).strip('-')
    return f'name:{name}' if name else ''


def entry_family(source: dict, cat: str) -> Optional[tuple]:
    """La FAMILLE des notes d'une source pour une catégorie, `(tâche, nature, langue)` — None pour
    une catégorie qu'aucune tâche ne déclare. Une seule écriture : l'indice (`observations`) et la
    lecture d'une capacité appariée (`entry_capacity`) la partagent."""
    from .benchmark_sync import CATEGORIES, category_task, source_nature
    task = category_task(cat)
    if not task:
        return None
    # La LANGUE déclarée de la catégorie (un banc de transcription), '' sinon — jamais un « usage » :
    # ce mot nomme les combinaisons de conditions d'enregistrement
    # (`manifests.builtin.dataset.USAGE_PROFILES`, revérification du 2026-12-20).
    return task, source_nature(source, cat), CATEGORIES.get(cat, {}).get('language') or ''


def observations(cache: str = 'read', missing: Optional[list] = None,
                 loaded: Optional[dict] = None) -> List[dict]:
    """Les notes tierces brutes, une par (modèle, banc) : `{family: (tâche, nature, langue), scale,
    key, name, value, direction, y}`. Les sous-notes publiées par jeu (`datasets` : FLEURS, MLS…)
    sont des bancs à part entière, chacun sa difficulté. Une clé que plusieurs entrées d'un même
    banc portent (variantes de réglage) est AMBIGUË : écartée de ce banc. Une source indisponible
    est sautée et, si `missing` est donnée, NOMMÉE dedans (le relevé la dit) — de même une catégorie
    dont la source ne déclare pas l'unité. Seules les notes INDÉPENDANTES entrent
    (`benchmark_sync.entry_provenance`, la règle du rang centile) : relier des échelles, c'est
    comparer des mondes, et la parole d'un auteur n'y vaut pas une mesure tierce.
    `loaded` : `{clé de source: {catégorie: entrées}}` déjà lues (la synchro) — aucune relecture.
    ⚠ Sans `loaded`, `cache='read'` relit le cache disque des sources et le rafraîchit s'il a
    vieilli, comme la synchro (`benchmark_sync._load_source`) : rien n'est écrit au catalogue."""
    from .benchmark_sync import (PROVENANCE_INDEPENDENT, SOURCES_BY_PRIORITY, _direction,
                                 _load_source, entry_provenance, source_unit)
    rows: Dict[tuple, list] = {}
    for source in SOURCES_BY_PRIORITY:
        if loaded is not None:
            if source['key'] not in loaded:
                if missing is not None:
                    missing.append(f"{source['key']} (indisponible)")
                continue
            by_category = loaded[source['key']]
        else:
            try:
                by_category, _reasons = _load_source(source, cache=cache)
            except Exception as e:
                if missing is not None:
                    missing.append(f"{source['key']} ({type(e).__name__})")
                continue
        for cat, entries in by_category.items():
            family = entry_family(source, cat)
            if not family:
                continue
            unit = source_unit(source, cat)
            if not unit:
                if missing is not None:
                    missing.append(f"{source['key']} ({cat} : unité non déclarée)")
                continue
            for e in entries:
                key = _entry_key(e)
                value = source['value'](e)
                if not key or entry_provenance(source, e) != PROVENANCE_INDEPENDENT:
                    continue
                direction = _direction(source, e)
                scale = source['scale'](e, cat)
                columns = []
                try:
                    columns.append((scale, float(value)))
                except (TypeError, ValueError):
                    pass
                for name, sub in ((e.get('datasets') or {}) if isinstance(e.get('datasets'), dict)
                                  else {}).items():
                    try:
                        columns.append((f'{scale}:{name}', float(sub)))
                    except (TypeError, ValueError):
                        continue
                for column, v in columns:
                    y = to_logit(v, direction, unit)
                    if y is None:
                        continue
                    rows.setdefault((family, column, key), []).append(
                        {'family': family, 'scale': column, 'key': key,
                         'name': e.get('name') or key, 'value': v, 'direction': direction, 'y': y,
                         'unit': unit, 'setting_key': _entry_key(e, with_setting=True)})
    out = []
    for found in rows.values():
        if len(found) == 1:
            out.append(found[0])
            continue
        # Plusieurs entrées du banc sous un même nom : des RÉGLAGES d'un modèle (effort de
        # raisonnement…). Chacune garde sa clé AVEC son réglage (2026-12-21 : écartées, elles
        # laissaient 18 notes LLM d'AA sur 80) ; deux entrées encore confondues restent écartées.
        settings = {}
        for o in found:
            settings.setdefault(o['setting_key'], []).append(o)
        out += [{**same[0], 'key': k} for k, same in settings.items() if len(same) == 1]
    return out


def remembered_observations(live: List[dict], catalogue: Optional[Iterable] = None) -> List[dict]:
    """Les notes RETENUES d'une version RETIRÉE d'un classement, en colonnes de la famille de sa version
    courante (2026-12-21, demande de Fabien : « le remède est la note unifiée que l'on construit » —
    un modèle qu'aucune source ne note plus, mais dont le catalogue a gardé la note d'une version
    précédente, prend place sur l'échelle unifiée par les modèles notés dans les deux versions).

    Une version d'un classement est une ÉCHELLE (`benchmark_sync.aa_scale`) : la retirée devient une
    colonne de plus, que l'ajustement relie à la courante comme un banc neuf (décision 7 de l'« Indice
    unifié ») — la généralisation du pont de versions (`benchmark_sync.bridge_for`). Les notes viennent
    de l'historique du catalogue (`benchmark_sync.HISTORY_KEY`), la seule trace d'une version retirée.
    La clé d'une ligne : celle de l'entrée que la source courante lui apparie (son nom dans un banc
    de la ligne, `*_name`), sinon la ligne elle-même (`model:<clé>`) — `remembered_key`.
    `catalogue` : les `(model_key, benchmark_meta)` à lire, le catalogue entier par défaut."""
    from .benchmark_sync import HISTORY_KEY, scale_lineage
    if catalogue is None:
        from wama.model_manager.models import AIModel
        catalogue = AIModel.objects.exclude(benchmark_meta=None).values_list('model_key', 'benchmark_meta')
    # La colonne COURANTE de chaque classement, par famille : une lignée présente dans deux familles ne
    # dit pas où ranger sa note retenue — écartée.
    lineages: Dict[str, Dict[tuple, dict]] = {}
    for o in live:
        lineages.setdefault(scale_lineage(o['scale']), {}).setdefault(o['family'], o)
    current = {k: next(iter(v.values())) for k, v in lineages.items() if len(v) == 1}
    live_scales = {o['scale'] for o in live}
    keys_by_scale: Dict[str, set] = {}
    for o in live:
        keys_by_scale.setdefault(o['scale'], set()).add(o['key'])
    rows: Dict[tuple, list] = {}
    for model_key, meta in catalogue:
        for scale, note in ((meta or {}).get(HISTORY_KEY) or {}).items():
            twin = current.get(scale_lineage(scale))
            if scale in live_scales or twin is None or note.get('value') is None:
                continue
            if (note.get('direction') or 'higher') != twin['direction']:
                continue
            y = to_logit(note['value'], twin['direction'], twin.get('unit'))
            if y is None:
                continue
            key = remembered_key(model_key, meta, keys_by_scale.get(twin['scale']) or set())
            rows.setdefault((twin['family'], scale, key), []).append(
                {'family': twin['family'], 'scale': scale, 'key': key, 'name': model_key,
                 'value': note['value'], 'direction': twin['direction'], 'y': y,
                 'unit': twin.get('unit'), 'remembered': True, 'model_keys': [model_key]})
    out = []
    for found in rows.values():
        # La même entrée appariée à plusieurs lignes (la ligne locale et sa jumelle proposée, les
        # variantes `:free`/`:batch` d'un fournisseur) : une note, si elles la disent toutes.
        if len({o['value'] for o in found}) == 1:
            out.append({**found[0], 'model_keys': sorted({k for o in found for k in o['model_keys']})})
    return out


def remembered_key(model_key: str, meta: dict, live_keys: set) -> str:
    """La clé d'une ligne du catalogue dans une famille : celle de l'entrée que la source lui apparie
    aujourd'hui (un nom `*_name` d'un de ses bancs, avec ou sans réglage, présent dans la colonne
    courante), sinon la ligne elle-même — ses variantes de fournisseur (`:free`, `:batch`, `:tee`) en
    une."""
    for bench in (meta or {}).get('benchmarks') or []:
        for field, value in (bench.items() if isinstance(bench, dict) else ()):
            if field.endswith('_name') and isinstance(value, str):
                for key in (_entry_key({'name': value}), _entry_key({'name': value}, True)):
                    if key in live_keys:
                        return key
    return 'model:' + re.sub(r':(free|batch|tee)$', '', model_key)


def index_observations(cache: str = 'read', missing: Optional[list] = None,
                       loaded: Optional[dict] = None) -> List[dict]:
    """Ce que l'indice ajuste : les notes des sources (`observations`) et les notes retenues de leurs
    versions retirées (`remembered_observations`). Une lecture pour la synchro et le relevé."""
    live = observations(cache=cache, missing=missing, loaded=loaded)
    return live + remembered_observations(live)


def families(obs: Iterable[dict]) -> Dict[tuple, List[dict]]:
    out: Dict[tuple, List[dict]] = {}
    for o in obs:
        out.setdefault(o['family'], []).append(o)
    return out


def _line(xs: List[float], ys: List[float]) -> Tuple[float, float, Optional[float]]:
    """`(pente, ordonnée, corrélation)` de `ys` sur `xs` — la droite des moindres carrés du pont de
    versions (`benchmark_sync._linear_bridge`), une seule ; sans variation : pente nulle, ordonnée
    à la moyenne, corrélation None."""
    from .benchmark_sync import _linear_bridge
    found = _linear_bridge(list(zip(xs, ys))) if xs else None
    if found is None:
        return 0.0, (sum(ys) / len(ys) if ys else 0.0), None
    return found


def _pearson(xs: List[float], ys: List[float]) -> Optional[float]:
    return _line(xs, ys)[2] if len(xs) >= 3 else None


def linked_scales(obs: List[dict], min_pairs: int, min_correlation: float) -> Tuple[set, dict]:
    """Le plus grand ensemble de bancs RELIÉS d'une famille — deux bancs le sont quand ils notent
    au moins `min_pairs` modèles en commun et les rangent dans le même ordre (corrélation d'au moins
    `min_correlation`) —, et `{(banc, banc): (paires, corrélation)}` de toutes les paires
    regardées. Les autres bancs restent des échelles à part."""
    by_scale: Dict[str, Dict[str, float]] = {}
    for o in obs:
        by_scale.setdefault(o['scale'], {})[o['key']] = o['y']
    scales = sorted(by_scale)
    neighbours = {s: set() for s in scales}
    pairs = {}
    for i, a in enumerate(scales):
        for b in scales[i + 1:]:
            common = sorted(set(by_scale[a]) & set(by_scale[b]))
            if len(common) < 3:
                continue
            r = _pearson([by_scale[a][k] for k in common], [by_scale[b][k] for k in common])
            pairs[(a, b)] = (len(common), r)
            if len(common) >= min_pairs and r is not None and r >= min_correlation:
                neighbours[a].add(b)
                neighbours[b].add(a)
    best, seen = set(), set()
    for s in scales:
        if s in seen or not neighbours[s]:
            continue
        group, todo = set(), [s]
        while todo:
            x = todo.pop()
            if x in group:
                continue
            group.add(x)
            todo.extend(neighbours[x] - group)
        seen |= group
        if sum(len(by_scale[g]) for g in group) > sum(len(by_scale[g]) for g in best):
            best = group
    return best, pairs


def derived_anchor(obs: List[dict], size: int = ANCHOR_SIZE) -> List[str]:
    """L'ancrage DÉRIVÉ (marche 1) : TOUS les modèles notés par le plus de bancs, en descendant
    d'un nombre de bancs tant qu'ils sont moins de `size`. Jamais une coupe à égalité : mesuré le
    2026-12-20, cinq modèles pris par ordre alphabétique parmi les 22 communs de l'édition d'image
    étaient cinq FLUX presque égaux — leur écart-type, l'unité, était minuscule, et les capacités
    montaient à 10,9 pour une dérive de 1,5 écart-type au moindre retrait."""
    counts: Dict[str, int] = {}
    for o in obs:
        counts[o['key']] = counts.get(o['key'], 0) + 1
    anchor: List[str] = []
    for level in sorted(set(counts.values()), reverse=True):
        anchor += sorted(k for k, n in counts.items() if n == level)
        if len(anchor) >= size:
            break
    return anchor


def fit(obs: List[dict], anchor: Optional[List[str]] = None) -> dict:
    """L'ajustement d'une famille reliée : `{theta: {clé: capacité}, se: {clé: écart-type},
    scales: {banc: {a, c, sigma, n, correlation}}, anchor, iterations}`. L'ancrage fixe le zéro et
    l'unité (moyenne 0, écart-type 1 de ses capacités) ; sans lui, tous les modèles."""
    by_model: Dict[str, List[tuple]] = {}
    by_scale: Dict[str, List[tuple]] = {}
    for o in obs:
        by_model.setdefault(o['key'], []).append((o['scale'], o['y']))
        by_scale.setdefault(o['scale'], []).append((o['key'], o['y']))
    # Départ : la note standardisée moyenne de chaque modèle sur ses bancs.
    stats = {}
    for s, cells in by_scale.items():
        ys = [y for _k, y in cells]
        mean = sum(ys) / len(ys)
        sd = math.sqrt(sum((y - mean) ** 2 for y in ys) / len(ys)) or 1.0
        stats[s] = (mean, sd)
    theta = {m: sum((y - stats[s][0]) / stats[s][1] for s, y in cells) / len(cells)
             for m, cells in by_model.items()}
    a = {s: 1.0 for s in by_scale}
    c = {s: 0.0 for s in by_scale}
    anchor = [k for k in (anchor or []) if k in theta] or sorted(theta)
    iterations = 0
    for iterations in range(1, FIT_ITERATIONS + 1):
        for s, cells in by_scale.items():
            a[s], c[s], _r = _line([theta[k] for k, _y in cells], [y for _k, y in cells])
        new = {}
        for m, cells in by_model.items():
            den = sum(a[s] ** 2 for s, _y in cells)
            new[m] = (sum(a[s] * (y - c[s]) for s, y in cells) / den) if den > 1e-12 else theta[m]
        # L'ancrage : moyenne 0, écart-type 1 sur ses modèles.
        values = [new[k] for k in anchor]
        mean = sum(values) / len(values)
        sd = math.sqrt(sum((v - mean) ** 2 for v in values) / len(values)) or 1.0
        new = {m: (v - mean) / sd for m, v in new.items()}
        shift = max(abs(new[m] - theta[m]) for m in new)
        theta = new
        if shift < FIT_TOLERANCE:
            break
    # La dernière passe sur les bancs, pour l'échelle normalisée.
    scales = {}
    for s, cells in by_scale.items():
        xs = [theta[k] for k, _y in cells]
        ys = [y for _k, y in cells]
        n = len(xs)
        a[s], c[s], r = _line(xs, ys)
        residuals = [y - (a[s] * x + c[s]) for x, y in zip(xs, ys)]
        sigma = math.sqrt(sum(e * e for e in residuals) / max(n - 2, 1))
        scales[s] = {'a': a[s], 'c': c[s], 'sigma': sigma, 'n': n,
                     'correlation': r if n >= 3 else None}
    # L'intervalle d'une capacité : ce que ses bancs en disent, pondéré par leur bruit.
    se = {}
    for m, cells in by_model.items():
        info = sum((a[s] / max(scales[s]['sigma'], 1e-6)) ** 2 for s, _y in cells)
        se[m] = 1 / math.sqrt(info) if info > 0 else float('inf')
    return {'theta': theta, 'se': se, 'scales': scales, 'anchor': anchor, 'iterations': iterations}


def family_index(obs: List[dict], min_pairs: Optional[int] = None,
                 min_correlation: Optional[float] = None, anchor: Optional[List[str]] = None) -> dict:
    """L'indice d'UNE famille : ses bancs reliés ajustés ensemble, les bancs qui n'y « collent »
    pas SIGNALÉS et sortis (corrélation à la capacité sous le seuil), ceux qui ne se relient à rien
    laissés à part. `{fit, linked, apart, flagged, pairs}` ; `fit` None sans deux bancs reliés."""
    from .benchmark_sync import BRIDGE_MIN_CORRELATION, BRIDGE_MIN_PAIRS
    min_pairs = BRIDGE_MIN_PAIRS if min_pairs is None else min_pairs
    min_correlation = BRIDGE_MIN_CORRELATION if min_correlation is None else min_correlation
    all_scales = {o['scale'] for o in obs}
    linked, pairs = linked_scales(obs, min_pairs, min_correlation)
    flagged = {}
    result = None
    # Un banc se juge sur l'ajustement des AUTRES (sans lui) — jugé sur un ajustement qu'il a tiré
    # vers lui, un banc fautif faisait sortir des bancs sains à sa place (contre-épreuve du
    # 2026-12-20). Le pire seul sort ; après chaque sortie, la famille se RELIE à nouveau (le
    # banc sorti pouvait être le seul pont entre deux groupes — revérification du 2026-12-20). Un
    # banc qui partage trop peu de modèles avec les autres pour être jugé reste À PART, jamais
    # signalé : « trop peu de données » n'est pas « ne colle pas ».
    while len(linked) >= 2:
        fitness = {s: _fit_without(obs, linked, s, min_pairs, min_correlation)
                   for s in sorted(linked)}
        unknown = {s for s, value in fitness.items() if value is None}
        if unknown:
            linked = _component(obs, linked - unknown, min_pairs, min_correlation)
            continue
        worst = min(fitness, key=fitness.get)
        if fitness[worst] >= min_correlation:
            break
        flagged[worst] = fitness[worst]
        linked = _component(obs, linked - {worst}, min_pairs, min_correlation)
    if len(linked) >= 2:
        kept = [o for o in obs if o['scale'] in linked]
        result = fit(kept, anchor or derived_anchor(kept))
    return {'fit': result, 'linked': sorted(linked), 'apart': sorted(all_scales - linked - set(flagged)),
            'flagged': flagged, 'pairs': pairs}


def _component(obs: List[dict], scales: set, min_pairs: int, min_correlation: float) -> set:
    """Le plus grand groupe RELIÉ parmi `scales` (`linked_scales` sur leurs seules notes)."""
    return linked_scales([o for o in obs if o['scale'] in scales], min_pairs, min_correlation)[0]


def _fit_without(obs: List[dict], linked: set, scale: str, min_pairs: int,
                 min_correlation: float) -> Optional[float]:
    """La corrélation des notes de `scale` aux capacités ajustées SANS lui — sur le plus grand
    groupe que les autres forment encore reliés (un pont retiré peut couper la famille : un
    ajustement de groupes déliés n'a pas d'échelle commune) —, sur ses modèles qu'ils notent ;
    None s'ils sont moins de trois."""
    rest = linked - {scale}
    if len(rest) > 1:
        group = _component(obs, rest, min_pairs, min_correlation)
        if not group:
            # Les autres ne se relient qu'à travers lui : il se juge contre celui qui partage le
            # plus de modèles avec lui.
            own = {o['key'] for o in obs if o['scale'] == scale}
            group = {max(sorted(rest), key=lambda s: len(own & {o['key'] for o in obs
                                                                  if o['scale'] == s}))}
        rest = group
    others = [o for o in obs if o['scale'] in rest]
    theta = fit(others)['theta'] if others else {}
    own = [(theta[o['key']], o['y']) for o in obs if o['scale'] == scale and o['key'] in theta]
    if len(own) < 3:
        return None
    return _pearson([t for t, _y in own], [y for _t, y in own])


def _spearman(xs: List[float], ys: List[float]) -> Optional[float]:
    def ranks(values):
        order = sorted(range(len(values)), key=lambda i: values[i])
        out = [0.0] * len(values)
        for r, i in enumerate(order):
            out[i] = float(r)
        return out
    return _pearson(ranks(xs), ranks(ys))


def stability(obs: List[dict], min_pairs: int, *, drop: float = 0.3, repeats: int = 20,
              seed: int = 0, anchor: Optional[List[str]] = None) -> Optional[dict]:
    """La STABILITÉ de l'indice d'une famille au seuil `min_pairs` (décision 7 : le seuil de
    recouvrement se MESURE) : on retire au hasard une part `drop` des modèles COMMUNS à deux bancs
    (de l'un des deux), on réajuste, et on compare aux capacités de l'ajustement complet sur les
    modèles restants. `{median_drift, worst_drift, median_rank_correlation, unlinked, repeats}` —
    dérive en écarts-types de l'ancrage (`anchor`, dérivé sans lui), `unlinked` : les tirages où le
    retrait a DÉLIÉ la famille (dérive infinie) ; None si la famille ne se relie pas à ce seuil."""
    base = family_index(obs, min_pairs=min_pairs, anchor=anchor)
    if base['fit'] is None:
        return None
    anchor = base['fit']['anchor']
    kept = [o for o in obs if o['scale'] in set(base['linked'])]
    seen: Dict[str, set] = {}
    for o in kept:
        seen.setdefault(o['key'], set()).add(o['scale'])
    shared = sorted(k for k, s in seen.items() if len(s) >= 2)
    rng = random.Random(seed)
    drifts, correlations = [], []
    for _ in range(repeats):
        removed = {(k, rng.choice(sorted(seen[k]))) for k in shared if rng.random() < drop}
        trial = [o for o in kept if (o['key'], o['scale']) not in removed]
        again = family_index(trial, min_pairs=min_pairs, anchor=anchor)
        if again['fit'] is None:
            drifts.append(float('inf'))
            continue
        common = sorted(set(again['fit']['theta']) & set(base['fit']['theta']))
        xs = [base['fit']['theta'][k] for k in common]
        ys = [again['fit']['theta'][k] for k in common]
        drifts.append(max(abs(x - y) for x, y in zip(xs, ys)) if common else float('inf'))
        rho = _spearman(xs, ys)
        if rho is not None:
            correlations.append(rho)
    drifts.sort()
    correlations.sort()
    return {'median_drift': drifts[len(drifts) // 2], 'worst_drift': drifts[-1],
            'median_rank_correlation': (correlations[len(correlations) // 2]
                                        if correlations else None),
            'unlinked': sum(1 for d in drifts if d == float('inf')),
            'repeats': repeats}


def stability_refusal(st: Optional[dict]) -> str:
    """La raison pour laquelle une famille n'est PAS stable, '' si elle l'est — les trois conditions
    (`STABILITY_MAX_DRIFT`, aucun tirage délié, `STABILITY_MIN_RANK_CORRELATION`), écrites une fois
    pour la synchro (`served_index`) et le relevé (`manage.py unified_index`)."""
    if not st:
        return 'instable (non reliée sans ses ponts)'
    drift = st.get('median_drift', float('inf'))
    if not drift < STABILITY_MAX_DRIFT:
        return f'instable (dérive médiane {drift:.2f} ≥ {STABILITY_MAX_DRIFT})'
    if st.get('unlinked'):
        return (f"instable (un retrait de ponts délie la famille dans {st['unlinked']} tirage(s) "
                f"sur {st.get('repeats')})")
    rho = st.get('median_rank_correlation')
    if rho is None or rho < STABILITY_MIN_RANK_CORRELATION:
        return (f'instable (corrélation de rangs médiane '
                f"{'inconnue' if rho is None else f'{rho:.3f}'} < {STABILITY_MIN_RANK_CORRELATION})")
    return ''


def served_index(obs: List[dict], repeats: int = STABILITY_REPEATS) -> Tuple[dict, dict]:
    """L'indice SERVI au tirage (marche 2) : `({famille: {theta, se, range, drift}}, {famille:
    raison})`. Une famille n'est servie que reliée (au moins deux bancs), ancrée sur son groupe FIGÉ
    ENTIER (`ANCHORS`) et STABLE (`stability_refusal`). Toute autre est nommée avec sa raison, et le
    tirage garde pour elle les étages des bancs tiers — elle n'est jamais privée de tirage.

    L'ancrage ENTIER (2026-12-20, décision de Fabien sur l'avis du concile : « si l'ancrage est
    incomplet, la famille n'est plus servie ») : il fixe le zéro et l'unité de la famille ; un modèle
    d'ancrage que les sources ne notent plus déplacerait l'unité sous la même version (écart 6 de la
    revérification du 2026-12-20 — la règle d'avant tolérait la moitié). Un modèle NOUVEAU n'y touche
    jamais : il n'est pas de l'ancrage, il reçoit sa capacité ou n'en a pas, et la famille reste
    servie. Le relevé (`manage.py unified_index`) propose le nouvel ancrage, figé ensuite dans une
    version (`INDEX_VERSION`)."""
    from .benchmark_sync import BRIDGE_MIN_PAIRS
    served, refused = {}, {}
    for family, rows in sorted(families(obs).items()):
        label = family_label(family)
        frozen = list(ANCHORS.get(label) or ())
        result = family_index(rows, anchor=frozen or None)
        fitted = result['fit']
        if not fitted:
            refused[label] = 'bancs non reliés'
            continue
        if not frozen:
            refused[label] = 'ancrage non figé'
            continue
        present = [k for k in frozen if k in fitted['theta']]
        if len(present) < len(frozen):
            refused[label] = (f'ancrage figé incomplet ({len(present)}/{len(frozen)}) : '
                              f'`manage.py unified_index` propose le nouveau, à figer dans une version')
            continue
        st = stability(rows, BRIDGE_MIN_PAIRS, repeats=repeats, anchor=frozen)
        reason = stability_refusal(st)
        if reason:
            refused[label] = reason
            continue
        drift = st['median_drift']
        theta = fitted['theta']
        served[label] = {'theta': theta, 'se': fitted['se'], 'drift': drift,
                         'range': [min(theta.values()), max(theta.values())]}
    return served, refused


def entry_capacity(served: dict, source: dict, cat: str, entry: dict) -> Optional[dict]:
    """La capacité d'une entrée appariée par la synchro, telle qu'elle s'écrit dans son banc :
    `{family, capacity, se, range, version}`, None si sa famille n'est pas servie ou si l'indice ne la
    note pas (banc signalé ou à part, clé ambiguë, note auto-déclarée)."""
    family = entry_family(source, cat)
    found = served.get(family_label(family)) if family else None
    if not found:
        return None
    # Le nom sans réglage d'abord ; un réglage noté à part (`observations`), avec le sien.
    key = next((k for k in (_entry_key(entry or {}), _entry_key(entry or {}, with_setting=True))
                if k in found['theta']), None)
    return _capacity(family_label(family), found, key) if key else None


def _capacity(label: str, found: dict, key: str) -> dict:
    return {'family': label, 'capacity': round(found['theta'][key], 4),
            'se': round(found['se'][key], 4), 'range': [round(v, 4) for v in found['range']],
            'drift': round(found.get('drift') or 0.0, 4), 'version': INDEX_VERSION}


#: La clé de LIGNE (`benchmark_meta`) des capacités qu'une note RETENUE donne (`remembered_capacities`),
#: à part des bancs appariés — comme le pont d'une note retirée (`benchmark_sync.BRIDGED_KEY`) : une
#: ligne qu'aucune source ne note plus n'a plus de banc où la ranger, et c'est elle que la note retenue
#: sert d'abord (revérification du 2026-12-21).
REMEMBERED_KEY = 'unified_remembered'


def remembered_capacities(served: dict, obs: List[dict]) -> Dict[str, List[dict]]:
    """`{clé de ligne: [capacités]}` des lignes qu'une note RETENUE place dans une famille servie
    (`remembered_observations`) — écrites par la synchro sous `REMEMBERED_KEY`, marquées `remembered`
    avec l'échelle retirée d'où elles viennent (`from_scale`)."""
    out: Dict[str, List[dict]] = {}
    for o in obs:
        if not o.get('remembered'):
            continue
        label = family_label(o['family'])
        found = served.get(label)
        if not found or o['key'] not in found['theta']:
            continue
        for model_key in o.get('model_keys') or []:
            caps = out.setdefault(model_key, [])
            if all(c['family'] != label for c in caps):
                caps.append({**_capacity(label, found, o['key']), 'remembered': True,
                             'from_scale': o['scale']})
    return out


def current_capacities(model) -> List[dict]:
    """Les capacités que la synchro a écrites dans les bancs d'un modèle (`benchmark_meta
    ['benchmarks'][…]['unified']`, aussi la vue d'une tâche secondaire, `benchmark_sync.TaskNote`), de
    la version courante seulement, une par famille ; aucune d'un banc pour une note PÉRIMÉE (la règle
    des étages inter-échelles, `benchmark_sync.is_retired`). La lecture du tirage (`lot_capacities`) et de la fiche
    de qualité (`quality_facts`).

    Puis celles d'une note RETENUE (`REMEMBERED_KEY`, 2026-12-21), pour une famille qu'aucun banc
    apparié ne donne — lues aussi quand la note de la ligne est périmée : elles sont calculées sur la
    version COURANTE de l'indice, reliée à la retirée par les modèles notés des deux (le cas même de la
    ligne qu'aucune source ne note plus)."""
    from .benchmark_sync import is_retired
    meta = getattr(model, 'benchmark_meta', None) or {}
    out, seen = [], set()
    for bench in ([] if is_retired(model) else meta.get('benchmarks') or []):
        found = bench.get('unified') if isinstance(bench, dict) else None
        # Une capacité par famille (la synchro les écrit TOUTES depuis la revérification du
        # 2026-12-20) ; une seule, sous la forme de la première écriture, se lit pareil.
        for u in (found if isinstance(found, list) else [found] if found else []):
            if u.get('version') == INDEX_VERSION and u.get('family') not in seen:
                seen.add(u.get('family'))
                out.append(u)
    for u in meta.get(REMEMBERED_KEY) or []:
        if u.get('version') == INDEX_VERSION and u.get('family') not in seen:
            seen.add(u.get('family'))
            out.append(u)
    return out


def family_language(family: str) -> str:
    """La langue d'une famille (`tâche/nature/langue`), '' pour une famille sans langue."""
    parts = str(family or '').split('/')
    return parts[2] if len(parts) > 2 else ''


#: La règle d'ÉGALITÉ de l'étage (2026-12-20, décision de Fabien sur l'avis du concile — chapeau noir,
#: k = 1) : deux capacités ne se distinguent pas quand leur écart reste sous l'écart-type de leur
#: DIFFÉRENCE (√(σa² + σb²), décision de Fabien du 2026-12-24 : « si les écart-types se superposent,
#: ils seraient considérés égaux […] la façon statistique me va bien » — jusque-là le plus grand des
#: deux ; la façon statistique est plus stricte que la superposition des barres, σa + σb), la dérive de leur famille (`stability`, ce qu'un retrait de ponts déplace un modèle) restant
#: un plancher. Une paire indiscernable se départage comme à la mesure WAMA : le moins coûteux reste,
#: l'autre s'efface (`model_selector._without_costlier_twins`, décision du 2026-12-01) — jamais au
#: hasard.
TIE_FACTOR = 1.0


class LotCapacities(NamedTuple):
    """Ce que l'étage `unified` compare : la famille, `{id(m): capacité}`, les bornes de la famille
    (`(bas, haut)`, None sans elle), et les paires `{frozenset({id(a), id(b)})}` indiscernables."""
    family: str
    values: dict
    bounds: Optional[tuple]
    ties: frozenset = frozenset()


def lot_capacities(pool, language: str = '') -> LotCapacities:
    """Ce que l'étage `unified` du tirage compare (`model_selector._quality_ladder`) : la famille qui
    note le PLUS de modèles du lot, ses capacités (`current_capacities`), ses bornes et ses égalités
    (`TIE_FACTOR`) ; vide sans elle.

    `language` (2026-12-20, décision de Fabien : « c'est le modèle qui porte ses langues […] la card
    n'a qu'à tirer les infos ») : la langue que la card déclare. Le modèle porte une capacité PAR
    langue (une famille chacune) ; la langue de la card écarte les familles d'une autre langue, une
    famille sans langue reste. Sans langue, deux familles qui notent autant de modèles : rien ne dit
    laquelle croire, l'étage s'abstient — la règle de l'échelle la plus partagée, écrite une fois
    (`benchmark_sync.most_covering`)."""
    from .benchmark_sync import most_covering
    by_family: Dict[str, dict] = {}
    entries: Dict[str, dict] = {}
    for m in pool:
        for u in current_capacities(m):
            if language and family_language(u['family']) not in ('', language):
                continue
            by_family.setdefault(u['family'], {}).setdefault(id(m), u['capacity'])
            entries.setdefault(u['family'], {}).setdefault(id(m), u)
    family = most_covering(by_family)
    if family is None:
        return LotCapacities('', {}, None)
    rows = entries[family]
    ties = noise_ties({k: (u['capacity'], u.get('se'), u.get('drift')) for k, u in rows.items()})
    any_row = next(iter(rows.values()))
    return LotCapacities(family, by_family[family], tuple(any_row['range']) if any_row.get('range')
                         else None, ties)


def noise_ties(rows: dict) -> frozenset:
    """Les paires indiscernables de `rows` (`{clé: (valeur, écart-type, plancher)}`) : deux valeurs
    dont l'écart reste sous `TIE_FACTOR` × l'écart-type de leur DIFFÉRENCE, √(σa² + σb²), ou sous le
    plus grand de leurs planchers (la dérive d'une famille de l'indice). LA règle d'égalité du tirage
    (décision du 2026-12-20, k = 1 ; l'écart-type de la différence le 2026-12-24), écrite une fois : les
    capacités de l'indice unifié (`lot_capacities`) et, depuis le 2026-12-24, les notes d'une seule
    échelle dont la source publie l'écart-type (`model_selector._quality_ladder`, l'Arena). Un
    écart-type absent compte zéro ; sans aucun, ni plancher, rien n'est égal (rien ne dit le bruit)."""
    ties = set()
    ids = sorted(rows)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            (va, sa, fa), (vb, sb, fb) = rows[a], rows[b]
            margin = TIE_FACTOR * max(math.hypot(float(sa or 0), float(sb or 0)),
                                      float(fa or 0), float(fb or 0))
            if abs(float(va) - float(vb)) < margin:
                ties.add(frozenset((a, b)))
    return frozenset(ties)
