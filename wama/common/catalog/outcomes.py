"""
VRAIS ET FAUX, POSITIFS ET NÉGATIFS — la terminologie commune de tout résultat comparé à une RÉFÉRENCE
(2026-12-28, demande de Fabien : « ce qui est général à tout process sont les vrais/faux positifs/négatifs.
On spécialise par app et avec les usages »).

Chaque famille de mesure tenait déjà ses comptes, sous ses mots à elle : une transcription des
substitutions, suppressions et insertions, des locuteurs une parole manquée et une fausse alarme, une
détection des objets trouvés et des boîtes en trop. Ce module ne compte RIEN : il LIT ces comptes, par
l'UNITÉ que la mesure porte (`detail['unit']`), et les dit dans les mêmes quatre termes.

  • vrai positif  : attendu par la référence, et rendu ;
  • faux négatif  : attendu, et absent du résultat (un oubli — un visage non flouté) ;
  • faux positif  : rendu, et absent de la référence (un ajout — un flou de trop) ;
  • confusion     : attendu, mais rendu AUTREMENT (un mot pour un autre) — à la fois un oubli et un ajout,
                    comptée une fois à part pour ne pas être lue deux fois ;
  • vrai négatif  : rien d'attendu, rien de rendu. Il ne se COMPTE pas ici : personne n'énumère les mots
                    qui n'ont pas été dits ni les endroits sans visage. Toujours None, jamais zéro.

⚠ Ces mots demandent une référence. Entre deux VERSIONS d'un même résultat, sans vérité en face, on ne
parle que d'ACCORD (`services/divergence`) : deux versions d'accord peuvent se tromper ensemble.

Ce que l'usage y ajoute est ailleurs, et ne change aucun compte : quelles erreurs sont SANS GRAVITÉ
(`services/error_nature` et la fidélité, `manifests/builtin/dataset.fidelity_of`).

Sans Django : la glu des trois mondes, comme `marks` et `data_types`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, Optional, Tuple

TRUE_POSITIVE, FALSE_POSITIVE = 'true_positive', 'false_positive'
FALSE_NEGATIVE, TRUE_NEGATIVE = 'false_negative', 'true_negative'
CONFUSION = 'confusion'

#: Les mots COMMUNS, affichés tels quels ; chaque unité dit les siens à côté (`OutcomeUnit.words`).
LABELS = {TRUE_POSITIVE: 'Vrais positifs', FALSE_NEGATIVE: 'Faux négatifs',
          FALSE_POSITIVE: 'Faux positifs', CONFUSION: 'Confusions', TRUE_NEGATIVE: 'Vrais négatifs'}

#: Les ERREURS, dans l'ordre où une table les montre.
ERRORS = (FALSE_NEGATIVE, FALSE_POSITIVE, CONFUSION)


@dataclass(frozen=True)
class OutcomeUnit:
    """Comment une unité de compte se lit. `counts` : le détail d'une mesure → (faux négatifs, faux
    positifs, confusions), None quand il ne les porte pas. `words` : ce que chaque erreur est, dans les
    mots de cette unité."""

    key: str
    symbol: str                       # ce qui suit un nombre à l'écran ('' : un compte)
    words: Dict[str, str]
    counts: Callable[[dict], Optional[Tuple[float, float, float]]]


def _named(*names) -> Callable[[dict], Optional[tuple]]:
    """Les comptes rangés sous ces noms (un nom vide vaut 0) ; None s'il en manque un."""
    def read(detail: dict):
        found = [0 if not name else detail.get(name) for name in names]
        return None if any(value is None for value in found) else tuple(found)
    return read


UNITS: Dict[str, OutcomeUnit] = {unit.key: unit for unit in (
    OutcomeUnit('word', '', {FALSE_NEGATIVE: 'mots oubliés : dits dans la référence, absents du résultat',
                             FALSE_POSITIVE: 'mots ajoutés : présents dans le résultat, absents de la référence',
                             CONFUSION: 'mots remplacés par un autre'},
                _named('deletions', 'insertions', 'substitutions')),
    OutcomeUnit('character', '', {FALSE_NEGATIVE: 'caractères oubliés', FALSE_POSITIVE: 'caractères ajoutés',
                                  CONFUSION: 'caractères remplacés par un autre'},
                _named('deletions', 'insertions', 'substitutions')),
    OutcomeUnit('second', ' s', {FALSE_NEGATIVE: 'parole manquée', FALSE_POSITIVE: 'parole annoncée à tort',
                                 CONFUSION: 'parole prêtée à un autre locuteur'},
                _named('missed', 'false_alarm', 'confusion')),
    # Une détection : un objet est trouvé ou non, une boîte en trop ne remplace rien (`bench._bench_boxes`,
    # dont `errors` compte les objets manqués).
    OutcomeUnit('object', '', {FALSE_NEGATIVE: 'objets non détectés', FALSE_POSITIVE: 'détections sans objet',
                               CONFUSION: ''},
                _named('errors', 'false_positives', '')),
)}


def outcomes(detail: Optional[dict]) -> Optional[dict]:
    """Le détail d'une mesure, dit dans les termes communs — `{unit, symbol, true_positive, false_negative,
    false_positive, confusion, true_negative: None, precision, recall}`. None quand la mesure ne porte pas
    ces comptes (une unité inconnue, un détail d'avant). La PRÉCISION est la part juste de ce qui est
    rendu, le RAPPEL la part rendue de ce qui était attendu ; None sans rien à diviser."""
    detail = detail or {}
    unit = UNITS.get(detail.get('unit') or '')
    counts, expected = (unit.counts(detail) if unit else None), detail.get('reference_length')
    if counts is None or expected is None:
        return None
    missed, added, confused = counts
    # Un temps se calcule sur des flottants : 1e-9 s n'est pas une parole juste de plus.
    right = round(max(0, expected - missed - confused), 3)
    given, wanted = right + added + confused, right + missed + confused
    return {'unit': unit.key, 'symbol': unit.symbol, TRUE_POSITIVE: right, FALSE_NEGATIVE: missed,
            FALSE_POSITIVE: added, CONFUSION: confused, TRUE_NEGATIVE: None,
            'precision': round(right / given, 4) if given else None,
            'recall': round(right / wanted, 4) if wanted else None}


def words_of(unit: str) -> Dict[str, str]:
    """Ce que chaque erreur est, dans les mots de cette unité ; {} pour une unité inconnue."""
    return dict(UNITS[unit].words) if unit in UNITS else {}
