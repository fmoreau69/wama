# INPUT_MODEL_MATCHING.md — Card d'entrée ↔ modèles : le mécanisme d'appariement

> **Le nœud (Fabien, 2026-07-03)** : la card d'entrée doit porter TOUTES les entrées possibles de
> l'app (prompt — vide = génération aléatoire —, fichiers batch, fichier de référence, médiathèque).
> Question stratégique : le CHOIX DU MODÈLE pilote-t-il les entrées affichées, ou les ENTRÉES
> FOURNIES filtrent-elles les modèles ? Exigences : global (toutes apps + studio), naturel, guidé
> sans bloquer, réversible et COMPRÉHENSIBLE (retirer la référence doit visiblement « rouvrir »
> les modèles).

## 1. Ce que font les meilleures apps du domaine (état de l'art)

| App | Pattern |
|---|---|
| **Suno / Udio** (musique) | UNE box de composition ; **ajouter un audio** (cover/extend) **reconfigure les options** — l'entrée pilote. L'audio ajouté = vignette retirable. |
| **Midjourney** | prompt + refs d'images GLISSÉES = enrichissement ; le « modèle » (version) est un réglage séparé jamais bloquant. |
| **Kling / Pika / Runway** (vidéo) | déposer une image **bascule automatiquement** en image-to-video, avec feedback visible du mode. Entrée-d'abord. |
| **ComfyUI** (nœuds) | **typage par connexion** : brancher un type d'entrée filtre les nœuds compatibles — exactement le choix déjà acté pour le studio WAMA. |
| **ChatGPT / Claude** (pièces jointes) | on attache n'importe quoi, le système s'adapte ; les capacités gatent les traitements. |
| **Canva / CapCut** | partir de l'asset → les outils proposés se filtrent. |

**Constat** : l'industrie a convergé vers **« entrée-d'abord »** (*bring your stuff, the tool adapts*),
MAIS jamais en **cachant** les options — en les **désactivant avec explication**.

## 2. LA DÉCISION : bidirectionnel, ancré entrée-d'abord

Ni (A) pur ni (B) pur — les deux directions se rencontrent, avec une dominante :

### Direction principale — les ENTRÉES filtrent les modèles (B)
- Chaque entrée fournie apparaît en **CHIP retirable** (vignette + ✕) dans la card.
- Un modèle incompatible avec les entrées fournies n'est **PAS caché** : il est **désactivé avec la
  raison** (option grisée + tooltip « Incompatible avec votre fichier de référence »).
- Une ligne d'état explicite la causalité : *« 3 modèles désactivés par la mélodie de référence —
  retirez-la (✕) pour les retrouver »* → **réversibilité comprise d'un coup d'œil**.

### Direction complémentaire — le MODÈLE éclaire les entrées (A)
- Sélectionner un modèle qui **attend** une entrée (Melody → mélodie) ne bloque pas : le **slot
  correspondant s'allume** (badge « requis »/« recommandé », pulse discret) avec le texte déclaré
  (« Ce modèle suit une mélodie de référence — ajoutez un audio »).
- Le lancement sans l'entrée requise = bouton désactivé avec la raison (jamais d'échec silencieux).

### Invariants UX (les garde-fous du « guidé sans bloquer »)
1. **Ne jamais cacher, désactiver + expliquer** (statut visible, pas d'impasse).
   Trois déclarations du schéma, une par CAUSE : le MODÈLE choisi ne lit pas le réglage → `cap_from`
   (`mode: 'reads'`) ; l'ÉLÉMENT n'en relève pas → `applies_if` (2026-12-04 : le débruitage d'une vidéo —
   condition de la grammaire `show_if` sur une colonne de l'élément, et sa `reason`) ; un AUTRE RÉGLAGE le
   commande → `show_if`, qui cache. `applies_if` se juge au serveur (`param_schema.unserved_settings`) : la ⚙
   et le volet grisent la ligne et disent la raison (`data-unserved`), celle d'un lot seulement si AUCUNE
   fille ne le sert ; ni pastille ni ligne de détail ; la valeur de l'utilisateur est gardée.
2. **Cause → effet visible** : chaque restriction pointe l'entrée qui la cause ; le ✕ de la chip
   est l'annulation évidente.
3. **Divulgation progressive** : la card montre les *affordances* (prompt, + fichier, référence,
   médiathèque) légères — pas tous les champs conditionnels dépliés.
4. **Prompt vide = explicite** : placeholder « Vide = génération aléatoire (le modèle improvise) ».
   → *2026-12-25 : « Ajouter à la file » et « Lancer » sont grisés tant que RIEN n'est donné, dans toutes les
   apps (Fabien : « de nouveau actifs même sans fichier déposé »). La consigne que l'app exige s'efface
   devant une MATIÈRE — une image, un morceau, des paroles donnés sans un mot suffisent
   (`app_registry.entry_form`, `needs`). Le prompt vide reste donc permis AVEC une autre entrée ; tout vide, il
   ne se lance plus depuis la card (la vue du composer l'accepte encore ; mesuré : 40 générations sans prompt
   sur 89, aucune sans rien).*

## 3. Architecture déclarative (globale — rien par app)

Tout existe déjà en germe ; il manque UNE couche d'appariement :

| Élément | Où (existant) | Ajout |
|---|---|---|
| **Slots d'entrée** d'une app | `APP_MODES` + `INPUT_TYPES` (ports work/reference/prompt — déjà consommés par `studio_node_ports`) | déclarer composer (prompt, batch, `reference_melody`: accept audio, port reference) |
| **Besoins des modèles** | `AIModel.capabilities` (canonique) | nouveau vocabulaire : `inputs_required` / `inputs_optional` (ids d'INPUT_TYPES). Ex. musicgen-melody : `inputs_optional: ['reference_melody']`… ou `required` selon le comportement réel |
| **Rendu des slots** | `_new_item_card` | slot « référence » paramétrable (chip + accept + médiathèque) |
| **Appariement** | — | **nouvelle brique `wama-input-match.js`** : état = {entrées fournies} × {modèle choisi} → désactive/raisonne les options (extension du pattern `WamaModelCaps`), allume les slots, gère la ligne d'état |
| Studio | `studio_node_ports` (typage par connexion) | consomme les MÊMES déclarations — cohérence card ↔ nœud garantie |

**Chaîne** : INPUT_TYPES/APP_MODES (slots) + capabilities (besoins) → `wama-input-match` (logique) →
card commune + select modèle (surfaces). Zéro hardcode par app ; composer = pilote.

## 4. Plan d'implémentation (pilote composer)
1. Vocabulaire : `inputs_required/optional` ajoutés à `CANONICAL_CAPABILITIES` + déclarés sur les
   4 modèles composer (melody seul avec référence). `INPUT_TYPES` += `reference_melody`.
2. `APP_MODES['composer']` déclaré (slots : prompt, batch_file, reference_melody).
3. `_new_item_card` : slot référence (chip/accept/médiathèque) piloté par paramètre.
4. Brique `wama-input-match.js` (désactiver+raison, allumer slot, ligne d'état, réversibilité).
5. Composer : retirer le `melodyGroup` hardcodé du volet (remplacé par le slot de card déclaré) —
   la « disparition » actuelle devient sans objet.
6. Étendre : imager (image de référence img2img — même mécanique), puis studio (mêmes ports).

## 5. État mesuré (2026-08-17 — adoption SOLDÉE)

| Surface | État |
|---|---|
| `wama-input-match.js` | ✅ commune ; **crochets déclaratifs de slot non-fichier** (`isProvided`/`describe`/`clear`, 17/08 — 1er cas : voix clonée du synthesizer choisie dans un `<select>`) |
| **Côté serveur** | ✅ brique `common/utils/input_match.py` (17/08) : `input_match_meta(source, key=)` (meta du CATALOGUE par `AIModel.source`, re-clé par app), `auto_entry()` (pseudo-choix « auto »), `input_labels()` — extraite de composer/imager au moment de l'adoption ×7 |
| Brique **câblée** (grille `input_match_ui`) | ✅ **8/8 applicables** : composer, imager, synthesizer (grisage RÉEL : voix clonée → bark/kokoro grisés + chip ✕), enhancer (2 selects, un par domaine), transcriber, reader, anonymizer (+ converter N/A sans moteur IA) |
| **describer, avatarizer** | **N/A mesuré** (verdict Fabien 17/08, gate commun `_has_engine_select`) : aucun sélecteur de modèle — describer route AUTO par type de média, avatarizer = MuseTalk fixe. Pas d'hôte → pas de grisage exigible. ⚠ Mise à jour 2026-08-28 : le pipeline texte→TTS→avatar est REVENU dans l'avatarizer (mode DÉRIVÉ des entrées, MODES_QUEUE_UX §2bis) — le N/A tient tant que MuseTalk reste le seul moteur d'ANIMATION ; le « Modèle TTS » de la modale n'est pas un sélecteur de moteur d'app (la voix vient de la brique synthesizer). Si un 2ᵉ moteur d'animation arrive (EchoMimicV3, StableAvatar…), le verdict ROUVRE automatiquement (gate mesuré). ⚠ **Dépassé (relevé le 2026-10-31)** : les deux adoptent la brique — describer (`describer/index.html:151-167`, `WamaInputMatch.modalitySlot`, §6.12, 2026-10-13), avatarizer (`avatarizer/js/index.js:470-509`, `wireTtsMatching`, §6.7, 2026-09-13/24). Compte 10/10 ou N/A à remesurer par `input_match_ui`. |

> ⚠ **2026-08-31 — ces re-clés sont une CICATRICE, pas une pièce d'architecture.** Elles n'existent
> que parce que les valeurs d'option des selects ne sont PAS les clés du catalogue : les apps
> peuplent leur liste depuis une constante en dur (mesuré : **1 app sur 10** dérive ses options du
> catalogue). Quand la dernière jambe sera câblée — options tirées du catalogue, filtrées par
> CAPACITÉ — il n'y aura plus rien à re-clé et cette table disparaîtra. Le mécanisme d'appariement
> lui-même (bidirectionnel, 8/8) n'est pas concerné : il est *simplifié*, pas remis en cause.
> Route, mesure et ordre de portage : `WAMA_APP_GENERATION_ROUTE.md §F4b`.

Re-clés par app (l'accesseur PRIME, jamais de déduction) : synthesizer `ENGINE_CATALOG_KEYS`
(xtts_v2↔coqui-xtts), enhancer suffixe `_fp16` (stems ONNX), transcriber
`_backend_for_model_key` (qwen3-asr-* → qwen_asr), anonymizer valeurs d'option `type/fichier`
(double clé, même contrat que `_model_help_meta`).
*(Corrigé le 2026-10-31, mesuré : l'enhancer n'a plus de re-clé — clés du catalogue = valeurs
d'option, artefact `_fp16` retiré à la découverte, `enhancer/views.py:212-215` ; l'anonymizer re-clé
seulement en ôtant la source de l'identifiant du catalogue, `anonymizer/views.py:812`
(`mk.split(':', 1)[-1]`), et `_model_help_meta` est RETIRÉ le 2026-09-27 (`views.py:826`). Restent
synthesizer `ENGINE_CATALOG_KEYS` (`synthesizer/views.py:220-221`) et transcriber
`_backend_for_model_key` (`transcriber/backends/manager.py`).)*
**2026-09-29 — l'imager n'a plus rien à re-clé** : ses deux selects sont servis par le catalogue en
clés entières, et sa méta d'appariement est lue sur le même domaine (`input_match_meta(task=…)`,
image et vidéo réunies) — la meta et le select parlent enfin la même clé (`ROUTE §F4b` étape ⑥).
**2026-09-30 — le transcriber non plus** : son select est servi au grain MODÈLE en clés entières
(`task=transcription`), sa méta lue sur le même domaine, et `_backend_for_model_key` ne traduit plus
par sous-chaîne — il RÉSOUT par le catalogue (`ROUTE §F4b` étape ⑦). Les anciens noms de moteur
(`qwen_asr`…) sont une donnée de compatibilité déclarée (`LEGACY_ENGINE_MODELS`), pas une re-clé.

Pour les apps à FILE (fichiers consommés au dépôt), la direction VIVANTE est MODÈLE→ENTRÉES
(ligne d'état sous le select) ; le grisage entrée-d'abord s'activera avec les slots RETENUS
(références). Le serveur (`matches_inputs()`) et l'UI partagent la même déclaration catalogue :
le grisage d'une entrée et l'exclusion d'un modèle disent la même chose.

---

## 6. LES QUATRE AXES D'ENTRÉE — et l'auto-adaptation aux modèles (2026-09-10)

> Section née d'une question de Fabien : *« la solution est l'auto-adaptation de la card
> d'entrée aux capacités des modèles d'une application. Sinon, à l'ajout d'un nouveau modèle
> proposant plus de modalités d'entrée, on sera bloqué. »* Elle ne décide rien de neuf : elle
> SÉPARE ce qui était mélangé, et rend implémentable une règle déjà écrite.

### 6.1 Le mélange qui bloquait

`INPUT_TYPES` confondait **quatre axes orthogonaux**. C'est ce qui rendait toute discussion
« travail vs référence » insoluble : on cherchait à faire trancher par une catégorie ce qui
relève de trois autres plans.

| axe | ce qu'il décrit | où il vit |
|---|---|---|
| **A — jeton d'entrée** | ce que l'ÉLÉMENT consomme (`prompt`, `work_image`, `reference_melody`…) | `INPUT_TYPES` |
| **B — modalité** | comment un fichier ATTEINT un slot (import, médiathèque, url, live) | `input_slots` → `mods` |
| **C — voie** | par où le fichier entre dans WAMA (13 lignes mesurées) | `MEDIA_STORAGE_TIERING §8.2` |
| **D — lot** | un GESTE qui crée N éléments — **jamais un port** (décision Fabien 05/09) | brique batch commune |

**Retiré le 2026-09-10** : `prompt_file` (axe D déguisé en axe A — libellé « Fichier de prompts
(batch) »). Il était de surcroît INERTE : `studio_node_ports` ne retient des `inputs` d'une app
que les jetons `port == 'reference'`, donc un jeton `travail` déclaré là était ignoré en
silence. imager et composer le déclaraient ; ni port ni slot n'en sortait.
**Restent à traiter** : `url` (axe B — déjà présent dans `mods`) et `negative_prompt` (réglage,
`port: None`).

### 6.2 Ce que dit l'état de l'art — et ce qu'il ne dit pas

| outil | modèle d'entrée |
|---|---|
| **ComfyUI** | `INPUT_TYPES()` → `{required, optional, hidden}`, chaque entrée = `(TYPE_DE_DONNÉE, options)`. **Aucune catégorie travail/référence** : le rôle est porté par le NOM du socket |
| **diffusers** | trois paramètres NOMMÉS distincts : `image` (init, transformé), `ip_adapter_image` (style, conditionne), `control_image` (structure) |
| **Suno** | prompt de style + paroles + audio, **rien n'est bloquant** ; le rôle de l'audio dépend du MODE (« Add Vocals » = travail ; style = référence) |

**Conclusion opératoire** : la distinction travail/référence est RÉELLE (diffusers la nomme),
mais ce n'est pas un axe de STRUCTURE. Un onglet de card = **un jeton nommé**, pas une
catégorie. `group` est rétrogradé au rang d'ATTRIBUT, utile à deux choses et deux seulement :
le bind de la preview d'entrée (`WAMA_MANIFEST_SPEC §141-147` — jamais sur une référence) et
l'ordre des onglets.

⚠ **Corollaire qui règle le cas « deux références de rôles différents »** (style + décor) :
deux jetons nommés, deux onglets, deux libellés. Le système est universel *parce qu'*il nomme
au lieu de catégoriser. Aucune règle nouvelle n'est requise.

### 6.3 La règle d'auto-adaptation — déjà écrite, ~~pas encore implémentée~~ ✅ implémentée le 2026-09-10 (§6.5 P1-P3)

> *(Titre corrigé le 2026-10-31, mesuré : `studio_node_ports` consomme `app_input_ports` —
> les deux dans `app_registry.py` —, lu par `input_slots` (`wama_actions.py`). Le
> paragraphe « Ce qui manque… » ci-dessous est le constat du 2026-09-10 au matin.)*

`app_modes.py` la porte depuis l'origine : **slots d'une app = ses `inputs` de niveau APP ∪
l'union des `inputs_required`/`inputs_optional` de ses MODÈLES**. Mesuré le 2026-09-10 : le
vocabulaire est peuplé sur **100 % des modèles d'app** (48/48 anonymizer, 12/12 imager, 5/5
composer, 9/9 enhancer…), et **aucun jeton employé par un modèle n'est absent d'`INPUT_TYPES`**.

Ce qui manque est le CONSOMMATEUR : `studio_node_ports` dérive encore le port travail des
catégories grossières d'`APP_CATALOG.input_types`, d'où un port FANTÔME chez l'imager
(`work[image]` alors que l'app déclare `reference_image`). Trois mesures indépendantes le
confirment : la card v4 le rend en `data-wama-depot=attache`, `GENERIC_APPS` écrase la
dérivation par `primary_input='prompt'`, et `studio_redundancy('imager')` sort en
`narrowed_by_declaration` avec l'`io_scope` « le port image (i2i/référence) de la card n'est
pas exposé au nœud ».
*(Trace datée. Depuis le 2026-12-24 l'imager a un nœud du Studio PAR DOMAINE — `imager.image`,
`imager.video` —, aux ports de la card de son domaine : `ROUTE §10.6 4.5`, bloc « ⑦ ».)*

**L'obligation reste au runtime** : l'union dit quels slots EXISTENT, `wama-input-match` dit
lesquels sont OBLIGATOIRES selon le modèle choisi (`matches_inputs`). Un slot requis par un
seul modèle est OFFERT, pas imposé.

### 6.4 La card v4 implémente déjà la bonne forme

Vérifié au gabarit et au navigateur : section **prompt** au-dessus, hors onglets (`input_slots`
fait `if group == 'prompt': continue`) · un **onglet par port fichier**, chacun portant TOUTES
ses modalités **dont son propre champ URL** — ce qui lève l'ambiguïté « cette URL, c'est un
prompt, un travail ou une référence ? » sans recourir à la chronologie · un onglet **live** ·
la **barre de lot** hors ports. Le studio en fait autant, avec le prompt en socket connectable
(nœud source « Batch de prompts »). **Aucun conflit studio ↔ card v4.**
⚠ *Précisé le 2026-09-30* : vrai des ports AFFICHÉS, faux des ports LUS — le runner n'en
transmettait qu'un. Convention « port = argument du même nom de l'outil » et reste à porter :
`WAMA_APP_GENERATION_ROUTE §10.6` (encadré du point 4).
⚠ *Rectifié le 2026-10-20* — le paragraphe ci-dessus est dépassé sur trois points :
- la **barre de lot** est devenue l'onglet du **fichier de lot** (2026-09-29, `CARD_DESIGN
  §11.11`), tenu à droite des ports, jamais déclaré parmi eux ; le LOT, lui, naît aussi de
  plusieurs fichiers de travail (`CARD_DESIGN §11.11 G`) ;
- le nœud source « Batch de prompts » a été **retiré** du Studio : le moteur ne savait pas faire
  circuler un lot ;
- donc « le studio en fait autant » était faux. Les sources du Studio (« Texte », « Médias
  importés ») n'offrent ni les modalités par port, ni plusieurs fichiers, ni le fichier de lot.
  La réponse décidée est de rendre la v4 ELLE-MÊME dans le Studio — card d'entrée universelle
  et cards simplifiées : `STUDIO_VISION.md §Entrées du Studio`.
- *2026-10-21* — l'appariement y suit : la modale du Studio relie la card au select de modèle de
  son volet (`input_match.card_match`). Règle écrite à cette occasion : **un select ne juge que les
  ports qu'au moins un de ses modèles nomme** — un port qu'il ne nomme pas alimente un autre
  moteur ou une autre étape, et le juger grisait tous les modèles du select.
- *2026-11-06* — les pages GÉNÉRÉES d'une app (bac à sable) suivent aussi : la vue d'index lit la
  même `card_match`, le gabarit appelle `WamaInputMatch` sur le select du volet et les ports de la
  card v4 (`views_gen`, `templates_gen`, garde `tests_codegen_templates.GeneratedInputMatchTest` ;
  `ROUTE §11 #41`). Mesuré sur la page servie : appariement réel sur six jumelles ; describer_01
  n'apparie rien — sa source apparie les MODALITÉS de sa cascade de vision, que `card_match` ne lit
  pas. ⏳ **Le câblage JS est écrit deux fois** — `wama-studio-entry.js` (`wireMatch`) et le gabarit
  généré : trouver le select du champ, construire les slots des ports jugés, appeler `init`. Sa
  place est la brique (`wama-input-match.js`), adoptée par les deux ; non fait le jour même (brique
  servie aux dix apps, Studio à adopter, onze jumelles à régénérer).
  ✅ *2026-11-09* : `WamaInputMatch.fromCardMatch(card, host, match, opts)` — le select du champ,
  les ports jugés pris à la card par leur brique, `init` ; l'appelant n'y ajoute que ce qui est à
  lui (`keep`, `isProvided`, `onPort`, `unless` : le Studio garde ses ports retenus, ses URL et
  ses entrées déjà retenues). Le gabarit généré et `wireMatch` l'appellent ; le critère
  `input_match_ui` reconnaît ses deux entrées. Gardes `tests_input_match_card_match` (V8 sur la
  brique servie), `GeneratedInputMatchTest`, `tests_entries`, `tests_cap_from_declared`.
  ⏳ *Relevé le 2026-11-10 (revérification)* : les apps SOURCES câblent encore `init` elles-mêmes,
  sur une méta lue côté client — anonymizer (`templates/anonymizer/index.html:369`), enhancer
  (deux selects, `index.html:286,291`), synthesizer (`:321`), transcriber (`:144`), describer
  (`:168`, cascade de modalités), composer (`index.html:308`, `js/index.js:116`), reader (`:123`),
  imager (`js/input_card.js:67`), avatarizer (`js/index.js:492`) ; leurs jumelles passent par
  `card_match` + `fromCardMatch`. Les porter alignerait sources et jumelles sur UNE lecture ; non
  mesuré : ce que `card_match` ne sait pas dire (les modalités du describer, deux selects sur une
  card) — à mesurer avant d'écrire (`ROUTE §11 #41`).
  ✅ *Le 2026-11-16 — l'appariement PAR DOMAINE* : `card_match(app, ports, domain=)` lit le select
  et les modèles du schéma de CE domaine (`app_modes.domain_schema`), `select_match_meta` et
  `auto_model.catalog_field` prennent le même `domain`. Sans lui, deux domaines qui nomment leur
  select du même nom sur deux tâches recevaient la méta du premier schéma (l'imager : le volet
  vidéo jugé sur les modèles d'image). Un domaine sans select de catalogue (le document de
  l'anonymizer) n'apparie rien. Garde `tests_input_match_modality`
  (`SelectMatchMetaReadsTheDeclaredDomainTest`, sur les déclarations de toutes les apps) ; la page
  générée par domaine est gardée par `tests_codegen_templates.GeneratedPageByDomainTest`.

~~⚠ **Un seul point du dépôt dit encore le contraire** : `INPUT_TYPES['prompt'].port == 'travail'`.
C'est le vocabulaire qui est en retard sur ses deux consommateurs, pas l'inverse.~~
✅ *Corrigé le 2026-09-10 (P0′) — revérifié le 2026-10-31 : `app_modes.py:117`, port `prompt`.*

### 6.5 Reste à faire — dans cet ordre

| # | geste | preuve attendue |
|---|---|---|
| ~~P0~~ | ~~`prompt_file` → brique de lot commune~~ | ✅ **fait le 2026-09-10** |
| ~~P0′~~ | ~~séparer les axes restants : `prompt.port` → `prompt`, sortir `url`, classer `negative_prompt`~~ | ✅ **fait le 2026-09-10** — `app_modes.py:117` (`prompt` → port `prompt`), `:184-192` (`url` et `negative_prompt` retirés du vocabulaire) |
| ~~P1~~ | ~~accesseur d'union `app_input_ports(app, domain)`~~ | ✅ **fait** — `app_registry.py` ; gardes `tests_catalogues` (`app_input_ports`, domaines image/vidéo) |
| ~~P2~~ | ~~`studio_node_ports` le consomme (repli si union vide)~~ | ✅ **fait le 2026-09-10** — `app_registry.py:271-283` (dans `studio_node_ports`, l.233), repli explicite à la suite (converter ; commentaire l.267-269) |
| ~~P3~~ | ~~la card v4 suit seule~~ | ✅ **de fait** — le tag `input_slots` lit `studio_node_ports` (donc l'union) et en tire l'OBLIGATION de chaque port (`wama_actions.py:283`, 11/09) |
| P4 | câblage de l'imager : l'attache d'image devient un dépôt de TRAVAIL | ⏳ **non revérifié** — `imager_01.import` : `skip` → OK |

> ⚠ **Rectifié le 2026-09-28** : ce tableau donnait encore P0′→P3 « à faire » ; relevé en
> confrontant au code avant de reprendre la card v4 (`CARD_DESIGN §11.11`). Le code avait
> avancé le 10-11/09 sans que la table suive.

### 6.6 Points ouverts, nommés

- ~~**Aucun jeton de `tasks` ne dit le transfert de style.**~~ ✅ **AJOUTÉ le 2026-09-11** :
  le jeton `style` existe, et la règle a été EXTRAITE de la boucle de découverte vers
  `model_capabilities.derive_inputs_from_tasks` — elle n'était testable qu'en la recopiant.
  Un modèle déclare `tasks: 't2i+style'` et gagne `reference_image` en OPTIONNELLE, sans
  devenir image-to-image et sans exiger d'image de travail. **Aucun modèle du parc ne le
  déclare encore** : le vocabulaire est prêt, l'intégration d'un IP-Adapter/ControlNet reste
  à faire.
- **Texte explicatif par entrée** (demande Fabien) : le contrat de port porte DÉJÀ une case
  `description` (rendue par `portEl()` côté studio, peuplée sur les nœuds sources). L'ajouter à
  `INPUT_TYPES` est additif.
- **Seuil d'onglets** : rien ne borne leur nombre. Un modèle multi-entrées type Wan3 en
  produirait beaucoup — reprendre le motif du seuil de 6 avec « … » de la rangée d'actions.
- **`describe2img` (imager)** : rendu superflu par « Envoyer vers » + studio (décision Fabien
  10/09) — c'est aussi ce qui explique que son image n'aille jamais au modèle d'image. Retrait
  à faire, 0 génération dans ce mode en base.
- **`prompt` de l'avatarizer** : ajout personnalisé (TTS+avatar), qu'aucun modèle ne déclare.
  ⚠ Même famille que les ports du RÉSULTAT ci-dessous (entrée lue par l'app, pas par un modèle),
  mais **non traité** : le `prompt` est une SAISIE, pas un fichier, et son jeton est déjà dans le
  vocabulaire — il lui manque seulement le critère de consommation. À trancher avec lui.

### 6.7 La moitié « APP » de l'union — les ports du RÉSULTAT (2026-09-23)

La règle §6.3 dit « slots = entrées de niveau APP ∪ entrées des MODÈLES ». Seule la seconde
moitié était tenue (`app_input_ports`) : dès qu'un modèle déclare ses entrées,
`studio_node_ports` ne rendait plus que les siennes.

**Mesuré avant d'écrire : l'union naïve des `inputs` d'`APP_MODES` serait FAUSSE.** Ces
déclarations sont presque toutes des jetons de MODÈLE (`work_file`, `work_audio`,
`reference_melody`…), et l'imager y porte encore `reference_image`, qu'aucun de ses modèles ne
sait lire (§6.6). Les unir aurait rouvert un onglet mensonger. **Le critère est QUI CONSOMME
l'entrée.**

Livré : la famille d'entrées qu'AUCUN modèle ne peut déclarer — celles qui portent sur le
RÉSULTAT —, ouverte par une CAPACITÉ d'app :

| capacité (`APP_CATALOG`) | jeton | rôle | ce qui le lit |
|---|---|---|---|
| `has_result_import` | `work_result` « Résultat existant » | travail | l'app : il tient lieu de traitement |
| `has_reference_result` | `reference_result` « Résultat de référence » | référence | l'évaluation : la sortie lui est comparée |

- **Nature = celle de la SORTIE de l'app** (`output_types`) : les deux jetons n'ont pas
  d'`accept`. Une référence se compare à ce que l'app produit.
- **Jamais requis** : une app évaluable fonctionne sans référence.
- **Accesseur** : `app_registry.app_result_ports(app_id)`, reçu par les DEUX chemins de
  `studio_node_ports` (modèles déclarants, repli) ; la card v4 (`input_slots`) lit son obligation.
- **Manifeste** : capacités exportées seulement si déclarées, et projetées en retour
  (`RESULT_CAPABILITY_FIELDS`).
- **Une capacité se déclare au palier où l'app sait TRAITER l'entrée**, jamais avant (sinon le
  port promet ce que rien ne lit). ✅ **Premier adoptant : le transcriber (2026-09-23)**, les deux
  capacités, avec leur lecteur — `register_evaluation` (brique `result_evaluation`) ; un contrôle
  refuse une capacité déclarée sans sa déclaration d'évaluation, et l'inverse
  (`tests_result_evaluation.CapabilityAndDeclarationGoTogetherTest`). Détail :
  `TRANSCRIBER_CORRECTION §10`.
- Tests : `tests_catalogues.ResultPortsComeFromAppCapabilitiesTest` (6).
  Sous la règle d'union il DISPARAÎT, au profit de la chaîne synthesizer → avatarizer — et il
  reviendra de lui-même le jour où un modèle déclarera le couple. Position Fabien 10/09.

### 6.7 La voix et la langue sont des AXES DE CAPACITÉ, pas un cas TTS (2026-09-12)

> Cadre posé par Fabien : *« ça ne doit pas être la sélection des voix/langues qui définit le
> modèle, mais ça doit rentrer dans le fonctionnement tirage des modèles / désactivation des
> capacités entrée↔modèle en double sens / entrées proposées selon l'union des capacités. »*
> Mesuré le même jour, et le mesuré donne raison au cadre : ce qui existe est déjà déclaratif
> (`reference_voice` est un jeton d'`INPUT_TYPES`, `supports_cloning` un flag du contrat commun,
> `WamaModelCaps` et `WamaInputMatch` lisent le catalogue « zéro hardcode/app ») — ce qui manque
> est l'application UNIFORME de ces mécanismes.

**Ce qui est fait (commits du 12/09) :**

- **Le MOTEUR fait autorité sur ce qu'il DÉCLARE** — `model_capabilities.apply_engine_flags`,
  appliquée par la découverte (`_tts_caps`) ET par la synchro à toute ligne dont le moteur se
  résout (`ModelSyncService._reconcile_engine_flags`). La règle existait
  (`_capabilities_projectable`, aujourd'hui `merged_capabilities` — `manifests/builtin/model.py`,
  renvoi `model_capabilities.py:476` —, 31/08 : *« la DÉCOUVERTE lit les flags sur les classes »*) mais ne
  s'exerçait que sur les modèles qu'une app déclare : une ligne PROSPECTÉE gardait ce que son
  manifeste avait établi, même quand une classe existait. Mesuré : **Audio8** `True` au catalogue,
  `False` au moteur (délibéré — l'API exige le transcript de la référence) ; **Qwen3-TTS** muet au
  catalogue, `False` au moteur. L'UI offrait les voix clonées, les moteurs les ignoraient en
  silence. Après synchro : **zéro écart sur 12 modèles TTS** ; chatterbox (aucune classe) garde
  son manifeste — *on ne comble qu'un vide, on ne conteste jamais un fait.*
  ⚠ « Déclare » ≠ « porte » : le `False` par défaut du contrat commun est un SILENCE, il n'écrase
  jamais un manifeste (`declared_engine_flag` remonte la MRO jusqu'au contrat).
- **La résolution des voix est au commun** (`common/tts/voice_refs`, jadis
  `synthesizer/utils/voice_utils`) : quatre consommateurs — synthesizer, avatarizer, l'assistant,
  `accounts` — plus le service vocal hors Django (ex-`tts_service.py`, `wama/common/tts/service.py`), qui recompose le dossier des voix à la main.

**Le double sens — fait le 12/09 (soir), les deux axes, dans les deux apps :**

| axe | modèle → choix | choix → modèle |
|---|---|---|
| **voix** | ✅ `WamaModelCaps.cloneVoiceFilter` masque `ua_`/`cv_` si le moteur ne clone pas | ✅ `WamaInputMatch.voiceSlot` grise les moteurs sans clonage |
| **langue** | ✅ `langFilter` restreint les langues (3 états) | ✅ **`WamaInputMatch.langSlot`** — choisir une langue d'abord grise les moteurs qui ne la parlent ni nativement ni en repli (raison : *« Incompatible avec : Langue — changez la valeur pour réactiver »*), jamais cachés |

> *2026-10-28 — les voix PROPRES d'un moteur* (Phonon, Kokoro, Bark : `TTSBackend.VOICES`, portées
> par le catalogue) suivent le sens modèle → choix seul : `cloneVoiceFilter` ne montre une option
> marquée `data-model` que sous SON modèle, aucune sous « auto » — sur toutes les surfaces où le
> champ de voix déclare `cap_from` en mode `voices` (`param_schema.voices_of`), plus seulement au
> volet du synthesizer. Le sens inverse n'a pas lieu d'être : on n'atteint une voix de Phonon
> qu'après avoir choisi Phonon. *(Ceci n'est pas une ⚠ de masquage contraire à la doctrine « griser,
> pas cacher » : une voix d'un autre moteur n'est pas un choix incompatible, c'est un choix qui
> n'existe pas sous ce moteur.)*
>
> ⚠ *2026-10-28 (soir) — la note ci-dessus avait tort sur deux points, relevés par Fabien (« pourquoi
> les voix Phonon ne s'affichent que quand on sélectionne Phonon ? »).* Elle cachait les voix des
> moteurs sous « auto », ce que le 13/09 avait refusé pour les voix clonées (« auto » est le tirage,
> il reçoit la contrainte), et elle laissait le sens voix → modèle ouvert alors qu'il existait déjà.
> Les voix propres entrent désormais dans le MÊME double sens que les voix clonées :
>
> | sens | règle | brique |
> |---|---|---|
> | modèle → voix | sous un modèle, ne restent que les voix qu'il DIT : voix propre qu'il nomme (`capabilities.voices`), enregistrement (`ua_` **et `sa_`**) s'il ne refuse pas de cloner ; sous « auto », TOUT reste | `WamaModelCaps.voiceFits`, lu par `cloneVoiceFilter` |
> | voix → modèle | une voix choisie GRISE les modèles qui ne la disent pas (raison : « Voix « Noémie » ») ; « auto » jamais | `WamaInputMatch.voiceSlot` (même `voiceFits`) |
> | voix → tirage | la voix choisie borne « auto » : un moteur qui clone pour un enregistrement, les modèles qui la nomment pour une voix propre (repli : le premier d'entre eux, que la route installe s'il manque) — au LANCEMENT et dans la PRÉVISION « Prévu : … » | clé `voice` d'`options_resolution` → `auto_model.narrow_by_voice` → `voice_refs.voice_draw_constraint` |
>
> - **La compatibilité se LIT au catalogue, aucune liste à tenir** : une option de voix propre porte
>   les modèles qui la nomment (`data-models`, `voice_options.engine_voice_groups`) ; deux moteurs
>   qui déclarent les mêmes voix (Kokoro 82M et Kokoro ONNX) partagent UN groupe. Un enregistrement
>   se reconnaît à sa nature (médiathèque, `ua_`/`sa_`) et ne vaut que pour un moteur qui clone.
> - **La LANGUE ne filtre toujours pas les voix** (décision du 27/09 tenue) : la langue choisie
>   réordonne les groupes (`voicesFollowLanguage`) et la langue d'une voix étrangère au moteur se
>   marque ⚠ — une voix anglaise peut dire un texte français, et l'inverse.
> - Ce qui n'est PAS jugé encore : les attributs d'un enregistrement (durée, transcription jointe).
>   Le mécanisme existe (`input_attributes` + `media_probe`, §6.8) ; un moteur qui exigerait la
>   transcription de sa référence (Audio8, Qwen3-TTS Base) n'aurait qu'à le déclarer — ⏳.
> - Gardes : `tests_voice_choice` (règle dans V8 sur les fichiers servis, deux sens ; tirage,
>   prévision, assistant ; regroupement), contre-épreuve : 15 rouges sur 6 mutations.

- Le prédicat `/^(ua_|cv_)/` vit en **UN** endroit — `WamaModelCaps.isClonedVoice` — lu par les
  deux briques ; il était recopié sur 4 sites dans 2 apps. Une garde textuelle
  (`tests_auto_model.PredicatDeVoixClonéeDéfiniUneFoisTest`) refuse toute seconde copie, et
  exige que les pages ne fassent que DÉCLARER (`cloneVoiceFilter`, `voiceSlot`, `langSlot`,
  `capsProvider`).
- Ce qui a rendu la langue possible : un slot peut porter son **propre prédicat de
  compatibilité** (`accepts(caps, el)`), là où le défaut ne sait juger qu'un IDENTIFIANT
  d'entrée (membre de `inputs_required ∪ inputs_optional`) — la langue est une VALEUR. Et
  input-match reçoit le cache de model-caps (`capsProvider`) : `input_match_meta` ne porte que
  les entrées, jamais les langues. Même catalogue dans les deux directions.
- Attesté **dans le navigateur, sur les briques servies** (aucun test Python ne le peut) :
  14/14 gestes — `cs` grise 4 moteurs et `fr` les réactive ; une voix `ua_` grise 6 moteurs sans
  clonage (dont Audio8 et Qwen3-TTS, désormais VRAIS depuis 2b) et `default` les réactive ; bark
  masque les voix clonées et `nl`/`cs`/`ar` ; 0 erreur console. ⚠ Une première sonde avait lu
  « 0 langue masquée » — parce que sa lecture dépendait d'un geste précédent conditionnel :
  *une lecture qui dépend silencieusement d'un geste mesure l'ordre des gestes, pas le
  comportement.*

**Ce qui reste, nommé :**

- ✅ **Les voix de référence SONT en médiathèque (13/09)** — `SystemAsset(voice)`, taxonomie en
  `attributes` (construction A′), menu dérivé d'une requête, le service vocal (ex-`tts_service.py`) sans dossier :
  plan et bilan mesuré dans **`MEDIA_STORAGE_TIERING.md §9`** (9 décisions à ne plus reposer,
  7 marches, marches 1-5 faites).
- ✅ **Marche 6 — le branchement voix ↔ langue (13/09)** : l'option de voix porte
  `data-language` (depuis `attributes` — voix de référence, et voix `ua_` dont l'utilisateur a
  renseigné la langue ; WamaParams rend `g.attributes[valeur]` en `data-*`), et
  `WamaModelCaps.cloneVoiceFilter.annotateOption` marque ⚠ la voix dont le moteur ne parle la
  langue ni nativement ni en repli — **avertissement, jamais masquage** (un timbre se clone
  d'une langue à l'autre ; la prononciation seule n'est pas garantie, c'est ce que la raison
  dit). Attesté dans le navigateur sur les deux apps : le ⚠ est posé sur EXACTEMENT les moteurs
  que le catalogue désigne (10/10). Pas de direction voix → moteur pour la langue : ce serait
  griser un moteur pour une contrainte qui n'en est pas une.
- ⚠ **Trouvé le 13/09 en mesurant la page servie** : `avatarizer/index.html` ne chargeait NI
  `wama-model-caps.js` NI `wama-input-match.js`. Le bloc d'appariement écrit le 28/08 et
  « porté » le 12/09 était gardé par `if (window.WamaModelCaps)` — donc **MORT** : aucune voix
  clonée masquée, aucune langue restreinte, aucun moteur grisé sur cette page, et rien ne le
  signalait. Corrigé (les deux `<script>`), attesté par une sonde double sens sur l'avatarizer :
  10/10. *Un bloc gardé par « si la brique existe » se tait quand elle manque — la garde à
  poser est l'inverse : signaler son absence.*
- ✅ **`auto` et une voix clonée ne s'excluent plus (13/09, décision Fabien)** : « auto » n'est
  pas un moteur, c'est le TIRAGE — l'appariement ne le grise jamais
  (`WamaInputMatch.slotAccepts`), et la contrainte est portée au lancement :
  `resolve_model_choice(requires=['supports_cloning'])` quand `voice_refs.is_cloned_voice`
  (jumeau serveur de `WamaModelCaps.isClonedVoice`) le dit, dans les deux workers. Un moteur
  sans clonage ne peut donc plus être tiré pour une voix clonée. Attesté : tirage 2/2 en test,
  sondes navigateur 15/15 (synthesizer) et 11/11 (avatarizer).
- ✅ **La modale de l'avatarizer est GÉNÉRÉE à l'ouverture depuis le 2026-09-24** (cycle commun
  `WamaParams.settingsModal`, qui détruit et recrée la modale à chaque ⚙ — ⚠ **vrai pour la MÊME
  card seulement jusqu'au 2026-10-21** : la modale fermée d'une autre card restait dans la page avec
  les mêmes ids de champs, et le ⚙ suivant s'ouvrait sur un select de moteur TTS VIDE jusqu'au F5,
  card #1532 ; la modale quitte désormais la page à sa fermeture). L'appariement la suit :
  il se branche sur les champs de CHAQUE modale ouverte (`avatarizer/js/index.js`,
  `wireTtsMatching`), même configuration qu'avant. Deux conséquences tenues :
  `WamaInputMatch.init` est devenu ré-initialisable (son écouteur ✕ est UNIQUE pour la page, une
  instance dont le select a quitté la page se retire — il en posait un par appel, qui aurait visé
  les champs homonymes de la modale suivante) ; et le geste `avatarizer.voice_language_matching`
  ouvre désormais le ⚙ d'un élément témoin, le ferme, le rouvre et mesure sur la SECONDE modale
  (10/10) — il lisait jusque-là une modale statique cachée, jamais ouverte.

### 6.8 « L'un OU l'autre », et les ATTRIBUTS d'une entrée (2026-09-30, avatar 3D)

> Déclencheur : le moteur `talkinghead` de l'avatarizer (avatar 3D riggé, `.glb`), à côté de
> MuseTalk (photo). Décisions de Fabien : **pas de port « avatar »** — le vocabulaire des rôles
> suit les NATURES de média (un objet 3D réutilisé ailleurs aura besoin du même jeton) — et **pas
> de nature « avatar 3D »** : un avatar parlant est un `object3d` qui porte certains attributs.

- **Jeton `work_object3d`** (`app_modes.INPUT_TYPES`, `accept: '3d'`) ; `MODALITIES` gagne `3d`.
  L'app apporte la NATURE (`input_types` de l'avatarizer + `3d`) — sans elle, `app_input_ports`
  aurait donné au port 3D **toutes** les natures de l'app (repli quand le partage ne trouve rien).
- **Attributs mesurés** : la nature `object3d` déclare `face_rig` (`arkit` = les 52 formes) et
  `visemes` (`oculus` = les 15), que `media_probe` lit dans le GLB (`extras.targetNames`) et ne
  pose que si le jeu est COMPLET. `brunette.glb` : riggé, `arkit`, `oculus`.
- **Capacité `input_attributes`** (`CANONICAL_CAPABILITIES`) : ce qu'un modèle exige des
  attributs d'une entrée, `{token: {require, prefer}}` ; verdict `input_match.input_attribute_verdict`
  → `natures.asset_accepts` (3 états, raison nommée). **1ᵉʳ consommateur réel d'`AssetSpec`**
  (livrée le 13/09 sans appelant). Appliqué DÈS L'AJOUT (même jour) : `app_attribute_verdict`
  (le fichier doit convenir à AU MOINS UN modèle de l'app qui consomme ce jeton) dans la vue de
  création, sur le fichier reçu — téléversé ou désigné (`ReceivedInput.readable_path()`) ; un GLB
  muet est refusé avant de naître. Le worker rejuge le modèle TIRÉ avant le rendu.
- **Exigences alternatives** (`app_input_ports`, champ `one_of`) : quand CHAQUE modèle exige
  exactement UN jeton de plus que le tronc commun et que ces jetons diffèrent, ils forment un
  groupe « l'un OU l'autre ». Hors de cette forme, rien n'est dit (pas de demi-vérité). Card v4 :
  « requis · ou … » sur l'onglet, `is-required-one-of` / `is-one-of-first` ; le geste nocturne
  remplit le premier port du groupe ; ~~la forme du studio n'en porte rien~~ — ⚠ **elle la porte
  depuis le 2026-10-19** (décision de Fabien « par port », §6.10 ci-dessous) : l'obligation voyage
  avec chaque port dans `studio_node_ports`, donc dans la facette `ports` du manifeste. Garde
  `tests_catalogues.AlternativeRequirementsTest` (contre-épreuve faite).
- ✅ **Le modèle d'animation se TIRE** (même jour, remarque de Fabien : « il y a déjà plusieurs
  modèles ») : le fichier fourni se traduit en jeton (`input_match.work_token_for`, lu dans
  `INPUT_TYPES`), puis `resolve_model_choice` (`available_inputs`/`consumes`) choisit parmi les
  modèles de l'app — une photo ne laisse que MuseTalk, un GLB que TalkingHead ; le worker exécute
  le modèle tiré par son moteur de catalogue. Mesuré sur la vraie base : photo → `musetalk-v1.5`,
  GLB → `talkinghead`, avec ou sans texte. La ligne morte `musetalk-v1.0` (candidate à égalité
  pour une photo) est RETIRÉE le même jour, poids compris (`REMOVAL_LEDGER` R85) : entre deux
  modèles d'une même entrée, c'est le tirage qui tranche, jamais un ordre figé.
- 🔴 **Défaut de la brique trouvé en chemin, corrigé** : un tirage dont AUCUN modèle n'accepte
  les entrées piochait N'IMPORTE quel modèle de l'app (liste vide de candidats = « aucune
  restriction » pour `select_model`) ; mesuré : `musetalk-v1.0`. `select_model_id` rend
  désormais le repli. Touche toute app qui tire par entrées (imager img2vid, composer…).
  Garde `EmptyDrawFallsBackTest`, contre-épreuve faite.
  🔴 **Le même défaut restait ouvert au tirage PAR CAPACITÉ** (2026-12-28) : quand rien ne convient, le listage rend une
  liste NON filtrée — juste pour un menu, faux pour un tirage qui va charger le modèle. Vécu : une photo d'objet sans
  modèle pour la lire tirait un modèle de PROFONDEUR (même catégorie, « vision »). `get_registry_models(strict=True)`
  sans app nommée ; 1 075 tirages par tâche et 480 d'apps comparés, aucun ne change (aucune app ne tire plus par app nommée).

### 6.9 Partitions, et les modèles du SELECT qui ouvrent des ports (2026-10-01)

> Demande de Fabien : *« transmettre un fichier MIDI tout aussi bien qu'une partition […] la card
> d'entrée se met à jour toute seule selon les capacités déclarées des moteurs »* — puis :
> *« il faut juste créer les types de médias manquants, mais la card doit se mettre à jour
> elle-même »*. Rien n'est écrit pour le composer : tout est déclaré.

- **Nature `score`** (`app_registry.MEDIA_CATEGORIES`, `SCORE_EXTENSIONS` : `.abc .mid .midi
  .musicxml .mxl` ; `.xml` nu reste un document) et nature d'asset `score` de la médiathèque
  (`natures.py`, onglet « Partition »). `category_of_path`, `port_accept` (repli par nature) et le
  filtre de la tuile Médiathèque en DÉRIVENT.
- **Jeton `reference_score`** (`INPUT_TYPES`, rôle référence × nature `score` — même règle que
  `reference_document`). YuE2 le déclare en `inputs_optional`, posé par la voie des PROPOSITIONS
  (`proposals.propose/plan/apply` : un seul vide comblé, aucune divergence).
- 🔴 **Le trou trouvé en chemin — les modèles « d'une app » n'étaient que ceux de sa SOURCE.**
  `app_input_ports` lisait `AIModel.source=app` : la règle §6.3 date d'avant la route F4b. Depuis,
  un select se borne par la TÂCHE, et le composer propose YuE2 (`huggingface:`) — qui entrait au
  select sans jamais ouvrir de port. **Correctif déclaratif, OPT-IN** : `Param.options_ports=True`
  dit « les modèles que je propose sont ceux de l'app » ; `app_input_ports` y ajoute alors les
  modèles du domaine du select (même lecture que l'endpoint, `get_registry_models`). Le select,
  le tirage « auto » et la card parlent du même inventaire. **Pourquoi pas pour tous** (mesuré sur
  les 11 apps) : ajouter le domaine ne changeait que l'avatarizer — son select de VOIX propose des
  modèles TTS (une étape), dont la voix de référence aurait ouvert un port. Composer seul déclare
  le drapeau ; imager, transcriber, synthesizer le pourront (mesuré : aucun port ne bouge).
- **Card v4 : plusieurs ports de RÉFÉRENCE.** Tous recevaient les ids `reference_*` de l'app — un
  second onglet de référence aurait dupliqué `melodyInput`. Comme pour les ports de travail, la
  première référence garde les ids historiques, les suivantes reçoivent `<card>-<port>-*`
  (`input_slots.secondary_reference`). Vérifié au navigateur : onglet « Partition », médiathèque
  ouverte sur `type=score`, ligne d'appariement « Prompt, Mélodie de référence, Partition », 0
  erreur console, aucun id dupliqué.
- **La chaîne jusqu'au moteur** (le budget `UNWIRED_PORTS_BUDGET` interdit un port AFFICHÉ et non
  LU) : champ `ComposerGeneration.reference_score` (nommé comme le port), vue `generate`
  (`received_inputs`), outil `compose_music(reference_score=)` (refusé AVANT création si le
  modèle ne la suit pas), tirage « auto » borné aux modèles qui la consomment, contrat
  `MusicGenerationBackend.generate(score_path=)` — AudioCraft et audio.cpp la REFUSENT en le
  disant (`refuse_score`), YuE2 donne un ABC au pipeline (`abc=`, phase de plan sautée).
- ✅ **MIDI → ABC** (même jour, feu vert de Fabien pour `mido`) : `mido` 1.3.3 installé par la
  route `library` — manifeste proposé par le rôle `librarian` (Albert), version exacte posée à la
  mesure PyPI (le dépôt la déclare dynamique), `propose → plan → apply`, simulation sans
  rétrogradation. YuE2 lit le MIDI (`YuE2Backend._midi_events`) et le donne au compilateur DU
  MOTEUR, importé tel quel (`skills/yue2-music/instrumental/scripts/compile_score.py`, notes → ABC
  au format d'entraînement de YuE2) — un convertisseur générique produirait un ABC hors de ses
  conventions. Ce que la conversion FAIT, et dit : ligne de dessus (le compilateur n'accepte
  qu'une mélodie), batterie (canal 10) écartée, quantification au 1/8 de noire, tempo/mesure/
  tonalité du fichier (sinon 120, 4/4, Do) ; dialecte INSTRUMENTAL (mélodie en voix `Ins`, aucun
  accord inféré). Lecture MIDI gardée dans le backend : un seul consommateur — à extraire dans
  `common/` au second.
- ✅ *(relevé du 2026-12-26 : lu depuis le 07/11 (`5f07e84ef`, `musicxml_score.musicxml_to_abc`).)*
  **MusicXML** : refusé en le disant (mido ne lit que le MIDI) — l'exporter en MIDI ou en ABC.
- **Audit d'alignement (question de Fabien : « on a rien réinventé d'inutile ? »)** — une
  réinvention et deux incohérences, corrigées le jour même : `consumes_input` relisait les
  capacités à la main → il appelle `model_selector.matches_inputs(consumes=…)` (la brique
  extraite du composer pour toutes les apps ; `consumes_melody` aussi) ; l'inventaire des modèles
  d'une app avait deux lectures (`app_input_ports` élargi, `input_match.app_attribute_verdict`
  resté sur la source) → un seul accesseur, `app_registry.app_model_capabilities` ; le panneau de
  référence secondaire recopiait celui du travail secondaire → une seule branche de gabarit.
  Gardes : `tests_score_input` (nature, jeton, drapeau + contre-épreuve avatarizer, ids de card,
  chaîne outil → tirage → moteurs, conversion MIDI — accord réduit, batterie écartée —, port lu
  par le studio).

### 6.10 Un COVER : le morceau source est un fichier de TRAVAIL (2026-10-03, décision B de Fabien)

> Question de Fabien : *« le fichier de référence est un audio de guidage de style […] comment on
> fournit le fichier de travail pour un cover ? »* — puis : *« il faut déjà savoir précisément ce
> qu'acceptent les modèles et pour quoi faire »*. Mesuré dans le code, et non supposé :

| modèle | ce qu'il fait du fichier | nature |
|---|---|---|
| MusicGen Melody | retire batterie et basse (DEMUCS), extrait le **chromagramme** (hauteurs au fil du temps) et génère un morceau qui en suit la mélodie et l'harmonie, dans le style du **texte** — `venv_linux/lib/python3.12/site-packages/audiocraft/modules/conditioners.py:510-514`, `generate_with_chroma` (`audiocraft_backend.py`) | **cover** d'un audio, instrumental, ≤ 30 s |
| YuE2 | rend une chanson complète (voix comprise) qui suit la mélodie, les accords et la structure de la partition, avec le style et les paroles de la consigne (`SongRequest.abc`) | **cover** d'une partition |

La mélodie n'était donc pas un guide de style (ce que disait `reference_melody` : « elle guide, elle
n'est pas remixée ») : dans un cover, le résultat **part** du morceau source — la définition d'un
port de TRAVAIL (`INPUT_TYPES`). Correction, à périmètre de JETONS :
- `reference_melody` → **`work_audio`** (jeton existant ; « …repris en cover » ajouté à son énoncé) ;
  `reference_score` → **`work_score`** (nouveau : travail × nature `score`). Les deux anciens retirés.
- Les **champs** du modèle (`melody_reference`, `reference_score`) GARDENT leur nom — données
  stockées (frontière des données, `AGENTS.md`) : aucune migration, et le pipeline de l'autre
  session (`function_specs`, glu) qui les lit est inchangé. La vue et l'outil reçoivent chaque
  fichier sous le nom de son PORT et le rangent dans son champ.
- Le domaine du composer ne déclare plus que `prompt` au niveau APP : le morceau à reprendre vient
  des MODÈLES qui le déclarent (catalogue corrigé : MusicGen Melody `work_audio`, YuE2 `work_score`).
- Card : l'audio devient le port de TRAVAIL principal (ids historiques `melodyInput`/`melodySlot`/
  `melodyUrlInput` par `file_input_id`/`drop_zone_id`/`url_input_id`). Card « attache » sans voie
  d'import d'app : le gabarit gagne `primary_import_self` (déclaré par la page) pour que la brique
  commune des ports câble la tuile principale. ⚠ **Retiré le 2026-10-05** : c'était une seconde
  voie pour un geste qui en avait déjà une — l'imager et l'avatarizer, cards « attache » eux
  aussi, passent par `WamaImport({attach: […]})`, et le critère `import_front` est passé ROUGE.
  Le composer y est revenu (ports d'attache lus de la card : un `.abc` déposé sur l'audio rejoint
  la partition). Plus de port de RÉFÉRENCE → la ligne d'appariement
  est DÉCLARÉE (`match_status_id`), sinon elle aurait disparu. Les emplacements de `WamaInputMatch`
  sont lus des ports de la card (la partition n'y avait jamais été déclarée).
- Studio : `compose_music(work_audio=, work_score=)` — la ligne `composer` du budget des ports non
  lus est SOLDÉE (l'audio est enfin lu). `composer.render` nomme ses entrées `work_score` /
  `work_audio` (groupe travail).
- 🔴 **Régression attrapée par un test, corrigée** : le studio dérive l'ENTRÉE PRINCIPALE d'un nœud
  de ses ports, en préférant un port de TRAVAIL au prompt (`generic_runner._derive_io_from_ports`).
  Avec `work_audio` au catalogue, le nœud composer exigeait un audio — « Texte → Composer »
  échouait (mesuré sur la base réelle). Règle ajoutée, sœur de celle du synthesizer (`one_of`) :
  **un port de travail qu'AUCUN modèle n'exige, à côté d'un prompt que TOUS exigent, n'est pas
  l'entrée principale.** Mesuré sur les 10 nœuds : seul le composer change (retour au prompt) ;
  l'imager déclare déjà son prompt. Gardes : `studio/tests/tests_node_ports` (règle + contre-épreuve).
- ~~⏳ **Limite connue, non tranchée** : la variante MANIFESTE de cette dérivation
  (`projection.derive_io_from_ports`, lue par `manifest_roundtrip`) ne lit que la facette `ports`,
  qui ne porte pas l'obligation (exclue à dessein : « un nœud du studio n'en porte pas »). Elle
  classe donc le composer en `drift`, comme le synthesizer l'était déjà. Résorber = décider si la
  facette `ports` porte l'obligation d'une entrée — décision de conception, hors de ce chantier.~~
  ✅ **TRANCHÉ le 2026-10-18 par Fabien (« par port »), câblé le 2026-10-19** : la facette `ports`
  porte l'obligation de chaque port (`required`, `one_of`), et une seule fonction en déduit ce
  que fait la card — `app_registry.entry_form` (le dépôt crée ou se joint, la consigne est sur la
  card ou non). Ses lecteurs : la card v4 (`input_slots`, plus de littéraux `depot_cree` /
  `show_prompt` dans les pages), le générateur (`views_gen.card_entry`) et l'entrée principale d'un
  nœud (`app_registry.principal_entry`, lue par `generic_runner` ET par `projection`) — les deux
  règles de cette section en sont deux cas (la consigne SUFFIT). Mesuré : composer et synthesizer
  passent de `drift` à `derived`. Domicile de la règle : `CARD_DESIGN §11.11` (« La forme
  d'entrée se déduit des ports »).
- 🔧 **Défaut corrigé en chemin** : `consumes_melody` répondait NON pour un « auto » — un audio joint
  avec « auto » était ignoré à la création, alors que le tirage savait retenir MusicGen Melody. Il
  suit désormais la règle de la partition (`consumes_input` : oui si un modèle de la tâche le déclare).
- 🔄 **Cover depuis un audio par YuE2** : SheetSage2 (audio → partition) est ✅ **intégré le
  2026-10-03** — tâche `audio-to-score`, contrat `ScoreExtractionBackend`, backend validé et
  essayé (`PROSPECTION_PIPELINE.md §Session du 2026-10-03`). L'« environnement séparé » annoncé ici
  était faux : il tourne dans le venv de référence (transformers 4.57.6, deux librairies ajoutées).
  ✅ **Câblé le jour même** : process `composer.extract_score` (audio → partition, mélodie
  seule), puis YuE2 en `cot="melody"` ; la card accepte l'audio d'un cover pour YuE2 dès qu'un
  modèle d'extraction est installé (`model_choice.accepts_input`, `ROUTE §10.6`). ✅ 1ʳᵉ reprise
  réelle sur GPU le soir même (#314) : la partition du cover ressemble à celle de la source à
  84 % (aléatoire : 19 %) — `PROSPECTION_PIPELINE.md §Session du 2026-10-03`.
  🔧 **Sous « auto », le soir même** : un audio de cover ne retenait que les modèles qui le
  prennent EUX-MÊMES — et MusicGen Melody n'étant pas installé, le tirage tombait sur le repli
  (MusicGen Small, qui IGNORE l'audio), sans le dire. Les candidats sont désormais ceux qui
  l'acceptent au sein du pipeline (`models_accepting`, règle générique `AppPipeline.covering_inputs`)
  — mesuré : YuE2 à 10, 50 et 90. Hors cover, les six modèles de musique portent depuis le
  soir même un a priori DÉCLARÉ et sourcé (`WAMA_QUALITE`, étage a priori) : rapide → MusicGen
  Small, équilibré et qualité → YuE2 (il retombait sur la VRAM : MiniMax-Music3).
  ✅ **2026-11-03, les paroles du morceau repris** : process `composer.extract_lyrics`, qui remplit le
  champ « Paroles » de la card (`WAMA_LLM.md §Paroles et contrat`) ; le port `work_audio` ne change pas.

### 6.11 Une VALEUR de réglage exige une CAPACITÉ — `capabilitySlot` (2026-10-05)

> Déclencheur : le réglage « Voix » du composer (`WAMA_LLM.md §Paroles et contrat`). « Chanson »
> demande un modèle qui CHANTE — capacité `supports_vocals`, déclarée par le manifeste du modèle.
> Le 04/10 seuls le tirage « auto » et la console du lancement le savaient ; le sélecteur ne
> grisait rien.

- **La forme est celle de la langue (§6.7)** : un slot de VALEUR avec son prédicat `accepts` sur
  les capacités du catalogue (`capsProvider`), généralisé en `WamaInputMatch.capabilitySlot(id,
  {capability, values, label})` — la page déclare l'id du champ, les valeurs qui exigent la
  capacité, et la capacité. Capacité ABSENTE du catalogue = non (un modèle ne promet que ce
  qu'il déclare). Volet ET modale ⚙ (rebranchée à chaque ouverture, patron de l'avatarizer).
- **Deux défauts de la brique, trouvés en l'écrivant** :
  1. seul `auto` nu échappait au grisage — l'« auto » d'un GROUPE (`auto:<tâche>`) aurait été
     grisé comme un modèle. `isAutoValue`, jumeau client de `auto_model.is_auto` (garde qui les
     confronte) ;
  2. la première passe jugeait AVANT l'arrivée des capacités du catalogue et n'était jamais
     rejouée : une langue choisie ne grisait les moteurs qu'au geste suivant (synthesizer,
     avatarizer), et un slot de capacité aurait TOUT grisé à l'ouverture puis basculé le select
     en silence. `WamaModelCaps.init` rend `ready` (promesse) ; `WamaInputMatch.init({capsReady})`
     ne juge pas avant, puis rejoue. L'appariement rejoue aussi sur `wama:options-filled`.
- Gardes : `tests_input_match_capability` (V8 sur les briques servies, deux mutations prouvées).

### 6.12 Une entrée, plusieurs étapes — le fichier jugé par sa NATURE, `modalitySlot` (2026-10-13)

> Déclencheur : le describer en pipeline (`db859275`) — trois sélecteurs (transcription, vision,
> langage) derrière UNE entrée, `work_file`, qui prend quatre natures. Fabien : « méticuleusement,
> aligné avec le fonctionnement de WAMA ».

- **Le jeton du port ne dit pas ce qu'une étape reçoit, la nature du fichier le dit** : une image
  va au modèle de vision, un audio ou une vidéo au modèle de transcription (`HEARD` du pipeline).
  Les deux voies « par jeton » mesurées étaient fausses : un slot `work_file` (patron du reader)
  grisait les modèles Ollama qui voient (ils n'acceptent pas `work_file`) ; un slot `work_image`
  grisait BLIP (sa tâche `captioning` implique `work_file`). Et passer BLIP à `work_image` aurait
  ouvert une SECONDE entrée « Image de travail » sur la card : ses ports sont l'union des entrées
  de ses modèles (§6.3, `app_input_ports`).
- **`WamaInputMatch.modalitySlot(id, {modality, natures, extensions, label})`** — même famille que
  `langSlot`/`capabilitySlot` : fourni quand le fichier (joint ou désigné) est d'une des `natures`
  (lue par l'EXTENSION dans `app_registry.media_extensions`, passée par la vue — la table serveur,
  jamais recopiée en JS) ; compatible quand les `modalities` canoniques du modèle contiennent
  `modality`. Modalités non déclarées : rien de grisé.
- **La meta ne porte pas les entrées** (`input_match.select_match_meta(…, inputs=False)`) : la card
  ne les fournit pas, le pipeline les compose. Avec elles, la ligne d'état aurait dit « ⚠ Ce modèle
  requiert : Consigne » sous chaque modèle de conversation — la crainte relevée par l'instance
  pipeline le jour même. Le modèle de langage reçoit du texte du pipeline, jamais le fichier : pas
  d'appariement.
- **`select_match_meta(app, champ)`** lit le domaine sur la DÉCLARATION du select (`options_query`
  entier : tâche, catégorie, modalité), comme l'endpoint de ses options. Extraite au 3ᵉ consommateur :
  le transcriber et le reader portaient chacun la même fonction, domaine écrit en dur dans la vue à
  côté de celui du schéma (`REMOVAL_LEDGER R120`).
- **Catalogue, à la source** : un modèle Ollama qui voit (`vision`) accepte `work_image` en option,
  qui entend (`audio`) `work_audio` — ses modalités le disaient, ses entrées non, et
  `matches_inputs(consumes=['work_image'])` ne le retenait pas. Seulement pour une modalité AJOUTÉE
  par le drapeau (`glm-ocr` garde sa page par `work_file`) ; écrit vide compris (fusion clé par clé).
  Aucun port ne s'ouvre : seul le composer tire des ports de son select (`options_ports`).
- ⚠ **Le grisage ne vit que tant que le fichier est dans l'entrée**, comme chez le reader et le
  transcriber : la card consomme le fichier au dépôt. La modale ⚙ d'un élément existant, dont la
  nature est connue, n'est pas appariée — pas plus que chez ces deux apps (le composer et
  l'avatarizer, eux, rebranchent l'appariement à chaque ouverture, §6.11). Reste nommé.
- Gardes : `tests_input_match_modality` (V8 sur la brique servie ; domaine déclaré ; page du
  describer), `tests_taxonomie_ollama.test_a_model_that_sees_or_hears_accepts_the_matching_input` ;
  contre-épreuves rouges (slot qui accepte tout ; entrées gardées ; version de HEAD du catalogue).

### 6.13 Où se range la VALEUR d'un port — un lecteur d'abord, aucune colonne ensuite (2026-11-24)

> Demande de Fabien (23 et 24/11) : déclarer la colonne d'un port d'une façon *« universelle,
> parfaitement alignée et pérenne »*, puis *« un fonctionnement universel qui ne bloque pas les
> évolutions de wama […] 2 colonnes pour l'avatarizer et demain, 3 colonnes dans un autre cas de
> figure ? »*. Déclencheur : cinq rouges des jumelles (consigne d'`avatarizer_01` et de
> `synthesizer_01`, aperçu d'`imager_01`, port de travail lu sous un autre nom) avaient UNE cause.

**Le constat, mesuré.** Les ports sont nés le 2026-06-24 (`aa26b0066`, `work_audio`), après les
colonnes (`voice_reference` et `text_file` 2025-11-26, `reference_image` 2026-01-05, `audio_input`
et `avatar_upload` 2026-02-28, `melody_reference` 2026-03-17 — `git log -S`). Aucune colonne n'a été
renommée et aucune doc ne justifie l'écart. Seul le transcriber a nommé ses colonnes d'après ses
ports (ports le 23/09, colonnes le 24/09). ⚠ La phrase « à terme des colonnes au nom du port »
(`BATCH_FORMAT` §Studio, `CARD_DESIGN §11.11`) parle des colonnes d'un FICHIER DE LOT, pas de la
base : elle est soldée par `line_to_ports` (2026-10-20). L'intention écrite côté base est ailleurs :
« le champ du port au manifeste, puis la liste du générateur dérivée de lui » (`ROUTE §10.6`,
couche 2, point 4.6 : le ⧉ d'une jumelle vide la référence que l'utilisateur avait donnée).

Six endroits recopiaient la liaison, chacun pour lui : `WAMA_INGEST['target']`, la spec du volet
(`source_text`, `source_file` rangé par ordre d'AFFICHAGE), `_LINE_FIELDS` / `COVER_FIELDS` des vues
(passés à `batch_parsers.line_file_inputs`), des littéraux de JS, le « premier FileField » de
l'extracteur (`manifests/builtin/app._model_spec`), le `file_field` de l'aperçu
(`register_app_preview`). Cartographie (ports de la card par domaine, champ désigné par chaque
source) :

| app | port → champ | ce qu'aucune source ne disait |
|---|---|---|
| anonymizer | `work_file` → `file` | `prompt` : un RÉGLAGE (`sam3_prompt`), sans champ |
| avatarizer | `prompt` → `text_content`, `work_audio` → `audio_input`, **`work_image` ET `work_object3d` → `avatar_upload`** | les deux ports de l'avatar ; et sa 3ᵉ forme, un avatar de GALERIE (`avatar_source`, `avatar_gallery_name`), n'est pas un fichier. *Depuis le 2026-11-25 l'avatar vit dans la table commune des entrées (étage 3), `avatar_upload` n'étant plus lue qu'en repli* |
| composer | `work_audio` → `melody_reference`, `work_score` → `reference_score`, `prompt` homonyme | — |
| converter | `work` → `input_file` | `work` est le port générique COMMUN (`app_registry.studio_node_ports`, repli sans modèle déclarant), pas un port du converter |
| describer, reader | `work_file` → `input_file` | — |
| enhancer | `work_file` → `input_file` (Enhancement), `work_audio` → `input_file` (AudioEnhancement) | — |
| imager | `work_image` → `reference_image` (les deux domaines, un modèle), `prompt` homonyme | `prompt_file`, fichier de consignes du lot : la valeur d'aucun port — mais le premier FileField, que l'extracteur prend pour l'entrée de la jumelle |
| synthesizer | `prompt` → `text_content`, `work_file` → `text_file`, `reference_voice` → `voice_reference` (porté par le réglage `voice_preset`) | `work_file` |
| transcriber | `work_audio` → `audio`, `work_result` / `reference_result` homonymes | — |
| writer_01, translator_01 (nés d'un manifeste) | tout homonyme | aucune déclaration nécessaire — *depuis le 2026-12-01, translator_01 déclare `work_text` → `source_document` (son brouillon, `inspector.port_fields`)* |

**Pourquoi renommer les colonnes n'est PAS la réponse** (proposition « option 4 » du 23/11,
retirée) : elle garde une colonne PAR port. Toute nature nouvelle (un avatar vidéo demain) serait un
port de plus, donc une colonne de plus, donc une migration du modèle, de sa jumelle et du générateur
— et un champ qui sert deux ports ne se renomme d'après aucun des deux. Un port « avatar » à deux
natures est exclu aussi : décision du 2026-09-30, le vocabulaire des rôles suit les NATURES (§6.8).

**Le fonctionnement universel — trois étages, chacun derrière le précédent.**
1. ✅ **Un lecteur** (2026-11-24, `common/utils/port_fields.py`) : un consommateur ne nomme plus de
   colonne, il demande la valeur d'un PORT. Résolution : la déclaration de l'app,
   `register_port_fields(Modèle, {port: champ})` dans son `ready()` (les SEULS écarts hérités, liste
   qui ne doit que baisser), sinon le champ homonyme, sinon aucun. Un champ partagé rend le fichier
   au port que sa nature désigne (`input_match.work_token_for`, la traduction du tirage du modèle).
   Aucun stockage touché. ⚠ Posée d'abord sur le modèle (`WAMA_PORT_FIELDS`, à côté de
   `WAMA_INGEST`), elle est passée dans `ready()` le jour même, sur mesure : le `apps.py` des jumelles
   est GÉNÉRÉ pour les douze, leur `models.py` pour six seulement (les six autres sont des copies
   figées à leur création) — une déclaration du modèle n'en aurait jamais atteint six. C'est la
   forme des pistes (`register_tracks`, `ROUTE §10.7`).
2. 🔄 **Les copies lisent le lecteur**, une à une ; chacune retirée allège la garde.
   ✅ Les lignes de lot (24/11, revérification) : `batch_parsers.line_file_inputs` lit le lecteur ;
   `_LINE_FIELDS` (avatarizer, imager, synthesizer) et `COVER_FIELDS` (composer) sont retirés, et
   `COVER_PORTS` ne porte plus que le libellé d'un refus.
   ✅ Le Studio et l'assistant (24/11) : `generic_runner.port_argument_name` (l'argument d'outil
   d'un port) et `graph_flow._app_carriers` (le champ où le texte reçu par un nœud se range)
   lisaient `source_text` de la spec — une copie de la liaison, et pour la seule consigne ; ils
   lisent le lecteur, pour tout port.
   ✅ Le générateur (24/11) : l'extracteur porte la déclaration au manifeste
   (`inspector.port_fields`), `apps_gen` la rejoue dans le `ready()` de la jumelle, `source_safety`
   la contrôle ; le champ d'entrée d'une jumelle (`model_spec.item.input_field`) est celui du port
   de travail principal (`entry_form`, puis le lecteur), le premier FileField n'en est plus que le
   repli — seul l'imager change (`prompt_file` → `reference_image`) ; et la liste de ce que ⧉ vide
   (`views_gen`, `output_fields`) exclut le champ de chaque port — l'intention de `ROUTE §10.6`,
   couche 2, point 4.6 (« le champ du port au manifeste, puis la liste du générateur dérivée de
   lui »). Mesuré avant/après : ⧉ vidait l'image de travail d'`imager_01`, la voix de référence de
   `synthesizer_01`, la partition de `composer_01` et l'avatar d'`avatarizer_01` ; les jumelles
   rejoignent leur source (le synthesizer réel déclare `output_fields=('audio_output',)`).
   Trouvé en chemin, corrigé : `apps_gen` omettait un aperçu déclaré SANS fichier
   (`file_field=None`, le composer) — la jumelle prenait le défaut `input_file`, une colonne
   qu'elle n'a pas. Douze jumelles régénérées (`apps` pour neuf, plus `views+templates` pour
   imager_01, synthesizer_01, composer_01, avatarizer_01) ; `anonymizer_01` laissée à la session de
   l'anonymizer (son modèle porte des champs non commités). Leurs tests copiés : les MÊMES 106 rouges
   avant et après (synthesizer_01, composer_01, avatarizer_01) — des tests de l'app réelle qui
   visent ses internes, absents du code généré.
   ⚠ Reste nommé : `translator_01` (né d'un manifeste qui déclare `input_field: source_document`)
   range son fichier de travail DEUX fois, dans `source_document` et dans la colonne homonyme
   `work_file` (sa vue générée, ports secondaires) ; à trancher. ✅ *Tranché le 2026-12-01* : son
   port de travail est `work_text`, déclaré dans `source_document` ; le gabarit des modèles donne à
   un port la colonne que l'app déclare, jamais une seconde à son nom — la colonne `work_file` est
   retirée de la jumelle (vide sur la base réelle). Détail plus bas, « le TRANSLATOR ».
   Ne sont PAS des copies, et restent : la spec du volet (`source_text`, clé de la valeur affichée ;
   `source_file`, un ORDRE d'affichage) et l'aperçu (`file_field`, le port qu'on montre) — des choix
   d'affichage, contrôlés : chacun doit nommer le champ d'un port de l'élément.
   ✅ *(relevé du 2026-12-26 : les pages postent chaque port sous son id depuis le 28/11 (`03e5d9792`).)*
   Les littéraux de JS (mesurés le 24/11) : trois pages réelles postent leurs fichiers sous le
   nom de la COLONNE (avatarizer `audio_input`, `avatar_upload`, `text_content` ; imager
   `reference_image` ; synthesizer `text_content`) et leur vue les lit sous ce nom. C'est leur
   contrat d'envoi, pas une copie de la table ; le porter (poster sous l'id du PORT, la vue rangeant
   au champ par le lecteur — ce que fait déjà le composer, `ports: 'card'`) change trois cards et
   trois vues, et se vérifie au navigateur : une étape à part.
3. 🔄 **Le stockage universel — décidé par Fabien le 2026-11-25, première marche livrée** : la
   valeur d'un port ne demande AUCUNE colonne — une table commune des ENTRÉES d'une card, une ligne
   par (card, port, rang). ✅ T1 (2026-11-25) : `common.models.ElementInput`, écrite et lue par le
   lecteur seul (`port_fields.store_port_inputs`, `port_files`, `port_value`). Une seule vérité par
   port : la table ne garde QUE les ports sans colonne ; un port gardé par une colonne s'y range
   comme avant (`ReceivedInput.assign`). Adresse : `process_runs.address`, celle des lignes
   d'exécution et de `PipelineExtension` (l'app dans la clé). Le fichier est un vrai `FileField` :
   l'index des fichiers le voit sans une ligne de plus (déplacer, détacher, porteurs, intégrité).
   Les gestes de card la voient : retrait (`release_card_files`, fichiers LIBÉRÉS et annoncés, sous
   la règle nommée une fois `queue_duplication.release_held_file`), aperçu du retrait
   (`released_files.freed_by`), duplication (`duplicate_instance`), transfert
   (`card_transfer._hand_over_inputs`). Premier consommateur : la vue « Ajouter » générée
   (`views_gen`, ports secondaires : chacun dans son champ, sinon dans la table) — elle perdait en
   silence tout port secondaire qui n'était pas une colonne homonyme : la partition de
   `composer_01`, l'avatar d'`avatarizer_01`, la voix de `synthesizer_01` (régénérées, rangées
   désormais dans la colonne de leur app réelle). ⚠ Trou nommé, antérieur : la vue générée d'une
   app dont le DÉPÔT CRÉE l'élément (forme « dépôt », l'anonymizer) ne reçoit que son port de
   travail — ses ports secondaires ne sont lus que par la forme « attache / mixte » (bouton
   « Ajouter »). ✅ La purge de rétention emporte aussi les lignes et leurs fichiers (2026-11-25,
   trouvé à la revérification : `retention.purge_element`, ex-`_purge_instance`, efface une card
   sans son retrait). ✅ Le harnais des gestes nocturnes aussi, par la même purge
   (`ui_smoke._purge_created`, 2026-11-29) : il effaçait les cards que ses scénarios laissent par
   `QuerySet.delete()`, aveugle à la table — mesuré ce jour-là, 61 lignes sans card sur deux
   comptes témoins (37 textes, 24 avatars), et des `unlink` à la main qui n'épargnaient pas un
   fichier seulement désigné. Les 61 lignes (comptes `wama_nightly_test` et `wama_nightly_dev`,
   aucune card vivante) sont purgées le même soir avec l'accord de Fabien, par la règle de la purge
   commune : 37 `.txt` effacés, les 24 lignes d'avatar n'avaient plus de fichier ; les avatars des
   six jobs réels, relus ensuite, sont intacts. ✅
   La consigne de la vue générée va au champ que l'app déclare pour son port de consigne
   (`views_gen.prompt_port_field`) : `avatarizer_01.add`, `avatarizer_01.attach_lot`,
   `synthesizer_01.add` passent au vert — les rouges d'origine de ce chantier. ⏳ Deux portes
   d'entrée ne rangent pas encore dans la table, mais ne perdent rien en silence : une ligne de lot
   sur un port sans colonne est écartée avec son motif (`batch_parsers.line_file_inputs`), et un
   tel port n'a pas d'argument d'outil de l'assistant — il entre dans `UNWIRED_PORTS_BUDGET`, que
   tient une garde. ⏳ Ensuite : une app rejoint la table en
   déplaçant ses colonnes, une à une, derrière le lecteur (`register_port_fields` qui baisse).
   ✅ **La ligne est l'EMPLOI d'un port : son fichier ET ce que la card en fait (2026-11-29)** —
   décision de Fabien du 2026-11-28, sur la proposition convenue avec la session de cette table le
   26/11 (`ROUTE §10.7.14 ㉑`, « ranger les gestes »). `ElementInput.edits` (JSON, défaut EN BASE :
   le code en service crée des lignes sans connaître la colonne ; migration `common/0044`,
   additive, appliquée le 29/11) garde les GESTES que la card pose sur les pistes de ce fichier —
   masquer, scinder, étiqueter : sa coupe — sous la forme `{'file': <le fichier sur lequel ils
   ont été posés>, 'tracks': {<clé de piste>: [geste, …]}}`. Chaque liste NOMME sa piste (un
   fichier en porte plusieurs) ; l'unicité (card, port, rang) est celle de la table ; des gestes
   posés sur un fichier que le port ne porte plus ne se lisent plus. Écrite et lue par
   `port_fields.store_port_edits` / `port_edits` seuls.
   **Ce qui change pour qui porte une app dans la table :**
   - *Un port que garde une COLONNE peut avoir une ligne SANS fichier* (`file` vide) : elle ne
     porte que ses gestes, naît au premier geste et s'en va avec le dernier. « Une seule vérité par
     port » tient pour le FICHIER, qui reste lu dans sa colonne. Tout lecteur d'un fichier ignore
     une telle ligne : `port_files`, `release_inputs`, `copy_inputs` (la copie garde les gestes),
     le retrait et son annonce, la purge de rétention, le transfert — tenu par
     `tests_port_fields` (cinq tests de l'emploi).
   - 🔴 *La migration qui déplace une colonne vers la table passe par
     `port_fields.adopt_file(lignes, adresse, port, fichier, user_id=…)`* : le fichier ENTRE dans
     la ligne d'emploi qui existe déjà (ses gestes restent ceux de ce fichier), sinon dans une
     ligne neuve. La forme de la migration de l'avatar (`avatarizer/0027` : « créer la ligne si le
     port n'en a aucune ») sauterait un port qui n'a qu'une ligne d'emploi — son fichier ne
     rejoindrait jamais la table et partirait avec la colonne. `0027` elle-même est sans risque :
     jouée avant qu'aucun geste n'existe.
   - *Remplacer le fichier d'un port retire ses gestes* (`store_port_inputs`, colonne ou table).
   - *La COUPE se lit de la ligne, et un traitement la reçoit par le squelette (2026-11-29)* : ce
     que la card masque du fichier d'un port (`media_marks.card_cut(card, port)`) n'arrive pas au
     process qui déclare ce port dans `ProcessSpec.cut_inputs`, quand sa glu en lit les plages
     gardées par `ctx.kept_ranges(port)` et les passe à son moteur — jamais par la ligne. Une app
     qui déplace une colonne vers la table n'a rien à faire de plus : la coupe se lit par l'emploi
     du port, où qu'il soit rangé. Détail : `ROUTE §10.7.14 ㉑`, « la COUPE ».
   ⏳ Hors de l'emploi : les gestes sur la piste d'un RÉSULTAT (`audio_output` n'est pas un port —
   refusés et dits) ; l'avis du concile était d'en faire la même table avec un côté entrée /
   sortie, à décider.
   ✅ **Première app dans la table : l'avatarizer, son AVATAR (2026-11-25)** — choisie sur mesure
   (6 cards portent un avatar ; le seul champ partagé par deux ports, photo de MuseTalk et objet 3D
   de TalkingHead, donc le cas qui motivait la table). Ce qui a été fait, et pourquoi chaque pièce :
   - **La déclaration** : `register_port_fields(AvatarJob, {…}, table=AVATAR_PORTS,
     legacy={'work_image': 'avatar_upload', 'work_object3d': 'avatar_upload'})`. `table` dit, pour
     durer, quels ports vivent dans la table (`port_fields.table_ports`) ; `legacy` nomme
     l'ANCIENNE colonne le temps de la transition : le code neuf est servi AVANT que la relance joue
     la migration qui recopie la colonne, il la lit donc en REPLI tant qu'une card n'a pas de ligne
     (`port_fields._legacy_value`, même règle de nature qu'un champ partagé — `_owned_by`, écrite
     une fois), et la VIDE quand le port s'écrit dans la table (`store_port_inputs` : ancien fichier
     LIBÉRÉ et annoncé, provenance réécrite sous le port). Une seule place par valeur, à tout instant.
   - **La règle des lecteurs de déclarations** : un NOM désigne un attribut OU un port
     (`port_fields.element_value`) — lu par la spec du volet (`detail_registry.spec_value`),
     l'aperçu (`preview_registry`), la photo des réglages surveillés d'un process
     (`process_runs.snapshot`), l'entrée d'un pipeline (`process_pipeline.input_of`) et le nom
     d'entrée d'un lot (`batch_identity`). L'avatarizer déclare donc ses PORTS là où il nommait sa
     colonne (`source_file`, aperçu, `watched` de l'animation) ; quand la colonne partira, aucun de
     ces lecteurs ne changera. La photo des réglages ne compare que les clés présentes aux deux dates
     (`_watched_changed`) : renommer une clé surveillée ne périme aucun rendu existant.
   - **Le geste de l'app** : `models.set_avatar(job, reçu)` range l'avatar sur le port de SA nature
     et vide l'autre (un job n'a qu'un avatar) — la règle vit au commun,
     `port_fields.store_by_nature` (ramenée à la revérification : une prochaine app à entrée
     disputée l'aurait recopiée) ; `models.avatar_file(job)` le lit par la forme « premier non
     vide » de la spec sur ses ports. Des FONCTIONS de
     module autant que des méthodes : l'outil de l'assistant sert aussi la jumelle, dont le modèle
     est une copie figée. Portés : la vue d'ajout, la ligne de lot, l'outil `add_to_avatarizer`, la
     tâche (`workers`), le moteur 3D (`function_specs.is_3d_avatar`), le rendu d'un avatar système à
     son auteur (`system_assets`, désigné par `media_paths.designate` comme depuis la card), la card.
     La page poste toujours sous `avatar_upload` (son contrat d'envoi, cf. les littéraux de JS
     ci-dessus) ; la vue range par `set_avatar`.
   - **La migration** `avatarizer/0027_avatar_to_element_inputs` (RunPython réversible) recopie
     chaque avatar sur le port de sa nature, passe sa provenance sous le port, vide la colonne — la
     colonne elle-même reste, son retrait sera une migration à part après la relance. Jouée À BLANC
     sur la base réelle dans une transaction annulée : 6 avatars, 6 lignes, **0 perdu**, ports
     `work_image` et `work_object3d`, 1 provenance déplacée, retour (`backward`) identique à l'état
     d'avant ; un fichier déjà absent du disque avant la migration (`smoke_h1908.png`, une card de
     smoke) l'est resté. **Elle se joue à la relance**, pas à la main.
   - **Le générateur suit** : l'extracteur porte `inspector.port_legacy_fields` et
     `inspector.port_table`, `apps_gen` les rejoue (`legacy=`, `table=`), `source_safety` contrôle
     ces noms et accepte une LISTE de noms pour le fichier de l'aperçu ; `views_gen` compte
     l'ancienne colonne parmi les champs de port (⧉ ne la vide pas). `avatarizer_01` régénérée
     (`apps`, `views`) : ses tests copiés gardent les mêmes 8 rouges, nommément.
   - **Trouvé en chemin, soldé** : le corpus versionné ne portait `inspector.port_fields` que pour
     l'anonymizer — l'export des neuf autres avait été omis le 24/11 ; reporté (ces clés seules).
   Restes nommés : l'outil de l'assistant ne mappe pas encore un port de la table vers son argument
   (`port_argument_name` → `avatar_image_path`) — la ligne avatarizer de `UNWIRED_PORTS_BUDGET` reste
   jusque-là ; retrait de la colonne `avatar_upload` (et de `legacy=`) après la relance.
   ⚠ Corrigé à la mise en œuvre : la table n'est PAS `InputProvenance` agrandie, comme écrit
   d'abord — la règle de `common/models.py`, « deux natures de données ⇒ deux tables » : la
   provenance est une trace au mieux (un échec n'arrête jamais un import), la valeur d'un port fait
   foi. ⚠ Défaut latent relevé : la clé d'unicité d'`InputProvenance` ignore l'app
   (`object_type` = nom de classe) — une jumelle et sa source, à numéro égal, s'écraseraient leur
   provenance ; consigné, non corrigé (changer la contrainte touche le code en service).
   Un port de plus = des lignes de plus, sans migration ; N fichiers par port ; l'avatar de galerie
   et la voix de « Mes voix » y sont des entrées de provenance `asset`. Même convention d'adresse et
   de rôle que le lien de composition de `ROUTE §10.7.11` (pièce 1), mais une table DISTINCTE, pour
   une raison mesurée : une partie a UN parent (un arbre), un fichier d'entrée peut nourrir
   PLUSIEURS cards (déduplication par provenance). Les deux relations coexistent déjà sur une card
   dérivée : `derived_from` relie les cards, `InputProvenance` (provenance `app`) le fichier
   (`common/models.DerivedCardMixin`). Comme les lots derrière `batch_of`, les apps rejoindraient la
   table une à une derrière le lecteur — rien n'est urgent (`ROUTE §10.7.11`, D12).

**La suite — les ENTRÉES d'une card EXISTANTE : prompt, texte, fichiers (2026-11-25 ; plan proposé,
avis du concile ; confirmation de Fabien attendue avant tout geste de code).**
Né d'une remarque de Fabien : l'Imager porte son prompt dans la card d'entrée v4 et dans la modale ⚙,
pas dans le volet ; l'anonymizer porte sa description au volet (un RÉGLAGE, `sam3_prompt`) ; et les
fichiers d'entrée d'une card ne se remplacent pas. Mesuré le même jour : la cellule de prompt de la v4
est rendue dès qu'un modèle déclare le port `prompt` (imager, composer, synthesizer, avatarizer,
writer, translator) — l'anonymizer seul en est exclu, son port étant porté par un réglage.
- **Décisions de Fabien (25/11)** : ① la card d'entrée v4 ne sert qu'à configurer une NOUVELLE entrée
  — elle n'affiche jamais les entrées d'une card sélectionnée (essayé par le passé : perturbant) ;
  *(2026-12-29 : question rouverte par Fabien sous une autre forme, une card d'entrée portée par CHAQUE card :
  `CARD_DESIGN §11.2`, « imbriquer la card d'entrée ». Construite le 2026-12-31 : la card du HAUT de page ne montre toujours
  que du neuf ; chaque card de la file revoit et change ses fichiers dans son onglet « Éléments d'entrée ». La
  décision ③ vaut pour la consigne et les réglages ; les FICHIERS se changent dans cet onglet seul.)*
  ② la cellule de prompt dans la v4 de TOUTE app qui en a un ; ③ les entrées d'une card EXISTANTE
  (prompt compris) s'éditent dans la modale ⚙ ET le volet (état ②), synchronisés avec la card DE LA
  FILE ; ④ pas de rappel du prompt dans le volet sans sélection (état ① = la file) ; ⑤ accord de
  principe pour distinguer la CONSIGNE (`prompt`) du CONTENU à traiter (`work_text`).
- **Ce qui était déjà décidé et jamais construit** : `CARD_DESIGN §11.8` exigences 7 (remplacer les
  fichiers d'une card) et 8 (sections Entrée / Réglages / Sortie de la modale et de l'inspecteur),
  `§11.10` point 4 (la rangée de port de la v4 sert ces sections ; premier consommateur : la modale
  d'entrée du Studio, 2026-10-20) ; `ROUTE §4.3` (STALE : « son entrée a été remplacée »). Un TROU
  à combler, pas une décision à revoir.
- **Mesuré pour `work_text`** : le nom existe déjà au catalogue de fonctions
  (`synthesizer/function_specs.py:29`, « le texte à dire »), comme `work_document` (reader,
  describer) — deux vocabulaires de ports divergent, `INPUT_TYPES` ne connaît ni l'un ni l'autre ;
  le synthesizer reçoit ce texte sous DEUX ports de card, `prompt` (`text_content`) et `work_file`
  (`text_file`), « l'un OU l'autre » (`app_registry.py:620-639`) ; l'avatarizer et le translator
  rangent leur texte sous `prompt` ; le composer met description ET paroles balisées dans `prompt`.
- **Avis du concile** (cinq agents + décideur, 285 s, dossier mot pour mot ; consultatif) : Q1
  remplacer une entrée à tout moment SAUF pendant l'exécution, le résultat PÉRIMÉ et lisible, le
  fichier remplacé LIBÉRÉ et annoncé — unanime, avec une précision : dire « à relancer pour
  appliquer » ; Q2 le texte tapé devient une LIGNE de la table des entrées (4/5) plutôt que deux
  colonnes derrière un port ; Q3 unifier les deux vocabulaires MAINTENANT, `work_document` →
  `work_file` (le sens de la card) ; Q4 l'exclusivité « un seul à la fois » (l'avatar) en
  DÉCLARATION commune, lisible par l'UI (3 contre 1) ; Q5 séparer description et paroles du composer,
  après avoir vérifié que ses modèles acceptent les paroles à part ; Q6 ordre consigne → texte →
  fichiers, « tapé » et « envoyé au modèle » côte à côte ; Q7 la séparation description (entrée) /
  mode (réglage) de l'anonymizer est saine SI la cellule se masque en mode Classes par une
  déclaration. Trois corrections retenues : écrire « la card de la FILE » (jamais la v4) ; une
  EMPREINTE de la valeur texte pour la péremption (celle des fichiers ne suffit pas) ; une MIGRATION
  des textes existants avec le même repli que l'avatar. Dossier, avis et décision : scratchpad de la
  session (`concile_entrees_*`).
- **Cartographie complète, demandée par Fabien avant de trancher Q2 et Q3 (2026-11-26)** :
  - *Q2, le texte saisi* — ⚠ la DÉCISION existe : recadrage universel du 2026-08-30
    (`WAMA_APP_GENERATION_ROUTE.md:4230-4233`, point 3 : « le texte saisi DEVIENT un document
    textuel brut quand il entre en file […] rôle à l'entrée, nature au stockage »). Elle n'est pas
    RÉALISÉE (cas 6 de la matrice des voies d'import, mesuré le 2026-09-05,
    `MEDIA_STORAGE_TIERING.md:529`) : le texte est une colonne `TextField` partout, le synthesizer
    seul le matérialise (`.txt` dans `text_file` + `text_content`, `synthesizer/services.py:84-108`).
    Intention gardée (⏳). Fabien (26/11) : on garde l'état présent, on alignera plus tard le
    synthesizer ou l'inverse ; la forme de `work_text` (modalité « saisir » d'un port document
    matérialisé, ou valeur texte) attend sa décision.
  - *Q3, deux vocabulaires* — mesuré app par app (ports de la card contre ports d'entrée des
    process) : une card à un port PAR NATURE parle comme ses process ; une card à UN fichier de
    travail de plusieurs natures (`work_file`) voyait ses process le nommer hors vocabulaire
    (`work_media`, et `work_video` / `work_document` / `work_archive`, un process qui reçoit le
    fichier sous plusieurs natures en gardant un port par nature). Les MODÈLES déclarent `work_file`
    (57 de l'anonymizer, 21 du Hub…) : un jeton par nature dans les modèles redécouperait les cards
    sans rien gagner. ✅ **Aligné le 2026-11-26** (`33fc383a4`) : les trois jetons de nature du rôle
    travail au vocabulaire, `work_media` → `work_file`, imager `reference_image` → `work_image`
    (port et domaines). Le jeton porte le RÔLE (lu par les modèles, les onglets, le Studio, les
    outils, la table) ; la NATURE voyage dans l'`accept` de l'onglet et le `data_type` du port ; la
    COLONNE est l'affaire du lecteur des ports. Preuve : photo de tout ce que le commun calcule (22
    apps, 29 domaines, lectures d'arrivée de l'assistant, budget des ports non lus) et décisions du
    moteur sur les vraies cards (225), HEAD rejoué en mémoire contre l'arbre — 0 écart hors les ports
    visés. Garde : `tests_catalogues.FunctionCatalogConformiteTest` (un port qui nomme un rôle est
    un jeton ; écart listé : `work_text` du synthesizer).
    ⚠ **Régression rattrapée le même jour** (vue par la session du créateur dérivé) : les `inputs`
    des domaines de l'imager, dits « que rien ne lit », ont un lecteur — le REPLI de
    `studio_node_ports`, quand aucun modèle ne déclare de ports (base de test, installation sans
    catalogue), qui n'en retenait que les jetons de RÉFÉRENCE. Passé à `work_image`, l'imager y
    perdait son port image, et une ligne de lot son `-r` (`tests_batch_line_files`). La preuve de
    non-régression n'avait photographié que la base réelle, avec catalogue. Corrigé : le repli prend
    le jeton de travail d'un domaine qui couvre SEUL l'entrée (`app_registry._domain_work_ports`) ;
    mesuré sans catalogue sur 22 apps, seuls l'imager et sa jumelle bougent, vers la forme que leurs
    modèles donnent (`prompt` + `work_image`) ; avec catalogue, 0 écart.
- **Décisions de Fabien (2026-11-26)** : Q1 — on remplace une entrée seulement une fois le process
  ARRÊTÉ (le résultat existant devient périmé) ; Q4 — l'exclusivité « un seul à la fois » (l'avatar)
  devient une DÉCLARATION commune, lue par le rangement et la card ; Q5 — le composer SÉPARE paroles
  et description (style…), modale et volet ajustés en conséquence ; Q6 — l'ordre consigne → texte →
  fichiers et le « tapé / envoyé » côte à côte, acquis ; Q7 — description de l'anonymizer = entrée de
  la card, classes cochées en réglage avancé qui la complètent (un seul mode, l'intention de
  `ROADMAP §17quater` point 2 ; le livré a deux modes, `params.py:82`) — transmis à la session de
  l'anonymizer SEULEMENT après avoir vérifié et mesuré le prompt d'entrée de bout en bout.
- ✅ **Un port que le PIPELINE produit s'échange avec les entrées qui le produisent** (2026-12-16,
  Fabien : « on dépose soit un audio, soit un texte, jamais les 2 ») : un port REQUIS dont un process
  écrit le champ (`ProcessSpec.outputs`) prend `one_of` avec les entrées de ce process
  (`AppPipeline.producing_inputs`, `app_registry._produced_alternatives`, appliquée à l'UNION des
  modèles `app_input_ports` que lisent la card, le Studio et le serveur — posée d'abord sur la seule
  forme du Studio, la card la perdait : vu par la revérification du jour) — le lien est le CHAMP
  écrit, jamais le type de donnée. L'avatarizer : la Voix écrit l'audio que l'Animation exige, à
  partir du texte — l'obligation passe de « audio » à « audio OU texte » (mesuré sur les 22 apps du
  catalogue réel : la seule qui change). La règle « audio, URL ou texte » que sa page écrivait est
  retirée : la page lit l'obligation commune (`WamaInputSlots.unmetNeeds`, la lecture de
  `checkReady`). Garde : `tests_port_fields.APortThePipelineWritesCanComeFromItsInputsTest`, qui
  lit les DEUX surfaces (forme du Studio, `entry` de la card).
  ⏳ **Restent — trois chantiers ACCORDÉS par Fabien le 2026-12-16 (« Ok pour 1, 2 et 3 »), dans
  cet ordre :**
  1. **Q4, « un seul à la fois » en règle commune** : un groupe d'alternatives `one_of` est
     EXCLUSIF — remplir l'une vide l'autre, à la card et au stockage. Aujourd'hui en code pour
     l'avatar (`store_by_nature`, `keepOnlyAvatar` de `avatarizer/static/avatarizer/js/index.js`)
     et non tenu pour audio/texte : l'audio prime EN SILENCE (`avatarizer/views.py:199`, puis le
     lecteur de lot `views.py:549`, qui écrivent encore la règle « audio ou URL, sinon texte » à
     la main). Mesurer d'abord l'effet sur le synthesizer (son port de travail a `one_of` avec la
     consigne) avant de poser la règle.
  2. **Le texte de l'avatarizer en FICHIER** (« un prompt devient un fichier sauf si c'est une
     consigne ») : `work_text` déclare les formats de document (`input_extensions`, comme le
     composer et le synthesizer), un `.txt` déposé sur la zone principale va au port texte par sa
     nature, le texte tapé devient un `.txt` (`store_typed_content`, comme le synthesizer) ; la vue
     et le worker lisent le fichier ; la famille de l'avatarizer change dans `BATCH_FORMAT` (A → B).
  3. **La Voix par le pipeline du synthesizer** (arête `uses`, `ROUTE §10.6` point 7, non
     construite) : aujourd'hui la Voix appelle le même moteur de synthèse avec SES réglages,
     redéclarés en partie et sous d'autres noms dans `avatarizer/params.py` — vitesse, hauteur,
     pauses y manquent. Premier adopteur de l'arête ; le Studio et un pipeline personnalisé en
     héritent (Fabien : « il ne faut pas se mélanger les pinceaux »).
  **Relevé à la revérification du 2026-12-16, à reprendre avec ces chantiers** :
  - la jumelle `avatarizer_01` n'a PAS l'obligation : son `function_specs.py` généré date du
    2026-11-06 (entrée `prompt`, pas `work_text` — le manifeste `manifests/functions/avatarizer.speak.json`
    dit déjà `work_text`) et son `index.js` garde la règle écrite à la main ; elle suit à sa
    régénération (`app_sandbox substitute`) ;
  - le manifeste `manifests/apps/avatarizer.json` porte encore `one_of: []` sur `work_audio` et
    `work_text` : à réexporter (`manifest_export`) quand le travail en cours d'une autre session
    sur ce fichier est commité — le générateur lit cette facette (`views_gen.py`) ;
  - l'aide de la zone texte écrit ses formats et la règle à la main
    (`avatarizer/templates/avatarizer/index.html:86`, « TXT, MD, PDF, DOCX […] Un audio fourni
    prime sur le texte ») : elle suit les chantiers 1 et 2 ;
  - cas limites de la règle, absents du catalogue réel aujourd'hui : toutes les entrées d'un
    process producteur s'échangent (ses entrées facultatives comprises) ; `one_of` est par paires,
    sans fermeture transitive ; un port gardé dans la table commune des entrées (`port_field` rend
    `''`) n'est jamais vu produit ; le texte seul de l'avatarizer n'existe que parce que TalkingHead
    déclare `work_text` (`manifests/models/avatarizer__talkinghead.json`).
- 🔄 **Conversion AUTOMATIQUE d'une entrée vers ce qu'accepte le modèle** (décision de Fabien,
  2026-12-16 : « Je ne vois pas de raison de refuser certains formats audio. Est-ce qu'une
  conversion automatique serait envisageable, comme on fait les traductions automatiques en
  fonction de ce qu'accepte un modèle. Un mécanisme commun et partout pour un modèle qui accepte de
  l'audio. ») — même forme que le pipeline de prompts (`WAMA_LLM.md`, `PROMPT_TARGETS` : la langue
  du modèle décide de la traduction) : ce qu'une app DÉPOSE suit ses formats déclarés
  (`input_extensions`), ce que le MODÈLE lit se déclare au modèle, et le squelette convertit entre
  les deux avant l'appel. **Mesuré le jour même** : ✅ le décodage commun existe —
  `common/utils/audio_decode.py` (`decode_audio` : soundfile → PyAV → ffmpeg, m4a/aac/mp3 compris ;
  `transcode_to_wav`, déjà appelé par `albert_asr_backend.py:130` pour un fournisseur qui n'accepte
  que wav/mp3), employé par une dizaine de backends ; ⏳ AUCUN modèle ne déclare les formats d'entrée
  qu'il lit (la facette `formats` des manifestes de modèles décrit les POIDS — `format`,
  `can_convert_to` —, pas les entrées), donc chaque backend convertit à sa façon ou pas du tout.
  **Écart vécu** : l'avatarizer accepte au dépôt tous les formats audio d'`AUDIO_EXTENSIONS`
  (`app_registry.py:24`) puis les refuse hors `wav/mp3/flac/ogg` — son champ `audio_input`
  (`avatarizer/models.py:149`) et sa vue (`views.py:219`) réemploient `VOICE_SAMPLE_EXTENSIONS`
  (`app_registry.py:30`), la liste des ÉCHANTILLONS DE VOIX de clonage, pour la piste à animer. Un
  `.m4a` passe la card puis la vue le refuse. À faire : la déclaration côté modèle, la conversion au
  squelette (le jumeau de la traduction de prompt), puis retirer les refus d'app ; mesurer les
  autres apps qui filtrent ainsi (greper `FileExtensionValidator` sur un port audio).
- **Plan, dans l'ordre** (confirmé le 2026-11-26) : 1. jeton `work_text` ; 2. section Entrée générée de la
  modale ⚙ et du volet (prompt, texte) ; 3. remplacement des fichiers dans cette section (rangée de
  port de la v4, lecteur commun, péremption) ; 4. description de l'anonymizer dans la v4 (transmise à
  la session de l'anonymizer). L'étape 1 porte la FORME décidée ci-dessous (contenu en fichier) :
  le jeton, le filtre `role=` de `posted_text`, puis synthesizer, avatarizer, translator et paroles
  du composer ; l'option « résultat + entrées » du bouton ⬇ vient après.
  ✅ **1ʳᵉ marche (2026-11-26)** : le jeton `work_text` au vocabulaire (`kind: 'text'`, `accept:
  'document'`, rôle `travail`, après `work_document` : un document déposé garde son jeton) et le
  filtre `role=` de `media_paths.posted_text` — sans appelant encore. Mesuré : l'arbre avec et sans
  le jeton (retiré en mémoire) ne diffèrent que par le port `work_text` du process `generate` du
  synthesizer et de sa jumelle, devenu entrée de la card ; décisions du moteur sur les vraies cards
  identiques. Gardes : `tests_media_paths.PostedTextReadsTheRoleItIsAskedForTest`, et la garde de
  nommage des ports de process sans écart déclaré (un écart devenu jeton la fait rougir) ;
  contre-épreuves rouges.
  ✅ **2ᵉ marche, temps A (2026-11-26) — les LECTEURS reconnaissent un contenu texte, sans effet
  tant qu'aucun modèle ne le déclare** : la règle « port texte » au commun
  (`app_registry.is_text_port`, que `tool_api._is_text_port` délègue) et le port texte PRINCIPAL
  (`principal_text_port` : la consigne, sinon le contenu — la cellule de saisie de la card, l'entrée
  « texte » d'un nœud du Studio ; le composer gardera sa description dans la cellule) ;
  `entry_form` / `principal_entry` le lisent ; un contenu texte prend le type texte du Studio plus
  la nature de son jeton (`app_input_ports`), passe le filtre de domaine comme la consigne
  (`ports_for_domain`) ; le Studio lit l'entrée texte sur ce port et garde les liens enregistrés
  sur `prompt` (`generic_runner.primary_ports` / `create`, `graph_flow._app_carriers` — mesuré :
  2 pipelines et 13 exécutions relient un synthesizer par `prompt`, sans migration) ; la card tient
  un contenu rempli par sa saisie OU ses fichiers (`wama-input-slots.portFilled`) ; un document
  versé sur un port de contenu se reçoit par `media_paths.received_content` (le synthesizer l'essaie
  avant son fichier de travail). Mesuré : photos avec et sans catalogue et décisions du moteur, 0
  écart. Garde : `tests_designation_js` (un contenu rempli par la saisie ou le fichier, V8 sur le
  fichier servi ; rouge avec celui de HEAD).
  ✅ **2ᵉ marche, temps B (2026-11-26) — le SYNTHESIZER dit son texte comme un contenu** : ses
  moteurs déclarent `work_text` (`model_registry._tts_caps`), son domaine aussi (`app_modes`) ;
  le jeton est `multi` (plusieurs documents versés font un lot, comme le fichier de travail
  d'avant) ; un contenu déclaré par les MODÈLES porte le fichier texte de l'app (le port propre
  `work_file` lui cède) — dans le repli, celui que déclare le domaine, qui y remplace la consigne
  générique (`_domain_text_port`). ⚠ **Le catalogue ne bascule qu'à sa synchronisation** (tâche
  périodique, deux heures ; `sync_models --source synthesizer`) : jusque-là la card garde
  EXACTEMENT sa forme d'avant (mesuré, 0 écart), et la déclaration des ports couvre les deux
  formes — `prompt` → `text_content`, et `work_file`, ANCIEN NOM de `work_text`
  (`register_port_fields(…, aliases=)` : le même port, lu sous son ancien nom, sans partage de
  colonne ; exporté au manifeste `inspector.port_aliases`, rejoué par `apps_gen`). L'alias et la
  colonne de `prompt` se retirent quand le catalogue et le corpus des moteurs disent `work_text`.
  Le Studio lit un lien sur l'ancien nom au port renommé (`generic_runner._canonical_inputs`) ; un
  contenu gardé dans une colonne FICHIER reçoit le texte d'un lien au champ que la spec déclare
  pour le texte de l'entrée (`graph_flow`, `source_text`) ; le générateur pose la saisie d'une
  card sans consigne au même champ (`views_gen.prompt_port_field`). Mesuré : catalogue actuel 0
  écart ; repli et catalogue synchronisé (en mémoire) : seuls le synthesizer et sa jumelle
  bougent — un port `work_text`, la cellule de saisie, l'obligation `[["work_text"]]`, les
  arrivées de lot de l'assistant sous le même nom. Gardes : `tests_port_fields` (un alias nomme
  deux jetons, son port a sa colonne, l'ancien nom lit la même valeur), `tests_node_ports` (le texte
  est l'entrée principale, un document relié arrive sous les deux noms), `tests_catalogues`
  (la card réelle) ; contre-épreuves rouges.
  ⚠ **La bascule a eu lieu AVANT la relance** : la synchro périodique (19h12 UTC), dans un enfant de
  worker prefork qui a importé le code commité, a écrit `work_text` en base pendant que gunicorn
  servait l'ancien code — la card du synthesizer a perdu sa cellule de saisie jusqu'à la relance
  (21h15). Une déclaration que la DÉCOUVERTE écrit en base n'attend pas la relance.
  ✅ Après la relance : manifestes réexportés (`fc2fc5c76` : les quatre moteurs et l'app, mes faits
  seuls), jumelle `synthesizer_01` régénérée (son `ready()` rejoue l'alias), règle texte / chemin /
  URL de l'outil d'ajout posée par la session du créateur dérivé (`7c2802016`) — ⚠ elle fait d'un
  chemin REFUSÉ (fichier d'un autre compte) un texte au lieu d'un refus : rouge de
  `synthesizer.tests_creation…test_an_other_users_file_is_refused…`, signalé, à corriger dans
  `tool_api._text_as_file`. 🔄 *(relevé du 2026-12-26 : refus corrigé le 26/11 (`5eac1d671`) et alias
  retiré le 28/11 (`REMOVAL_LEDGER R256`) ; restent la colonne de `prompt` et les dix manifestes TTS.)*
  Restent : cette correction ; le retrait de l'alias `work_file` et de
  la colonne de `prompt` (les liens enregistrés du Studio et deux gardes les lisent encore) ; les 10
  manifestes TTS du Hub qui disent encore `prompt` (aucun n'ouvre de port de card) ; puis
  avatarizer, translator, paroles du composer.
  ✅ **Défauts relevés par le pilote, corrigés (2026-11-27)** : (a) l'exemple du gabarit de lot d'une
  app générée suivait l'ordre alphabétique de TOUTES ses natures — `.mp3` pour le synthesizer, sa voix
  de RÉFÉRENCE ; c'est désormais la nature de son entrée (`views_gen`, `a97942f42`) ; (b) les gestes
  nocturnes ne cliquaient pas l'« Ajouter » qu'une PAGE câble, et déposaient un `.wav` qu'une app hors
  domaine ne prend pas (`ui_smoke`, `2a1e42fa6`) : import de dossier du synthesizer et de sa jumelle,
  aperçu de la jumelle au vert, gestes sautés enfin mesurés — à la revérification, le choix de
  l'extension n'a plus qu'une règle (`_witness_extension`, lue par le témoin d'un dépôt et par la
  source d'un lot, `_lot_source_extension`), gardée sur tout le catalogue
  (`HarnessWitnessIsValidTest.test_a_lot_source_is_of_an_extension_the_app_takes`, contre-épreuve
  rouge sur 10 apps) ; (c) les tests copiés d'une jumelle
  suivent leur source (`app_sandbox substitute <jumelle> tests`, `da63f7e7f`). Révélés et laissés à
  leur domaine : `composer.settings` (la modale montre `remix_stems` vrai, la base faux — refusion des
  pistes), `synthesizer.voice_library_pick` (le bouton de voix recouvert par `.right-panel-content`
  au point de clic — volet), le trou de glu « marche B » de `synthesizer_01` (processing).
  ✅ **Fin du pilote (2026-11-28) — toute voix dit `work_text`, la transition est retirée** :
  (1) *les dix lignes de voix qui disaient encore `prompt`* (cinq moteurs installés du Hub, cinq
  propositions). Mesuré avant : le même rôle avait deux noms, et un tirage à qui l'on donne le texte
  d'une card écartait la moitié des voix quel que soit le nom donné
  (`select_model_id(task='text-to-speech', available_inputs=['work_text'])` rendait XTTS,
  `['prompt']` Kokoro ONNX) — aucun appelant ne le donne encore, d'où l'absence de symptôme. La
  tâche l'implique désormais (`TASK_DEFAULT_INPUTS`, `text-to-speech` → `work_text`) et les deux
  découvertes qui l'écrivaient chacune (`_tts_caps`, Phonon) lisent cette table ; les dix lignes sont
  réalignées par la route des manifestes (le manifeste EXTRAIT de la ligne, son entrée corrigée,
  `ingest.write_back` : `capabilities` seul bouge), les quatre manifestes versionnés avec. Après :
  les neuf voix du select disent `work_text`, le tirage sous `work_text` rend Kokoro ONNX. ⚠ Phonon,
  que sa DÉCOUVERTE déclare, est réécrit `prompt` à chaque synchro des workers encore sur l'ancien
  code : il se fixe à la relance (mesuré : la découverte de l'arbre émet `work_text`, aucun écart sur
  les quatre moteurs de l'app). Garde : `model_manager.tests…EntreesParDefautDeLaTacheTest.
  test_the_corpus_names_the_text_of_a_task_by_the_token_the_task_implies` (le corpus nomme le texte
  d'une tâche par le jeton que la tâche implique).
  (2) *l'alias `work_file` et la colonne de `prompt` retirés de la déclaration du synthesizer*
  (`REMOVAL_LEDGER R256`). Mesuré avant, base réelle : aucun lien du Studio par `work_file` (2
  pipelines, 9 liens d'exécution par `prompt`, lus par `generic_runner.create` sans la déclaration),
  aucune provenance ni ligne de la table des entrées sous ces noms. Le mécanisme `aliases=` reste
  pour la prochaine app qui renomme un port (avatarizer, translator) ; ses gardes le jugent sur une
  déclaration posée. La garde du texte saisi d'une vue d'ajout générée ne jugeait que les apps
  listant un port `prompt` : elle suit le port texte que la card saisit (`principal_text_port`).
  (3) *deux défauts du pilote du 26/11, trouvés à cette passe* : une ligne de lot du Studio qui
  porte un texte (`-p`, ou un `.txt` une ligne = un texte) n'avait plus de port sur un nœud
  synthesizer (« `prompt` n'a pas de port où entrer ») — `batch_parsers.line_to_ports` range le
  texte au port texte principal, la consigne sinon le contenu (`studio.tests_entries.LineToPortsTest`) ;
  et cinq tests d'arrivée de l'assistant nommaient encore l'argument `work_file` de
  `add_to_synthesizer`, rouges depuis la bascule (ils lisent l'argument déclaré,
  `arrival_arguments`).
  ✅ **L'AVATARIZER dit son texte comme un contenu, rangé dans la table des entrées
  (2026-11-29)** — deuxième app après le pilote, et la première dont le contenu n'a AUCUNE colonne
  fichier : son `.txt` vit dans la table commune, `text_content` en étant le cache. Mesuré avant,
  base réelle : 8 jobs dont 6 porteurs de texte (21 à 133 caractères), aucun lien du Studio vers
  un nœud avatarizer par `prompt` (ils arrivent par l'audio), TalkingHead seul à déclarer le texte
  (entrée facultative : il en tire les mots, donc les lèvres).
  (1) *La règle « un contenu saisi devient un `.txt` » passe au commun* — elle n'était écrite que
  dans `synthesizer/services.py` : `media_paths.typed_content` (le fichier reçu : UTF-8, nommé de
  ses cinq premiers mots) ; `port_fields.store_typed_content` (la NAISSANCE : rangé sur le port de
  contenu que le modèle d'élément déclare, dans sa colonne ou dans la table) ;
  `port_fields.follow_typed_content` (le cache ÉCRIT par un réglage : le fichier le suit, l'ancien
  libéré), appelée par les trois écrivains de réglages une fois l'élément enregistré
  (`batch_views.settings_saved` : ⚙ d'une card, ⚙ de son lot, étape du Studio — la fonction de
  réglage d'une app ne peut pas le faire, elle sert aussi à vérifier sans écrire). Le port se lit
  à la DÉCLARATION de l'app (`typed_content_port`), le cache à sa spec de détail
  (`typed_content_cache` : `source_text`, déjà lu par le Studio et le générateur pour ce même
  sens) — aucune déclaration neuve. Le Studio pose le texte d'un lien au cache de tout contenu,
  colonne fichier ou table (`graph_flow._app_carriers`). Le fichier ne SUIT le cache que pour un
  contenu que l'app ne prend qu'en saisie (`typed_only`, point 3) : un document VERSÉ n'est jamais
  remplacé par un `.txt` au gré d'un réglage (décision du 26/11 : il garde son original) — trouvé à
  la revérification ; aujourd'hui seul l'avatarizer expose son texte dans ses réglages. Le
  synthesizer range désormais ses entrées par ce même chemin (`create_synthesis` : l'élément naît,
  puis `store_port_inputs` pour un document versé et la voix de référence, `store_typed_content`
  pour un texte saisi) — il posait ses fichiers lui-même à la création, seconde façon de ranger.
  (2) *L'avatarizer* : `register_port_fields(AvatarJob, …, table=(*AVATAR_PORTS, TEXT_PORT),
  aliases={'prompt': TEXT_PORT})` — `prompt` reste l'ANCIEN NOM du port le temps que le catalogue
  et le manifeste de l'app disent le nouveau ; le domaine déclare `work_text` (lu sans catalogue) ;
  le process `speak` reçoit `work_text` (nature document), comme la synthèse du synthesizer ; la
  vue d'ajout et la ligne de lot font naître le fichier ; la page poste sous `work_text`.
  ⚠ **L'ordre de déploiement, tiré de la leçon du 26/11** (« une déclaration que la DÉCOUVERTE écrit
  en base n'attend pas la relance ») : TalkingHead garde `prompt` dans sa découverte et son
  manifeste jusqu'à la relance qui sert ce code — basculé avant, le catalogue ferait rendre au code
  ENCORE servi un onglet de fichier sur la card (le point 3 ci-dessous n'y est pas). Sa bascule est
  le geste d'APRÈS la relance (`model_registry._discover_avatarizer_models`, son manifeste, la
  réexportation de celui de l'app, la régénération d'`avatarizer_01`), puis le retrait de l'alias.
  D'ici là la card garde son port `prompt` et tout se range déjà sous `work_text` : mesuré, photos
  avec le catalogue de la base — 0 écart sur une card.
  ✅ Bascule faite le soir même, la relance (22:33) servant ce code : TalkingHead dit `work_text`
  dans sa découverte et son manifeste. ⚠ La base ne la reçoit qu'à la synchro d'un processus qui
  porte ce code (au démarrage complet, `model_manager/apps.py:144`, ou la tâche périodique des
  workers relancés après elle) ; la relance de 22:33 n'a redémarré que les workers de gunicorn et de
  Celery — le maître gunicorn datait du 27/11, et `start_wama_prod.sh` (qui joue `migrate`, l.194)
  n'a pas été repassé : `avatarizer/0028` attend un démarrage COMPLET.
  (3) *Un contenu ne se VERSE que dans une app qui déclare ses formats* — trouvé aux photos : le
  catalogue synchronisé, la card de l'avatarizer gagnait un onglet « Texte de travail » ouvert à
  tout fichier, que sa vue ne lit pas. La nature du jeton (`document`) ne tient que si l'APP
  déclare des extensions de cette nature (`input_extensions` : c'est elle qui lit le document — le
  synthesizer `.txt .md .csv .pdf .docx` ; `app_registry.content_types(accept, app)`). Sans elles
  le port est en SAISIE seule (`app_registry.typed_only`) : pas d'onglet (`input_slots`), pas
  d'argument d'arrivée de fichiers (`generic_runner._file_arguments`), et une valeur donnée à
  l'outil d'ajout y est toujours un texte (`tool_api._text_as_file`). Ouvrir le document à
  l'avatarizer serait donc une déclaration (ses formats, sa vue), pas un effet de bord du jeton.
  Le geste existant reste : un document déposé sur la cellule de saisie en remplit le texte
  (`avatarizer:extract_text`).
  → *Le geste est COMMUN depuis le 2026-12-15* (Fabien : « Un prompt devient un fichier partout sauf
  si c'est une consigne », puis « geste commun ») : sur la cellule de saisie de TOUTE card
  (`wama-input-slots.js`, `wireDocumentDrop`), un port qui se verse reçoit le document tel quel par son
  input ; une consigne, ou un contenu pris en saisie seule (l'avatarizer, par sa déclaration), reçoit
  son texte (`common:document_text`, `document_text.read_text`). Jamais un lot. La vue de l'avatarizer
  est retirée (`REMOVAL_LEDGER R300`).
  (4) *Le générateur suit* : `views_gen.card_entry` dit `content_port` quand la saisie de la card
  est un contenu ; la vue d'ajout générée range alors le texte sur son port une fois l'élément
  créé (un document versé sur ce même port prime, gardé tel quel). `avatarizer_01` (apps, vues) et
  `synthesizer_01` (vues) régénérées.
  (5) *Les textes existants* : migration `avatarizer/0028_spoken_text_to_element_inputs` — chaque
  job porteur de texte reçoit son `.txt` par la même règle (`typed_content`, `adopt_file`) ;
  `text_content` n'est pas touché. Compté à blanc sur la base réelle : 6 fichiers à écrire pour 6
  jobs, 0 déjà rangé. **Elle se joue à la relance**, pas à la main.
  (6) *Deux défauts du lecteur trouvés en chemin, corrigés* : un port renommé (`aliases`) que la
  TABLE garde ne se lisait ni ne se rangeait sous son ancien nom (`port_files`,
  `store_port_inputs` ne passaient pas par `canonical_port` — l'alias du synthesizer visait une
  colonne) ; remplacer le fichier d'un port à COLONNE par `store_port_inputs` ne libérait pas
  l'ancien (la règle n'était écrite que pour la table).
  Gardes : `tests_port_fields.ATypedContentIsTheFileOfItsPortTest` (naissance, suivi du cache,
  écrivain de réglages, vue générée — sur tout modèle qui range un contenu, colonne ET table),
  `TheCommonTableKeepsAPortWithoutColumnTest.test_a_renamed_port_of_the_table_is_stored_and_read_
  under_its_name`, `tests_catalogues` (un contenu ne se verse que dans une app qui déclare ses
  formats), et la vue de l'app (`avatarizer.tests_named_avatar`).
  ✅ Après le démarrage complet du 29/11 au soir (mesuré) : `0028` jouée — les 5 jobs porteurs de
  texte ont chacun leur `.txt`, qui dit leur texte (le 6ᵉ compté à blanc, un job témoin des gestes,
  avait été retiré entre-temps) ; la base dit `work_text` pour TalkingHead ; les cards avec le
  catalogue réel sont celles que la simulation en mémoire annonçait (0 écart). L'ancien nom
  `prompt` est retiré (`REMOVAL_LEDGER R259`), le manifeste de l'app reporté (ses ports, sa
  déclaration), `avatarizer_01` régénérée. ⚠ Trouvé au retrait : le Studio porte le texte d'une
  entrée (la card universelle, un lien enregistré) sous le nom `prompt` (`studio/services/entries`),
  que `graph_flow` lit déjà comme le texte du nœud ; `generic_runner.create` ne le lisait que pour
  une app dont l'entrée principale est le texte — pour l'avatarizer (entrée principale : l'audio),
  c'était l'ancien nom de port qui le rattrapait. Règle du Studio, posée au seul endroit qui
  normalise les entrées d'un nœud (`generic_runner._canonical_inputs`) : un texte reçu sous `prompt`
  arrive au port texte PRINCIPAL du nœud (`principal_text_port`) quand le nœud n'a pas de port de ce
  nom — garde `studio.tests_graph_flow.TheAvatarSpeaksFromTheStudioTest`, contre-épreuve rouge.
  ✅ *(relevé du 2026-12-26 : plus aucun reste depuis le 01/12.)* Restent : translator (✅ le 2026-12-01,
  ci-dessous), paroles du composer (✅ le 2026-12-01,
  ci-dessous).
  ✅ **Un seul lecteur du texte d'un document (2026-12-01, `REMOVAL_LEDGER R262`)** — relevé à la
  revérification du 30/11 comme deux extracteurs ; la mesure sur les 93 documents réels de la base en
  a trouvé QUATRE à côté de la couche texte commune `document_text` (synthesizer et lots par PyPDF2,
  describer par PyMuPDF, RAG par le lecteur des lots). `document_text.read_text` les remplace tous,
  formats `READABLE_EXTS` : un DOCX rend son CONTENU (corps, tableaux et zones de texte compris,
  notes ; ni en-têtes, ni pieds, ni commentaires — que la couche garde pour l'occultation) ; un PDF son
  texte natif par page, les titres en lettres espacées recollés (« W A M A » → « WAMA ») par une règle
  mesurée : l'option `TEXT_INHIBIT_SPACES` de MuPDF appliquée partout collait tous les mots d'un PDF
  LaTeX (21 358 → 13 279 mots), la règle « par ligne » encore deux lignes ; retenue, une espace déduite
  n'est retirée que sur une ligne qui porte ses propres espaces et entre deux caractères isolés —
  seuls les 5 titres espacés changent sur les PDF réels. Les fins de ligne se lisent comme en mode texte
  (écart trouvé à la mesure : `\r\n` gardé sur 4 `.txt`). Pour le synthesizer, rien ne change sur ses
  57 documents réels ; la lecture « cellules jointes » de son CSV n'est pas reprise : les lots lisent le
  CSV BRUT pour sa structure, et aucun CSV réel n'existe. Reste : désinstaller PyPDF2 par la route.
  ✅ *PyPDF2 désinstallé le 2026-12-01 (`REMOVAL_LEDGER R267`)* : aucun appelant, aucune librairie qui
  le requière dans les deux venvs (`pip show` : « Required-by » vide ; plan de la route : aucun
  requérant, paquet ni manifeste) ; PyMuPDF, la librairie de la couche, lisait mieux les 88 documents
  mesurés (8 PDF où PyPDF2 perdait des caractères ou collait des mots). Retiré par la route des
  deux venvs (`uninstall_library`), sa ligne du registre et son manifeste retirés
  (`un_write_back_library`, le geste de `un_ingest`), le repli mort `pypdf` de `media_probe` avec
  lui, ses deux vulnérabilités connues sorties de la base OSV.
  ✅ **Le TRANSLATOR dit son texte comme un contenu (2026-12-01, `REMOVAL_LEDGER R263`)** — troisième
  app, la première NÉE D'UN MANIFESTE (Fabien : « une app en développement, pas une jumelle ») : sa
  source est son brouillon (`manifests/app_drafts/translator.json`), la jumelle `translator_01` se
  régénère. Mesuré avant, base réelle : 1 card, un PDF versé, aucun texte saisi, colonne `work_file`
  vide ; aucun modèle du catalogue ne déclare ses entrées (sa card vient du REPLI de
  `studio_node_ports`, sur les domaines).
  (1) *Le brouillon* : les ports `prompt` (« Texte à traduire », une consigne) et `work_file` (le
  document, « l'un ou l'autre ») deviennent UN port `work_text` (saisi ou versé, requis, plusieurs
  documents = un lot), que nomment ses deux domaines (Texte, Document) et ses deux process (OCR,
  traduction) ; sa colonne est déclarée — `inspector.port_fields` : `work_text` → `source_document`,
  la forme du synthesizer (`text_file`), pas un renommage de colonne (règle de ce §) ; le cache du
  texte saisi reste `prompt` (`detail_spec.source_text`) — c'est lui que lit la glu du résultat
  instantané, écrite et validée par le rôle `codegen` ; le réglage « Texte à traduire » est RETIRÉ :
  un contenu n'est pas un réglage, sa copie en base ne s'édite jamais directement (décision du
  26/11 ; le synthesizer n'en a pas non plus) — l'édition d'une entrée existante viendra de la
  section Entrée (plan, étape 2). Le texte saisi devient le `.txt` de `source_document` à l'ajout
  et se traduit comme un document versé (`translate_document`, bloc par bloc) ; le résultat
  instantané, lui, traduit la frappe d'un seul tenant (`translate_text`, rien d'enregistré).
  (2) *Quatre défauts du commun trouvés en chemin, corrigés* : le repli des ports gardait le port
  générique `work` à côté d'un contenu texte qui couvre déjà sa nature fichier (le Translator liste
  `document` dans ses entrées : deux onglets, un argument `work` à son outil d'ajout) —
  `app_registry.studio_node_ports` ; l'onglet d'un contenu ouvrait la médiathèque NON filtrée (son
  type `prompt` comptait comme une nature fichier ; le synthesizer aussi) — `input_slots` ; la vue
  d'ajout générée lisait le texte saisi sous son CHAMP seulement, quand l'outil d'ajout de
  l'assistant et du Studio le poste sous l'id du PORT (`_deposit_on_card`) — `synthesizer_01`
  répondait « Rien à ajouter » à un texte donné par l'assistant : `views_gen` lit
  `media_paths.posted_port(request, <port>, <champ>)` ; le gabarit des modèles (création de zéro)
  donnait à un port une colonne à son nom même quand l'app en déclare une autre (le « deux fois »
  ci-dessus) et ne rendait le cache d'un texte saisi que s'il était un réglage — `models_gen`.
  Et un de la route : une chaîne `substitute <née d'un manifeste> 'models…,views…'` rendait les vues
  avec le modèle que le processus avait chargé (une colonne retirée encore vidée par ⧉) — après un
  `models`, une app née d'un manifeste s'introspecte dans un sous-processus, comme à sa création
  (`app_sandbox._introspected_data`). L'aide de la cellule de saisie vient de la description du port
  quand aucun réglage ne la porte (`templates_gen`).
  (3) *Mesuré* : photo de ce que le commun calcule sur les 22 apps (ports, forme d'entrée, onglets,
  arguments de l'outil d'ajout), avant/après, registre de la jumelle simulé en mémoire : seuls
  `translator_01` (un port `work_text`, outil `add_to_translator_01(work_text, domain, …)`) et
  l'onglet de la médiathèque du synthesizer et de sa jumelle (`all` → `document`) bougent. Jumelle
  régénérée (`models+apps+params+function_specs`, `views+templates`) : migration
  `translator_01/0005` (retrait de `work_file`) ; page rendue par le code neuf : la cellule de saisie
  remplit `work_text`, un seul onglet requis ouvert sur les documents, la zone instantanée, plus de
  réglage « Texte à traduire ». Gardes : `tests_catalogues` (un contenu texte : médiathèque sur sa
  nature, aucun second port de travail pour elle — sur tout le catalogue), `tests_port_fields` (la
  vue générée lit le port puis le champ), `tests_codegen_from_scratch` (chaque brouillon : une
  colonne par port, le cache déclaré ; la route relit à neuf), `tests_born_app_tools` (le texte
  donné à l'outil devient le `.txt` de la card) ; l'exemption `NOT_A_PORT` du translator est retirée.
  ⚠ À la relance de gunicorn et des workers : `translator_01/0005` est déjà jouée (la route migre la
  jumelle) — la page de la jumelle servie par l'ancien code échoue jusque-là.
  ✅ **Revérification des deux étapes (2026-12-01, relecteur au contexte neuf + relecture,
  `REMOVAL_LEDGER R264`)** — corrigé : (a) la lecture d'un DOCX ne prenait que les nœuds `w:t` :
  tabulations et sauts de ligne de ses runs revenus (`_paragraph_reading_text`, comme `python-docx` ;
  mesuré : 68 et 46 dans l'article rPPG, le seul des 10 DOCX réels qui en porte — le seul des 93
  documents qui change), une zone de texte lue une fois (`mc:Fallback` sauté à la lecture, gardé
  pour l'occultation ; aucun DOCX réel n'en porte) ; (b) deux lecteurs du texte natif d'un PDF
  oubliés par la mesure de l'étape 1 — l'extraction directe du reader et le PDF → texte du
  converter — lisent `read_pdf_pages` (12 PDF réels : seul `wama_fiches` change, ses titres
  recollés) ; (c) la colonne d'un port, relue trois fois dans le générateur, se lit
  `models_gen.declared_port_storage` ; le filtre des natures fichier d'un port,
  `app_registry.file_natures` ; un contenu déclaré entre dans le repli même si les entrées de l'app ne
  listent pas `prompt` ; (d) le commit `682dc9dae` avait emporté trois hunks d'une autre session
  (`tests_catalogues`), ressortis par `c207215a7`. Infirmé : le describer n'a pas perdu de format —
  il ne déclare que des formats que `read_text` lit, et l'outil d'ajout refuse tout autre format
  avant le worker (`tool_api._deposit_on_card`, `port_takes`). Limite dite : `_rejoin_spaced` recolle
  deux mots d'une lettre séparés par une espace seulement déduite (aucun cas réel).
  ✅ **Les PAROLES du composer séparées de sa description (2026-12-01, `REMOVAL_LEDGER R268`)** —
  étape 3, accordée par Fabien (« les paroles doivent être séparées de la description »). Mesuré
  avant, base réelle : 87 générations, 37 paroles dans la colonne `lyrics` (9 sans balise, jusqu'à
  2 428 caractères), 3 dans la description balisée (aucune les deux), 6 paroles d'entrée horodatées.
  Les trois questions posées à Fabien sont restées sans réponse ; retenues, les options recommandées,
  chacune dans le droit fil de l'écrit : saisie et correction dans le champ « Paroles » de ⚙ (et le
  volet), qui devient l'éditeur du fichier ; des paroles balisées dans la description en SORTENT ;
  un fichier versé se lit par le lecteur commun.
  (1) *Le contenu* : `work_text`, dans la table commune des entrées, `lyrics` en étant le cache —
  DÉCLARÉ (`register_port_fields(…, caches=)`, nouveau) parce que la spec du volet nomme la
  description (`source_text`). Le générateur le porte (`inspector.port_caches`, `apps_gen`). Le
  composer déclare déjà des formats de document (`.txt .md .csv .pdf .docx`, ceux de ses lots) : par
  la règle commune, ses paroles se VERSENT aussi — l'effet voulu (« on peut fournir un fichier de
  paroles »), un onglet de la card ouvert sur les documents.
  (2) *Le suivi du fichier, précisé au commun* : il suivait son cache pour un contenu en saisie
  seule ; il le suit aussi quand le port n'a PAS ENCORE de fichier — un fichier présent se garde,
  `.txt` compris (décision du 26/11). Le cache écrit par un PROCESS (paroles écrites par
  `write_lyrics`, écoutées dans le morceau) fait suivre le fichier comme un réglage
  (`task_skeleton._follow_written_content`). ⚠ *Corrigé à la revérification du même jour* : la
  première version faisait aussi suivre un `.txt` présent — elle aurait réécrit le `.txt` VERSÉ d'une
  synthèse avec le texte nettoyé que sa tâche remet en cache après chaque traitement (relevé par le
  relecteur au contexte neuf).
  ✅ **Recadré par Fabien le 2026-12-02 — UN chemin** : *« Je ne vois pas de raison de retirer le
  fichier de paroles. Si on verse un fichier, le chemin emprunté doit être le même que l'on écrive
  les paroles ou copier/coller ou qu'on verse un fichier. Et on avait déjà dit que seules les
  consignes restent en champ dans la base. Les contenus, eux, deviennent un fichier »*. L'écart
  que la revérification avait inscrit comme une décision à prendre (une correction dans ⚙ changeait
  les paroles chantées, pas le fichier présent — `SETTING_EDITS_A_VERSABLE_CONTENT`) contredisait
  la règle du 26/11 (« la copie en base n'est qu'un cache […] l'édition passe par le fichier ») :
  il est SOLDÉ, la liste retirée. `follow_typed_content` distingue ses DEUX écrivains :
  une SAISIE de l'utilisateur (`typed=True`, passée par `batch_views.settings_saved` : la ⚙ d'une
  card, celle de son lot, une étape du Studio) devient TOUJOURS le fichier du port, comme à la
  naissance de la card — le fichier remplacé, un document versé compris, est libéré ; enregistrer
  sans changer le texte ne touche à rien (le document versé est lu par l'extracteur commun,
  `content_file_text`, fins de ligne d'un formulaire comprises). Un PROCESS, lui, ne remplace
  jamais un fichier présent (le texte nettoyé du synthesizer). Aucun onglet n'est retiré : des
  paroles se tapent, se collent, se corrigent ou se versent.
  (3) *La séparation* : une règle, `vocals.separate_lyrics`, lue par la card et l'outil d'ajout
  (`views.generate` — la description par son rôle de consigne, les paroles par leur rôle de
  contenu, `posted_text(role=…)`), la ligne d'un lot, la ⚙ et la migration ; `prepare_prompt` lit
  encore une description balisée, REPLI d'une génération d'avant tant que la relance n'a pas joué
  `composer/0037` (compté à blanc : 3 descriptions coupées, 40 fichiers à écrire, aucun mot perdu).
  (4) *Les modèles* : un modèle qui CHANTE prend des paroles — `model_manager.FLAGGED_INPUTS` (le
  pendant d'`ADDED_MODALITIES`), lu par la découverte du composer ; les manifestes de YuE2,
  ACE-Step 1.5 et MiniMax Music 3 le disent, projetés par clé (`ingest.write_back`, seule
  `capabilities.inputs_optional` a bougé). Le repli sans catalogue donne la consigne ET le contenu
  quand le domaine nomme les deux (le composer), la consigne restant la saisie de la card. Le moteur
  reçoit toujours description et paroles réunies (`prepare_prompt`) : son contrat ne change pas.
  Photo, catalogue réel : la card a un port `work_text` (onglet « document »), la saisie reste la
  description, `add_to_composer` gagne `work_text`. Jumelle `composer_01` régénérée (`apps`,
  `views+templates`). Gardes : `tests_port_fields` (cache déclaré, suivi d'un `.txt`/d'un `.pdf`, un
  process qui écrit le cache, la déclaration qui voyage, la vue générée), `tests_catalogues` (le
  repli à deux textes), `model_manager…test_the_corpus_names_the_text_of_a_task…` (un chanteur
  déclare ses paroles), `composer.tests_vocals` (les quatre portes de la séparation).
  ⏳ Restent : un fichier de paroles HORODATÉES en entrée (le JSON de WAMA) ; vider le champ
  « Paroles » laisse son dernier `.txt` (la règle commune : un texte vide ne retire pas l'entrée).
- **Lecture du texte d'un dépôt (accord avec la session du créateur dérivé, 2026-11-26, `2fe4aa8a0`)** :
  `media_paths.posted_text` rend le PREMIER texte posté parmi tous les ports texte (l.708-713), la
  consigne et le contenu confondus — juste tant qu'il n'existe qu'un jeton texte (`prompt`, rôle
  `port: 'prompt'`, seul de `kind: 'text'` au 26/11). Le livrable du jeton `work_text` (rôle
  `port: 'travail'`) lui ajoute dans le même geste un filtre `role=` lu au champ `port` du
  vocabulaire (`'prompt'` = consigne, `'travail'` = contenu ; sans `role`, la forme d'aujourd'hui),
  et porte ses appelants : composer (description / paroles), synthesizer et avatarizer (le texte à
  dire en `role='travail'`) ; imager et anonymizer gardent la consigne. Une vue ne nomme jamais
  l'id d'un port (règle de `received_work`). `_deposit_on_card` poste chaque port texte sous son id
  et ne dépend pas de `posted_text`.
- **Le texte saisi : la CONSIGNE en base, le CONTENU en fichier** (décision de Fabien, 2026-11-26,
  après cartographie mesurée et avis du concile). ⚠ RÉVISE le point 3 du recadrage universel du
  2026-08-30 (`WAMA_APP_GENERATION_ROUTE.md` « le texte saisi DEVIENT un document textuel brut quand
  il entre en file ») : seul le CONTENU le devient ; la consigne reste une valeur.
  - **Le critère est le RÔLE que DÉCLARE LE PORT**, jamais la longueur ni l'app : une consigne est un
    PARAMÈTRE de ce que le modèle exécute (port `prompt`, rôle `port: 'prompt'`) ; un contenu est une
    DONNÉE que l'app traite (jeton `work_text`, rôle `port: 'travail'`, nature document). Un texte
    « à la fois consigne et contenu » se tranche par le port qu'il remplit : une app qui a les deux
    déclare deux ports, comme le writer a déjà sa consigne et son `reference_document`.
  - **Mesuré sur la base réelle** (lecture seule) — consignes : imager `prompt` (n 36, max 2083,
    p95 515) et `negative_prompt`, composer `prompt` (max 409), anonymizer `sam3_prompt` (max 63),
    writer `prompt` et `style_instruction` ; contenus : synthesizer (`text_content` 97 + `text_file`
    98, déjà matérialisé en `.txt`, `synthesizer/services.py:83-85`), avatarizer `text_content`
    (max 133), composer `lyrics` (max 2428 ; réglage `params.py:75` ET sortie des process
    `write_lyrics` / `extract_lyrics`), translator « Texte à traduire » (`prompt` de l'app générée).
    L'imager porte un `prompt_file` jamais rempli (`imager/views.py:347-351` : le lot vit sur le BATCH).
  - **Une consigne reste en base** (avec sa version envoyée, `prompt_processed`, et le pipeline de
    prompts) ; elle s'exporte en `.txt` AU MOMENT de l'export, motif `output_text` existant
    (`common/utils/batch_views.py`) — aucun fichier stocké.
  - **Un contenu devient un `.txt` à « Ajouter à la file »**, rangé dans la table commune des entrées
    sous `work_text`, traité EXACTEMENT comme un document déposé : extraction, « Envoyer vers… »,
    chaînage des pipelines (le process du synthesizer lit déjà un port `work_text` de nature
    document), remplacement après arrêt, `STALE`. Le résultat instantané du translator ne s'y oppose
    pas : il joue sur un élément NON enregistré, rien en file ni en base
    (`codegen/views_gen.py:1010-1036`) — le fichier ne naît qu'à l'ajout.
  - **Un fichier de contenu VERSÉ (sans passer par la saisie) se garde TEL QU'IL EST** (question de
    Fabien, même jour) : `.docx`, `.pdf`, `.md`… restent l'original, sous le même port `work_text` —
    c'est ce que fait le synthesizer (`services.py:76-81` : l'un OU l'autre, l'original rangé tel
    quel) ; seul le texte TAPÉ devient un `.txt`, faute d'original. Le texte se lit par l'extracteur
    commun (`document_text.read_text`, depuis le 2026-12-01) ; la forme d'origine sert à qui la garde (le
    translator rend le document traduit dans son format). Un `.txt` déposé peut aussi être un LOT
    (une ligne = un élément) : c'est la ZONE où on le dépose qui départage (rôle lot ou travail),
    jamais son extension — la règle du 30/08 (« c'est le GESTE qui départage, pas le jeton »).
  - **La copie en base d'un contenu n'est qu'un CACHE dérivé** (affichage, recherche, RAG) — le texte
    nettoyé du synthesizer, l'équivalent du « envoyé » d'une consigne : jamais éditée directement ;
    l'édition passe par le fichier (`Surface.text_value`, révision « corrigé à la main », aval `STALE`).
  - **Composer** : les paroles tapées ou écrites par `write_lyrics` deviennent un fichier, comme
    l'étaient déjà les paroles horodatées d'entrée et de sortie (`input_lyrics_timed`,
    `rendered_lyrics_timed`, JSON `nature='lyrics'`, `composer/tasks.py:905` ; éditées comme texte,
    `composer/surfaces.py:149-150`). Effet voulu (Fabien) : on peut FOURNIR un fichier de paroles en
    entrée, horodatées comprises.
  - **Writer** (app inachevée) : deux CONSIGNES, le fond (`prompt`, « Ce que le document doit dire
    et pour qui », `stales: write`) et la forme (`style_instruction`, « Consigne de forme »), toutes
    deux `kind: intent` du pipeline de prompts (`manifests/app_drafts/writer.json:70-118,246-260`) ;
    le matériau passe par `reference_document`. Il reste donc en base — à revoir quand l'app sera
    terminée (Fabien : « faire au mieux avec l'existant »).
  - ✅ **Livré le 2026-12-02** (le plan s'était arrêté à UN fichier d'entrée par card ; demande de
    Fabien : « ce n'est pas seulement les fichiers d'entrée, c'est aussi les fichiers
    intermédiaires […] Peut-être que le chantier n'a pas été au bout ») : « Les entrées » et
    « Tout » réunissent le fichier de CHAQUE port de la card et sa consigne en `.txt`
    (`port_fields.card_inputs`, `instruction_fields`), sur le ⬇ d'un lot ET d'une card
    (`export_formats.card_content_entries`) ; les paroles horodatées sont offertes parmi les
    sorties d'étape (`surfaces.text_fields`). Détail : `WAMA_APP_CONVENTIONS §6.3`, « contenu au
    choix ».
  - **Le ZIP « résultat + entrées »** est une OPTION du menu du bouton ⬇, pas le défaut (Fabien) :
    l'utilisateur prend le seul média de sortie, ou l'ensemble pour la reproductibilité. Le menu
    porte déjà des entrées à adresse et à titre de section (`_download_button.html:61-71,99-109`,
    sorties d'étape `?output=` depuis le 2026-11-19) ; l'ensemble = les résultats, les fichiers
    d'entrée de la table commune et les consignes rendues en `.txt` à l'export.
  - **Le générateur** émet `work_text` pour les apps générées qui ont un contenu (translator), pas
    pour celles qui n'ont qu'une consigne (writer) ; les jumelles suivent à leur régénération.
  - **Avis du concile** (5 avis, relecture de rang 1,3 et 1,7 pour la séparation) : majorité pour
    la séparation, reformulée « paramètre / donnée d'entrée » ; un avis pour tout en base, un pour
    tout en fichier, un pour le 30/08 tel quel. Deux de ses objections se sont révélées fausses à la
    lecture du code : le fichier « à chaque frappe » du translator (rien n'est enregistré avant
    l'ajout) et une surface qui éditerait déjà `lyrics` (elle édite les paroles HORODATÉES).

Gardes : `wama/common/tests/tests_port_fields.py` — tout port d'une card a le champ qui garde sa
valeur (ports lus dans le corpus versionné des modèles ; écarts `GAPS` et jumelles en attente de
projection, deux listes qui ne peuvent que baisser) ; aucun port ni champ fantôme ; les copies qui
restent disent ce que dit le lecteur ; un champ partagé rend à chaque port le fichier de sa nature.
Contre-épreuves en mémoire, cinq rouges (déclaration retirée, homonyme oublié, partage ignoré, champ
fantôme, copie divergente). Le passage d'un port dans la table (2026-11-25,
`APortLeavesItsColumnWithoutLosingAnythingTest`, et l'ancienne colonne partagée dans
`AFieldSharedByTwoPortsTest`) : repli lu, colonne vidée et fichier libéré à l'écriture, lecteurs de
déclarations qui nomment un port ; sept contre-épreuves rouges (repli retiré, colonne gardée, nom de
port ignoré, nature ignorée, déclaration `table` retirée, ancienne colonne fantôme, `set_avatar` qui
range tout sur la photo).

### 6.14 Le vocabulaire des entrées : consultable, fermé, et ses rôles à UN domicile (2026-12-02)

> Question de Fabien : *« en ce qui concerne l'ajout de ports, faut-il un registre des ports
> permettant d'en rajouter manuellement ? Sachant qu'on a déjà le registre des types de médias,
> et registre des entrées et sorties du monde data »* — et le rappel : *« la nature d'un fichier
> et le port ne sont pas la même chose »*.

- **Un jeton d'entrée est un RÔLE × une NATURE, plus un usage** (`ROUTE §S2bis.6bis`, deux axes
  orthogonaux) : la nature dit ce que le fichier EST (`MEDIA_CATEGORIES`), le rôle ce qu'il FAIT
  (`travail`, `reference`, `prompt`). Une nature ne se traduit donc pas en jeton : un audio est
  `work_audio` ou `reference_voice`, et `reference_document` / `reference_layout` partagent rôle
  et nature. Seul le modèle sait ce qu'il consomme — c'est pourquoi un manifeste qui écrit une
  nature (`audio`) à la place d'un jeton est refusé, pas corrigé.
- **Pas de registre à ajout manuel.** Le critère de `WAMA_DATA_WORLD §9quinquies.2` le tranche :
  un jeton n'apporte que des MOTS (libellé, rôle, nature), ses lecteurs sont génériques
  (`studio_node_ports`, `input_match`) ; un tiers ne doit pas pouvoir l'ajouter (le refus d'un
  jeton inconnu est voulu, `manifests/builtin/model.py`) ; la liste est bornée par deux axes
  fermés. C'est un VOCABULAIRE à domicile unique (`app_modes.INPUT_TYPES`), ce que
  `MEDIA_STORAGE_TIERING §9` disait déjà. Un jeton neuf se déclare dans le code, sur décision
  (`work_video` le 25/11, `work_text` le 26/11) ; la card, le Studio et l'outil de l'assistant
  suivent seuls. Mesuré le 2026-12-01 : 0 jeton hors vocabulaire au catalogue (932 lignes) et
  au corpus.
- **Consultable** (décision de Fabien, 2026-12-02) : registre DÉRIVÉ `input_ports`, page
  « Entrées des cards » (`common:input_ports_catalog`), jumelle de `media_formats`. Chaque jeton
  y dit son rôle, sa nature, les apps dont la CARD l'offre (`studio_node_ports`), celles dont
  un TRAITEMENT le reçoit (`work_video`, `work_document`, `work_archive` ne sont le port
  d'aucune card) et le nombre de modèles du catalogue qui le déclarent. Rien ne s'y ajoute.
- **Les rôles ont un domicile** : `catalog/function_catalog.INPUT_GROUPS` (les trois rôles d'une
  card) à côté de `PORT_GROUPS` (les deux qu'un process prend) — dans la glu des ports typés,
  que les deux mondes lisent. Ils étaient écrits à sept endroits (`builtin/app.py`, trois
  générateurs, deux tests).
- ⏳ Ce qui manque pour qu'un port vraiment neuf serve : faire arriver sa valeur au MOTEUR. Le
  contrat d'un backend nomme ses paramètres un par un (`MUST_READ`) ; rien ne transmet « chaque
  port déclaré ». Chantier non ouvert.

## 7. Les RÉGLAGES bornés par la capacité du modèle choisi — `cap_from` (2026-09-23)

**Demande de Fabien** : *« il faut que les paramètres modale/inspecteur tirent leurs infos des
capacités des modèles dans le registre pour proposer des réglages cohérents avec les modèles »* —
après une vidéo FastWan demandée à 15 s et rendue à 5 s sans que l'écran l'ait dit.

Les §2-§6 appariaient les ENTRÉES aux modèles ; celui-ci fait la même chose pour les RÉGLAGES.
Un `Param` déclare `cap_from = {field, capability, extension?, mode?, unit?, label?}` ;
`WamaParams.render` lit les `capabilities` du modèle choisi au catalogue (la même source que la
tâche serveur) et règle le champ, sur TOUTES les surfaces (modale, volet) sans une ligne d'app :

| mode | effet | 1ᵉʳ usage (imager vidéo) |
|---|---|---|
| `range` (défaut) | piste **bleue** jusqu'à la capacité (fonctionnement natif) ; au-delà, **rouge** si le modèle déclare `extension` (fonctionnement extrapolé, dit sous le curseur), sinon le curseur S'ARRÊTE à la capacité | `video_duration` ← `max_duration_s`, `duration_extension` |
| `fixed` | la capacité IMPOSE la valeur : champ verrouillé, raison dite | `video_fps` ← `fps` |
| `note` | la capacité est rappelée sous le champ | `video_resolution` ← `native_resolution` |
| `reads` (2026-10-13) | le champ est GRISÉ, raison dite, quand le modèle ne le LIT pas — capacité liste `params` (appartenance du nom) ou booléenne `supports_*` ; inconnue → intact | reader `mode`/`language` ← `params` ; transcriber `hotwords` ← `supports_hotwords` ; enhancer mode/force/NFE ← `params` |
| `sizes` (2026-11-29) | le CHOIX DE TAILLE d'un couple largeur × hauteur (`pair`) : un select des tailles que le modèle accepte, servies par `common:api_model_sizes` ; choisir écrit les deux réglages ; taille FIXE → les deux verrouillés, raison dite | imager `width` (+ `height`) ← `native_resolution` / `min_resolution` / `max_resolution` |
| `recommended` (2026-12-01 ; VIDE depuis le 2026-12-03) | nomme la valeur que VIDE désigne dans un réglage de type `model_range` : montrée à côté du curseur, rappelée dessous quand l'utilisateur a réglé la sienne ; rien n'est écrit. Le lancement la lit sur le modèle réellement tiré (`param_schema.model_owned_values`) | imager `steps` ← `recommended_steps`, `guidance_scale` ← `recommended_guidance` (deux domaines) |

**Plusieurs capacités pour un réglage (2026-10-21)** : `cap_from` accepte une LISTE de liaisons
(`param_schema.cap_bindings`, jumeau `WamaParams.capBindings`), une note par liaison. Premier usage,
la **TEMPÉRATURE** d'échantillonnage, réglage COMMUN à tout modèle qui tire (`temperature_param(<champ
modèle>)`, type `temperature`) — demande de Fabien : *« le modèle doit porter l'information et le
réglage doit apparaître si le modèle le permet »*, pour tout type de modèle :

| liaison | capacité | effet |
|---|---|---|
| `reads` (`param: 'temperature'`) | `params` | grisé, raison dite, sous un modèle qui ne tire pas (BLIP, abonnement Claude Code, OCR) |
| ~~`note`~~ | `recommended_temperature` | ~~la valeur de l'éditeur rappelée sous le curseur~~ — **retirée le 2026-10-22** (compactage) : le curseur l'affiche à côté de « Celle du modèle » et s'y place tant qu'on la laisse, lue sur la fiche (`wamaModelCaps`) que toute liaison laisse au champ |
| `range` | `max_temperature` | le curseur borné au maximum du moteur (Anthropic : 1) |
| `min` (2026-10-22) | `min_temperature` | le curseur s'arrête au PLANCHER du moteur (Bark : 0,1 — il divise par elle) ; une valeur dessous y remonte |

Sous le curseur, une ligne dit si le résultat est REPRODUCTIBLE pour la valeur du moment (à 0 :
le choix le plus probable ; au-dessus : il varie à chaque lancement ; `reproducible` sur la fiche :
toujours), lue sur la fiche du modèle choisi que chaque liaison laisse au champ (`wamaModelCaps`).
L'identifiant du réglage est celui du champ qui PORTE la valeur (lecteurs par id : l'inspecteur du
volet) ; le curseur que les liaisons visent est désigné par `data-cap-target` (2026-10-22 — l'id était
celui du curseur, et le volet envoyait sa position au lieu du vide).

**Une condition `show_if` dont le champ n'est PAS RENDU dans ce conteneur ne se juge pas** : le
réglage reste visible (`_bindConditional`, 2026-10-22, décision de Fabien — la règle de `reads` : on
ne cache jamais sur une absence d'information). Cas : la voix de l'avatarizer, au volet, dépend du
texte de la card de dépôt. Le jumeau serveur (`_show_if_met`) juge des VALEURS, pas un rendu : il
n'a pas changé (un champ absent y est « non posté », et c'est juste pour les défauts d'un élément
qui naît).

La case « Celle du modèle » vaut VIDE (rien n'est envoyé : le moteur applique sa propre valeur) ;
la toucher, ou bouger le curseur, règle une valeur. Une borne qui ramène le curseur ne règle rien.

**Réglage AVANCÉ, curseur COMPACT (2026-10-22, Fabien : « c'est là si l'utilisateur veut aller plus
loin, mais s'il n'y touche pas, ça ne change rien et ça ne surcharge pas l'interface »)** :
`temperature_param` est `advanced=True`, et le groupe implicite « Avancé » replié se forme désormais
sur TOUTE surface — il ne se formait qu'avec des groupes déclarés (`opts.groups`), si bien que le volet
d'une app sans groupes montrait l'avancé à plat. Un groupe dont tous les réglages sont cachés par leur
condition se cache aussi (`_bindConditional`). Le curseur tient sur UNE ligne (curseur, valeur,
« Celle du modèle »), la ligne de reproductibilité dessous, l'aide du schéma en infobulle (drapeau de
renderer `helpInside`) : il en faisait cinq (libellé, curseur, case, note, ligne, plus l'aide — qui
s'affichait DEUX fois, le renderer et l'enveloppe la rendant chacun).

**La GRAINE et le TOP P (2026-10-22)**, ses deux voisins (`seed_param`, `top_p_param`, types `seed` et
`top_p`) : une seule liaison chacun, `reads` sur `params` (`param: 'seed'` / `'top_p'`), grisés sous
un modèle qui ne les lit pas ; vides = un tirage neuf, celui du modèle. Un champ nombre compact : la
graine porte un bouton 🎲 (tirer une graine à garder), le top_p dit la valeur de l'éditeur dans son
texte d'attente (`recommended_top_p`, lu sur `wamaModelCaps` à l'événement `wama:cap-applied`). Adoptés
à côté de chaque température (describer, reader, assistant, synthesizer, avatarizer ; le composer la
graine seule) et par l'imager, dont la graine écrite à la main devient la commune. Domicile du contrat
d'appel et des fiches : `WAMA_LLM.md §2quinquies`.
Adopté par le describer (vision, langage), le reader (langage), l'assistant (conversation), le
synthesizer et l'avatarizer (moteur de voix : le moteur déclare sa température,
`default_temperature`), le composer (moteur de musique). L'avatarizer porte depuis le 2026-10-22 sa
VOIX au volet comme le synthesizer (moteur, curseur, langue, voix, température — elle ne vivait que
dans la modale, écart « not yet looked at » depuis le 26/09) et son dépôt lit tout le volet par le
schéma (trois champs y étaient relus à la main). Règle de
l'appel : `docs/construction/ia/WAMA_LLM.md §Température`. Gardes : `tests_temperature`.

Modèle « auto » ou capacité absente → champ du schéma intact. Les capacités vidéo (`fps`,
`max_frames`, `max_duration_s`, `native_resolution`, `duration_extension`) sont au vocabulaire
canonique (`model_capabilities.py`), traduites d'une déclaration d'app par
`video_caps_from_declaration` — lue par la découverte ET par la tâche imager, qui prolonge une
vidéo au-delà d'un passage par segments image→vidéo enchaînés (`imager.tasks._extend_by_segments`).
Vérifié au navigateur le 2026-09-23 (volet vidéo, serveur de dev) : FastWan 12 s → zone rouge +
avertissement ; 4 s → bleu ; Mochi → curseur borné à 2 s (« Limite du modèle : 2,8 s ») ; auto →
curseur libre, cadence rendue à la valeur de l'utilisateur.

**2026-09-30 — les TAILLES d'image suivent la même route.** Constat de Fabien : Supra2-IMG
(résolution fixe 256×256, installé depuis le model manager) se voyait proposer 896×512 — la table
`MODEL_RESOLUTION_CONFIG` de l'imager redéclarait par identifiant NU ce que les déclarations
portaient déjà, et tout modèle d'une autre source recevait « 256-1024 » par défaut.
Désormais : capacités canoniques `native_resolution` / `min_resolution` / `max_resolution`
(égales = FIXE), traduites d'une déclaration par `resolution_caps_from_declaration` (image ET
vidéo, la branche vidéo y délègue), lues par `resolution_bounds`. Trois sources, un seul champ
au catalogue : la déclaration d'app (découverte), le manifeste d'un modèle installé, le FAIT
mécanique qu'un rôle de manifeste lit dans les configs racine du dépôt (`image_size` →
`native_resolution`, `role_utils.enforce_resolution_facts`). L'imager en DÉRIVE ses tailles
(`models.get_recommended_resolutions` : la native d'abord, puis les préréglages dont le plus
grand côté tient dans les bornes), et son endpoint lit aussi `recommended_steps`/`_guidance` au
catalogue. Un modèle FIXE ne propose que sa taille ; le volet grise les autres, avec la raison.
~~⏳ Le widget de résolution image reste un widget d'app (préréglages) et non un `cap_from` : le
porter au schéma est un chantier de l'imager, pas un manque de la capacité.~~
✅ *2026-11-29, porté au schéma* (demande de Fabien : « Pour l'Imager, il faut aligner »).
`width`/`height` sont deux réglages du schéma image — les colonnes que la tâche lit — et leur choix
par préréglages est la liaison commune `cap_from` de mode **`sizes`** sur la largeur, `pair:
"height"` (table ci-dessus) : `WamaParams._bindSizes` pose un select « Taille » au-dessus des deux
champs, rempli par la route commune `common:api_model_sizes` sur la règle déplacée au commun
(`model_capabilities.IMAGE_SIZE_PRESETS` / `size_config` / `recommended_sizes` — la native d'abord, la
seule sous une taille FIXE, champs verrouillés et raison dite ; celle de l'image d'entrée en tête
quand l'élément en porte une, `reference_size` de la ⚙). Choisir une taille écrit les deux réglages ;
une taille propre à l'élément qui tient dans les bornes reste la sienne (« personnalisée »), une
taille hors bornes laisse la première. La naissance commune la reçoit (préréglage : la taille que
l'écran MONTRE sous ce modèle, `size_choice` — elle posait la native jusqu'à la revérification du
2026-12-01, ci-dessous), la ⚙ et le lot la posent comme tout réglage, l'outil d'ajout de l'assistant et
le Studio la prennent du schéma, la jumelle générée aussi. Retraits : `REMOVAL_LEDGER R260` (trois
copies du widget, le second envoi de la card, la pose à part dans les vues). Gardes :
`tests_cap_from_js.SizesBindingTest`, `tests_cap_from_declared` (liaison et route).
~~⏳ Reste propre à l'imager : les pas et le guidage RECOMMANDÉS posés au changement de modèle
(`index.js::bindModelSampling`) — un mode `cap_from` qui APPLIQUE la valeur recommandée au geste
serait sa forme commune (`note` ne fait que la rappeler).~~
✅ *2026-12-01, porté au commun* (« on termine l'alignement »). Le mode **`recommended`** (table
ci-dessus) le dit sous le champ et l'écrit quand l'utilisateur CHANGE de modèle, au geste seul
(`wama-params.js::_bindOneCap`, `isGesture`), sur toute surface : le volet image le faisait seul ;
la ⚙ et le domaine vidéo, jamais. Son jumeau serveur, `param_schema.model_presets` (avec la taille
des liaisons `sizes`), est la couche PRÉRÉGLAGE de la cascade commune
(`user_settings.new_element_settings`) et se lit sur le CATALOGUE par clé, comme l'écran. Mesuré
avant (2026-12-01, 14 modèles) : la naissance lisait la déclaration par identifiant nu
(`get_model_defaults`) alors que le select porte des clés, et posait 512×512 / 30 / 7,5 sous TOUT
modèle — un élément né sans volet (outil d'ajout, Studio, lot, import) partait aux valeurs de l'ère
SD 1.5 (qwen-image-2 en recommande 1024×1024 / 50 / 4,0). Le volet ne garde pas la valeur
recommandée comme un choix de l'auteur (`save_panel_settings`, la règle du curseur qui écrit) :
gardée, elle reviendrait sous un autre modèle. Retraits : `REMOVAL_LEDGER R261`. Gardes :
`tests_cap_from_js.RecommendedBindingTest`, `tests_birth_settings.TheChosenModelAtBirthAndAtLaunchTest` (renommé le 2026-12-03).
⚠ Ordre de la cascade inchangé : un réglage que l'auteur a GARDÉ au volet (autre que la valeur
recommandée) prime sur la recommandation d'un autre modèle choisi ensuite — c'est la règle
« défauts ← préréglage ← posé » (`ROADMAP §23.2bis`).
🔄 *Revérification du 2026-12-01 (relecteur au contexte neuf), quatre écarts de ma main corrigés :*
(1) un choix de l'auteur ÉGAL au défaut du schéma sous un modèle qui recommande autre chose (30 pas
sous qwen) était retiré comme « un défaut », et la naissance suivante sans volet prenait 50 — il se
garde désormais (`save_panel_settings`, ensemble `held`), et ce que pose un curseur qui écrit suit
la même règle ; (2) le volet rouvrait sur le défaut du schéma (30 pas) en disant « Recommandé : 50 »
— `read_panel_settings` lit la même couche que la naissance ; (3) la naissance posait la taille
NATIVE alors que l'écran garde une taille offerte ou qui tient dans les bornes : son jumeau serveur
est `model_capabilities.size_choice` (de `sizeChoice`), calculé depuis les défauts du couple —
mesuré sur les 19 modèles image et vidéo du catalogue, seule la taille change, 512×512 restant sous
les douze qui l'acceptent, Supra2 (256², fixe) et Hunyuan (2048²) gardant la leur ; (4) la valeur
écrite au changement de modèle l'était par programme : le Studio, qui n'enregistre que les gestes,
gardait l'ancienne valeur au nœud et la ⚙ d'un lot ne relâchait pas un réglage tenu — elle s'écrit
désormais au nom du geste (`gestureEvent`), taille comprise. Reste, hors de ce chantier : un élément
né sous « auto » garde les valeurs du schéma, le modèle n'étant tiré qu'au lancement
(`imager/tasks.py`, résolution d'« auto ») — l'écran ne dit rien non plus sous « auto ».
✅ **2026-12-03 — VIDE = celui du modèle** (décision de Fabien, la règle de la température). Les
pas et le guidage de l'imager sont d'un type commun, **`model_range`** : colonne qui accepte le vide,
défaut `None`, une case « Du modèle » cochée tant que rien n'est réglé. Un élément naît VIDE ; le
lancement lit, APRÈS le tirage d'« auto », la valeur que le modèle tiré recommande au catalogue
(`param_schema.model_owned_values`, appelé par `imager/tasks.py::_model_tuning`, image et vidéo), et
ne passe rien quand ni l'utilisateur ni le catalogue ne disent : la valeur par défaut de la classe de
paramètres du moteur joue (Mochi : 50 pas, quand le schéma en imposait 30). Une valeur réglée est
toujours respectée, y compris quand on change de modèle. Ce que les deux paragraphes ci-dessus
disent de l'ÉCRITURE des pas et du guidage (au geste, à la naissance, au volet) est donc
historique ; `model_presets` ne pose plus que la TAILLE. L'estimation compte les pas du modèle.
⚠ Les éléments d'avant gardent leurs 30 / 7,5 : rien ne distingue un défaut d'un choix.
🔴 *Défaut trouvé au navigateur le même jour, dans le champ de la TEMPÉRATURE, en place depuis qu'elle a des bornes de
modèle* : `_bindOneCap` réapplique la borne à chaque `input` sur le curseur et la surface
se resynchronisait sur l'ANCIENNE valeur avant que le geste ne soit enregistré — le curseur ne se
réglait pas, ni à la souris ni au clavier. Le geste s'enregistre en phase de CAPTURE. Et dans une
demi-colonne du volet le curseur était écrasé à zéro pixel : la case passe dessous. Gardes :
`tests_birth_settings.TheChosenModelAtBirthAndAtLaunchTest` (générique : toute app qui déclare une
`model_range`), `tests_cap_from_js.RecommendedBindingTest`, `tests_temperature`
(`test_the_gesture_is_kept_before_the_models_bound_is_applied_again`),
`imager.tests.GenerationBornByTheCommonCascadeTest`. Retrait : `REMOVAL_LEDGER R276`.
✅ *Revérification du 2026-12-04* : un type neuf échappait à toute liste de types RECOPIÉE. Les chips et
la section INFOS lisent désormais `param_schema.NUMERIC_TYPES` (« 20 steps » se montrait « 20 »), les
trois gardes génériques aussi (⚙ d'un lot, nœud du Studio, volet — celle du volet mesure TOUS les nombres,
plus le premier). La ⚙ d'un lot dont toutes les cards sont « du modèle » le montre (capacité de widget
`emptyIsChoice`, jumelle d'`EMPTY_IS_NONE_TYPES`) ; quand elles divergent, la case n'est ni cochée ni
décochée et un clic les rend toutes au modèle. Une option vide d'un fichier de prompts (`"steps": null`)
est non donnée, et le gabarit de lot n'impose plus 30 pas. La console dit les pas et le guidage employés.
✅ **2026-12-04 — la valeur APPLIQUÉE se retient** (décision de Fabien : « bien sûr »). Vide dit que
l'utilisateur n'a rien choisi : il reste sur la card, dans la révision et à la reprise d'une version. Ce que
l'étape a appliqué vit à côté du modèle employé, sur la LIGNE du process
(`ProcessRun.output_summary['employed']`, `process_runs.EMPLOYED_KEY`), qu'une version garde déjà. Écrit une
fois au squelette (`process_pipeline.applied_settings`), pour toute app et tout réglage dont vide est un
choix (`EMPTY_IS_NONE_TYPES`) : ce que la glu dit avoir passé au moteur (`res['employed']`, l'imager), sinon
la valeur que le catalogue dit du modèle EMPLOYÉ (`param_schema.own_value`, que lit aussi
`model_owned_values`). Rien d'établi, rien de dit : un modèle distant qui ne publie pas sa température ; une
étape qui lit deux sélecteurs laissés à « auto » (la description : vision et langage). La section INFOS écrit
« Du modèle → 20 steps », « Aléatoire → 1234 », celle de la version regardée pour une version ; une
température réglée à 0 s'y lit (elle passait pour non réglée). La graine d'une image ou d'une vidéo est tirée
par la glu dans les bornes du réglage (`param_schema.seed_for_launch`), donc redonnable telle quelle. ⏳ La
graine tirée par un moteur de voix ou de musique n'est dite par aucun d'eux : elle ne s'affiche pas.
✅ Le seul compte qui gardait 30 pas et 7,5 de guidage pour ses vidéos (les anciens défauts) est revenu à
« du modèle » par `clear_user_app_settings` ; les cards existantes gardent les valeurs de leur génération.
Gardes : `tests_process_pipeline` (`test_the_line_keeps_what_was_applied_…`, toutes les étapes de toutes les
apps), `tests_detail_spec` (`test_a_setting_left_to_the_model_says_what_was_applied`), `imager.tests_task`
(la version garde la sienne quand le modèle recommande autre chose).
✅ *Restes soldés le 2026-12-01 (« terminer tous les restes »)* : (1) `manifests/apps/imager.json`
régénéré SANS perte acceptée — figé depuis le 12/11, la garde des pertes tenant pour perdue la citation
d'un modèle DÉSINSTALLÉ par la route (`manifest_export._without_uninstalled_models`, `1ba20a005`) ;
(2) pas et guidage de Qwen lus dans la table de leur moteur — la recopie de qwen-image-edit disait 50
pas, le moteur 40 (`imager/utils/model_config._qwen_sampling`) ; (3) le `utils/` copié d'une jumelle
suit sa source (`app_sandbox substitute <jumelle> utils`), `imager_01` resynchronisée — ses `models.py`
et `admin.py` restent ceux de sa création (la substitution générée revient au témoin, la recopie
casse son admin) ; (4) au Synthesizer, le dialogue et la scène de Higgs passent au SCHÉMA, liés au
modèle par ce que son MOTEUR dit lire (`BaseModelBackend.reads_settings` → capacité `params`, mode
`reads`), et `emotion_intensity`, qu'aucun moteur ne lisait, est retirée (`REMOVAL_LEDGER R269`).
Les deux routes de tailles restent deux ENVELOPPES d'une même règle et d'une même résolution de clé
(`common:api_model_sizes` pour l'écran, `imager:api_model_resolutions` pour l'outil de l'assistant,
pas et guidage compris). ✅ Un élément né sous « auto » : tranché le 2026-12-03 (cf. ci-dessus).

**2026-11-02 — guidée par une image, la sortie garde le RATIO de l'entrée.** Constat de Fabien :
« Comparer » confrontait l'entrée à une sortie d'un autre ratio (cards #47 et #58 — une photo
1024×768 sortie en 896×512 et 512×512). Ce n'était pas le modèle : SD/SDXL en img2img produisent
la taille de l'image qu'on leur donne, et deux backends ÉTIRAIENT l'entrée à la largeur×hauteur
de la card (`diffusers_backend._generate_img2img`, `flux2_klein_backend`). Désormais, en
`img2img`/`style2img` (`imager.tasks.REFERENCE_GUIDED_MODES`), la taille de la card fixe le PLUS
GRAND CÔTÉ, borné par `min/max_resolution`, et l'autre suit l'entrée, arrondi à 16
(`image_generation_base.size_following_reference`, appelée par `tasks._output_size` — la card
n'est pas réécrite) ; les backends posent l'entrée par `fit_reference` (recadrage centré, jamais
d'étirement — un modèle à taille FIXE, Supra2, garde la sienne et l'entrée est recadrée). La ⚙
propose en tête « taille de l'image d'entrée » (`get_recommended_resolutions(…, reference_size)`,
endpoint `?ref=LxH`, même règle que la tâche). Comparer affichait déjà les deux faces en `contain`
dans la boîte de la référence (`media-preview.css`) : rien à y changer. Gardes :
`imager.tests.OutputFollowsTheReferenceRatioTest`. ⏳ Restent ÉTIRÉES : l'image d'entrée d'une
vidéo (image→vidéo, CogVideoX en 720×480 natif) et les bornes par côté des chemins texte→image
FLUX et HunyuanImage (`diffusers_backend.py`, `max(min, min(max, côté))` sur chaque côté).
✅ *2026-11-04, les deux soldés.* L'image d'entrée d'une vidéo est RECADRÉE au centre, jamais
étirée (décision de Fabien : la règle de l'image) — CogVideoX et la condition image de LTX par
`fit_reference` ; Wan dimensionnait déjà la vidéo sur le ratio de l'entrée. Le texte→image FLUX
et HunyuanImage garde le ratio demandé (`image_generation_base.bounded_size`, la même règle,
l'image demandée servant de référence) : 1920×1080 bornée à 1024 sort en 1024×576, plus en
1024×1024. Et la règle elle-même suit désormais le vocabulaire canonique
(`model_capabilities.CANONICAL_CAPABILITIES`) : `max_resolution` borne le plus GRAND côté,
`min_resolution` le plus PETIT — la version du 02/11 appliquait le minimum au plus grand côté.
Un ratio trop allongé pour tenir les deux bornes garde la borne haute.

**2026-10-02 — la DURÉE du composer suit la même route.** Mesuré dans le code : le curseur du
composer proposait jusqu'à 10 min (`params.py`, `max=600`) alors que MusicGen et AudioGen
produisent 30 s et Music 3 300 s ; la tâche réduisait la durée EN SILENCE au lancement
(`clamp_duration`, lue de la déclaration) — le défaut exact que ce §7 décrit pour la vidéo, côté
audio. Rien de neuf à construire : `duration` déclare `cap_from = {field: model, capability:
max_duration_s}` ; la capacité vient de la déclaration d'app (`max_duration`, secondes) par
`duration_caps_from_declaration` — la même traduction pour la découverte (donc l'écran) et pour
`clamp_duration` (la tâche), qui reçoit désormais la clé de catalogue. `max_duration_s` vaut
pour toute sortie bornée dans le temps (vidéo : `max_frames / fps` ; audio : le maximum déclaré).
« auto » ou modèle sans maximum déclaré (YuE2, qui ne maîtrise pas la durée) → curseur du schéma.
✅ *2026-12-06 (Fabien : « grise le curseur Durée ») : sous YuE2 le curseur est GRISÉ, raison dite,
plus laissé intact.* Le moteur DÉCLARE s'il règle la durée — un booléen, `supports_duration`
(`model_capabilities.ENGINE_SETTING_FLAGS`), vrai une fois sur le contrat de musique
(`MusicGenerationBackend`), faux par le seul moteur qui ne la règle pas (`YuE2Backend`) —, et la
`duration` du composer porte une seconde liaison `cap_from` de mode `reads`. Un booléen et non un
nom dans `params` (la voie du dialogue de Higgs, `reads_settings`) : celle-ci grisait toute ligne
dont `params` ne nomme pas encore la durée — avant la synchro qui réaligne les fiches, ou sur une
base rebâtie des manifestes —, et l'écran ne grise jamais sur une absence (relu à la revérification
du jour). Mesuré sur le catalogue réel (lecture seule) : des 9 modèles du select, seul YuE2 se
grise après synchro ; avant elle, aucun. Gardes :
`tests_capabilities_languages.ContratCapacitesTest.test_every_music_engine_sets_the_duration_unless_it_says_otherwise`
(chaque moteur du contrat de musique, trouvé par sa source) et
`tests_cap_from_declared.ComposerDurationFollowsTheModelTest` (les deux liaisons).

⚠ **La borne lie DEUX champs du MÊME rendu** — le réglage et le select de modèle doivent être
dans le même conteneur et le même schéma passé à `WamaParams.render`. Le volet du composer était
découpé en trois hôtes (modèle / durée / sortie), chacun rendu d'un schéma FILTRÉ : la borne y
aurait été inactive sans rien dire. Il est rendu en UN hôte, dans l'ordre du schéma ; et la brique
le DIT désormais dans la console quand un réglage à `cap_from` est rendu sans son champ modèle
(« borne inactive ») — une borne muette est le défaut qu'elle existe pour retirer.
✅ **Un select de modèle tiré par TÂCHE n'a pas de source à nommer** (2026-12-30, vu à l'écran sur le Modeler, qui tire de deux
sources) : la liaison exigeait un `help_source`, tous ses réglages restaient donc inactifs. Elle lit désormais les fiches là où
le select lit ses options (`wama-params.js::_modelCaps`). ⏳ Le descriptif du modèle sous le select garde l'ancienne exigence.
Au passage : le descriptif du moteur du volet était câblé DEUX fois (un `WamaModelHelp.init` à la
main sur `#modelHelp`, plus celui que le renderer commun pose pour tout select à `help_source`) ;
le câblage à la main est retiré (`REMOVAL_LEDGER` R93).
Gardes : `tests_cap_from_declared` (générique : toute déclaration `cap_from` de toute app nomme un
champ modèle de SON schéma et une capacité canonique ; composer : même plafond à l'écran, au
catalogue et dans la tâche), `tests_cap_from_js` (la règle, V8). Critère `model_caps_ui` : il ne
reconnaissait que la brique `WamaModelCaps` appelée à la main — l'imager, borné par `cap_from`
depuis le 23/09, était ROUGE ; il reconnaît les deux formes.
✅ **Vérifié au navigateur le 2026-10-03** (serveur de dev jetable côté WSL — le live, relancé
la veille, ne servait déjà plus HEAD ; compte de test, aucun enregistrement) : volet en un hôte
dans l'ordre du schéma, UN descriptif de moteur ; MusicGen/AudioGen → curseur arrêté à 30 s
« Limite du modèle : 30s », Music 3 → 300 s, « auto » et ACE-Step → 600 s ; la modale ⚙ pareil.
**Deux défauts trouvés par cette passe, et corrigés** :
- `_applyCap` comparait la valeur APRÈS avoir baissé `max` — or un navigateur ramène de lui-même
  la valeur d'un `<input range>` dans ses bornes, sans événement : 305 s demandées puis MusicGen
  donnaient un curseur à 30 avec « s » affiché et une estimation restée sur 305 s. La valeur se
  lit avant ; le double de test clampe désormais comme un navigateur (`tests_cap_from_js`) — le
  faux `<input>` qui ne clampait pas cachait le défaut (l'imager vidéo l'avait aussi).
- le curseur Durée du composer n'avait pas de `default` au schéma : rendu sans valeur (profil
  neuf), il se posait au milieu de l'échelle (305 s) avec un libellé vide. `default=10` (celui du
  modèle et du bouton « Réinitialiser »).
Vu au passage, PRÉEXISTANT, corrigé le 2026-10-03 (demande de Fabien) : le volet répétait le
moteur et le format/qualité de sortie sous Réglages — règle commune « un fait rendu une fois »,
`INSPECTOR_DETAIL_FIELDS §Le langage de la spec`.

**2026-10-13 — un réglage que le MOTEUR ne lit pas : mode `reads`.** Relevé par la grille,
critère `model_caps_ui` : le transcriber et l'enhancer y étaient VERTS par le commentaire qui
annonçait le RETRAIT de leur `WamaModelCaps` — le critère cherchait le NOM dans le texte brut. Il
cherche désormais un APPEL hors commentaire (`WamaModelCaps.init(`, `WamaInputMatch.init(`), et les
`//` des scripts d'un gabarit sont neutralisés comme ceux d'un `.js` ; contre-épreuve : les deux
critères rougissent quand la neutralisation est retirée. Ce qui restait à porter, porté par UNE
forme déclarative au lieu de trois câblages :
- **reader** — son grisage de `mode`/`language` (`wireEngineParams`, `reader.js`, 29/09) était
  câblé à la main et **ne grisait plus rien depuis les clés entières du 07/10** (`'reader:' +
  'reader:olmocr'`, et la seule source `reader` lue — jamais `ollama:glm-ocr`). Retiré (`R120`) ;
  `cap_from` « reads » lit le domaine du select.
- **transcriber** — `hotwords` ← `supports_hotwords`, l'attribut du moteur (`BaseModelBackend`) que
  la découverte recopie : NeMo (Canary, Parakeet) l'ignore. ⚠ Un modèle installé par la
  prospection (`huggingface:aihpi/FrWhisper`, Linto, Kyutai) ne porte pas encore l'attribut de son
  moteur au catalogue : inconnu, il reste intact — reste nommé (`PROJECT_STATUS` palier du 13/10).
- **enhancer** — mode, force et NFE suivaient le NOM du moteur (`show_if engine == resemble`), à
  côté du fait que le catalogue portait déjà (`params`, et son commentaire : « l'UI s'adapte, PAS de
  show_if hardcodé »). Ils suivent `params`, grisés pour DeepFilterNet ; cachés sous « auto »
  seulement (`show_if` gagne `not_equals`, dans ses DEUX lecteurs — JS et `_show_if_met` —, garde
  de parité), le NFE s'y déclinant du curseur.
- **describer** — rien ne se dérive : aucune capacité des modèles de ses trois selects ne nomme un
  de ses réglages. Le critère le DIT au lieu de rougir : non applicable quand aucune capacité
  (`params`, `supports_<réglage>`) ne nomme un réglage de l'app (`conformity_checker.
  _capability_named_settings`), jamais sur un catalogue illisible. Une capacité numérique d'un autre
  nom (`max_duration_s` → `duration`) n'est reliée que par `cap_from`, reconnu avant.
Gardes : `tests_cap_from_js` (la règle « reads », parité `show_if`), `tests_cap_from_declared`
(« reads » sur une liste ou un booléen ; le critère compte un appel, pas une mention ; ce que
« nommer » lit), `reader.tests_engine_params`, `transcriber.tests_model_select`, `enhancer.tests` ;
contre-épreuves rouges.

**2026-09-23 (nuit) — deux natures d'au-delà.** `duration_extension` vaut `continuation` quand
l'app déclare `continuation_frames` (LTX : 25 images, conditionnement VIDÉO du passage suivant —
`LTXVideoBackend._build_continuation_conditions`) et `segments` pour un modèle qui ne sait
repartir que d'UNE image (FastWan : transitions visibles, constat de Fabien sur 15 s). L'écran
les distingue : zone **orange** « continué » contre **rouge** « extrapolé » ; l'aide du sélecteur
dit « (continuable) » ou « (prolongeable, extrapolé) ».

**2026-11-05 — ce qu'un PROCESS exige du modèle, en donnée ; ses réglages CACHÉS sous un modèle qui
ne le sert pas** (Fabien, sur le composer : sous le modèle d'ambiances, les réglages de musique —
voix, paroles, partitions — apparaissaient ; « quelle capacité du modèle rend ce réglage utile ? »,
et « caché pour les sections »). Mesuré : le pipeline décidait déjà par modèle, dans des `applies`
Python que l'écran ne lit pas ; « Partition de sortie » n'avait AUCUNE condition (un bruitage aurait
été transcrit en parties d'instruments) ; « Voix », nommée par `supports_vocals`, n'était liée à
rien, et la grille la disait verte (`model_caps_ui` passait au vert au premier `cap_from`).
- **`ProcessSpec.needs`** : une condition de la grammaire `show_if` jugée sur la fiche du catalogue
  du modèle de la card (`param_schema.condition_met`, lecture unique des capacités
  `model_capabilities.catalog_capabilities`). Lue par le serveur (`AppPipeline.model_serves`, dans
  `applies`) ET posée dans `WAMA_APP_PROCESSES` avec le réglage qui choisit le modèle. Composer :
  paroles d'entrée et de sortie ← `supports_vocals`, partition de sortie ← tâche `text-to-music`,
  partition complète de l'entrée ← un modèle qui reprend un morceau (`inputs_optional` ∋
  `work_audio`/`work_score`). Une capacité ABSENTE ne satisfait pas ; « auto » n'est pas jugé.
- **Écran** : un réglage qui ne sert QUE des process exigeants (`stales`) l'exige aussi
  (`WamaParams.settingNeeds`, une exigence par process servi, `{any: …}` s'il en sert plusieurs) et se
  ~~CACHE sous un modèle qui ne la satisfait pas ; une section dont tous les réglages sont cachés se
  cache (`_bindProcessNeeds`)~~ → **se GRISE avec sa raison depuis le 2026-11-07** (décision de
  Fabien, « grisée » — la règle du §2, « ne jamais cacher, désactiver + expliquer », la même que la
  bande de la card ; entrée du 2026-11-07 plus bas). La grammaire a UN évaluateur par côté (`conditionMet` /
  `condition_met`), parité testée sur des capacités.
- **Capacités exhaustives** : `supports_vocals` DÉCLARÉ pour chaque modèle du composer, vrai ou faux
  (`COMPOSER_MODELS`, recopié par la découverte) — « Voix » et « Paroles » liées par `cap_from`
  « reads » (grisées, raison dite, sous un modèle qui ne chante pas : un réglage général se grise,
  une section se cache). ⏳ Le catalogue en service le prend à la prochaine synchronisation des
  modèles (`sync_models`), le corpus à l'export qui suit — les manifestes du composer portaient du
  travail non commité d'une autre session, laissés tels quels.
- **Grille** : `model_caps_ui` juge réglage par réglage la forme déclarative — un réglage nommé par
  une capacité sans liaison la rend rouge, quoi qu'il y ait d'autre (`_capability_named_unbound`).
  Audit de la flotte ce jour : `vocals` était le seul trou de cette nature.
Gardes : `tests_cap_from_js.SettingsFollowWhatTheModelServesTest` (V8 : dérivation, parité, sous
bruitage / chanteur / cover / « auto », attribut rendu), `tests_process_pipeline.WhatAProcessRequiresFromItsModelTest`,
`composer.tests_parts…test_a_sound_effect_has_neither_score_even_asked`,
`tests_cap_from_declared.EverySettingAModelNamesIsBoundTest`. Les tests du composer lisent
désormais les fiches de catalogue de leurs modèles (`tests_pipeline.catalogue_rows`) au lieu de
remplacer `vocals.sings`. ~~⏳ Restent en code, sans effet d'écran : `plan` (`plans_a_score`, un
attribut de la classe du moteur pas encore au catalogue) et `extract_score` (`covers_audio_by_score`).~~
→ soldé le lendemain (entrée ci-dessous).

**2026-11-06 — plus aucun process du composer ne juge son modèle dans le code** (Fabien : « tu es
sûr pour le composer ? on ne laisse pas de trou »). Mesuré : `plan` lisait la CLASSE du moteur
(`plans_a_score` → `backend_for_key(...).supports_score_planning`), `extract_score` relisait les
entrées (`covers_audio_by_score`), et `consumes_melody` gardait un nom de modèle en dur
(`== 'musicgen-melody'`, « catalogue absent »).
- **Le fait du moteur va sur la fiche** : `apply_engine_flags` écrit les ÉTAPES que la classe
  déclare (`model_capabilities.ENGINE_STEP_FLAGS` : `supports_score_planning`), à chaque
  synchronisation, pour toute ligne dont le moteur se résout (`_reconcile_engine_flags`) — YuE2 le
  porte à la prochaine `sync_models`. `plan` : `needs='supports_score_planning'`.
- **La grammaire gagne `all` et `not`** (les deux évaluateurs, `condition_met` / `conditionMet`, et
  les lecteurs de champs `condition_fields` / `conditionFields`) : `extract_score` exige un modèle
  qui « suit une partition SANS prendre l'audio » (`COVERS_BY_SCORE`). Un `not` dont le champ n'est
  pas rendu ne se juge pas (le réglage reste visible, la règle de toujours).
- **Le nom en dur est retiré** : MusicGen Melody prend l'audio parce que sa fiche le déclare.
- **Le lot** : la colonne `-r` imposait MusicGen Melody par son nom et se PERDAIT — elle est
  désormais jointe (`BATCH_FORMAT.md`, matrice).
Gardes : `composer.tests_pipeline.WhatTheModelDoesIsReadOnItsCatalogueLineTest` (moteur non
résolu : seule la fiche répond), `…TheEngineSaysItPlansTest.test_the_synchronisation_writes_the_engine_step_…`,
`tests_cap_from_js…test_every_requirement_of_the_composer_reads_the_same_on_both_sides` (les
`needs` RÉELS du pipeline, pas une liste recopiée), `composer.tests_extract_score.ABatchLineCoversItsSongTest`.
⚠ Même nature, hors composer : le process d'OCR choisit encore ses moteurs sur la classe
(`ocr_process.positioned_ocr_keys`, `supports_text_positions`).
**Vu au navigateur le même jour** (service relancé, compte de test, six modèles) : sous AudioGen les
sections partition complète, paroles et partition de sortie sont cachées, « Voix » grisée ; sous
MusicGen la section paroles est cachée ; sous « auto », YuE2 et MiniMax rien n'est caché ; aucune
erreur de console. La ⚙ d'un lot porte le bloc « Alignement du lot » et, sous le prompt, « 2 gardent
leur valeur (liées à leur entrée) · Remplacer aussi » ; le menu « … » n'a plus « Réaligner ». Deux
écarts relevés et corrigés : l'aide du modèle décrivait encore l'« auto » quand la ⚙ du lot posait
MusicGen Small (`apply` ne déclenche pas `change` : l'aide se rejoue désormais avec les liaisons de
valeur, `_bindModelHelp`) ; le sous-titre de la page citait « MusicGen et AudioGen », écrit à la main
(il est désormais la description déclarée, `WAMA_APP_CONVENTIONS §4.2`).

**2026-11-07 — le filtre bidirectionnel était MORT pour un cover depuis le 2026-11-04** (Fabien : un
cover YouTube sous « auto », la partition complète activée, aucune partition sur la card). Mesuré sur
la card 1355 : le tirage a pris MiniMax Music 3, qui n'écoute pas l'audio ; `models_accepting('work_audio')`
rendait MiniMax et MusicGen Small. Cause : les paroles de l'entrée (`extract_lyrics`, audio → paroles
de type `prompt`) faisaient de la consigne du rendu une « entrée étendue » de l'audio — or TOUT
modèle lit sa consigne. Les deux sens tombaient ensemble : l'écran ne grisait plus aucun modèle
(`extended_inputs`), le tirage n'écartait plus personne (`covering_inputs`).
- **Règle** (`process_pipeline._bridges`) : un pont n'étend que les entrées OPTIONNELLES de l'aval
  — une entrée requise est prise par tous les modèles du process, un pont vers elle ne distingue
  personne. Remesuré : candidats d'un cover = MusicGen Melody, YuE2 ; tirage de la card 1355 → YuE2.
- **Bande sous « auto »** (`card_rows`) : un optionnel À INTERRUPTEUR que l'ÉLÉMENT permet se montre
  avant tout lancement, coché ou non (sa case, son ▶) ; un process sans interrupteur qui dépend du
  tirage reste caché. Avant, tout process à `applies` restait caché sous « auto » — règle écrite quand
  `applies` jugeait encore le modèle (il ne juge plus que l'élément depuis le 2026-11-06).
- **Pourquoi aucun garde ne l'a vu** : la doublure `tests_extract_score._consumes` disait qu'aucun
  modèle ne lit la consigne. Elle dit désormais ce que dit le catalogue.
Gardes : `tests_process_pipeline.InputsThePipelineBringsTest.test_an_upstream_that_feeds_a_required_input_extends_no_model`,
`…WhatTheCardShowsTest.test_under_auto_an_option_the_element_allows_shows_before_any_launch`,
`composer.tests_extract_score.TheLyricsDoNotMakeEveryModelTakeTheCoverTest` (pipeline RÉEL) —
rouges sur HEAD, contre-épreuve faite.
- **Grisé, jamais caché** (même jour, décision 2 de Fabien) : sous un modèle qui ne sert pas un
  process, ses réglages et sa section se grisent (`wama-param--unserved`, `wama-proc-section--unserved`,
  la raison dans l'en-tête) au lieu de se cacher.
- **Le modèle peut IMPOSER une étape** (`ProcessSpec.required_by`, même grammaire) : la partition
  réduite est l'interrupteur de l'utilisateur pour tout cover, imposée quand le modèle reprend le
  cover par sa partition (YuE2, `COVERS_BY_SCORE` — qui était son `needs`). L'interrupteur se coche et
  se verrouille sous un tel modèle ; `read()` poste la valeur de l'utilisateur.
- **Les partitions de l'entrée ne dépendent plus du modèle de rendu** : le rendu devient facultatif
  (`generate_audio`), la partition complète exige une card de MUSIQUE (`MAKES_MUSIC`, plus
  `TAKES_A_COVER`) — un bruitage n'en a toujours pas.

### 7bis. Un réglage PROPOSÉ par une entrée — `default_from` ; et son FORMAT — `display_format` (2026-10-04)

**Demande de Fabien** : *« si on met un audio de travail, il faudrait afficher par défaut la durée
de la chanson d'origine, et par défaut une valeur plus logique, comme 3'30 »* — puis *« on a fait
un mécanisme qui gère les ko, Mo, Go, on pourrait y ajouter la gestion min/sec »*.

- **`Param.default_from = {"port", "property"}`** : au dépôt OU à la désignation d'un fichier sur
  ce port de la card d'entrée, la propriété est lue et posée dans le réglage — arrondie au pas,
  BORNÉE par le max du moment, donc par `cap_from` (MusicGen : 30 s). Lecture : le navigateur pour
  un fichier téléversé (métadonnées, rien n'est envoyé), `common:api_media_probe` pour un fichier
  désigné (garde de la désignation ; sonde `media_probe.probe_media_cached`, qui existait).
  Surface de CRÉATION seulement (`panel`) : une modale d'élément existant ne suit pas le fichier de
  la prochaine card. Aucun input nommé par l'app : le port est retrouvé par la card
  (`[data-port-pane][data-port-input]`).
- **`Param.display_format`** (`duration` | `size`) : le format partout où la valeur se LIT —
  libellé et bornes du curseur, notes de `cap_from`, chip de la card. Formateurs COMMUNS :
  `WamaApp.formatDuration` (« 3:30 », « 1:02:30 »), ajouté à côté de `formatSize`, et ses jumeaux
  Python (`media_probe.format_duration`, `param_schema.format_display`). Un réglage qui ne déclare
  rien garde son affichage. ⚠ La notation est celle qui existait déjà (cards, lecteur audio) :
  « 3:30 », pas « 3'30 » — une seule écriture de la durée.
- Pilote : la durée du composer — défaut **3:30** (c'était 10 s), proposée par l'audio du port
  `work_audio`. Les deux formateurs locaux du composer (« ~3min30s », « 3m30s ») sont retirés.
  ~~⏳ Le défaut du CHAMP `ComposerGeneration.duration` (10) et le repli de `views.py` (10) restent à
  aligner — fichiers tenus ce jour par le chantier `output` du pipeline.~~ ✅ *aligné (relevé le
  2026-10-31)* : défaut du champ 210 s = 3:30 (`composer/models.py`), repli de la vue LU sur le
  champ (`composer/views.py:63`).
  Tenu par `common/tests/tests_display_format.py` (V8 + serveur).
- ✅ **Étendu le 2026-10-29/30 (demande de Fabien : *« le switch s'adapte à l'entrée, comme les
  filtrages bidirectionnels, avec un message sous le switch »*)** — l'OCR des pages scannées du
  Translator :
  - un VOCABULAIRE de propriétés, `media_probe.INPUT_PROPERTIES` (`duration`, `needs_ocr`), chacune
    lue sur la sonde commune et rendue `{value, note}` — la NOTE dit pourquoi, sous le réglage
    (`.wama-input-note`) ; la sonde d'un PDF mesure ses pages sans couche texte (attributs de la
    nature `document`) ;
  - une CASE se coche ou se décoche (une valeur booléenne), un nombre suit la règle d'avant ;
  - le navigateur lit seul la durée ; une propriété qu'il ne sait pas lire passe par la sonde du
    serveur (`WamaApp.inputProposals`) — fichier désigné par son chemin, fichier TÉLÉVERSÉ envoyé
    à `api_media_probe` (POST, lu dans un fichier jetable, rien gardé) ;
  - et à la NAISSANCE de l'élément, côté serveur (`user_settings.new_element_settings(inputs=…)`,
    `input_proposals`) : défauts ← préférences du volet ← PROPOSITION DE L'ENTRÉE ← posté — un
    dépôt sans interface (assistant, lot) reçoit la même proposition. Le générateur passe le
    fichier reçu sous son PORT (`card_entry.work_port`). ✅ *(relevé du 2026-12-26 : les dix naissances
    acceptent `inputs=` depuis le 30/10 (`5a8c17835`).)* Les dix apps d'origine et leurs outils
    `add_to_*` ne passent pas encore `inputs=` (portage confié à Portage Apps, 30/10).
  Tenu par `common/tests/tests_input_proposals.py` et, sur la jumelle du Translator,
  `tests_translator.TwinTranslatesAScanTest`.
- ✅ **Étendu le 2026-11-08 (demande de Fabien : *« une détection automatique avec switch
  automatique, mais qui peut rester un choix de l'utilisateur »*)** — la case « Lire une
  partition » du Reader (`read_as_score`, le process `read_score`) :
  - une troisième propriété, `has_staves` : les PORTÉES de la page comptées sur le fichier lui-même
    (`common/utils/score_page.py` — cinq lignes longues régulièrement espacées, aucune IA), mesuré
    sur 2 pages de partition (1 et 6 portées) et 6 vraies pages de texte (0) ;
  - une propriété peut donc LIRE LE FICHIER quand la sonde ne la porte pas : `input_property(info,
    name, path)`, le chemin passé par les deux lecteurs (`user_settings.input_proposals`,
    `common:api_media_probe`) pendant que le fichier est lisible — calculée seulement quand un
    réglage la demande, jamais pour chaque image de chaque app ;
  - ⚠ une photo de travers ou un manuscrit sans portée imprimée n'est pas vu : la note le dit,
    l'utilisateur coche. Tenu par `reader/tests_score.py`.
- ⏳ **Relevé le 2026-11-10 (revérification de l'Anonymizer documents) — une entrée reçue par URL
  ne propose RIEN** : à la naissance son fichier n'est pas là (`inputs` vide), et à son arrivée
  (`source_ingest.ensure_local_input`, puis le `derive` de l'app) aucune lecture commune ne rejoue
  `input_proposals`. Seul l'anonymizer le fait, dans son `derive` (`tasks._ingested_metadata` :
  réglages du domaine document et OCR d'un scan, `cf11b0165`) ; le reader (`has_staves`) et le
  composer (la durée) déclarent `default_from` sans cette reprise. La lecture existe déjà sur un
  élément qui porte son fichier (`batch_settings.computed_values`) : la poser une fois au
  récepteur commun, après le `derive`, et retirer celle de l'anonymizer.

### 7ter. Des CHOIX lus sur une SORTIE — `options_from` ; la liste de choix — `multiselect` (2026-11-19)

**Demande de Fabien** : *« si l'utilisateur a choisi toutes les classes possibles mais ne veut flouter
que certaines classes […] ne relancer que l'étape de floutage en sélectionnant ce que l'on veut
flouter parmi toutes les classes/objets dont on a le résultat intermédiaire »*, uniforme pour les
classes et les descriptions (SAM3, LocateAnything).

- **`Param.options_from = {"port", "property"}`** : le pendant de `default_from`, sur une SORTIE.
  Le port est un port de sortie du `FunctionSpec` d'un process de la card, la propriété une lecture
  DÉCLARÉE de son type (`process_runs.OUTPUT_PROPERTIES` — `detections` : `labels`, les libellés du
  document). Le schéma servi pour UN élément reçoit ses `choices`
  (`process_pipeline.item_schema_choices`, par `AppPipeline.output_property`) ; le schéma déclaré
  reste intact. Sans sortie encore : aucun choix, le champ dit son `empty_label`.
- **Type `multiselect`** : une case par option (`WamaParams`, champ caché qui porte le JSON de la
  liste) ; le serveur assainit (`param_schema._coerce_list`) et la lecture d'un formulaire le garde
  entier (`batch_views.read_settings_payload`). **`stores_unchecked`** : la valeur liste les options
  DÉCOCHÉES — une exclusion, pour qu'une option apparue plus tard parte cochée.
- Pilote : « Ce qu'on floute » de l'anonymizer (`blur_skip_labels`, `stales=('blur',)`) — décocher
  une classe refait le floutage seul (`detections.without_labels`), jamais la détection ; un objet
  qu'une détection relancée trouve en plus est flouté.
  Tenu par `tests_process_pipeline.WhatTheCardShowsTest` et le contrat générique des réglages d'un
  élément (`tests_item_settings_contract`, une liste écrite par la modale et par l'inspecteur).
- **Une LONGUE liste se montre COMPACTE (2026-12-03, décision de Fabien sur les 82 classes de
  l'anonymizer)** : au-delà de 12 options, ou quand elles viennent d'un endpoint, le même type
  `multiselect` montre ce qui est choisi en ÉTIQUETTES (× pour retirer), une recherche sans accents
  ni casse (nom affiché ou valeur ; Entrée coche le choix le MIEUX désigné, marqué dans la liste :
  « car » désigne « Voiture » avant « Carotte », `WamaParams.choiceRank`), et « ▾ » qui
  déplie tout sur place, groupé. Sur un lot dont les cards diffèrent, elle part VIDE : compléter la liste
  d'une autre card poserait sur toutes ce que personne n'a choisi. Déduit, jamais déclaré ; une sélection qui garde ses décochés
  (`stores_unchecked`) reste en cases. Les cases sont les MÊMES dans les deux formes
  (`data-multiselect-value`) : grisage par capacité (`WamaModelCaps`, l'étiquette d'un choix que le
  modèle ne sert pas est marquée et reste à retirer), inversion, scénarios n'ont rien à savoir. Une
  valeur gardée que les options ne portent pas a sa case : elle ne se perd pas au premier geste.
  `multiselect` accepte désormais `options_source` (endpoint `{groups}`, comme un select) et
  `option_groups`. Pilote : **`classes2blur`, entré au schéma** (source `detection_classes`,
  `anonymizer:api_class_choices`) — le même champ au volet, dans la ⚙ d'une card et d'un lot, et au
  nœud du Studio ; l'assistant l'a par l'outil d'ajout et lit les choix (`get_anonymizer_classes`).
  Mémoire du volet : même clé (`image_video.classes2blur`), rien à migrer. Noms affichés en français
  (`model_coverage.class_label`), la valeur reste celle du modèle ; les mêmes noms à la bande « trouvé »,
  à « Ce qu'on floute » et au chip de la card.
  ✅ Trouvé en l'éprouvant au navigateur, corrigé : la page grisait les classes d'après une clé de
  modèle préfixée deux fois — plus rien n'était grisé depuis que le menu porte des clés de catalogue
  entières (2026-10-07) ; l'appariement entrée ↔ modèle avait le même défaut. Et une valeur en liste
  partait de la card en écriture Python, illisible du volet (`card_gear._flat` : JSON). Par le relecteur
  neuf : un réglage COMPOSÉ donné à un outil n'arrivait pas entier (« visage et plaque » : la plaque
  seule) — posté en JSON (`tool_api._deposit_on_card`), une liste répétée par un formulaire lue entière
  (`coerce_schema_values`), une liste posée par programme écrite en JSON (`WamaParams.fieldText`).
  Tenu par `tests_wama_params_fields` (V8), `tests_codegen_templates` (valeur composée du ⚙),
  `tests_intent_vision` (clés du menu), `tests_birth_settings` (tout réglage composé de toute app, par son
  outil), `tests_batch_modal_divergence`, `anonymizer.tests_model_keys`, et au navigateur par
  `<app>.panel_reflect` (les étiquettes disent ce que le champ porte).
- **Une VALEUR par choix — `mapping` à `numeric_values` (2026-11-25, `ROADMAP §17quater` étape 2a ;
  Fabien : « un seuil par classe, à côté de ce qu'on floute »)** : les clés lues sur la sortie comme
  les choix (`options_from`), un curseur par clé borné par `min`/`max`/`step` (`WamaParams`) ; une
  clé sans valeur propre montre et SUIT celle de `default_field` (le seuil commun), ↺ l'y rend ; la
  valeur ne garde que les valeurs propres, bornées au serveur (`param_schema._coerce_mapping`,
  `bounds`). `options_from.role = "threshold"` dit que ce sont les SEUILS du port
  (`process_pipeline.declared_thresholds`) : la bande « trouvé » et les choix de la liste ne
  comptent que ce qui les dépasse (`detections.found_above`, « face · 0 » dit qu'il faut baisser),
  l'aperçu et la page d'édition montrent tout, le reste en pointillé
  (`WamaPreviewOverlay.belowThreshold`). Pilote : `blur_class_thresholds` de l'anonymizer, à côté de
  `detection_threshold` devenu le seuil de FLOUTAGE commun (la détection descend au plancher,
  `detections.DETECTION_FLOOR`). **`key_defaults`** (2026-11-26, étape 2b) : la valeur MESURÉE d'une
  clé, entre sa valeur propre et `default_field` — les seuils mesurés d'une classe
  (`detections.MEASURED_CLASS_THRESHOLDS`, visages 0,15), lus par `item_thresholds` et par le
  formulaire (↺ y revient) ; jamais postée. Tenu par `tests_wama_params_fields`, `tests_item_settings_contract`
  (`NumericMappingCoercionTest` et le contrat d'écriture), `tests_process_pipeline`
  (`test_a_declared_blur_threshold_counts_only_what_will_be_blurred`) et la jumelle navigateur ↔
  serveur de `tests_cap_from_js.PreviewOverlayTest`. ⏳ Le cam_analyzer garde sa forme propre
  (profil `anonymize_class_min_confidence`, sa règle déléguée au commun) — l'y rallier est à sa
  session ; le Composer (`remix_levels`, bornes déclarées, valeurs en texte) pourrait la prendre.
- **Une PLAGE entre deux bornes — type `interval` (2026-11-28, `ROADMAP §17quater` étape 4 ;
  Fabien : « un curseur à deux poignées, le plan à flouter, celui du milieu »)** : un type COMMUN
  de `WamaParams`, borné par `min`/`max`/`step`, sa valeur `{"low", "high"}` dans le JSON d'un
  champ caché ; `{}` = toute l'étendue. Le serveur assainit (`param_schema._coerce_interval` :
  bornes ramenées dans celles du réglage et remises dans l'ordre, l'étendue entière redevient
  `{}`). Les choix lus sur la sortie (`options_from`) y sont des REPÈRES posés sous la piste — où
  sont les objets ; sans aucun, le champ dit son `empty_label` au lieu d'un curseur sans effet.
  Pilote : `blur_depth_span` de l'anonymizer (« Profondeur floutée »), le floutage ne gardant que
  les objets de la plage (`detections.within_depth_span`), un objet sans profondeur jamais écarté.
  Il remplace « Plans floutés » (`REMOVAL_LEDGER R255`). **En MÈTRES depuis le 2026-12-01**
  (décision de Fabien) : repères `detections.depth_meters` (la distance de chaque OBJET, deux
  chiffres significatifs), ce qui a fait entrer deux déclarations au type (le cas linéaire est
  inchangé) :
  - `scale: "log"` — piste LOGARITHMIQUE : les curseurs portent une position de 0 à 1000, la
    boîte ses vraies bornes (`data-min` / `data-max`) ; la valeur postée est la distance arrondie
    comme le serveur la montre (`detections.depth_shown`, jumeau `_roundShown`) ;
  - `open_ends: true` — une poignée posée à un BOUT laisse ce côté OUVERT, le libellé le dit
    (« dès 10 m », « jusqu'à 20 m », « en deçà de 10 m » inversé) ; le LECTEUR serveur de la
    valeur applique la même règle (`within_depth_span`, sur `DEPTH_SPAN_M` que le réglage
    déclare). Les positions de 0 à 100 du 28/11 sont retirées (`REMOVAL_LEDGER R265`)…
  - …et reviennent le même jour comme SECONDE UNITÉ (décision (a) de Fabien : l'unité suit ce que
    sait faire le modèle) : **`variants_from` + `variants`** — la DÉCLARATION d'un réglage dépend
    d'une propriété de la sortie de l'élément (ici `depth_unit`, « m » ou « % »), résolue par
    card avant ses choix (`process_pipeline.item_schema_choices`) ; un `interval` à variantes
    porte son unité dans sa valeur (`{"unit": …}`), assainie aux bornes de CETTE unité, jamais
    lue dans une autre au navigateur (`data-value-unit`) ; une valeur SANS unité est dans celle de
    la déclaration, au serveur comme au navigateur (`base_unit`, posé par la résolution —
    revérification du 2026-12-02). Mécanisme générique : tout réglage dont la forme dépend de ce
    qu'un process a produit le déclare ainsi.
    **Pourquoi pas `cap_from`** (la liaison d'un réglage aux CAPACITÉS du modèle choisi) : l'unité
    se lit sur ce qui a été MESURÉ, pas sur le modèle choisi — « auto » ne dit son modèle qu'au
    lancement, et les positions relatives se calculent sur les objets du document qualifié ;
    `variants_from` est le jumeau d'`options_from` (lu sur la sortie), comme `cap_from` l'est du
    select de modèle. **Au changement de modèle**, la qualification traduit la plage par
    l'IDENTITÉ des objets (`detections.convert_depth_span` : ceux de la plage dans l'ancienne
    qualification, retrouvés par `object_keys` dans la nouvelle, en donnent les bornes ; à défaut
    d'objet commun, par l'étendue d'un document en mètres) — au plus près : un modèle qui ne range
    pas les objets dans le même ordre peut en faire entrer un de plus entre les bornes.
- **L'INVERSION par réglage — `invertible` (2026-11-28 ; Fabien : « l'inversion par catégorie de
  réglage », à côté de l'inversion d'ensemble `blur_invert`)** : un `multiselect` reçoit un geste
  « Inverser » qui échange ses cases cochées et décochées — la valeur dit le résultat, aucun état
  de plus ; un `interval` reçoit une case « hors de la plage », gardée dans sa valeur
  (`"outside": true`, refusée par le serveur sur un réglage qui ne la déclare pas). Déclaré sur
  « Ce qu'on floute », les couleurs, les tailles et la profondeur de l'anonymizer. Tenu par
  `tests_wama_params_fields` (rendu, poignées qui ne se croisent pas, échange des cases — dans
  V8), `tests_item_settings_contract` (`IntervalCoercionTest` et le contrat d'écriture),
  `tests_detections.QualificationTest` et `anonymizer.tests_task`.

---

## 8. Les PROPORTIONS d'une image d'entrée face à la sortie — 🔄 chantier ouvert (2026-09-30)

*(relevé du 2026-12-26 : l'étirement est corrigé, la sortie garde le ratio de l'entrée (`61bab8dda`,
`bb9ed69eb`) ; restent « Adapter l'image » et l'avertissement à l'écran.)*

**Constat de Fabien** : en image→vidéo (et image→image), une image d'entrée dont les proportions
diffèrent de la sortie choisie est **déformée**, sans que l'écran le dise.

**Mesuré le 2026-09-30** : les six backends qui consomment une image de référence la ramènent à
la taille de sortie par un simple `resize((largeur, hauteur))` — donc un étirement :
`diffusers_backend.py:1107` (img2img), `cogvideox_backend.py:315`, `ltx_video_backend.py:496/509`,
`wan_video_backend.py:847`, `flux2_klein_backend.py:202` (tous sous `wama/common/backends/` ; lignes
recalées le 2026-10-31). L'imager (`tasks.py`) ne touche pas
l'image et ne compare pas les proportions. Rien n'est « faux » dans un backend : c'est l'APP qui
n'a pas de politique d'adaptation.

**La route proposée — même principe que la sortie (`WAMA_APP_CONVENTIONS §6.4`)** :
1. **Un réglage d'ENTRÉE commun** « Adapter l'image » — `recadrer` (centre, `ImageOps.fit`),
   `bandes` (`ImageOps.pad`, couleur de fond), `étirer` (l'actuel), `adapter la sortie`
   (choisir la taille AUTORISÉE par les bornes du modèle — `resolution_bounds`, §7 — la plus
   proche des proportions de l'image ; défaut naturel pour un modèle à taille libre, impossible
   pour un modèle FIXE). Appliqué par l'app AVANT le backend, qui reçoit une image déjà à la
   bonne taille : **aucun backend à modifier**, et tout backend futur en profite.
2. **Un avertissement sur la card** dès que les proportions de l'entrée diffèrent de la sortie
   (la card connaît les dimensions de l'image déposée et la taille choisie) — jamais un
   ajustement silencieux.
3. Domicile : une brique `common/` (la politique et son application), déclarée par les apps qui
   ont un port `work_image` ; la card v4 (`_new_item_card_v4.html`) porte l'avertissement.

⚠ Frontière : ne PAS le traiter par backend (six `resize` à remplacer = six politiques qui
divergeront) ; ne pas l'imposer sans le dire (règle « lister n'est pas pouvoir choisir » : on
propose, on n'impose pas).
