"""
Indice de qualité A PRIORI d'un modèle — pour choisir autrement que « le plus gros qui tient ».

POURQUOI. `select_model()` classait les candidats par `vram_gb` : son helper s'appelle encore
`_best_by_vram` et son docstring assimile « le plus gros » à « la meilleure qualité ». C'est faux,
et un cas réel du catalogue le montre — `qwen3.6:35b` est un MoE qui active **8 experts sur 256** :

    qualité         ≈ 36 Md de paramètres      (il raisonne comme un gros modèle)
    coût de calcul  ≈ ~3 Md actifs             (il répond comme un petit)
    VRAM            = 22 Go                    (tous les experts doivent résider)

Trois grandeurs distinctes que la taille seule écrase en une. Trier par VRAM se trompe sur deux
axes sur trois, et c'est ce qui fait qu'« un modèle plus petit est parfois meilleur ».

CE QUE CET INDICE EST — et n'est pas.
  • A PRIORI : dérivé de propriétés STRUCTURELLES déclarées par le fournisseur (nombre de
    paramètres, fenêtre de contexte, quantification). Aucun benchmark n'est scrapé, aucune
    réputation n'est inventée.
  • RELATIF au catalogue : il sert à ORDONNER des candidats entre eux, pas à affirmer qu'un
    modèle « vaut 62/100 » dans l'absolu.
  • REMPLAÇABLE : dès qu'une mesure interne existera, elle devra primer. Le champ
    `AIModel.quality_index` accepte donc une valeur posée à la main.

⚠ CONTRAINTE HÉRITÉE DE `common/utils/qc.py` (garde-fou n°2, ROADMAP §16.5) : le score du QC est
un signal **relatif** de régression, à escalader vers l'humain — « JAMAIS un gate absolu
d'acceptation automatique ». Brancher un jour le QC ici ne devra donc pas transformer une mesure
relative en classement absolu : ce sera un signal d'ordre parmi d'autres, pas un verdict.

CE QUI N'EST VOLONTAIREMENT PAS DANS L'INDICE.
  • La récence de famille (`qwen3.6 > qwen3.5`). Elle n'a de sens qu'À L'INTÉRIEUR d'une famille :
    comparer « 3.6 » à « gemma 4 » n'a aucun sens, et un bonus global classerait gemma4 au-dessus
    de qwen3.6 sur un simple numéro. C'est la PROSPECTION qui porte ce signal (elle propose le
    successeur), pas le classement de l'installé.

RÉVISION 2026-08-19 (décision Fabien) — les paramètres ACTIFS entrent dans l'axe qualité.
  L'hypothèse d'origine (« un MoE raisonne comme un gros modèle » → crédité de ses paramètres
  TOTAUX) a été prise en défaut par le réel : elle classait qwen3.6:35b (MoE 8/256, 1,12 Md
  actifs) au-dessus de qwen3.8 (27,3 Md DENSES), à rebours du jugement de qualité constaté.
  L'indice retient désormais les paramètres EFFECTIFS = moyenne géométrique √(totaux × actifs)
  (heuristique usuelle d'équivalent dense d'un MoE) : un dense est inchangé (actifs = totaux),
  un MoE est ramené entre ses actifs et ses totaux. Limite ASSUMÉE : sur une sparsité extrême
  (8/256), l'√ pénalise peut-être trop — c'est toujours de l'a priori, et la contrainte d'en
  tête reste entière : une mesure (interne, ou benchmark tiers confronté) devra PRIMER.
  Les actifs restent AUSSI exposés séparément (`params_active_b`) comme axe de COÛT.

RÉVISION 2026-12-23 (décision de Fabien : « garde la fiche structurelle et calibre sur les notes
  sourcées » ; sa question : « faut-il vraiment pénaliser les MoE ? ») — LA MESURE A TRANCHÉ, un MoE
  vaut ses paramètres TOTAUX sur l'axe qualité. Calibrage (`characteristics_calibration`) sur les
  notes brutes des bancs tiers dont les modèles publient leur taille au nom, une échelle à la fois :
      arena_elo_text      92 modèles (21 MoE)   R² totaux 0,39 · √ 0,22 · actifs 0,04
      arena_elo_vision    26 modèles (6 MoE)    R² totaux 0,21 · √ 0,07 · actifs 0,01
      indice unifié LLM   12 modèles (4 MoE)    corrélation totaux 0,26 · √ −0,02 · actifs −0,27
  Sur les trois, créditer les totaux prédit le mieux, la √ moins bien, les actifs le moins bien ;
  l'exposant laissé libre sort même NÉGATIF (un MoE fait mieux que ses totaux ne le prédisent — la
  génération récente des MoE s'y mêle, d'où le choix de zéro et non d'un bonus). Le cas du 2026-08-19
  (qwen3.6:35b au-dessus de qwen3.8) se tranche désormais par les notes sourcées, qui classent les
  LLM avant l'a priori (mesuré le 2026-12-23 : aucun tirage ne change, les 24 qui considèrent le seul
  MoE local se classent à l'indice unifié ou à la mesure WAMA). L'exposant vit dans
  `MOE_ACTIVE_EXPONENT` ; `manage.py unified_index --characteristics` le remesure.
"""
from __future__ import annotations

import math
import re

#: Pénalité (points d'indice) par niveau de quantification. À nombre de paramètres égal, une
#: quantification agressive dégrade la qualité — Q2 est nettement en dessous de Q8, F16 est la
#: référence non dégradée. Valeurs indicatives, ordonnées : c'est l'ORDRE qui compte, pas l'échelle.
QUANT_PENALTY = {
    'F32': 2.0, 'F16': 2.0, 'BF16': 2.0,
    'Q8': 0.0, 'Q6': -1.0, 'Q5': -2.0, 'Q4': -3.0, 'Q3': -5.0, 'Q2': -8.0,
}

#: Contexte de référence (tokens) au-delà duquel on accorde un bonus logarithmique.
REFERENCE_CONTEXT = 8192

#: L'exposant des paramètres ACTIFS dans l'équivalent dense d'un MoE : totaux^(1−k) × actifs^k.
#: 0 = le MoE vaut ses totaux, 0,5 = la √ de la révision du 2026-08-19, 1 = ses actifs. MESURÉ le
#: 2026-12-23 par `characteristics_calibration` : 0 prédit le mieux sur toutes les échelles qui
#: comptent assez de MoE (en-tête, révision du 2026-12-23).
MOE_ACTIVE_EXPONENT = 0.0


def _quant_level(label: str) -> str:
    """'Q4_K_M' → 'Q4' · 'F16' → 'F16' · inconnu → ''."""
    m = re.match(r'^(F32|BF16|F16|Q\d)', (label or '').upper())
    return m.group(1) if m else ''


def params_in_billions(label: str) -> float | None:
    """'36.0B' → 36.0 · '8.0B' → 8.0 · '' → None. Tolère 'M' (millions)."""
    m = re.match(r'^\s*([\d.]+)\s*([BM])', (label or '').upper())
    if not m:
        return None
    val = float(m.group(1))
    return val if m.group(2) == 'B' else val / 1000.0


def apriori_quality_index(*, params_b: float | None, context_length: int | None = None,
                   quantization: str = '', params_active_b: float | None = None) -> float | None:
    """
    Indice a priori, croissant avec la capacité. None si le signal principal manque.

    Composition (chaque terme est borné pour qu'aucun ne domine seul) :
      • paramètres EFFECTIFS, en log2 — totaux^(1−k) × actifs^k pour un MoE, k =
        `MOE_ACTIVE_EXPONENT` (mesuré : 0, le MoE vaut ses totaux — révision du 2026-12-23, la √
        de celle du 2026-08-19 prédisait moins bien), les totaux seuls pour un dense ; un 70B
        n'est pas 9× meilleur qu'un 8B ;
      • fenêtre de contexte, en log2 du rapport à la référence ;
      • quantification, en pénalité additive.

    `params_active_b` absent ou ≥ `params_b` → modèle traité comme dense (inchangé).

    Retourne None plutôt que 0 quand `params_b` est inconnu : un indice absent doit se distinguer
    d'un indice nul, sinon le tri traite « inconnu » comme « mauvais ».
    """
    if not params_b or params_b <= 0:
        return None
    effective = params_b
    if params_active_b and 0 < params_active_b < params_b:
        effective = params_b ** (1.0 - MOE_ACTIVE_EXPONENT) * params_active_b ** MOE_ACTIVE_EXPONENT
    score = 10.0 * math.log2(effective)
    if context_length and context_length > REFERENCE_CONTEXT:
        score += 2.0 * math.log2(context_length / REFERENCE_CONTEXT)
    score += QUANT_PENALTY.get(_quant_level(quantization), 0.0)
    return round(score, 2)


#: A PRIORI DÉCLARÉS, AVEC LEUR SOURCE (2026-10-03, décision de Fabien) — pour les modèles que
#: l'a priori STRUCTUREL ne sait pas noter (des paramètres ne disent rien d'un modèle de musique
#: face à un autre d'une autre architecture) et qu'aucun banc tiers lisible par machine ne couvre.
#: Mesuré ce jour-là : aucun des six modèles de musique ne portait de signal de qualité, le tirage
#: classait donc par VRAM — MiniMax-Music3 (13 Go) devant YuE2 (8,8 Go).
#:
#: ⚠ LES VALEURS NE SE LISENT QU'ENTRE MODÈLES D'UNE MÊME TÂCHE (le tirage borne son lot par
#: tâche) ; un modèle NON NOTÉ du lot est écarté du classement par la sélection, d'où une table
#: qui couvre la tâche ENTIÈRE ou rien. Une mesure (banc tiers confronté, mesure interne) PRIME
#: dès qu'elle existe : cette table est l'étage le plus bas de l'échelle des signaux.
#: Clé = `model_key` du catalogue ; valeur = (indice, source DATÉE).
_SONGBENCH = ("SongBench Avg ×10, WildSongBench 192 prompts — fiche m-a-p/YuE2-3B du 2026-09-12 "
              "(AUTO-ÉVALUATION des auteurs de YuE2)")
DECLARED_PRIORS = {
    # text-to-music — chansons : le banc publié les mesure sur UNE échelle.
    'huggingface:m-a-p/YuE2-3B': (67.32, f"{_SONGBENCH} : 6,7316"),
    'composer:minimax-music3': (62.83, f"{_SONGBENCH} : MiniMax Music 3 6,2830 — mesuré sur le "
                                       f"modèle d'origine, servi ici en GGUF Q8 (borne haute)"),
    'huggingface:ACE-Step/Ace-Step1.5': (60.12, f"{_SONGBENCH} : ACE-Step 1.5 6,0118"),
    # text-to-music — MusicGen : INSTRUMENTAL, hors de SongBench (qui juge des chansons). Seul
    # appui comparatif lisible : les votes humains de Music Arena (CC-BY-4.0, parquet converti,
    # lu le 2026-10-03 ; les mois 2026-04 à 07 n'étaient pas lisibles). PEU de duels : ce sont des
    # RANGS, pas des mesures — à remplacer dès qu'un banc couvre ces modèles.
    # Corroboré le 2026-10-05 (sans valeur changée) : classement INSTRUMENTAL d'Artificial
    # Analysis (page web, votes humains ; son API n'a pas de catégorie musique) — MusicGen 881
    # contre MiniMax Music 3.0 1000, l'ordre déclaré ici (WAMA_QUALITE §étage a priori).
    'composer:musicgen-medium': (60.12, "Music Arena 2026-03 : 22 duels contre acestep-1.5-turbo, "
                                        "8 victoires contre 6 (8 « mauvais tous deux ») — aucune "
                                        "différence mesurable : même rang qu'ACE-Step 1.5 (lu le "
                                        "2026-10-03)"),
    'composer:musicgen-melody': (60.12, "variante 1,5 B de musicgen-medium conditionnée par la "
                                        "mélodie — même rang (2026-10-03, pas de duel publié)"),
    'composer:musicgen-small': (57.62, "Music Arena 2025-09 → 2026-02 : 51 duels contre "
                                       "musicgen-medium, 5 victoires contre 10 — rang INFÉRIEUR ; "
                                       "l'écart (−2,5) est un CHOIX, non mesuré (2026-10-03)"),
}


def declared_prior(model_key: str) -> float | None:
    """L'indice a priori DÉCLARÉ pour ce modèle (`DECLARED_PRIORS`), None sinon."""
    entry = DECLARED_PRIORS.get(model_key or '')
    return entry[0] if entry else None


# ── DÉFAUTS MESURÉS (2026-10-28, décision de Fabien) ──────────────────────────────────────────
# Un modèle dont une mesure de WAMA établit qu'il rend un résultat FAUX sans le dire reste AFFICHÉ
# dans les selects, GRISÉ avec sa raison (lister n'est pas pouvoir choisir, `INPUT_MODEL_MATCHING
# §2`), et sort du tirage automatique — comme un modèle sans backend (`backend_missing`), lu aux
# deux mêmes endroits (`model_selector.select_model`, `get_registry_models`).
#
# LA MESURE PROPOSE, UN ADMINISTRATEUR VALIDE (`ROADMAP §16.5`, garde-fou n°2 : un score de
# qualité est un signal RELATIF à escalader vers l'humain, jamais un gate automatique). Chaîne :
# une mesure sans référence (`result_evaluation.run_checks`) prend un modèle en défaut sur un audio
# qu'un autre a bien couvert (`defect_evidence`) → un manifeste `model` portant `quality.defect`
# entre dans « Propositions à valider » (`propose_defect`) → l'administrateur valide → le défaut
# est projeté sur la ligne du catalogue (`extra_info['quality_defect']`, clé collante du sync) et
# lu ici. Le DÉGRISAGE est la révocation du manifeste (`un_write_back_model`).

#: Avance minimale de l'autre modèle, sur le même audio, pour qu'une mesure en prenne un en défaut :
#: sous elle, l'écart tient de la mesure (le même audio couvert à 0,72 et à 0,78 ne dit rien).
DEFECT_MARGIN = 0.15


def declared_defect(model) -> tuple[str, str] | None:
    """(libellé court, raison) du défaut MESURÉ et VALIDÉ que la ligne du catalogue porte
    (`extra_info['quality_defect']`, projeté par le manifeste `model`), None sinon."""
    defect = (getattr(model, 'extra_info', None) or {}).get('quality_defect') or {}
    if defect.get('label') and defect.get('reason'):
        return defect['label'], defect['reason']
    return None


def defect_evidence(model_key: str) -> list:
    """Les cas où une mesure sans référence prend `model_key` en défaut : sur le MÊME audio (son
    empreinte, `input` de la mesure) et avec les MÊMES réglages (la photo de la ligne, le champ du
    modèle mis à part), il passe sous le seuil quand un autre modèle le franchit avec au moins
    `DEFECT_MARGIN` d'avance. Le modèle seul change : l'écart est le sien, pas celui d'un filtre ou
    d'un prétraitement de notre côté. Lu sur les lignes d'exécution (la dernière mesure de chaque
    card). Ne comptent que les mesures qui se DÉCLARENT comparables d'un modèle à l'autre
    (`Check.compares_models`) et portent un `defect_label`, et que des modèles du catalogue (une
    ligne ancienne porte « auto », pas le modèle tiré)."""
    import json

    from wama.common.models import JOB_SUCCESS, ProcessRun
    from wama.common.services.result_evaluation import CHECKS
    from wama.common.utils.auto_model import catalog_fields
    from wama.model_manager.models import AIModel

    comparable = [k for k, c in CHECKS.items() if c.compares_models and c.defect_label]
    if not comparable:
        return []
    groups: dict = {}
    model_fields: dict = {}
    rows = list(ProcessRun.objects.filter(status=JOB_SUCCESS, output_summary__has_key='checks')
                .exclude(model_key='')
                .only('app', 'object_id', 'model_key', 'settings_snapshot', 'output_summary'))
    known = set(AIModel.objects.filter(model_key__in={r.model_key for r in rows})
                .values_list('model_key', flat=True))
    for row in rows:
        if row.model_key not in known:
            continue
        if row.app not in model_fields:
            model_fields[row.app] = {f.get('name') for f in catalog_fields(row.app)}
        settings = {k: v for k, v in (row.settings_snapshot or {}).items()
                    if k not in model_fields[row.app]}
        signature = json.dumps(settings, sort_keys=True, default=str)
        for check in (row.output_summary or {}).get('checks') or []:
            if not (check.get('key') in comparable and check.get('input')
                    and isinstance(check.get('value'), (int, float))):
                continue
            groups.setdefault((row.app, check['key'], check['input'], signature), []).append(
                (row, check))
    evidence = []
    for (app, key, _input, _signature), runs in groups.items():
        others = [(r, c) for r, c in runs if r.model_key != model_key and not c.get('short')]
        if not others:
            continue
        best_row, best = max(others, key=lambda rc: rc[1]['value'])
        for row, check in runs:
            if (row.model_key == model_key and check.get('short')
                    and best['value'] - check['value'] >= DEFECT_MARGIN):
                evidence.append({'check': key, 'app': app, 'object_id': row.object_id,
                                 'value': check['value'], 'other_model': best_row.model_key,
                                 'other_object_id': best_row.object_id,
                                 'other_value': best['value']})
    return evidence


def propose_defect(model_key: str):
    """PROPOSE à un administrateur le défaut que les mesures établissent pour `model_key` — un
    manifeste `model` portant `quality.defect`, dans « Propositions à valider » — et rend la
    proposition, ou None : aucune preuve, défaut déjà validé, ou une AUTRE proposition en attente
    pour ce modèle (celle d'un rôle, qu'on n'écrase pas). La sienne en attente est RAFRAÎCHIE avec
    toutes les preuves du moment. Appelé par `run_checks` à chaque mesure sous le seuil : une
    proposition rejetée ne revient qu'avec une NOUVELLE mesure qui prend le modèle en défaut."""
    from django.utils import timezone

    from wama.common.manifests import proposals
    from wama.common.manifests.builtin.model import extract_model
    from wama.common.services.result_evaluation import CHECKS
    from wama.model_manager.models import AIModel

    row = AIModel.objects.filter(model_key=model_key).first()
    other = proposals.pending('model').filter(key=model_key).exclude(source__ref__startswith='mesure:')
    if row is None or declared_defect(row) or other.exists():
        return None
    evidence = defect_evidence(model_key)
    if not evidence:
        return None
    check = CHECKS[evidence[0]['check']]
    names = dict(AIModel.objects.filter(model_key__in={e['other_model'] for e in evidence})
                 .values_list('model_key', 'name'))
    pct = lambda v: round(v * 100)  # noqa: E731
    cases = '; '.join(f"#{e['object_id']} {pct(e['value'])} % contre {pct(e['other_value'])} % pour "
                      f"{names.get(e['other_model'], e['other_model'])} (#{e['other_object_id']})"
                      for e in evidence[:5])
    manifest = extract_model(model_key)
    manifest['body']['quality'] = {'defect': {
        'label': check.defect_label,
        'reason': (f"Écarté : {check.label.lower()} — {pct(evidence[0]['value'])} % seulement sur un "
                   f"audio qu'un autre modèle couvre à {pct(evidence[0]['other_value'])} %, avec les "
                   f"mêmes réglages ({len(evidence)} cas)."),
        'source': (f"mesure « {check.label} » sur les lignes d'exécution, "
                   f"{timezone.now():%Y-%m-%d} : {cases}"),
    }}
    return proposals.propose(manifest, origin=f"mesure:{check.key}")


def active_params_b(params_b: float | None, total_experts, active_experts) -> float | None:
    """
    Paramètres réellement activés par jeton, en milliards — axe de COÛT, pas de qualité.

    Pour un MoE, seule une fraction des experts est routée par jeton. L'approximation retenue
    borne le résultat par le bas : les couches d'attention restent denses, donc le coût réel est
    supérieur au produit brut. Mieux vaut une borne basse explicite qu'un chiffre faussement précis.
    Dense (pas d'experts déclarés) → `params_b` inchangé.
    """
    if not params_b:
        return None
    try:
        total, active = int(total_experts or 0), int(active_experts or 0)
    except (TypeError, ValueError):
        return params_b
    if total <= 0 or active <= 0 or active >= total:
        return params_b
    return round(params_b * (active / total), 2)


# ── LA FICHE STRUCTURELLE (2026-12-23, décision de Fabien : « garde la fiche structurelle ») ──────
# Ce que WAMA sait de la STRUCTURE d'un modèle local, d'où qu'il le tienne — une lecture, deux
# magasins déjà tenus par la découverte : la fiche d'Ollama (`/api/show`, écrite dans `capabilities`
# par `model_registry`) et le relevé des en-têtes des poids du Hub (`extra_info['weights']
# ['precision'][rôle]['params']`, `model_sync`). Rien n'est recopié : la fiche se LIT.

#: Les clés structurelles de `capabilities` (déclarées au vocabulaire, `model_capabilities`).
STRUCTURAL_CAPABILITIES = ('params_total_b', 'params_active_b', 'params_active_declared',
                           'experts_total', 'experts_active', 'architecture', 'context_length')


def structural_fiche(model) -> dict:
    """La fiche structurelle d'un modèle : `{params_total_b, params_active_b, experts_total,
    experts_active, architecture, context_length, quantization, source}`, les seules clés connues ;
    `{}` quand rien n'est relevé. `source` dit d'où viennent les paramètres : `ollama` (sa fiche) ou
    `weights` (les en-têtes des poids, somme des composants). `params_active_declared` : les actifs
    sont ceux que le tag publie (« 35b-a3b ») ; absent, ils sont estimés par le ratio d'experts
    (`active_params_b`, une borne basse)."""
    caps = getattr(model, 'capabilities', None) or {}
    info = getattr(model, 'extra_info', None) or {}
    fiche = {k: caps[k] for k in STRUCTURAL_CAPABILITIES if caps.get(k) not in (None, '', 0)}
    if fiche.get('params_total_b'):
        fiche['source'] = 'ollama'
    else:
        roles = ((info.get('weights') or {}).get('precision') or {}).values()
        total = sum(float((e or {}).get('params') or 0) for e in roles)
        if total:
            fiche['params_total_b'] = round(total / 1e9, 3)
            fiche['source'] = 'weights'
    if info.get('quantization'):
        fiche['quantization'] = info['quantization']
    return fiche


# ── LE CALIBRAGE DES CARACTÉRISTIQUES (2026-12-23, même décision : « calibre sur les notes
# sourcées ») — ce que valent vraiment les paramètres et le MoE, MESURÉ sur les notes tierces au
# lieu d'être posé à la main. Une échelle à la fois (jamais deux mélangées), sur les notes brutes
# ramenées au logit (`unified_index.index_observations`), des modèles dont le nom publie la taille
# (`benchmark_sync.name_params`). Lu par `manage.py unified_index --characteristics` ; c'est lui qui a
# fixé `MOE_ACTIVE_EXPONENT`.

#: Le moins de modèles d'une échelle pour mesurer la pente des paramètres, et de MoE pour l'exposant.
CALIBRATION_MIN_MODELS = 6
CALIBRATION_MIN_MOE = 4
#: Les exposants comparés (totaux, √, actifs) et la grille de l'exposant laissé libre.
CALIBRATION_EXPONENTS = (0.0, 0.5, 1.0)
_FREE_EXPONENT_GRID = tuple(round(-3.0 + 0.05 * i, 2) for i in range(101))


def _sized_points(rows) -> list:
    """`[(y, totaux, actifs|None)]` d'une échelle, une fois par modèle, ceux dont le nom publie la
    taille."""
    from .benchmark_sync import name_params
    points, seen = [], set()
    for o in rows:
        if o['key'] in seen:
            continue
        total, active = name_params(o.get('name') or '')
        if not total:
            total, active = name_params(o['key'].split(':', 1)[-1])
        if total:
            seen.add(o['key'])
            points.append((float(o['y']), total, active))
    return points


def _fit_exponent(points, k: float):
    """`(pente, R²)` de la note sur log2 de l'équivalent dense totaux^(1−k) × actifs^k ; R² None
    sans variation."""
    from .unified_index import _line
    xs = [math.log2(t) + k * math.log2((a or t) / t) for _y, t, a in points]
    slope, _intercept, r = _line(xs, [p[0] for p in points])
    return slope, (None if r is None else r * r)


def characteristics_calibration(obs) -> list:
    """Par (famille, échelle) assez peuplée : `{family, scale, models, moe, slope, r2: {k: R²},
    free_exponent}` — la pente de la note sur log2 des paramètres totaux, le R² de chaque exposant
    de `CALIBRATION_EXPONENTS`, et l'exposant qui maximise le R² (`free_exponent`, None sans assez
    de MoE). Une échelle sans assez de modèles dimensionnés n'est pas rendue."""
    from .unified_index import family_label
    by_scale: dict = {}
    for o in obs:
        by_scale.setdefault((family_label(o['family']), o['scale']), []).append(o)
    out = []
    for (family, scale), rows in sorted(by_scale.items()):
        points = _sized_points(rows)
        if len(points) < CALIBRATION_MIN_MODELS:
            continue
        moe = sum(1 for p in points if p[2])
        slope, _r2 = _fit_exponent(points, 0.0)
        r2 = {k: _fit_exponent(points, k)[1] for k in CALIBRATION_EXPONENTS} if moe else {}
        free = None
        if moe >= CALIBRATION_MIN_MOE:
            # Une pente négative (« plus gros = pire ») n'est pas un ajustement : écartée.
            scored = [(r, k) for k in _FREE_EXPONENT_GRID
                      for s, r in [_fit_exponent(points, k)] if r is not None and s > 0]
            free = max(scored)[1] if scored else None
        out.append({'family': family, 'scale': scale, 'models': len(points), 'moe': moe,
                    'slope': slope, 'r2_total': _r2, 'r2': r2, 'free_exponent': free})
    return out
