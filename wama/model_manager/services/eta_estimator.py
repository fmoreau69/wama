"""
Estimateur d'ETA WAMA — *seeding* auto-apprenant et hardware-aware.
================================================================================

Fournit, pour un item à traiter, une estimation a priori du temps restant —
affichée IMMÉDIATEMENT (dès le chargement du modèle) par le composant commun
`WamaEta` (`seedSeconds`), au lieu d'attendre que la progression observée donne
un débit. L'estimation s'AFFINE ensuite seule avec les durées réelles mesurées.

Modèle :   ETA ≈ (chargement à froid si modèle non CHAUD) + coût fixe + per_unit × taille
           — le coût fixe et le coût par unité APPRIS ensemble (droite des moyennes mobiles,
           `_line`, 2026-10-21) dès que les tailles mesurées s'écartent ; avant, le rapport moyen.

Sources, par ordre de priorité :
  1. **Apprises** — `ModelRuntimeStat` (EMA des durées réelles), rangées par LIEU DE CALCUL
     (`compute_place`) : le matériel de cette machine — un changement de GPU repart de l'a-priori
     et réapprend —, ou, pour un modèle DISTANT, sa SOURCE (2026-10-26, décision de Fabien : la
     vitesse d'Albert ne dépend pas de la carte locale).

Un modèle CHAUD ne paie pas de chargement (`is_warm`, 2026-10-26) : un modèle distant (le
fournisseur le tient), ou un modèle RÉSIDENT selon le gouverneur, tous process confondus —
quoi que l'appelant suppose (le transcriber déclarait son modèle « non chargé » alors qu'il le
garde en mémoire depuis le 2026-09-25).
  2. **A-priori par modèle** — `AIModel.extra_info['eta']` (calibrable à la main /
     par le test nocturne) : { unit, load_seconds, per_unit_seconds }.
  3. **A-priori par domaine** — table grossière ci-dessous (suffisant en 1ʳᵉ utilisation).

Couplage model_manager : `model_key = "{source}:{model_id}"` (cf. AIModel).

L'API est défensive : aucune exception ne remonte vers les tâches/vues des apps
(en cas de souci on renvoie 0 → WamaEta n'affiche simplement pas de seed).
"""
from __future__ import annotations

import logging
from functools import lru_cache
from typing import Optional, Tuple

from wama.common.utils.request_memo import memo_per_page

logger = logging.getLogger(__name__)

# Lissage EMA : poids des runs récents (s'adapte à la dérive sans surréagir au bruit).
_EMA_ALPHA = 0.3

# A-priori GROSSIER par unité de domaine (1ʳᵉ utilisation d'un modèle, avant tout apprentissage).
# per_unit = secondes de CALCUL par unité ; load = chargement à froid du modèle.
_DEFAULT_PER_UNIT = {
    'audio_sec':  0.25,   # ASR ~4× temps réel
    'video_sec':  6.0,    # génération vidéo : ~6 s de calcul par s produite
    'megapixel':  5.0,    # génération image
    'step':       1.2,    # un pas de diffusion
    'token':      0.03,   # LLM
    'char':       0.03,   # TTS au caractère (~30 s / 1000 car.) ; calibrer par modèle si besoin
    'page':       3.0,    # OCR : ~3 s par page (extraction native ~0 → l'EMA l'apprend par backend)
    'mb':         1.5,    # conversion ffmpeg : ~1.5 s/Mo d'entrée (transcode vidéo ≫ image → EMA par type)
    'image':      0.05,   # analyse d'UNE image (photo ou image de vidéo) : un détecteur à taille
                          # d'entrée fixe coûte par image, pas par mégapixel (YOLO ramène à 640 px)
    'item':       25.0,   # générique « par élément »
}
_DEFAULT_LOAD = {
    'audio_sec':  8.0,  'video_sec': 30.0, 'megapixel': 20.0,
    'step':      20.0,  'token':      6.0, 'char':       6.0, 'page': 20.0, 'mb': 1.0, 'image': 5.0,
    'item': 15.0,
}


# ── Empreinte hardware ───────────────────────────────────────────────────────
@lru_cache(maxsize=1)
def hardware_fingerprint() -> str:
    """Identifiant court du matériel de calcul (GPU + VRAM en Go décimaux) ; 'cpu' à défaut.
    Mémoïsé : le matériel ne change pas en cours de process.

    La carte se lit par la mesure UNIQUE du gouverneur (`total_vram_gb`, `card_name`) — depuis le
    2026-12-19 : cette fonction lisait torch (`get_device_properties`), ce qui ouvrait un contexte
    CUDA dans tout processus qui enregistre un chargement d'Ollama (web, services sans modèle torch).
    Même chaîne qu'avant (mesuré : « NVIDIA GeForce RTX 4090|26GB » par les deux voies), donc les
    durées apprises restent rangées sous la même empreinte."""
    try:
        from wama.common.services.resource_governor import card_name, total_vram_gb
        gib = total_vram_gb()
        if gib:
            return f"{card_name()}|{round(gib * 1024 ** 3 / 1e9)}GB"
    except Exception:
        pass
    return "cpu"


def _remote_source(model_key: str) -> Optional[str]:
    """La SOURCE distante que nomme une clé d'ETA, ou None. Un fournisseur distant (déclaré au
    registre des sources : `external_sources.llm_engine_inventory`) peut y figurer sous trois
    formes, toutes mesurées le 2026-10-26 : la clé de catalogue d'un modèle distant
    (`albert:whisper-large-v3`), la clé PRÉFIXÉE d'un usage de ce modèle (un tour d'assistant :
    `assistant-turn:albert:gemma-4-31b-it`), ou la clé de MOTEUR d'une app — pour un distant, le
    moteur EST le fournisseur (`transcriber:albert`). Le premier segment qui nomme un fournisseur
    l'emporte ; aucune lecture de base."""
    try:
        from wama.common.external_sources import llm_engine_inventory
        remote = llm_engine_inventory()
    except Exception:
        return None
    return next((segment for segment in str(model_key or '').split(':') if segment in remote),
                None)


def compute_place(model_key: str) -> str:
    """OÙ tourne le calcul mesuré sous cette clé — la valeur sous laquelle l'ETA le range
    (`ModelRuntimeStat.hardware_fingerprint`) : la source d'un modèle DISTANT, sinon le matériel
    de cette machine (`hardware_fingerprint`). Décision de Fabien (2026-10-26) : une durée chez
    Albert dépend d'Albert et du réseau, jamais du GPU local — rangée sous lui, elle ne se
    réapprendrait pas à chaque changement de carte, et ne se partagerait pas entre un worker qui
    voit le GPU et un qui ne le voit pas (`transcriber:albert` existait sous les deux)."""
    return _remote_source(model_key) or hardware_fingerprint()


def _key_suffixes(model_key: str) -> list:
    """La clé, puis ce qu'elle porte après chaque préfixe d'usage (`assistant-turn:ollama:x` →
    `ollama:x` → `x`) : les formes sous lesquelles une clé d'ETA peut nommer un modèle du catalogue."""
    suffixes, key = [], str(model_key or '')
    while key:
        suffixes.append(key)
        key = key.partition(':')[2]
    return suffixes


def is_warm(model_key: str) -> bool:
    """Le modèle derrière cette clé est-il CHAUD — aucun chargement à payer avant de calculer ?
    Un modèle distant l'est toujours (son fournisseur le tient). Un modèle local l'est s'il est
    RÉSIDENT selon le gouverneur (`resource_governor.resident_models`, tous process confondus),
    sous sa clé de catalogue : la clé elle-même, ou la clé qu'elle porte après un préfixe
    d'usage. Une clé d'opération ou de moteur que le gouverneur ne connaît pas n'est pas chaude."""
    if _remote_source(model_key):
        return True
    try:
        from wama.common.services.resource_governor import resident_models
        resident = resident_models()
    except Exception:
        return False
    return any(key in resident for key in _key_suffixes(model_key))


@memo_per_page
def names_catalogue_model(model_key: str) -> bool:
    """La clé d'ETA nomme-t-elle un modèle du CATALOGUE (elle-même ou après un préfixe d'usage) —
    donc un modèle dont le gouverneur sait dire s'il est résident ? Une clé d'opération
    (`converter:video:gif`, `describer:summarize`) n'en nomme aucun : rien ne se charge sous elle."""
    suffixes = _key_suffixes(model_key)
    if not suffixes:
        return False
    try:
        from wama.model_manager.models import AIModel
        return AIModel.objects.filter(model_key__in=suffixes).exists()
    except Exception:
        return False


def pays_load(model_key: str, model_loaded: Optional[bool] = None) -> bool:
    """Le chargement du modèle entre-t-il dans l'estimation ? (2026-10-27, Fabien : « le gouverneur
    sait quels modèles sont chargés en vram. ça me semble juste du câblage pour que l'ETA suive
    l'état des modèles chargés »).

    - `model_loaded=True` : l'appelant SAIT le modèle résident (il vient de le mesurer) → non ;
    - un modèle CHAUD (`is_warm` : distant, ou résident selon le gouverneur) → non, quoi que
      l'appelant suppose ;
    - `model_loaded=None` : l'appelant ne sait pas — oui pour un modèle du catalogue que le
      gouverneur ne tient pas, non pour une clé d'opération, sous laquelle rien ne se charge ;
    - `model_loaded=False` : l'appelant sait qu'il faudra charger → oui.
    Jusqu'à ce jour, les vues de progression et les ETA de process SUPPOSAIENT le modèle chargé
    (`True` par défaut) : un modèle froid s'annonçait sans son chargement."""
    if model_loaded or is_warm(model_key):
        return False
    if model_loaded is None:
        return names_catalogue_model(model_key)
    return True


def make_key(source: str, model_id: str) -> str:
    """Construit le model_key du registre : '{source}:{model_id}'.

    Un `model_id` qui porte DÉJÀ le préfixe (ex. `VoiceSynthesis.tts_model` stocke la clé du
    catalogue, `synthesizer:coqui-xtts`) est rendu tel quel : jusqu'au 2026-09-29 il devenait
    `synthesizer:synthesizer:coqui-xtts`, une clé que ni le catalogue (a priori) ni l'estimation
    ne relisaient sous le même nom que l'apprentissage.

    Délègue depuis le 2026-09-29 à la brique commune `model_keys.catalog_key` : le test
    « commence par `source:` » laissait passer une clé d'une AUTRE source
    (`huggingface:org/nom` → `synthesizer:huggingface:org/nom`). Une valeur qui n'est pas un
    modèle (vide, `auto`) garde l'ancienne forme préfixée, que rien ne relit sous un autre nom.
    """
    from wama.common.utils.model_keys import AUTO, catalog_key
    model_id = str(model_id)
    if model_id in ('', AUTO):
        return f"{source}:{model_id}"
    return catalog_key(model_id, source)


# ── A-priori (modèle puis domaine) ───────────────────────────────────────────
@memo_per_page
def _apriori(model_key: str, unit: str) -> Tuple[float, float]:
    """(load_seconds, per_unit_seconds) a priori — extra_info['eta'] du modèle sinon défaut domaine."""
    load = _DEFAULT_LOAD.get(unit, _DEFAULT_LOAD['item'])
    per_unit = _DEFAULT_PER_UNIT.get(unit, _DEFAULT_PER_UNIT['item'])
    try:
        from wama.model_manager.models import AIModel
        m = AIModel.objects.filter(model_key=model_key).only('extra_info').first()
        eta = (m.extra_info or {}).get('eta') if m else None
        if isinstance(eta, dict):
            load = float(eta.get('load_seconds', load))
            per_unit = float(eta.get('per_unit_seconds', per_unit))
    except Exception:
        pass
    return load, per_unit


#: Écart relatif minimal entre les tailles apprises pour séparer le coût fixe du coût par unité :
#: en deçà, toutes les mesures parlent de la même taille et seul leur rapport a un sens.
_LINE_MIN_SPREAD = 0.1


def _line(stat) -> Optional[Tuple[float, float]]:
    """(coût fixe, coût par unité) de la droite apprise — durée = fixe + par unité × taille —, ou
    None tant que les tailles mesurées ne s'écartent pas assez (2026-10-21).

    POURQUOI. Le rapport moyen `per_unit_ema_seconds` (durée / taille) prête à chaque unité le coût
    FIXE d'un traitement mesuré sur de petites tailles : le résumé du transcriber s'apprenait
    0,53 s par seconde d'audio, et s'annonçait 75 min pour 141 min d'audio — il en a pris 12 s.
    Mesuré sur la card #2522 : 11 h annoncées au lancement, 9 min 13 s réelles. La droite garde ce que le
    rapport mélangeait ; bornée (aucun coût négatif), elle redevient le rapport quand les mesures
    ne la déterminent pas."""
    try:
        mx, my = stat.size_ema, stat.seconds_ema
        mxx, mxy = stat.size_sq_ema, stat.size_seconds_ema
        if None in (mx, my, mxx, mxy) or stat.samples < 2 or mx <= 0:
            return None
        variance = mxx - mx * mx
        if variance <= (_LINE_MIN_SPREAD * mx) ** 2:
            return None
        slope = (mxy - mx * my) / variance
        fixed = my - slope * mx
        if slope < 0:                       # plus long sur moins de matière : un coût fixe seul
            return max(my, 0.0), 0.0
        if fixed < 0:                       # la droite passerait sous zéro : par l'origine
            return 0.0, (mxy / mxx if mxx > 0 else 0.0)
        return fixed, slope
    except Exception:
        return None


def _learn_line(stat, size: float, seconds: float) -> None:
    """Met à jour les moyennes mobiles de la droite (`_line`) — 1ʳᵉ mesure brute, puis EMA."""
    x, y = float(size), float(seconds)
    first = stat.size_ema is None
    for field, value in (('size_ema', x), ('seconds_ema', y), ('size_sq_ema', x * x),
                         ('size_seconds_ema', x * y)):
        previous = getattr(stat, field)
        setattr(stat, field, value if first or previous is None
                else _EMA_ALPHA * value + (1 - _EMA_ALPHA) * previous)


@memo_per_page
def _runtime_stat(model_key: str):
    """La ligne apprise de cette clé à son lieu de calcul (`compute_place`), ou None — à LIRE seulement."""
    try:
        from wama.model_manager.models import ModelRuntimeStat
        return ModelRuntimeStat.objects.filter(
            model_key=model_key, hardware_fingerprint=compute_place(model_key)).first()
    except Exception:
        return None


def _learned_line(model_key: str) -> Optional[Tuple[float, float]]:
    """La droite apprise pour ce matériel (`_line`), ou None."""
    stat = _runtime_stat(model_key)
    return _line(stat) if stat else None


def _learned(model_key: str, unit: str) -> Optional[Tuple[Optional[float], float]]:
    """(load, per_unit) APPRIS à son lieu de calcul (`compute_place`), ou None si aucun échantillon."""
    stat = _runtime_stat(model_key)
    if stat and stat.samples >= 1:
        return stat.load_ema_seconds, stat.per_unit_ema_seconds
    return None


# ── Vitesse d'inférence d'un modèle (2026-10-11) ─────────────────────────────
# La vitesse d'un modèle n'a pas de magasin à elle : c'est son ETA APPRISE sous sa clé de
# CATALOGUE (`AIModel.model_key`, la convention de `make_key`), sur ce matériel. Le banc la
# calibre (`bench.py` : jetons d'un LLM, images d'un détecteur), les exécutions réelles l'affinent.
# Le curseur rapide/qualité la lit (`model_selector.intent_choice`) — pour TOUTES les apps : une
# app dont les modèles ne sont pas chronométrés garde le coût de repli (la VRAM).
# ⚠ Une clé d'OPÉRATION d'app (`anonymizer:blur:img`, `converter:video:gif`…) n'est pas une
# vitesse de modèle : elle mesure une tâche entière, et n'est lue par aucune comparaison.

def learned_speeds(model_keys) -> dict:
    """`{model_key: (unité, secondes par unité, échantillons)}` APPRIS pour chaque modèle à son lieu
    de calcul (`compute_place` : ce matériel, ou la source d'un modèle distant) — une requête pour le
    lot (2026-12-20, la fiche de qualité de tout le catalogue) ; un modèle jamais chronométré y est
    absent."""
    keys = list(dict.fromkeys(k for k in model_keys if k))
    if not keys:
        return {}
    try:
        from wama.model_manager.models import ModelRuntimeStat
        # Chaque clé à SON lieu de calcul : un modèle distant à sa source, un local sur ce matériel.
        places = {key: compute_place(key) for key in keys}
        rows = ModelRuntimeStat.objects.filter(
            model_key__in=keys, hardware_fingerprint__in=set(places.values()), samples__gte=1)
        return {r.model_key: (r.unit, r.per_unit_ema_seconds, r.samples) for r in rows
                if r.hardware_fingerprint == places[r.model_key]}
    except Exception:
        return {}


def learned_speed(model_key: str) -> Optional[Tuple[str, float, int]]:
    """(unité, secondes par unité, échantillons) APPRIS pour ce modèle à son lieu de calcul, ou
    None (`learned_speeds` pour un seul modèle)."""
    return learned_speeds([model_key]).get(model_key)


def comparable_speeds(model_keys) -> dict:
    """`{model_key: secondes par unité}` APPRISES sur ce matériel pour TOUT le lot, ou {} s'il
    n'est pas comparable : un modèle sans mesure, ou deux unités différentes (des secondes par
    jeton et par image ne se rangent pas ensemble). Règle de lot de l'échelle des signaux : on
    ne compare pas un modèle chronométré à un modèle qui ne l'est pas."""
    keys = list(dict.fromkeys(k for k in model_keys if k))
    found = learned_speeds(keys)
    if not keys or set(found) != set(keys) or len({unit for unit, _s, _n in found.values()}) != 1:
        return {}
    return {key: seconds for key, (_unit, seconds, _n) in found.items()}


# ── API publique ─────────────────────────────────────────────────────────────
def estimate(model_key: str, size: float = 1.0, unit: str = 'item',
             model_loaded: Optional[bool] = False,
             fallback_seconds: Optional[float] = None) -> float:
    """
    Estimation (secondes) du temps TOTAL de traitement d'un item.

    Args:
        model_key        : "{source}:{model_id}" (cf. make_key).
        size             : grandeur du domaine (s d'audio/vidéo, mégapixels, steps, tokens…). 1 par défaut.
        unit             : nom de la grandeur (clé de _DEFAULT_*). Cohérent avec record_run.
        model_loaded     : ce que l'appelant SAIT de la résidence du modèle — True (résident),
                           False (à charger), None (il ne sait pas : le gouverneur tranche). Un
                           modèle CHAUD ne paie jamais de chargement — règle `pays_load`.
        fallback_seconds : estimation a priori PROPRE à l'app (heuristique statique) utilisée au
                           démarrage à froid — AVANT tout apprentissage — à la place de l'a-priori
                           générique par domaine. Dès qu'un run réel est enregistré, l'appris prime.

    Returns:
        Secondes estimées (>= 0). 0 si rien d'exploitable (WamaEta n'affichera pas de seed).
    """
    try:
        s = float(size) if size and float(size) > 0 else 1.0
        learned = _learned(model_key, unit)
        fixed = 0.0
        if learned is not None:
            load, per_unit = learned
            if load is None:
                load, _ = _apriori(model_key, unit)
            line = _learned_line(model_key)
            if line is not None:
                fixed, per_unit = line
        elif fallback_seconds is not None:
            # Cold-start : l'app fournit sa propre estimation (déjà un total, GPU chaud).
            return max(float(fallback_seconds), 0.0)
        else:
            load, per_unit = _apriori(model_key, unit)
            # Un chargement MESURÉ (enveloppe des backends, Ollama) vaut mieux que l'a priori, même
            # avant le premier traitement appris (2026-12-13).
            load = _learned_switch(model_key)[0] or load

        secs = fixed + per_unit * s
        if load and pays_load(model_key, model_loaded):
            secs += load
        return max(secs, 0.0)
    except Exception:
        return float(fallback_seconds) if fallback_seconds else 0.0


def record_run(model_key: str, size: float, unit: str = 'item',
               process_seconds: float = 0.0, load_seconds: Optional[float] = None,
               user=None, catalogue_key: Optional[str] = None) -> None:
    """
    Enregistre une exécution RÉELLE pour affiner l'estimation (EMA, par hardware).

    Args:
        process_seconds : durée de TRAITEMENT mesurée (hors chargement).
        load_seconds    : durée de CHARGEMENT à froid mesurée ; None si le modèle était déjà résident.
        user            : le propriétaire de l'élément. Un compte de TEST n'apprend rien
                          (`nightly_tests.is_test_account`) : ses entrées sont des témoins
                          synthétiques — une image de 8×8 px rapportée au mégapixel a donné
                          828 338 s/Mpx à l'anonymizer (mesuré le 2026-09-29).
        catalogue_key   : le MODÈLE du catalogue qui a calculé, quand `model_key` est une clé
                          d'opération plus fine (`enhancer:img:<id>:x4`, `imager:img:<id>`). Sa
                          vitesse s'apprend aussi sous sa clé de catalogue, celle que le tirage lit
                          (`comparable_speeds`) — dans la même unité seulement : une ligne déjà
                          apprise dans une autre (un banc, une autre nature de média) n'est pas
                          mélangée (2026-12-19, `WAMA_QUALITE §10.13` M4).
    """
    if user is not None:
        try:
            from wama.common.services.nightly_tests import is_test_account
            if is_test_account(user):
                logger.debug("record_run ignoré (%s) : compte de test", model_key)
                return
        except Exception:
            pass
    try:
        _learn(model_key, size, unit, process_seconds, load_seconds)
    except Exception as e:
        logger.debug("record_run ETA ignoré (%s): %s", model_key, e)
    if catalogue_key and catalogue_key != model_key:
        try:
            from wama.model_manager.models import AIModel
            if AIModel.objects.filter(model_key=catalogue_key).exists():
                _learn(catalogue_key, size, unit, process_seconds, None, keep_unit=True)
        except Exception as e:
            logger.debug("vitesse du modèle ignorée (%s): %s", catalogue_key, e)


def _learn(key: str, size: float, unit: str, process_seconds: float,
           load_seconds: Optional[float], keep_unit: bool = False) -> None:
    """UNE règle d'apprentissage d'une ligne `ModelRuntimeStat` : EMA par unité, chargement, droite
    (coût fixe + par unité), échantillons — pour la clé de l'appel et pour la ligne du MODÈLE
    (`record_run`, `catalogue_key`). `keep_unit` : rien si la ligne est déjà apprise dans une autre
    unité (la ligne du modèle, qu'un banc ou une autre nature de média a pu remplir)."""
    from wama.model_manager.models import ModelRuntimeStat
    s = float(size) if size and float(size) > 0 else 1.0
    per_unit_sample = max(float(process_seconds), 0.0) / s
    stat, _ = ModelRuntimeStat.objects.get_or_create(
        model_key=key, hardware_fingerprint=compute_place(key), defaults={'unit': unit})
    if keep_unit and stat.samples and stat.unit != unit:
        return
    stat.unit = unit
    # per_unit : 1ʳᵉ mesure = valeur brute, ensuite EMA.
    stat.per_unit_ema_seconds = (
        per_unit_sample if stat.samples == 0
        else _EMA_ALPHA * per_unit_sample + (1 - _EMA_ALPHA) * stat.per_unit_ema_seconds
    )
    # Un modèle DISTANT n'a pas de chargement à apprendre : ce qu'un backend mesurerait là
    # (ouvrir un client, poser une clé) n'est pas le chargement d'un modèle (2026-10-26).
    if load_seconds is not None and not _remote_source(key):
        ls = max(float(load_seconds), 0.0)
        stat.load_ema_seconds = (
            ls if stat.load_ema_seconds is None
            else _EMA_ALPHA * ls + (1 - _EMA_ALPHA) * stat.load_ema_seconds
        )
    # La droite (coût fixe + par unité) : l'estimation la lit dès que les tailles s'écartent.
    _learn_line(stat, s, max(float(process_seconds), 0.0))
    stat.samples = stat.samples + 1
    stat.save()


# ── Chargement et déchargement d'un MODÈLE (2026-12-13, ordonnanceur de lot) ─────────────────
# Le coût d'un changement de modèle — décharger celui qui est là, charger le suivant — est ce que
# l'ordonnanceur de lot économise (`WAMA_APP_GENERATION_ROUTE §10.6` 4.5). Il se mesure UNE fois,
# là où un modèle se charge : l'enveloppe commune des backends (`backends/base._wrap_load`,
# `_wrap_unload`) pour un modèle chargé dans le processus, la réponse d'Ollama
# (`ollama_host.learn_load`, son `load_duration`) pour un modèle servi par l'hôte. Rangé sous la
# clé de CATALOGUE du modèle, à son lieu de calcul — la ligne où `record_run` range sa vitesse.

#: En deçà, une durée de chargement ne mesure pas un chargement : un modèle déjà résident (Ollama :
#: quelques ms de re-attachement), ou un backend PARESSEUX dont `load()` ne retient qu'un nom et
#: charge au premier traitement. Borne posée, pas mesurée (née au banc, 2026-10) : un chargement
#: réel de poids se compte en secondes.
COLD_LOAD_FLOOR_S = 1.0


def _learn_switch(model_key: str, field: str, seconds: float) -> None:
    """Moyenne mobile de `field` (chargement ou déchargement) pour `model_key`, sur son lieu de
    calcul. Un modèle DISTANT n'apprend rien : son fournisseur le tient. Ne lève jamais."""
    if not model_key or _remote_source(model_key):
        return
    try:
        from wama.model_manager.models import ModelRuntimeStat
        value = max(float(seconds), 0.0)
        stat, _ = ModelRuntimeStat.objects.get_or_create(
            model_key=model_key, hardware_fingerprint=compute_place(model_key),
            defaults={'unit': 'item'})
        previous = getattr(stat, field)
        setattr(stat, field, value if previous is None
                else _EMA_ALPHA * value + (1 - _EMA_ALPHA) * previous)
        stat.save(update_fields=[field, 'updated_at'])
    except Exception as e:
        logger.debug("%s ignoré (%s): %s", field, model_key, e)


def record_load(model_key: str, seconds: Optional[float]) -> None:
    """Un chargement RÉEL de `model_key` qui a pris `seconds` — ignoré sous `COLD_LOAD_FLOOR_S`."""
    if seconds is None or float(seconds) < COLD_LOAD_FLOOR_S:
        return
    _learn_switch(model_key, 'load_ema_seconds', seconds)


def record_unload(model_key: str, seconds: Optional[float]) -> None:
    """Un déchargement de `model_key` qui a pris `seconds` (rendre la mémoire, vider le cache)."""
    if seconds is None:
        return
    _learn_switch(model_key, 'unload_ema_seconds', seconds)


def _learned_switch(model_key: str) -> Tuple[Optional[float], Optional[float]]:
    """(chargement, déchargement) APPRIS pour `model_key` à son lieu de calcul — None pour
    l'inconnu."""
    try:
        from wama.model_manager.models import ModelRuntimeStat
        stat = ModelRuntimeStat.objects.filter(
            model_key=model_key, hardware_fingerprint=compute_place(model_key)).first()
        if stat:
            return stat.load_ema_seconds, stat.unload_ema_seconds
    except Exception:
        pass
    return None, None


def switch_seconds(model_key: str, unit: str = 'item',
                   measured_only: bool = False) -> Tuple[float, float]:
    """(chargement, déchargement) de `model_key`, en secondes — ce que coûte de l'amener, puis de le
    rendre. Appris d'abord ; à défaut, le chargement a priori (`_apriori` : catalogue, puis domaine
    de `unit`) et un déchargement nul — sauf `measured_only` (2026-12-23, la durée max d'une étape) :
    0 pour ce qui n'a jamais été mesuré. Un modèle distant ne coûte rien : (0, 0)."""
    if not model_key or _remote_source(model_key):
        return 0.0, 0.0
    load, unload = _learned_switch(model_key)
    if load is None and not measured_only:
        load, _ = _apriori(model_key, unit)
    return float(load or 0.0), float(unload or 0.0)


def shift_speed(model_key: str, delta: float, unit: str, floor: float = 0.0) -> bool:
    """Déplace la vitesse apprise de `model_key` de `delta` secondes par unité (un réglage du moteur a
    changé, `engine_tuning`), jamais sous `floor` ; ses échantillons et son chargement restent. La droite
    se déplace comme si chaque passage avait duré `delta × taille` de plus. Faux : rien d'appris dans cette
    unité, rien à déplacer."""
    from django.db import transaction
    from wama.model_manager.models import ModelRuntimeStat
    with transaction.atomic():
        stat = ModelRuntimeStat.objects.select_for_update().filter(
            model_key=model_key, hardware_fingerprint=compute_place(model_key), unit=unit, samples__gte=1).first()
        if stat is None:
            return False
        delta = max(delta, min(floor - stat.per_unit_ema_seconds, 0.0))
        stat.per_unit_ema_seconds += delta
        if stat.size_ema is not None:
            stat.seconds_ema += delta * stat.size_ema
            stat.size_seconds_ema += delta * stat.size_sq_ema
        stat.save()
    return True


def relearn_speed(model_key: str, measures, unit: str) -> int:
    """RÉAPPREND la vitesse de `model_key` de zéro, sur `measures` (`[(taille, secondes de travail), …]`,
    dans l'ordre), par la règle d'apprentissage de tous (`_learn`) : ce qui était appris décrivait autre
    chose — un moteur entendu phrase par phrase. Son chargement et son déchargement, eux, restent. Rend le nombre de mesures ; aucune ne change rien."""
    from django.db import transaction
    from wama.model_manager.models import ModelRuntimeStat
    measures = [(size, seconds) for size, seconds in measures if size and seconds]
    if not measures:
        return 0
    with transaction.atomic():
        ModelRuntimeStat.objects.filter(model_key=model_key, hardware_fingerprint=compute_place(model_key)) \
            .update(samples=0, per_unit_ema_seconds=0.0, size_ema=None, seconds_ema=None,
                    size_sq_ema=None, size_seconds_ema=None)
        for size, seconds in measures:
            _learn(model_key, size, unit, seconds, None)
    return len(measures)


def relearn_lines_from_runs(apply: bool = False) -> dict:
    """Amorce la droite (`_line`) des clés de PROCESS qui n'en ont pas encore, depuis les lignes
    d'exécution gardées (`ProcessRun` : durée mesurée + taille `eta_size_s`), dans l'ordre où elles
    ont tourné — un geste unique, le jour où la droite est née (2026-10-21) : sans lui, chaque
    clé attendrait deux nouvelles mesures de tailles différentes. Une clé qui a déjà sa droite
    n'est jamais rejouée (aucune mesure comptée deux fois). Rend `{clé: mesures rejouées}` ;
    `apply=False` ne fait que compter."""
    from django.apps import apps
    from wama.common.models import ProcessRun
    from wama.common.services.process_pipeline import process_of_function
    from wama.common.services.process_runs import ETA_SIZE_KEY, process_eta
    from wama.model_manager.models import ModelRuntimeStat

    pending: dict = {}
    for row in ProcessRun.objects.filter(status='SUCCESS', duration_s__isnull=False) \
            .order_by('finished_at').iterator():
        size = (row.output_summary or {}).get(ETA_SIZE_KEY)
        pipeline, spec = process_of_function(row.process_key)
        if not size or spec is None:
            continue
        try:
            item = apps.get_model(pipeline.app, row.object_type).objects.filter(
                pk=row.object_id).first()
        except LookupError:
            item = None
        eta = process_eta(spec, item) if item is not None else None
        if not eta:
            continue
        # La règle de `record_run` : un compte de TEST n'apprend rien (ses témoins de 8×8 px).
        from wama.common.services.nightly_tests import is_test_account
        if getattr(item, 'user', None) is not None and is_test_account(item.user):
            continue
        pending.setdefault(eta[0], []).append((float(size), float(row.duration_s)))
    replayed = {}
    for key, runs in pending.items():
        stat = ModelRuntimeStat.objects.filter(model_key=key,
                                               hardware_fingerprint=compute_place(key)).first()
        if stat is None or stat.size_ema is not None:
            continue
        replayed[key] = len(runs)
        if apply:
            for size, seconds in runs:
                _learn_line(stat, size, seconds)
            stat.save(update_fields=['size_ema', 'seconds_ema', 'size_sq_ema', 'size_seconds_ema'])
    return replayed
