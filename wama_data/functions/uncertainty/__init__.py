"""uncertainty/ — l'incertitude d'une mesure : rééchantillonnage, comparaison de deux mesures."""
from .resampling import (BETTER, SAME, UNKNOWN, WORSE, change_verdict, indistinguishable,  # noqa: F401
                         paired_block_change, paired_rate_difference)
