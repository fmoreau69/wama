<!-- WAMA:GENERE(user-transcriber-correction) — généré par « python manage.py doc_facts » depuis le plan de wama/common/docs_catalog.py ; ne pas éditer -->
# Transcriber — corriger une transcription

> Doc utilisateur **générée** : chaque section vient de la doc de construction (source citée en pied) ou des registres eux-mêmes. Pour la corriger, corriger la SOURCE — ce fichier est réécrit par `python manage.py doc_facts`.

## Corriger une transcription

Une fois la transcription terminée, sa card porte un bouton **Éditer** (icône crayon). Il ouvre
l'éditeur : la liste des segments, synchronisée avec la lecture, et en dessous trois panneaux —
la **ligne de temps** (la forme d'onde, une bande colorée qui signale les passages douteux, une vue
d'ensemble), le **transport** (les commandes de lecture) et l'**écriture à la lecture**. À côté :
les actions, le document et les intervenants. Chaque panneau se
déplace par son titre et se redimensionne par ses bords ; la disposition est gardée, et **Disposition
par défaut** la remet. Le survol du bouton Éditer dit où en est la correction : brouillon en cours,
ou corrigée.

### Deux modes : naviguer, puis éditer

À l'ouverture, l'éditeur est en **navigation** : le clavier pilote l'audio et la sélection des
segments. `Entrée` ouvre le texte du segment sélectionné — c'est le mode **édition**, où les
touches servent à taper ; `Échap` revient à la navigation.

| touche | en navigation | en édition |
|---|---|---|
| `Espace` | lecture / pause | (tape un espace) |
| `Ctrl+Espace` | lecture / pause | lecture / pause (même en saisie) |
| `J` · `K` · `L` | un cran vers l'arrière · arrêt · un cran vers l'avant (plus rapide à chaque appui) | — |
| `←` · `→` | recule · avance de 5 secondes (avec `Maj` : 30 secondes) | — |
| `Début` · `Fin` | va au début · à la fin | — |
| `↑` · `↓` | segment précédent · suivant | — |
| `Tab` · `Maj+Tab` | la lecture saute au segment suivant · précédent | champ suivant · précédent |
| `Alt+↑` · `Alt+↓` | segment précédent · suivant | segment précédent · suivant |
| `Alt+L` | verrouille ou libère le suivi de lecture | idem |
| `N` · `Maj+N` | passage suivant · précédent à revoir | avec `Alt` : `Alt+N` · `Alt+Maj+N` |
| `Ctrl+Entrée` | coupe le segment à la tête de lecture | coupe le segment à l'endroit du curseur |
| `C` | outil **Bornes** (voir ci-dessous) ; `Échap` pour le quitter | — |
| `Suppr` en fin de texte | — | fusionne avec le segment suivant |
| `Retour arrière` en début de texte | — | fusionne avec le segment précédent |
| `Ctrl+Z` · `Ctrl+Maj+Z` | annule · rétablit | idem |

### Déplacer une borne, couper un segment

Sur la forme d'onde, un trait marque chaque **borne** : la fin d'un segment est le début du
suivant. Les passages hachurés sont des silences qu'aucun segment ne couvre. Le bouton **Bornes**
(ou la touche `C`) active l'outil :

- **glisser une borne** la déplace ; les mots passent d'un segment à l'autre selon leur heure ;
- **cliquer dans un segment** le coupe en deux à cet endroit (ciseaux) ;
- **cliquer dans un silence hachuré** crée un segment vide qui le couvre, prêt à recevoir le texte
  manquant ;
- glisser ailleurs que sur une borne déplace la vue, comme sans l'outil.

Une borne se pose toujours **entre deux mots**, jamais au milieu d'un mot, et chaque segment garde
au moins un mot : aucun mot n'est perdu. Si vous avez corrigé le texte d'un segment, ses mots
sont d'abord recalés sur la transcription automatique. Chaque geste s'annule avec `Ctrl+Z`.
`Échap` quitte l'outil.

### Les modes d'écriture : la lecture transcrit

Le menu **Lecture** du panneau Écriture à la lecture choisit ce que fait la lecture. En mode Lecture, elle ne
fait que jouer. Les autres modes font transcrire, pendant l'écoute, la plage qui est jouée :

| mode | ce qui est transcrit | ce qui change dans le texte |
|---|---|---|
| **Complément** | les silences et les segments vides devant la tête de lecture | le texte entendu y est **écrit directement** : il comble un vide, il n'écrase rien |
| **Touch** | la plage jouée tant que vous **maintenez** `R` | une **proposition** |
| **Latch** | la plage jouée depuis un appui sur `R` jusqu'à l'arrêt de la lecture | une **proposition** |
| **Write** | tout ce que la lecture parcourt | une **proposition** |

Une proposition s'affiche sous la forme d'onde, qui la surligne en rouge pâle : ✓ remplace le texte
de la plage, ✗ garde le texte actuel, et un clic sur la proposition la fait écouter. Pendant
l'enregistrement, un voyant **● REC** s'allume. Chaque écriture s'annule avec `Ctrl+Z`.

Le modèle de transcription reste chargé pendant l'écoute ; il est libéré une minute et demie
après la dernière lecture. Un modèle qui ne donne pas l'heure de chaque mot (Qwen3-ASR,
VibeVoice…) écrit quand même : ses mots sont répartis dans la plage, leur place y est approchée. Si une transcription de la file doit démarrer, elle passe d'abord :
l'écriture s'interrompt, relancez la lecture ensuite.

### La bande de qualité

Chaque segment y a sa couleur : vert, orange ou rouge. Si la vérification de cohérence a été
demandée, la couleur vient de l'IA et le survol affiche sa remarque ; sinon, elle vient de la
confiance de la reconnaissance vocale. Un clic sur une zone y place la lecture et sélectionne le
segment.

Quand la transcription est la **meilleure version** de plusieurs modèles, chaque segment porte aussi un trait de
couleur à sa gauche : vert si les versions sont identiques, vert clair si elles ne diffèrent que par une hésitation,
une répétition ou la ponctuation, orange si elles diffèrent un peu, rouge si elles divergent. Les mots en désaccord
sont soulignés. **À revoir** (ou la touche `N`) mène au passage suivant qui le demande ; corriger un segment, ou le
cocher ✓, le compte comme revu. Des versions d'accord peuvent se tromper ensemble : le vert n'est pas une garantie.

Le réglage **Fidélité** du panneau Document dit ce qui compte : **Verbatim** (chaque mot, hésitations comprises) ou
**Cohérence** (le sens : les petits écarts ne sont plus à revoir). **Selon l'usage** choisit pour vous : verbatim pour
un entretien, cohérence pour tout le reste. Le changer ne relance pas la transcription.

Quand le même audio a **plusieurs versions** (plusieurs modèles, une référence), une seconde liste s'affiche à droite de la
vôtre : **Version comparée**. Son menu choisit ce qu'elle montre : une autre version, la référence, ou le texte d'avant vos
corrections. Elle se lit, elle ne se modifie pas. Les couleurs et les mots soulignés sont les mêmes des deux côtés, et un
clic sur un passage montre celui qui lui répond en face.

### Les propositions

Si la vérification de cohérence a été demandée, le panneau **Propositions** liste les passages
relevés, avec la raison de chacun. Un clic place la lecture sur le passage. ✓ applique le
remplacement proposé — Ctrl+Z l'annule, comme une frappe —, ✗ écarte la proposition, **Tout
accepter** applique celles qui ont un remplacement, sauf les mots des **autres versions**, qui se décident un par un : la
majorité des modèles les a écartés. La flèche à côté du bouton accepte un seul type à la fois. Une proposition sans remplacement signale un
passage à réécouter : à vous de le corriger. Le filtre en tête du panneau montre **les rouges**, **rouges et
orange** ou **tout** ; ce qu'il masque n'est ni effacé ni appliqué par **Tout accepter**. Par défaut l'IA ne fait que signaler ; pour qu'elle
propose aussi des reformulations (une réunion, un compte rendu), activez **Proposer des
reformulations** dans les réglages de la card.

Sous la liste, vous pouvez demander une modification (« corrige les noms propres ») : la réponse
arrive en propositions, rien n'est écrit sans votre accord. La transcription d'origine reste
intacte.

### Enregistrer, terminer

Les modifications s'enregistrent seules, peu après la frappe ; l'indicateur en haut de la page
affiche « Enregistré » quand c'est fait, et le texte téléchargeable suit la correction.
**Compacter** (en tête de la liste) fusionne les segments consécutifs d'un même locuteur ;
**Découpe d'origine** fait l'inverse : elle redécoupe la correction comme la transcription du
moteur, en gardant le texte corrigé, les locuteurs, les segments revus et les coupes faites à la
main (un geste de plus, que Ctrl+Z défait). ✓ marque un segment revu, et le compteur à côté suit
la relecture. **Terminer la correction**
(panneau Actions) marque la transcription comme corrigée et reconstruit ses sous-titres.

Le panneau **Document** porte le titre et la date qui figurent en tête du document de sortie ; le
panneau **Intervenants** donne un nom à chaque locuteur (**Appliquer les noms**), et
**Identifier automatiquement** propose des noms entendus dans les présentations, à vérifier avant
d'appliquer. L'audio et les segments ne changent pas : les noms s'affichent sous chaque locuteur et
dans le document de sortie.

**À plusieurs** (transcription partagée en collaboration, 2026-10-07) : si quelqu'un d'autre corrige
la même transcription, un bandeau le dit dès l'ouverture (« X édite cet élément en ce moment »).
Si elle a été modifiée entre votre ouverture et votre enregistrement, l'enregistrement est refusé
plutôt que d'effacer la correction de l'autre : l'indicateur passe à « Non enregistré » et
**Recharger** reprend la dernière version. Une personne qui voit la transcription sans pouvoir la
corriger ouvre la page en lecture seule. Règle et brique : `WAMA_COLLABORATION §2.4`.

### Évaluer une transcription contre une référence

Si vous disposez d'une transcription juste — corrigée à la main, par exemple un export Sonal —,
WAMA peut mesurer l'écart entre elle et la transcription automatique. Dans le menu d'une card
(bouton « … » ou clic droit), **Résultat de référence… → Joindre…** : choisissez le fichier
(SRT, VTT, TXT, DOCX, PDF ou Markdown). Seul le texte placé sous un locuteur (`Speaker 1 :`…) est
comparé ; titres, en-têtes et notes sont écartés.

L'onglet **Évaluation** de la card affiche alors le taux d'erreur par mot (WER) et par caractère
(CER), avec le détail : mots remplacés, oubliés, ajoutés. Les hésitations (« euh ») comptent : ce
sont des paroles. La casse et la ponctuation ne comptent pas.

En français et en anglais, un second taux s'affiche à côté : **cohérence**. Il laisse de côté les
hésitations, les onomatopées et les répétitions ; c'est lui qui compte pour un compte rendu. Un tableau
dit de quoi sont faites les erreurs : hésitations, acquiescements, mots de liaison, passages manquants,
mots porteurs de sens. Un passage manquant se réécoute en premier.

Pour **comparer plusieurs moteurs** sur le même audio : dupliquez la card dans son lot (« Dupliquer
dans le batch »), choisissez un autre moteur sur le double, relancez, puis posez la référence sur
le lot entier (menu de la card du lot : **Référence du lot…**). Une ligne sous la card du lot
classe les moteurs, le meilleur en tête. Une transcription faite par un autre outil se compare de
la même façon : sur un double de la card, **Résultat existant… → Reprendre un fichier…**.

Sans référence, la même ligne indique l'**accord entre moteurs** : le pourcentage de désaccord de
chacun avec les autres, sur le même audio. Il montre où regarder, pas qui a raison — aucun moteur
n'y est déclaré meilleur. À partir de trois moteurs, celui qui s'écarte le plus est signalé en
orange.

<!-- WAMA:PORTE-FERMEE(wama/transcriber/TRANSCRIBER_CORRECTION.md — 9.4 Le guidage de nettoyage) : intention ⏳ — n'arrive chez l'utilisateur qu'une fois implémentée -->

*Source : [wama/transcriber/TRANSCRIBER_CORRECTION.md — 9. Corriger une transcription — le guide](../../wama/transcriber/TRANSCRIBER_CORRECTION.md#9-corriger-une-transcription--le-guide)*
