"""Fusion d'ESTIMATIONS — combiner N sorties qui estiment la même grandeur (2026-09-09).

Domaine transverse : ce qu'une fonction estime est déclaré sur son port de sortie (facette
`estimates` / `uncertainty` / `derived_from` de `PortSpec`) ; ce module est le premier
CONSOMMATEUR de cette facette. Voir `CAM_ANALYZER_CHAINE_TRAITEMENT.md §INVENTAIRE E`.

Et depuis le 2026-12-21, fusion de VERSIONS (`versions.py`) — N résultats alternatifs d'une même
entrée, les variations d'un plan d'essais, en une meilleure version (`WAMA_QUALITE §10.12.1`).
"""
from . import estimates  # noqa: F401
from . import versions  # noqa: F401
