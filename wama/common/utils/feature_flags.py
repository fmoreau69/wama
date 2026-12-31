"""
Bascules de fonctionnalités (feature flags) portées par un objet-config — mécanisme GÉNÉRIQUE.

But : pouvoir comparer instantanément un traitement AVEC/SANS une amélioration, sans
dupliquer le code ni multiplier les branches ad hoc. Chaque app déclare son registre de
`Feature` ; l'état effectif = défauts du registre surchargés par le JSON de l'objet
porteur (ex. `AnalysisSession.config['features']` pour cam_analyzer, demain n'importe
quel objet de WAMA Data exposant un champ config).

Contrat :
- le registre est la SOURCE UNIQUE des clés, libellés, descriptions et défauts ;
- l'objet porteur ne stocke QUE les surcharges (dict {key: bool}) — un flag absent
  retombe sur son défaut, ce qui permet de changer les défauts sans migration ;
- `scope` dit QUAND une bascule prend effet — l'UI les range dans cet ordre, du plus direct au
  plus coûteux, et prévient :
  · `live` : affichage seul, effet immédiat, aucun calcul ne la lit ;
  · `hybrid` : la page recompose une partie du rendu tout de suite (depuis un calcul déjà
    stocké, ou sa propre géométrie), le reste suit au prochain calcul, qui la lit aussi ;
  · `compute` : aucun effet avant le recalcul.
  `hybrid` et `compute` (`RECOMPUTE_SCOPES`) changent un résultat calculé : un calcul stocké
  doit retenir leur état pour savoir s'il est périmé.
- `processes` nomme les process (passes, nœuds de pipeline) qui LISENT la bascule : la changer
  périme ceux-là, et seulement ceux-là (l'aval suit par la cascade du pipeline).
- `legacy` dit comment calculait un process lancé AVANT que la bascule existe. Par défaut (None),
  une bascule absente de sa photo n'a pas changé — c'est la surveillance qui a changé. Une bascule
  née ON qui change le calcul déclare `legacy=False` : sans cela, la nouvelle règle n'atteignait
  jamais un calcul déjà fait (`with_legacy`). Une bascule née OFF aussi (relevé le 2026-12-31) : la
  COCHER ne périmait pas un calcul fait avant elle.
- les FAMILLES (2026-12-19, demande de Fabien : « regrouper les bascules par type de levier, une
  bascule maîtresse et des sous-bascules ») : une `FeatureFamily` nomme le LEVIER qu'un groupe de
  bascules règle (la pose de la navette, la géométrie des caméras…) et les bascules qui en sont.
  Le registre de familles accompagne le registre de bascules ; chaque bascule est d'UNE famille
  (`family_problems`). La bascule maîtresse n'est PAS stockée : elle se DÉRIVE de ses sous-bascules
  (toutes, aucune, ou « 5/9 »), et la basculer règle toutes les siennes — l'objet porteur ne garde
  toujours que les surcharges de bascules. Rendu par le panneau commun (`wama-feature-flags.js`).

Utilisé par : cam_analyzer (premier consommateur). Conçu pour WAMA Data.
"""
from dataclasses import dataclass, asdict

SCOPES = ('live', 'hybrid', 'compute')       # du plus direct au plus coûteux (ordre d'affichage)
RECOMPUTE_SCOPES = ('hybrid', 'compute')     # ceux qu'un calcul lit


@dataclass(frozen=True)
class Feature:
    key: str            # identifiant stable (snake_case) — clé de surcharge en config
    label: str          # libellé court pour l'UI
    description: str    # effet précis (UI + doc)
    default: bool = True
    scope: str = 'live'  # un de SCOPES (cf. docstring du module)
    processes: tuple = ()  # clés des process qui la lisent (cf. docstring du module)
    legacy: bool | None = None  # état d'un calcul antérieur à la bascule (cf. docstring du module)

    def __post_init__(self):
        if self.scope not in SCOPES:
            raise ValueError(f'{self.key} : scope inconnu {self.scope!r} (attendu : {SCOPES})')
        if self.processes and self.scope not in RECOMPUTE_SCOPES:
            raise ValueError(f'{self.key} : une bascule d\'affichage ne périme aucun process')


@dataclass(frozen=True)
class FeatureFamily:
    key: str            # identifiant stable (snake_case)
    label: str          # le levier, nommé pour l'UI
    features: tuple     # clés des bascules qui en sont, dans l'ordre d'affichage
    description: str = ''


def family_problems(families, registry):
    """Ce qui rend un registre de familles incohérent avec ses bascules — [] quand chaque bascule
    est d'une famille, et d'une seule, et que chaque famille ne nomme que des bascules connues."""
    known = [f.key for f in registry]
    seen = {}
    problems = []
    for family in families:
        for key in family.features:
            if key not in known:
                problems.append(f'{family.key} : bascule inconnue {key!r}')
            elif key in seen:
                problems.append(f'{key} : dans deux familles ({seen[key]}, {family.key})')
            seen.setdefault(key, family.key)
    problems += [f'{key} : dans aucune famille' for key in known if key not in seen]
    if len({family.key for family in families}) != len(families):
        problems.append('deux familles portent la même clé')
    return problems


def read_by(registry, config, process):
    """État {clé: bool} des bascules que le process `process` lit — sa photo au lancement."""
    state = resolve(registry, config)
    return {f.key: state[f.key] for f in registry if process in f.processes}


def with_legacy(registry, process, photo):
    """Photo {clé: bool} d'un calcul de `process`, complétée de l'état `legacy` de chaque bascule
    qu'il lit, qu'elle ne porte pas et qui en déclare un : le calcul a tourné avant qu'elle existe."""
    older = {f.key: f.legacy for f in registry
             if process in f.processes and f.legacy is not None and f.key not in photo}
    return {**older, **photo}


def resolve(registry, config):
    """État effectif {key: bool} : défauts du registre surchargés par config['features']."""
    overrides = (config or {}).get('features') or {}
    return {f.key: bool(overrides.get(f.key, f.default)) for f in registry}


def is_enabled(registry, config, key):
    """État effectif d'UNE bascule (KeyError si la clé n'est pas au registre)."""
    state = resolve(registry, config)
    return state[key]


def describe(registry, config=None, families=()):
    """Catalogue sérialisable pour l'UI : métadonnées + état effectif de chaque bascule. Avec
    `families`, chaque ligne dit sa famille (`family`, `family_label`, `family_description`) et les
    lignes viennent dans l'ordre des familles, puis de leurs bascules."""
    state = resolve(registry, config)
    rows = [{**asdict(f), 'enabled': state[f.key]} for f in registry]
    if not families:
        return rows
    by_key = {row['key']: row for row in rows}
    ordered = []
    for family in families:
        for key in family.features:
            row = by_key.pop(key, None)
            if row is not None:
                ordered.append({**row, 'family': family.key, 'family_label': family.label,
                                'family_description': family.description})
    # Une bascule qu'aucune famille ne nomme reste montrée, à part (`family_problems` la refuse).
    return ordered + [{**row, 'family': '', 'family_label': 'Autres', 'family_description': ''}
                      for row in by_key.values()]


def sanitize_overrides(registry, raw):
    """Filtre un dict de surcharges venu du client : clés connues, valeurs booléennes."""
    known = {f.key for f in registry}
    return {k: bool(v) for k, v in (raw or {}).items() if k in known}
