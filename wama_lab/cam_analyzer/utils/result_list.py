"""La LISTE DES RÉSULTATS de la page d'analyse — ce que la barre commune de filtrage en sait (2026-12-16).

Demande de Fabien, le jour même : retrouver dans la zone « Résultats de l'analyse », par tri, filtre et
recherche, exactement les lignes des fichiers de sortie, avec le formalisme des registres (tuiles
`.wama-cat-card` sous la barre commune `common/_filter_bar.html`, profil `registre`). Chaque ligne des trois
exports CSV — insertions par véhicule, dépassements, segments — est une tuile (`index.js`, `loadSegments`) ;
ce module DÉCLARE la barre qui les gouverne, la page n'écrit aucun filtre.

Les facettes sans `options` se dérivent de la liste dessinée (intersections, classes, natures d'une
session) : la barre les re-dérive à chaque rendu (`WamaFilterBar.refresh`, cible vivante). Les valeurs de
`fichier` sont celles que posent les tuiles (`data-f-fichier`) : le compte de chaque bouton est le nombre
de lignes du fichier qu'il nomme.
"""
from .vehicle_tables import EXPORTS

#: La facette des FICHIERS, en bascules cumulables : on active un type de résultat, puis un autre, et la
#: liste les agrège. Affichage seulement : le calcul n'en dépend pas (le type de rapport du profil reste
#: ce qui décide des segments calculés).
#: Les clés sont celles de la déclaration des exports (`vehicle_tables.EXPORTS`) plus les segments
#: (leur CSV est la vue `export_segments_csv`) : la facette ne peut pas en nommer une autre que le
#: fichier téléchargé (revérification du 2026-12-17 — `'depassements'` avait glissé). Le libellé
#: vit ici, la déclaration d'export du monde Data n'en portant pas.
_FILE_LABELS = {
    'insertions': 'Insertions par véhicule',
    'overtakes': 'Dépassements',
    'segments': 'Segments',
}
RESULT_FILES = {key: _FILE_LABELS.get(key, key) for key in (*EXPORTS, 'segments')}

RESULT_FACETS = [
    {'cle': 'fichier', 'label': 'Fichier', 'toggles': True, 'options': RESULT_FILES},
    {'cle': 'nature', 'label': 'Nature', 'tous': 'Toutes'},
    {'cle': 'intersection', 'label': 'Intersection', 'tous': 'Toutes'},
    {'cle': 'classe', 'label': 'Classe', 'tous': 'Toutes'},
    {'cle': 'pertinence', 'label': 'Pertinence', 'tous': 'Toutes'},
]

#: Les tris, sur les clés `data-s-<clé>` des tuiles. Une valeur absente va toujours en dernier.
#: « Chronologique » est l'ordre des fichiers (insertions : première observation ; dépassements :
#: instant « à hauteur » ; segments : début).
RESULT_SORTS = [
    ('t:asc', 'Chronologique'),
    ('ttc:asc', 'TTC observé croissant'),
    ('pet:asc', 'PET croissant'),
    ('dmin:asc', 'Distance minimale croissante'),
    ('vmax:desc', 'Vitesse max. décroissante'),
    ('duree:desc', 'Durée décroissante'),
    ('vehicule:asc', 'Véhicule G'),
]
