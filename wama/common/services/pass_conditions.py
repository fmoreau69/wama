"""
Les CONDITIONS d'un passage (`ItemRevision.conditions`) — ce qui peut faire bouger un résultat à
réglages égaux : la machine, les librairies du moteur, la quantification du modèle.

Décision de Fabien, 2026-12-02 (`WAMA_COLLABORATION §7.2`) : elles vivent sur la RÉVISION de chaque
card. Deux passages aux mêmes conditions disent la RÉPÉTABILITÉ ; à des conditions différentes, la
REPRODUCTIBILITÉ (`WAMA_QUALITE` M9). Elles se LISENT là où elles sont déjà déclarées : la machine à
l'empreinte de l'ETA, les librairies au contrat du moteur (`REQUIRED_PACKAGES`), la quantification à
la ligne de catalogue.
"""
from __future__ import annotations

import sys


def _version(module: str) -> str:
    """La version installée du paquet que le moteur importe sous `module` ; '' si rien ne la dit."""
    from importlib import metadata
    try:
        return metadata.version(module)
    except metadata.PackageNotFoundError:
        # Nom d'import et nom de distribution diffèrent (`df`) : le module chargé dit sa version.
        return str(getattr(sys.modules.get(module), '__version__', '') or '')


def conditions_of(model_keys) -> dict:
    """`{hardware, libraries: {paquet: version}, quantization: {clé: …}}` du processus COURANT pour les
    modèles `model_keys` — appelé par le worker qui vient de rendre. Sans modèle : `{}`, un traitement
    sans IA n'a rien à comparer. Un modèle distant n'a ni machine ni librairie à lui."""
    keys = [str(key) for key in model_keys or () if key]
    if not keys:
        return {}
    from wama.common.backends.manager import backend_for_key
    from wama.model_manager.models import AIModel
    from wama.model_manager.services.cloud_models import is_cloud_key
    from wama.model_manager.services.eta_estimator import hardware_fingerprint

    local = [key for key in keys if not is_cloud_key(key)]
    found = {}
    if local:
        found['hardware'] = hardware_fingerprint()
    packages = {name for key in local
                for name in getattr(backend_for_key(key), 'REQUIRED_PACKAGES', None) or ()}
    libraries = {name: _version(name) for name in sorted(packages)}
    if any(libraries.values()):
        found['libraries'] = {name: version for name, version in libraries.items() if version}
    quantized = {row.model_key: row.quantization
                 for row in AIModel.objects.filter(model_key__in=local) if row.quantization}
    if quantized:
        found['quantization'] = quantized
    return found
