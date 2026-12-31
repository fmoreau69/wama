"""PARTAGE d'un élément de file — la première INTERFACE du mécanisme de visibilité.

DEMANDE DE FABIEN (2026-09-08) : le menu contextuel / le « … » d'une card doit porter
« Partager », et « on parle exclusivement de l'UI, pas du fonctionnement qui est déjà en place ».
C'est exact, et c'est ce que ce module respecte : il n'invente aucun axe de droit, il POSE une
valeur que le substrat lit déjà.

CE QUI EXISTAIT (et qui n'a pas bougé)
--------------------------------------
`ScopedVisibility` (`common/models.py`) : `visibility` ∈ privé / unité / projet / public, plus
`scope_org_unit` et `scope_project`. Les lectures sont filtrées par `scoped_visible_q(user)`.
`PROFILES_PERMISSIONS §7` cadre le tout depuis le 2026-07-31, et §7.5 nommait le trou :
**« il n'existe aucune interface de partage »** — il fallait passer par l'admin Django.
Mesuré le 2026-09-08 : `shareable_models` et `scoped_reads` sont à **10/10** au rapport de
grille. Le mécanisme est donc prêt ; c'est le geste qui manquait. (La photo « 3 ✅ / 6 ❌ » du
§7.4bis datait du 31/07 et était périmée.)

CE QUE CE MODULE FAIT, ET SURTOUT CE QU'IL NE FAIT PAS
------------------------------------------------------
Il écrit `visibility` (+ le scope) sur l'élément ET sur son LOT. Rien d'autre.

⚠⚠ LE LOT N'EST PAS UN DÉTAIL. `PROFILES_PERMISSIONS §7.4bis` le dit noir sur blanc : « une card
partagée sans son batch **n'apparaît pas** » — la file est construite à partir des LOTS. Partager
la seule card produirait un partage qui n'échoue pas et ne marche pas : le destinataire ne verrait
rien, et rien ne le lui dirait. C'est le pire des retours, et c'est pour ça que la propagation est
dans le SERVICE et non à la charge de l'appelant.

⚠ UNE PORTÉE N'ACCORDE AUCUN DROIT D'ÉCRITURE. Elle est en lecture seule **par construction**, pas
par vigilance : `visibility` ne dit QUE qui voit. Les droits sur une INSTANCE vivent dans
`ObjectGrant` (`WAMA_COLLABORATION §4.3` ; ~~S3 `AccessGrant`~~, cité ici jusqu'au 2026-10-03,
porte les droits sur une APP : `PROFILES_PERMISSIONS:392`, « deux tables ») : la demande de
propriété et de collaboration (`access_requests`, 2026-10-03), et depuis le 2026-10-06 le PARTAGE
À UNE PERSONNE (`share_with_person`, plus bas) — seul geste qui accorde la collaboration (E1).
L'UI doit donc DIRE « lecture seule » pour une portée, sans quoi elle promettrait l'écriture.

⚠ Seul le PROPRIÉTAIRE partage. Ce n'est pas une politique inventée ici : `scoped_visible_q`
donne déjà à un destinataire la seule LECTURE, donc lui laisser repartager reviendrait à créer un
droit qui n'existe nulle part.
"""
from wama.common.models import ScopedVisibility, user_projects, user_scope_org_ids
from wama.common.utils.batch_common import batch_of

#: Les portées, DÉRIVÉES du mixin — jamais recopiées. Une 5ᵉ valeur ajoutée au modèle apparaît
#: ici sans geste, et l'UI la propose sans qu'on y touche.
PORTEES = dict(ScopedVisibility.VIS_CHOICES)

#: Les MODES de partage d'une card (`WAMA_COLLABORATION §3bis.1`, décision de Fabien 2026-09-30) —
#: une seule déclaration, lue par la pastille de la card, le menu « … » (« Mon accès ») et la
#: modale « Partager… ». `available` : ce que le code SAIT faire ; un mode non construit est
#: montré GRISÉ (« bientôt ») — décision de Fabien, 2026-10-03. La COLLABORATION existe depuis le
#: même jour (E1-E5 tranchées : accordée à une PERSONNE, sur demande acceptée), la MODIFICATION depuis le
#: 2026-12-28 (`services/forks.py`). `may` : ce que la personne peut faire, dit dans ses notifications.
#: L'icône n'est pas décorative : le niveau se lit au mot ET au signe, jamais à la seule couleur.
SHARE_MODES = (
    {'key': 'read', 'label': 'Lecture seule', 'icon': '👁', 'available': True,
     'may': "vous pouvez le voir, le télécharger et le dupliquer"},
    {'key': 'fork', 'label': 'Modification', 'icon': '✎', 'available': True,
     'may': "vous pouvez en changer les réglages et le relancer : à votre premier changement, WAMA crée votre "
            "propre version, l'original ne bouge pas"},
    {'key': 'collaborate', 'label': 'Collaboration', 'icon': '👥', 'available': True,
     'may': "vous pouvez en modifier les réglages et le relancer ; la suppression reste à son propriétaire"},
)


def share_mode(key: str) -> dict:
    """La déclaration d'un mode (`SHARE_MODES`), ou celle de la lecture si la clé est inconnue."""
    return next((m for m in SHARE_MODES if m['key'] == key), SHARE_MODES[0])
#: Le mode d'un partage tant qu'aucun autre n'existe : la lecture (voir `SHARE_MODES`).
CURRENT_SHARE_MODE = SHARE_MODES[0]


def instance_registries() -> dict:
    """`{surface: registre}` des familles qui se partagent par la modale sans être des cards :
    celles dont le REGISTRE déclare `share_modes` (un document du RAG, 2026-12-01). La surface est
    la clé du registre, l'élément une ligne de son `owner_model`, sa page `url_name` : aucune
    famille n'est nommée ici."""
    from wama.common.registries import REGISTRIES
    return {r.key: r for r in REGISTRIES.values() if r.share_modes}


def instance_models() -> dict:
    """`{surface: modèle}` des familles d'`instance_registries`."""
    from django.apps import apps
    return {key: apps.get_model(r.owner_model) for key, r in instance_registries().items()}


def instance_registry(obj):
    """Le registre d'un élément (ou d'un modèle) partageable hors des files, sinon None.

    Une LIGNE se reconnaît à sa famille comme partout (`registries.family_of` : sa table, et son
    kind quand c'est un manifeste — plusieurs familles partagent le magasin des manifestes) ; un
    MODÈLE seul, à la famille qui le porte quand elle est unique. Cartographie du 2026-12-07
    (`WAMA_COLLABORATION §4.8`, écart 2) : la lecture par la table seule ne distinguait pas deux
    kinds de manifestes."""
    families = instance_registries()
    if not isinstance(obj, type):
        from wama.common.registries import family_of
        family = family_of(obj)
        return family if family is not None and family.key in families else None
    label = obj._meta.label
    found = [r for r in families.values() if r.owner_model == label]
    return found[0] if len(found) == 1 else None


def element_family(obj):
    """La famille de registre d'un élément hors des files — celle de la modale
    (`instance_registry`), sinon toute famille portée qui le déclare (`registries.family_of`) —, ou
    None pour une card. Ce qu'une notification et « Mes partages » DISENT de lui : sa famille et sa
    page, jamais « votre file »."""
    family = instance_registry(obj)
    if family is None and not isinstance(obj, type):
        from wama.common.registries import family_of
        family = family_of(obj)
    return family


def instance_page(obj) -> str:
    """La page d'un élément partageable hors des files (`url_name` de son registre), sinon ''."""
    from django.urls import NoReverseMatch, reverse
    registry = element_family(obj)
    if registry is None or not registry.url_name:
        return ''
    try:
        return reverse(registry.url_name)
    except NoReverseMatch:
        return ''


def main_unit_ids(user) -> set:
    """Les ids de l'unité PRINCIPALE du compte (`profile_org_codes`, l'unité locale), vide sans
    elle — la borne d'une famille qui déclare `share_main_unit_only`."""
    from wama.common.models import OrgUnit, profile_org_codes
    codes = profile_org_codes(getattr(user, 'profile', None))
    return set(OrgUnit.local().filter(code__in=codes).values_list('pk', flat=True)) if codes else set()


def offered_scopes(user, model) -> list:
    """Les portées que `user` peut offrir à un élément de `model` (un modèle, ou l'élément lui-même :
    sa famille se lit alors à son kind) : `portees_offrables`, bornées par ce que son registre
    déclare pour une famille hors des files (`share_scopes`, et l'unité principale seule avec
    `share_main_unit_only`)."""
    registry = instance_registry(model)
    offers = portees_offrables(user)
    if registry is None:
        return offers
    if registry.share_scopes:
        offers = [o for o in offers if o['valeur'] in registry.share_scopes]
    # `getattr` : un champ neuf du registre, lu par un processus qui a pu charger le registre avant
    # lui (worker en service) — jamais une erreur 500 pour autant.
    if getattr(registry, 'share_main_unit_only', False):
        main = main_unit_ids(user)
        offers = [o if o['valeur'] != ScopedVisibility.VIS_UNIT
                  else {**o, 'cibles': [c for c in o['cibles'] if c['id'] in main]} for o in offers]
        offers = [o for o in offers if o['valeur'] != ScopedVisibility.VIS_UNIT or o['cibles']]
    return offers


def offered_modes(model) -> list:
    """Les modes de partage (`SHARE_MODES`) d'un élément de `model` : ceux que son registre déclare
    (`share_modes`) pour une famille hors des files, tous pour une card."""
    registry = instance_registry(model)
    return [m for m in SHARE_MODES if registry is None or m['key'] in registry.share_modes]


def _where(obj) -> str:
    """Où le destinataire retrouve ce qu'on lui partage : sa file, ou la page de sa famille."""
    registry = element_family(obj)
    return (f"dans « {registry.label} »" if registry is not None else "dans votre file")


def _family_label(obj) -> str:
    """Le nom de la famille d'un élément dans une notification : l'app, ou le registre."""
    from wama.common.models import Project
    if isinstance(obj, Project):           # sans registre : ses classeurs le portent
        return 'Projet'
    registry = element_family(obj)
    return registry.label if registry is not None else obj._meta.app_label


def content_of(obj):
    """Le module qui sait ce que le partage de `obj` EMPORTE d'autre que lui — un classeur, son contenu
    (2026-12-26) : le module de gestes de sa famille quand il porte les crochets de contenu
    (`Registry.gestures`), sinon None."""
    registry = instance_registry(obj)
    if registry is None or not registry.gestures:
        return None
    import importlib
    module = importlib.import_module(registry.gestures)
    return module if hasattr(module, 'follow') else None


def content_subjects(obj) -> list:
    """Ce que le contenu emporté par `obj` porte d'une personne — demandé avec `consent_subject`."""
    module = content_of(obj)
    return module.share_subjects(obj) if module is not None else []


def follow_content(obj, person=None) -> dict:
    """Le partage de `obj` vient de changer (pour `person`, ou sa portée) : ce qu'il emporte suit.
    `{}` pour tout élément qui n'emporte rien."""
    module = content_of(obj)
    return module.follow(obj, person) if module is not None else {}


def shareable_model(surface: str):
    """Le modèle d'ÉLÉMENT que vise une surface de partage : une surface de file
    (`PreviewRegistry`), sinon une instance qui déclare la sienne (`instance_models`), sinon None."""
    from wama.common.utils.preview_registry import PreviewRegistry
    return PreviewRegistry.get_model(surface) or instance_models().get(surface)


def shares_overview(user, limit: int = 200) -> dict:
    """Ce que montre la page « Partages » (`WAMA_COLLABORATION §5.3`, 2026-10-03) : ce que `user` a
    PARTAGÉ (portée, collaborateurs, de quoi retirer) et ce qu'on LUI a partagé (de qui, avec quel
    accès), plus les demandes en attente dans les deux sens.

    L'unité est l'ENTRÉE de file (le lot, ou la card sans lot) — celle du partage, du rangement et
    de la collaboration. Les modèles se DÉRIVENT des surfaces enregistrées (`PreviewRegistry`) :
    aucune app n'est nommée ici. Depuis le 2026-10-20, les éléments de CATALOGUE qui ont un
    auteur s'y ajoutent, dérivés des registres portés (`catalogue_owned_rows`)."""
    from django.db.models import Q
    from wama.common.models import ObjectGrant, owner_field_of
    from wama.common.registries import MANIFEST_MODEL, family_rows
    from wama.common.services.access_requests import _label, entry_of, target
    from wama.common.services.reception import owner_label, received_mode
    from wama.common.utils.batch_common import batch_model_for
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.common.utils.scoping import listable_by

    from wama.common.app_registry import app_identity
    from wama.common.services.journal import app_queue_url
    from wama.common.utils.detail_registry import DetailRegistry

    held = []                                      # (ligne, ses cards, partagée depuis), pour `_tell_changes`

    def _members(entry, is_lot, element_model):
        """Les cards que `user` voit dans l'entrée : l'élément lui-même, ou celles du LOT — les lectures
        de la file (`batch_elements`, `visible_members`). Le volet montre l'aperçu et le détail de la
        première ; dans une app, le lot se lit par ses cards présentes dans la page."""
        if not is_lot:
            return [entry]
        from wama.common.utils.batch_common import batch_elements, visible_members
        return list(visible_members(user, entry, batch_elements(entry, element_model)))

    def _tell_changes():
        """Ce que les AUTRES ont modifié sur ce qui est partagé, lu à l'historique des cards (2026-12-27,
        demande de Fabien) : combien, et le dernier geste. Le détail est au volet, dans l'historique de la
        card — celle du lot qu'ils ont touchée en dernier."""
        from wama.common.services.setting_changes import changes_by_others
        told = changes_by_others([cards for _row, cards, _since in held], user, [since for _row, _cards, since in held])
        for (row, members, _since), changes in zip(held, told):
            if not changes:
                continue
            item = changes.pop('item')
            row['changes'] = {**changes, 'on': _label(item) if row['nature'] == 'lot' else ''}
            if len(members) > 1:
                row['preview_url'] = DetailRegistry.preview_url(row['surface'], item.pk)

    def describe(entry, surface, element_model, mine):
        is_lot = entry._meta.model is batch_model_for(element_model)
        app = entry._meta.app_label
        members = _members(entry, is_lot, element_model)
        # Une instance hors des files (`instance_registries`) se dit par sa famille et sa page —
        # lue sur la ligne : plusieurs familles partagent le magasin des manifestes.
        family = instance_registry(entry)
        row = {'app': app, 'surface': surface, 'page': family is not None,
               'app_label': family.label if family is not None else app_identity(app)['label'],
               'pk': entry.pk, 'nature': 'lot' if is_lot else 'element',
               'label': _label(entry),
               'scope': scope_label(entry), 'scope_since': scope_since(entry),
               # La page de file de l'app (`journal.app_queue_url`, la lecture du journal) et,
               # pour un ÉLÉMENT, le crochet de l'inspecteur commun : le volet montre son
               # aperçu et son détail comme dans la file (`DetailRegistry.preview_url`).
               'url': instance_page(entry) if family is not None else app_queue_url(app),
               'preview_url': DetailRegistry.preview_url(surface, members[0].pk) if members else ''}
        if family is None:
            held.append((row, members, shared_since(entry)))
        if mine:
            # Les PERSONNES (partage nominatif, ou collaboration accordée sur demande) : une
            # par personne, son mode, depuis quand — et de quoi la retirer (E5).
            row['persons'] = persons_of(entry)
            # Ce qui attend sur lui — un retrait, un dessaisissement (2026-12-23, `share_removal`).
            from wama.common.services.share_removal import pending_state
            row['pending'] = pending_state(entry)
        else:
            row['owner'] = owner_label(entry)
            row['mode'] = received_mode(user, entry)[0]
            # QUI le lui a partagé, quand ce n'est plus son propriétaire (un partage TRANSMIS avec
            # l'élément, 2026-12-23 — Fabien : « donner l'information de qui partage »).
            from wama.common.models import owner_id_of
            given = (ObjectGrant.in_force().filter(object_type=entry._meta.label, object_id=entry.pk,
                                                   beneficiary=user, granted_by__isnull=False,
                                                   level__in=ObjectGrant.VISIBLE_LEVELS)
                     .exclude(granted_by_id=owner_id_of(entry)).select_related('granted_by').first())
            row['shared_by'] = given.granted_by.username if given is not None else ''
        return row

    shared, received, seen = [], [], set()
    import logging
    from django.db import DatabaseError, transaction
    surfaces = ([(surface, PreviewRegistry.get_model(surface))
                 for surface in PreviewRegistry.list_registered()]
                + list(instance_models().items()))
    for surface, model in surfaces:
        manager = getattr(model, '_default_manager', None)
        if model is None or not hasattr(manager, 'visible_to'):
            continue
        # Une surface dont la table ne suit pas son modèle (jumelle de bac à sable non migrée,
        # mesuré le 2026-10-03 sur `writer_01`) ne doit pas faire tomber toute la page.
        try:
            with transaction.atomic():
                # Partagé par une PORTÉE, ou à des PERSONNES seulement (élément resté privé).
                named = (ObjectGrant.in_force().filter(object_type=model._meta.label,
                                                       level__in=ObjectGrant.VISIBLE_LEVELS)
                         .values('object_id'))
                owner = {owner_field_of(model): user}
                rows = manager.all()
                family = instance_registry(model)
                if family is not None and family.owner_model == MANIFEST_MODEL:
                    rows = family_rows(family)
                mine = list(rows.filter(**owner)
                            .filter(~Q(visibility=ScopedVisibility.VIS_PRIVATE) | Q(pk__in=named))
                            [:limit])
                # Un élément SYSTÈME (sans propriétaire) n'est partagé par personne : il n'y figure pas.
                theirs = list(listable_by(rows, user).exclude(**owner)
                              .exclude(**{f'{owner_field_of(model)}__isnull': True})[:limit])
        except DatabaseError as exc:
            logging.getLogger(__name__).warning('[partages] surface %s illisible : %s', surface, exc)
            continue
        for element, bucket, is_mine in [(e, shared, True) for e in mine] + \
                                         [(e, received, False) for e in theirs]:
            entry = entry_of(element)
            key = (entry._meta.label, entry.pk)
            if key not in seen:
                seen.add(key)
                bucket.append(describe(entry, surface, model, is_mine))
    _tell_changes()

    incoming, outgoing = pending_requests(user)
    # Les éléments de CATALOGUE qu'un compte possède (skills de prompt, thèmes de charte,
    # fonctions et modèles d'utilisateur — `ROADMAP §29`) : la même page, pas une seconde.
    cat_shared, cat_received = _catalogue_shares(user, limit)
    app_shared, app_received, app_incoming, app_outgoing = _sandbox_app_shares(user)
    return {'shared': shared + cat_shared + app_shared,
            'received': received + cat_received + app_received,
            'incoming': incoming + app_incoming, 'outgoing': outgoing + app_outgoing}


def pending_requests(user) -> tuple:
    """`(entrantes, sortantes)` — les demandes d'accès et les PROPOSITIONS de partage qui attendent,
    dans les deux sens : à `user` de répondre, ou les siennes en attente. UNE lecture, pour la page
    « Partages » (`shares_overview`) et pour la supervision (`supervision_builtin`, 2026-12-02 — elle
    vivait dans `shares_overview`). Une proposition porte `verb` (entrante) ou `mine` (sortante)."""
    from django.db.models import Q
    from wama.common.models import ObjectGrant, owner_id_of
    from wama.common.services.access_requests import _label, target
    incoming, outgoing = [], []
    # Une PROPOSITION passée en arbitrage (un retrait, `share_removal`) n'est pas une demande d'accès :
    # elle se lit plus bas, avec les propositions (revérification du 2026-12-23 — son propriétaire la
    # voyait « en attente de votre réponse », sans pouvoir y répondre).
    for grant in ObjectGrant.objects.filter(state=ObjectGrant.STATE_REQUESTED, offered=False).select_related(
            'beneficiary'):
        obj = target(grant)
        if obj is None:
            continue
        row = {'id': grant.pk, 'level': grant.get_level_display(), 'label': _label(obj),
               'app': obj._meta.app_label, 'who': grant.beneficiary.username,
               'created_at': grant.created_at}
        if owner_id_of(obj) == user.pk:
            incoming.append(row)
        elif grant.beneficiary_id == user.pk:
            outgoing.append(row)
    # Les PROPOSITIONS de partage qui attendent la réponse de leur destinataire (2026-12-01) : à
    # lui de répondre, à leur auteur de les voir en attente — la même liste que les demandes.
    # `getattr` : l'état neuf, lu par un worker qui a pu charger les modèles avant lui.
    from wama.common.services.protection_requests import LEVEL as UNPROTECT
    removal_levels = getattr(ObjectGrant, 'REMOVAL_LEVELS', ('remove',))
    for grant in (ObjectGrant.objects.filter(
                      Q(state=getattr(ObjectGrant, 'STATE_OFFERED', 'offered'))
                      | Q(state=ObjectGrant.STATE_REQUESTED, offered=True, level__in=(*removal_levels, UNPROTECT)))
                  .filter(Q(beneficiary=user) | Q(granted_by=user))
                  .select_related('beneficiary', 'granted_by')):
        obj = target(grant)
        if obj is None:
            continue
        row = {'id': grant.pk, 'level': grant.get_level_display(), 'label': _label(obj),
               'app': _family_label(obj), 'created_at': grant.created_at}
        if grant.level == UNPROTECT:
            if grant.beneficiary_id == user.pk:
                incoming.append({**row, 'who': getattr(grant.granted_by, 'username', ''),
                                 'verb': 'vous demande de lever la protection de'})
            else:
                outgoing.append({**row, 'mine': 'Votre demande ' + ('à qui la tient' if grant.beneficiary_id
                                                                    else 'aux administrateurs')})
            continue
        if grant.level in removal_levels:
            # Un RETRAIT — pour tous, ou d'un partage (2026-12-23, `share_removal`) : à son destinataire,
            # ou en arbitrage aux administrateurs ; son auteur voit chaque partage en attente, sans le
            # nom d'une personne dont le partage lui a été transmis (`party_label`).
            from wama.common.services.share_removal import party_label
            arbitrated = grant.state == ObjectGrant.STATE_REQUESTED
            if grant.beneficiary_id == user.pk and not arbitrated:
                incoming.append({**row, 'who': getattr(grant.granted_by, 'username', ''),
                                 'verb': 'vous demande le retrait de'})
            elif grant.granted_by_id == user.pk:
                outgoing.append({**row, 'mine': f"Votre demande de retrait à {party_label(grant, obj, user)}"
                                 + (" — en arbitrage" if arbitrated else '')})
            continue
        if grant.beneficiary_id == user.pk:
            incoming.append({**row, 'who': getattr(grant.granted_by, 'username', ''),
                             'verb': 'vous propose'})
        elif owner_id_of(obj) == user.pk or grant.granted_by_id == user.pk and grant.level == ObjectGrant.LEVEL_OWN:
            outgoing.append({**row, 'who': grant.beneficiary.username,
                             'mine': f"Votre proposition à {grant.beneficiary.username}"})
    return incoming, outgoing


def _sandbox_app_shares(user):
    """Les APPS partagées avec des personnes (`accounts.AccessGrant`, 2026-11-02), chacune dans son mode
    (`SHARE_MODES`) — par `user` (auteur, ou administrateur), à lui, et les demandes dans les deux sens : la même
    page que les autres partages, jamais une liste à côté."""
    from django.urls import reverse
    from wama.accounts import app_access
    data = app_access.overview(user)

    def person(row):
        return {'grant': row['id'], 'name': row['who'], 'mode': row['mode'], 'since': row['since'],
                'revoke_url': reverse('accounts:app-access-revoke', args=[row['id']])}

    def request(row):
        return {'id': row['id'], 'level': row['level'], 'label': row['app_label'],
                'app': row['app'], 'who': row['who'], 'created_at': row['created_at'],
                'url': row['url']}
    shared = [{'app': s['app'], 'app_label': s['app_label'], 'nature': 'app', 'pk': s['app'],
               'label': s['app_label'], 'scope': '', 'scope_since': s['persons'][0]['since'],
               'url': s['url'], 'preview_url': '', 'persons': [person(p) for p in s['persons']]}
              for s in data['shared']]
    received = [{'app': r['app'], 'app_label': r['app_label'], 'nature': 'app', 'pk': r['app'],
                 'label': r['app_label'], 'scope': '', 'scope_since': r['grant']['since'],
                 'url': r['url'], 'preview_url': '', 'owner': r['owner'], 'mode': r['grant']['mode']}
                for r in data['received']]
    return (shared, received, [request(r) for r in data['incoming']],
            [request(r) for r in data['outgoing']])


def scope_label(element) -> str:
    """La portée d'un élément partagé, dite par sa CIBLE (« LESCOT », « Projet X », « Public ») —
    ce que la pastille de la card affiche chez son propriétaire. '' s'il est privé."""
    vis = getattr(element, 'visibility', ScopedVisibility.VIS_PRIVATE)
    if vis == ScopedVisibility.VIS_PRIVATE:
        return ''
    # Une ligne `ScopedVisibility` porte sa cible ; un manifeste en porte le CODE, lu ici.
    if vis == ScopedVisibility.VIS_UNIT and getattr(element, 'scope_org_unit', None):
        from wama.common.models import OrgUnit
        unit = element.scope_org_unit
        unit = OrgUnit.resolve_qualified(unit) or unit if isinstance(unit, str) else unit
        return getattr(unit, 'name', unit)
    if vis == ScopedVisibility.VIS_PROJECT and getattr(element, 'scope_project', None):
        from wama.common.models import Project
        project = element.scope_project
        if isinstance(project, str):
            project = Project.objects.filter(code=project).first() or project
        return str(project)
    return PORTEES.get(vis, vis)


# ── La portée comme UN choix (`private`, `public`, `unit:<id>`, `project:<id>`) ───────────────
# La forme d'un `<select>` de portée, pour les éléments qui se partagent hors de la modale des
# cards : les éléments de CATALOGUE qu'un compte possède (thème de charte, skill de prompt…,
# `ROADMAP §29`). Née au Profil pour les thèmes (`accounts/views`, 2026-10-20), sortie ici à la
# revérification du jour même, quand les skills la recopiaient.

def scope_choices(user, model=None) -> list:
    """Les portées que `user` peut offrir, à plat : `[{value, label}]` (`portees_offrables`) — à un
    élément de `model` quand il est nommé (`offered_scopes` : bornées par ce que son registre
    déclare ; les niveaux d'un document du RAG, 2026-12-08)."""
    return flat_scopes(offered_scopes(user, model) if model is not None else portees_offrables(user))


def flat_scopes(offers) -> list:
    """`[{value, label}]` d'une offre de portées (`offered_scopes`, `portees_offrables`) : LA mise à plat,
    celle de `scope_choices` et de l'outil de partage, qui lit l'offre que la modale reçoit (2026-12-22)."""
    flat = []
    for offer in offers or []:
        if offer['cibles']:
            flat += [{'value': f"{offer['valeur']}:{c['id']}",
                      'label': f"{offer['libelle']} — {c['libelle']}"} for c in offer['cibles']]
        else:
            flat.append({'value': offer['valeur'], 'label': offer['libelle']})
    return flat


def scope_value(element) -> str:
    """La portée COURANTE d'un élément dans la forme de `scope_choices`."""
    from wama.common.models import scope_ids
    vis = getattr(element, 'visibility', ScopedVisibility.VIS_PRIVATE)
    unit_id, project_id = scope_ids(element)
    if vis == ScopedVisibility.VIS_UNIT and unit_id:
        return f'unit:{unit_id}'
    if vis == ScopedVisibility.VIS_PROJECT and project_id:
        return f'project:{project_id}'
    return vis


def scope_parts(scope: str) -> tuple:
    """`(visibilité, cible)` d'une portée écrite dans la forme de `scope_choices` (`unit:<id>`,
    `project:<id>`, `private`, `public`) — `cible` = l'id de l'unité ou du projet, sinon ''.
    LA lecture de cette forme : `share_scope` et les niveaux du RAG (`memory.index.parse_level`)."""
    visibility, _, target = (scope or ScopedVisibility.VIS_PRIVATE).strip().partition(':')
    return visibility, target.strip()


def share_scope(user, element, scope: str, consent: bool = False) -> dict:
    """Pose la portée `scope` (forme de `scope_choices`) par `partager`."""
    visibility, target = scope_parts(scope)
    return partager(user, element, visibility,
                    org_unit_id=target if visibility == ScopedVisibility.VIS_UNIT else None,
                    project_id=target if visibility == ScopedVisibility.VIS_PROJECT else None,
                    consent=consent)


def catalogue_owned_rows():
    """Les familles du CATALOGUE dont une ligne a un auteur (`owner`) : `[(registre, modèle)]`,
    lues des registres portés (`Registry.owner_model`) — aucune famille n'est nommée ici. Les
    instances (cards, RAG, souvenirs) ont un `user` et leurs propres pages."""
    from django.apps import apps
    from django.core.exceptions import FieldDoesNotExist
    from wama.common.registries import CARRIED, REGISTRIES
    out = []
    for r in REGISTRIES.values():
        if r.provenance not in CARRIED or not r.owner_model:
            continue
        model = apps.get_model(r.owner_model)
        try:
            model._meta.get_field('owner')
        except FieldDoesNotExist:
            continue
        out.append((r, model))
    return out


def _catalogue_shares(user, limit: int):
    """Les éléments de CATALOGUE partagés — par `user` (`shared`) et à lui (`received`) — pour la
    page « Partages ». Un élément système n'est partagé par personne : il n'y figure pas."""
    import logging
    from django.db import DatabaseError, transaction
    from django.urls import NoReverseMatch, reverse
    from wama.common.models import scope_relations, scoped_visible_q
    from wama.common.registries import family_rows
    shared, received = [], []
    modal = instance_registries()
    for registry, model in catalogue_owned_rows():
        # Une famille partagée par la MODALE (`share_modes`) se lit avec les surfaces, personnes
        # comprises (`shares_overview`) : la lire ici aussi la montrerait deux fois.
        if registry.key in modal:
            continue
        try:
            url = reverse(registry.url_name) if registry.url_name else ''
        except NoReverseMatch:
            url = ''
        try:
            with transaction.atomic():
                base = (family_rows(registry).exclude(visibility=ScopedVisibility.VIS_PRIVATE)
                        .select_related('owner', *scope_relations(model)))
                mine = list(base.filter(owner=user)[:limit])
                theirs = list(base.filter(scoped_visible_q(user, owner_field='owner', model=model))
                              .exclude(owner=user).exclude(owner__isnull=True)[:limit])
        except DatabaseError as exc:
            logging.getLogger(__name__).warning('[partages] %s illisible : %s', registry.key, exc)
            continue
        for row, bucket, is_mine in [(r, shared, True) for r in mine] + \
                                    [(r, received, False) for r in theirs]:
            item = {'app': registry.key, 'app_label': registry.label, 'registry': registry.key,
                    'pk': row.pk, 'nature': 'catalogue',
                    'label': getattr(row, 'name', '') or str(row),
                    'scope': scope_label(row), 'scope_since': scope_since(row), 'url': url,
                    'preview_url': ''}
            if not is_mine:
                item['owner'] = row.owner.get_username()
                item['mode'] = CURRENT_SHARE_MODE
            bucket.append(item)
    return shared, received


class RefusDePartage(Exception):
    """Refus MOTIVÉ : le motif est destiné à l'utilisateur, pas au journal."""


# ── CONSENTEMENT : partager un élément qui porte une PERSONNE (2026-09-30) ──────────────────
# Décision de Fabien : « s'il partage, c'est pour le rendre atteignable aux autres utilisateurs ;
# il faut juste le prévenir et lui faire valider le consentement. Sinon, il annule. Il peut aussi
# retirer le partage à tout moment. » L'élément DÉCLARE ce qu'il porte d'une personne
# (`share_consent_subject()`) ; ce module n'en connaît aucun. Le texte validé est tracé
# (`common.ShareConsent`), le retrait aussi.

#: Le texte que l'on fait VALIDER. Versionné par sa date : une ligne de `ShareConsent` garde le
#: texte EXACT, donc changer ce texte ne réécrit jamais ce qui a été consenti.
CONSENT_STATEMENT = (
    "Cet élément contient {subject}. En le partageant, je le rends utilisable par les personnes "
    "de la portée choisie. J'atteste qu'il s'agit de la mienne, ou que j'ai l'accord de la ou des "
    "personnes concernées pour ce partage. Je peux retirer ce partage à tout moment."
)


#: Partager un élément PROTÉGÉ reste possible, par un geste qui NOMME le verrou (Fabien, 2026-12-28 : « non
#: partageable sauf geste explicite ») — jamais par ricochet : un classeur ne l'emporte pas (`binder_sharing`).
PROTECTION_STATEMENT = (
    "{told}. Je le partage malgré tout, avec les seules personnes de ce partage. Sa protection vaut aussi chez "
    "elles, et je peux retirer ce partage à tout moment."
)


def share_statement(subject: str, told: str = '') -> str:
    """Le texte à valider avant de partager : le verrou nommé, puis ce que l'élément porte d'une personne."""
    return ' '.join(filter(None, [
        PROTECTION_STATEMENT.format(told=told[:1].upper() + told[1:]) if told else '',
        CONSENT_STATEMENT.format(subject=subject) if subject else '']))


class ConsentRequired(RefusDePartage):
    """Le partage d'un élément personnel, ou protégé, attend l'accord de celui qui partage. `told` : ce qu'on
    dit de sa protection (`protection.told_of`)."""

    def __init__(self, subject: str, told: str = ''):
        self.subject = subject
        self.statement = share_statement(subject, told)
        super().__init__(f"{told} : « Partager… » vous le fait confirmer" if told
                         else f"consentement requis : cet élément contient {subject}")


def consent_subject(element) -> str:
    """Ce que l'élément porte d'une personne (« la voix d'une personne »), ou '' — DÉCLARÉ par
    son modèle (`share_consent_subject()`). Un modèle qui ne déclare rien n'en demande pas."""
    declared = getattr(element, 'share_consent_subject', None)
    try:
        return (declared() if callable(declared) else '') or ''
    except Exception:
        return ''


def _consent_gate(subjects, visibility, consent: bool, objects=(), user=None) -> tuple:
    """`(sujet, ce qu'on dit de la protection)` — ce qui exige un accord pour cette portée, '' sinon ; lève s'il
    manque. `objects` : ce que ce partage donne à voir, l'élément visé en tête."""
    from wama.common.services.protection import DECIDED_IN_WAMA, held_by_another, told_of
    from wama.common.services.protection_context import a_person_decides
    subject = next((s for s in subjects if s), '')
    opens = visibility != ScopedVisibility.VIS_PRIVATE
    if opens and (reason := held_by_another(user, objects)):
        raise RefusDePartage(reason)
    told = told_of(objects) if opens else ''
    if told and not a_person_decides():
        raise RefusDePartage(DECIDED_IN_WAMA)
    if (subject or told) and opens and not consent:
        raise ConsentRequired(subject, told)
    return subject, told


def _record_consent(user, element, visibility, unite, projet, subject, told=''):
    """Une ligne par geste sur un élément personnel, ou protégé (`told`) : partage consenti ou retrait."""
    from wama.common.models import ShareConsent
    withdrawal = visibility == ScopedVisibility.VIS_PRIVATE
    ShareConsent.objects.create(
        object_type=element._meta.label, object_id=element.pk,
        user=user if getattr(user, 'pk', None) else None,
        username=getattr(user, 'username', '') or '',
        visibility=visibility, scope_org_unit_id=unite, scope_project_id=projet,
        subject=subject or told, statement='' if withdrawal else share_statement(subject, told))


def portees_offrables(user) -> list:
    """Ce que CET utilisateur peut offrir, avec les cibles réelles de chaque portée.

    Rendu : liste de {`valeur`, `libelle`, `cibles`: [{id, libelle}] | None}.
    Une portée sans cible n'est PAS offerte : proposer « Unité » à quelqu'un dont le profil ne
    porte aucune affiliation afficherait un choix qui ne peut pas aboutir. C'est la même règle
    que les attributs du glisser-déposer — *ce qui n'est pas déclaré n'existe pas*.
    """
    from wama.common.models import OrgUnit, Project

    offres = [
        {'valeur': ScopedVisibility.VIS_PRIVATE,
         'libelle': PORTEES[ScopedVisibility.VIS_PRIVATE], 'cibles': None},
    ]

    # UNITÉ — les unités qui COUVRENT l'utilisateur (ses rattachements et leurs ancêtres).
    # Partager au labo est légitime pour un membre d'une équipe du labo : c'est exactement
    # l'ensemble que `scoped_visible_q` accepte en lecture, donc offrir autre chose créerait
    # un partage que personne ne verrait.
    ids = user_scope_org_ids(user)
    if ids:
        # `OrgUnit.Meta.ordering = ['name']` : pas de tri à repréciser. Le TYPE est affiché avec
        # le nom parce que l'arbre mêle université, labo et équipe — « LESCOT » seul ne dit pas
        # à quelle échelle on partage, et c'est précisément ce que l'utilisateur choisit.
        unites = [{'id': u.id, 'libelle': f"{u.name} ({u.get_unit_type_display()})"}
                  for u in OrgUnit.objects.filter(id__in=ids)]
        if unites:
            offres.append({'valeur': ScopedVisibility.VIS_UNIT,
                           'libelle': PORTEES[ScopedVisibility.VIS_UNIT], 'cibles': unites})

    # PROJET — ceux dont il est membre. Le scope projet TRAVERSE les organisations
    # (partenaires d'un autre labo) : c'est sa raison d'être, cf. le mixin.
    pids = user_projects(user)
    if pids:
        projets = [{'id': p.id, 'libelle': str(p)}
                   for p in Project.objects.filter(id__in=pids)]
        if projets:
            offres.append({'valeur': ScopedVisibility.VIS_PROJECT,
                           'libelle': PORTEES[ScopedVisibility.VIS_PROJECT], 'cibles': projets})

    offres.append({'valeur': ScopedVisibility.VIS_PUBLIC,
                   'libelle': PORTEES[ScopedVisibility.VIS_PUBLIC], 'cibles': None})
    return offres


def _verifier_cible(user, visibility, org_unit_id, project_id, covering: bool = True):
    """Rend le couple (org_unit_id, project_id) NETTOYÉ, ou lève. `covering` faux : la cible est
    exigée mais n'a pas à couvrir `user` — un administrateur qui ARBITRE (`moderate_scope`).

    Nettoyé, pas seulement validé : passer d'« unité » à « public » doit EFFACER le scope
    précédent. Sans ça un objet resterait rattaché à une unité qu'il ne concerne plus, et le
    jour où on le repasserait en `unit` il redeviendrait visible par cette unité-là sans que
    personne ne l'ait demandé.
    """
    if visibility == ScopedVisibility.VIS_UNIT:
        if not org_unit_id:
            raise RefusDePartage("aucune unité choisie")
        if covering and int(org_unit_id) not in user_scope_org_ids(user):
            raise RefusDePartage("cette unité ne vous couvre pas")
        return int(org_unit_id), None
    if visibility == ScopedVisibility.VIS_PROJECT:
        if not project_id:
            raise RefusDePartage("aucun projet choisi")
        if covering and int(project_id) not in user_projects(user):
            raise RefusDePartage("vous n'êtes pas membre de ce projet")
        return None, int(project_id)
    return None, None


def _porte_la_visibilite(obj) -> bool:
    return isinstance(obj, ScopedVisibility) or hasattr(obj, 'visibility')


def _poser(objet, visibility, unite, projet, user=None, through=None, by_hand=True) -> dict:
    """Pose la portée et sa mémoire datée ; rend ce que le contenu en a suivi (`follow_content`).
    `through` : le classeur par lequel elle est donnée — c'est lui qui fait suivre, pas l'élément.
    `by_hand` faux : un lot qui suit ses cards (`card_transfer.align_lot`), pas un retrait voulu."""
    from wama.common.models import Project, scope_values
    from wama.common.services.protection import keep_on_leaving
    # Des clés sur une ligne `ScopedVisibility`, des codes sur un manifeste (`models.scope_values`).
    values = scope_values(type(objet), unite, projet)
    if objet.visibility != visibility or getattr(objet, 'scope_project', None) != values.get('scope_project'):
        keep_on_leaving([objet], Project)                 # quitter un projet protégé ne lève rien
    objet.visibility = visibility
    for name, value in values.items():
        setattr(objet, name, value)
    objet.save(update_fields=['visibility', 'scope_org_unit', 'scope_project'])
    _record_scope_share(user, objet, visibility, unite, projet, through, by_hand)
    return follow_content(objet) if through is None else {}


def _record_scope_share(user, obj, visibility, unite, projet, through=None, by_hand=True) -> None:
    """La MÉMOIRE DATÉE d'un partage par portée (2026-10-06, Fabien : *« autant rester homogène »*
    avec le partage à une personne) — une ligne `ObjectGrant` sans bénéficiaire
    (`WAMA_COLLABORATION §2.1`). Réappliquer la même portée garde la date d'origine ; en changer, ou
    revenir au privé, RETIRE la ligne en cours (la mémoire garde les deux). Jamais lue pour décider
    qui voit : c'est la colonne `visibility` qui le dit."""
    from django.utils import timezone
    from wama.common.models import ObjectGrant
    current = ObjectGrant.in_force().filter(object_type=obj._meta.label, object_id=obj.pk,
                                            beneficiary__isnull=True)
    shared = visibility != ScopedVisibility.VIS_PRIVATE
    same = current.filter(visibility=visibility, scope_org_unit_id=unite, scope_project_id=projet)
    if shared and same.exists():
        if through is None:          # reçue d'un classeur, puis donnée DIRECTEMENT : elle ne dépend plus de lui
            same.update(through_binder=None)
        return
    now = timezone.now()
    if by_hand and not shared and through is None and (line := current.order_by('-created_at').first()) is not None:
        from .binder_sharing import withhold_scope
        withhold_scope(obj, line)
    # Une ligne retirée qui porte encore son classeur dit un retrait À LA MAIN (`binder_sharing._withheld`) :
    # celle qu'un classeur reprend, ou qu'une AUTRE portée remplace, ne le garde pas.
    current.update(state=ObjectGrant.STATE_REVOKED, answered_at=now,
                   **({'through_binder': None} if shared or through is not None or not by_hand else {}))
    if shared:
        ObjectGrant.objects.create(object_type=obj._meta.label, object_id=obj.pk,
                                   visibility=visibility, scope_org_unit_id=unite,
                                   scope_project_id=projet, level=ObjectGrant.LEVEL_READ,
                                   state=ObjectGrant.STATE_GRANTED,
                                   granted_by=user if getattr(user, 'pk', None) else None,
                                   answered_at=now, through_binder=through)


def _keep_transmitted_scope(obj, visibility, unit_id, project_id) -> None:
    """Refuse de CHANGER une portée TRANSMISE avec l'élément — posée par un propriétaire d'avant, sa
    ligne datée le dit (`granted_by`) : le niveau qui l'a reçue ne la perd qu'avec son accord
    (décision de Fabien du 2026-12-23 ; « Retirer pour tous », `share_removal`). La reposer telle
    quelle reste permis."""
    from wama.common.models import ObjectGrant, owner_id_of
    from wama.common.services.access_requests import TRANSMITTED_REFUSAL
    line = (ObjectGrant.in_force()
            .filter(object_type=obj._meta.label, object_id=obj.pk, beneficiary__isnull=True,
                    visibility=getattr(obj, 'visibility', ''))
            .exclude(visibility=ScopedVisibility.VIS_PRIVATE).order_by('-created_at').first())
    if line is None or line.granted_by_id in (None, owner_id_of(obj)):
        return
    if (visibility, unit_id, project_id) != (line.visibility, line.scope_org_unit_id, line.scope_project_id):
        raise RefusDePartage(TRANSMITTED_REFUSAL.replace("de qui l'a reçu", "du niveau qui l'a reçu"))


def scope_since(obj):
    """Depuis quand `obj` est partagé à sa portée COURANTE, ou None (privé, ou partagé avant que
    la date ne soit tenue — le 2026-10-06 : on ne l'invente pas)."""
    from wama.common.models import ObjectGrant, scope_ids
    vis = getattr(obj, 'visibility', ScopedVisibility.VIS_PRIVATE)
    if vis == ScopedVisibility.VIS_PRIVATE:
        return None
    unit_id, project_id = scope_ids(obj)
    line = (ObjectGrant.in_force()
            .filter(object_type=obj._meta.label, object_id=obj.pk, beneficiary__isnull=True,
                    visibility=vis, scope_org_unit_id=unit_id, scope_project_id=project_id)
            .order_by('-created_at').first())
    return (line.answered_at or line.created_at) if line is not None else None


def shared_since(obj):
    """Depuis quand `obj` est partagé, à une portée ou à une personne — le premier partage, même remplacé depuis par un
    autre : passer d'une équipe à tous n'efface pas ce que l'équipe a fait. None quand sa portée n'a pas de date
    (`scope_since`) : on ne l'invente pas."""
    from django.db.models import Min
    from wama.common.models import ObjectGrant
    private = getattr(obj, 'visibility', ScopedVisibility.VIS_PRIVATE) == ScopedVisibility.VIS_PRIVATE
    if not private and scope_since(obj) is None:
        return None
    return ObjectGrant.objects.filter(
        object_type=obj._meta.label, object_id=obj.pk,
        state__in=(ObjectGrant.STATE_GRANTED, ObjectGrant.STATE_REVOKED)).aggregate(
        first=Min('created_at'))['first']


def _offered_scope(element, visibility):
    """Refuse (`RefusDePartage`) une portée que l'élément ne peut pas recevoir — inconnue, hors de
    celles que sa famille déclare (`share_scopes` du registre), ou un élément qui ne porte pas la
    visibilité. Rend sa famille (un registre), ou None pour une card. Lu par `partager` et par
    `moderate_scope` : une seule règle de ce qu'un élément accepte."""
    if visibility not in PORTEES:
        raise RefusDePartage(f"portée inconnue : {visibility!r}")
    family = instance_registry(element)
    if family is not None and family.share_scopes and visibility not in family.share_scopes:
        raise RefusDePartage(f"portée « {PORTEES[visibility]} » non offerte pour « {family.label} »")
    if not _porte_la_visibilite(element):
        # Une app non portée sur `ScopedVisibility` ne doit pas échouer en 500 : elle doit
        # DIRE qu'elle n'est pas partageable (grille : critère `shareable_models`).
        raise RefusDePartage("cet élément n'est pas partageable (app non portée)")
    return family


def _accepts_scope(user, element, visibility, unite) -> None:
    """Refuse (`RefusDePartage`) ce que la famille de l'élément n'accepte pas : une portée non offerte
    (`_offered_scope`), une unité autre que la principale quand elle s'y borne."""
    family = _offered_scope(element, visibility)
    if (family is not None and getattr(family, 'share_main_unit_only', False)
            and visibility == ScopedVisibility.VIS_UNIT and unite not in main_unit_ids(user)):
        raise RefusDePartage(f"« {family.label} » ne se partage qu'à votre unité principale")


def partager(user, element, visibility, org_unit_id=None, project_id=None,
             consent: bool = False) -> dict:
    """Applique la portée à l'élément ET à son lot. Rend un compte-rendu.

    Le compte-rendu DIT ce qui a été touché (`lot` : id du lot propagé, ou None) : c'est ce qui
    permet à l'UI de ne pas annoncer un partage plus large qu'il n'est. Un service qui rend
    `True` laisse l'appelant inventer le message.

    `consent` : celui qui partage a validé le texte de consentement. Exigé (`ConsentRequired`)
    pour un élément qui DÉCLARE porter une personne, dès que la portée dépasse le privé.
    """
    from wama.common.models import owner_id_of
    _offered_scope(element, visibility)
    # Le propriétaire d'un élément de file s'appelle `user` ; celui d'un élément de CATALOGUE,
    # `owner`, vide pour un élément système (`ROADMAP §29` : un thème de charte, 2026-10-20) —
    # LA règle `models.owner_field_of`.
    owner_id = owner_id_of(element)
    if owner_id is None or owner_id != getattr(user, 'id', None):
        raise RefusDePartage("seul le propriétaire peut partager")

    unite, projet = _verifier_cible(user, visibility, org_unit_id, project_id)
    _keep_transmitted_scope(element, visibility, unite, projet)
    _accepts_scope(user, element, visibility, unite)
    subject, told = _consent_gate([consent_subject(element), *content_subjects(element)], visibility, consent,
                                  [element], user)
    newly_in_project = _newly_in_project(element, visibility, projet)
    from wama.common.services.card_transfer import lots_kept_true
    lot = batch_of(element)
    lot_touche = lot.id if lot is not None and _porte_la_visibilite(lot) else None
    with lots_kept_true([lot] if lot_touche else (), user):     # une sœur ouverte plus largement garde la sienne
        followed = _poser(element, visibility, unite, projet, user)
        if lot_touche:
            _poser(lot, visibility, unite, projet, user)
    if subject or told:
        _record_consent(user, element, visibility, unite, projet, subject, told)
    if newly_in_project:
        _notify_project_members(user, element, projet)

    return {'visibility': visibility, 'libelle': PORTEES[visibility],
            'org_unit_id': unite, 'project_id': projet,
            'lot': lot_touche, 'elements': 1, **({'note': followed['note']} if followed else {}),
            # Le lot EXISTE mais ne porte pas la visibilité : le partage est alors incomplet et
            # il faut le dire, pas le taire (§7.4bis : 🔶 si un seul des deux modèles l'a).
            'lot_non_partageable': lot is not None and lot_touche is None}


def moderate_scope(admin, element, visibility, org_unit_id=None, project_id=None) -> dict:
    """La portée qu'un ADMINISTRATEUR pose en ARBITRE sur un élément qui n'est pas le sien — un
    souvenir partagé ou porté au commun, à sa validation (`memory.store.approve` ; décision de
    Fabien du 2026-12-02 : « on passe par le partage commun »).

    La MÊME écriture que `partager` (`_poser` : la portée nettoyée de sa cible précédente, et sa
    mémoire datée — une ligne `ObjectGrant` sans bénéficiaire, accordée par l'administrateur), et
    ce qu'un élément accepte (`_offered_scope`). Ce qui ne s'applique PAS, et pourquoi :
      • la règle du propriétaire et celle de l'unité qui couvre celui qui partage — l'administrateur
        arbitre pour la plateforme, un élément porté au commun n'a pas de propriétaire et le reste ;
      • le consentement d'une personne portée par l'élément (`_consent_gate`) et l'annonce aux
        membres d'un projet (`_notify_project_members`) : aucune famille arbitrée n'en déclare
        aujourd'hui (un souvenir ne porte pas de personne). Une famille qui en déclarerait devra
        passer par `partager`, ou les recevoir ici."""
    from wama.accounts.permissions import is_admin_tier
    from wama.common.services.protection import told_of
    if not is_admin_tier(admin):
        raise RefusDePartage("seul un administrateur arbitre la portée d'un élément")
    _offered_scope(element, visibility)
    if visibility != ScopedVisibility.VIS_PRIVATE and (told := told_of([element])):
        raise RefusDePartage(f"{told} : seul son propriétaire peut le partager")
    unite, projet = _verifier_cible(admin, visibility, org_unit_id, project_id, covering=False)
    _poser(element, visibility, unite, projet, admin)
    return {'visibility': visibility, 'libelle': PORTEES[visibility],
            'org_unit_id': unite, 'project_id': projet}


def partager_lot(user, lot, modele_element, visibility,
                 org_unit_id=None, project_id=None, consent: bool = False) -> dict:
    """Partage un LOT ENTIER : le lot et TOUS ses éléments.

    Question de Fabien (2026-09-08) : « est-ce que le partage fonctionne pour les batch ? » Il
    ne fonctionnait PAS — la card mère de lot ne porte pas `data-preview-url`, donc l'entrée
    n'apparaissait même pas. C'est pourtant le geste le plus naturel : `imager/views.py:231`
    dit que « le batch est l'unité de partage », et `models_gen` le répète (« unité de partage
    F7 »). Le manque était dans l'UI, pas dans l'intention.

    ⚠⚠ LA DESCENTE AUX ÉLÉMENTS EST UNE EXIGENCE, exactement symétrique de la remontée au lot :
    un lot partagé dont les éléments restent privés s'affiche chez le destinataire… VIDE. Le
    filtre de lecture s'applique aux deux niveaux, donc le geste doit écrire aux deux.
    """
    if visibility not in PORTEES:
        raise RefusDePartage(f"portée inconnue : {visibility!r}")
    if not _porte_la_visibilite(lot):
        raise RefusDePartage("ce lot n'est pas partageable (app non portée)")
    if getattr(lot, 'user_id', None) != getattr(user, 'id', None):
        raise RefusDePartage("seul le propriétaire peut partager")

    unite, projet = _verifier_cible(user, visibility, org_unit_id, project_id)
    _keep_transmitted_scope(lot, visibility, unite, projet)
    from wama.common.utils.batch_common import batch_elements
    elements = list(batch_elements(lot, modele_element))
    # Le consentement se demande AVANT d'écrire quoi que ce soit : un lot à moitié partagé parce
    # qu'un élément personnel a refusé en cours de route serait un partage à trous.
    subjects = {e.pk: consent_subject(e) for e in elements}
    _subject, told = _consent_gate([consent_subject(lot), *subjects.values()], visibility, consent,
                                   [lot, *elements], user)
    newly_in_project = _newly_in_project(lot, visibility, projet)
    _poser(lot, visibility, unite, projet, user)
    if told:
        _record_consent(user, lot, visibility, unite, projet, '', told)

    touches, non_partageables = 0, 0
    for element in elements:
        if not _porte_la_visibilite(element):
            non_partageables += 1
            continue
        _poser(element, visibility, unite, projet, user)
        if subjects.get(element.pk):
            _record_consent(user, element, visibility, unite, projet, subjects[element.pk])
        touches += 1
    if newly_in_project:
        _notify_project_members(user, lot, projet)

    return {'visibility': visibility, 'libelle': PORTEES[visibility],
            'org_unit_id': unite, 'project_id': projet,
            'lot': lot.id, 'elements': touches,
            # On COMPTE ce qui n'a pas suivi au lieu de le taire : un lot dont la moitié des
            # éléments reste privée est un partage à trous, et le destinataire n'en saura rien.
            'elements_non_partageables': non_partageables,
            'lot_non_partageable': False}


# ── PARTAGE À UNE PERSONNE + PRÉVENIR LE DESTINATAIRE (2026-10-06, N1) ──────────────────────
# Question de Fabien : « on ne peut pas partager à un utilisateur seul ». Exact — `ScopedVisibility`
# n'a que quatre portées. La réponse était écrite (`WAMA_COLLABORATION §2.1`, §4.3, §4.5) : un
# partage à une personne est une LIGNE `ObjectGrant` (bénéficiaire = la personne, niveau = le mode,
# état accordé), lue par `scoped_visible_q` en extension de ses portées. Rien d'autre n'est créé :
# la ligne est le droit ET sa mémoire (qui, à qui, quel mode, depuis quand) — et un changement de
# mode RETIRE l'ancienne ligne au lieu de l'écraser.
# Même propagation que la portée, pour la même raison (la file se construit à partir des lots) :
# un élément partagé l'est avec son lot, un lot avec ses éléments.
# Le mode suit E1 (2026-10-03) : l'écriture — la collaboration — ne s'accorde qu'à une personne
# nommée ; c'est exactement ce geste-ci.

#: Le mot qui désigne le partage à une personne dans la mémoire du consentement (`ShareConsent`).
PERSON_SCOPE = 'person'


def _person_objects(target, element_model, nature: str) -> list:
    """Ce qu'un partage à une personne couvre : l'élément et son lot, ou le lot et ses éléments."""
    from wama.common.utils.batch_common import batch_elements
    if nature == 'lot':
        return [target] + [e for e in batch_elements(target, element_model)
                           if _porte_la_visibilite(e)]
    lot = batch_of(target)
    return [target] + ([lot] if lot is not None and _porte_la_visibilite(lot) else [])


def _newly_in_project(obj, visibility, project_id) -> bool:
    """Le geste fait-il ENTRER l'élément dans un projet (N1 : ses membres sont prévenus) ? Une
    portée déjà posée qu'on réapplique ne prévient personne une seconde fois."""
    from wama.common.models import scope_ids
    return (visibility == ScopedVisibility.VIS_PROJECT and bool(project_id)
            and (getattr(obj, 'visibility', '') != ScopedVisibility.VIS_PROJECT
                 or scope_ids(obj)[1] != project_id))


def _notify_project_members(owner, obj, project_id) -> int:
    """N1 — les MEMBRES d'un projet reçoivent la notification dans WAMA. Une unité ou le public,
    non (`WAMA_COLLABORATION §5.2` : une unité hérite à ses sous-unités, ce serait tout un labo ou
    toute l'université)."""
    from django.contrib.auth import get_user_model
    from wama.common.models import Project, ProjectMembership
    from wama.common.services.access_requests import _label
    from wama.common.utils.notifications import _job_url, notify_in_app
    members = get_user_model().objects.filter(
        pk__in=ProjectMembership.objects.filter(project_id=project_id).values('user_id'),
        is_active=True).exclude(pk=owner.pk)
    project = Project.objects.filter(pk=project_id).first()
    return notify_in_app(list(members), 'share_received',
                         f"{owner.username} partage « {_label(obj)} » avec le projet {project}",
                         body=f"{_family_label(obj)} — 👁 Lecture seule. Vous le retrouvez "
                              f"{_where(obj)}, et dans « Mes partages ».",
                         url=_job_url(obj), app=obj._meta.app_label, item=obj)


def share_with_person(user, target, element_model, recipient, level: str = 'read', *,
                      nature: str = 'element', surface: str = '', consent: bool = False,
                      until=None) -> dict:
    """Partage `target` (un élément, ou un lot si `nature='lot'`) avec UNE personne, dans un mode
    déclaré (`SHARE_MODES`, disponible). Le destinataire est prévenu (N1) : dans WAMA, et par
    e-mail selon son profil — un partage à UNE personne est le seul qui envoie un e-mail
    (`WAMA_COLLABORATION §5.2`). `until` : son ÉCHÉANCE (un `datetime`, 2026-12-23, décision de
    Fabien : « câbler l'échéance ») — au-delà, `ObjectGrant.in_force` ne le lit plus, et le passage
    de nuit le clôt en prévenant les deux (`expire_shares`) ; donnée sur un partage déjà en vigueur
    dans le même mode, elle le prolonge ou l'abrège. Rend un compte-rendu."""
    from django.db import transaction
    from django.utils import timezone
    from wama.common.models import ObjectGrant, owner_id_of
    from wama.common.services.access_requests import _label
    from wama.common.utils.notifications import _job_url, notify_in_app, notify_user

    if not _porte_la_visibilite(target):
        raise RefusDePartage("cet élément n'est pas partageable (app non portée)")
    if owner_id_of(target) is None or owner_id_of(target) != getattr(user, 'id', None):
        raise RefusDePartage("seul le propriétaire peut partager")
    if recipient is None or recipient.pk == user.pk:
        raise RefusDePartage("choisissez une autre personne que vous")
    # Les modes de SA famille, lue sur l'élément (un manifeste se reconnaît à son kind).
    mode = next((m for m in offered_modes(target) if m['key'] == level), None)
    if mode is None:
        raise RefusDePartage(f"mode inconnu ou non offert ici : {level!r}")
    if not mode['available']:
        raise RefusDePartage(f"le mode « {mode['label']} » n'existe pas encore")

    objects = _person_objects(target, element_model, nature)
    subjects = {o.pk: consent_subject(o) for o in objects if o._meta.model is element_model}
    _subject, told = _consent_gate([consent_subject(target), *subjects.values(), *content_subjects(target)],
                                   PERSON_SCOPE, consent, objects, user)
    now = timezone.now()
    if until is not None and until <= now:
        raise RefusDePartage("l'échéance d'un partage est une date à venir")
    family = instance_registry(target)
    if told:
        _record_consent(user, target, PERSON_SCOPE, None, None, '', told)
    if family is not None and getattr(family, 'share_needs_acceptance', False):
        return _offer_to_person(user, target, recipient, mode, surface, family, until=until)
    changed = None                      # le mode d'avant, quand un partage en vigueur change de mode
    from wama.common.services import fork_follow
    from wama.common.services.card_transfer import lots_kept_true
    with transaction.atomic(), lots_kept_true(objects, user):   # collaborer sur une card n'ouvre pas ses sœurs
        for obj in objects:
            lines = ObjectGrant.objects.filter(object_type=obj._meta.label, object_id=obj.pk,
                                               beneficiary=recipient)
            # Un droit donné par un CLASSEUR vit à côté : il ne tient pas lieu de partage direct, qui
            # doit survivre au retrait de celui du classeur.
            current = ObjectGrant.in_force().filter(pk__in=lines.values('pk'),
                                                    level__in=ObjectGrant.VISIBLE_LEVELS,
                                                    through_binder__isnull=True)
            if current.filter(level=level).exists():
                if until is not None:
                    current.filter(level=level).update(expires_at=until)
                # Un AUTRE mode à côté (un droit accordé sur demande) : le choix du propriétaire le remplace.
                if (type(obj), obj.pk) == (type(target), target.pk):
                    changed = next((held for held in current.values_list('level', flat=True)
                                    if ObjectGrant.VISIBLE_LEVELS.index(held)
                                    > ObjectGrant.VISIBLE_LEVELS.index(level)), None)
                current.exclude(level=level).update(state=ObjectGrant.STATE_REVOKED, answered_at=now)
                continue
            before = current.values_list('level', flat=True).first()
            if before and (type(obj), obj.pk) == (type(target), target.pk):
                changed = before
            # Changer de mode RETIRE l'ancienne ligne : la mémoire garde les deux.
            current.update(state=ObjectGrant.STATE_REVOKED, answered_at=now)
            # Une DEMANDE en attente de ce niveau devient le droit : la même ligne (§4.3).
            pending = lines.filter(level=level, state=ObjectGrant.STATE_REQUESTED).first()
            if pending is not None:
                pending.state, pending.granted_by, pending.answered_at, pending.expires_at = (
                    ObjectGrant.STATE_GRANTED, user, now, until)
                pending.save(update_fields=['state', 'granted_by', 'answered_at', 'expires_at'])
            else:
                ObjectGrant.objects.create(object_type=obj._meta.label, object_id=obj.pk,
                                           surface=surface, beneficiary=recipient, level=level,
                                           state=ObjectGrant.STATE_GRANTED, granted_by=user,
                                           answered_at=now, expires_at=until)
        for obj in objects:
            if subjects.get(obj.pk):
                _record_consent(user, obj, PERSON_SCOPE, None, None, subjects[obj.pk])
        followed = follow_content(target, recipient)
        if level != ObjectGrant.LEVEL_READ:
            fork_follow.right_given(objects)

    what = ("vous voyez ce qu'il contient" + (", et pouvez en modifier les réglages et le relancer ; le "
                                              "rangement et la suppression restent à son propriétaire"
                                              if level == ObjectGrant.LEVEL_COLLABORATE else
                                              ", et pouvez en changer les cards : au premier changement de chacune, "
                                              "WAMA crée votre propre version, l'original ne bouge pas"
                                              if level == ObjectGrant.LEVEL_FORK else '')
            if followed else
            "vous pouvez le consulter" if (level == ObjectGrant.LEVEL_READ
                                           and instance_registry(target) is not None) else mode['may'])
    # Un MODE qui change (collaborer → lire, ou l'inverse) vaut aussitôt ; la personne le lit comme
    # un changement, pas comme un partage de plus (revérification du 2026-12-23, point 5).
    title = (f"{user.username} change votre accès à « {_label(target)} » : {mode['label']}"
             if changed else f"{user.username} vous partage « {_label(target)} »")
    body = (f"{_family_label(target)} — {mode['icon']} {mode['label']} : {what}"
            + (f", jusqu'au {timezone.localtime(until):%d/%m/%Y}" if until else '')
            + f". Vous le retrouvez {_where(target)}, et dans « Mes partages ».")
    _tell_person(recipient, 'share_received', title, body, _job_url(target, surface), target)
    return {'person': recipient.username, 'mode': mode['key'], 'libelle': mode['label'],
            'objects': len(objects), 'until': until.isoformat() if until else None,
            **({'note': followed['note']} if followed else {})}


def share_until(day):
    """L'échéance saisie d'un partage (« AAAA-MM-JJ », le champ date de la modale ou l'outil de
    l'assistant) : la FIN de ce jour, heure locale ; None sans date. Lève `RefusDePartage` sur une
    date illisible."""
    import datetime as dt
    from django.utils import timezone
    if not day:
        return None
    try:
        date = dt.date.fromisoformat(str(day).strip()[:10])
    except ValueError:
        raise RefusDePartage(f"date d'échéance illisible : {day!r} (AAAA-MM-JJ)") from None
    return timezone.make_aware(dt.datetime.combine(date, dt.time(23, 59, 59)))


def expire_shares(now=None) -> dict:
    """Chaque nuit (`card_transfer.answer_deadlines`) : un partage à une personne arrivé à son
    ÉCHÉANCE (`ObjectGrant.expires_at`) se CLÔT — `in_force` ne le lisait déjà plus ; ses lignes
    passent « retirées » (la trace reste), son rangement chez la personne part, et les deux sont
    prévenus — la personne seulement si plus rien ne lui montre l'élément (`still_sees`) —, UNE fois par
    partage : un partage couvre plusieurs lignes (l'élément et son lot, ou le lot et ses éléments —
    `_person_objects`), regroupées par entrée de file. Rend `{'shares_expired': n lignes}`."""
    from django.utils import timezone
    from wama.common.models import ObjectGrant, ReceivedEntry
    from wama.common.services.access_requests import _label, entry_of, still_sees, target
    from wama.common.utils.notifications import _job_url, notify_in_app
    now = now or timezone.now()
    done, shares = 0, {}
    ObjectGrant.objects.filter(state=ObjectGrant.STATE_OFFERED, expires_at__lte=now, beneficiary__isnull=False,
                               level__in=ObjectGrant.VISIBLE_LEVELS).update(
        state=ObjectGrant.STATE_REVOKED, answered_at=now)
    ended = list(ObjectGrant.objects.filter(state=ObjectGrant.STATE_GRANTED, expires_at__lte=now,
                                            beneficiary__isnull=False, level__in=ObjectGrant.VISIBLE_LEVELS)
                 .select_related('beneficiary', 'granted_by', 'through_binder'))
    for grant in ended:
        # Le classeur quitte la ligne : une ligne retirée qui le porte encore dit un retrait À LA MAIN.
        ObjectGrant.objects.filter(pk=grant.pk).update(state=ObjectGrant.STATE_REVOKED,
                                                       answered_at=grant.expires_at, through_binder=None)
        done += 1
    for grant in ended:                       # toutes closes d'abord : ce qui reste visible se lit après
        obj = target(grant)
        if obj is None:
            continue
        if grant.through_binder_id is None:   # un classeur : son partage a pris fin, son contenu l'apprend
            follow_content(obj, grant.beneficiary)
        lost = not still_sees(obj, grant.beneficiary)
        if lost:
            ReceivedEntry.objects.filter(recipient=grant.beneficiary, object_type=grant.object_type,
                                         object_id=grant.object_id).delete()
        # Un droit donné par un classeur prend fin AVEC lui : une seule annonce, à son nom.
        entry = grant.through_binder or entry_of(obj)
        key = (grant.beneficiary_id, grant.granted_by_id, entry._meta.label, entry.pk)
        share = shares.setdefault(key, (grant, entry, [], []))
        share[2].append(obj)
        share[3].append(lost)
    for grant, entry, objects, lost in shares.values():
        # L'élément partagé seul avec son lot se nomme par lui ; un lot partagé, par le lot.
        cards = [o for o in objects if (o._meta.label, o.pk) != (entry._meta.label, entry.pk)]
        obj = cards[0] if len(cards) == 1 and grant.through_binder_id is None else entry
        day = timezone.localtime(grant.expires_at).strftime('%d/%m/%Y')
        element = {'app': obj._meta.app_label, 'item': obj}
        if any(lost):
            notify_in_app([grant.beneficiary], 'share_expired',
                          f"Votre accès à « {_label(obj)} » a pris fin",
                          body=f"{_family_label(obj)} : le partage courait jusqu'au {day}.", url='',
                          **element)
        if grant.granted_by is not None:
            notify_in_app([grant.granted_by], 'share_expired',
                          f"Le partage de « {_label(obj)} » avec {grant.beneficiary.username} a pris fin",
                          body=f"{_family_label(obj)} : il courait jusqu'au {day}.",
                          url=_job_url(obj, obj._meta.app_label), **element)
    return {'shares_expired': done}


def _tell_person(recipient, kind, title, body, url, target) -> None:
    """Prévenir UNE personne d'un partage qui la vise : dans WAMA, et par e-mail selon la FAMILLE de
    `kind` (page « Seuils et limites ») et son profil — décidé par `notify_in_app` pour tout type
    d'une famille (`notifications._mail_now`, `WAMA_COLLABORATION §5.2`)."""
    from wama.common.utils.notifications import notify_in_app
    notify_in_app([recipient], kind, title, body=body, url=url, app=target._meta.app_label,
                  item=target)


def _offer_to_person(user, target, recipient, mode, surface, family, through=None, until=None) -> dict:
    """PROPOSE `target` à `recipient` (2026-12-01, décision de Fabien : « une notification avec
    acceptation […] s'aligne avec le reste ») : une ligne `ObjectGrant` `offered`, le miroir d'une
    demande d'accès — la même table, la même page (`requests/<pk>/`), la même route de réponse
    (`access_requests.answer_offer`). Rien n'est vu avant l'accord. Une proposition déjà en attente
    ne se recrée pas ; un partage déjà accordé reste tel quel. Le destinataire est prévenu dans
    WAMA, avec « Accepter / Refuser » (`notification_panel`), et par e-mail selon son profil.
    `until` : l'échéance du partage. `through` : le classeur qui le donne — un droit de plus, à côté de
    l'autre : ce que la personne a déjà accepté par ailleurs n'attend pas une seconde réponse, et ce
    qu'elle a REFUSÉ d'un classeur ne lui est pas reproposé à chaque changement de celui-ci."""
    from django.utils import timezone
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import _label, request_page_url

    report = {'person': recipient.username, 'mode': mode['key'], 'libelle': mode['label'],
              'objects': 1, 'pending': True}
    lines = ObjectGrant.objects.filter(object_type=target._meta.label, object_id=target.pk,
                                       beneficiary=recipient, level=mode['key'])
    granted = ObjectGrant.in_force().filter(pk__in=lines.values('pk'))
    if granted.exists():
        own = granted.filter(through_binder=through)
        if not own.exists():
            ObjectGrant.objects.create(object_type=target._meta.label, object_id=target.pk, surface=surface,
                                       beneficiary=recipient, level=mode['key'], granted_by=user,
                                       state=ObjectGrant.STATE_GRANTED, offered=True, through_binder=through,
                                       answered_at=timezone.now(), expires_at=until)
        elif through is not None or until is not None:
            own.update(expires_at=until)
        return {**report, 'pending': False}
    waiting = lines.filter(state=ObjectGrant.STATE_OFFERED)
    if waiting.exists():
        if through is None:                    # proposé par un classeur, puis directement : il n'en dépend plus
            waiting.filter(through_binder__isnull=False).update(through_binder=None, expires_at=until)
            if until is not None:
                waiting.update(expires_at=until)
        else:
            waiting.filter(through_binder=through).update(expires_at=until)
        return report
    if through is not None and lines.filter(state=ObjectGrant.STATE_REFUSED, through_binder__isnull=False).exists():
        return {**report, 'pending': False}
    offer = ObjectGrant.objects.create(object_type=target._meta.label, object_id=target.pk,
                                       surface=surface, beneficiary=recipient, level=mode['key'],
                                       state=ObjectGrant.STATE_OFFERED, offered=True,
                                       granted_by=user, through_binder=through, expires_at=until)
    subject = consent_subject(target)
    if subject:                           # le consentement validé se garde, comme au partage direct
        _record_consent(user, target, PERSON_SCOPE, None, None, subject)
    title = f"{user.username} vous propose « {_label(target)} »"
    body = (f"{family.label} — {mode['icon']} {mode['label']}"
            + (f", jusqu'au {timezone.localtime(until):%d/%m/%Y}" if until else '')
            + f". Acceptez ou refusez : rien n'entre {_where(target)} avant votre accord.")
    _tell_person(recipient, 'share_offered', title, body, request_page_url(offer), target)
    return report


def persons_of(obj) -> list:
    """Les personnes à qui `obj` est partagé EN PERSONNE : `[{grant, user_id, name, mode, since,
    pending}]`, une par personne (son mode le plus large) — ce que montrent la modale et « Mes
    partages ». `pending` : une PROPOSITION qui attend sa réponse (`_offer_to_person`) ; un partage
    accordé l'emporte sur elle. `through` : le classeur qui le donne, quand aucun partage direct ne vaut
    autant."""
    from django.db.models import Q
    from wama.common.models import ObjectGrant
    rank = {k: i for i, k in enumerate(ObjectGrant.VISIBLE_LEVELS)}
    best = {}
    offered_state = getattr(ObjectGrant, 'STATE_OFFERED', 'offered')   # l'état neuf, lu sans exiger un modèle rechargé
    offered = ObjectGrant.objects.filter(state=offered_state).values('pk')
    for g in (ObjectGrant.objects
              .filter(Q(pk__in=ObjectGrant.in_force().values('pk')) | Q(pk__in=offered))
              .filter(object_type=obj._meta.label, object_id=obj.pk, beneficiary__isnull=False,
                      level__in=ObjectGrant.VISIBLE_LEVELS)
              .select_related('beneficiary', 'through_binder').order_by('created_at')):
        kept = best.get(g.beneficiary_id)
        granted = g.state == ObjectGrant.STATE_GRANTED
        if (kept is None or (granted and kept.state != ObjectGrant.STATE_GRANTED)
                or (granted == (kept.state == ObjectGrant.STATE_GRANTED)
                    and (rank[g.level], g.through_binder_id is None)
                    > (rank[kept.level], kept.through_binder_id is None))):
            best[g.beneficiary_id] = g
    # Un partage TRANSMIS avec l'élément (2026-12-23, `access_requests.transmitted`) : son nouveau
    # propriétaire ne voit pas qui l'a reçu — ni nom, ni identifiant ; il en demande le retrait par
    # la ligne (`grant`), comme pour tout partage en vigueur. `unshare_pending` : un retrait de ce
    # partage attend son accord (`share_removal.request_unshare`).
    from wama.common.services.access_requests import people_at, transmitted
    from wama.common.services.share_removal import unshare_pending
    # Un droit plus large sur l'une des cards d'un lot que sur le lot (`card_transfer.align_lot`).
    inside = people_at(obj, ObjectGrant.LEVEL_FORK, ObjectGrant.LEVEL_COLLABORATE) if best else {}
    asked = {g.beneficiary_id for g in unshare_pending(obj) if not g.visibility}
    rows = []
    for g in best.values():
        hidden = transmitted(g, obj)
        mode, wider = share_mode(g.level), inside.get(g.beneficiary_id)
        some = wider is not None and rank[wider] > rank[g.level]
        if some:
            mode = {**mode, 'label': f"{mode['label']}, {share_mode(wider)['label'].lower()} sur certaines cards"}
        rows.append({'grant': g.pk, 'user_id': None if hidden else g.beneficiary_id,
                     'name': 'une personne (partage transmis)' if hidden else g.beneficiary.username,
                     'transmitted': hidden,
                     'through': g.through_binder.name if g.through_binder and not hidden else '',
                     'mode': mode, 'partly': some, 'since': g.answered_at or g.created_at,
                     'pending': g.state == offered_state,
                     'unshare_pending': g.beneficiary_id in asked, 'until': g.expires_at})
    return rows


def forget(element) -> int:
    """Ses PARTAGES se CLOSENT quand on SUPPRIME l'élément : les accords, propositions et demandes
    (`ObjectGrant`) passent « retirés » et RESTENT comme trace — un litige ou une demande RGPD se lit
    sur eux —, chaque personne qui y avait un droit est prévenue (`access_requests.close_all`) ; seul
    le rangement chez ses destinataires (`ReceivedEntry`) part, il ne range plus rien. Décision de
    Fabien et avis du concile du 2026-12-23 (`WAMA_COLLABORATION §4.8`) — la veille au soir, ces lignes
    s'effaçaient. Appelé AVANT que la ligne parte, par le retrait d'une card
    (`queue_duplication.forget_traces`) et d'un lot (`BatchMixin.forget_states`) ;
    `process_runs.forget_orphans` clôt ce qu'une cascade laisse. Le consentement (`ShareConsent`)
    reste. Un lot VIDÉ se clôt sans prévenir personne (2026-12-27) : ses cards ont changé de lot avec leurs
    partages, ou chacune a déjà dit son retrait. Rend le nombre de lignes closes ou retirées."""
    from wama.common.models import BatchMixin, ObjectGrant, ReceivedEntry
    from wama.common.services.access_requests import close_all, close_lines
    if getattr(element, 'pk', None) is None:
        return 0
    emptied = isinstance(element, BatchMixin) and hasattr(element, 'items') and not element.items.exists()
    return ((close_lines(ObjectGrant.objects.filter(object_type=element._meta.label, object_id=element.pk))
             if emptied else close_all(element))
            + ReceivedEntry.objects.filter(object_type=element._meta.label,
                                           object_id=element.pk).delete()[0])


def is_shared(element) -> bool:
    """L'élément est-il partagé — une portée au-delà du privé, ou une personne (accordée ou proposée) ?
    Lu par `light_inputs` (2026-12-22) : WAMA ne retire pas la copie d'une entrée qu'un autre lit."""
    return (getattr(element, 'visibility', ScopedVisibility.VIS_PRIVATE) != ScopedVisibility.VIS_PRIVATE
            or bool(persons_of(element)))


def _carried_cards(target, element_model, nature: str) -> list:
    """Les cards dont un partage emporte les ENTRÉES : l'élément, ou les éléments d'un lot (la mère n'en a
    pas). Le lot de l'élément n'en fait pas partie : partagé avec lui, il ne montre que lui. Un élément qui
    emporte un CONTENU (un classeur) : les cards de ce contenu."""
    if nature != 'lot':
        module = content_of(target)
        return ([target] if module is None
                else [o for o in module.carried_objects(target) if instance_registry(o) is None])
    from wama.common.utils.batch_common import batch_elements
    return list(batch_elements(target, element_model))


def connected_inputs(target, element_model, nature: str) -> dict:
    """Ce que le partage laisserait dans les dossiers connectés du propriétaire — nombre et poids des
    entrées allégées ou pointées (`light_inputs.held_in_folder`) : la modale propose de les copier."""
    from wama.common.services.light_inputs import held_in_folder
    return held_in_folder(_carried_cards(target, element_model, nature))


def copy_connected_inputs(target, element_model, nature: str) -> int:
    """COPIER DANS WAMA ce que les cards d'un partage ne lisent que dans un dossier connecté du
    propriétaire (décision de Fabien, 2026-12-21 : « pour le partage, le choix par l'utilisateur au
    moment du partage » ; 2026-12-22 : par la modale de partage, sans encombrer la card). Sans la copie,
    le destinataire lit le fichier par WAMA tant que le dossier est connecté. Lève `RefusDePartage` en
    disant quel fichier ne se lit pas (ceux déjà copiés le restent). Rend le nombre de fichiers copiés.
    Appelée HORS de la requête (`copy_in_background`) : un lot de plusieurs Go ne tient pas une page.
    Une card RETIRÉE pendant sa copie (revérification du 2026-12-22, écart corrigé le 2026-12-23) ne
    laisse pas derrière elle la copie qu'on vient de faire : rien ne la désigne, elle part aussitôt — le
    fichier de l'utilisateur, lui, n'a jamais quitté son dossier."""
    from wama.common.services.light_inputs import InputUnreachable, bring_into_wama
    copied = 0
    for card in _carried_cards(target, element_model, nature):
        try:
            done = bring_into_wama(card)
        except InputUnreachable as exc:
            raise RefusDePartage(str(exc)) from exc
        if not type(card)._base_manager.filter(pk=card.pk).exists():
            drop_orphan_copies(done)
            continue
        copied += len(done)
    return copied


def drop_orphan_copies(rels) -> None:
    """Les copies qu'on vient de faire pour une card retirée pendant la copie, ou pas née (`forks.writing`) : chacune que plus rien ne
    désigne part — la copie de WAMA, jamais le fichier de l'utilisateur, resté dans son dossier."""
    from wama.common.utils.file_references import is_referenced_elsewhere
    from wama.common.utils.media_paths import resolve_under_media_root
    for rel in rels:
        if is_referenced_elsewhere(rel):
            continue
        try:
            resolve_under_media_root(rel)[0].unlink()
        except (OSError, ValueError, FileNotFoundError):
            pass


def check_connected_copy(target, element_model, nature: str) -> int:
    """AVANT de partager, la copie demandée est-elle possible ? Chaque fichier à copier doit se lire
    (`light_inputs.require_readable` : le dossier relu, remonté s'il le faut, l'empreinte d'un fichier
    dont la date a changé recalculée — dans la requête) : sinon `RefusDePartage`, qui le nomme, et
    rien n'est partagé. Rend le nombre de fichiers que la copie prendra — la copie elle-même part en
    tâche de fond une fois le partage fait (`launch_connected_copy`, décision de Fabien du 2026-12-22)."""
    from wama.common.services.light_inputs import InputUnreachable, held_in_folder, require_readable
    cards = _carried_cards(target, element_model, nature)
    held = held_in_folder(cards)['count']
    for card in cards if held else []:
        try:
            require_readable(card)
        except InputUnreachable as exc:
            raise RefusDePartage(str(exc)) from exc
    return held


def launch_connected_copy(user, surface: str, nature: str, pk) -> None:
    """Met en file la copie dans WAMA des fichiers de dossier connecté d'un élément ou d'un lot partagé
    (`common.copy_connected_inputs`), une fois la requête écrite en base."""
    from django.db import transaction

    from wama.common.tasks import copy_connected_inputs_task
    transaction.on_commit(lambda: copy_connected_inputs_task.delay(surface, nature, pk, user.pk))


def copy_in_background(surface: str, nature: str, pk, user_id) -> dict:
    """Le corps de la tâche `common.copy_connected_inputs` : copie, puis PRÉVIENT le propriétaire —
    combien de fichiers ne dépendent plus de son dossier, ou lequel ne s'est pas lu (le partage reste
    fait : le destinataire lit ce fichier par WAMA tant que le dossier est connecté, et la modale
    repropose la copie de ce qui reste). Rend `{'copied', 'error'}`.
    La modale a promis « vous serez prévenu à la fin » : le propriétaire l'est dans TOUS les cas — rien
    à copier (une copie précédente l'a fait), élément retiré entre-temps, erreur inattendue (relevé à la
    revérification du 2026-12-22) ; la notification mène à la file de l'élément."""
    from django.contrib.auth import get_user_model

    from wama.common.models import owner_field_of
    from wama.common.services.access_requests import _label
    from wama.common.utils.batch_common import batch_model_for_app
    from wama.common.utils.notifications import _job_url, notify_in_app
    element_model = shareable_model(surface)
    model = batch_model_for_app(surface) if nature == 'lot' else element_model
    user = get_user_model().objects.filter(pk=user_id).first()
    target = (model._default_manager.filter(pk=pk, **{owner_field_of(model): user}).first()
              if model is not None and user is not None else None)
    if target is None:
        # Retiré entre-temps (ou pas à ce compte) : plus rien à copier, et le propriétaire le sait.
        if user is not None:
            notify_in_app([user], 'connected_copy_failed', f"Copie dans WAMA abandonnée : {surface} #{pk}",
                          body="L'élément partagé n'existe plus : il n'y avait plus rien à copier.",
                          app=surface)
        return {'copied': 0, 'error': 'introuvable'}
    label = _label(target) or f'{surface} #{pk}'      # le nom que la modale de partage montre
    url = _job_url(target, surface)

    def tell(kind, title, body):
        notify_in_app([user], kind, title, body=body, url=url, app=surface, item=target)

    if not is_shared(target):
        # Le partage a été RETIRÉ avant que la copie parte (revérification du 2026-12-22, écart corrigé
        # le 2026-12-23) : elle n'était demandée que pour lui — rien n'est copié, et il le sait.
        tell('connected_copy_failed', f"Copie dans WAMA abandonnée : {label}",
             "Le partage a été retiré avant la copie : vos fichiers restent dans vos dossiers connectés.")
        return {'copied': 0, 'error': 'plus partagé'}

    try:
        copied = copy_connected_inputs(target, element_model, nature)
    except RefusDePartage as exc:
        tell('connected_copy_failed', f"Copie dans WAMA incomplète : {label}",
             f"{exc} Le partage est fait : le destinataire lit ce fichier par WAMA tant que votre dossier "
             f"est connecté. Rouvrez le partage pour copier ce qui reste.")
        return {'copied': 0, 'error': str(exc)}
    except Exception as exc:
        tell('connected_copy_failed', f"Copie dans WAMA interrompue : {label}",
             f"Erreur inattendue ({type(exc).__name__}). Le partage est fait ; rouvrez-le pour copier ce "
             f"qui reste.")
        raise
    if copied:
        tell('connected_copy_done', f"Fichiers copiés dans WAMA : {label}",
             f"{copied} fichier{'s' if copied > 1 else ''} de vos dossiers connectés "
             f"{'sont' if copied > 1 else 'est'} désormais dans WAMA : le partage ne dépend plus de ces "
             f"dossiers.")
    else:
        tell('connected_copy_done', f"Rien à copier dans WAMA : {label}",
             "Ses fichiers étaient déjà dans WAMA : le partage ne dépend d'aucun dossier connecté.")
    return {'copied': copied, 'error': ''}


def etat(element) -> dict:
    """La portée COURANTE d'un élément, telle que l'UI doit la pré-sélectionner — et, s'il porte
    une personne, le texte de consentement que la modale fera valider AVANT d'envoyer (prévenir
    d'abord, plutôt que refuser puis expliquer). `persons` : à qui il est partagé en personne."""
    from wama.common.models import scope_ids
    from wama.common.services.protection import told_of
    subject = consent_subject(element) or next(iter(content_subjects(element)), '')
    told = told_of([element])
    since = scope_since(element)
    unit_id, project_id = scope_ids(element)
    return {
        'visibility': getattr(element, 'visibility', ScopedVisibility.VIS_PRIVATE),
        'scope_since': since.isoformat() if since else None,
        'org_unit_id': unit_id,
        'project_id': project_id,
        'consent': ({'subject': subject, 'statement': share_statement(subject, told)}
                    if subject or told else None),
        'persons': [{**p, 'since': p['since'].isoformat() if p['since'] else None}
                    for p in persons_of(element)],
    }
