"""
Les JEUX DE DONNÉES d'un compte — le registre `datasets` devenu MIXTE (2026-12-05, Fabien : « Si
c'est un registre des datasets, c'est un registre commun avec distinction des niveaux comme les
skills, la prononciation, etc. On ne va pas faire un registre commun et un registre privé. »).
Cadre : `WAMA_DATA_WORLD` point G ; registre : `WAMA_APPRENTISSAGE §8quater`.

Le corpus du dépôt (`manifests/datasets/`) est le SYSTÈME ; le jeu d'un compte est un manifeste
`dataset` EN BASE (`common.Manifest`, son `owner`), jamais versionné. Il porte son plan d'expérience
et l'EMPLACEMENT de ses données (`body.source`) : WAMA désigne, il ne stocke rien. Même route que
les prononciations (`services/user_pronunciations`) :

- il naît PRIVÉ à son auteur ; le redéposer sous sa clé le met à jour, sa portée gardée ;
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

KIND = 'dataset'

#: La clé nomme aussi le FICHIER du corpus quand le jeu est promu (`corpus.follow_authored`) : pas de
#: `/`, de `:` ni de point en tête, que l'enveloppe admet pour d'autres kinds.
KEY_PATTERN = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}')


class DatasetRefused(Exception):
    """Refus MOTIVÉ — le motif est destiné à l'utilisateur."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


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


def save(user, manifest):
    """Dépose (ou met à jour) le jeu de `user` décrit par `manifest` (un dict ou son texte JSON).
    Refusé : une clé du corpus, une clé déjà prise par un autre, un manifeste invalide."""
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
    try:
        return ingest(manifest, user=user)
    except KeyTaken as exc:
        raise DatasetRefused(str(exc), status=409)


def _row(user, pk):
    row = visible_rows(user).filter(pk=pk if str(pk).isdigit() else -1).first()
    if row is None:
        raise DatasetRefused("Jeu inconnu.", status=404)
    return row


def share(user, pk, scope: str):
    """La portée (`sharing.scope_choices`), par le service commun — qui revérifie l'auteur."""
    from .sharing import RefusDePartage, share_scope
    row = _row(user, pk)
    try:
        return share_scope(user, row, scope)
    except RefusDePartage as exc:
        raise DatasetRefused(str(exc), status=403)


def delete(user, pk):
    """Son auteur, ou un administrateur — le retrait de toute famille (`ownership.remove_row`) ; un
    jeu du corpus vit dans le dépôt et se retire par lui (`in_repo`). Les données ne bougent pas :
    seul le manifeste, qui les désigne, est retiré."""
    from wama.common.manifests.ownership import remove_row
    try:
        remove_row(user, _row(user, pk))
    except PermissionError as exc:
        raise DatasetRefused(str(exc), status=403)


def in_repo(row) -> bool:
    """Un jeu SYSTÈME du corpus (`manifests/datasets/`) vit dans le dépôt : il se retire par lui
    (D4, `ownership.lives_in_repo`). Un jeu système resté en base seule se retire par son geste."""
    from .datasets import manifests
    return row.owner_id is None and row.key in manifests()


def promote(user, pk):
    """Le rend SYSTÈME — un administrateur seul (`ownership.promote_element`) ; il entre au corpus."""
    from wama.common.manifests.ownership import promote_element
    row = _row(user, pk)
    try:
        return promote_element(user, row)
    except PermissionError as exc:
        raise DatasetRefused(str(exc), status=403)
    except ValueError as exc:
        raise DatasetRefused(str(exc))


def as_dict(row, user) -> dict:
    """Ce que la page montre d'une ligne : sa provenance et ses gestes (`ownership.provenance_of`)."""
    from wama.common.manifests.ownership import provenance_of
    return {'pk': row.pk, 'key': row.key, **provenance_of(row, user)}
