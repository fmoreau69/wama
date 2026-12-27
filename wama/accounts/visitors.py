"""
Les identités de VISITEUR s'éteignent (décision de Fabien, 2026-12-27 : aucune app sans compte).

Du 2026-10-04 au 2026-12-27, un visiteur essayait le converter sous un compte technique propre à sa session
(`wama_visitor_<jeton>`), créé à son premier geste. Plus aucun ne naît : ce qu'un visiteur ouvre se décide dans
`accounts/middleware.py`, et il ne dépose rien. Reste à détruire les derniers AVEC leurs fichiers, sans geste
depuis `WAMA_VISITOR_TTL_HOURS` : `purge_expired`, battue par Celery. ⏳ Ce module, sa tâche et son réglage
partent quand la base n'en compte plus (`REMOVAL_LEDGER`).
"""
from __future__ import annotations

import logging
import shutil
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)


def ttl() -> timedelta:
    return timedelta(hours=int(getattr(settings, 'WAMA_VISITOR_TTL_HOURS', 24)))


def purge_expired(now=None, dry_run: bool = False) -> dict:
    """Détruit les identités de visiteur sans geste depuis `ttl()` : éléments (cascade) ET
    fichiers (`media/users/<id>/`). Rend {'purged': n, 'kept': k, 'dry_run': bool}."""
    from django.contrib.auth import get_user_model
    from wama.accounts.permissions import VISITOR_ACCOUNT_PREFIX
    now = now or timezone.now()
    cutoff = now - ttl()
    visitors = get_user_model().objects.filter(username__startswith=VISITOR_ACCOUNT_PREFIX)
    summary = {'purged': 0, 'kept': 0, 'dry_run': dry_run}
    for user in visitors:
        last_seen = user.last_login or user.date_joined
        if last_seen > cutoff:
            summary['kept'] += 1
            continue
        summary['purged'] += 1
        if dry_run:
            continue
        home = Path(settings.MEDIA_ROOT) / 'users' / str(user.pk)
        try:
            if home.is_dir():
                shutil.rmtree(home)
        except OSError as exc:
            logger.warning('[visiteur] dossier %s non supprimé : %s', home, exc)
        username = user.username
        user.delete()
        logger.info('[visiteur] identité %s purgée (dernier geste : %s)', username, last_seen)
    return summary
