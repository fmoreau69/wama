# WAMA Data — Fonctions comme cards génériques par capacités

> **Statut : IMPLÉMENTÉ (MAJ 2026-07-25).** Taxonomie (`common/catalog/data_types.py`) + catalogue
> (`function_catalog.py`) + ~~**19 fonctions**~~ fonctions enregistrées au démarrage (compte
> VIVANT : `FUNCTION_CATALOG` après `load_all()` — inventaire au §2, 58 mesurées le 2026-09-07) +
> page catalogue `/model-manager/functions/` (cards, tri/filtre, projet, confidentialité).
> **Reste** : ~~l'UI de chaînage (canvas)~~ (corrigé le 2026-09-15 : les fonctions sont des nœuds de
> la palette du studio depuis le 2026-09-09, exécutables par `studio/tasks.py`) + exposition
> `tool_api`. Ce document fixe le cap capability-first pour toute nouvelle fonction.
> **Centralisation : `wama/common/` (comme le reste).**
> Précisé le 2026-09-15 : une fonction est un **process** d'un pipeline porté par une card —
> vocabulaire process / pipeline / nœud / card → `WAMA_APP_GENERATION_ROUTE.md §10.6`.

---

## 1. Principe

> **Une fonction de traitement est entièrement décrite par ses CAPACITÉS d'entrées/sorties.
> La card, les ports, la modale de paramètres s'AUTO-GÉNÈRENT à partir de ce descripteur** —
> exactement comme une app devient une card depuis `APP_CATALOG`, et comme le volet droit
> s'auto-remplit depuis `to_dict()`/métadonnées.

C'est le prolongement direct de deux principes WAMA déjà posés :
- **Métadonnée-driven** : l'UI se génère depuis les descriptions, pas écrite à la main.
- **Studio / méta-app** : canvas de nœuds reliés par **ports typés** ; une connexion n'est valide
  que si les types sont compatibles. Ici les nœuds sont : **card d'entrée (données) → card fonction →
  card de sortie**, et le chaînage de fonctions = le chaînage d'apps, même moteur (vanilla JS + SVG,
  réutiliser le canvas studio existant — NE PAS créer un 2ᵉ canvas).

Chaîne cible :

```
[Card ENTRÉE]                 [Card FONCTION]                [Card SORTIE]
 source de données     →       capability-matched     →      vue / export / stockage
 + tri / filtre / sélection    (params en modale)            (typée par l'entrée acceptée)
 → port de sortie typé         ports typés E/S               port d'entrée typé
```

> Précisé le 2026-09-15 (`WAMA_APP_GENERATION_ROUTE.md §10.6`, vocabulaire) : sur le **canvas du
> studio**, ce sont des **nœuds** (entrée → fonction → sortie) ; la **card** est l'UI qui porte UNE
> instance de ce pipeline dans la file d'une app (pour le monde Data : le Data Analyzer).

---

## 2. Le descripteur de fonction (`FunctionSpec`)

À déclarer dans un registre central `wama/common/catalog/function_catalog.py` (analogue de `APP_CATALOG`).

```python
FunctionSpec:
    key:         str            # id unique, ex. "gps_map_match"
    name:        str            # libellé card
    description: str            # remplit l'UI (métadonnée-driven)
    category:    str            # taxonomie de fonction (voir §4)
    tags:        list[str]      # ex. ["geo", "timeseries", "requires-road-map", "column-wise"]
    inputs:      list[PortSpec] # créneaux d'entrée typés
    outputs:     list[PortSpec] # créneaux de sortie typés
    params:      list[ParamSpec]# paramètres → modale de réglages auto-générée
    cost:        dict           # optionnel : vram_gb, cpu_bound, ~durée (hint scheduling)
    fn:          callable       # implémentation (dans common/)

PortSpec:
    key:             str        # nom du créneau, ex. "track"
    data_type:       str        # ce qui CIRCULE : un type de DONNÉE (§3), une NATURE média
                                # ou un jeton de RÔLE — vocabulaire admis :
                                # `app_registry.known_port_types()` (précisé le 2026-09-16)
    required_fields: list[str]  # champs PRÉCIS exigés si spécifique, ex. ["lat","lon","heading"]
    produced_fields: list[str]  # (sortie) champs ajoutés/produits, ex. ["section_id","direction"]
    cardinality:     "one"|"many"
    optional:        bool
    # ── rôle (ENTRÉE) — marche C du plan `WAMA_DATA_WORLD §9`, 2026-09-09 ──
    group:           "travail"|"reference"   # EMPRUNTÉ à app_modes.INPUT_TYPES[*]['port'] ; '' = travail.
                                # `reference` = ce qui SERT à transformer sans être transformé
                                # (référentiel routier, trace ego à côté des détections).
    # ── facette ESTIMATEUR (SORTIE, optionnelle) — ⑤b, forme validée le 2026-09-09 ──
    estimates:       str        # grandeur estimée, vocabulaire FERMÉ `ESTIMATED_QUANTITIES`
                                # (distance, lateral, position, speed, heading, yaw, ground_plane,
                                # offset, ttc, pet) → fixe l'unité de σ
    uncertainty:     number | {"field": col} | {"model": "relative", "ratio": r}
                     | {"model": "held", "field": drapeau, "sigma": s} | {"model": "declared", …}
                                # σ constante · σ par ligne · r·|valeur| · σ sauf ligne tenue
                                # (invalide) · NON CHIFFRÉE (la sortie se confronte, ne pèse pas)
    derived_from:    list[str]  # données NATIVES ⊆ `NATIVE_SOURCES` (gps, bbox, image, segmentation,
                                # depth_map, imu, orthophoto, road_map) — c'est ce qui décide de
                                # l'INDÉPENDANCE : deux sorties qui en partagent une se confrontent,
                                # jamais ne se fusionnent (`fusion.fuse_estimates` REFUSE)
    estimate_field:  str        # colonne qui porte la valeur ('' = `value`)

ParamSpec:
    key, type ∈ PARAM_TYPES (float|int|bool|enum|str|json), default, min/max,
    puis NOMMÉS (keyword-only depuis le 2026-10-12) : choices, unit, description,
    task (un modèle de cette tâche, 2026-12-14), label (le nom affiché, 2026-12-15)
    # choices : chacun `(valeur, nom)`, la forme des choix d'un `Param` (2026-12-15) — une valeur
    # seule reste lue (`param_schema.choice_values`), la garde du catalogue exige le nom
    # corrigé le 2026-12-15 — function_catalog.py:30 (PARAM_TYPES), :51 (_: KW_ONLY), :56 (choices), :65 (task), :70 (label)
```

**Règle d'or** : une fonction ne connaît QUE ses `data_type` + `required_fields`. Elle ne sait pas
d'où viennent les données ni où elles vont — c'est le canvas qui relie.

**Les ports d'un NŒUD** (Studio, card v4) se lisent par `function_catalog.function_node_ports(key)`,
qui rend la MÊME forme que `app_registry.studio_node_ports(app_id)` — `{inputs: [{id, label,
group, types, multi}], output: {id, label, types}}` (+ `outputs`, une fonction pouvant produire
plusieurs sorties). Les `types` d'une sortie incluent ses super-types (§3) : le canvas apparie
par intersection, le sous-typage y reste vrai sans réécrire la taxonomie côté JS.

**La facette estimateur voyage** : `to_dict()` ne l'écrit que si elle est déclarée (un port qui
n'estime rien garde la forme d'avant), le kind manifeste `function` la valide à l'ingest avec
la même règle que le catalogue (`validate_port_facet`), et `port_estimate_meta(port)` est la
forme que porte `TypedFrame.meta['estimate']` à l'exécution — ce que `fusion.fuse_estimates`
lit. Le premier relevé vit dans `CAM_ANALYZER_CHAINE_TRAITEMENT.md §INVENTAIRE C/E`.

**Un réglage qui reprend un vocabulaire du monde le DÉRIVE de son registre** (2026-12-16,
`8e02efa85`). Le segmenter conditionnel (`segment_conditional`) gardait ses six comparaisons
écrites le 22/08, la veille de la naissance du registre commun `core/conditions.OPERATORS`.
Mesuré sur 30 cas : 5 différaient (une valeur absente tenue pour « différente du seuil », un
booléen comparé par l'ordre, un texte refusé à `==` / `!=`, que le registre admet à toute sorte) ;
aucun pipeline enregistré ne s'en servait. Il évalue désormais par la condition du monde
(`Condition(…, kind=NUMERIC).evaluate`, qui valide aussi l'opérateur) et ses choix dérivent
d'`operators_for(NUMERIC)` (`CONDITIONAL_OPERATORS`, ceux qui ont un seuil). Garde :
`temporal/tests_segmentation.ConditionalSegmentsFollowTheWorldOperatorsTest`.

---

## 3. Taxonomie des TYPES DE DONNÉE (le cœur — analogue de `MEDIA_CATEGORIES`)

Le pendant, côté données, de la taxonomie média (`app_registry.MEDIA_CATEGORIES`/`normalize_types()`).
**À déclarer UNE fois, centralement** (`wama/common/catalog/data_types.py`) pour que sources et fonctions
parlent la même langue. Proposition de départ (extensible) :

| `data_type` | Description | Champs canoniques |
|---|---|---|
| `geo_track` | trajectoire géolocalisée temporelle | `time, lat, lon[, heading, speed, alt]` |
| `timeseries` | temps + N colonnes numériques | `time` + colonnes |
| `signal` | canal unique échantillonné | `time, value` (+ `fs`) |
| `events` | occurrences datées discrètes | `time[, duration, type, value]` |
| `table` | lignes × colonnes (tabulaire) | colonnes libres |
| `column` | une colonne isolée (applicable colonne-à-colonne) | `value` |
| `scalar` | valeur unique / indicateur agrégé | `value` |
| `segments` | portions de temps bornées (situations, états, sections) — ex-`sections`, renommé le 2026-08-20 (`data_types.py:42`, alias de lecture `LEGACY_TYPE_ALIASES`) | `start, end[, type, id]` |
| `depth_map` | raster H×W de profondeur métrique, non tabulaire (`data_types.py:45`) | — |
| `road_map` | polylignes routières (référentiel) | `geometry, id[, type]` — `geometry` = liste de **(lat, lon)** ; le WKT n'est qu'un format d'ENTRÉE du lecteur CSV, jamais la forme qui circule |
| `detections` | objets détectés par frame (spécifique cam) | `frame, bbox, class, track_id…` |

**Sous-typage / compatibilité** : `geo_track ⊂ timeseries ⊂ table` (une géo-trace EST une timeseries
qui EST une table). La compatibilité de port suit cette relation + la satisfaction des `required_fields`.

> La liste VIVANTE des types est `data_types.known_types()` (`data_types.py:119`) ; la table
> ci-dessus en est une lecture datée, complétée le 2026-10-31 (`segments`, `depth_map`).
> Le NOM affiché de chaque type vit à côté de son vocabulaire : `data_types.DATA_TYPE_NAMES`
> (2026-12-16, `8e02efa85`), repris des descriptions déjà écrites, lu par le nœud « Jeu de
> données » du Studio (`functions/io/nodes.py`) qui listait les clés brutes. Garde :
> `tests_port_types.…test_every_data_type_has_a_name_that_is_not_its_key` (un type neuf sans nom
> la fait rougir).

---

## 4. Catégories & tags de fonction (drivent OÙ/COMMENT la card s'applique)

**Catégories** (ce que la fonction FAIT — pilote le regroupement UI et le port de sortie) :
- `transform` — transforme une donnée en même type (nettoyage, lissage, reprojection).
- `enricher` — ajoute des champs/colonnes à l'entrée (map-matching ajoute `section_id`/`direction`).
- `detector` — produit des `events` (freinage brusque, conflit).
- `indicator` — produit un `scalar`/agrégat (taux d'incidents, vitesse moyenne par section).
- `resampler` — change l'échantillonnage/cadence.
- `join` / `aggregate` — combine plusieurs entrées / agrège par groupe (par section, par véhicule).

**Tags** (facettes transverses pour tri/filtre/applicabilité) :
`column-wise` (applicable à une colonne), `geo`, `timeseries`, `requires-road-map`,
`requires-accel`, `needs-calibration`, `per-section`, `per-vehicle`… Les tags = ce que tu appelais
« celles qu'on applique à des colonnes », « celles qui calculent des indicateurs », etc.

---

## 5. Chaînage & validation de connexion (typé, comme le studio)

Une sortie `A.out` peut se relier à une entrée `B.in` **ssi** :
1. `B.in.data_type` est **compatible** avec `A.out.data_type` (égalité ou sous-typage §3) ;
2. les `B.in.required_fields` sont **satisfaisables** depuis les champs disponibles en sortie de A
   (champs de la source + `produced_fields` accumulés le long de la chaîne).

Le canvas propage le **schéma effectif** le long des liens (quels champs sont disponibles à chaque
étage) → il peut griser les fonctions inapplicables et pré-remplir le mapping de colonnes. C'est ce
qui rend le chaînage sûr et guidé, comme les ports typés des apps.

**Card d'entrée** = source + sélection (dataset, colonnes, **tri, filtre**, plage temporelle) → expose
un port de sortie typé par la sélection. **Card de sortie** = vue/export/stockage, accepte un type donné.

---

## 6. Inspiration d'une toolbox tierce

Le modèle de la toolbox tierce (`manifest.xml`) EST déjà un pipeline de blocs à I/O déclarées : chaque flux
(`TS_NavyaAPI`, GNSS, accéléro, `TS_OperatorAnnotation`) est une timeseries typée que les scripts
consomment/produisent. La logique gérée/validité/near des annotations, les extracteurs par section,
le map-matching = autant de **fonctions à I/O nettes** qui se transposent 1-pour-1 en `FunctionSpec`.
Voir [[project_toolbox_tierce_integration]] : ses fonctions seront **les premières function-cards**.

---

## 7. Conséquence IMMÉDIATE (avant même l'UI de chaînage)

> Toute fonction de traitement écrite à partir de maintenant (à commencer par les fonctions portées de la toolbox tierce) est **conçue
> capability-first** : signature pure `(données_typées, params) → données_typées`, sans I/O de fichiers
> ni dépendance à une app, et **accompagnée de son `FunctionSpec`** (même si le registre/canvas n'existe
> pas encore). Ainsi le jour où l'UI arrive, on branche — zéro réécriture.

Placement : `wama_data/` (implémentations + `function_catalog.py` + `data_types.py`).
Ne PAS coder ces fonctions dans une app : brique commune d'abord (règle de centralisation).

**Placement par DOMAINE (refactoring 2026-07-22, 9945ca8/a06f3be)** : les implémentations vivent
sous `wama_data/functions/<domaine>/` — 4 sous-paquets : `io/` (parsing, ex. RTMaps .rec),
`geometry/` (primitives + métriques), `kinematics/` (extrapolation, collision), `driving/`
(fonctions métier conduite, dont les 4 fonctions portées) — *7 sous-paquets au 2026-10-31 : + `geo/`,
`temporal/`, `fusion/` ; la liste vivante est le dossier `wama_data/functions/`*. Le domaine est un **3ᵉ axe orthogonal** à
`data_type` et `category` (cf. docstring `functions/__init__.py`). Les anciens paquets
`common/rtmaps/` et `common/prediction/` sont SUPPRIMÉS (consolidés ici).

---

## 7bis. RÈGLE SYSTÉMATIQUE — tout traitement se déclare (2026-07-20)

> **Tout traitement CHAÎNABLE, existant ou futur, EST déclaré par un `FunctionSpec` dans le
> catalogue.** C'est le pendant de « toute app est dans APP_CATALOG ». **Exception assumée
> (2026-07-22)** : les **libs helper** (parsing, primitives) utilisées PAR des fonctions ne sont
> pas des FunctionSpec — actuellement `io/rtmaps_rec.py` (`parse_rec`), `geometry/shapes.py`
> (`rect_intersect_sat`, `point_traj_to_shape`), `kinematics/extrapolation.py`
> (`extrapolate_speed_accel`, `extrapolate_kalman`), `kinematics/collision.py`
> (`collision_detection`), `kinematics/rts_smoother.py` (`kalman_rts_cv` — domicile unique du
> lisseur Kalman+RTS depuis le 2026-09-05 ; `cam_analyzer/utils/trajectory_smoother.py` lui
> délègue, et `driving.ego_track_filter` l'emploie pour la pose du véhicule porteur),
> `kinematics/gap_fill.py` (`hermite_gap` — trou d'une trajectoire comblé en courbe, porté des
> fantômes du cam_analyzer le 2026-10-05, employé aussi par l'interpolation des détections de
> l'anonymizer) et `geometry/shapes.py` (`box_iou`, domicile unique de l'IoU de boîtes, même date ;
`box_centre_inside`, « cet objet appartient à ce contenant » par son centre — la règle du banc de
rappel du model_manager, qui la lit, et des relations d'une description de l'anonymizer,
2026-11-25) ; `geometry/depth_geometry.py` (`masked_depth`, la profondeur médiane sous un objet
qui ne touche pas le sol — visage, plaque —, à côté du `contact_depth` du cam_analyzer, cataloguée
elle ; lue par la qualification de l'anonymizer, 2026-11-25 : 96 % des paires bien classées contre
90-93 % au contact, sur ses images).

Deux `binding` cohabitent dans le MÊME `FUNCTION_CATALOG` :
- **`pure`** — signature `(données_typées, params) → données_typées`, chaînable direct. Défaut pour
  toute nouvelle fonction. Ex. les 4 fonctions de conduite portées (`wama_data/functions/driving/`).
- **`app`** — couplée à une app (lit/écrit la session/BDD via une passe Celery). **Cataloguée** (capacités
  déclarées, `impl` = chemin d'implémentation) ~~mais **pas encore chaînable**~~ — **chaînable depuis le
  2026-09-09** (corrigé le 2026-09-15) : c'est un nœud exécutable du studio, dont `impl` est lancée avec
  les réglages du nœud puis suivie comme un job (`studio/tasks.py`, dispatch sur le kind). Le portage
  vers `pure` reste une option au cas par cas (via un adaptateur de ports), plus une condition du chaînage.

**Inventaire — SOURCE VIVANTE, pas de liste figée ici.** `FUNCTION_CATALOG` après `load_all()`,
ou la page `/model-manager/functions/`. **Mesuré le 2026-09-07 : 58 fonctions (20 app-bound)** —
et le corpus `manifests/functions/` en porte autant depuis `a845de66`.

> ⚠ Ce chiffre date la mesure, il n'est **pas un critère**. La liste nominative qui vivait ici
> annonçait « 19 fonctions » — elle datait du 2026-07-22 et n'a jamais suivi les ajouts
> (profondeur, géo, marquages monde…), soit un tiers du catalogue réel. Même maladie que les
> compteurs de conformité recopiés : **un chiffre ne vit qu'à UN endroit**. Recompter avec
> `load_all()` plutôt que relire cette ligne.

**Checklist à l'ajout d'un traitement (toute app)** :
1. Écrire un `FunctionSpec` (key, name, description, category, tags, inputs/outputs typés, params).
2. `binding='pure'` si possible (impl dans `wama_data/`), sinon `'app'` + `impl` + `app`.
3. `register(spec)` (import chargé via l'`apps.py::ready` de l'app) → il apparaît au catalogue.
4. Types d'E/S pris dans le vocabulaire admis (`app_registry.known_port_types()`) ; étendre une
   taxonomie AVANT d'inventer un type. ⚠ **Ce vocabulaire en réunit TROIS** (précisé le
   2026-09-16, après un test qui n'en admettait qu'un et rendait rouge le port `image` de
   `studio.image_to_3d`) : les types de DONNÉE (`data_types.known_types()`, §3), les NATURES
   média (`MEDIA_CATEGORIES`) et les jetons de RÔLE (`ROLE_TOKENS`, ex. `prompt`). C'est le
   couple (nature, rôle) du recadrage du 2026-08-30 — pas une fusion des taxonomies, qui
   reste un geste à part (`WAMA_APP_GENERATION_ROUTE §S2bis.6bis`, item B).
5. **Une fonction `pure` qui déclare un port d'ENTRÉE s'écrit en DEUX ÉTAGES** — patron
   `geometry/placement_metrics.py`, repris par `geometry/ego_rotation.py` :
   - un **noyau** sur structures Python ordinaires (listes, tuples, dicts) — testable et
     utilisable hors serveur, sans pandas ni Django ;
   - un **wrapper** `f(entrée: TypedFrame, *, params…) -> TypedFrame`, et **c'est LUI que `fn=`
     désigne**. La valeur d'indicateur va dans la table, le diagnostic dans `meta`.

   > ⚠ **Pourquoi c'est une règle et pas un style.** `wama_data/view.py::apply()` appelle
   > `spec.fn(entrée_typée, **params)` et range le retour comme un `TypedFrame`. Un `fn` qui
   > pointe le noyau (tuples → dict) casse donc à l'EXÉCUTION, alors que `can_connect` répond
   > oui et que le catalogue l'affiche comme chaînable. Le défaut a été introduit le 2026-09-04
   > et rattrapé le jour même — mais **rien ne le voyait** : ni `manage.py check`, ni la suite.
   > D'où le contrôle `tests_catalogues.py::FunctionCatalogConformiteTest` (4ᵉ registre
   > déclaratif, il n'en avait aucun), qui vérifie aussi que **les clés de `ParamSpec` sont
   > acceptées en mots-clés par la signature** — il a trouvé du premier coup 3 spécifications
   > (`coding_replay`/`coding_events`/`coding_segments`) déclarant `protocol` pour un paramètre
   > nommé `protocole` : `TypeError` garanti à l'exécution, invisible jusque-là.

## 7quater. RÉFÉRENTIELS GÉO — qui alimente le port `road_map`, et pourquoi trois (2026-09-04)

> Règle du domaine (posée 2026-07-28) : **ce qu'un référentiel public publie en VECTEUR ne se
> détecte pas visuellement.** Elle valait pour les bâtiments IGN ; elle vaut aussi pour la
> sémantique de carrefour, que l'IGN ne publie pas et OSM si.

| source | fonction | ce qu'elle apporte, et elle SEULE |
|---|---|---|
| tracé de projet (CSV WKT, export MyMaps) | `driving.gps_map_match.load_road_map_csv` | le découpage en sections **voulu par l'étude** — fourni avec le projet, jamais dérivable d'une base |
| **BD TOPO** (WFS IGN) | `geo.ign_road_map` | la GÉOMÉTRIE autoritative : tronçons au décimètre, largeur de chaussée, sens. France seule |
| **OpenStreetMap** (Overpass) | `geo.osm_road_map` + `geo.osm_control_nodes` | la **SÉMANTIQUE** : `stop`, `give_way`, `traffic_signals`, `crossing`, `maxspeed`, `lanes` — et la couverture **hors de France** |

Les trois ne se remplacent pas : elles répondent à des questions différentes. Le port `road_map`
est leur dénominateur commun ; `osm_control_nodes` sort en `table` parce que ce sont des POINTS,
type que la taxonomie ne nomme pas encore (écart signalé, pas masqué).

**⚠ Les conventions d'axes des deux référentiels sont OPPOSÉES et silencieuses.** Le WFS IGN
attend son bbox en `lon,lat` et rend ses géométries en `(lon, lat)` ; Overpass attend
`(sud, ouest, nord, est)` et rend `lat`/`lon` NOMMÉS. `ign_road_map` inverse donc, `osm_road_map`
n'inverse pas — et ajouter une inversion « par symétrie » serait le bug. Aucune de ces erreurs
ne lève d'exception : elles déplacent le référentiel de ~1 000 km et le map-matching rend
simplement `section_id=None` partout. C'est ce que testent
`tests_ign_vector.InversionDesAxesTest` et `tests_osm_vector.AxesOverpassTest`, en vérifiant le
RÉSULTAT du chaînage et non la forme des données.

**Les fonctions s'exportent en manifestes (2026-09-05).** Le kind `function` (`wama/common/
manifests/builtin/function.py`) enveloppe le `to_dict()` d'une `FunctionSpec` ; il existait sans
jamais être exporté. `manage.py manifest_export --kind function` écrit TOUT le `FUNCTION_CATALOG`
dans `manifests/functions/` (fonctions système, `pure` + `app` — les `UserFunction` restent des
données en base). Le test `tests_catalogues.FunctionCatalogConformiteTest
.test_toute_fonction_du_catalogue_s_extrait_en_manifeste_VALIDE` atteste la moitié registre →
manifeste pour chaque entrée ; le retour manifeste → registre n'existe que pour `binding=user`
(les fonctions système vivent dans le code : leur write-back serait du code-gen, refusé).

**Leçon de manifeste (corrigée le 2026-09-04).** `ign_roads` et `road_branches` déclaraient tous
deux produire `road_map` alors qu'ils rendent `coords` en (lon, lat) dans une liste de dicts —
`can_connect` répondait donc **oui** à un chaînage que rien ne pouvait honorer. Ils sont repassés
en `table`, et seules les fonctions qui servent réellement la forme du port le déclarent.
**Un manifeste qui promet un port qu'il ne sert pas est pire qu'un port absent** : il fait
construire une chaîne qui échoue en silence.

## 7ter. BORNAGE fonction / librairie / plugin (arbitrage Fabien, 2026-08-19)

> Point d'entrée de la réflexion « monde DATA » ouverte le 19/08 (modèle **BIND** : charger à chaud
> des plugins de visualisation/traitement TOUS SYNCHRONISÉS pendant une session d'analyse — « je
> veux aussi analyser le cardiaque »). Le cadre complet du monde data fait l'objet d'un document
> dédié — **[`WAMA_DATA_WORLD.md`](WAMA_DATA_WORLD.md)**, ouvert le 2026-08-19 (couche temporelle,
> sessions, briques d'interface, format `.trip`, intégration BIND/pynd) ; **cette section ne fixe QUE
> le bornage des objets**, pour qu'il ne soit pas re-débattu à chaque fois.

**La limite n'est PAS la taille.** C'est le piège qui a déclenché la discussion (« une fonction
mathématique simple est une fonction, mais mon traitement cardiaque agrège 6 traitements — est-ce
encore une fonction ? »). Le formalisme WAMA borne déjà par le **mode de consommation** :
`library` exige un nom + une version + des dépendances (« *une library sans version n'est pas
installable* », `manifests/builtin/library.py`), `FunctionSpec` exige des ports typés. Ni l'un ni
l'autre ne parle de volume.

> ⚠ **2026-12-01 (décision de Fabien)** : le bornage ci-dessous reste, mais le kind `plugin` est
> destiné aux EFFETS et INSTRUMENTS externes que l'utilisateur ajoute (VST3, LV2, LUT…), chargés
> par un hôte ; les vues synchronisées d'une session sont des BRIQUES D'INTERFACE des surfaces
> (`registerBrick`), plus des plugins (`WAMA_MANIFEST_SPEC.md §6bis`, `WAMA_CONCEPTS.md`).

> **Règle universelle : on ne classe pas ce qu'une chose EST, on déclare comment elle se CONSOMME.**

| Question (falsifiable) | Oui → | Nature |
|---|---|---|
| Appelable avec des entrées typées → sorties typées, **sans session ni UI** ? | `function` | unité de **calcul** |
| Identité de livraison propre — **nom + version + dépendances** — qu'on installe ? | `library` | unité d'**installation** |
| Se **branche** dans un hôte via un point d'extension déclaré, chargeable **à chaud** par l'utilisateur ? | `plugin` | unité de **montage** |

**Les trois ne s'excluent pas — ce sont des ANGLES, pas des cases.** Le traitement cardiaque est
les trois à la fois : 6 **fonctions** (détection de pics, correction, intervalles RR, rythme…),
chacune chaînable seule dans le studio ; **une librairie** si elle porte ses propres dépendances
et son cycle de version ; **un plugin** pour l'usage « clic bouton » synchronisé en session.
Vouloir un classement EXCLUSIF est précisément ce qui produit les mauvais bornages.

**Appartenance = RELATION, jamais contenance** (précision Fabien) : une fonction reste déclarée au
`FUNCTION_CATALOG` même quand une librairie la regroupe. La librairie ajoute l'écosystème
d'intégration (dépendances, vocabulaire partagé, défauts, adaptateurs) qui rend les fonctions
exploitables par un plugin sans réécrire la glu à chaque fois. Une fonction « dans » une librairie
au sens où elle y disparaîtrait casserait le chaînage studio.

**Ce qui justifie le kind `plugin`** — trois propriétés qu'aucun autre kind ne porte :
1. **un point d'extension** (où ça se branche : canvas studio, axe d'une session data, slot de card) ;
2. **la session partagée** : contrat de synchronisation avec les **pairs co-chargés** (ni fonction
   ni librairie n'ont de pairs) ;
3. **des contributions UI déclarées** (vues, actions, params exposés). Une fonction n'a pas d'UI
   propre : la sienne est DÉRIVÉE de ses ports.

⚠ **Garde-fou anti-fourre-tout** : sans AUCUNE des trois, ce n'est pas un plugin — c'est une
fonction ou une librairie mal nommée. Et **un plugin ne CONTIENT pas de traitement, il en
RÉFÉRENCE** (prolonge §7bis) : sinon il devient une boîte noire et l'héritage studio tombe.

**Inspiration des écosystèmes** (question Fabien « comment GitHub distingue-t-il ? ») : GitHub ne
distingue RIEN — un dépôt est un dépôt. La distinction se fait dans les **registres** (PyPI/npm :
manifeste = nom + version + dépendances + points d'entrée) et les **marketplaces** : un plugin
pytest est un paquet ordinaire qui déclare `entry_points={"pytest11": …}`, une extension VSCode
déclare `contributes` + `activationEvents`. D'où la formule retenue :
**plugin = librairie + point d'extension déclaré (+ contributions UI)**.

**Dimensionnement — aucun objet intermédiaire à inventer.** Des fonctions qui partagent un domaine
sans dépendance ni cycle propres restent des fonctions groupées par `category`/`tags` (champs qui
existent déjà). Elles deviennent une librairie le jour où elles tirent leurs propres dépendances.
Test factuel, pas jugement de taille.

**Studio & profils de pipeline** : un plugin qui DÉCLARE ses fonctions les fait entrer au
`FUNCTION_CATALOG` → elles apparaissent au canvas sans code studio spécifique (héritage de
capacités déjà acté). Une chaîne de plugins enregistrée comme profil réutilisable = le kind
**`pipeline`** existant (`requires` → plugins), `project` par-dessus pour la portée.

**Horizon : auto-instanciation de plugins** (objectif LONG TERME, explicitement pas un chantier).
Transposition de l'auto-génération d'apps du monde média. Le banc codegen du 13/08 a montré que les
écarts décisifs sont des **trous de MATIÈRE**, pas de modèle — un générateur invente ce qu'on ne
lui décrit pas. Prérequis à garder en tête AVANT d'y prétendre :
1. tout traitement déclaré (§7bis) — déjà la règle ;
2. le manifeste `library` doit porter l'**inventaire** des fonctions exposées avec leur
   VOCABULAIRE (unités, noms de champs attendus), pas seulement leurs signatures ;
3. **la vue doit devenir déclarative** — décrite par ce qu'elle CONSOMME (axe x, séries, unités,
   axe de synchronisation), pas par son code de dessin. C'est le vrai verrou : côté média l'UI est
   générée parce que `param_schema` + ports existent ; l'équivalent « vue de données » n'existe pas ;
4. l'axe de session doit être un **contrat explicite** (souscription), sinon aucune synchronisation
   générique n'est possible.
⚠ Ne pas spécifier la « vue déclarative » dans l'abstrait : la route média n'a gagné sa généralité
qu'APRÈS 10 apps réelles. Écrire 2-3 plugins d'abord, extraire ensuite (règle du 2ᵉ consommateur).

## 8. Reste à trancher (quand on implémentera)

- ✅ TRANCHÉ (2026-07-20, c3b009c) — représentation runtime : wrapper **`TypedFrame`**
  (DataFrame + `data_type` + `meta`), cf. `common/catalog/data_types.py:164`, consommé par les
  fonctions (`placement_metrics` retourne un `TypedFrame(DataType.SCALAR)`).
- ~~Persistance des chaînes (comme les graphes studio) + exécution (réutiliser Celery + le scheduling
  par `cost`).~~ ✅ **TRANCHÉ** (corrigé le 2026-09-15) : une chaîne est un manifeste `pipeline` (D13,
  nœud `function` codé le 2026-09-09) ; l'exécution est celle du **moteur commun** de pipeline
  (réunion de l'exécuteur du studio, du squelette de tâche et du suivi de passes) —
  `WAMA_APP_GENERATION_ROUTE.md §10.6` point 4.5.
- Registre : exposé via la page catalogue `/model-manager/functions/` + le kind manifeste
  `function` (repli `UserFunction`). **Reste ouvert** : exposition `tool_api` pour que
  l'assistant IA propose/enchaîne des fonctions.

## 8bis. L'ÉDITEUR DE CODE du Calculator — une fonction `user`, rien de plus (Fabien, 2026-09-16)

> **Ce qui est nouveau est l'ÉDITEUR, pas le formalisme.** L'utilisateur **nomme** sa fonction et
> n'écrit **que son code** (le champ `impl`) — à la main ou **généré par le LLM**. Ports typés,
> `params`, catégorie, visibilité et portée suivent le formalisme de ce document ; la fonction entre
> au registre (`UserFunction`, `binding: user`), s'exporte et se ré-importe par le kind `function`
> (`manifests/builtin/function.py:114-198`, tag `_manifest-gen`, réversible), et devient **appelable
> dans un pipeline comme n'importe quelle fonction**.

- **Où** : dans le **Calculator**, ouvert depuis une card du **Data Analyzer** (surface « page
  dédiée » de `WAMA_DATA_WORLD §11.8 ①`). On crée/édite, on applique à sa card, puis on promeut au
  lot (garde-fou : entrées requises ⊆ ∩ des catalogues des filles).
- **Ce qui manque dans le CODE** (mesuré le 2026-09-16 — le formalisme, lui, est complet) :
  1. `Binding` ne déclare que `PURE` et `APP` (`common/catalog/function_catalog.py:208-212`) — pas
     de `USER`, alors que le kind manifeste et `UserFunction.to_dict()` l'emploient déjà ;
  2. une `UserFunction` n'est **jamais fusionnée au `FUNCTION_CATALOG`** — ses seuls lecteurs sont
     l'admin, le kind `function` et la page catalogue (`model_manager/views.py:2122-2125`) — donc
     l'exécuteur de pipeline refuse sa clé (`studio/tasks.py:463-465`). ⚠ La docstring du modèle
     annonce pourtant « fusionnée au catalogue par le filtre des catalogues (`catalogue_visible_to`) »
     (`common/models.py:913-919`, relu le 2026-10-31) : ce filtre est celui de la PAGE catalogue, pas
     du `FUNCTION_CATALOG` — pour l'exécution, c'est une INTENTION, pas un état ;
  3. `impl` est un **chemin** pour une fonction d'app (`function_catalog.py:224`) et le champ du
     modèle porte « référence/code (à venir) » (`common/models.py:930`) : pour une fonction
     utilisateur, `impl` EST le code, et rien ne l'exécute.
- **La seule décision à prendre** : comment exécuter ce code (bac à sable Python, runtime MATLAB,
  droits, quotas, dépendances autorisées) — `WAMA_APP_GENERATION_ROUTE.md §10.6`, décision ouverte n°7.
- Croisement avec le RAG (fonctions descriptibles → héritage université→labo→équipe→user).
