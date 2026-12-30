"""
NOMS DÉRIVÉS — la seule brique qui décide comment une production se nomme.

DOCTRINE (`WAMA_DATA_WORLD.md §9ter.6 B7`) : **le nom se DÉRIVE des paramètres, il ne se saisit
pas.** Deux productions de mêmes réglages portent alors le même nom, et deux réglages différents
ne peuvent pas le partager. Une saisie libre ne garantit ni l'un ni l'autre — et surtout, elle
rompt le lien entre le nom lu dans un tableau et le réglage qui l'a produit.

⚠ POURQUOI CE FICHIER EXISTE (audit A du 2026-08-23, `§9sexies`). La doctrine était écrite, mais
appliquée par **quatre règles éparpillées dans trois lieux** — et l'une d'elles n'était même pas
une règle :

    nom_produit()              functions/temporal/calculation.py   ← dans l'ADAPTATEUR
    nom_jonction(), nom_chaine()   core/conditions.py              ← dans le CŒUR
    Colonne.titre              core/export.py
    f"{d.flux}_{d.fonction}"   vue.py, EN DUR dans une f-string    ← pas une règle du tout

Même famille de règle, moitié dans le cœur, moitié dans l'adaptateur, et une écrite à la volée.
C'est le patron que le dépôt nomme déjà « la divergence est la trace d'une brique absente ».

⚠ CE MODULE N'A AUCUNE DÉPENDANCE — pas même aux autres modules du cœur. C'est la condition pour
que `conditions.py` puisse l'importer sans cycle, alors que `chain_name()` a besoin du rendu de
l'arbre : la brique fournit la **normalisation**, l'appelant fournit le **texte**.

⚠ `Column.title` (export) reste chez lui À DESSEIN : ce n'est pas un nom dérivé de paramètres,
c'est un **en-tête de fichier** dont la convention (`flux.champ`) appartient au livrable chercheur
et se surcharge colonne par colonne. Le rapprocher d'ici mêlerait deux règles qui n'ont ni la même
source ni la même raison de changer.
"""
from __future__ import annotations

#: Longueur du préfixe retenu d'un nom de table. Trois caractères est la règle de l'outil
#: d'origine (`app.tddTable1.Value(1:3)`), qui produit `deb_fin_0_0`. On la garde telle quelle :
#: c'est un nom que les utilisateurs de ce laboratoire LISENT déjà.
TABLE_PREFIX_LENGTH = 3

#: Noms de colonne acceptés comme AXE DU TEMPS à l'ingestion, par ordre de préférence. Les données
#: réelles n'emploient pas un nom unique — refuser tout sauf `time` rendrait l'import inutilisable.
#:
#: ⚠ REMONTÉ ICI LE 2026-08-24, depuis `sources/tabular.py`. Le vocabulaire avait déjà DEUX
#: consommateurs (`tabular` pour reconnaître l'axe, `frames` pour l'exclure du cadre produit), le
#: second important le premier — donc le paquet de lecture était devenu une dépendance du pont pour
#: une simple liste de mots. Le troisième consommateur (l'écrivain de conteneur, qui doit exclure
#: l'axe des colonnes de données) l'aurait rendu dépendant des lecteurs à son tour. Un vocabulaire
#: partagé n'appartient à aucun de ses usagers.
TIME_COLUMNS = ('time', 'timestamp', 'timecode', 't', 'temps', 'time_s', 'seconds')

#: TOUS les noms d'axe temporel bruts — les alias d'ingestion **plus** les deux bornes du schéma
#: `.trip` et celles du `.wdat`. C'est l'ensemble à retirer des colonnes de DONNÉES : l'instant d'un
#: échantillon est porté par le référentiel, le réécrire en colonne le dupliquerait.
#:
#: ⚠ Comparer en MINUSCULES : `startTimecode` et `starttimecode` désignent la même colonne, et
#: SQLite ne distingue pas la casse des identifiants.
TIME_AXES = frozenset(c.lower() for c in TIME_COLUMNS) | {
    'starttimecode', 'endtimecode', 'start', 'end'}


def free_name(wanted: str, taken: set, joint: str = '_') -> str:
    """`wanted`, ou `wanted_2`, `wanted_3`… quand `taken` (qui reçoit le nom rendu) l'a déjà — sans égard à la casse, que
    SQLite ne distingue pas dans un nom de colonne ou de table."""
    free, rank = wanted, 2
    while free.lower() in taken:
        free, rank = f'{wanted}{joint}{rank}', rank + 1
    taken.add(free.lower())
    return free


def data_columns(wanted) -> list:
    """Les noms de colonnes d'un flux lu, dans l'ordre. Une mesure qui s'appelle « time » n'est pas l'axe : l'écrivain ne
    garderait pas sa colonne ; `SOURCE_TIME` est celle des instants d'avant un recalage."""
    taken = set()
    return [free_name(f'{name}_value' if name.lower() in TIME_AXES or name.lower() == SOURCE_TIME else name, taken) for name in wanted]


def abbreviate(name: str) -> str:
    """Préfixe minuscule d'un nom de table — `debut_bloc` → `deb`."""
    return (name or '')[:TABLE_PREFIX_LENGTH].lower()


def as_int(x: float) -> str:
    """`0` plutôt que `0.0`, `-2.5` conservé — un nom ne porte pas de décimale inutile."""
    return f"{int(x)}" if float(x).is_integer() else f"{x:g}"


def normalize(text: str) -> str:
    """Texte quelconque → fragment de nom : minuscules, alphanumérique, `_` unique, sans bords.

    ⚠ POINT DE PASSAGE UNIQUE de la mise en forme des noms. La règle est ici et nulle part
    ailleurs : deux normalisations légèrement différentes produiraient deux noms pour le même
    réglage, ce qui est exactement ce que la doctrine interdit.
    """
    out = ''.join(c if c.isalnum() else '_' for c in (text or '').lower())
    while '__' in out:
        out = out.replace('__', '_')
    return out.strip('_')


def derived_name(column: str, suffix: str) -> str:
    """Colonne dérivée — `vitesse` + `moyenne` → `vitesse_moyenne`.

    Déterministe et sans paramètre de renommage : le nom se lit dans le tableau final sans avoir
    à retrouver quel réglage l'a produit. C'est ce qui rend deux exports comparables.
    """
    return f"{column}_{suffix}"


def join_name(start_table: str, end_table: str,
              offset_start: float, offset_end: float) -> str:
    """Segmentation temporelle double — `deb_fin_0_0`, la graphie de l'outil d'origine."""
    return (f"{abbreviate(start_table)}_{abbreviate(end_table)}"
            f"_{as_int(offset_start)}_{as_int(offset_end)}")


#: Le temps D'ORIGINE d'une ligne dont le temps a été relu (flux recalé, segments concaténés) : un
#: seul nom, quelle que soit la fonction, sinon deux tables du même corpus ne se rapprochent plus.
SOURCE_TIME = 'source_time'


def annex_name(stream: str, function: str) -> str:
    """Table ANNEXE née d'un calcul qui change la clé temporelle — `vitesse_calcul_par_segment`.

    ⚠ Remplace une f-string écrite en dur dans `vue.py` (audit A). Le nom d'une annexe est une
    production comme une autre : il doit dire de quel flux et de quelle fonction elle vient, sinon
    deux annexes du même flux deviennent indiscernables dès qu'on en produit une seconde.
    """
    return normalize(f"{stream}_{function}")
