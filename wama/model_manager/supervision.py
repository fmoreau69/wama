"""Ce qui attend une décision à la gestion des modèles — poussé au registre de la supervision
(`wama.common.supervision`, 2026-12-02) : les manifestes proposés (modèle, librairie, app… par un
rôle, une mesure ou un auteur), les backends proposés par le rôle `backend`, et les candidats de
la prospection (2026-12-04).

UNE lecture : `waiting_proposals`, celle de la file « Propositions à valider » de chaque page de
registre (`views.api_manifest_proposals` l'appelle). UN geste : `decide_proposal`, celui de ses
boutons (`views.api_manifest_proposal_decide`), de la section « Supervision » et de l'assistant
(`decide_pending`) — les mêmes contrôles refaits, la même suite annoncée. Ces deux natures
s'INSPECTENT : chaque ligne porte son plan.

Les CANDIDATS, eux, tiennent en UNE ligne qui mène à leur page (la forme des souvenirs) : 223 en
base le jour où ils y sont entrés, et en installer un demande souvent de choisir sa variante ou de
lui faire de la place — des gestes de sa card, pas un « oui »."""


def waiting_proposals(kind: str = None) -> tuple:
    """`(manifestes, backends)` en attente, chacun avec ce que « Valider » dirait MAINTENANT : le
    plan d'un manifeste (`proposals.plan` : comblés, divergences, erreurs), les refus des contrôles
    d'un backend (`backend_proposals.refusals`). Rien n'est écrit."""
    # Forme `import <module> as …` : le détecteur de consommateurs de la carte des mécanismes
    # ne reconnaît pas `from wama.common.manifests import proposals` (doc_facts, 19/08).
    import wama.common.manifests.proposals as proposals
    import wama.common.services.backend_proposals as backend_proposals
    items = []
    for obj in proposals.pending(kind or None):
        try:
            items.append({'id': obj.pk, 'name': obj.name, **proposals.plan(obj)})
        except Exception as e:
            items.append({'id': obj.pk, 'kind': obj.manifest_kind, 'key': obj.key,
                          'errors': [f"plan impossible : {type(e).__name__}: {e}"]})
    # Le verdict de « Valider » MAINTENANT (`refusals`), comme le plan d'un manifeste — celui du
    # fichier est celui du rôle, à son heure, sous les contrôles de son heure (2026-11-08).
    backends = []
    for b in backend_proposals.pending():
        try:
            b['checks'] = {**(b.get('checks') or {}), 'errors': backend_proposals.refusals(b['file'])}
        except Exception as e:
            b['checks'] = {**(b.get('checks') or {}), 'errors': [f"contrôles impossibles : {e}"]}
        backends.append(b)
    return items, backends


def _may_read(user) -> bool:
    from .views import is_admin_or_dev
    return is_admin_or_dev(user)


def pending_manifests(user) -> list:
    if not _may_read(user):
        return []
    from wama.accounts.permissions import is_admin_tier
    from wama.common.manifests.proposals import PROPOSAL_NOUNS
    from wama.common.services.dev_tools import proposals_page
    rows = []
    for found in waiting_proposals()[0]:
        kind = found.get('kind') or ''
        rows.append({'id': found['id'], 'by': found.get('origin') or '',
                     'label': f"{PROPOSAL_NOUNS.get(kind, kind)} « {found.get('key') or '?'} »",
                     'detail': (f"{len(found.get('filled') or [])} champ(s) comblé(s), "
                                f"{len(found.get('revised') or [])} valeur(s) remplacée(s), "
                                f"{len(found.get('divergences') or [])} divergence(s), "
                                f"{len(found.get('errors') or [])} erreur(s)"),
                     'inspect_url': proposals_page(kind), 'can_decide': is_admin_tier(user),
                     'decided_by': 'un administrateur'})
    return rows


def pending_backends(user) -> list:
    if not _may_read(user):
        return []
    from wama.accounts.permissions import is_admin_tier
    from wama.common.services.dev_tools import proposals_page
    rows = []
    for found in waiting_proposals()[1]:
        errors = (found.get('checks') or {}).get('errors') or []
        rows.append({'id': found['file'], 'label': f"le backend de « {found.get('model_key') or '?'} »",
                     'detail': (f"{len(errors)} refus des contrôles" if errors else 'contrôles verts')
                               + f" — module {found.get('module') or '?'}",
                     'inspect_url': proposals_page('model'), 'can_decide': is_admin_tier(user),
                     'decided_by': 'un administrateur'})
    return rows


def pending_candidates(user) -> list:
    """Les candidats de la prospection, pour les comptes qui les installent ou les écartent
    (`views.api_prospect_install` / `api_prospect_reject` : administrateurs et développeurs)."""
    if not _may_read(user):
        return []
    from django.urls import reverse

    from .models import AIModel
    from .services.prospector import fold_repacks
    # Le compte de la page (2026-12-08) : un reconditionnement d'un modèle proposé est l'une de ses
    # options, pas un candidat de plus (`prospector.fold_repacks`, la lecture de la page).
    rows, _ = fold_repacks(AIModel.objects.filter(is_proposed=True).only(
        'model_key', 'platform_ref', 'extra_info', 'is_proposed', 'proposal_kind'))
    kinds = [r.proposal_kind for r in rows]
    if not kinds:
        return []
    updates = kinds.count('update')
    return [{'id': 'candidates', 'can_decide': False,
             'inspect_url': f"{reverse('model_manager:index')}?filter=proposed",
             'label': ('1 modèle candidat à examiner' if len(kinds) == 1
                       else f'{len(kinds)} modèles candidats à examiner'),
             'detail': f'{updates} mise(s) à jour, {len(kinds) - updates} nouveauté(s)'}]


def pending_unused(user) -> list:
    """Les modèles que plus rien n'utilise, PROPOSÉS à la désinstallation (`unused_models.flag`,
    2026-12-06) — lus par les administrateurs et les développeurs, tranchés par un administrateur
    (la règle de la désinstallation : `views.api_model_uninstall`)."""
    if not _may_read(user):
        return []
    from django.urls import reverse

    from wama.accounts.permissions import is_admin_tier
    from .services.unused_models import UNUSED_AFTER_DAYS, UNUSED_KEY, flagged
    rows = []
    for model in flagged():
        mark = (model.extra_info or {}).get(UNUSED_KEY) or {}
        used = (mark.get('last_used') or '')[:10]
        rows.append({'id': model.model_key, 'since': mark.get('at'),
                     'label': f"désinstaller « {model.name} » ({model.disk_gb or 0:.1f} Go)",
                     # La raison portée par la marque (motif « inutilisé » ou « dominé », 2026-12-19) ;
                     # une marque d'avant n'en porte pas : la phrase du seul motif d'alors.
                     'detail': (mark.get('reason') or (
                         f"aucun choix ne le nomme, aucun modèle n'en a besoin, aucun tirage "
                         f"automatique ne le retient, aucun usage depuis {UNUSED_AFTER_DAYS} jours"))
                         + (f" (dernier usage : {used})" if used else ' (aucun usage relevé)'),
                     'inspect_url': (f"{reverse('model_manager:index')}?filter=unused"
                                     f"&model={model.model_key}"),
                     'can_decide': is_admin_tier(user), 'decided_by': 'un administrateur'})
    return rows


def decide_unused(user, item_id, accept: bool) -> dict:
    """« Désinstaller » ou « Garder » : `unused_models.decide`, réservé à un administrateur."""
    from wama.accounts.permissions import is_admin_tier
    from .services.unused_models import decide
    if not is_admin_tier(user):
        return {'done': False, 'reason': "désinstaller un modèle est réservé à un administrateur"}
    return decide(str(item_id), bool(accept), user=user)


def pending_unused_libraries(user) -> list:
    """Les librairies que plus rien n'exige dans un environnement, PROPOSÉES au retrait
    (`unused_libraries.flag`, 2026-12-08) — lues par les administrateurs et les développeurs,
    tranchées par un administrateur (la règle du retrait d'une librairie, `LIBRARY_WRITE_ACTIONS`)."""
    if not _may_read(user):
        return []
    from django.urls import reverse

    from wama.accounts.permissions import is_admin_tier
    from .services.unused_libraries import flagged, item_id
    rows = []
    for lib, environment, mark in flagged():
        version = mark.get('version') or ''
        rows.append({'id': item_id(lib.key, environment), 'since': mark.get('at'),
                     'label': f"retirer « {lib.name or lib.key} »{' ' + version if version else ''} "
                              f"de l'environnement « {environment} »",
                     'detail': ("aucun code de WAMA ne l'importe, aucun modèle de cet environnement ne "
                                "l'exige, aucune distribution installée ni aucun manifeste n'en a besoin"),
                     'inspect_url': f"{reverse('model_manager:libraries_catalog')}?library={lib.key}",
                     'can_decide': is_admin_tier(user), 'decided_by': 'un administrateur'})
    return rows


def decide_unused_library(user, item_id, accept: bool) -> dict:
    """« Retirer » ou « Garder » : `unused_libraries.decide`, réservé à un administrateur."""
    from wama.accounts.permissions import is_admin_tier
    from .services.unused_libraries import decide
    if not is_admin_tier(user):
        return {'done': False, 'reason': "retirer une librairie est réservé à un administrateur"}
    return decide(str(item_id), bool(accept), user=user)


def pending_library_updates(user) -> list:
    """Les MISES À JOUR de librairies relevées la nuit (`library_updates.check`, 2026-12-08) : la
    version que PyPI publie, simulée dans l'environnement où la librairie se déclare. Lues par les
    administrateurs et les développeurs ; seule une version qui entre SEULE se met à jour, par un
    administrateur — les autres disent ce que l'installation refuserait, et s'IGNORENT (`can_accept`).
    Inspecter ouvre la FICHE de la librairie (`?library=`), où « Chercher les contraintes » se trouve."""
    if not _may_read(user):
        return []
    from django.urls import reverse

    from wama.accounts.permissions import is_admin_tier
    from .services.library_updates import applicable, item_id, mark_note, pending
    rows = []
    for lib, environment, mark in pending():
        # Le SOCLE est simulé seulement (décision de Fabien du 2026-12-08) : la ligne le dit, s'ignore,
        # ne s'applique pas.
        rows.append({'id': item_id(lib.key, environment), 'since': mark.get('at'),
                     'label': f"mettre à jour « {lib.name or lib.key} » de {mark.get('from')} à "
                              f"{mark.get('to')} dans l'environnement « {environment} »",
                     'detail': mark_note(mark),
                     'inspect_url': f"{reverse('model_manager:libraries_catalog')}?library={lib.key}",
                     'can_decide': is_admin_tier(user),
                     'can_accept': applicable(mark),
                     'decided_by': 'un administrateur'})
    return rows


def decide_library_update(user, item_id, accept: bool) -> dict:
    """« Mettre à jour » ou « Ignorer cette version » : `library_updates.decide`, réservé à un
    administrateur (la règle de l'installation d'une librairie, `LIBRARY_WRITE_ACTIONS`)."""
    from wama.accounts.permissions import is_admin_tier
    from .services.library_updates import decide
    if not is_admin_tier(user):
        return {'done': False, 'reason': "mettre à jour une librairie est réservé à un administrateur"}
    return decide(str(item_id), bool(accept), user=user)


def pending_unused_environments(user) -> list:
    """Les environnements SECONDAIRES dont plus aucun modèle n'a besoin, relevés la nuit
    (`unused_libraries.flag`) — SIGNALÉS seulement : retirer un venv toucherait la connaissance de
    ce qui a fait tourner un pipeline (décision de Fabien du 2026-12-08)."""
    if not _may_read(user):
        return []
    from django.core.cache import cache
    from django.urls import reverse

    from .services.unused_libraries import UNUSED_ENVIRONMENTS_CACHE
    found = cache.get(UNUSED_ENVIRONMENTS_CACHE) or {}
    return [{'id': environment, 'since': found.get('at'), 'can_decide': False,
             'label': f"l'environnement « {environment} » ne sert plus aucun modèle",
             'detail': ("chaque modèle qu'il servait s'exécute désormais ailleurs, ou n'existe plus ; "
                        "son retrait n'est pas encore un geste de WAMA"),
             'inspect_url': reverse('model_manager:libraries_catalog')}
            for environment in found.get('environments') or ()]


def decide_proposal(user, decision: str, proposal_id=None, file: str = '') -> tuple:
    """VALIDER (`apply`) ou REJETER (`reject`) une proposition, un manifeste par son id ou un backend
    par son fichier : `(compte-rendu, code HTTP)`. Réservé à un ADMINISTRATEUR (Fabien, 2026-10-20 :
    « les devs proposent, les admins valident, les utilisateurs utilisent » — `ROADMAP §29`,
    décision b), lu au lieu unique des décisions du chantier (`permissions.is_admin_tier`)."""
    import wama.common.manifests.proposals as proposals
    import wama.common.services.backend_proposals as backend_proposals
    from wama.accounts.permissions import is_admin_tier

    from .views import _integration_next_step
    if not is_admin_tier(user):
        return {'success': False, 'error': "Valider ou rejeter une proposition est "
                                           "réservé à un administrateur."}, 403
    unknown = {'success': False, 'error': f"décision inconnue : {decision!r}"}, 400
    if file:
        # Backend proposé (`{"file": "backend_….json"}`) : Valider ÉCRIT le module — la règle
        # « l'agent n'écrit jamais dans wama/ » est levée pour CE geste (Fabien, 2026-09-29).
        try:
            if decision == 'reject':
                return {'success': backend_proposals.reject(file, user)}, 200
            if decision != 'apply':
                return unknown
            res = backend_proposals.apply(file, user)
        except FileNotFoundError:
            return {'success': False, 'error': 'proposition introuvable'}, 404
        model_key = res.get('model_key')
    else:
        # Une DEMANDE en cours, pas « un manifeste privé » : privé est une portée (`ROADMAP §29`).
        obj = proposals.pending().filter(pk=proposal_id).first()
        if obj is None:
            return {'success': False, 'error': 'proposition introuvable'}, 404
        if decision == 'reject':
            return {'success': proposals.reject(obj)}, 200
        if decision != 'apply':
            return unknown
        res = proposals.apply(obj, user=user)
        model_key = obj.key if obj.manifest_kind == 'model' else None
    applied = bool(res.get('applied'))
    if applied and (file or model_key):
        res.update(_integration_next_step(model_key))
    return {'success': applied, **res}, 200 if applied else 400


def _decide(user, accept: bool, **target) -> dict:
    """Le compte-rendu ENTIER de `decide_proposal` — ce qui a été comblé ou écrit, et l'étape suivante
    de la route (`next_step`, `human_gesture`, `route_remaining`) —, sous la forme du registre."""
    report, _status = decide_proposal(user, 'apply' if accept else 'reject', **target)
    done = report.pop('success')
    if done:
        return {'done': True, **report}
    reason = (report.pop('error', '') or '; '.join(str(e) for e in report.get('errors') or [])
              or "cette proposition n'attendait plus de décision")
    return {'done': False, 'reason': str(reason), **report}


def decide_manifest(user, item_id, accept: bool) -> dict:
    return _decide(user, accept, proposal_id=int(item_id))


def decide_backend(user, item_id, accept: bool) -> dict:
    return _decide(user, accept, file=str(item_id))


def register_kinds() -> None:
    from wama.common.supervision import INSPECT, PAGE, PendingKind, register
    register(PendingKind('manifest', 'Manifeste proposé', 'fa-clipboard-check', INSPECT,
                         'wama.model_manager.supervision:pending_manifests',
                         'wama.model_manager.supervision:decide_manifest'))
    register(PendingKind('backend', 'Backend proposé', 'fa-code', INSPECT,
                         'wama.model_manager.supervision:pending_backends',
                         'wama.model_manager.supervision:decide_backend'))
    register(PendingKind('candidate', 'Modèles candidats', 'fa-wand-magic-sparkles', PAGE,
                         'wama.model_manager.supervision:pending_candidates',
                         how='la page des modèles, filtre « Proposés par IA » : installer ou écarter'))
    register(PendingKind('unused_model', 'Modèle inutilisé', 'fa-box-archive', INSPECT,
                         'wama.model_manager.supervision:pending_unused',
                         'wama.model_manager.supervision:decide_unused',
                         accept_label='Désinstaller', refuse_label='Garder'))
    register(PendingKind('unused_library', 'Librairie inutilisée', 'fa-box-archive', INSPECT,
                         'wama.model_manager.supervision:pending_unused_libraries',
                         'wama.model_manager.supervision:decide_unused_library',
                         accept_label='Retirer', refuse_label='Garder'))
    register(PendingKind('library_update', 'Mise à jour de librairie', 'fa-arrow-up-right-dots', INSPECT,
                         'wama.model_manager.supervision:pending_library_updates',
                         'wama.model_manager.supervision:decide_library_update',
                         accept_label='Mettre à jour', refuse_label='Ignorer cette version'))
    register(PendingKind('unused_environment', 'Environnement sans modèle', 'fa-cubes', PAGE,
                         'wama.model_manager.supervision:pending_unused_environments',
                         how="signalé seulement : retirer un environnement n'est pas encore un geste "
                             "de WAMA (décision de Fabien du 2026-12-08)"))
