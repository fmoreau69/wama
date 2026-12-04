"""La route d'un modèle MENÉE de bout en bout : la demande, et la décision de l'étape suivante.

Décision de Fabien, 2026-12-04 : « ne peut-on pas avoir une route d'installation complète par trigger
qui enchaîne les étapes ? Une validation lance l'étape suivante ? » Installer apporte les poids ; il
restait jusqu'à cinq gestes, chacun à lancer à la main après avoir lu le précédent.

TROIS RÔLES, trois endroits :
  • ce qu'il reste à faire se LIT dans `tool_api.plan_model_integration` (`action`), la seule lecture
    de la route — rien de l'état du modèle ne se recopie ici ;
  • ce module enregistre la DEMANDE (`follow`, `stop`) et DÉCIDE (`next_move`) : lancer, attendre un
    humain, s'arrêter, finir. Il se charge partout, la page et l'assistant l'appellent ;
  • l'EXÉCUTION est au serveur de développement (`common/services/dev_routes.py`), qui seul lance
    des rôles (`ROADMAP §16` : jamais le processus web). Sa ronde relit le plan : une validation, une
    installation finie, d'où qu'elles viennent, font donc repartir la route sans déclencheur à poser.

Ce qu'elle ne fait JAMAIS : valider à la place d'un administrateur, installer une librairie pour un
compte qui ne l'est pas, modifier du code, rejouer une étape que rien n'a fait avancer.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: Passages d'un même rôle sans geste humain : le premier, et UN de plus quand la route le demande
#: elle-même (`retry` : « Valider » refuserait la proposition, la reprise lit ce verdict).
MAX_RETRIED = 2

#: Ce que l'on attend de chaque décision, en clair.
DECISIONS = {'manifest': 'le manifeste proposé', 'backend': 'le backend proposé',
             'library': 'la librairie proposée'}

LAUNCH, WAIT, STOP, DONE = 'launch', 'wait', 'stop', 'done'

#: Dit à la fin d'une route qui a fait écrire un backend ou installé une librairie.
RELOAD_NOTE = ("Relancer gunicorn et les workers : les processus en service ne connaissent pas "
               "encore ce qui vient d'être écrit ou installé.")


def follow(model_key: str, user, via: str = '') -> dict:
    """Demande de MENER la route de `model_key` jusqu'à ce que le modèle serve. Reprend la ligne du
    modèle s'il en a une : redemander après un arrêt EST le geste humain qui autorise à rejouer.
    `{'ok', 'followed'}` ou `{'ok': False, 'error'}`."""
    from django.utils import timezone

    from wama.accounts.permissions import is_developer

    from ..models import AIModel, ModelRouteRun
    key = (model_key or '').strip()
    if not is_developer(user):
        return {'ok': False, 'reason': 'forbidden',
                'error': "Mener la route d'un modèle est réservé aux développeurs et administrateurs."}
    row = AIModel.objects.filter(model_key=key).first()
    if row is None:
        return {'ok': False, 'reason': 'not_found', 'error': f"« {key} » n'est pas au catalogue."}
    if not row.is_downloaded and _install_state(key)[0] != 'RUNNING':
        return {'ok': False, 'reason': 'not_downloaded',
                'error': f"« {row.name} » n'est pas installé : l'installer d'abord — la route part "
                         "de ses poids."}
    run, _created = ModelRouteRun.objects.update_or_create(
        model_key=key, defaults={'requested_by': user, 'status': ModelRouteRun.STATUS_ACTIVE,
                                 'step': '', 'history': [], 'created_at': timezone.now(),
                                 'checked_at': None})
    logger.info('[route_run] %s menée à la demande de %s (%s)', key, user, via or '?')
    return {'ok': True, 'followed': as_dict(run)}


def stop(model_key: str, user) -> dict:
    """Arrête de mener la route. Le rôle déjà lancé finit : ce qu'il propose reste à décider."""
    from wama.accounts.permissions import is_developer

    from ..models import ModelRouteRun
    if not is_developer(user):
        return {'ok': False, 'reason': 'forbidden',
                'error': "Réservé aux développeurs et administrateurs."}
    run = ModelRouteRun.objects.filter(model_key=(model_key or '').strip(),
                                       status=ModelRouteRun.STATUS_ACTIVE).first()
    if run is None:
        return {'ok': False, 'reason': 'not_found', 'error': "Cette route n'est pas menée."}
    run.status, run.step = ModelRouteRun.STATUS_STOPPED, f'arrêtée par {user}'
    run.save(update_fields=['status', 'step'])
    return {'ok': True, 'followed': as_dict(run)}


def as_dict(run) -> dict:
    """Ce que la fiche du modèle et l'assistant montrent d'une route menée."""
    waiting_server = run.status == run.STATUS_ACTIVE and run.checked_at is None
    return {'status': run.status, 'status_label': run.get_status_display(),
            'step': run.step or ('demande enregistrée : le serveur de développement la prend à sa '
                                 'prochaine ronde' if waiting_server else ''),
            'running': bool(run.current), 'played': [entry.get('label') for entry in run.history],
            'by': getattr(run.requested_by, 'username', '') or '',
            'since': run.created_at.isoformat()}


def state_of(model_key: str):
    """La route menée de ce modèle, ou None. Annexe d'une lecture : elle ne la fait pas tomber."""
    from django.db import transaction

    from ..models import ModelRouteRun
    try:
        with transaction.atomic():
            run = ModelRouteRun.objects.filter(model_key=model_key).first()
        return as_dict(run) if run else None
    except Exception:
        logger.debug('[route_run] état illisible pour %s', model_key, exc_info=True)
        return None


def active() -> list:
    from ..models import ModelRouteRun
    return list(ModelRouteRun.objects.filter(status=ModelRouteRun.STATUS_ACTIVE)
                .select_related('requested_by').order_by('created_at'))


def _install_state(key: str) -> tuple:
    """`(statut, erreur, clés atteintes)` de la dernière installation demandée sous `key`
    (`InstallEvent`, lu comme le calendrier : une demande abandonnée n'est pas « en cours »)."""
    from django.utils import timezone

    from ..models import InstallEvent
    from .install_history import effective_state
    event = (InstallEvent.objects.filter(kind=InstallEvent.KIND_MODEL, key=key,
                                         action=InstallEvent.ACTION_INSTALL)
             .order_by('-started_at').first())
    if event is None:
        return '', '', []
    status, error, _abandoned = effective_state(event, timezone.now())
    steps = [s for s in (event.detail or {}).get('integration') or [] if isinstance(s, dict)]
    # Plusieurs lignes atteintes : celle qui ne sert pas encore d'abord.
    steps.sort(key=lambda s: bool(s.get('usable')))
    return status, error or '', [s['model'] for s in steps if s.get('model')]


def settle_key(run) -> tuple:
    """Suit l'INSTALLATION d'un candidat : `(WAIT | STOP | DONE | '', texte)`, '' quand la route peut
    se lire. Installé, un candidat devient une ligne du catalogue : la route prend sa clé."""
    from ..models import AIModel, ModelRouteRun
    row = AIModel.objects.filter(model_key=run.model_key).first()
    if row is not None and row.is_downloaded:
        return '', ''
    status, error, reached = _install_state(run.model_key)
    if status == 'RUNNING':
        return WAIT, "les poids s'installent"
    if status == 'FAILURE':
        return STOP, f"l'installation des poids a échoué : {error or 'voir le journal'}"
    if status != 'SUCCESS':
        return STOP, "poids absents, aucune installation en cours : installer le modèle d'abord"
    if not reached:
        return DONE, "installé : rien ne reste à faire"
    if reached[0] != run.model_key:
        ModelRouteRun.objects.filter(model_key=reached[0]).exclude(pk=run.pk).delete()
        run.model_key = reached[0]
        run.save(update_fields=['model_key'])
    return '', ''


def signature(action: dict) -> str:
    """Ce qui fait que deux étapes sont LA MÊME."""
    return ':'.join(filter(None, (action.get('do'), action.get('role'), action.get('library'))))


def label_of(action: dict) -> str:
    return (f"rôle « {action['role']} »" if action.get('do') == 'role'
            else f"installation de la librairie « {action.get('library')} »")


def next_move(run, plan: dict) -> tuple:
    """`(LAUNCH | WAIT | STOP | DONE, texte)` : ce que la route menée fait du plan qu'on vient de
    lire. Pure — ni base, ni lancement."""
    from wama.accounts.permissions import is_admin_tier
    action = plan.get('action')
    step, gesture = plan.get('next_step') or '', plan.get('human_gesture') or ''
    if action is None:
        return DONE, step
    if plan.get('usable') and run.history:
        # Il sert ; seul un essai restait dû, et la proposition qui le rejoue attend peut-être.
        if 'backend' in ((plan.get('state') or {}).get('awaiting_decision') or {}):
            return WAIT, f"attend qu'un administrateur Valide {DECISIONS['backend']}"
        return DONE, "le modèle sert"
    do = action.get('do')
    if do == 'decide':
        return WAIT, f"attend qu'un administrateur Valide {DECISIONS.get(action.get('what'), 'la proposition')}"
    if do not in ('role', 'install_library'):
        return STOP, f"{step} — {gesture}"          # une modification de code : jamais automatique
    played = [entry for entry in run.history if entry.get('signature') == signature(action)]
    if do == 'install_library' and not is_admin_tier(run.requested_by):
        return WAIT, (f"attend qu'un administrateur installe la librairie « {action['library']} » "
                      "(page des librairies)")
    if len(played) >= (MAX_RETRIED if action.get('retry') else 1):
        outcome = played[-1].get('outcome') or 'sans effet'
        return STOP, (f"{label_of(action)} déjà joué ({outcome}) et la route en est au même point : "
                      f"{step}. Relancer la route le rejoue.")
    return LAUNCH, label_of(action)
