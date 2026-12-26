"""
LES GESTES COMMUNS d'une famille à auteur — partager, retirer, rendre système une ligne qu'un compte
voit (`ROADMAP §29`, `WAMA_COLLABORATION §4.8`).

Né le 2026-12-08 (étape 3 de l'ordre de travail du §4.8 : le partage des fonctions, des modèles et
des pipelines). Six modules de gestes (`Registry.gestures` : skills, prononciations, mots-clés,
thèmes, agencements, jeux de données) écrivaient chacun la même chose — une classe de refus portant
son code HTTP, la ligne VISIBLE retrouvée par `pk` (404 sinon), `share` par `sharing.share_scope`,
`delete` par `ownership.remove_row`, `promote` par `ownership.promote_element`, chacun traduisant les
erreurs communes en son refus. Trois familles de plus l'auraient recopié trois fois : il vit ici, et
une famille n'écrit plus que ce qui lui est PROPRE — la lecture de ses lignes visibles, ses
frontières de promotion (un skill système ne se remplace pas par une promotion), ce que sa page
montre d'une ligne (`as_dict`).

Forme d'emploi, dans le module de gestes d'une famille :

    class SkillRefused(Refused):
        '''Refus MOTIVÉ — le motif est destiné à l'utilisateur.'''

    GESTURES = OwnedGestures(visible_skills, "Skill inconnu.", SkillRefused)
    _row, share, delete = GESTURES.row, GESTURES.share, GESTURES.delete

    def promote(user, pk):
        return GESTURES.promote(user, pk, borders=_borders)   # ses frontières, puis le geste commun

La vue des gestes (`views.family_gestures`) et l'outil de l'assistant (`manage_registry_entry`)
appellent `share`, `delete`, `promote` du module que le registre déclare : rien ne change pour eux.
"""
from __future__ import annotations


class Refused(Exception):
    """Un geste refusé, avec son motif — destiné à l'utilisateur — et le code HTTP que la vue rend
    (`status`, que lisent `family_gestures` et `manage_registry_entry`)."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class OwnedGestures:
    """Les gestes communs sur les lignes d'une famille à auteur.

    rows     — `rows(user)` : les lignes que `user` VOIT (le filtre commun des catalogues de la
               famille) ; un geste ne s'exerce que sur elles, une autre ligne est « inconnue » (404 :
               son existence n'est pas confirmée).
    unknown  — le motif de ce refus (« Skill inconnu. »).
    refused  — la classe de refus de la famille (une sous-classe de `Refused`).
    """

    def __init__(self, rows, unknown: str, refused=Refused):
        self.rows = rows
        self.unknown = unknown
        self.refused = refused

    def row(self, user, pk):
        """La ligne `pk` que `user` voit ; sinon un refus 404."""
        row = self.rows(user).filter(pk=pk if str(pk).isdigit() else -1).first()
        if row is None:
            raise self.refused(self.unknown, status=404)
        return row

    def share(self, user, pk, scope: str, *, row=None):
        """La portée (`sharing.scope_choices` : `private`, `public`, `unit:<id>`, `project:<id>`),
        par le service commun — qui revérifie que `user` en est l'auteur et que le registre l'offre.
        `row` : la ligne déjà tirée par la famille (un agencement partage ce que sa page montre).
        RESSERRER une portée reprend un partage : le niveau qui l'a reçu y consent d'abord, comme par la
        fenêtre commune (`views.api_partage`, 2026-12-26) — revenir au privé le lui demande (`message` dit ce
        qui s'est fait), passer à un autre niveau se refuse."""
        from wama.common.services.share_removal import ASK_LEVEL_FIRST, drops_level, request_unshare
        from wama.common.services.sharing import RefusDePartage, scope_parts, share_scope
        row = row if row is not None else self.row(user, pk)
        try:
            visibility, target = scope_parts(scope)
            if drops_level(row, visibility, target if visibility == 'unit' else None,
                           target if visibility == 'project' else None):
                if visibility != 'private':
                    raise RefusDePartage(ASK_LEVEL_FIRST)
                return request_unshare(user, row, type(row), persons=[], level=True)
            return share_scope(user, row, scope)
        except RefusDePartage as exc:
            raise self.refused(str(exc), status=403)

    def delete(self, user, pk):
        """Son auteur, ou un administrateur — le retrait de toute famille (`ownership.remove_row` :
        ce qui la visait se clôt, un élément système qui vit dans le dépôt se retire par lui)."""
        from wama.common.manifests.ownership import remove_row
        try:
            remove_row(user, self.row(user, pk))
        except PermissionError as exc:
            raise self.refused(str(exc), status=403)

    def promote(self, user, pk, *, borders=None):
        """La rend SYSTÈME — un administrateur seul (`ownership.promote_element` ; la demande en
        attente est accordée). `borders(user, row)` : les frontières PROPRES à la famille, vérifiées
        avant le geste commun, qui lèvent son refus (un nom déjà système, une entrée du dépôt)."""
        from wama.common.manifests.ownership import promote_element
        row = self.row(user, pk)
        if borders is not None:
            borders(user, row)
        try:
            return promote_element(user, row)
        except PermissionError as exc:
            raise self.refused(str(exc), status=403)
        except ValueError as exc:
            raise self.refused(str(exc))
