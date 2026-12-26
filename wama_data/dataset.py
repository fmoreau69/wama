"""
Le manifeste `dataset` devient EXÉCUTABLE — et l'importer MESURE L'ÉCART.

⚠ POURQUOI CE MODULE (mesuré le 2026-08-23/24). Le kind `dataset` existe depuis longtemps, se
valide, et déclare tout ce qu'il faut — `source {type, ref}`, `signals` typés, `reference_tables`,
`records`. Il porte même `extract=None` avec la mention « **AUTORÉ — le manifeste est l'origine** ».
Mais **rien ne le consommait** : zéro référence hors de son propre module, zéro manifeste `dataset`
au corpus (`manifests/` ne contient que `apps`, `libraries`, `models`).

Autrement dit : la déclaration de « quel jeu de données j'ouvre » existait, et **on ne savait pas
l'ouvrir**. Même forme de trou que le Référentiel sans consommateur (§9quater.7) — une pièce
déclarée, complète, et débranchée.

Avec ce module, la chaîne devient exécutable **de bout en bout depuis des déclarations** :

    manifeste `dataset` → référentiel → `View` → fonctions du catalogue → `Declaration` d'export

⚠ LA DOCTRINE QUI COMMANDE TOUT CE FICHIER (§9bis, avis critique consigné) :

    « Le LLM propose, la machine dispose. Un manifeste généré par LLM qui VALIDE ensuite l'import
      est CIRCULAIRE. Le manifeste déclare des attentes **vérifiables mécaniquement** et
      l'importer **MESURE L'ÉCART**. »

D'où deux conséquences qui ne sont pas des détails :

  ① **On ne rend jamais un référentiel seul.** `load()` rend le couple `(référentiel, écart)`.
     Ignorer l'écart devient alors un geste délibéré — on ne peut pas l'oublier par distraction,
     ce qui serait le cas s'il fallait penser à appeler une seconde fonction.

  ② **Un écart n'est pas une erreur par défaut.** Un corpus réel est hétérogène : refuser de
     charger parce qu'un signal déclaré manque rendrait le manifeste inutilisable sur une
     passation partielle — exactement la rigidité qu'on combat. On charge ce qui est là, on
     RAPPORTE ce qui diverge, et `strict=True` reste disponible pour qui veut la barrière.

⚠ LE TYPE déclaré d'un signal se confronte à celui que la source DIT sans être lue
(`SourceInfo.data_types`) depuis le 2026-12-25 : seule une CONTRADICTION se relève (des événements là
où une série était promise). Une source ne nomme qu'une famille ; déclarer plus fin (`geo_track` pour
une série) n'est pas un écart. Sa NATURE (`signals[].nature`, ce qu'il mesure), elle, ne se vérifie
pas : une personne la déclare, et ce module la LIT (`lots_with`) sans jamais la proposer.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from wama.common.catalog.data_types import is_compatible
from wama.common.manifests.builtin.dataset import signal_natures

from .core.temporal import TemporalReferential
# ⚠ `load` de sources est ALIASÉ : ce module expose SA PROPRE `load()` (charger un dataset
# déclaré), qui délègue à celle des sources (charger UN fichier) — deux étages, deux fonctions.
from .sources import READERS, load as load_source, probe, reader_for


# ══════════════════════════════════════════════════════════════════════════════════════════════
# 1. L'ÉCART — ce que le manifeste DÉCLARE vs ce que la source CONTIENT
# ══════════════════════════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class Discrepancy:
    """Le compte-rendu de confrontation. `compliant` ne veut PAS dire « rien à signaler » —
    il veut dire « aucun signal déclaré ne manque, n'est d'un autre type ni ne nomme une colonne absente ». Les autres constats restent lisibles."""

    missing: Tuple[str, ...] = ()
    undeclared: Tuple[str, ...] = ()
    #: `(signal, type déclaré, type que la source dit)` quand les deux s'EXCLUENT.
    mistyped: Tuple[Tuple[str, str, str], ...] = ()
    #: `(signal, colonne)` : une nature déclarée sur une colonne que ce flux n'a pas (2026-12-25).
    misplaced: Tuple[Tuple[str, str], ...] = ()
    #: Format du lecteur qui a RÉELLEMENT ouvert la source — INFORMATIF, jamais un écart.
    #:
    #: ⚠ CORRECTION DE MA PROPRE VEILLE (2026-08-24). Ce champ comparait `source.type` au format
    #: du lecteur et rapportait la différence comme une divergence « garde-fou G1 ». **C'était une
    #: erreur de catégorie** : `source.type` dit d'où la donnée VIENT (provenance : rtmaps, lsl,
    #: csv, db…), le format du lecteur dit QUI SAIT L'OUVRIR (capacité : trip, tabular). Le kind
    #: `dataset` le dit lui-même en toutes lettres — le chantier attendu était « un **reader
    #: source-agnostique** ». Les deux vocabulaires sont donc **volontairement indépendants**, et
    #: `reader_for()` ne consulte jamais `source.type`.
    #:
    #: Conséquence mesurée : la « divergence » se déclenchait sur **tout manifeste valide**. Un
    #: contrôle qui sonne toujours n'est pas un contrôle — il apprend à ignorer le compte-rendu.
    #: Le champ est conservé parce que savoir QUI a lu est utile ; il n'est plus un verdict.
    reader: str = ''
    notes: Tuple[str, ...] = ()

    #: Coordonnées d'AXES retrouvées dans la source, en paires `(clé d'axe, valeur)`.
    #:
    #: ⭐ Mesuré le 2026-08-26 sur un `.trip` réel (§13.15) : le fichier de 2019 portait déjà
    #: `('scenario', 'Test')` et `('participant_id', 'Passation_01')` dans `MetaTripDatas`. Le
    #: rangement n'est donc pas une convention à instaurer — c'est une pratique à RECONNAÎTRE.
    coordinates: Tuple[Tuple[str, str], ...] = ()

    #: Axes déclarés dont aucune coordonnée n'a été trouvée dans la source.
    #:
    #: ⚠ **INFORMATIF, jamais un verdict** — et c'est délibéré. Tous les axes ne sont pas des
    #: coordonnées de conteneur : `participant` ou `scenario` valent pour tout le fichier, mais une
    #: fenêtre d'analyse indexe des LIGNES à l'intérieur. Faire échouer la conformité sur son
    #: absence ferait sonner le contrôle sur tout manifeste correct — le défaut déjà corrigé sur
    #: `reader` ci-dessus, et « un contrôle qui sonne toujours n'est pas un contrôle ».
    axes_without_coordinate: Tuple[str, ...] = ()

    @property
    def compliant(self) -> bool:
        """Vrai quand tout ce que le manifeste PROMET est présent.

        Un flux non déclaré ne rend pas l'écart non conforme : une source peut contenir plus que
        ce qu'on a choisi d'en décrire, et c'est légitime. Le manquant, lui, est une promesse non
        tenue — c'est la seule asymétrie qui compte.
        """
        return not (self.missing or self.mistyped or self.misplaced)

    def render(self) -> str:
        """Compte-rendu lisible — destiné à être MONTRÉ, pas seulement testé."""
        parts: List[str] = []
        if self.missing:
            parts.append(f"{len(self.missing)} signal(aux) déclaré(s) ABSENT(s) de la source : "
                         + ', '.join(self.missing))
        parts += [f"« {name} » déclaré {declared}, la source dit {found}"
                  for name, declared, found in self.mistyped]
        parts += [f"« {name} » : nature déclarée sur la colonne « {column} », absente du flux"
                  for name, column in self.misplaced]
        if self.undeclared:
            parts.append(f"{len(self.undeclared)} flux présent(s) non déclaré(s) : "
                         + ', '.join(self.undeclared))
        if self.coordinates:
            parts.append("axes situés : "
                         + ', '.join(f"{k}={v}" for k, v in self.coordinates))
        if self.axes_without_coordinate:
            parts.append(f"{len(self.axes_without_coordinate)} axe(s) sans coordonnée dans la "
                         f"source : " + ', '.join(self.axes_without_coordinate))
        parts.extend(self.notes)
        if not parts:
            read_by = f" (lue par « {self.reader} »)" if self.reader else ''
            return f"conforme — rien à signaler{read_by}"
        return ' · '.join(parts)


# ══════════════════════════════════════════════════════════════════════════════════════════════
# 2. Lecture du manifeste
# ══════════════════════════════════════════════════════════════════════════════════════════════

def path(body: Mapping[str, Any], root: Optional[Any] = None) -> Path:
    """`source.ref` résolu. Relatif, il se résout sous `root` — jamais sous le cwd.

    Un manifeste doit être rejouable ailleurs : le faire dépendre du répertoire courant le rendrait
    valide sur une machine et faux sur une autre, sans que rien ne le dise.
    """
    src = body.get('source')
    if not isinstance(src, Mapping) or not src.get('ref'):
        raise ValueError("manifeste `dataset` sans `source.ref` — rien à ouvrir")
    p = Path(str(src['ref']))
    if not p.is_absolute() and root is not None:
        p = Path(root) / p
    return p


def declared_signals(body: Mapping[str, Any]) -> List[str]:
    """Identifiants des signaux déclarés, dans l'ordre du manifeste."""
    out: List[str] = []
    for s in (body.get('signals') or []):
        if isinstance(s, Mapping) and s.get('id'):
            out.append(str(s['id']))
    return out


def declared_natures(body: Mapping[str, Any]) -> List[Tuple[str, str, str]]:
    """`[(flux, colonne, nature)]` déclarés, colonne vide quand la nature vaut pour tout le flux."""
    return [(str(s['id']), column, nature) for s in (body.get('signals') or [])
            if isinstance(s, Mapping) and s.get('id') for column, nature in signal_natures(s)]


def lot_names(lots: Sequence[Any]) -> List[str]:
    """Le nom de chaque base, dans l'ordre. Deux bases du même nom (`P01/essai`, `P02/essai`) se nomment par
    leur chemin dans le dossier connecté : elles restent deux, et l'emplacement du dossier ne sort pas."""
    count = Counter(lot.name for lot in lots)
    return [lot.name if count[lot.name] == 1 else _place_in_folder(lot) for lot in lots]


def _place_in_folder(lot) -> str:
    try:
        inside = Path(lot.path).relative_to(lot.root).as_posix() if lot.root else '.'
    except ValueError:
        inside = '.'
    return str(lot.path) if inside == '.' else inside


def lots_with(body: Mapping[str, Any], lots: Sequence[Any],
              nature: str) -> Dict[str, List[Tuple[str, str]]]:
    """Les bases connectées qui CONTIENNENT un signal de cette nature, et où : `{base: [(flux, colonne)]}`
    (question de Fabien du 2026-12-20 : « les bases contenant un signal cardiaque »). Le manifeste dit la
    nature, l'inventaire de chaque base dit si le flux y est : aucune donnée n'est lue."""
    wanted = [(stream, column) for stream, column, kind in declared_natures(body) if kind == nature]
    found = {name: [w for w in wanted if w[0] in lot.streams and not _lacks(lot.columns, *w)]
             for name, lot in zip(lot_names(lots), lots)}
    return {name: places for name, places in found.items() if places}


def _lacks(columns: Mapping[str, Sequence[str]], stream: str, column: str) -> bool:
    """Ce flux DIT ses colonnes et n'a pas celle-là. Un flux qui ne les dit pas n'est jamais pris en défaut."""
    return bool(column) and stream in columns and column not in columns[stream]


def declared_axes(body: Mapping[str, Any]) -> List[Mapping[str, Any]]:
    """Les axes du plan d'expérience déclarés, dans l'ordre du manifeste (`WAMA_DATA_WORLD §13`)."""
    return [a for a in (body.get('axes') or []) if isinstance(a, Mapping) and a.get('key')]


#: Préfixe CANONIQUE d'une coordonnée d'axe dans le catalogue d'un conteneur (`WamaMeta`,
#: `MetaTripDatas`). Il existe parce que `WamaMeta` est un espace PARTAGÉ : il porte déjà des métas
#: techniques (`format`, `schema_version`, `created_at`), et une clé `participant` posée à plat y
#: côtoierait une clé de format. La fusion des deux tables de `.trip` en une seule (`§9duodecies.3`)
#: rend donc le préfixe **nécessaire**, pas optionnel — c'est la réponse à D21.
AXIS_PREFIX = 'axe.'


def coordinate_attributes(coordinates: Mapping[str, Any]) -> Dict[str, str]:
    """Coordonnées d'axes → attributs de conteneur, sous la forme canonique `axe.<clé>`.

    Destiné à `Context.attributes` (`containers/`), qui les écrit telles quelles dans `WamaMeta`.
    C'est le pendant **écriture** de `locate()`, et le couple ferme l'aller-retour : ce que WAMA
    écrit, `locate()` le retrouve par sa première graphie.

    ⭐ Pourquoi écrire les coordonnées DANS le conteneur plutôt que de les déduire du chemin : elles
    **survivent au déplacement du fichier**. Un `.wdat` sorti de son arborescence continue de dire
    de quelle passation et de quel scénario il vient. C'est déjà ce que faisait l'outil d'origine
    (§13.15 : `MetaTripDatas` porte `scenario` et `participant_id` depuis 2019) — on ne l'invente
    pas, on le rend systématique.
    """
    return {f'{AXIS_PREFIX}{k}': ('' if v is None else str(v))
            for k, v in coordinates.items()}


def locate(axes: Sequence[Mapping[str, Any]],
           attributes: Mapping[str, Any]) -> Tuple[Dict[str, str], List[str]]:
    """Retrouve, pour chaque axe déclaré, sa coordonnée dans les attributs de la source.

    ⭐ **TROIS graphies sont acceptées, et ce n'est pas de la complaisance** — c'est le relevé du
    §13.15 : un `.trip` de 2019 range déjà ses coordonnées dans `MetaTripDatas`, **sans préfixe**
    (`scenario`, `participant_id`). Notre `axe.<clé>` est donc un CHANGEMENT de convention ; ne
    lire que lui reviendrait à cesser de reconnaître les corpus existants. Même geste que
    `timecode`, alias d'entrée de `time` depuis toujours.

    Ordre de résolution :
      1. `axe.<clé>`      — convention WAMA ;
      2. `<clé>`          — convention de l'outil d'origine ;
      3. `source_key`     — alias déclaré par l'axe, quand le nom diverge franchement
                            (mesuré : l'axe `passation` se range sous `participant_id`).

    Rend `(coordonnées trouvées, clés d'axes sans coordonnée)`.
    """
    found: Dict[str, str] = {}
    absent: List[str] = []
    for a in axes:
        key = str(a['key'])
        for candidate in (f'{AXIS_PREFIX}{key}', key, a.get('source_key')):
            if candidate and candidate in attributes:
                found[key] = str(attributes[candidate])
                break
        else:
            absent.append(key)
    return found, absent


def verify(body: Mapping[str, Any], root: Optional[Any] = None) -> Discrepancy:
    """Confronte le manifeste à la source **SANS la charger** (`probe` seul).

    C'est le contrat `verify` du §9bis : on peut dire ce qui cloche avant de payer la lecture —
    et sur une base de 1,28 Go, cette différence-là compte.
    """
    p = path(body, root)
    if not p.exists():
        return Discrepancy(missing=tuple(declared_signals(body)),
                     notes=(f"source introuvable : {p}",))

    reader = reader_for(p)
    if reader is None:
        return Discrepancy(missing=tuple(declared_signals(body)),
                     notes=(f"aucun lecteur pour '{p.name}' "
                            f"(formats enregistrés : {', '.join(sorted(READERS)) or '—'})",))

    info = probe(p)
    return _confront(body, info.streams, info.attributes or {}, reader.format, info.data_types, info.columns)


def _confront(body: Mapping[str, Any], streams: Sequence[str], attributes: Mapping[str, Any],
              reader: str, types: Mapping[str, str], columns: Mapping[str, Sequence[str]]) -> Discrepancy:
    """L'écart d'UNE base déjà inventoriée — la règle de `verify`, que `verify_lots` partage."""
    present = set(streams)
    declared = declared_signals(body)
    coords, without = locate(declared_axes(body), attributes)
    missing = tuple(s for s in declared if s not in present)
    stated = {str(s['id']): s.get('data_type') for s in (body.get('signals') or [])
              if isinstance(s, Mapping) and s.get('id')}
    mistyped = tuple((s, stated[s], types[s]) for s in declared
                     if s in present and stated[s] and types.get(s)
                     and not is_compatible(types[s], stated[s])
                     and not is_compatible(stated[s], types[s]))

    return Discrepancy(
        missing=missing, mistyped=mistyped,
        misplaced=tuple((s, column) for s, column, _ in declared_natures(body) if _lacks(columns, s, column)),
        undeclared=tuple(sorted(present - set(declared))),
        coordinates=tuple(sorted(coords.items())),
        axes_without_coordinate=tuple(without),
        reader=reader,
        notes=_prefix_hint(missing, present),
    )


def _prefix_hint(missing: Sequence[str], present: set) -> Tuple[str, ...]:
    """Quand TOUT est déclaré absent, dire POURQUOI plutôt que laisser deviner.

    ⚠ DÉFAUT RÉEL, mesuré le 2026-08-26 en confrontant le premier manifeste écrit à la main à un
    `.trip` réel (`WAMA_DATA_WORLD §13.15`) : le lecteur `.trip` **n'emploie pas le même
    identifiant pour DEMANDER un flux et pour le RENDRE**. `probe()` liste des noms de TABLE
    (`data_BIOPAC_MP150`), `read()` rend des signaux au nom du CATALOGUE (`BIOPAC_MP150`), et
    `load(streams=['CADISP'])` lève `n'est pas un flux reconnu` là où `['event_CADISP']` passe.

    Un auteur de manifeste lit le catalogue — il écrira donc systématiquement la mauvaise forme, et
    l'écart annoncerait « 15 signaux absents » sur un fichier qui les contient tous. Le pire cas
    n'est pas la perte, c'est la perte SILENCIEUSE : on nomme la cause. Le fond est ouvert (D31) ;
    ceci ne le tranche pas, il rend le symptôme lisible.
    """
    if not missing or not present:
        return ()
    families = ('data_', 'event_', 'situation_')
    covered = [m for m in missing if any(f + m in present for f in families)]
    if len(covered) != len(missing):
        return ()
    return (f"⚠ les {len(missing)} signaux déclarés existent dans la source SOUS UN NOM PRÉFIXÉ "
            f"(ex. « {covered[0]} » → « "
            + next(f + covered[0] for f in families if f + covered[0] in present)
            + " ») — nom de catalogue vs nom de table, voir D31",)


def load(body: Mapping[str, Any], root: Optional[Any] = None, *,
            strict: bool = False, name: str = '',
            timestampers: Optional[Dict[str, Any]] = None
            ) -> Tuple[TemporalReferential, Discrepancy]:
    """Ouvre le jeu déclaré et rend **le référentiel ET l'écart**.

    ⚠ LE COUPLE EST VOULU (① en tête) : on ne peut pas obtenir le référentiel sans recevoir aussi
    la confrontation. Ignorer l'écart devient un geste délibéré.

    Seuls les signaux DÉCLARÉS sont chargés — un manifeste qui n'en décrit que trois n'a pas à
    payer la lecture des dix autres.

    ⚠ **Cette docstring affirmait « `signals` vide est refusé par la validation du kind, donc ne
    peut pas arriver ici ». C'est devenu FAUX le 2026-08-26** : `signals` est désormais facultatif
    dès que `axes` est présent, pour admettre un corpus de questionnaires sans aucun flux temporel
    (`WAMA_DATA_WORLD §13.10`). Le cas arrive donc, et il est **sûr** — vérifié, pas supposé :
    `streams=[]` fait lire **zéro** flux (`trip.py` : `voulus = list(streams) if streams is not
    None else info.streams`), là où `None` les lirait tous. Un corpus sans signal rend un
    référentiel vide, ce qui est exactement ce qu'il décrit.
    *(Rappel de la leçon : un assouplissement ne casse rien — il rend FAUX ce qui le documentait.)*

    `strict=True` refuse dès qu'une promesse n'est pas tenue. Le défaut est `False` : un corpus
    réel est hétérogène, et refuser une passation partielle rendrait le manifeste inutilisable.
    """
    discrepancy = verify(body, root)
    if strict and not discrepancy.compliant:
        raise ValueError(f"manifeste `dataset` non tenu par la source — {discrepancy.render()}")
    if discrepancy.notes:                      # source introuvable / aucun lecteur : rien à charger
        raise ValueError(f"impossible d'ouvrir le jeu déclaré — {discrepancy.render()}")

    p = path(body, root)
    requested = [s for s in declared_signals(body) if s not in discrepancy.missing]
    ref = load_source(p, streams=requested, timestampers=timestampers, name=name or p.stem)
    return ref, discrepancy


# ══════════════════════════════════════════════════════════════════════════════════════════════
# 3. N BASES CONNECTÉES — l'écart d'un corpus, et le brouillon tiré d'une connexion
# ══════════════════════════════════════════════════════════════════════════════════════════════
#
# Question de Fabien (2026-12-20) : « connecter des bdd dont un manifeste de dataset existe déjà »,
# et « un manifeste dataset se construit-il à partir de bdd connectées ? ». Les deux gestes lisent
# ce que `connect()` rend — les `ConnectedLot`, un inventaire — et n'ouvrent aucun flux.

@dataclass(frozen=True)
class LotsDiscrepancy:
    """Ce qu'un manifeste DÉCLARE face à N bases connectées (`WAMA_DATA_WORLD §13.6`) : l'écart de
    chaque base, et ce que seul l'ENSEMBLE montre — le plan d'expérience compté."""

    #: `(nom de la base, son écart)`, dans l'ordre de la connexion.
    bases: Tuple[Tuple[str, Discrepancy], ...] = ()
    #: `(unité d'observation, facteur croisé, niveau)` attendus par le plan, trouvés dans aucune base.
    missing_crossings: Tuple[Tuple[str, str, str], ...] = ()
    #: `(facteur, valeur, base)` : une valeur que le manifeste ne déclare pas parmi les niveaux.
    unknown_levels: Tuple[Tuple[str, str, str], ...] = ()
    #: `(unité, axe, valeurs)` : la même unité sous deux valeurs d'un axe qui n'en admet qu'une
    #: (un participant dans deux groupes). Une ERREUR du corpus, pas un écart.
    contradictions: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = ()
    #: `(axe, bases qui ne le situent pas)` : ce qui n'a PAS été contrôlé. Informatif — une fenêtre
    #: d'analyse indexe des lignes —, mais toujours dit : sans lui, un attribut mal nommé se lisait
    #: « conforme » alors que rien du plan n'avait été confronté.
    unlocated: Tuple[Tuple[str, Tuple[str, ...]], ...] = ()
    #: `(coordonnées communes, bases)` : ce que le plan ne distingue pas. Informatif — l'enregistrement
    #: d'origine et la base qui en est tirée sont le cas normal —, mais dit : compter ces bases comme
    #: deux passations fausserait tout effectif.
    same_coordinates: Tuple[Tuple[Tuple[Tuple[str, str], ...], Tuple[str, ...]], ...] = ()

    @property
    def compliant(self) -> bool:
        """Vrai quand aucune promesse n'est rompue. Un croisement absent n'en rompt pas : une
        expérimentation en cours est un corpus partiel légitime — il se NOMME."""
        return (all(gap.compliant for _, gap in self.bases)
                and not self.unknown_levels and not self.contradictions)

    def render(self) -> str:
        parts = [f"« {unit} » a plusieurs valeurs de « {axis} » : {', '.join(values)}"
                 for unit, axis, values in self.contradictions]
        parts += [f"« {base} » : « {value} » n'est pas un niveau déclaré de « {axis} »"
                  for axis, value, base in self.unknown_levels]
        parts += [f"« {unit} » : aucune base pour {axis}={level}"
                  for unit, axis, level in self.missing_crossings]
        parts += [f"« {name} » : signaux déclarés absents : {', '.join(gap.missing)}"
                  for name, gap in self.bases if gap.missing]
        parts += [f"« {name} » : « {signal} » déclaré {declared}, la base dit {found}"
                  for name, gap in self.bases for signal, declared, found in gap.mistyped]
        parts += [f"« {name} » : « {signal} » n'a pas la colonne « {column} », dont le manifeste dit la nature"
                  for name, gap in self.bases for signal, column in gap.misplaced]
        parts = parts or [f"{len(self.bases)} base(s) : aucun écart avec le manifeste"]
        parts += [f"mêmes coordonnées ({', '.join(f'{k}={v}' for k, v in coords)}) : {', '.join(names)}"
                  for coords, names in self.same_coordinates]
        parts += [f"axe « {axis} » : "
                  + ("situé par aucune base" if len(names) == len(self.bases)
                     else f"non situé par {', '.join(names)}") + ", non contrôlé"
                  for axis, names in self.unlocated]
        return '\n'.join(parts)


def _declared_levels(axis: Mapping[str, Any], body: Mapping[str, Any]) -> Tuple[str, ...]:
    """Les niveaux déclarés d'un facteur, `ref:<table>` résolu. Vide : aucun n'est déclaré."""
    levels = axis.get('levels')
    if isinstance(levels, str):
        table = (body.get('reference_tables') or {}).get(levels[len('ref:'):]) or {}
        levels = table.get('values') or list(table.get('mapping') or ())
    if _is_numeric(axis):
        return tuple(_as_number(v) for v in levels)
    return tuple(str(v) for v in (levels or ()))


def _as_number(value: Any) -> str:
    """L'écriture unique d'un nombre (`50`, `50.0` et `50,0` : le même niveau) ; un texte reste ce qu'il est."""
    try:
        number = float(str(value).strip().replace(',', '.'))
    except ValueError:
        return str(value)
    return str(int(number)) if number.is_integer() else str(number)


def _is_numeric(axis: Mapping[str, Any]) -> bool:
    """Les niveaux de ce facteur sont-ils DÉCLARÉS en nombres ? Écrits en texte, ils se comparent en texte :
    rien ne dit que les participants « 01 » et « 1 » sont la même personne."""
    levels = axis.get('levels')
    return (isinstance(levels, (list, tuple)) and bool(levels)
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in levels))


def verify_lots(body: Mapping[str, Any], lots: Sequence[Any]) -> LotsDiscrepancy:
    """Confronte un manifeste EXISTANT à des bases connectées, sans lire leurs données."""
    axes = declared_axes(body)
    bases = tuple((name, _confront(body, lot.streams, lot.meta, lot.format, lot.data_types,
                                   lot.columns))
                  for name, lot in zip(lot_names(lots), lots))
    numeric = {axis['key'] for axis in axes if _is_numeric(axis)}
    located = [(name, {k: _as_number(v) if k in numeric else v for k, v in gap.coordinates if v})
               for name, gap in bases]
    places: Dict[Tuple[Tuple[str, str], ...], List[str]] = {}
    for name, coords in located:
        if coords:
            places.setdefault(tuple(coords.items()), []).append(name)

    unknown, contradictions, crossings = [], [], []
    for axis in axes:
        levels = _declared_levels(axis, body)
        if levels:
            unknown += [(axis['key'], coords[axis['key']], name) for name, coords in located
                        if coords.get(axis['key'], levels[0]) not in levels]

    # Chaque relation DÉCLARÉE se contrôle contre l'axe qu'elle vise, quel que soit son rôle : une
    # passation contenue par un participant, lui-même contenu par un groupe. Un attribut sans
    # `attached_to` ne se juge pas : rien ne dit qu'il vaut pour toute l'unité.
    for unit in [a['key'] for a in axes]:
        seen: Dict[str, Dict[str, set]] = {}
        for _, coords in located:
            if unit in coords:
                values = seen.setdefault(coords[unit], {})
                for key, value in coords.items():
                    values.setdefault(key, set()).add(value)
        for axis in axes:
            key = axis['key']
            if key == unit:
                continue
            # Une seule valeur par unité : le facteur qui la CONTIENT (un groupe), l'attribut qui
            # s'y rattache (un âge).
            if unit in (axis.get('contains'), axis.get('attached_to')):
                contradictions += [(value, key, tuple(sorted(found[key])))
                                   for value, found in sorted(seen.items())
                                   if len(found.get(key, ())) > 1]
            elif axis.get('crosses') == unit:
                observed = {v for found in seen.values() for v in found.get(key, ())}
                # Un facteur qu'aucune base ne situe indexe des LIGNES (une fenêtre d'analyse) :
                # son croisement ne se compte pas en bases.
                for level in (_declared_levels(axis, body) or sorted(observed)) if observed else ():
                    crossings += [(value, key, level) for value, found in sorted(seen.items())
                                  if level not in found.get(key, ())]
    unlocated = [(a['key'], tuple(name for name, coords in located if a['key'] not in coords))
                 for a in axes]
    return LotsDiscrepancy(bases=bases, unlocated=tuple(u for u in unlocated if u[1]),
                           missing_crossings=tuple(sorted(crossings)),
                           same_coordinates=tuple((coords, tuple(names)) for coords, names in places.items()
                                                  if len(names) > 1),
                           unknown_levels=tuple(unknown), contradictions=tuple(contradictions))


@dataclass(frozen=True)
class DatasetDraft:
    """Un BROUILLON de manifeste, et les effectifs qui permettent à un humain de le juger."""

    manifest: Dict[str, Any]
    #: `{attribut: {valeur: nombre de bases}}` — ce qui PEUT devenir un axe ; aucun rôle supposé.
    attributes: Dict[str, Dict[str, int]]
    #: `{flux: nombre de bases}` pour ceux que toutes les bases ne portent pas : COMPTÉS, pas
    #: déclarés — un signal déclaré est une promesse que chaque base doit tenir.
    partial_streams: Dict[str, int]
    #: Flux dont aucune base ne dit le type, ou dont deux bases disent un type différent : à déclarer.
    untyped: Tuple[str, ...] = ()


def draft(lots: Sequence[Any], key: str, name: str = '',
          axes: Sequence[Mapping[str, Any]] = (),
          natures: Optional[Mapping[str, Any]] = None) -> DatasetDraft:
    """Propose le manifeste `dataset` de bases connectées. N'écrit rien, n'enregistre rien.

    ⚠ LA MACHINE COMPTE, L'HUMAIN NOMME (`WAMA_DATA_WORLD §13.6`) : les flux et leurs types se
    lisent des bases ; les AXES viennent de l'appelant (`axes`, au format du manifeste). Aucun
    compte ne dit si `participant_id` nomme une personne ou une passation (§13.15) : les attributs
    trouvés sont donc rendus avec leurs effectifs, sans rôle. D'un axe donné, le brouillon ne
    complète que les niveaux d'un facteur, lus dans les bases. De même les NATURES (`natures`,
    `{flux: nature}` ou `{flux: {colonne: nature}}`) : jamais tirées d'un nom, refusées sur un flux que
    le brouillon ne déclare pas.

    Un axe qu'aucune base ne situe est refusé en nommant ce qu'elles portent. `source.ref` est ce qui
    a été connecté ; des bases venues de plusieurs endroits le laissent vide, à renseigner."""
    from .work_file import is_technical
    if not lots:
        raise ValueError("aucune base connectée : rien à décrire")
    attributes: Dict[str, Dict[str, int]] = {}
    streams: Dict[str, int] = {}
    kinds: Dict[str, set] = {}
    for lot in lots:
        for attribute, value in lot.meta.items():
            if is_technical(str(attribute)):
                continue
            counts = attributes.setdefault(str(attribute), {})
            counts[str(value)] = counts.get(str(value), 0) + 1
        for stream in lot.streams:
            streams[stream] = streams.get(stream, 0) + 1
            kinds.setdefault(stream, set()).add(lot.data_types.get(stream, ''))

    declared = []
    for axis in axes:
        found = sorted({coords[axis['key']] for lot in lots
                        for coords in [locate([axis], lot.meta)[0]] if coords.get(axis['key'])})
        if not found:
            raise ValueError(f"axe « {axis['key']} » : aucune base ne le situe "
                             f"(attributs trouvés : {', '.join(sorted(attributes)) or '— aucun'})")
        axis = dict(axis)
        if axis.get('role') == 'factor':
            axis.setdefault('levels', found)
        declared.append(axis)

    untyped = tuple(sorted(s for s, found in kinds.items() if len(found) != 1 or '' in found))
    signals = [{'id': s} if s in untyped else {'id': s, 'data_type': next(iter(kinds[s]))}
               for s in sorted(streams) if streams[s] == len(lots)]
    for signal in signals:
        if signal['id'] in (natures or {}):
            signal['nature'] = natures[signal['id']]
    unknown = sorted(set(natures or {}) - {s['id'] for s in signals})
    if unknown:
        raise ValueError(f"nature donnée à un flux que toutes les bases ne portent pas : {', '.join(unknown)}")
    roots = {str(lot.root or lot.path) for lot in lots}
    ref = roots.pop() if len(roots) == 1 else ''
    body: Dict[str, Any] = {
        'source': {'ref': ref, 'license': '',
                   'license_origin': "brouillon tiré d'une connexion : licence à renseigner",
                   'splits': {'bases': {'role': 'experiment', 'count': len(lots)}}},
        'signals': signals}
    if declared:
        body['axes'] = declared
    return DatasetDraft(
        manifest={'manifest_kind': 'dataset', 'key': key, 'schema_version': '1.0',
                  'name': name or key, 'world': 'data', 'visibility': 'private',
                  'source': {'type': 'folder', 'ref': ref}, 'body': body},
        attributes=attributes, untyped=untyped,
        partial_streams={s: n for s, n in sorted(streams.items()) if n < len(lots)})
