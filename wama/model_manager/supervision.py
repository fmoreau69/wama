"""Ce qui attend une décision à la gestion des modèles — poussé au registre de la supervision
(`wama.common.supervision`, 2026-12-02) : les manifestes proposés (modèle, librairie, app… par un
rôle, une mesure ou un auteur) et les backends proposés par le rôle `backend`.

UNE lecture : `waiting_proposals`, celle de la file « Propositions à valider » de chaque page de
registre (`views.api_manifest_proposals` l'appelle). UN geste : l'outil de l'assistant
(`tool_api.decide_model_proposal`), qui passe par la vue de décision — les mêmes contrôles refaits,
la même suite annoncée. Ces deux natures s'INSPECTENT : chaque ligne porte son plan."""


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
                                f"{len(found.get('divergences') or [])} divergence(s), "
                                f"{len(found.get('errors') or [])} erreur(s)"),
                     'inspect_url': proposals_page(kind), 'can_decide': is_admin_tier(user)})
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
                     'inspect_url': proposals_page('model'), 'can_decide': is_admin_tier(user)})
    return rows


def _decide(user, accept: bool, **target) -> dict:
    from wama import tool_api
    report = tool_api.decide_model_proposal(user, 'apply' if accept else 'reject', confirm=True,
                                            **target) or {}
    done = not report.get('error') and report.get('success', True) is not False
    reason = report.get('error') or report.get('detail') or '; '.join(
        str(e) for e in report.get('errors') or [])
    return {'done': done, **({'reason': str(reason)} if reason and not done else {}),
            **{k: v for k, v in report.items() if k in ('written', 'next', 'note')}}


def decide_manifest(user, item_id, accept: bool) -> dict:
    return _decide(user, accept, proposal_id=int(item_id))


def decide_backend(user, item_id, accept: bool) -> dict:
    return _decide(user, accept, file=str(item_id))


def register_kinds() -> None:
    from wama.common.supervision import INSPECT, PendingKind, register
    register(PendingKind('manifest', 'Manifeste proposé', 'fa-clipboard-check', INSPECT,
                         'wama.model_manager.supervision:pending_manifests',
                         'wama.model_manager.supervision:decide_manifest'))
    register(PendingKind('backend', 'Backend proposé', 'fa-code', INSPECT,
                         'wama.model_manager.supervision:pending_backends',
                         'wama.model_manager.supervision:decide_backend'))
