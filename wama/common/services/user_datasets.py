"""
Les JEUX DE DONNÉES d'un compte — le registre `datasets` devenu MIXTE (2026-12-05, Fabien : « Si
c'est un registre des datasets, c'est un registre commun avec distinction des niveaux comme les
skills, la prononciation, etc. On ne va pas faire un registre commun et un registre privé. »).
Cadre : `WAMA_DATA_WORLD` point G ; registre : `WAMA_APPRENTISSAGE §8quater`.

Le corpus du dépôt (`manifests/datasets/`) est le SYSTÈME ; le jeu d'un compte est un manifeste
`dataset` EN BASE (`common.Manifest`, son `owner`), jamais versionné. Il porte son plan d'expérience
et l'EMPLACEMENT de ses données (`body.source`) : WAMA désigne, il ne stocke rien. Même route que
les prononciations (`services/user_pronunciations`) :

- il naît PRIVÉ à son auteur ; le redéposer sous sa clé montre ce qui change, puis le met à jour, sa
  portée gardée ;
- il se PARTAGE par une portée (`services/sharing`, qui l'écrit en CODES sur un manifeste) ;
- son auteur, ou un administrateur, le retire (un jeu du corpus, par le dépôt) ; un ADMINISTRATEUR
  seul le rend SYSTÈME
  (`ownership.promote_element`) — il entre alors au corpus (`corpus.follow_authored`).

Pas de copie : la clé d'un manifeste est unique pour l'instance (`ingest.KeyTaken`), une copie
devrait en changer — un geste à décider, pas à inventer ici.
"""
from __future__ import annotations

import json
import re

from .owned_gestures import OwnedGestures, Refused

KIND = 'dataset'

#: La clé nomme aussi le FICHIER du corpus quand le jeu est promu (`corpus.follow_authored`) : pas de
#: `/`, de `:` ni de point en tête, que l'enveloppe admet pour d'autres kinds.
KEY_PATTERN = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}')


class DatasetRefused(Refused):
    """Refus MOTIVÉ — le motif est destiné à l'utilisateur."""


class DatasetReplaced(DatasetRefused):
    """Une QUESTION, pas un refus (428, comme `process_views.NEEDS_ANSWER`) : ce dépôt REMPLACERAIT un jeu
    du compte, et voici ce qui change (D16, Fabien, 2026-12-24). Rien n'est écrit ; le même dépôt avec
    `replace=True` l'écrit."""

    def __init__(self, key: str, changes: list):
        from wama.common.manifests.losses import describe_changes
        one = len(changes) == 1
        super().__init__(f"« {key} » existe déjà dans vos jeux. {'Un changement' if one else f'{len(changes)} changements'}.",
                         status=428)
        self.question = {'key': key, 'text': str(self), 'changes': describe_changes(changes, len(changes))}


def visible_rows(user):
    """Les manifestes `dataset` en base que `user` voit — le filtre commun des catalogues (les siens,
    ceux de sa portée, les publics ; tout pour un administrateur)."""
    from wama.common.models import Manifest
    return (Manifest.objects.catalogue_visible_to(user, owner_field='owner')
            .filter(manifest_kind=KIND).select_related('owner'))


def account_rows(user) -> dict:
    """`{clé: ligne}` des jeux EN BASE que `user` voit, hors des clés du corpus : un fichier du dépôt
    l'emporte toujours (un jeu promu y est écrit, sa ligne reste au magasin)."""
    from .datasets import manifests
    corpus = manifests()
    return {row.key: row for row in visible_rows(user) if row.key not in corpus}


def _parsed(manifest) -> dict:
    if isinstance(manifest, str):
        try:
            manifest = json.loads(manifest)
        except ValueError as exc:
            raise DatasetRefused(f"Manifeste illisible (JSON) : {exc}.")
    if not isinstance(manifest, dict):
        raise DatasetRefused("Un manifeste est un objet JSON.")
    if (manifest.get('manifest_kind') or KIND) != KIND:
        raise DatasetRefused(f"Ce manifeste est de kind « {manifest.get('manifest_kind')} », pas "
                             f"« {KIND} ».")
    return {**manifest, 'manifest_kind': KIND}


def save(user, manifest, *, replace: bool = False, write: bool = True):
    """Dépose (ou met à jour) le jeu de `user` décrit par `manifest` (un dict ou son texte JSON).
    Refusé : une clé du corpus, une clé déjà prise par un autre, un manifeste invalide. Un dépôt qui
    CHANGERAIT un jeu du compte montre d'abord ce qui change (`DatasetReplaced`), sauf `replace`.
    `write=False` : tous les contrôles, et rien d'écrit (l'assistant, avant l'accord)."""
    from wama.common.manifests.ingest import KeyTaken, ingest, validate
    from wama.common.models import Manifest

    from .datasets import manifests
    if not getattr(user, 'is_authenticated', False):
        raise DatasetRefused("Connectez-vous pour déposer un jeu.", status=403)
    manifest = _parsed(manifest)
    key = str(manifest.get('key') or '')
    if not KEY_PATTERN.fullmatch(key):
        raise DatasetRefused("Clé invalide : lettres, chiffres, « - », « _ » ou « . », sans « / » ni "
                             "« : » (ex. « essai-conduite-2026 »).")
    corpus = manifests()
    if key in corpus:
        raise DatasetRefused(f"« {key} » est un jeu système (fichier du dépôt) : choisissez une autre clé.")
    # Une clé qui ne diffère que par la CASSE désigne le même fichier sur le disque du corpus
    # (NTFS, `/mnt/d`) : celle d'un autre, système ou compte, est prise.
    taken = next((k for k in corpus if k.lower() == key.lower()), None) or (
        Manifest.objects.filter(manifest_kind=KIND, key__iexact=key).exclude(key=key)
        .values_list('key', flat=True).first())
    if taken:
        raise DatasetRefused(f"« {key} » ne diffère de « {taken} » que par la casse : choisissez une "
                             "autre clé.", status=409)
    current = Manifest.objects.filter(manifest_kind=KIND, key=key).first()
    mine = current is not None and current.owner_id == user.pk
    # Redéposer met à jour, la portée GARDÉE ; un dépôt neuf naît privé. La portée ne s'écrit pas
    # dans le manifeste : c'est le geste « Partager » qui la pose, auteur et cible vérifiés.
    manifest.update(visibility=current.visibility if mine else 'private',
                    scope_org_unit=(current.scope_org_unit or None) if mine else None,
                    scope_project=(current.scope_project or None) if mine else None)
    manifest.pop('owner', None)
    errors = validate(manifest)
    if errors:
        raise DatasetRefused("Manifeste invalide : " + " ; ".join(errors[:5]))
    if current is not None and not mine:
        raise DatasetRefused(str(KeyTaken(KIND, key)), status=409)
    if mine and not replace:
        changes = _changes(current, manifest)
        if changes:
            raise DatasetReplaced(key, changes)
    if not write:
        return None
    try:
        return ingest(manifest, user=user)
    except KeyTaken as exc:
        raise DatasetRefused(str(exc), status=409)


#: Ce qu'un auteur ÉCRIT dans un manifeste — le reste (portée, propriétaire, dates) n'est pas un changement.
_WRITTEN = ('name', 'description', 'world', 'projects', 'source', 'requires', 'body')


def _changes(row, manifest) -> list:
    """Ce que ce dépôt changerait à la ligne `row`, les deux lus par la même enveloppe."""
    from wama.common.manifests.envelope import Envelope
    from wama.common.manifests.losses import changed_facts
    new = Envelope.from_dict(manifest)
    return changed_facts({f: getattr(row, f) for f in _WRITTEN}, {f: getattr(new, f) for f in _WRITTEN})


#: Les gestes communs (`owned_gestures`) : partager, retirer — un jeu du corpus vit dans le dépôt et
#: se retire par lui (`in_repo`) ; les données ne bougent pas, seul le manifeste qui les désigne part
#: —, rendre système (un administrateur ; il entre alors au corpus).
GESTURES = OwnedGestures(visible_rows, "Jeu inconnu.", DatasetRefused)
_row, share, delete, promote = GESTURES.row, GESTURES.share, GESTURES.delete, GESTURES.promote


def in_repo(row) -> bool:
    """Un jeu SYSTÈME du corpus (`manifests/datasets/`) vit dans le dépôt : il se retire par lui
    (D4, `ownership.lives_in_repo`). Un jeu système resté en base seule se retire par son geste."""
    from .datasets import manifests
    return row.owner_id is None and row.key in manifests()


def as_dict(row, user) -> dict:
    """Ce que la page montre d'une ligne : sa provenance et ses gestes (`ownership.provenance_of`)."""
    from wama.common.manifests.ownership import provenance_of
    return {'pk': row.pk, 'key': row.key, **provenance_of(row, user)}
