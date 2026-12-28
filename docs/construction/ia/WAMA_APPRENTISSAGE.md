# WAMA_APPRENTISSAGE.md — modèles APPRIS, statistiques, et la boucle de simulation

> **Document de référence unique** du domaine « apprentissage » : comment des méthodes ML/DL,
> des analyses statistiques et des modèles comportementaux entrent dans WAMA — et surtout **ce
> qu'il faut déclarer maintenant pour ne pas se fermer la porte**.
>
> ⚠ **Ce n'est PAS un chantier ouvert.** C'est un **cadre**, écrit le 2026-08-25 à la demande de
> Fabien, dont la finalité explicite est : *« je construis d'abord, mais sans bloquer ce genre
> d'idées »*. La seule chose à faire à court terme est la liste du **§3** — des déclarations
> gratuites aujourd'hui, non rattrapables ensuite. **Mise à jour 2026-08-27 : A1 et A5 sont
> LIVRÉES** (le plan d'expérience `axes[]` est entré dans le kind `dataset` le 26/08 —
> `wama/common/manifests/builtin/dataset.py::_validate_axes`) ; **restent A2/A3/A4**.

---

## 0. État MESURÉ (2026-08-25)

| fait | mesure |
|---|---|
| entraînement dans WAMA | **zéro ligne** — `model_manager` ne sait qu'inférer |
| statistiques dans `wama_data` | **zéro** — uniquement des méthodes de traitement (`core/`, `functions/`) |
| MLflow | **rejeté** par `ROADMAP §16.2` sur la prémisse « pas d'entraînement » → ~~**amendée le 2026-08-25**~~ rejet d'INTÉGRATION maintenu, COMPLÉMENTARITÉ ajoutée le 2026-08-25, voir §4 (« Rien à amender ») *(corrigé le 2026-10-31)* |
| `RunOutcome` / `ModelRuntimeStat` | existent, tracent l'**exécution** et l'**inférence** — jamais un entraînement |
| kind `model` | existe, décrit un modèle **pré-entraîné ailleurs** (`platform_ref`, `vram_gb`, backend) — **aucune provenance** |
| la vision le prévoit | `docs/construction/mondes/WAMA_VISION_COMPLET.md` Partie 8 (Data Comprehender, « DeepMind labo », boucle de découverte) — classé **H3** |

---

## 1. Les QUATRE couches — les confondre fait mettre un réseau là où un seuil suffit

Précision de Fabien (2026-08-25) : le ML n'est **pas** demandé pour la détection des traces.

| couche | unité d'analyse | nature | ML ? |
|---|---|---|---|
| **trace** | échantillon | signal dérivé — clignotant, angle volant, enfoncement pédale, SDLP | **NON.** Déterministe. C'est le Calculator + `wama_data/functions/driving/` |
| **motif** | fenêtre | structure récurrente **non étiquetée** dans les traces | **oui — non supervisé** |
| **situation** | fenêtre | **étiquette sémantique** (dépassement, insertion, inconfort…) | **oui — supervisé** |
| **profil** | **participant** | regroupement de conducteurs (moyen, sportif, agressif, lent, mou…), puis croisement avec l'âge et autres covariables | **oui — non supervisé** |

### ⭐ Le corpus d'apprentissage existe déjà — il n'est pas à construire

L'invariant, indépendant de tout protocole : **une segmentation + une table d'indicateurs + une
étiquette**, et le producteur d'étiquettes est le **codage vidéo** (`wama_data/core/coding.py`).
Le livrable chercheur actuel *est* un jeu supervisé.

> ⚠ **Ce que ce document ne dit PAS.** Une lecture antérieure a cité « 12 tables × 26 colonnes »
> (§6.7 de `WAMA_DATA_WORLD.md`) comme si c'était la structure attendue. **Faux — correction de
> Fabien, 2026-08-25** : c'est **une instance**, dans une expérimentation précise, donnée pour
> illustrer le concept. La forme est propre à chaque protocole ; c'est justement pourquoi elle doit
> être **déclarée** et jamais supposée par une fonction d'apprentissage.

### ⚠ Le profil casse l'axe temporel

Le frame de `wama_data` est un référentiel **temporel**. Un profil est un agrégat sur un
**participant**, tous scénarios et toutes sessions confondus. Il faut donc prévoir un **axe
d'agrégation** : `fenêtre → participant → groupe`. C'est le seul élément des quatre couches qui ne
se branche pas sur l'existant sans y avoir pensé.

### ⚠ Ne pas mettre la covariable dans le regroupement

On regroupe sur le **comportement seul**, puis on **décrit** les groupes obtenus par l'âge (ou le
sexe, l'expérience…). L'inverse fabrique des grappes qui confirment ce qu'on y a mis.

---

## 2. LA RÈGLE — WAMA n'entraîne pas ; il DÉCLARE, DÉCLENCHE et RÉINGÈRE

Position de Fabien, antérieure à ce document et **maintenue** : l'entraînement est exclu de WAMA
pour des raisons d'infrastructure et de temps de traitement, et **sans plus-value côté médias** —
finetuner un modèle média ne demande aucune UI, ça se fait en processus à part, éventuellement
appelé depuis WAMA.

L'asymétrie réelle n'est **pas** « le monde Data entraîne, le monde Médias non ». C'est le **statut
de l'artefact** :

| | modèle **média** | modèle **data** |
|---|---|---|
| ce qu'il est | un **outil consommé** (inférence) | un **résultat de recherche** |
| ce qui compte | son identité, sa VRAM, son backend | sa **provenance** — citable, reproductible, diffable |
| qui l'entraîne | dehors, sans UI | dehors aussi (VM/cluster), mais la **déclaration** est dans WAMA |

> **Conséquence** : un seul mécanisme sert les deux. Le modèle média n'utilisera simplement pas les
> champs de provenance. Il n'y a donc **pas de sous-système d'apprentissage à construire** — il y a
> **des champs à ajouter au kind `model`**.

### Où vit quoi (doctrine des MONDES appliquée)

L'apprentissage n'est **pas un domaine métier** : c'est une **nature de fonction**, au même titre
que `Binding.PURE` vs app-bound. Lui créer un monde reviendrait à créer un monde « fonctions
asynchrones ». Répartition :

| quoi | où | pourquoi |
|---|---|---|
| cycle de vie d'apprentissage (provenance, métriques, connecteur MLflow) | **substrat** `wama/common/` | sert les **trois** mondes ; le loger dans Data ferait dépendre le Lab de Data — le défaut corrigé par le déport du 22/08 |
| fonctions d'analyse (motifs, clustering, classifieur de situations, profils, statistiques) | **monde Data** `wama_data/functions/` | leur E/S est le **frame temporel** ; ce sont des `FunctionSpec` ordinaires |
| apps métier consommatrices | **monde Lab** | `cam_analyzer`, un futur `driving_analyzer` |
| composition des chaînes | **Studio** | il n'héberge rien, il assemble |

### Le 4ᵉ mode du Segmenter

Le Segmenter a trois modes (autour d'un event / conditionnelle / états, `§9ter.1`). Le mode
**appris** — « segmente selon ce modèle » — s'y ajoute **sans nouveau concept** : il produit le même
objet, des plages `(start, end)` étiquetées. C'est le meilleur indice que rien de tout ceci
n'appelle un monde à part.

---

## 3. ⭐ CE QU'IL FAUT DÉCLARER MAINTENANT — gratuit aujourd'hui, non rattrapable ensuite

C'est la **seule** section actionnable à court terme.

| # | déclaration | où | pourquoi maintenant |
|---|---|---|---|
| **A1** | ⚠ **RÉVISÉE le 2026-08-25 — voir ci-dessous.** L'unité d'indépendance n'est **pas un champ scalaire** : c'est **un axe de rôle `observation`** dans le plan d'expérience déclaré (`WAMA_DATA_WORLD §13`) — ⚠ **pas `unit`** : le mot est déjà pris par `VISIBILITIES` (OrgUnit) | kind `dataset` | portée par le manifeste, c'est un **fait** que les fonctions lisent ; passée à l'analyse, c'est un paramètre qu'on oublie. Même forme que `isBase` ou la famille d'un flux : **une propriété de la donnée, portée comme donnée** |
| **A2** | **provenance réel / synthétique** + le modèle générateur, **propagée** | kind `dataset` | sans ça la boucle de simulation (§6) empoisonne le corpus en silence. **Jamais déduit d'un nom de fichier** |
| **A3** | bloc `trained_from` : `{dataset, pipeline, metrics, split}` | kind `model` | vide pour les modèles HF ; c'est ce qui fait d'un modèle data un objet scientifique |
| **A4** | régime d'exécution : **exécuté par WAMA** vs **exporté vers un tiers** | kind `model` | le simulateur exécute le modèle, pas WAMA (§6). Ce n'est pas un backend de plus, c'est un contrat d'export |
| **A5** | **axe d'agrégation** `fenêtre → participant → groupe` | modèle temporel `wama_data` | le profil n'est pas un objet temporel (§1) |

### ⚠⚠ A1 et A5 étaient TROP PETITS — corrigé le 2026-08-25

Écrits la veille, A1 (« unité d'indépendance ») et A5 (« axe d'agrégation ») supposaient que la
comparaison **par groupes de population** était un cas particulier tiré d'un exemple. **Faux** :
Fabien a précisé que c'est une pratique **quasi systématique**, au même titre que la comparaison par
scénarios chez un même participant — et que l'**arborescence des dossiers change d'une
expérimentation à l'autre**, y compris hors du domaine automobile (essais mécaniques, flux de
trafic).

> **Conséquence : A1 et A5 sont absorbés par un modèle unique — le PLAN D'EXPÉRIENCE déclaré**
> (`axes[]` : rôles `unit` / `block` / `factor` / `covariate`, relations `contains` / `crosses`).
> Spécifié dans **`WAMA_DATA_WORLD.md §13`**, qui est désormais **la** référence de ce point.
> ✅ **LIVRÉ le 2026-08-26** : `wama/common/manifests/builtin/dataset.py::_validate_axes`
> (aller-retour des coordonnées d'axes prouvé).

Implémenter A1 comme un champ scalaire puis le remplacer par des axes serait à refaire deux fois.
**A2, A3 et A4 sont inchangés.**

### ⚠ Ce qu'il ne faut PAS faire : un nouveau kind de manifeste

`§9quinquies.3` de `WAMA_DATA_WORLD.md` a **déjà tranché** cette question : pas un kind par famille
de capacité. Un entraînement **est** un `pipeline` (des fonctions chaînées) dont la sortie est un
`model`. Pas de kind `experiment`, pas de kind `training`.

De même : **`FunctionSpec` n'a rien à changer.** Les méthodes ML entrent comme fonctions ordinaires
— `cost` porte déjà `vram_gb`/`cpu_bound`, `binding` distingue déjà pur et app-bound (un
entraînement long serait app-bound/Celery). C'est le point important : **le schéma-driven a déjà
prévu la place**, il manque cinq champs, pas une architecture.

---

## 4. Le connecteur MLflow — un point de contact, pas une intégration

**MLflow n'est pas à recréer ni à absorber** (position Fabien, 2026-08-25). C'est un système de
suivi d'entraînement complet et mature ; WAMA n'a aucune raison d'en réimplémenter une part.

### ⚠ Le rejet de `ROADMAP §16.2` TIENT — ce qui manquait, c'est la complémentarité

L'entrée y rejette MLflow : *« ❌ Rejetés […] MLflow (AIModel=registre, **pas d'entraînement**) »*.

> **Précision de Fabien (2026-08-25), et elle est plus juste que ma première lecture** : c'est un
> **rejet d'INTÉGRATION / de RÉUTILISATION dans WAMA**, pas un rejet de **COMPLÉMENTARITÉ**.
> J'avais écrit « la prémisse est fausse, le rejet est amendé » — non : le rejet ne portait pas sur
> ce point. **Rien à amender, quelque chose à ajouter.**

Ce que le rejet dit et qui **tient intégralement** : `AIModel` reste le registre unique de ce que
WAMA sait exécuter, et **MLflow Projects** duplique les manifestes `pipeline` + le chaînage studio.

Ce qu'il ne disait pas, faute d'objet à l'époque : WAMA n'était qu'inférence média, il n'existait
aucun run d'entraînement à tracer. Le monde Data en crée — **hors de WAMA**. La complémentarité
devient donc pertinente là où l'intégration reste refusée.

### La forme exacte du connecteur

| | |
|---|---|
| **MLflow fait** | le suivi d'entraînement — runs, expériences, hyperparamètres, métriques, artefacts |
| **WAMA fait** | le catalogue de ce qu'il sait **exécuter** (`AIModel`) et la **provenance** de ce qu'il publie |
| **le connecteur est** | **unidirectionnel, en un seul point** : un run MLflow terminé → un manifeste `model` avec `trained_from` + `mlflow_run_uri` → `ingest()`. **Une fonction, pas une intégration** |

**Ce que le connecteur ne fait JAMAIS** :
- lire MLflow pour lister les modèles disponibles (c'est `AIModel`) ;
- lancer un entraînement via `mlflow run` (MLflow **Projects** duplique les manifestes `pipeline` et
  le chaînage studio — **rejeté, et ce rejet-là ne bouge pas**) ;
- miroiter le Model Registry de MLflow.

---

## 5. La couche STATISTIQUE — extension bon marché, le coût est ailleurs

Position de Fabien : `wama_data` n'intègre pour l'instant que des méthodes de **traitement** ;
l'analyse statistique est une plus-value ultérieure, *a priori* sans blocage, par ajout de
capacités/bibliothèques. **C'est juste** — un test, une ANOVA, une régression sont des
`FunctionSpec` à ports typés comme les autres.

**Sur les UI** : ne pas reproduire jamovi / JASP / une UI de bibliothèque. La valeur ajoutée de WAMA
est la **card** — un résultat statistique est un objet qui porte ses hypothèses, son *n*, sa taille
d'effet, sa correction. C'est du `to_dict()` métadonnée-driven, donc auto-généré.

**Le coût réel n'est pas le développement, c'est le garde-fou** — et il est déjà écrit dans la
vision (§28, « garde-fous méthodologiques ») :

1. distinction explicite **exploratoire vs confirmatoire** — toute découverte du système est
   étiquetée exploratoire tant qu'elle n'a pas été testée sur données indépendantes ;
2. **correction des comparaisons multiples** et tailles d'effet, pas seulement des p-values ;
3. hypothèse proposée par l'IA **validée par un chercheur** avant tout pipeline confirmatoire ;
4. **journal des analyses lancées, y compris infructueuses**, pour rendre le taux de fausses
   découvertes estimable → ⭐ **`RunOutcome` le fournit presque gratuitement**.

Sans ce cadre, une exploration automatisée est une machine à corrélations fortuites — c'est le seul
endroit où la couche statistique peut coûter cher.

### Y a-t-il quelque chose à FAIRE maintenant ? (question de Fabien, 2026-08-25)

**Une seule chose, et elle n'est pas statistique : les `axes[]`** (`WAMA_DATA_WORLD §13`).

Raison : une fonction statistique **ne peut pas être écrite** sans savoir ce qui est **niché** et ce
qui est **croisé** — comparer des groupes et comparer des scénarios chez un même participant ne sont
pas le même test, à profondeur de dossier identique. Le reste (bibliothèques, cards, garde-fous) se
pose quand la première fonction s'écrira, et **rien ne se ferme d'ici là**.

> Position de Fabien, qui est la bonne : *« on ne réinvente rien, on complète »* — à la différence
> d'une toolbox tierce dont la taxonomie était trop spécialisée pour être élargie sans la refaire.

---

## 6. ⭐ LA BOUCLE DE SIMULATION — le second consommateur (Unreal Engine)

Fait apporté par Fabien le 2026-08-25 : le laboratoire dispose de sa **propre chaîne de simulation
de conduite sous Unreal Engine**. L'extraction de situations, traces, motifs et profils vise aussi à
les **rejouer en simulation à la place d'un conducteur**, pour (a) **évaluer le réalisme** de la
reproduction de comportements et (b) **générer des données** si ce réalisme est confirmé.

Ça change la nature de ce que WAMA produit : un profil n'est plus une description, c'est un
**modèle comportemental exécutable**, et **son consommateur n'est pas WAMA**.

### 6.1 Deux régimes de modèle (→ A4)

| régime | exemple | ce que WAMA fournit |
|---|---|---|
| **exécuté par WAMA** | Whisper, SDXL, un classifieur de situations | un backend, de la VRAM, une inférence |
| **exporté vers un tiers** | un profil conducteur rejoué dans Unreal | un **contrat d'export** : format + ce que le tiers reçoit |

> ✅ **A-Q1 — réponse pressentie (Fabien, 2026-08-25, à CONFIRMER)** : le simulateur reçoit un
> **jeu de paramètres**, pour l'ego comme pour l'auto-pilote. C'est la plus simple des trois
> hypothèses et elle change le chantier : le contrat d'export est un **enregistrement de paramètres
> typé et versionné**, pas un modèle sérialisé — donc **lisible, diffable et citable**, ce qui
> était justement l'exigence de §2 sur le statut de l'artefact.
>
> Contexte favorable : **le simulateur et WAMA sont tous deux développés en interne**, il n'y a donc
> aucune boîte noire à contourner. Le laboratoire dispose en outre d'un **auto-pilote
> méta-cognitif** rattaché à un sujet d'étude — un consommateur réel, pas hypothétique.

> 🔚 **Point d'entrée annoncé** : Fabien fournit **deux jeux de données** — un de l'**ancien**
> simulateur (rétrocompatibilité d'**import** uniquement : développé en interne, désormais remplacé)
> et un du simulateur **actuel**. À traiter avec `WAMA_DATA_WORLD §13.8` — **relever d'abord les
> noms réels de tables et de colonnes**, ne rien concevoir avant.

### 6.2 La boucle se referme, donc elle peut s'empoisonner

```
réel  →  modèle  →  simulation  →  synthétique  →  corpus  →  (modèle)
```

Deux garde-fous, **MÉCANIQUES** et non des intentions (doctrine `§9bis.5`) :

1. **`synthetic: true` + modèle générateur, propagé** (→ A2). Jamais déduit d'un nom de fichier.
2. **Interdiction d'entraîner sur du synthétique produit par le modèle qu'on évalue.** C'est le
   piège d'auto-confirmation ; il doit être une **barrière**, pas une consigne.

### 6.3 Le réalisme se mesure — il ne se regarde pas

« Est-ce que ça ressemble à de la conduite » n'est pas mesurable. Deux critères objectifs :

- **distributionnel** — les traces synthétiques reproduisent-elles la *distribution* des traces
  réelles sur les indicateurs déclarés ;
- **discriminatif** — *un classifieur arrive-t-il à distinguer réel et simulé ?* S'il n'y arrive
  pas, le réalisme est établi objectivement. Standard, bon marché, et conforme à la règle « métrique
  chiffrée, jamais un A/B visuel ».

### 6.4 Le simulateur est un producteur de vérité terrain

Il émet les étiquettes **par construction**. C'est exactement l'argument déjà retenu pour GNM dans
`ROADMAP §Études` (« stimuli expérimentaux contrôlés — labels connus par construction,
reproductibilité by design »). Même créneau, même justification, et ça renforce le **Recorder**
(`WAMA_DATA_WORLD §7`) : Unreal devrait y figurer comme source, à côté de LSL / RTMaps / ROS.

---

## 7. Complémentarité avec l'appui IA de l'établissement

> ⚠ **Règle de consignation (Fabien, 2026-08-25)** : ne **jamais** citer nommément personnes,
> services ou supports internes dans les documents du dépôt. On décrit **l'offre**, jamais ses
> auteurs. Le support source reste hors dépôt (`claude/`, ignoré par git).

Support de présentation lu en 2026-08 : une offre d'appui à l'intégration du machine learning dans
les projets de recherche, émanant d'un service central de l'établissement (41 pages, 2025).

**Ce n'est pas une offre d'expertise métier en ML : c'est une offre MLOps** (outillage et pratiques
du cycle de vie). Plan : Data (qualité) → ML (entraînement) → Dev (pratiques) → MLflow → poste de
travail (VM + forge institutionnelle + IDE distant).

| apport de l'offre | équivalent WAMA | recouvrement |
|---|---|---|
| qualité des données (sélection de caractéristiques, déséquilibre de classes, mise à l'échelle, aberrantes/manquantes) | Calculator + Explorer + Visualizer — ~~**Calculator non implémenté**~~ **Calculator écrit** (moteur `wama_data/core/calculation.py`, 49 tests — sans UI ni corpus réel, `WAMA_DATA_WORLD §9quater.6` ; corrigé le 2026-10-31) | **moyen** — même geste, une UI contre un notebook |
| entraînement (gradient, learning rate, early stopping, Optuna/Hyperopt, sur/sous-apprentissage) | **rien** | **nul — c'est le trou** |
| MLflow **Tracking** | `RunOutcome`, `ModelRuntimeStat` (exécution/inférence, pas entraînement) | **faible, complémentaire** → §4 |
| MLflow **Models** + **Registry** | `AIModel`, `model_manager`, kind `model`, `select_model()` | **fort — danger de duplication** |
| MLflow **Projects** (Docker/conda + CLI) | manifestes `pipeline`, chaînage studio à ports typés | **fort — à ne PAS adopter** |
| pratiques dev (gitflow, venv, tests, lint, RGPD/licences) | 1029 tests (relevé 27/08), conformité mesurée sur 82 critères (relevé 26/08), tests nocturnes, `LICENSING.md`, audit secrets + vulnérabilités | **fort — WAMA est en avance** |
| **VM + GPU institutionnel, forge institutionnelle** | une RTX 4090 (crashs hôte **résolus** le 2026-09-28 — alimentation remplacée — mais un poste unique) | **nul — et c'est l'apport le plus concret** |

### Ce qu'il faut demander (et pas « faites-nous du ML »)

1. **une VM GPU pour l'entraînement** — calcul long, non interactif, sans UI : exactement ce qu'il
   faut sortir de cette machine (règle en vigueur : **jamais de charge GPU nocturne ici**) ;
2. **un serveur MLflow institutionnel**, ou l'accord d'en héberger un ;
3. **une relecture méthodologique de la validation** — c'est là que leur valeur est la plus haute,
   bien plus que sur l'outillage.

---

## 8. Pistes méthodologiques — naturalistique & SHS (à creuser PLUS TARD)

> Fabien, 2026-08-25 : *« j'aimerais qu'on creuse ça plus tard quand wama_data sera avancé »*.
> Consigné pour ne pas être reperdu, **pas** pour être ouvert.

- **Deux régimes selon le volume.** Sur des indicateurs agrégés (quelques centaines de lignes) :
  arbres, gradient boosting, forêts — **aucun deep learning n'a de sens**, le sur-apprentissage est
  garanti. Sur les séries brutes multi-cadence (≈88 Go par étude) : encodeur temporel (TCN, 1D-CNN,
  transformer temporel), et là le volume devient l'atout.
- **Prior art à lire avant d'écrire.** Segmentation bayésienne non paramétrique en *driving
  primitives* (HDP-HSMM — découvre les segments **et** leur nombre, sans étiquettes) ; **matrix
  profile** pour la découverte de motifs récurrents (bon marché, déterministe, interprétable) ;
  **SHRP2** comme corpus de référence de la communauté naturalistique.
- **Interprétabilité avant performance (contrainte SHS).** Un modèle qui *prédit* une situation ne
  l'*explique* pas. Privilégier les structures lisibles (arbres, gradient boosting + attribution,
  motifs symboliques) ; réserver le deep à l'apprentissage de **représentation**, dont on ré-extrait
  ensuite des groupes interprétables.
- **Validation** : découpage **par unité d'indépendance** (→ A1), jamais par ligne ; et deux fenêtres
  recouvrant le même instant ne tombent jamais dans deux splits différents.

### La finalité, dans les mots de Fabien

> *« De nombreux datasets sont exploités spécifiquement dans des projets, sur des spectres d'analyse
> réduits relativement à la quantité et à la richesse de ces données. Analyser l'ensemble à la main
> pour en extraire une connaissance plus généraliste serait impossible sans une approche
> automatisée, qui est la raison d'être de WAMA. »*

C'est le **« DeepMind labo » low cost** — déjà nommé par la vision (`docs/construction/mondes/WAMA_VISION_COMPLET.md`
§8.6, boucle de découverte) et classé H3. Et c'est la raison d'être du schéma-driven : que WAMA ne
se retrouve pas limité par des capacités qu'il ne pourrait plus ingérer dans les mondes existants.

---

## 8bis. Les JEUX D'ENTRAÎNEMENT du labo — inventaire mesuré et proposition (2026-10-10) 🔄 *(point 4 fait pour les visages — statut corrigé le 2026-10-31)*

> Demande de Fabien : *« investiguer tous les datasets que j'ai déjà récupérés pour de futurs
> entraînements […] il faudra peut-être revoir l'arborescence et l'organisation […] on pourra
> le consigner même si on ne l'attaque pas encore »*. **Rien n'a été déplacé ni modifié** :
> inventaire en lecture seule du dossier `DATASETS` du partage réseau du labo.

**Ce qu'il contient (mesuré)** : ≈ 255 Go, 2,74 M fichiers. Visages ≈ 242 Go (VGGFace2-HQ 178 Go,
DigiFace-1M 23 Go, CelebA 22 Go en archives non extraites, **WIDER FACE complet et officiel**
3,5 Go, FDDB, UFDD non extrait, une douzaine d'exports Roboflow et trois fusions maison) ; plaques
0,8 Go (Roboflow « License Plate Recognition v11 » : 7 057 / 2 048 / 1 020 images annotées, plus
des jeux plus petits, deux en Pascal VOC) ; émotions 10,8 Go (CK/CK+, JAFFE, KDEF, PICS…) ;
coco128 ; des scripts de conversion. La liste de téléchargement de SA-1B (liens expirés), sans
image.

**Ce qui rend le dossier difficile à réutiliser (constats, détail au rapport de session)** :
rangé par USAGE et non par SOURCE (les jeux officiels sous `~Autres`) ; dérivés et fusions SANS
trace de provenance ; étiquettes renumérotées à la main sans mise à jour de `data.yaml` (les
copies `_CarLP_` : la classe `vehicle` s'y confond désormais avec les plaques) ; formats
hétérogènes ; splits de validation absents pour plusieurs jeux ; licences souvent introuvables
(CelebA et UFDD sont NON COMMERCIAUX) ; archives ET extractions côte à côte (≈ 96 Go de trop pour
VGGFace2) ; noms avec `&`, `~`, statuts (`_OK`, `_NOK`, ` - Copie`).

**Proposition — dans la règle du §2 (WAMA déclare, déclenche, réingère)** :
1. **Trois étages, jamais mélangés** : `sources/<jeu>/<version>/` IMMUABLES (tel que publié, avec
   sa licence et sa provenance) ; `derived/<nom>/` PRODUITS par une recette rejouable (script et
   commit, sources et versions, table de classes, splits) — jamais retouchés à la main ;
   `archives/` une seule fois, l'extraction vérifiée remplaçant le doublon.
2. **Un manifeste `dataset` par jeu** (le kind existe, `WAMA_MANIFEST_SPEC`) : identité, licence
   (obligatoire — `non commercial` filtré pour tout livrable), tâche, classes, splits, comptes,
   format, provenance. C'est lui que la DATATHÈQUE (décision du 2026-10-10, `WAMA_DATA_WORLD`
   point G) listera sous « mes données » — le dossier reste où il est, WAMA le désigne.
3. **Les annotations natives sont la vérité** (txt WIDER, VOC, COCO) ; les exports YOLO/COCO sont
   des DÉRIVÉS régénérables, pas des copies éditées.
4. **Des jeux d'ÉVALUATION figés, branchés sur le banc** (`bench --task detect-recall`, qui ne
   sait aujourd'hui mesurer que par contenant) : WIDER FACE val (3 226 images, 39 708 visages,
   sous-ensembles easy/medium/hard officiels) pour les visages ; la validation de « License Plate
   Recognition v11 » (2 048 images) pour les plaques — des boîtes vraies, donc un rappel ET une
   précision, à côté du banc par contenant des caméras de véhicule.
   ✅ *Fait pour les visages le 2026-10-10* (`bae0f1c8`) : `bench --task detect-boxes --benchmark
   faces_wider_val_v1` — rappel ET précision sur les vraies boîtes (`bench._bench_boxes`,
   `bench.py:552`), 19 détecteurs mesurés le 2026-10-11 (`WAMA_QUALITE §5` ⑥). Plaques (LPR v11
   val) ⏳. *(Ajouté le 2026-10-31.)* → 🔄 *2026-11-26* : la référence est posée
   (`benchmarks/plates_lpr_v11_val_v1`, format YOLO lu par `dataset_formats.read_yolo`, le jeu
   laissé où il est) ; sa première mesure reste à faire (`ROADMAP §17quater` étape 2b).
   ↳ *(relevé du 2026-12-26 : mesuré le 26/11 (`bb56b0fb3`, 8 détecteurs, 500 images) ; réserve, les
   cinq `license-plate-finetune` ont vu ce jeu à l'entraînement.)*
5. Nommage : anglais, minuscules, sans `&` ni `~` ; l'état d'un jeu (validé, rejeté) vit dans son
   manifeste, pas dans son nom.

⚠ Ordre proposé : (4) d'abord — c'est ce qui sert dès maintenant l'anonymizer (WIDER val) ; (2)
au fil de l'eau, jeu par jeu ; (1) et le ménage (archives, doublons) en une passe décidée par
Fabien, le partage étant aussi le sien hors WAMA.

✅ **Décidé le 2026-10-10 (Fabien)** : il regroupe d'abord dans ce dossier les jeux dispersés
ailleurs, puis demandera la RÉORGANISATION complète selon cette proposition. **D'ici là, le
déplacement est prévu** — trois règles, pour qu'il ne casse rien :
- **aucun chemin absolu du partage dans WAMA** : une seule racine déclarée (~~`DATASETS_ROOT`,
  posée dans `settings.py` le jour où un jeu y est branché — rien ne la lit aujourd'hui~~ —
  *corrigé le 2026-10-31 : `<partage>/DATASETS`, résolue par
  `mirror_sync.resolve_remote_root('DATASETS', 'WAMA_DATASETS_ROOT')` (`mirror_sync.py:96`,
  surcharge par l'environnement, rien dans `settings.py`) et lue par le banc
  (`bench.benchmark_reference`, `bench.py:478-484` — renvoi remesuré le 2026-11-29) depuis le 2026-10-10, `bae0f1c8`*), et des
  chemins RELATIFS à elle dans les manifestes `dataset` et les références de banc ; un jeu
  désigné par son identité (nom + version), jamais par son emplacement ;
- **la réorganisation se fait en deux temps** : un PLAN écrit (inventaire avec empreintes,
  table ancien → nouveau chemin, doublons et archives repérés), relu par Fabien, PUIS
  l'exécution, qui vérifie chaque empreinte après déplacement et garde la table de
  correspondance à la racine (`MOVES.csv`) — aucune suppression sans son accord, doublons
  compris ;
- **les scripts maison qui écrivent un chemin en dur** (`utils/`, ex. la normalisation des
  classes qui pointe un ancien disque) sont recensés dans le plan et réécrits contre la racine.

✅ **Et les SOURCES des jeux entrent au registre des sources externes** (Fabien, 2026-10-10 :
*« on pourra aussi ajouter les sources de datasets dans sources »*) — la page `/common/sources/`,
famille **« Corpus de données »** (`external_sources.KINDS['corpus']`, déjà ouverte pour Mozilla
Data Collective). Une ligne par source d'où viennent les jeux du labo : Hugging Face Datasets,
Roboflow Universe, Kaggle, Zenodo, data.gouv.fr, et les sites officiels des jeux de référence
(WIDER FACE, CelebA…) — avec la clé d'API de chacun quand elle en demande une (règle des clés
personnelles). Deux usages, une déclaration : la PROVENANCE du manifeste `dataset` cite la clé de
sa source (fini les jeux « Kaggle, identification probable ») ; la DATATHÈQUE y cherche des jeux
ouverts comme la médiathèque cherche dans les sources `media` du même registre. Rien n'est
déclaré tant qu'aucun lecteur ne s'en sert — les lignes entrent avec le premier.

### 8ter. Cartographie du 2026-11-28 et PLAN de réorganisation — validé et exécuté en partie (2026-12-01)

> Fabien, 2026-11-27 : *« On range toujours les datasets sur le serveur partagé du labo. Il faut
> sûrement mettre de l'ordre dans le dossier […] pour aller avec le système d'évaluation complet de
> WAMA. Il faut cartographier ce qui est dans le dossier pour le réorganiser proprement. J'ai aussi
> d'autres datasets locaux à ajouter […] je le ferai après remaniement de l'arborescence. »* C'est le
> « PLAN écrit » du §8bis (deuxième règle). Inventaire en LECTURE SEULE de `<partage>/DATASETS`
> (`resolve_remote_root('DATASETS')`, montage WSL) : chaque fichier (nom, taille), chaque dossier
> (comptes, extensions, fichiers de licence et README, marqueurs YOLO / VOC / COCO / Roboflow,
> signature noms + tailles pour repérer les copies) ; licences lues dans les `README.dataset.txt`,
> `README.roboflow.txt`, `data.yaml` et README officiels. 16 h de lecture du partage.

**Mesuré.** 2 737 127 fichiers, 121 595 dossiers, **255,4 Go** (inchangé depuis le 10/10 : rien n'a
été ajouté). Le début de rangement du 10/10 est en place et sain : `README.md`, `MOVES.csv` (une
ligne : WIDER FACE), `sources/wider_face/v1`, `sources/div2k/v1`, `archives/DIV2K_valid_HR.zip`,
`benchmarks/` (trois références), `derived/` vide.

| emplacement actuel | contenu | Go | licence trouvée |
|---|---|---|---|
| `FACES/~Autres/VGGface2` | VGGFace2-HQ extrait (1 160 250 JPEG, 89,1 Go) ET son archive en plusieurs parties (`VGGface2_HQ.zip` + `.z01`…, 89,1 Go) + un `.torrent` | 178,3 | aucune dans le dossier |
| `FACES/~Autres/Microsoft_DigiFace1M` | 1 219 995 PNG, synthétique | 23,1 | aucune dans le dossier |
| `FACES/~Autres/CelebA` | ARCHIVES seulement (15 dossiers de parties, rien d'extrait) | 21,7 | **non commerciale** (README) |
| `FACES/~Autres/FDDB` | extrait (28 204 JPEG) + `originalPics.tar` | 1,1 | aucune |
| `FACES/~Autres/Kaggle_Human_Faces` | 7 219 images | 1,8 | aucune |
| `FACES/~Autres/UFDD-…zip` | archive non extraite | 0,6 | **non commerciale** (relevé du 10/10) |
| `FACES/FACE_DETECTION/` | 9 exports Roboflow, TOUS suffixés par le labo (`_Face_640px`, `_Multi-px`, `_FakeFace_416px`), + WIDER FACE converti en YOLO **en deux copies identiques** (`…_Multi-px` et `…_adapt`, 2,57 Go chacune, noms et tailles égaux) | 5,6 | CC BY 4.0 (Roboflow) |
| `FACES/FACES_MERGED_OK`, `_NOK`, `_OK - Copie` | fusions Roboflow (`README.dataset.combination.txt`) ; la « Copie » est INCOMPLÈTE (6 142 images, 148 étiquettes) | 6,0 | CC BY 4.0 |
| `FACES/~Archives` | « Face Recognition Dataset » v1 (13 célébrités) ; `face_detcetion` v3, qui est en fait un jeu de **violence** (10 classes : arme, personne…) | 0,6 | CC BY 4.0 |
| `FACES&PLATES/` | trois fusions visages + plaques (`_test`, `_test_new`, `_test_NOK`) | 0,8 | CC BY 4.0 |
| `CAR_LICENCE_PLATES/License Plate Recognition.v11i.yolov11` | l'original Roboflow v11 (7 057 / 2 048 / 1 020), référence du banc des plaques | 0,5 | CC BY 4.0 |
| `CAR_LICENCE_PLATES/~Archives` | 4 jeux Roboflow, CHACUN en original ET en copie `_CarLP_` (classes renumérotées à la main) | 0,1 | CC BY 4.0 ×2, CC BY 2.0, domaine public |
| `CAR_LICENCE_PLATES/~Autres` | Kaggle « Car License Plate Detection », « License Plate Annotated Image Dataset » (Pascal VOC) | 0,2 | aucune |
| `EMOTION_RECOGNITION/datasets/` | ~20 jeux de visages expressifs (CK, CK+, KDEF, JAFFE, BioID, Yale, AT&T, Essex, Aberdeen, Stirling, Utrecht, Nottingham, Iranian, HUMAINE…), extraits ET en archives dans `ZIPS/` ; `categories/` : une arborescence d'émotions ~~VIDE~~ (elle ne l'est pas : `categories.txt`, une `.ppt`) — ✅ rangé le 2026-12-04 | 10,8 | recherche / **non commerciale** (CK, JAFFE) ; le reste introuvable |
| `coco128` | 128 images COCO, format YOLO (Ultralytics) | 0,01 | `LICENSE` d'Ultralytics |
| `utils/` | deux recettes : WIDER → YOLO (dépôt git) ; uniformisation des classes, chemin en dur vers un ancien disque `D:\LESCOT\…` | — | — |
| racine | un `.txt` de 241 Ko au nom illisible (liens de téléchargement de SA-1B, expirés — relevé du 10/10) | — | — |

**Ce que la mesure dit de plus que le 10/10.** Copies exactes : **2,66 Go** (WIDER-YOLO en double,
paires `_CarLP_`, splits `valid`/`test` d'un même export Roboflow recopiés dans quatre et cinq
fusions). Archive à côté de son extraction : **≈ 93 Go**, dont 89 Go pour VGGFace2, puis CK (deux
archives, `.tgz` et `.tar`, à côté de l'extraction), KDEF, FDDB, BioID, CroppedYale, Essex. Aucun jeu
rangé par source hors de `sources/`. Les exports Roboflow suffixés par le labo n'ont plus leur
original sur le partage (sauf les quatre de plaques) : ce sont des DÉRIVÉS dont la source se
re-télécharge (adresse dans leur `README.dataset.txt`).

**Arborescence cible** — celle du §8bis et du `README.md` du partage, plus deux dossiers :
```
DATASETS/
  README.md, MOVES.csv
  sources/<jeu>/<version>/      tel que publié + LICENSE/README d'origine — jamais modifié
  derived/<nom>/                produit par une recette ; son README dit recette, sources, classes, splits
  archives/<jeu>/<version>/     les archives d'origine, une seule fois
  benchmarks/<nom>/             reference.json, chemins relatifs vers sources/ (ou derived/)
  recipes/<nom>/                les scripts qui produisent derived/ (ex-utils/), chemins RELATIFS à la racine
  incoming/                     zone de DÉPÔT : un jeu y arrive, puis se range (manifeste + MOVES.csv)
```
Le nom d'un jeu est son identité de publication en minuscules (`license_plate_recognition_rxg4e`,
le projet Roboflow ; `vggface2_hq`, `celeba`) ; sa version, celle de la publication (`v11`) ou la
date de téléchargement quand il n'en a pas. Ni l'usage (visages, plaques, émotions), ni l'état
(`_OK`, `_NOK`) ne font un dossier : ce sont des champs du manifeste `dataset` (tâche, classes,
catégorie, statut), qui sert le système de mesure (`WAMA_QUALITE §10.11` : une mesure nomme sa
population, le jeu de test reste un manifeste `dataset`). Les corpus à venir — audio, musique
(BabySlakh, Mutopia, PDMX), parole — entrent par la même porte : `sources/<jeu>/<version>/`.

**Table ancien → nouveau** (au dossier ; l'exécution vérifie fichier par fichier) :

| ancien | nouveau |
|---|---|
| `CAR_LICENCE_PLATES/License Plate Recognition.v11i.yolov11` | `sources/license_plate_recognition_rxg4e/v11` — ⚠ `benchmarks/plates_lpr_v11_val_v1/reference.json` suit dans le même geste |
| `CAR_LICENCE_PLATES/~Archives/<4 originaux>` | `sources/license_plates_f8vsn/v3`, `sources/lisence_plate_b73ux/v3`, `sources/carplate_xuk6s/v1`, `sources/car_license_plate/v1` |
| `CAR_LICENCE_PLATES/~Archives/*_CarLP_*` | `derived/<jeu>_carlp/` (classes renumérotées : à décrire, ou à supprimer — décision 4) |
| `CAR_LICENCE_PLATES/~Autres/<2 jeux VOC>` | `sources/kaggle_car_license_plate_detection/<date>`, `sources/license_plate_annotated_image_dataset/<date>` |
| `FACES/~Autres/VGGface2/VGGface2_HQ` | `sources/vggface2_hq/v1` ; ses parties d'archive → `archives/vggface2_hq/v1` (décision 2) |
| `FACES/~Autres/Microsoft_DigiFace1M` | `sources/digiface_1m/v1` |
| `FACES/~Autres/CelebA` | `archives/celeba/v1` (rien d'extrait) |
| `FACES/~Autres/FDDB` | `sources/fddb/v1` + `archives/fddb/v1/originalPics.tar` |
| `FACES/~Autres/Kaggle_Human_Faces` | `sources/kaggle_human_faces/<date>` |
| `FACES/~Autres/UFDD-…zip` | `archives/ufdd/v1` |
| `FACES/FACE_DETECTION/<9 exports suffixés>` | `derived/<projet roboflow>_<suffixe>/` (source re-téléchargeable : son URL au README) |
| `FACES/FACE_DETECTION/WIDER FACE for YOLO training_Face_Multi-px` | `derived/wider_face_yolo/` (recette `recipes/widerface_to_yolo`) ; la copie `_adapt` est identique (décision 3) |
| `FACES/FACES_MERGED_OK`, `_NOK`, `FACES&PLATES/*` | `derived/faces_merged/`, `derived/faces_merged_rejected/`, `derived/faces_plates_*` — l'état dans le manifeste ; `FACES_MERGED_OK - Copie`, incomplète (décision 3) |
| `FACES/~Archives/Face Recognition Dataset.v1i.yolov8` | `sources/face_recognition_dataset_kuixc/v1` |
| `FACES/~Archives/face_detcetion.v3i.yolov8_640px` | `derived/violence_detection_640px/` (mal nommé : c'est un jeu de violence) |
| ✅ (2026-12-04, sous les noms donnés plus bas) `EMOTION_RECOGNITION/datasets/<jeu>` extrait | `sources/<jeu>/v1` (`ck`, `ck_plus`, `kdef`, `jaffe`, `bioid`, `cropped_yale`, `att_faces`, `essex_faces`, `aberdeen`, `stirling`, `utrecht`, `nottingham`, `iranian`, `humaine`…) ; `ZIPS/*` → `archives/<jeu>/v1` ; `ExtendedYaleB.tar.bz2` (non extrait) → `archives/extended_yale_b/v1` |
| `EMOTION_RECOGNITION/categories/` (~~vide~~) | ✅ `recipes/emotion_categories` (2026-12-04 : la liste d'émotions du labo, pas un dossier vide) |
| `coco128` | `sources/coco128/2017` |
| `utils/WiderFace_to_YOLO`, `utils/Dataset_classes_uniformisation` | `recipes/widerface_to_yolo`, `recipes/classes_uniformisation` (son chemin en dur réécrit contre la racine) |
| `.txt` de la racine (liens SA-1B expirés) | ✅ `incoming/a_decider/` (2026-12-04), Fabien le garde ou le supprime |
| `FACES/`, `FACES&PLATES/`, `CAR_LICENCE_PLATES/`, `EMOTION_RECOGNITION/`, `utils/` | retirés une fois VIDES |

**Côté WAMA, dans le même chantier** (la route universelle des corpus, déjà décidée) : un manifeste
`dataset` par jeu de `sources/` et de `derived/`, sur le patron des quatre déjà écrits
(`manifests/datasets/fleurs-cs.json` : licence, origine de la licence et splits dans
`body.source`, l'unité d'observation en `axes`) — chemin RELATIF à la racine, licence obligatoire
(non commerciale : CelebA, UFDD, CK, JAFFE ; introuvable : à dire), tâche, classes, comptes,
provenance (clé de la source au registre `external_sources`, famille `corpus`,
`external_sources.py:252` : Roboflow Universe, Kaggle, les sites officiels). Ce que le kind n'avait PAS
encore, mesuré le 2026-11-29 — ✅ comblé le 2026-12-04 (§8quater) :
- aucun type de source pour un dossier du partage dans `DATASET_SOURCES` → ✅ `share` ;
- le FORMAT d'annotation a déjà son vocabulaire, celui que lit le banc : `dataset_formats.READERS`
  (`dataset_formats.py:96` : `wider_face`, `yolo`), validé par `bench.read_boxes_reference`
  (`bench.py:499-500`) — le manifeste le cite, il n'en écrit pas un second ; Pascal VOC (deux jeux
  de plaques) et COCO n'ont pas de lecteur, il s'ajoute à `READERS` avec le premier banc qui les lit ;
- un jeu d'images déclare son unité d'observation (`axes`) et ses boîtes (`detections`, de la
  taxonomie `data_types`) : le kind exige l'un des deux (`dataset.py:205-206`), et aucun type
  « image » n'existe — l'image est une nature de média, pas un type de donnée → ✅ `subjects` suffit.

Les références de banc désignent aujourd'hui leur jeu par un CHEMIN relatif à leur fichier
(`bench.read_boxes_reference`, `bench.py:495-498`), pas par son identité : relu sur le partage, celles
de WIDER FACE et de DIV2K pointent déjà vers `sources/` ; seule celle des plaques
(`../../CAR_LICENCE_PLATES/License Plate Recognition.v11i.yolov11/valid/…`) change.

**Exécution, une fois le plan validé** : par le patron du déplacement de WIDER FACE (10/10) —
renommage sur le même partage, liste chemin + taille identique avant/après, MD5 des annotations,
une ligne `MOVES.csv` par dossier ; références de banc relues et banc rejoué sur les trois ; AUCUNE
suppression sans l'accord de Fabien, doublons compris.

✅ **Premiers jeux entrés DIRECTEMENT à leur place cible (2026-12-01)** — Fabien : « ok pour les
datasets […] on les télécharge bien dans le dossier des datasets », sans attendre la réorganisation
(un jeu neuf rangé selon la cible n'aura jamais à être déplacé). Patron suivi pour tout ajout :
l'archive UNE fois sous `archives/<jeu>/<version>/`, le jeu tel que publié sous
`sources/<jeu>/<version>/` (empreinte publiée vérifiée AVANT extraction), sa provenance dans
`sources/<jeu>/<version>/README.wama.md` (origine, date, empreinte, licence citée mot pour mot et
son adresse), la référence de banc sous `benchmarks/<nom>/reference.json` en chemins relatifs. Jeu
entré : **DIODE v1 val** (profondeur laser, MIT ; `benchmarks/depth_diode_val_v1`, banc
`bench --task depth-metric`, `ROADMAP §17quater`). Le zip des listes de DIODE porte un dossier
`__MACOSX` : gardé tel que publié (aucune suppression sans accord). ✅ **KITTI** (sélection de
validation de la profondeur, CC BY-NC-SA 3.0, usage académique seulement, derrière un compte) : déposé
par Fabien le 2026-12-02 sous `archives/kitti_depth_selection/v1/`, sa seule partie à vérité extraite
sous `sources/kitti_depth_selection/v1/`, banc `benchmarks/depth_kitti_val_v1` (résultats :
`ROADMAP §17quater`). ✅ **DDAD** (conduite, lidar longue portée, CC BY-NC-SA 4.0 ; recueil d'évaluation de
MoGe, 0,6 Go, sans compte, empreinte publiée vérifiée) : `archives/` et `sources/ddad_monocular_geometry/v1/`,
banc `benchmarks/depth_ddad_val_v1` (2026-12-03). ✅ Leurs manifestes `dataset` sont écrits (2026-12-04, §8quater).
✅ **fr-bench-pdf2md** (2026-12-05, demande de Fabien : un banc pour le Reader) — pages françaises
difficiles avec leurs tests (olmOCR-bench), dépôt Hugging Face SANS archive : recopié tel que publié
sous `sources/fr_bench_pdf2md/7f1f8e78/` (révision épinglée), chacun des 2167 fichiers vérifié AVANT
la copie contre l'empreinte que le Hub publie (SHA-256 des fichiers LFS, SHA-1 de blob git des
autres) ; licence `MIT AND non-commercial` (la fiche dit MIT, ses pages de Gallica restent sous les
conditions de la BnF, citées au README.wama.md) ; bancs `benchmarks/ocr_fr_bench_pdf2md_v1` (721
pages) et `…_handwritten_v1` (77 pages : manuscrits et formulaires, sous-partie DÉCLARÉE par
`groups` dans la référence), protocole `bench --task ocr` ; manifeste `manifests/datasets/fr_bench_pdf2md.json`.
Deux vocabulaires ont gagné leur premier jeu : le sujet `document` et le format `olmocr_tests`.
✅ **Le patron devient un GESTE de WAMA (2026-12-20)** — Fabien : *« On fait tout par la route, on
éprouve la route, on la corrige si besoin »*. Jusqu'ici, chaque jeu ci-dessus était entré par un
script de session qui rejouait le patron. Il vit désormais une fois, dans `datasets.acquire`
(commande `manage.py acquire_dataset <clé> [--apply] [--user <compte>]`). Le geste ne lit que le
MANIFESTE : l'origine (`body.source.origin`, un dépôt du Hub), la révision FIGÉE (`version`, un
commit de 40 caractères — une branche est refusée), la place (`ref`, sous `sources/`). Sans
`--apply`, il dit le plan. Avec, le jeu arrive dans `incoming/`, fichier par fichier, avec le jeton
de la personne qui lance (`api_keys.download_token`). Chaque fichier est confronté à l'empreinte
que le Hub publie, par le contrôle des installations de modèles (`model_installer.
published_mismatches`, extrait de `verify_hf_snapshot`). Le jeu n'est rangé sous `sources/`
qu'entier et vérifié, par un renommage sur le même partage, avec sa fiche `README.wama.md` écrite
depuis le manifeste. Le geste rend l'empreinte de la liste, à recopier dans la fiche et que
`check_datasets --fingerprint` recompte. Une place déjà prise n'est jamais réécrite.
⚠ **Ce que l'épreuve a corrigé** : `snapshot_download` AVALE le 429 du Hub. Au 172ᵉ fichier de
FLORES+ sur 528, il a rendu en silence le dossier à moitié rempli (« Returning existing
local_dir… »), et aucune reprise ne pouvait le voir. Le geste tire donc fichier par fichier,
comme `asr_eval_corpus`, avec les attentes longues communes (`network_retry.RATE_LIMIT_WAITS_S`,
60 → 240 s). Le contrôle de complétude, qui avait refusé de ranger le dépôt partiel, reste.
Gardé par `tests_datasets_registry.AcquireTest` (contre-épreuves rouges : empreinte, reprise,
attentes longues, révision figée, place prise). ⏳ Une origine hors du Hub (Zenodo, site d'un
jeu, archive) : le geste la refuse en le disant ; elle entrera avec son premier jeu.
Revérification du 2026-12-20 : ✅ une révision qui ne publie AUCUN fichier n'est plus rangée (un
dossier vide passait toutes les vérifications) ; l'adresse du Hub que porte une origine est lue à sa
source (`datasets.hub_datasets()`, l'adresse DÉCLARÉE d'`external_sources`), plus recopiée. ~~⏳ Le
geste n'écrit pas la ligne de `MOVES.csv` que l'arborescence prévoit au rangement (« manifeste +
MOVES.csv », ci-dessus)~~ ✅ 2026-12-21 (Fabien : « ok pour MOVES.csv ») : le rangement écrit sa ligne
(`datasets.record_move`, format des rangements antérieurs — `incoming/<jeu>/<rév.>` → `sources/…`,
fichiers et octets de l'empreinte, ce qui a été confronté à quoi) ; celle de FLORES+, entré la
veille, ajoutée par la même fonction. Garde : `tests_datasets_registry.AcquireTest` (contre-épreuve
rouge). ⏳ L'empreinte qu'il rend se recopie encore à la main dans le manifeste ; ⏳
`asr_eval_corpus` tire encore des fichiers de jeux du Hub sans les confronter à l'empreinte publiée —
« le patron vit une fois » vaut pour un jeu rangé ENTIER, pas pour un corpus extrait.
✅ **FLORES+** (2026-12-20, traduction ; `WAMA_QUALITE §10.13`, « La TRADUCTION, tâche mesurée ») —
entré par ce geste : `sources/flores_plus/678db6d4/`, accès contrôlé (conditions acceptées par le
compte de Fabien), CC BY-SA 4.0 ; banc `benchmarks/translation_flores_plus_fr_en_v1`
(`bench --task translation`, chrF) ; manifeste `manifests/datasets/flores_plus.json`.

**Décisions de Fabien** :
1. ✅ l'arborescence cible ci-dessus (avec `recipes/` et `incoming/`) — 2026-12-01 (« a priori ok ») ;
2. ✅ archive ET extraction gardées toutes deux, l'archive sous `archives/` — 2026-12-01 ;
3. 🔄 les copies exactes — 2026-12-02 : *« les doublons intacts (copies conformes) sont à supprimer.
   J'avais fait des copies pour tester de fusionner des datasets, mais ce n'est pas la bonne
   approche »*. Comparées fichier par fichier (SHA-256) au jeu gardé :
   ✅ WIDER-YOLO `_adapt`, 25 760 fichiers sur 25 760 identiques → SUPPRIMÉ (2,76 Go, ligne `MOVES.csv`
   avec l'empreinte de la liste) ; ⏳ `FACES_MERGED_OK - Copie` : 6 436 fichiers sur 6 437 identiques à
   `derived/faces_merged`, le dernier est un cache d'Ultralytics (`train/labels.cache`) qui se recalcule
   — pas strictement conforme, donc laissé à son accord (0,41 Go) → ✅ supprimé par Fabien (2026-12-04,
   `derived/faces_merged` intact). Les restes : `categories/` (relu le
   2026-12-01 : PAS vide — `categories.txt`, une `.ppt`, quatre sous-dossiers), le `.txt` SA-1B ;
4. ✅ supprimées par Fabien (2026-12-04) — les copies `_CarLP_` (0,05 Go) — mesuré le 2026-12-02 : images identiques à l'original, seules les
   étiquettes diffèrent, TOUTES les classes ramenées à « 1 ». La recette `recipes/yolo_class_map` les
   refait octet pour octet (1 565 étiquettes sur 1 566 ; la dernière est malformée dans l'original,
   deux objets sur une ligne, `carplate_xuk6s`, `Cars261`). ⚠ Celle de `license_plates_f8vsn` étiquette
   donc les VÉHICULES comme des plaques, et aucun `data.yaml` n'a suivi. Proposition : supprimer les
   quatre ; on refait au besoin le bon dérivé (`--map 0:0,1:-` écarte les véhicules) ;
5. ✅ (licences relues à la source le 2026-12-04, §8quater ; trois restent non établies) les jeux sans licence trouvée (Kaggle ×2, VOC des plaques, DigiFace-1M, VGGFace2, la plupart des
   jeux d'émotions) : gardés et marqués « licence à établir », ou retirés de tout usage livrable —
   en attendant, rangés et marqués « ⚠ À ÉTABLIR » dans leur fichier de provenance (README.wama.md
   du jeu, sur le partage).

✅ **Exécuté le 2026-12-01 — la part SÛRE** (Fabien : « fais déjà ce qui est sûr et on revient sur ce
qui nécessite décision ») : **42 déplacements** de la table ci-dessus, tous par RENOMMAGE sur le
partage (jamais copie puis effacement), chacun vérifié — liste (chemin, taille) identique avant /
après, MD5 des annotations identique, ancien chemin disparu —, une ligne `MOVES.csv` chacun
(≈ 230 Go, dont VGGFace2-HQ 1 160 250 fichiers). Un fichier de provenance par jeu rangé, sur le partage (README.wama.md : ancien
emplacement, origine — l'adresse Roboflow relue dans le README du jeu —, licence citée ou « À
ÉTABLIR »). Noms des dérivés Roboflow : `<projet>_v<version>_<suffixe du labo>`
(`face_detection_mik1i_v18_face_640px` — deux versions d'un même projet). FDDB : `originalPics.tar`
était un DOSSIER qui tenait l'archive ET son extraction — séparés (`archives/fddb/v1`,
`sources/fddb/v1/originalPics`). La référence `plates_lpr_v11_val_v1` réécrite dans le même geste ;
relue par `bench.read_boxes_reference` : 2 048 images, 2 195 boîtes (WIDER : 39 112 boîtes). Seuls
des dossiers devenus VIDES retirés (`rmdir`). `README.md` du partage complété, `incoming/` créé.
Le détail des vérifications (empreintes avant / après de chaque déplacement) est déposé à côté de
`MOVES.csv` : `MOVES_2026-12-01_verification.jsonl`. Revérification du 2026-12-02 : les deux
archives sans README (`vggface2_hq`, `fddb`) en ont un, et une licence DÉDUITE (`wider_face_yolo`)
ou lue ailleurs que dans un README (`ufdd`, `coco128`) le dit.
✅ **La règle, dite par Fabien le 2026-12-02** — *« garder les datasets originels sans les modifier et
ajouter des fichiers de conversion/modification/manipulation/fusion pour les rendre compatibles entre
eux, permettre de les exploiter par composition de datasets ou ajouter des mises en formes »*. C'est ce
que portent `sources/` (jamais touché), `recipes/` et `derived/` (reconstructible, donc supprimable).
Première recette de ce patron : `recipes/yolo_class_map` (classes renommées, fusionnées ou écartées ;
source et table de classes en arguments, sortie sur un dossier NEUF de `derived/`, une classe oubliée
l'arrête). Les deux recettes d'origine (`widerface_to_yolo`, `classes_uniformisation`) sont gardées
pour mémoire : la seconde réécrit un jeu SUR PLACE, c'est elle qui a produit les `_CarLP_`.
**L'augmentation** (rotations, redimensionnements, recadrages aléatoires) ne s'écrit pas sur disque :
l'entraînement la tire à la volée, différente à chaque passage, réglée dans SA configuration — un jeu
augmenté figé prend la place sans rien apporter de plus, et fausse une mesure s'il touche le test.
⏳ La COMPOSITION de plusieurs jeux (une liste de sources, chacune avec sa table de classes, des splits
communs, les images en double écartées : des exports Roboflow partagent des images) s'écrira avec le
premier entraînement qui en a besoin.

✅ **Exécuté le 2026-12-04 — `EMOTION_RECOGNITION/` et ce qui restait de `FACES/`** (Fabien : *« Tu peux
terminer les restes, notamment le tri de EMOTION_RECOGNITION »*). Chaque dossier extrait a d'abord été
comparé à son archive (chemin, taille, CRC32) : c'est ce qui a donné la correspondance jeu par jeu. Puis
**60 déplacements** par renommage, vérifiés comme ceux du 01/12 (`MOVES.csv`,
`MOVES_2026-12-04_verification.jsonl`). Les deux dossiers, devenus vides, sont retirés : la racine du partage
ne porte plus que l'arborescence cible.
- **Onze jeux** sous `sources/` et `archives/`, une fiche README.wama.md chacun : `pics` (la collection de
  Stirling : Aberdeen, Iranian, Nottingham, Stirling, Utrecht, `pain_crops`, Mooney), `caltech_faces_1999`,
  `jaffe`, `bioid_face`, `att_faces`, `extended_yale_b`, `essex_faces`, `kdef` (avec AKDEF), `cohn_kanade`,
  `humaine` ; `cohn_kanade_plus` en archive seule.
- **410 images d'Essex étaient VIDES** (0 octet) dans les dossiers extraits et intactes dans les archives :
  remises depuis elles, puis chaque dossier relu identique à son archive. Une extraction se compare à son
  archive avant de servir ; le nombre de fichiers était juste.
- Ce que l'archive elle-même porte, et qu'on n'a donc pas touché : une image de KDEF au contrôle faux
  (`BF28/BF28SAFL.JPG`) ; un fichier de HUMAINE (`draft layouts.ppt`) diffère, cause inconnue.
- ⏳ **Fabien** : `incoming/a_decider/`, huit fichiers qui ne sont pas des jeux (article Eigenface, descriptif
  SMIC, accord MALF vierge, adresses ImageNet, liens SA-1B expirés, deux journaux ownCloud de 2017, la note
  `Wider.DEPLACE.txt`) ; ~~et `cohn-kanade.tar`, qui est `cohn-kanade.tgz` décompressé (même SHA-256, 1,8 Go)~~ — ✅ supprimé le
  2026-12-05 (décision de Fabien), empreinte revérifiée juste avant ; le `.tgz` reste.

### 8quater. Licences relues, pratiques recommandées, et le REGISTRE des jeux (2026-12-04) ✅ *registre livré le jour même ; restes en fin de section*

> Fabien, 2026-12-04 : *« faudrait[-il] ajouter les licences dans wama dans le registre des licences, ou
> juste indiquer les infos de licence dans les manifestes de datasets ? […] chercher les meilleures
> pratiques pour utiliser des datasets d'entraînement et d'évaluation/benchmark […] On ne range pas les
> datasets dans des sous-dossiers par catégories ? […] on a les manifestes de datasets, mais on a pas de
> page de gestion des datasets (registre) »*.

**Licences relues à la source** (fiches README.wama.md du partage corrigées, aucune donnée touchée) :

| jeu | licence lue | conséquence |
|---|---|---|
| WIDER FACE | CC BY-NC-ND (site des auteurs ; 4.0 sur le Hub) | non commercial ; une version modifiée ne se diffuse pas |
| DigiFace-1M | R-UDA v1.0 (Microsoft) | recherche non commerciale, modèles entraînés compris |
| VGGFace2-HQ | CC BY-NC 4.0 ; l'original n'est plus distribué par ses auteurs | non commercial, source retirée |
| Kaggle plaques (433 images) | CC0 | libre |
| Kaggle « Human Faces » | CC0 déclaré, origine des photos non dite | hors livrable |
| KDEF, JAFFE, CK, CK+ | recherche non commerciale, redistribution interdite | non commercial ; CK et CK+ demandent un accord SIGNÉ, à retrouver au labo avant de s'en servir |
| PICS, BioID, Extended Yale B, Essex | usage de recherche écrit par les auteurs, sans nom de licence | `research-only`, classé non commercial ; Essex relu par des extraits de moteur de recherche, son site ne répond plus |
| Caltech Faces 1999 | MIT (dépôt de Caltech) | libre |
| « License Plate Annotated Image Dataset » | CDLA-Sharing 1.0 (fiche Kaggle ; jeu reconnu à son nom, ses 848 fichiers et sa taille) | les données rediffusées gardent la licence |
| FDDB, AT&T, HUMAINE | cherchée, aucune licence trouvée | reste « non établie » : hors livrable |

**Deux étiquettes étaient FAUSSES, et seul le recoupement l'a vu.** `faces_merged` et
`faces_merged_rejected` étaient dits CC BY 4.0 (README d'un des jeux fusionnés) alors qu'ils contiennent
WIDER FACE (12 879 images sur 19 033 pour le premier, recompté le 2026-12-04). `faces_zdvjg` est publié CC BY 4.0 sur Roboflow :
ses 621 images portent TOUTES un nom d'image de WIDER FACE. Une licence de dérivé ne se LIT donc pas,
elle se CALCULE de ses sources : la plus contraignante (`license_audit.qualifier` le fait déjà d'une
expression `A AND B`). Un jeu fabriqué par le labo n'a pas de licence à lui : il le DÉCLARE
(`license: "inherited"`, admis seulement avec `derived_from`) — vide veut dire « cherchée, non établie », et
donne `unknown`, jamais un héritage.

**Fuites entre entraînement et évaluation, mesurées par le NOM d'origine** (le contenu reste à comparer) :
`violence_detection` 461 des 1 182 images de validation et de test sont aussi en entraînement ;
`faces_plates_test_rejected` 66 sur 709 ; `license_plate_recognition_rxg4e` v11 62 sur 3 063 (c'est notre
banc des plaques) ; `face_tracking` 2 sur 29. `face_recognition_dataset_kuixc` en montre 466 sur 534, mais
ses noms sont effacés : rien à conclure. Les versions v18 et v21 de `face_detection_mik1i` portent les
mêmes 1 364 images d'origine : les fusionner les compte deux fois.

**Images communes entre JEUX, comparées à l'image** (empreinte visuelle de 256 bits, miroir compris, bandes
noires retirées ; les paires retenues sont à 0-15 bits, les suivantes à 40 et plus). Les noms ne le
montraient pas :
- `car_license_plate` (300 fichiers) et `carplate_xuk6s` (301) sont des COPIES du jeu Kaggle des plaques
  (433 fichiers, 297 photos distinctes) ;
- `license_plate_recognition_rxg4e` les contient toutes, dont 66 photos dans le découpage qui nous sert de
  BANC des plaques, et 108 photos sur 350 de `license_plates_f8vsn`, dont 22 au banc. Un modèle entraîné sur
  l'un de ces jeux ne se mesure donc pas sur ce banc ;
- aucun des jeux de visages rangés n'a d'image de WIDER FACE ou de FDDB, sauf `faces_zdvjg` (confirmé) et
  3 fichiers de `kaggle_human_faces`. Le banc des visages n'est donc pas touché par eux.

**Ce que disent les références**, et où en est WAMA :

| pratique | source | WAMA |
|---|---|---|
| une fiche lisible par machine : licence, auteur, date, version, empreintes, splits, dérivation (`prov:wasDerivedFrom`) | Croissant 1.1 (MLCommons) | ✅ le kind `dataset` porte licence obligatoire, découpages et leur rôle, dérivation, empreinte de la liste ; ⏳ un EXPORT Croissant se dérivera du manifeste, jamais un second format saisi |
| usage prévu, limites, biais, données personnelles, entretien | *Datasheets for Datasets* ; Croissant RAI (`dataUseCases`, `dataLimitations`, `dataBiases`, `personalSensitiveInformation`, `dataReleaseMaintenancePlan`) | ✅ limites connues (`issues`) et données personnelles ; ✅ l'usage que le jeu représente, en CONTRAINTES (`body.usage`, vocabulaire fermé `USAGE_CONSTRAINTS` : son, voix, chevauchement, fidélité — 2026-12-19, `WAMA_QUALITE §10.13` M5) ; ⏳ le reste |
| remonter à la licence D'ORIGINE, l'étiquette de la plateforme étant souvent fausse | Data Provenance Initiative | ✅ démontré ci-dessus, et calculé (`datasets.license_expression`) |
| séparer par SUJET ou par source, pas par image ; chercher les quasi-doublons avant de mesurer | Kapoor et Narayanan (fuites) ; FineVision (empreintes visuelles contre 66 jeux de test) | ✅ contrôle rejouable (`check_datasets --common-images`, 2026-12-04), écrit dans la fiche de chaque jeu ; §8 le dit pour l'unité d'indépendance |
| ne pas mesurer un modèle sur ce qu'il a vu | idem | ✅ la fiche nomme les modèles qui ont vu le jeu (`trained_models`), le banc le dit à côté du score ; ✅ chaque nuit, les poids installés sont confrontés aux fiches (`check_datasets --weights`, 2026-12-04) |
| jeu de test figé, versionné, jamais utilisé pour régler ; ses étiquettes ont des erreurs (3,3 % en moyenne sur dix jeux connus) | Northcutt et al. | ✅ `benchmarks/<nom>_v1`, empreinte de la liste ; ⏳ relecture d'un échantillon |
| un jeu retiré par ses auteurs survit par ses copies et ses dérivés | Peng et al., *Mitigating Dataset Harms* | ✅ champ `state`, valeur « retirée par ses auteurs » prévue ; aucun jeu ne la porte : l'original de VGGFace2 est dit dans les limites de VGGFace2-HQ |
| réutiliser une base publique : sa description cite sa source ; ni délit ni condamnation manifestes ; conditions de collecte documentées ; pas de donnée sensible sans vérification de plus. Celui qui DIFFUSE répond de la diffusion, celui qui réutilise répond de ce qu'il en FAIT | CNIL, « Assurer que le traitement est licite — en cas de réutilisation des données » | ✅ la fiche porte la source, son état et l'origine de la licence ; pas d'avis du DPO à demander pour un jeu public (ci-dessous) |

**Les trois réponses, validées par Fabien le 2026-12-04** (*« Ok pour 1 et 2, lance le registre […] pour les
licences, on a déjà un registre »* : aucune page de licences de plus, l'existante lit les jeux) :
1. **La licence vit dans le MANIFESTE, et la page des licences la LIT.** `license_audit` est une vue
   dérivée sans stockage : les jeux y deviennent un registre de plus (`REGISTRES['dataset']` et sa lecture),
   comme les modèles et les librairies. Saisie une fois, affichée aux deux endroits.
2. **Pas de sous-dossier par catégorie.** Un jeu en a plusieurs (WIDER FACE : visages, entraînement ET
   évaluation ; une fusion : visages et plaques), et en changer casserait les chemins. Le dossier dit
   l'identité (`sources/<jeu>/<version>`), la catégorie est un champ, la page filtre (§8ter). Le rôle
   « entraînement / évaluation » n'est pas même un fait du jeu : c'est celui d'un SPLIT.
3. **UN registre, une page, pour tous les jeux** : expérimentation, entraînement, évaluation. C'est la
   première pièce de la DATATHÈQUE déjà décidée (`WAMA_DATA_WORLD` point G, 2026-10-10 : *« ça évite
   d'ajouter encore une page »*), pas une page à côté. Nature `DERIVED`, `manifest_kind='dataset'` ; les
   fiches des jeux publics vivent au corpus `manifests/datasets/`, celles des expérimentations en lignes
   `common.Manifest`, qui portent DÉJÀ propriétaire et portée. ⚠ Le dépôt est PUBLIC : un corpus de
   participants n'entre jamais dans `manifests/`. WAMA ne stocke aucune donnée, il désigne.

**✅ Livré le 2026-12-04** (ordre (a), (b), (c) ci-dessous) :
- le **kind** `dataset` (`manifests/builtin/dataset.py`) : vocabulaires fermés avec leur libellé ; une licence
  inconnue s'écrit (`''` + ce qui a été cherché), elle ne s'oublie pas ; un jeu d'images n'a plus besoin de
  signaux ni d'axes ;
- le **corpus** : 51 fiches, dont les 47 jeux du partage (40 fiches et 36 jeux avant le tri d'`EMOTION_RECOGNITION`). Tous les nombres sont
  mesurés ; la composition des cinq fusions du labo est établie par nom ET taille, aux totaux exacts ;
- le **registre** `datasets` (dérivé ; MIXTE depuis le 2026-12-05, les jeux des comptes sur la même page) et sa
  **page** `/common/datasets/`, que tout compte lit, filtrable par usage, sujet, provenance,
  licence, rangement ; la **page des licences** et sa scène lisent les jeux, sous la licence calculée ;
- l'outil `list_datasets` de l'assistant ; le banc avertit quand un modèle mesuré a vu le jeu ;
- `manage.py check_datasets`, chaque nuit : jeu absent, banc sans référence, dossier rangé sans fiche. La page
  lit son rapport daté, jamais le partage ; `--fingerprint <clé>` recompte un dossier à la demande.
  Empreintes relues le jour même : aucun jeu n'a changé depuis le rangement du 01/12 (les deux jeux de plus
  d'un million de fichiers gardent l'empreinte du déplacement) ;
- gardes : `common/tests/tests_datasets_registry.py`.

⚠ **Écart avec la proposition 3** : le registre lit le corpus SEUL. Aucun geste de WAMA ne dépose aujourd'hui le
jeu d'un compte, et `common.Manifest` n'en porte aucun : « Mes jeux », privés ou partagés, viendront avec
l'entrée personnelle de la datathèque (`WAMA_DATA_WORLD` point G).

**Le délégué à la protection des données n'a pas d'avis à rendre sur un jeu PUBLIC** (Fabien, 2026-12-04 :
*« si c'est un jeu de données rendu public ou open data, ce n'est pas à moi de gérer cette question, ni au DPO
de mon université »*). C'est une DÉCISION, et les fiches de la CNIL sur l'IA (réutilisation de données publiées)
l'appuient sur un point précis : celui qui diffuse et celui qui réutilise sont en principe deux responsables
distincts, et les vérifications approfondies sur la COLLECTE et la mise en ligne relèvent d'abord du premier.
Elles ne déchargent pas le second de tout : il ne prend pas une base manifestement illicite (d'où la fiche :
source citée, état, licence), et il répond de SON traitement, base légale et information des personnes
comprises — entraîner un modèle qui reconnaît des gens, ou le diffuser, en est un. Un corpus de participants du
labo garde ses obligations entières.

✅ **Restes soldés le 2026-12-04, le soir** :
- **ce que les poids disent de leur entraînement** (`check_datasets --weights`, joué la nuit) : `cited_as` porte
  le nom que les entraînements donnent au jeu (deux fiches l'ont : `wider_face` et le jeu des plaques), et un
  modèle installé qui le cite doit être sur sa fiche. Un poids muet est nommé, jamais sauté. Le
  lecteur (`weights_metadata`) le lit aussi dans un export ONNX. Premier passage : les **cinq
  `license-plate-finetune-v1*`** ont été entraînés sur « License Plate Recognition » v11, **notre banc des
  plaques**, et la fiche ne le disait pas. Leurs lignes de la mesure du 26/11 (`ROADMAP §17quater`) se lisent avec
  cette réserve ; aucun choix de WAMA ne repose sur elles ;
- **les photos communes à deux jeux, ou à deux découpages d'un même jeu** (`check_datasets --common-images
  <jeu> <autre>`, le même nom deux fois pour les découpages ; brique `common/utils/image_overlap.py`) :
  reconnues à l'image, redimensionnées, en miroir ou sur fond noir ; une photo exportée en trois variantes compte
  une fois. Treize fiches les déclarent (`overlaps`, photos et découpages mesurés), la page les montre des DEUX
  côtés, et le banc prévient pour un modèle entraîné sur un jeu qui recouvre celui qu'il mesure, ou sur une
  fusion de ce jeu. Ce que la mesure a montré :
  - **276 des 2 048 images du banc des plaques ont leur double dans l'entraînement du même jeu** (13 %), quand
    les noms n'en montraient que 62, test compris. Le banc compare encore des modèles qui n'ont pas vu ce jeu ;
    il flatte les cinq `finetune`. Un banc de plaques sans fuite demande d'autres images ;
  - `licenta_gfx4j` (166 photos sur 182) et `face_detection1_zvr5m` (365 sur 724) sont des images successives de
    quelques vidéos, réparties au hasard entre entraînement et évaluation : leur évaluation ne mesure rien ;
  - le seuil d'abord pris (24 signes sur 256) confondait deux véhicules devant une caméra FIXE. Jugé à l'œil sur
    des paires tirées au sort, il est à **14**.

  CK+ reprend 482 des 488 séquences de CK (mêmes personnes, mêmes numéros) sans qu'aucune
  image comparée soit identique au pixel : ce lien-là est une dérivation, pas un recouvrement.

⏳ **Restes** : les licences non établies (FDDB, AT&T, HUMAINE, DIV2K, les images de COCO128), cherchées sans
résultat ; l'export **Croissant**, NON
commencé et sans destinataire aujourd'hui (il décrit un jeu qu'on PUBLIE, et WAMA n'en publie aucun) : à
faire avec le premier jeu du labo qu'on dépose ; VGGFace2-HQ est GARDÉ (Fabien, 2026-12-04), qui vérifie de quoi
il s'agit ; les jeux des PROJETS (`WAMA_DATA_WORLD` point G, (b) et (c)).
✅ **Les jeux des COMPTES, le 2026-12-05** : le registre est MIXTE (`WAMA_DATA_WORLD` point G, (0) et (a)) — le
corpus est le système, le jeu d'un compte un manifeste `dataset` EN BASE, à son auteur, privé à sa naissance,
sur la même page que les autres (`services/user_datasets`, outil `save_my_dataset`). La fiche
`madison-simulateur` est sortie du dépôt le même jour (décision de Fabien), gardée en local
(`data/manifests/datasets/`) pour être déposée ainsi.

**Ordre qui était proposé** : (a) compléter le kind (emplacement sur le partage, licence obligatoire et son origine,
dérivé de, tâche et classes, splits et leur rôle, données personnelles, état de la source, empreinte) ;
(b) un manifeste par jeu rangé, tiré des fiches et de l'inventaire ; (c) le registre, la page et les
licences dérivées ; (d) les contrôles : licence du dérivé, images communes entre splits et entre jeux,
modèle mesuré sur un jeu qu'il a vu.

---

## 9. Ce qu'il ne faut PAS faire maintenant

- écrire un Trainer ;
- adopter MLflow (au-delà de préparer A3 pour un connecteur ultérieur) ;
- écrire une UI de statistiques ;
- créer un kind de manifeste `experiment` / `training` (→ §3) ;
- créer un monde « apprentissage » (→ §2) ;
- toucher à `FunctionSpec` (→ §3).

---

## 10. Questions en attente

| # | question | qui tranche |
|---|---|---|
| **A-Q1** | que reçoit le simulateur Unreal — politique, jeu de paramètres, distribution de trajectoires ? (§6.1) | Fabien, avant tout export |
| **A-Q2** | l'axe d'agrégation (→ A5) : nouvelle dimension du frame, ou table annexe au sens de `§9quater.4` ? | après avancement `wama_data` |
| **A-Q3** | le garde-fou anti-auto-confirmation (§6.2) vit-il dans `ingest()`, dans le `dataset`, ou dans la fonction d'entraînement ? | avec A2 |
| **A-Q4** | Unreal entre-t-il comme source du **Recorder** ou comme format de l'**Importer** ? (§6.4) — su le 2026-12-27 : surcouche du labo dans Unreal, cabines connectées, version à vérifier par Fabien, cible Unreal 5 | ~~avec D5~~ D5 est tranchée (2026-12-28, Recorder = une app média et données, flux compris, `ROADMAP §32.8`) ; reste PAR OÙ le flux d'Unreal arrive |
| **A-Q5** | statistiques : bibliothèque unique (statsmodels/scipy) déclarée en `library`, ou capacité par fonction ? | avant la 1ʳᵉ fonction stat |

---

## Voir aussi

- `WAMA_DATA_WORLD.md` — le monde Data : chaîne, Segmenter, Calculator, conteneur `.wdat`, décisions D1-D19
- `docs/construction/mondes/WAMA_VISION_COMPLET.md` Partie 8 — Data Comprehender, « DeepMind labo », garde-fous
  méthodologiques (§8.4) ; état par section intégré au document
- `ROADMAP.md` §16.2 — outils tiers évalués (**entrée MLflow ~~amendée~~ PRÉCISÉE, non amendée, le 2026-08-25**, voir §4 — corrigé le 2026-10-31)
- `WAMA_MANIFEST_SPEC.md` — formalisme des kinds `dataset`, `model`, `pipeline`
- `project_model_meta_unification` (mémoire) — `AIModel` = source unique du catalogue
- ⚠ **PAS** `WAMA_LLM.md` — vérifié le 2026-08-25 : ses 19 sections traitent prompts,
  skills, enrichissement, traduction, RAG et mémoire, c'est-à-dire la **chaîne LLM qui accompagne un
  traitement**. Un modèle appris n'est pas un prompt. Doute soulevé par Fabien, confirmé par lecture.

---

## Journal

- **2026-08-25** — **création.** Échange Fabien ↔ Claude sur l'intégration ML/DL pour l'analyse des
  données elles-mêmes (motifs, situations, profils conducteurs) et sur le recouvrement avec l'offre
  de l'appui IA de l'établissement. Acquis : la règle **« WAMA n'entraîne pas, il déclare/déclenche/réingère »** et son vrai
  critère (**le statut de l'artefact**, pas le monde) ; les **quatre couches** trace/motif/situation/
  profil ; les **cinq déclarations gratuites maintenant** (§3) ; le **connecteur MLflow borné** et
  l'**amendement du rejet** de `ROADMAP §16.2` ; la **boucle de simulation Unreal** avec ses deux
  garde-fous mécaniques et sa métrique de réalisme.
  - ⚠ **Deux corrections de Fabien, consignées comme telles** : (1) « 12 tables × 26 colonnes » était
    **une instance**, pas la structure attendue ; (2) le risque de fuite de données par participant
    est un enjeu **d'analyse**, pas de construction de WAMA — il n'en reste qu'un résidu, **A1**,
    qui vaut parce qu'il est gratuit maintenant et non rattrapable ensuite.
