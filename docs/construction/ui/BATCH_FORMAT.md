# WAMA — Format de fichier batch unifié

> Spec du **format batch unique** à balises (ffmpeg-style), commun à toutes les apps.
> Parseur : `wama/common/utils/batch_parsers.py` (`parse_unified_batch`,
> `parse_unified_batch_line`, `is_unified_batch_text`). Voir `WAMA_APP_CONVENTIONS.md §9`.

## Principe

Un fichier batch = **une ligne par item**. Chaque ligne décrit l'item avec des
**balises, dans n'importe quel ordre**. Une URL/un fichier de travail et un prompt
ne sont que des **champs** : chaque app consomme ceux qui la concernent et ignore
les autres. Ajouter un champ ne casse pas les fichiers existants.

```
-i / --input      fichier ou URL de travail (entrée à traiter)
-p / --prompt     texte (génération, TTS, guidage de description…)
-r / --reference  référence (voix de clonage, mélodie, image avatar, image de style…)
-o / --output     nom/chemin de sortie (optionnel ; défaut dérivé de l'entrée/prompt)
--clé valeur      option propre à l'app (voice, speed, model, language, duration…)
-x valeur         option courte → options['x']
```

### ⚠ `-o / --output` : le NOM est honoré, la DESTINATION ne l'est pas encore (mesuré 2026-08-25)

La ligne ci-dessus annonce « nom/**chemin** de sortie ». Le parseur à balises range bien la valeur
sous la clé `output` (`batch_parsers._UNIFIED_FLAG_MAP`), que les apps recopient en
`output_filename` (ex. `composer/utils/batch_parser.py`, `synthesizer/utils/batch_parser.py`)
*(clé corrigée le 2026-10-31)*, mais **aucune app n'en dérive un dossier** : la sortie
retombe dans le `upload_to` de l'app (`media/<app>/<user>/output/`). Le champ est donc, à ce jour,
un nom — pas une destination. **La doc promettait plus que le code ne fait** ; le noter ici plutôt
que de laisser le prochain le découvrir en le testant.

**Besoin exprimé (Fabien, 2026-08-25), deux cas d'usage qui ne se recouvrent pas :**

| cas | attendu | ce que ça exige |
|---|---|---|
| **À côté de la source** — scanner des dossiers de médias à anonymiser, écrire `<source>_anonymized.<ext>` **dans le dossier d'origine** | destination **relative à l'entrée**, sans écraser l'original | résoudre `-o` par rapport au dossier de `-i`, + un motif de suffixe |
| **Regroupement** — un lot de prompts pour le synthesizer, toutes les voix dans **un dossier dédié** | destination **absolue et commune** au lot | un `-o` de niveau LOT (en-tête de fichier batch), pas seulement par ligne |

### ✅ DÉCISION (Fabien, 2026-08-25) — une COPIE, jamais un déplacement

> Le fichier canonique **reste** dans `media/<app>/<user>/output/`. La destination `-o` reçoit une
> **copie**. C'est la décision, et elle est meilleure que le déplacement que j'avais envisagé
> d'abord — pour une raison qui n'est pas de confort : **elle ne casse aucun invariant.**

`output_video.name`, `safe_delete_file`, la rétention, le miroir de sauvegarde, le tiering et les
previews continuent tous d'opérer sur le fichier canonique, **sans une ligne de changement**. La
copie est une *projection*, jamais une source de vérité.

**Ce que ça règle, point par point :**

| risque du déplacement | ce que la copie en fait |
|---|---|
| sortir de `MEDIA_ROOT` casse rétention/tiering/sauvegarde | ne se pose plus : le canonique n'a pas bougé |
| **previews de card** (question de Fabien) | ne se pose plus : `unified_preview` lit le canonique — **les copies lui sont invisibles**. Avec un déplacement il aurait fallu servir des fichiers hors `MEDIA_ROOT` à travers Django, c'est-à-dire ouvrir une vraie surface de sécurité |
| traversée de chemin | subsiste, mais ne menace plus que la *cible de copie* — le rayon d'action est réduit à une écriture, pas à l'intégrité du modèle média |

**La liste blanche reste nécessaire** — une copie est encore une écriture arbitraire par le
processus serveur. Mais elle **existe déjà** et n'est pas à inventer :
`filemanager.MountedFolder.local_path`, **par utilisateur**, avec sa config SMB. Règle :
*une destination `-o` doit se résoudre sous l'un des `MountedFolder` de l'utilisateur demandeur*
(ou sous son propre `media/<app>/<user>/`).
Deux bénéfices gratuits : ce sont **les mêmes dossiers que l'Explorateur affiche** (l'utilisateur
choisit une destination qu'il voit, aucun concept ni UI en plus), et le cas « à côté de la source »
est automatiquement couvert — un dossier qu'on a scanné pour construire le lot est nécessairement
monté. ⚠ Inventer une seconde notion de « où le serveur a le droit d'écrire » serait la faute :
elle divergerait de celle-ci.

**Quatre règles à acter avant d'implémenter** (non couvertes par la décision, chacune muette si on
l'oublie) :

1. **La copie n'est JAMAIS supprimée automatiquement.** La rétention et la suppression de lot
   n'opèrent que **sous `media/`**. Un fichier déposé dans le dossier de l'utilisateur est *son*
   fichier ; l'effacer de notre propre initiative serait dangereux et surprenant.
2. **Une copie qui échoue ne fait PAS échouer le job.** Partage réseau indisponible, droits
   refusés → le job reste `SUCCESS` avec un avertissement. Sinon un à-coup de montage coûte une
   heure de GPU déjà dépensée.
3. **Relance** : une seconde exécution écrase la copie précédente (destination déclarée = intention
   stable). À défaut, chaque relance sédimenterait des variantes suffixées chez l'utilisateur.
4. Les copies vivant hors `media/`, **`check_media_integrity` ne les voit pas** — c'est cohérent,
   et c'est écrit ici pour que personne ne « corrige » plus tard cette absence.

### ✅ LIVRÉ le 2026-12-02 — « à côté de la source », pour toute card venue d'un dossier connecté

> Fabien, 2026-12-02 : *« placer les fichiers intermédiaires et de sorties à côté des fichiers d'entrée
> pointés […] ça permettrait à l'utilisateur de retrouver directement ses fichiers dans son dossier
> local ou distant sans avoir à tout télécharger puis réorganiser. »*

Le premier des deux cas, sans `-o` et sans une ligne par app : une OPTION du dossier connecté (clic
droit dans l'arbre, « Déposer les résultats à côté des fichiers » — `MountedFolder.place_outputs` ;
l'assistant : `place_outputs_in_folder`). Quand une card née d'un fichier de ce dossier réussit, le
squelette commun demande une tâche à part (`common.place_outputs`, jamais la file GPU) qui COPIE ses
résultats à côté de la source, et les fichiers de ses étapes dans un sous-dossier
`<source>_<app><id>/`. La source se lit dans la provenance (`InputProvenance`, nature `mount`), les
fichiers par l'écrivain du bouton ⬇. Brique : `common/services/output_placement.py`.

Ce qui est déposé : le résultat (au premier format que cette card sait rendre), les fichiers de ses
étapes, une partition aussi en PDF, MusicXML et MIDI, et les pistes séparées (ses cards dérivées). La
copie d'une card, et une card dérivée, déposent au même endroit que leur modèle.

Les quatre règles ci-dessus, précisées par la revérification du même jour : une relance remplace ce que
LA MÊME card avait déposé ET que personne n'a touché depuis (empreinte au journal `RunOutcome`, signal
`depose`) ; une copie corrigée sur place, ou tout autre fichier, n'est JAMAIS écrasée (` (1)`). Une
relance dont le résultat change de NOM (autre modèle) laisse l'ancien à côté : rien n'est effacé chez
l'utilisateur (règle 1 avant règle 3). Le fichier source doit être encore joignable — un partage
décroché laisse un dossier vide du SERVEUR, où l'on écrirait sans que personne le voie ; un stockage
distant est remonté d'abord. L'échec d'un dépôt prévient le propriétaire, la card reste réussie ; ⚠ un
nuage (rclone) accepte la copie dans son cache puis l'envoie : son refus (quota) n'est qu'au journal des
montages. Un dossier renvoyé en entier ne reprend pas en entrée les résultats déposés
(`without_placed`). Opt-in : sans l'option, WAMA n'écrit rien chez l'utilisateur. Garde : `tests_provenance.
TheOutputsGoBesideTheirSourceTest`, et le squelette sur les dix apps (`tests_task_skeleton_contract`).

⏳ **Ce qui reste** : la DESTINATION d'une ligne de lot (`-o` qui serait un dossier — toujours un nom
aujourd'hui) et le dossier COMMUN d'un lot. Fabien, le même jour, sur ce second cas : *« à
questionner. Car durée de rétention + téléchargement de l'ensemble des fichiers est peut-être déjà
une voie »* — le ⬇ d'un lot donne « Tout » en une archive rangée par card depuis le 27/11 ; rien n'est
construit tant qu'un besoin ne montre pas ce que cette voie ne donne pas.
✅ **Décidé et construit le 2026-12-04** — la copie d'ENTRÉE s'efface de WAMA une fois le dépôt réussi, et
se relit dans le dossier connecté ; le RÉSULTAT, lui, y reste (durée de vie du profil). Conditions et
conséquences : `MEDIA_STORAGE_TIERING §8.8`.

**Sans `-o`** : rien ne change — le résultat reste dans `media/` et l'utilisateur télécharge la card,
le lot ou la file entière. La destination sert à **redispatcher**, pas à stocker.

- **Guillemets** autour des valeurs contenant des espaces : `-p "upbeat jazz piano"`.
- **Commentaires** : ligne commençant par `#`. Encodage **UTF-8**. Formats acceptés :
  `.txt .md .csv .pdf .docx` — UNE déclaration, celle du mécanisme `batch`
  (`batch_parsers.SUPPORTED_BATCH_EXTENSIONS`), que lisent TOUTES les voies d'un lot : l'onglet
  « Fichier de lot », la détection au dépôt (`window.WAMA_LOT_FORMATS`, `batch-import.js`),
  « Envoyer vers » et le gestionnaire de fichiers, les vues de lot (`batch_file_refusal`), le lecteur
  (`extract_batch_file_text`) et le catalogue des apps (`app_registry.TEXT_EXTENSIONS`). Aucune app
  n'y ajoute un format à elle (2026-12-15, Fabien : « On a un mécanisme qui gère les lots […] il faut
  s'aligner dessus » — l'imager lisait aussi JSON et YAML, six pages écrivaient leur liste :
  `REMOVAL_LEDGER R299`). Garde : `tests_lot_tab.LotFileFormatTest`.

### Nom du fichier de sortie (`-o` absent)

- **Apps média** (entrée = fichier) : si `-o` absent → la sortie reprend le **nom du
  fichier d'entrée**.
- **Import de plusieurs fichiers de prompt** (1 prompt/fichier, pas un fichier batch) :
  la sortie reprend le **nom du fichier de prompt** (cas identique au précédent).
- **Fichier batch de N prompts sans `-o` par ligne (« Cas 2 »)** : la sortie est
  dérivée du **nom du fichier batch + index** : `poems.csv` → `poems_01.wav`,
  `poems_02.wav`, … (helper commun `apply_indexed_output_names`). Un `-o` explicite
  sur une ligne est toujours respecté. Appliqué à **synthesizer** et **composer** ;
  imager/avatarizer nomment leurs sorties via le worker de génération.

### Exemples

```text
# Transcriber / Describer / Enhancer / Converter / Reader / Anonymizer (apps média)
-i "https://example.com/clip.mp4" -o "resume_1.txt"
-i ./media/photo.jpg --output_style concise --output_language fr

# Composer (génération) — référence audio = le morceau à reprendre (cover)
-p "upbeat jazz piano with soft drums" --duration 30 -o "intro.wav"
-p "guitar solo over this melody" -r "theme.wav" -o "solo.wav"

# Synthesizer (TTS) — référence = voix de clonage
-p "Bonjour à tous" --voice ma_voix --speed 1.1 -o "intro.wav"

# Avatarizer standalone — audio en entrée + avatar en référence
-i "discours.wav" -r "avatar.png" -o "avatar_1.mp4"
```

## Variante CSV à en-têtes (« tableur »)

Pour construire un batch **depuis Excel / LibreOffice** sans gérer les balises, on
peut fournir un **CSV dont la 1ʳᵉ ligne nomme les colonnes**. Le résultat est
**strictement le même item normalisé** que le format à balises.

```csv
prompt,voice,speed,output
"Bonjour, tout le monde, ça va ?",fr_female,1.1,intro.wav
"Deuxième ligne",default,1.0,suite.wav
```

- **Virgules dans une cellule** : aucun problème — un tableur met automatiquement
  la cellule entre guillemets (`"Bonjour, ça va ?"`) et le parseur (`csv.DictReader`)
  respecte ces guillemets. Les virgules internes ne cassent donc pas les colonnes.
- **En-têtes reconnus** (insensible casse/accents) → champ canonique :
  - `input` / `file` / `fichier` / `url` / `media` / `path` / `chemin` / `entree` / `source` → **input**
  - `prompt` / `text` / `texte` / `description` / `contenu` → **prompt**
  - `reference` / `ref` / `avatar` / `melody` / `melodie` → **reference**
  - `output` / `sortie` / `name` / `nom` / `filename` → **output**
  - **toute autre colonne** (ex. `voice`, `speed`, `language`, `model`, `steps`, `quality`…)
    → **option** `options[nom_colonne]` (cohérent avec `--clé valeur`).
- ⚠️ `voice`/`voix` sont des **options** (preset), pas la référence : pour une voix de
  **clonage**, utiliser la colonne `reference`.
- **Une app SANS ENTRÉE** (`app_registry.entry_form`, `settings_only` ; 2026-12-26, la modélisation de
  personnages) : une ligne est un élément décrit par ses seuls réglages, lue par
  `batch_parsers.settings_batch_parser(schéma)`. Chaque colonne nomme un réglage par son nom ou un autre nom
  du schéma (`line_names` : « âge », « tenue ») ; un seul suffit, et ce nom prime sur l'alias commun
  (« nom » nomme l'élément, pas sa sortie). Une cellule vide garde le réglage du volet ; une colonne de rôle
  (`input`, `prompt`) est dite et laissée de côté. Les balises (`--genre female --age 40`) se lisent aussi. Le
  gabarit (`settings_template_response`) écrit une colonne par réglage et les valeurs qu'une liste accepte.
- Détection : `is_csv_header_batch()` ; parsing : `parse_csv_header_batch()`.
  `is_structured_batch_text()` = CSV à en-têtes **ou** balises ; `parse_unified_batch()`
  et `parse_structured_batch_text()` dispatchent automatiquement.

## Programmer une ligne (`--when`, `--at`) — 2026-09-28

Une ligne peut programmer le lancement de son élément (calendrier, `WAMA_APP_GENERATION_ROUTE
§10.6` 13.7) — deux options, les noms du SCHÉMA de la programmation
(`scheduled_actions.schedule_params`) :

```
-i https://exemple.org/a.jpg --when off_peak          # en heures creuses
-i https://exemple.org/b.jpg --when asap              # dès que possible, hors plages réservées
-i https://exemple.org/c.jpg --at 2026-10-01T22:00    # à cette date (heure de l'instance)
```

```csv
input,at
https://exemple.org/d.jpg,2026-10-01T22:00
```

- `when` ∈ `manual | asap | off_peak` ; `at` seul vaut `manual`. ⚠ Écrire la date **sans espace**
  (`T` entre jour et heure) ou entre guillemets : `--at 2026-10-01 22:00` couperait la valeur.
- Une date dans une **plage réservée** (tests nocturnes) est refusée ; le refus arrive en
  notification DANS WAMA, avec la ligne concernée. Les autres lignes sont programmées.
- ⚠ **Syntaxes 1 et 2 seulement** : le positionnel hérité n'a pas d'options.
- Aucune app n'a de code à écrire : le lien se fait APRÈS la création du lot, par le middleware des
  gestes, qui relit le fichier archivé ligne à ligne. Si l'app a écarté des lignes, rien n'est
  programmé (l'alignement ligne ↔ élément ne serait plus sûr) et c'est notifié.

## Comment sait-on qu'un fichier texte est un LOT ? (règle de décision, 2026-08-22)

C'est LA question qui bloquait, et elle ne se pose que pour le texte : un `.mp4` n'est
jamais un lot. Trois familles d'apps, selon ce qu'un `.txt` déposé peut signifier :

| famille | apps | un `.txt` déposé est |
|---|---|---|
| **A** — sans ambiguïté | anonymizer, enhancer, transcriber, reader, avatarizer | forcément un lot |
| **B** — texte = **contenu** | converter, describer | un document à traiter **ou** un lot |
| **C** — texte = **prompt** | synthesizer, composer, imager | un prompt **ou** un lot de N prompts |

> ✅ 2026-12-16 — « forcément un lot » se décide à la CARD (sa détection au dépôt l'envoie sur
> l'onglet « Fichier de lot »), jamais dans la vue de dépôt : un fichier reçu sur le port de travail
> est un média. La vue de l'anonymizer lisait encore un `.txt`/`.csv`/`.log` reçu là comme une liste
> de chemins (un média par ligne, sans lot) — retirée, le dépôt le refuse désormais
> (`tests_import_contract`, `REMOVAL_LEDGER R303`).
>
> ⏳ **Restes relevés à la revérification du 2026-12-16** (relecteur au contexte neuf, chaque point
> rouvert dans le code) — les FORMATS d'un lot ont une déclaration (`SUPPORTED_BATCH_EXTENSIONS`),
> les LECTEURS de lignes pas encore :
> - **Le lecteur de lignes d'un lot** : l'imager fixe `plain_as='prompt'` (`imager/views.py:341`)
>   là où le Studio le dérive de l'entrée principale (`studio/services/entries.py:194`,
>   `principal_entry`) — deux lecteurs de même nature ; l'avatarizer (`avatarizer/views.py`, lecture
>   du lot), le composer (`composer/utils/batch_parser.py`) et le synthesizer
>   (`synthesizer/utils/batch_parser.py`) gardent le leur. Cible : `parse_batch_lines` avec le
>   `plain_as` dérivé, partout.
> - **Un validateur de champ qui lit le catalogue À L'IMPORT** (`describer/models.py:83`,
>   `synthesizer/models.py:45` : `FileExtensionValidator(allowed_extensions=declared_extensions(…))`)
>   fige la liste dans l'état des migrations — tout changement d'`input_extensions` ou des listes
>   de nature réclame une migration `AlterField` vide (l'imager `0031` en était une). Et
>   `declared_extensions` rend `[]` pour une app sans déclaration, ce qu'un validateur lit comme
>   « tout refuser » quand `accepts_file` accepte tout. Cible : un validateur déconstructible qui
>   lit la déclaration À L'APPEL (aucun n'existe dans `common/`).
> - **Deux natures sous un même nom** : `app_registry.TEXT_EXTENSIONS` porte les formats d'un LOT
>   et juge aussi le fichier de CONTENU du synthesizer (`input_extensions`) — les formats du texte
>   à lire suivent donc ceux d'un lot, non ceux du lecteur de documents (`document_text`) ; et
>   `transcriber/utils/transcript_documents.py` réemploie le nom `TEXT_EXTENSIONS` pour
>   `document_text.SUPPORTED_EXTS`. À départager avant le chantier « le texte en fichier »
>   (`INPUT_MODEL_MATCHING`, bloc du 2026-12-16).
> - **Six lecteurs d'`input_extensions`** à la même normalisation (`accepts_file`,
>   `declared_extensions`, `extensions_by_nature`, `port_accept`, `content_types`,
>   `accepted_formats_note`) : à faire converger sur un seul.
> - **Un contrat testé dans une app** : « tout format de lot par “Envoyer vers” » vit dans
>   `imager/tests.py` ; il rejoint un test générique sur les apps à lot (`AGENTS.md`, « un test est
>   générique par défaut »).

**Règle : on décide par la STRUCTURE, jamais par le sens du texte.** Une ligne est retenue
comme référence si elle est *adressable* — schéma d'URL, extension de fichier en fin de
ligne, ou préfixe de chemin (`/`, `./`, `~/`, `C:\`, UNC). Un fichier n'est une liste que
si **toutes** ses lignes utiles le sont : une seule ligne non adressable suffit à dire
« ce n'est pas une liste », et l'appelant retombe alors sur le traitement en CONTENU.

> **Défaut corrigé le 2026-08-22.** `_parse_media_lines` acceptait TOUTE ligne non vide
> comme un chemin : trois lignes de prose devenaient trois « médias ». Or le front ne
> retombe sur l'upload direct que si le serveur renvoie `count == 0`
> (`batch-import.js:224`, ligne recalée le 2026-10-31) — ce repli ne se déclenchait donc **jamais** pour un fichier
> texte non vide. Conséquence mesurée : déposer un `.txt` sur **converter** ou
> **describer** ouvrait la barre de lot au lieu de créer la card du document à convertir.
> Accessoirement, le `pipe positionnel` rendait 2 items de déchets aux apps média.
> Discriminant : `ligne_est_une_reference()` (`batch_parsers.py`).

Ordre de décision, du plus explicite au plus inféré :
1. **l'intention déclarée** par l'utilisateur (modalité de la card d'entrée) prime — depuis le
   2026-09-29 elle a son geste : l'onglet **« Lot »** de la card v4 (`CARD_DESIGN §11.11`,
   « Adoption v4 »). Un fichier posé là EST un lot, `.pdf`/`.docx` compris, et un fichier qui
   n'en donne aucun élément est SIGNALÉ (`WamaBatchImport.previewFile`) ;
2. sinon la **structure** : balises → CSV/à-en-têtes → liste d'adresses ;
3. sinon c'est du **contenu**.

> ✅ **Précisé le 2026-12-15 (Fabien) : sur la card, le PORT tranche avant la structure.** *« Un .txt
> fourni au synthesizer sur son port work en dépôt de fichier text doit être pris comme un texte, pas
> comme un lot. […] On a fait 2 ports séparés justement pour retirer l'ambiguïté. »* Un fichier qu'un
> port de la card prend est un fichier de ce port, jamais testé comme lot (`wama-import.js`,
> `takenByAPort`) ; la règle 2 ne vaut plus que pour ce qu'aucun port ne prend (un `.txt` posé sur
> l'image de l'imager ou l'audio de l'enhancer — familles A et C sans port texte). Hors card, un
> fichier envoyé arrive dans le domaine dont la card le prend (`app_modes.arrival_domain`), sinon en
> lot (`sent_file_domain`) — l'importeur du synthesizer ne devine plus (`REMOVAL_LEDGER R297`). Les
> familles B et C de la table ci-dessus ne sont donc plus ambiguës : l'onglet « Lot » dit le lot.

## Le séparateur vertical `|` — sa vraie place

Le pipe est le séparateur **historique** de WAMA (cf. l'en-tête de `batch_parsers.py`).
Il existe sous **deux** formes qu'il ne faut pas confondre :

- **avec en-tête** — `prompt|voice|speed|output` : c'est un **CSV à séparateur `|`**,
  strictement équivalent au CSV à virgules. **Déjà reconnu** par `is_csv_header_batch()`
  (vérifié le 2026-08-22) — la spec ne le disait pas.
- **sans en-tête, positionnel** — `nom|prompt|modèle|durée` : c'est le format **originel**,
  conservé pour la compatibilité des fichiers déjà importés dans le **synthesizer**. Il
  n'est compris que par le synthesizer (`batch_parser._parse_pipe_lines` ; corrigé le 2026-12-26 :
  `parse_pipe_batch()`, cité ici, n'avait plus d'appelant : retiré, `REMOVAL_LEDGER R330`), et n'est vu ni par
  `is_structured_batch_text()` ni par les apps média.

> **En-tête requis ?** Non, et il ne doit pas le devenir : le positionnel sans en-tête
> reste accepté pour ne pas invalider les fichiers existants. L'en-tête est ce qui rend un
> fichier **auto-descriptif** et donc portable entre apps — à privilégier pour tout
> nouveau fichier, quel que soit le séparateur (`,` `;` `|` tabulation).

## Les réglages d'une ligne (`--clé valeur`) — une lecture, dix apps (2026-12-04)

Mesuré à la revérification du refus des valeurs illisibles : anonymizer, converter, describer, enhancer
(deux domaines), reader, transcriber et les apps générées TRANSPORTAIENT les options d'une ligne puis les
perdaient ; le composer n'en lisait que deux, le synthesizer deux, l'avatarizer six, l'imager huit avec
ses propres bornes. Une ligne à balises promettait plus que l'app ne faisait, sans un mot.

- **`batch_parsers.line_settings(ligne, schéma)`** : l'option porte le NOM DU RÉGLAGE au schéma de l'app
  (celui de `get_item_detail`), sans casse ni accents, tiret ou souligné ; les en-têtes français restent
  compris (`_OPTION_HEADER_ALIASES`), et les AUTRES noms d'un réglage — les mots des fichiers d'avant
  d'une app (`--voice`, `--tts`, `--cfg`, `--bbox`…) — se DÉCLARENT sur le réglage
  (`Param.line_names`, 2026-12-07 ; ils vivaient dans trois tables d'app, avatarizer, imager et
  synthesizer, que le Studio ne lisait pas). Un nom de réglage prime sur l'autre nom d'un voisin ;
  garde : `tests_batch_line_files` (chaque autre nom déclaré mène à son réglage, toutes apps).
- La ligne POSTE ses réglages par-dessus ceux du lot (`line_post`), et l'élément naît par la cascade
  commune : ce qu'elle tait vient du lot, puis des réglages de l'auteur.
- **Ce qui ne s'applique pas se dit** : une valeur illisible ou un choix inconnu écarte la ligne en
  nommant le réglage, les autres naissent (`born_lines`, porte commune `refuse_unreadable`) ; un nombre
  hors bornes est ramené à la borne et annoncé ; un nom inconnu de l'app est laissé de côté et annoncé
  une fois. Le message survit au rechargement de la page (`batch-import.js`).
- Un modèle inconnu écarte aussi sa ligne (le composer prenait celui du lot à la place).
- **Le Studio lit par le même lecteur** (revérification du 2026-12-06 : il gardait les options brutes,
  sans normaliser les noms ni lire les alias — un fichier accepté par l'app échouait au Studio).
  ✅ **Et avec la même suite depuis le 2026-12-07** (décision de Fabien : « aligner avec ce qui
  existe » ; il refusait le run entier la veille) : un nom inconnu de l'app est laissé de côté et
  dit (`studio/services/entries.element_settings`), à l'aperçu du fichier de lot dans la modale
  (`api_entry_lot`) comme au lancement (`api_run`, outil `run_studio_pipeline` : `warnings`). Une
  programmation de ligne (`--when`, `--at`), qu'une file d'app lit et qu'un run ne lit pas, est
  laissée de côté de même, en le disant. Les VALEURS sont jugées comme dans l'app
  (`judged_line_settings`, revérification du 2026-12-07 : le Studio lançait une ligne à valeur
  illisible, qui échouait en cours de run) : la ligne est écartée avec son motif, dans la même phrase
  que l'app (`batch_parsers.line_set_aside`), et un lot dont aucune ligne ne tient est refusé
  (`NoLineRetained`) — à l'aperçu comme au lancement. L'assistant les voit dès l'ébauche
  (`check_studio_pipeline`, l'enregistrement : `warnings`).
- **Un lot dont aucune ligne ne tient est REFUSÉ** (2026-12-06) : rien n'est créé, et la réponse
  (400) dit le motif de chaque ligne — `batch_parsers.NoLineRetained`, levée par `born_lines` et par
  les cinq apps qui jugent leurs lignes elles-mêmes (avatarizer, composer, converter, imager,
  synthesizer) et le lot généré, rendue par la porte commune des refus
  (`middleware.SettingsRefusedMiddleware`). Avant : six réponses recopiées, deux apps à 200 sans
  rien créer, trois à 400 sans le motif.
- Garde, sur toutes les surfaces qui offrent un lot :
  `tests_batch_line_files.test_a_line_gives_its_settings_to_its_element_in_every_app`.

## Matrice des champs par application

> Les options ci-dessous sont des EXEMPLES : tout réglage du schéma de l'app passe (section précédente).

| App | `-i` input | `-p` prompt | `-r` reference | `-o` output | options usuelles |
|-----|:--:|:--:|:--:|:--:|---|
| anonymizer | **requis** | — | — | opt | (réglages de floutage) |
| converter | **requis** | — | — | opt | `--format`, `--quality` |
| describer | **requis** | opt (guidage) | — | opt | `--output_style`, `--output_language`, `--max_length` |
| enhancer | **requis** | — | — | opt | `--ai_model`, `--denoise`, `--blend_factor` |
| reader | **requis** | — | — | opt | `--backend` |
| transcriber | **requis** | — | — | opt | `--backend`, `--language_mode`, `--hotwords` |
| synthesizer | — | **requis** (texte) | opt (voix clonage) | opt | `--voice`, `--speed`, `--pitch` |
| composer | — | **requis** (prompt) | opt (mélodie) | opt | `--model`, `--duration` |
| imager | — | **requis** (prompt) | opt (image réf) | opt | `--model` |
| avatarizer (pipeline) | — | **requis** (texte) | **requis** (avatar galerie) | opt | `--voice`, `--language`, `--tts`, `--quality`, `--enhancer`, `--bbox` |
| avatarizer (standalone) | **requis** (audio) | — | **requis** (avatar galerie) | opt | `--quality`, `--bbox` |

**Le morceau à reprendre (composer, `-r`)** — *corrigé le 2026-11-06, mesuré : la référence était
lue, imposait `musicgen-melody` PAR SON NOM, puis se PERDAIT (`views.import_batch` ne la joignait
jamais).* Une ligne la reçoit désormais comme la card : un chemin se DÉSIGNE (`designated_cover` →
`media_paths.designate`, gardes comprises), une URL devient la source téléchargée au lancement
(`WAMA_INGEST`), et sa durée PROPOSE celle de la card quand la ligne n'en dit pas (`default_from`).
Le modèle qui la reprend se juge sur le CATALOGUE (`accepts_input`) : une ligne sans `--model` passe
à l'« auto » de sa tâche quand le modèle du lot ne reprend pas un morceau (le tirage retient l'un de
ceux qui le font) ; une ligne qui nomme un modèle qui ne le prend pas est ignorée, avec son motif.
✅ **Le même trou ailleurs, soldé le même jour par une brique COMMUNE** (demande de Fabien) :
l'imager (`-r` → `style_reference`) et le synthesizer (`-r` → `voice_reference`) lisaient la
référence et ne la joignaient pas. Les trois apps passent désormais par `batch_parsers` :
`line_file_ports` (la ligne rangée dans les PORTS de l'app, la règle du Studio — `line_to_ports` —,
la NATURE du fichier choisissant parmi plusieurs ports candidats : le composer a une partition ET un
audio), `line_file_inputs` (un chemin se désigne, une URL va à la source `WAMA_INGEST` du champ ;
tout se juge avant la création) et `attach_line_inputs`. Chaque app déclare le champ de ses ports
(`_LINE_FIELDS`, `COVER_FIELDS`) ; une ligne refusée est écartée avec son motif. L'imager suit le
mode de sa card : image + consigne → `img2img` (`img2vid` au domaine vidéo). **Et l'avatarizer**
(`-i`, l'audio d'un job autonome), trouvé à la revérification : il résolvait le chemin sous
`MEDIA_ROOT` SANS juger le droit de lecture — l'audio d'un autre compte passait — et créait le job
sans audio quand le chemin manquait ; il passe par la même brique (désigné, ligne écartée avec son
motif). ✅ Le lot des apps GÉNÉRÉES (`codegen/views_gen.py`, `batch_create`), qui copiait le chemin
d'une ligne après le seul confinement, désigne sa source par la même brique depuis le 2026-11-07
(`designated_source` : lisible par CE compte, `6653d02ed`) — *constat corrigé le 2026-12-07, le ⏳
était resté.*

## Une ligne rangée dans les PORTS d'un nœud — le Studio (2026-10-20)

Le Studio lit un fichier de lot pour n'importe quelle app (card « Fichier de lot », onglet du
fichier de lot de la card universelle — `STUDIO_VISION.md §Entrées du Studio`) : il range chaque
ligne dans les PORTS du nœud qu'elle alimente, par deux fonctions communes de `batch_parsers` :

- `parse_batch_lines(texte, plain_as)` — les lignes, quelle que soit la famille : structurées
  (balises, CSV à en-têtes) telles quelles ; sinon une ligne utile par élément, lue comme un
  fichier (famille A — le fichier n'est une liste que si TOUTES ses lignes en sont) ou comme une
  consigne (famille B : quand la consigne suffit à créer l'élément, `principal_entry`) ;
- `line_to_ports(ligne, ports)` — la réponse que la card v4 laissait ouverte (« les colonnes
  nomment des RÔLES, pas des ports — à terme des colonnes au nom du port, `-i`/`-r` en alias »,
  `CARD_DESIGN §11.11`) : une colonne ou une option `--<port>` qui porte le NOM d'un port va à ce
  port ; les rôles restent des alias — `-i` au port de travail principal, `-p` au port de consigne,
  `-r` au premier port de référence, à défaut au premier port de travail secondaire (l'avatar de
  l'avatarizer). Les autres options sont des RÉGLAGES de l'élément : un réglage que l'app ne
  connaît pas se refuse au lancement, comme un rôle qu'aucun port ne reçoit — une colonne ne se
  perd pas en silence. `-o` (2026-10-21) nomme le résultat de son élément dans le ZIP du run
  (`ResultArchive.add_elements(…, name=)`) — le NOM, sans dossier, comme chez les apps ; la
  destination n'y est pas plus appliquée qu'ailleurs (`STUDIO_VISION §Entrées du Studio`).

⚠ Les vues de lot des apps gardent chacune leur correspondance (tableau ci-dessus) : aucune ne lit
encore `line_to_ports`.

## Rétrocompatibilité

`is_unified_batch_text(text)` détecte le format à balises (1ʳᵉ ligne utile commençant
par une balise). Sinon, on retombe sur les parseurs **legacy** existants :
- liste d'URLs/chemins (1 par ligne) — apps média ;
- pipe positionnel `nom|prompt|modèle|durée` — composer/synthesizer.

Les deux continuent de fonctionner pendant la transition. À terme, le format à
balises devient le format canonique (~~un CSV à en-têtes pourra être ajouté comme
variante « tableur », produisant le même item normalisé~~ la variante CSV à en-têtes est livrée,
§Variante CSV — `batch_parsers.py:802-859` ; corrigé le 2026-10-31).

## Adoption dans une app (recette)

Dans `batch_create` (ou `batch_preview`) :

```python
from wama.common.utils.batch_parsers import (
    extract_batch_file_text, is_unified_batch_text, parse_unified_batch,
)

text = extract_batch_file_text(tmp_path)
if is_unified_batch_text(text):
    items, warnings = parse_unified_batch(tmp_path)
    # items : [{input, prompt, reference, output, options{}, line_num}, …]
    # → mapper sur le modèle de l'app (valider les champs requis)
else:
    items, warnings = <parseur legacy de l'app>   # liste d'URLs ou pipe positionnel
```

> **État :** ✅ **Câblé partout** (Phase B terminée).
> - **Apps Type A** (anonymizer, converter, describer, enhancer, reader, transcriber) :
>   le câblage est **centralisé** — `parse_media_list_batch()` détecte le format à
>   balises et mappe `-i`→`path` (+ `-o`/`-p`/`--option` transportés). Aucune app
>   à modifier individuellement (règle « zéro duplication »).
> - **imager** : les lignes du mécanisme commun, `parse_batch_lines(…, plain_as='prompt')`
>   depuis le 2026-12-15 (`imager.views._lot_lines` ; avant : `prompt_parser.parse_text_prompts`,
>   le lecteur propre à l'imager, retiré avec sa syntaxe JSON/YAML — `REMOVAL_LEDGER R299`) —
>   `-p`→prompt, les réglages par le schéma (`Param.line_names`, ex-`prompt_parser.LINE_ALIASES`),
>   `-r`→ l'image qui guide, JOINTE depuis le 2026-11-06 — `line_file_inputs`.
> - **synthesizer** : `parse_batch_file()` balise-aware (`-p`→texte, `--voice/--speed`,
>   `-r`→ la voix à cloner, JOINTE depuis le 2026-11-06 — `line_file_inputs`, `--language`).
> - **composer** : `-r` = le morceau à reprendre, JOINT depuis le 2026-11-06 (cf. matrice ci-dessus) ;
>   plus de modèle nommé.
> - **avatarizer** : `parse_unified_batch` natif (pas de legacy) — `-p`→pipeline,
>   `-i`→standalone, `-r`→avatar galerie (requis), `--voice/--language/--tts/--quality/
>   --enhancer/--bbox` ; group-by-nature par mode (pipeline / standalone).
>
> Le legacy (liste d'URLs / pipe positionnel) reste accepté en parallèle.
> **Variante CSV à en-têtes** : ✅ livrée (détection + parsing centralisés ;
> bénéficie à toutes les apps via `parse_unified_batch` / `parse_media_list_batch`).
