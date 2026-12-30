"""
Accès à un objet partageable depuis une vue — DEUX chemins nommés, et deux seulement.

Pourquoi ce module : les droits par objet fuient dans toutes les requêtes. Un
`get_object_or_404(Model, pk=pk, user=user)` écrit machinalement dans une nouvelle vue
désactive le partage pour cette route, sans erreur, sans test rouge, sans trace. En nommant les
deux intentions, l'oubli redevient visible à la relecture — et **mesurable** : la grille de
conformité peut compter les vues qui passent par ici plutôt que d'espérer l'adoption
(PROFILES_PERMISSIONS §7.4 ; c'est ce qui a manqué à `ScopedVisibility`, écrit puis oublié sur
2 modèles pendant des mois).

Règle : **lecture → `visible_or_404`, mutation → `owned_or_404`**. Le partage est donc en
lecture seule par construction, et le restera jusqu'à `ObjectGrant` (§7.3) — aucune vue ne peut
accorder l'écriture par distraction.
"""
from __future__ import annotations

from django.shortcuts import get_object_or_404


def visible_or_404(model, user, **kwargs):
    """
    Objet que `user` a le droit de VOIR : le sien, ou partagé avec lui (unité/projet/public, ou
    à lui en personne — `ObjectGrant`, 2026-10-06).

    À utiliser dans TOUS les chemins de lecture : détail, progression, téléchargement, aperçu.
    Le modèle doit hériter de `ScopedVisibility` et exposer `ScopedManager`.
    """
    # Par `listable_by` et non `visible_to` nu (2026-10-04) : un compte de visiteur ne LIT, lui
    # aussi, que ce qu'il possède — sans quoi il suivrait par son identifiant n'importe quel
    # élément public du parc. Pour une personne, les deux sont la même requête.
    from wama.accounts.middleware import is_visitor
    if not is_visitor(user):
        found = listable_by(model.objects.all(), user).filter(**kwargs).first()
        if found is not None:
            return found
        # La version d'une autre personne se lit aussi par son adresse, pour qui peut changer l'originale (2026-12-28).
        from wama.common.services.fork_review import consultable
        found = model._default_manager.filter(**kwargs).first()
        if consultable(user, found):
            return found
        # Ce que laisse un compte supprimé se lit de même, par qui l'examine (2026-12-30).
        from wama.accounts.closure_review import readable
        if readable(user, found):
            return found
    # Une card de démonstration se lit par son adresse, sans entrer dans aucune liste (2026-12-27) ; c'est la
    # SEULE chose qu'un visiteur lise.
    from wama.common.services.demo_replay import demo_rows
    return get_object_or_404(demo_rows(model), **kwargs)


def listable_by(queryset, user):
    """Ce que `user` a le droit de LISTER : `visible_to`, sauf pour un compte de visiteur (le
    compte `anonymous` partagé, ou l'identité éphémère d'une session — `is_guest_account`).

    ⚠ Le compte anonyme est une VRAIE ligne `User` (authentifiée : tous les visiteurs non
    connectés la partagent), et `scoped_visible_q` pose `Q(visibility='public')` pour tout le
    monde. Sans cette règle, n'importe quel visiteur hériterait des éléments publics de tout le
    parc, avec leurs chemins de fichier. Le compte anonyme n'est pas une personne : il ne liste
    que ce qu'il possède.

    Domicile UNIQUE de la règle depuis le 2026-09-22 : elle vivait en deux exemplaires
    (liste de la médiathèque, voix de clonage), écrits le même jour par la même session.
    """
    from wama.accounts.permissions import is_guest_account
    # Un modèle qui n'hérite pas du partage (`ScopedVisibility`) ne liste que ce que son
    # utilisateur possède — la même règle que `can_view` pour l'objet déjà chargé (2026-10-30 :
    # la surface d'analyse du face_analyzer, première surface d'un modèle sans partage).
    from wama.common.models import owner_field_of
    if is_guest_account(user) or not hasattr(queryset, 'visible_to'):
        return queryset.filter(**{owner_field_of(queryset.model): user})
    return queryset.visible_to(user)


def can_view(instance, user, owner_field: str = '') -> bool:
    """`user` peut-il VOIR cet objet DÉJÀ CHARGÉ ? Son propriétaire, le staff, ou quiconque peut le
    LISTER (`listable_by` : partagé avec lui, sauf un compte de visiteur). « Staff » veut dire
    l'administrateur, le niveau du profil (2026-10-21). Un objet sans
    propriétaire est ouvert.

    La règle des chemins de lecture pour qui tient l'objet au lieu de le chercher : l'APERÇU
    commun (`PreviewRegistry.check_permission`) et le DÉTAIL commun (`unified_detail`). Le second
    refusait tout compte qui n'était pas le propriétaire : une card REÇUE avait son aperçu (règle
    posée pour lui le 2026-10-02) mais pas son détail au volet — relevé le 2026-10-20 sur la page
    « Partages ». Une garde se pose avec son jumeau : elle vit désormais ici, une fois.
    Le propriétaire se lit au modèle (`owner_field_of`) quand l'appelant ne le nomme pas."""
    from wama.accounts.middleware import is_visitor
    from wama.common.models import owner_field_of
    from wama.common.services.demo_replay import demo_rows
    if is_visitor(user):
        return demo_rows(type(instance)).filter(pk=instance.pk).exists()
    owner = getattr(instance, owner_field or owner_field_of(type(instance)), None)
    if owner is None:
        return True
    from wama.accounts.permissions import is_admin_tier
    if owner == user or is_admin_tier(user):
        return True
    manager = type(instance)._default_manager
    if hasattr(manager, 'visible_to') and listable_by(manager.all(), user).filter(pk=instance.pk).exists():
        return True
    from wama.common.services.fork_review import consultable
    if consultable(user, instance):
        return True
    from wama.accounts.closure_review import readable
    if readable(user, instance):
        return True
    # Le jumeau de `visible_or_404` : une card de démonstration, lue par son adresse.
    return demo_rows(type(instance)).filter(pk=instance.pk).exists()


def owned_or_404(model, user, **kwargs):
    """
    Objet que `user` a le droit de MODIFIER — aujourd'hui : le sien, point.

    À utiliser dans TOUS les chemins mutants : démarrer, arrêter, supprimer, enregistrer des
    paramètres. Une card partagée n'est donc jamais modifiable par le destinataire, même si une
    vue de lecture la lui a montrée.
    """
    return get_object_or_404(model.objects.owned_by(user), **kwargs)


def editable_or_404(model, user, *, trace: str = '', **kwargs):
    """
    Objet que `user` peut ÉDITER : le sien, ou un élément sur lequel il COLLABORE.

    Décisions de Fabien (`WAMA_COLLABORATION §3bis`, E1-E5, 2026-10-03) : la collaboration
    s'accorde à une PERSONNE nommée (`ObjectGrant` `collaborate` accordé, lu sur l'élément et sur
    son lot) ; « éditer » = enregistrer les réglages, lancer/relancer/arrêter, corriger le résultat.
    ⚠ La SUPPRESSION, le PARTAGE et le TRANSFERT restent à `owned_or_404` : ils ne passent jamais
    ici (E2). Le droit est relu à CHAQUE appel — un retrait a effet immédiat (E5).

    `trace` (signal du journal `RunOutcome`, ex. 'regle') : le geste d'un COLLABORATEUR y est noté
    (E4 — « le dernier enregistrement gagne, tracé ») ; rien pour le propriétaire. À ne passer que
    sur une ÉCRITURE (POST), pas sur une lecture de la même vue.
    """
    from wama.common.models import owner_id_of
    obj = get_object_or_404(listable_by(model.objects.all(), user), **kwargs)
    if owner_id_of(obj) == getattr(user, 'pk', None):
        return obj
    from wama.common.services.access_requests import collaboration_grant, record_collaborator_gesture
    if collaboration_grant(user, obj) is None:
        from django.http import Http404
        raise Http404('élément non modifiable')
    if trace:
        record_collaborator_gesture(user, obj, trace)
    return obj


def can_edit(user, obj) -> bool:
    """Même règle qu'`editable_or_404`, pour un objet déjà en main (cards, gabarits, tâches) — sa visibilité
    comprise (2026-12-27) : le droit de collaborer se lit aussi sur le LOT, où une sœur peut être privée."""
    from wama.common.models import owner_id_of
    if owner_id_of(obj) == getattr(user, 'pk', None):
        return True
    from wama.common.services.access_requests import collaboration_grant
    return (collaboration_grant(user, obj) is not None
            and listable_by(type(obj)._default_manager.all(), user).filter(pk=obj.pk).exists())


def can_change(user, obj) -> bool:
    """`user` peut-il CHANGER cette card, sur elle-même (`can_edit`) ou sur SA version (mode « Modification ») ?
    Ce que lit une PAGE pour offrir un geste. Jamais une permission d'écrire sur `obj` : `forks.writable` rend
    l'objet à écrire."""
    if can_edit(user, obj):
        return True
    from wama.common.services.forks import fork_grant
    return (fork_grant(user, obj) is not None
            and listable_by(type(obj)._default_manager.all(), user).filter(pk=obj.pk).exists())


def changeable_or_404(model, user, **kwargs):
    """La card que `user` veut CHANGER, à LIRE pour juger son geste (est-il lançable ? le réglage est-il valide ?) :
    la sienne, celle où il collabore, SA version d'une card qu'il a en « Modification », ou cette originale
    tant qu'il n'en a pas. Ne crée rien (`WAMA_COLLABORATION §3bis.1`, 2026-12-28).
    ⚠ On n'écrit pas sur ce qu'elle rend : `forks.writable(user, card)`, au moment d'écrire, rend l'objet à
    toucher — c'est là que naît sa version, au premier changement accepté."""
    from django.http import Http404
    from wama.common.services import forks
    obj = get_object_or_404(listable_by(model.objects.all(), user), **kwargs)
    if can_edit(user, obj):
        return obj
    if forks.fork_grant(user, obj) is None:
        raise Http404('élément non modifiable')
    own = forks.held(user, obj)
    if own is not None:
        forks.redirected(obj, own)
    return own or obj


def duplicable_or_404(model, user, **kwargs):
    """
    Objet que `user` peut DUPLIQUER : tout ce qu'il peut voir (le sien, ou partagé avec lui).

    Décision de Fabien (`WAMA_COLLABORATION §3bis`, mode lecture : « dupliquer ⧉ → sa copie » ;
    construit le 2026-10-01). Dupliquer ne modifie pas la source : la copie est un objet NEUF qui
    appartient à celui qui duplique — `queue_duplication.duplicate_instance(for_user=…)` en fait
    son objet (propriétaire, visibilité privée, hors du lot d'autrui, fichiers copiés chez lui).
    Le compte anonyme ne duplique que ce qu'il possède (`listable_by`).
    """
    return get_object_or_404(listable_by(model.objects.all(), user), **kwargs)
