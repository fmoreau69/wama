"""Bases de publications scientifiques — connecteurs derrière UN contrat (ROADMAP §33, marche M1).

Inventaire : les sources `publications` du registre commun (`common/external_sources.py`) ;
contrat : `base.py` ; recherche dans plusieurs bases et fusion : `registry.py`.
"""
from .base import (  # noqa: F401 (ré-export)
    BasePublicationSource, Publication, PublicationSourceUnavailable, normalize_doi)
from .registry import connector_for, declared_sources, search  # noqa: F401
